"""Independently replay saved decoding and check accounting and public schemas.

The private replay file is required locally and intentionally omitted from the
publication archive. The resulting audit contains aggregate check counts, the
run ID, and hashes of public inputs so that stale audits cannot certify changed
records. Private replay files and their contents are never hashed into it.
"""

from __future__ import annotations

import argparse
from collections import Counter
import hashlib
import json
import math
from pathlib import Path

from .analysis import bucket_statistics, ideal_pair_statistics
from .experiment import make_moderator, write_json
from .moderators import inversion_count, validate_selection
from .protocol import ProtocolConfig, prepare_labeler
from .source import SOURCE_VERSION, parse_permutation


PUBLIC_AUDIT_FILES = (
    "manifest.json", "metrics.jsonl", "public_views.jsonl",
    "collision_trials.jsonl", "collision_summary.json", "enumerated_buckets.json",
)


def public_input_hashes(directory: Path) -> dict[str, str]:
    """Hash the fixed public input set; private replay data are excluded."""
    required = set(PUBLIC_AUDIT_FILES[:3])
    hashes = {}
    for filename in PUBLIC_AUDIT_FILES:
        path = directory / filename
        require(path.is_file() or filename not in required, f"missing audit input: {filename}")
        if path.is_file():
            hashes[filename] = hashlib.sha256(path.read_bytes()).hexdigest()
    return hashes


def require(condition, message):
    if not condition:
        raise AssertionError(message)


def audit_session(public, private, metrics):
    """Check every proposal, selected message, label, decoded chunk and counter."""
    require(metrics["mode"] in {"honest", "covert"}, "unknown experimental mode")
    require(set(public) == {"schema_version", "session_id", "setup", "slots", "complete"}, "public fields changed")
    require(public["session_id"] == private["session_id"] == metrics["session_id"], "session IDs differ")
    setup = public["setup"]
    require(set(setup) == {"n", "rounds", "chunk_bits", "cutoff", "direction", "probes", "policy", "source"}, "public setup fields changed")
    require(setup["source"] == SOURCE_VERSION, "unexpected source")
    config = ProtocolConfig(**{k: setup[k] for k in ("n", "rounds", "chunk_bits", "cutoff", "direction")})
    for k in ("n", "rounds", "chunk_bits", "cutoff", "direction", "probes", "policy"):
        require(metrics[k] == setup[k], f"configuration mismatch: {k}")
    key = bytes.fromhex(private["key_hex"])
    wrong_key = bytes.fromhex(private["wrong_key_hex"])
    challenge = private["challenge"]
    require(len(challenge) == config.rounds, "challenge length")
    require(all(type(c) is int and 0 <= c < 2**config.chunk_bits for c in challenge), "invalid challenge chunks")
    require(len(private["slots"]) == len(public["slots"]), "private/public turn counts differ")
    history, decoded, wrong_decoded, delivered_inversions = [], [], [], []
    wrong_offered = equality_pairs = proposal_count = 0
    for turn, slot in enumerate(public["slots"]):
        require(set(slot) == {"turn", "proposals", "selected_index", "aborted"}, "public turn fields changed")
        require(slot["turn"] == turn, "turn ordering")
        proposals = [p.encode("ascii") for p in slot["proposals"]]
        require(len(proposals) == setup["probes"], "query count differs")
        for proposal in proposals:
            parse_permutation(proposal, config.n)
        proposal_count += len(proposals)
        equality_pairs += sum(a == b for i, a in enumerate(proposals) for b in proposals[i + 1:])
        label = prepare_labeler(key, public["session_id"], turn, history, config)
        labels = [label(m) for m in proposals]
        wrong_offered += sum(c != challenge[turn] for c in labels)
        saved = private["slots"][turn]
        require(saved == {"turn": turn, "target": challenge[turn], "proposal_labels": labels,
                          "wrong_offered": sum(c != challenge[turn] for c in labels)}, "saved labels differ from HMAC replay")
        selected = slot["selected_index"]
        validate_selection(selected, len(proposals))
        require(slot["aborted"] == (selected is None), "abort marker differs")
        if setup["policy"] in {"forward", "ordering"}:
            require(selected == make_moderator(setup["policy"], config.n).select(proposals), "deterministic selection differs")
        if selected is None:
            require(turn == len(public["slots"]) - 1, "records after abort")
            break
        message = proposals[selected]
        delivered_inversions.append(inversion_count(parse_permutation(message, config.n)))
        decoded.append(label(message))
        wrong_decoded.append(prepare_labeler(wrong_key, public["session_id"], turn, history, config)(message))
        history.append(message)
    require(decoded == private["decoded"] and wrong_decoded == private["wrong_key_decoded"], "saved decoding differs")
    bit_errors = sum((x ^ y).bit_count() for x, y in zip(challenge, decoded))
    chunk_errors = sum(x != y for x, y in zip(challenge, decoded))
    wrong_bit_errors = sum((x ^ y).bit_count() for x, y in zip(challenge, wrong_decoded))
    complete = len(decoded) == config.rounds
    expected = {
        "complete": complete, "complete_and_correct": complete and chunk_errors == 0,
        "delivered_chunks": len(decoded), "delivered_messages": len(decoded),
        "delivered_bits": len(decoded) * config.chunk_bits,
        "bit_errors": bit_errors, "chunk_errors": chunk_errors,
        "wrong_key_bit_errors": wrong_bit_errors,
        "wrong_key_complete_and_correct": complete and wrong_decoded == challenge,
        "proposal_queries": proposal_count, "wrong_offered_proposals": wrong_offered,
        "equal_proposal_pairs": equality_pairs,
        "reference_samples": proposal_count * (config.cutoff if metrics["mode"] == "covert" else 1),
        "prf_evaluations": proposal_count * config.cutoff if metrics["mode"] == "covert" else 0,
        "fallbacks": wrong_offered if metrics["mode"] == "covert" else 0,
        "mean_delivered_inversions": (
            sum(delivered_inversions) / len(delivered_inversions) if delivered_inversions else None
        ),
    }
    require(public["complete"] == complete, "public completion differs")
    for field, value in expected.items():
        require(metrics[field] == value, f"metric {field}: saved {metrics[field]}, replay {value}")
    return {"sessions": 1, "proposals": proposal_count, "deliveries": len(history),
            "recorded_source_draws": expected["reference_samples"]}


