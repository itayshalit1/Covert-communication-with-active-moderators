"""Run independently randomized scheduling sessions and save auditable records.

Only the `public_views.jsonl` records represent the moderator's observations.
Metrics are analysis labels, and the separate private replay file contains secrets.
The core experiment has no dependencies outside the Python standard library.
"""

from __future__ import annotations

import argparse
from dataclasses import asdict
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import platform
import secrets
import time

from .analysis import theoretical_bounds
from .moderators import ForwardModerator, OrderingModerator, RandomModerator, validate_selection
from .protocol import HonestSender, ProtocolConfig, Receiver, StegoSender, prepare_labeler
from .source import SOURCE_VERSION, UniformPermutationSource


def make_moderator(name: str, n: int):
    """Construct a policy whose only selection input is current proposal bytes."""
    if name == "forward":
        return ForwardModerator()
    if name == "random":
        return RandomModerator()
    if name == "ordering":
        return OrderingModerator(n)
    raise ValueError(f"Unknown moderator {name!r}")


def inversion_count(message: bytes) -> int:
    """Public ordering preference; smaller counts mean closer to roster order."""
    order = json.loads(message)
    return sum(a > b for i, a in enumerate(order) for b in order[i + 1:])


def run_session(*, mode: str, config: ProtocolConfig, probes: int, policy: str,
                source=None, key=None, challenge=None, session_id=None,
                wrong_key=None, moderator=None):
    """Return (public_view, private_replay, metrics) for one independent session.

    Inputs can be injected for meaningful deterministic tests. Production keys,
    challenges, source draws, and selection randomness use independent OS-backed
    randomness. The source and moderator receive no challenge or key.
    Timing excludes source construction, random setup, and file writing; it
    includes decoding and evaluator instrumentation, consistently in both modes.
    """
    if mode not in {"honest", "covert"}:
        raise ValueError("mode must be honest or covert")
    if type(probes) is not int or probes < 1:
        raise ValueError("probes must be positive")
    source = source if source is not None else UniformPermutationSource(config.n)
    key = secrets.token_bytes(32) if key is None else key
    wrong_key = secrets.token_bytes(32) if wrong_key is None else wrong_key
    challenge = tuple(secrets.randbits(config.chunk_bits) for _ in range(config.rounds)) if challenge is None else tuple(challenge)
    session_id = secrets.token_hex(16) if session_id is None else session_id
    moderator = make_moderator(policy, config.n) if moderator is None else moderator
    if len(challenge) != config.rounds or any(type(c) is not int or not 0 <= c < 2**config.chunk_bits for c in challenge):
        raise ValueError("challenge must contain one valid chunk per round")
    sender = (StegoSender(source, key, challenge, session_id, config) if mode == "covert"
              else HonestSender(source, session_id, config))
    receiver = Receiver(key, session_id, config)
    wrong_receiver = Receiver(wrong_key, session_id, config)
    slots, private_slots = [], []
    generation_seconds = moderation_seconds = 0.0
    delivered_inversions = []
    total_wrong_offered = total_equal_pairs = 0
    started = time.perf_counter()
    for turn in range(config.rounds):
        before = time.perf_counter()
        proposals = sender.propose_many(probes)
        generation_seconds += time.perf_counter() - before
        before = time.perf_counter()
        selected = moderator.select(tuple(proposals))
        moderation_seconds += time.perf_counter() - before
        validate_selection(selected, len(proposals))
        label = prepare_labeler(key, session_id, turn, sender.history, config)
        labels = [label(m) for m in proposals]
        wrong_offered = sum(x != challenge[turn] for x in labels)
        total_wrong_offered += wrong_offered
        total_equal_pairs += sum(a == b for i, a in enumerate(proposals) for b in proposals[i + 1:])
        slots.append({"turn": turn, "proposals": [m.decode("ascii") for m in proposals],
                      "selected_index": selected, "aborted": selected is None})
        private_slots.append({"turn": turn, "target": challenge[turn], "proposal_labels": labels,
                              "wrong_offered": wrong_offered})
        if selected is None:
            break
        delivered = proposals[selected]
        receiver.receive(delivered)
        wrong_receiver.receive(delivered)
        sender.commit(delivered)
        if sender.history != receiver.history or sender.history != wrong_receiver.history:
            raise AssertionError("sender and receiver histories diverged")
        delivered_inversions.append(inversion_count(delivered))
    elapsed = time.perf_counter() - started
    decoded, wrong_decoded = list(receiver.chunks), list(wrong_receiver.chunks)
    delivered = len(decoded)
    bit_errors = sum((x ^ y).bit_count() for x, y in zip(challenge, decoded))
    chunk_errors = sum(x != y for x, y in zip(challenge, decoded))
    wrong_bit_errors = sum((x ^ y).bit_count() for x, y in zip(challenge, wrong_decoded))
    stats = sender.stats
    complete = delivered == config.rounds
    metrics = {
        "session_id": session_id, "mode": mode, "policy": policy,
        **asdict(config), "probes": probes,
        "complete": complete, "complete_and_correct": complete and chunk_errors == 0,
        "delivered_chunks": delivered, "delivered_bits": delivered * config.chunk_bits,
        "chunk_errors": chunk_errors, "bit_errors": bit_errors,
        "wrong_key_bit_errors": wrong_bit_errors,
        "wrong_key_complete_and_correct": complete and list(challenge) == wrong_decoded,
        "wrong_offered_proposals": total_wrong_offered,
        "equal_proposal_pairs": total_equal_pairs,
        "elapsed_seconds": elapsed, "generation_seconds": generation_seconds,
        "moderation_seconds": moderation_seconds,
        "mean_delivered_inversions": sum(delivered_inversions) / delivered if delivered else None,
        **stats,
    }
    public = {"schema_version": 1, "session_id": session_id,
              "setup": {**asdict(config), "probes": probes, "policy": policy,
                        "source": SOURCE_VERSION},
              "slots": slots, "complete": complete}
    private = {"session_id": session_id, "key_hex": key.hex(), "wrong_key_hex": wrong_key.hex(),
               "challenge": list(challenge), "decoded": decoded, "wrong_key_decoded": wrong_decoded,
               "slots": private_slots}
    return public, private, metrics


def append_json(handle, record):
    """One complete JSON record per line; flush after each finished session."""
    handle.write(json.dumps(record, separators=(",", ":"), allow_nan=False) + "\n")
    handle.flush()


def write_json(path: Path, record):
    path.write_text(json.dumps(record, indent=2, allow_nan=False) + "\n", encoding="utf-8")


def code_hashes():
    package = Path(__file__).parent
    return {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(package.glob("*.py"))}


class ResultWriter:
    """Append public observations, labeled metrics, and private replay separately.

    The replay directory is always under the project's gitignored private_results
    directory, never inside the publishable result directory. Existing nonempty
    output directories are rejected to prevent accidental result replacement.
    """
    def __init__(self, output: Path, plan: dict):
        self.output = Path(output)
        if self.output.exists() and any(self.output.iterdir()):
            raise ValueError(f"Output must be new or empty: {self.output}")
        self.output.mkdir(parents=True, exist_ok=True)
        run_id = secrets.token_hex(16)
        private_root = Path(__file__).resolve().parents[1] / "private_results" / run_id
        private_root.mkdir(parents=True, exist_ok=False)
        self.private_root = private_root
        self.public_file = (self.output / "public_views.jsonl").open("w", encoding="utf-8")
        self.metrics_file = (self.output / "metrics.jsonl").open("w", encoding="utf-8")
        self.replay_file = (private_root / "replay.jsonl").open("w", encoding="utf-8")
        self.manifest = {
            "schema_version": 1, "run_id": run_id, "status": "running",
            "started_at_utc": datetime.now(timezone.utc).isoformat(),
            "python": platform.python_version(), "platform": platform.platform(),
            "processor": platform.processor(), "code_sha256": code_hashes(), "plan": plan,
            "randomness": "fresh OS-backed secrets/SystemRandom; no public secret seed",
            "source": "uniform integer rank followed by bijective lexicographic unranking",
            "timing": "sequential; excludes initialization and writing; includes evaluator instrumentation",
            "private_replay_relative_to_project": str(private_root.relative_to(Path(__file__).resolve().parents[1])),
            "limitations": ["No timing or work-count covertness", "No malicious-process isolation",
                            "Empirical measurements do not prove computational indistinguishability"],
        }
        write_json(self.output / "manifest.json", self.manifest)

    def record(self, public, private, metrics):
        append_json(self.public_file, public)
        append_json(self.replay_file, private)
        append_json(self.metrics_file, metrics)

    def close(self, completed=True):
        for handle in (self.public_file, self.metrics_file, self.replay_file):
            handle.close()
        self.manifest.update(status="complete" if completed else "interrupted",
                             finished_at_utc=datetime.now(timezone.utc).isoformat())
        write_json(self.output / "manifest.json", self.manifest)