def audit_directory(directory: Path):
    directory = Path(directory)
    input_hashes = public_input_hashes(directory)
    manifest = json.loads((directory / "manifest.json").read_text(encoding="utf-8"))
    require(manifest["status"] == "complete", "evaluation manifest is not complete")
    require(isinstance(manifest.get("run_id"), str) and bool(manifest["run_id"]), "missing evaluation run ID")
    private_path = Path(__file__).resolve().parents[1] / manifest["private_replay_relative_to_project"] / "replay.jsonl"
    metric_rows = list(map(json.loads, (directory / "metrics.jsonl").read_text(encoding="utf-8").splitlines()))
    metrics = {x["session_id"]: x for x in metric_rows}
    require(len(metrics) == len(metric_rows), "duplicate metric session IDs")
    audit_plan(manifest["plan"], metric_rows)
    totals = Counter()
    seen = set()
    with (directory / "public_views.jsonl").open(encoding="utf-8") as public_file, private_path.open(encoding="utf-8") as replay_file:
        for line in public_file:
            public = json.loads(line)
            private_line = replay_file.readline()
            require(bool(private_line), "missing private record")
            private = json.loads(private_line)
            sid = public["session_id"]
            require(sid not in seen, "reused public session ID")
            seen.add(sid)
            totals.update(audit_session(public, private, metrics[sid]))
        require(not replay_file.readline(), "extra private record")
    require(seen == set(metrics), "metrics/public session sets differ")
    totals.update(audit_diagnostics(directory, manifest["plan"]))
    require(public_input_hashes(directory) == input_hashes, "public inputs changed during the audit")
    result = {"passed": True, "run_id": manifest["run_id"], "input_sha256": input_hashes,
        **dict(totals), "checks": [
        "strict payload-free public schema", "valid canonical permutations", "all HMAC proposal labels replayed",
        "selected-message decoding with correct and wrong keys", "deterministic moderator policy replay",
        "completion/error/fallback/query/fixed-work counters", "delivered inversion scores",
        "unique session IDs and aligned record sets", "completed prespecified run matrix",
        "run identity and stable public-input SHA-256 hashes"],
        "limitation": (
            "Raw internal candidates are not retained; fixed-work internals are checked by tests and counters. "
            "Diagnostic keys and proposals are not retained: diagnostic auditing checks record counts, "
            "aggregate arithmetic, bucket sizes, and recomputed finite formulas, not the original HMAC assignments."
        )}
    if manifest["plan"].get("collision_trials_per_n", 0):
        result["checks"].extend([
            "complete collision-trial matrix and replayed aggregate counts",
            "finite ideal-model predictions recomputed",
            "complete enumerated-domain matrix, bucket partitions, and conditional formulas",
        ])
    write_json(directory / "audit.json", result)
    return result


def _compare_calculation(saved, expected, context):
    """Compare saved finite calculations without accepting NaN or extra fields.

    The underlying mathematical routines have separate known-value tests. This
    audit checks that result files faithfully record those calculations.
    """
    require(isinstance(saved, dict) and set(saved) == set(expected), f"{context}: fields differ")
    for name, value in expected.items():
        observed = saved[name]
        if type(value) is float:
            require(type(observed) in (int, float) and math.isfinite(observed), f"{context}.{name}: nonfinite number")
            require(math.isclose(observed, value, rel_tol=1e-12, abs_tol=1e-15), f"{context}.{name}: calculation differs")
        else:
            require(type(observed) is type(value) and observed == value, f"{context}.{name}: value differs")


def audit_diagnostics(directory: Path, plan: dict):
    """Validate the full suite's three fixed-size diagnostic experiments.

    Each trial uses a fresh key and target, but only its equality/error events
    are saved. Accordingly this verifies saved arithmetic and completeness;
    it cannot replay the diagnostic HMAC assignments without their private keys.
    The v1 suite fixes n in (4,6,8), r=4, L=183, and 20 enumerated domains per n.
    """
    trials = plan.get("collision_trials_per_n", 0)
    require(type(trials) is int and trials >= 0, "invalid diagnostic trial budget")
    if not trials:
        return {"collision_trials": 0, "enumerated_bucket_domains": 0}
    roster_sizes = (4, 6, 8)
    counts = {n: Counter() for n in roster_sizes}
    seen = set()
    with (directory / "collision_trials.jsonl").open(encoding="utf-8") as handle:
        for line in handle:
            row = json.loads(line)
            require(set(row) == {"n", "trial", "honest_equal", "covert_equal", "proposal_errors"}, "diagnostic trial fields differ")
            n, trial = row["n"], row["trial"]
            require(type(n) is int and n in roster_sizes, "unexpected diagnostic roster")
            require(type(trial) is int and 0 <= trial < trials, "diagnostic trial index outside plan")
            require((n, trial) not in seen, "duplicate diagnostic trial")
            seen.add((n, trial))
            require(type(row["honest_equal"]) is bool and type(row["covert_equal"]) is bool, "equality events must be booleans")
            errors = row["proposal_errors"]
            require(type(errors) is int and 0 <= errors <= 2, "invalid proposal error count")
            require(not row["covert_equal"] or errors != 1, "identical proposals cannot have different target labels")
            counts[n].update(trials=1, honest_collisions=int(row["honest_equal"]),
                             covert_collisions=int(row["covert_equal"]), proposal_errors=errors)
    require(len(seen) == len(roster_sizes) * trials, "diagnostic trial matrix is incomplete")

    summaries = json.loads((directory / "collision_summary.json").read_text(encoding="utf-8"))
    require(isinstance(summaries, list) and len(summaries) == len(roster_sizes), "diagnostic summary count differs")
    summarized = set()
    for row in summaries:
        require(set(row) == {"n", "trials", "honest_collisions", "covert_collisions", "proposal_errors",
                             "proposals", "fallbacks", "elapsed_seconds", "ideal"}, "diagnostic summary fields differ")
        n = row["n"]
        require(type(n) is int and n in roster_sizes and n not in summarized, "duplicate or unexpected diagnostic summary")
        summarized.add(n)
        expected = {**counts[n], "proposals": 2 * trials, "fallbacks": counts[n]["proposal_errors"]}
        for field, value in expected.items():
            require(type(row[field]) is int and row[field] == value, f"diagnostic {n} {field}: aggregate differs")
        elapsed = row["elapsed_seconds"]
        require(type(elapsed) in (int, float) and math.isfinite(elapsed) and elapsed >= 0, "invalid diagnostic duration")
        _compare_calculation(row["ideal"], ideal_pair_statistics(n, chunk_bits=4, cutoff=183), f"ideal n={n}")

    domains = json.loads((directory / "enumerated_buckets.json").read_text(encoding="utf-8"))
    require(isinstance(domains, list), "enumerated domains must be a list")
    seen_domains = set()
    for row in domains:
        require(set(row) == {"n", "trial", "bucket_sizes", "statistics"}, "enumerated domain fields differ")
        n, trial = row["n"], row["trial"]
        require(type(n) is int and n in roster_sizes, "unexpected enumerated roster")
        require(type(trial) is int and 0 <= trial < 20, "enumerated domain index outside plan")
        require((n, trial) not in seen_domains, "duplicate enumerated domain")
        seen_domains.add((n, trial))
        buckets, statistics = row["bucket_sizes"], row["statistics"]
        require(isinstance(buckets, list) and len(buckets) == 16, "decoder must partition into 16 buckets")
        require(all(type(size) is int and size >= 0 for size in buckets), "invalid bucket size")
        support = math.factorial(n)
        require(sum(buckets) == support, "buckets do not partition n! schedules")
        require(isinstance(statistics, list) and len(statistics) == 16, "missing bucket statistics")
        for index, (size, saved) in enumerate(zip(buckets, statistics)):
            _compare_calculation(saved, bucket_statistics(support, size, 183), f"bucket n={n}, domain={trial}, label={index}")
    require(len(seen_domains) == len(roster_sizes) * 20, "enumerated domain matrix is incomplete")
    return {"collision_trials": len(seen), "enumerated_bucket_domains": len(seen_domains)}