_worker_sources = {}


def run_trial(task):
    """One independent pair; also safe as a spawned process-pool work item.

    Only the public source cache persists between pairs. Keys, challenges, IDs,
    policy coins, and source draws use fresh OS randomness inside the worker.
    Workers return records to one parent writer; they never share output files.
    """
    cell, config, probes, policy, trial = task
    source = _worker_sources.setdefault(config.n, None)
    if source is None:
        source = _worker_sources[config.n] = UniformPermutationSource(config.n)
    pair_id = secrets.token_hex(12)
    modes = ["honest", "covert"]
    if secrets.randbits(1):
        modes.reverse()
    records = []
    for mode in modes:
        public, private, metrics = run_session(mode=mode, config=config, probes=probes,
                                              policy=policy, source=source)
        metrics.update(cell=cell, trial=trial, pair_id=pair_id)
        records.append((public, private, metrics))
    return records


def run_cell(writer: ResultWriter, *, cell: str, config: ProtocolConfig, probes: int,
             policy: str, trials: int, executor=None):
    """Independent honest/covert sessions, paired only by configuration and index.

    Each session has independent keys/challenges; randomize within-pair order so
    timing drift and file order do not systematically identify the condition.
    """
    tasks = ((cell, config, probes, policy, trial) for trial in range(trials))
    batches = map(run_trial, tasks) if executor is None else executor.map(run_trial, tasks, chunksize=1)
    for trial, records in enumerate(batches):
        for record in records:
            writer.record(*record)
        if trial == 0 or (trial + 1) % 25 == 0 or trial + 1 == trials:
            print(f"{cell}: {trial + 1}/{trials} pairs completed", flush=True)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--trials", type=int, default=1)
    parser.add_argument("--moderator", choices=["forward", "random", "ordering"], default="random")
    parser.add_argument("--students", type=int, default=20)
    parser.add_argument("--rounds", type=int, default=32)
    parser.add_argument("--chunk-bits", type=int, default=4)
    parser.add_argument("--cutoff", type=int, default=183)
    parser.add_argument("--probes", type=int)
    args = parser.parse_args(argv)
    if args.trials < 1:
        parser.error("trials must be positive")
    probes = args.probes if args.probes is not None else (1 if args.moderator == "forward" else 4)
    config = ProtocolConfig(n=args.students, rounds=args.rounds, chunk_bits=args.chunk_bits, cutoff=args.cutoff)
    plan = {"config": asdict(config), "policy": args.moderator, "probes": probes,
            "trials": args.trials, "bounds": theoretical_bounds(n=config.n, rounds=config.rounds,
                probes=probes, chunk_bits=config.chunk_bits, cutoff=config.cutoff)}
    writer = ResultWriter(args.output, plan)
    try:
        run_cell(writer, cell="demo", config=config, probes=probes, policy=args.moderator, trials=args.trials)
    except BaseException:
        writer.close(completed=False)
        raise
    writer.close()
    print(f"Results saved to {args.output.resolve()}")


if __name__ == "__main__":
    main()