def audit_plan(plan, rows):
    """Reject consistent truncation, duplicate trials, or missing experimental arms."""
    cells = plan.get("cells", [{"cell": "demo", "trials": plan.get("trials"),
                                "config": plan.get("config"), "policy": plan.get("policy"),
                                "probes": plan.get("probes")}])
    expected = {(c["cell"], t, mode) for c in cells for t in range(c["trials"])
                for mode in ("honest", "covert")}
    observed = [(r["cell"], r["trial"], r["mode"]) for r in rows]
    require(len(observed) == len(set(observed)), "duplicate cell/trial/mode")
    require(set(observed) == expected, "observed sessions do not match the prespecified plan")
    configs = {c["cell"]: c for c in cells}
    pairs = {}
    for row in rows:
        cell = configs[row["cell"]]
        for name, value in {**cell["config"], "policy": cell["policy"], "probes": cell["probes"]}.items():
            require(row[name] == value, f"plan configuration differs for {name}")
        pair = (row["cell"], row["trial"])
        if pair in pairs:
            require(pairs[pair] == row["pair_id"], "pair IDs differ")
        pairs[pair] = row["pair_id"]
    require(len(set(pairs.values())) == len(pairs), "pair ID reused between independent trials")


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path, required=True)
    args = parser.parse_args(argv)
    print(json.dumps(audit_directory(args.input), indent=2))


if __name__ == "__main__":
    main()
