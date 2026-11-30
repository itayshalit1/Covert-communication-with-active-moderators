"""Prespecified evaluation matrix, run sequentially with incremental records.

Use --suite pilot first. The full suite includes the 1,600 primary covert
sessions, 700 supplementary covert sessions, matched honest controls, and
10,000 independent two-proposal trials at each of three small source sizes.
"""

from __future__ import annotations

import argparse
from concurrent.futures import ProcessPoolExecutor
from dataclasses import asdict
import itertools
import json
from pathlib import Path
import secrets
import time

from .analysis import bucket_statistics, ideal_pair_statistics, theoretical_bounds
from .experiment import ResultWriter, append_json, run_cell, write_json
from .protocol import ProtocolConfig, StegoSender, prepare_labeler
from .source import UniformPermutationSource


def evaluation_cells(suite):
    """Freeze all counts before confirmatory outcomes are inspected."""
    cells = []
    for policy, q, count in (("forward", 1, 300), ("random", 4, 1000), ("ordering", 4, 300)):
        cells.append(dict(cell=f"main_{policy}", config=ProtocolConfig(), probes=q,
                          policy=policy, trials=10 if suite == "pilot" else count))
    if suite == "full":
        for r, cutoff in ((1, 17), (2, 41)):
            cells.append(dict(cell=f"rate_r{r}", config=ProtocolConfig(chunk_bits=r, cutoff=cutoff),
                              probes=4, policy="random", trials=100))
        for n in (4, 6, 8, 12, 16):
            cells.append(dict(cell=f"entropy_n{n}", config=ProtocolConfig(n=n), probes=4,
                              policy="random", trials=100))
    return cells


def run_collision_diagnostics(output: Path, trials=10000):
    """Observed equality at one frozen state, with new key/target each trial.

    Keep only aggregate diagnostic records, never keys or hidden targets. The
    primary session experiment separately retains private replay records.
    These diagnostic trials deliberately use low entropy, where the large-n
    sufficient bound is vacuous and exact finite analysis is informative.
    """
    results = []
    with (output / "collision_trials.jsonl").open("w", encoding="utf-8") as log:
        for n in (4, 6, 8):
            config = ProtocolConfig(n=n, rounds=1)
            source = UniformPermutationSource(n)
            honest_collisions = covert_collisions = errors = fallbacks = 0
            started = time.perf_counter()
            for trial in range(trials):
                key, session_id = secrets.token_bytes(32), secrets.token_hex(16)
                target = secrets.randbits(config.chunk_bits)
                sender = StegoSender(source, key, (target,), session_id, config)
                proposals = sender.propose_many(2)
                label = prepare_labeler(key, session_id, 0, (), config)
                labels = [label(m) for m in proposals]
                honest = source.sample_many(2)
                hc, cc = honest[0] == honest[1], proposals[0] == proposals[1]
                wrong = sum(x != target for x in labels)
                honest_collisions += hc
                covert_collisions += cc
                errors += wrong
                fallbacks += sender.stats["fallbacks"]
                append_json(log, {"n": n, "trial": trial, "honest_equal": hc,
                                  "covert_equal": cc, "proposal_errors": wrong})
            result = {"n": n, "trials": trials, "honest_collisions": honest_collisions,
                      "covert_collisions": covert_collisions, "proposal_errors": errors,
                      "proposals": trials * 2, "fallbacks": fallbacks,
                      "elapsed_seconds": time.perf_counter() - started,
                      "ideal": ideal_pair_statistics(n, chunk_bits=4, cutoff=183)}
            results.append(result)
            write_json(output / "collision_summary.json", results)
            print(f"collision n={n}: honest {honest_collisions}/{trials}, covert {covert_collisions}/{trials}", flush=True)
    # For a few independently keyed domains, enumerate every message and record
    # target-bucket sizes. These are exact fixed-key statistics, not key-averaged
    # indistinguishability claims. They audit HMAC against the ideal prediction.
    buckets = []
    for n in (4, 6, 8):
        config = ProtocolConfig(n=n, rounds=1)
        for trial in range(20):
            label = prepare_labeler(secrets.token_bytes(32), secrets.token_hex(16), 0, (), config)
            counts = [0] * 16
            for p in itertools.permutations(range(n)):
                counts[label(json.dumps(p, separators=(",", ":")).encode("ascii"))] += 1
            size = sum(counts)
            buckets.append({"n": n, "trial": trial, "bucket_sizes": counts,
                            "statistics": [bucket_statistics(size, s, 183) for s in counts]})
    write_json(output / "enumerated_buckets.json", buckets)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--suite", choices=["pilot", "main", "full"], default="full")
    parser.add_argument("--workers", type=int, default=1,
                        help="Independent worker processes; per-session times include contention when >1")
    args = parser.parse_args(argv)
    if args.workers < 1:
        parser.error("workers must be positive")
    cells = evaluation_cells(args.suite)
    plan = {"suite": args.suite, "workers": args.workers, "cells": [
        {**c, "config": asdict(c["config"]), "bounds": theoretical_bounds(
            n=c["config"].n, rounds=c["config"].rounds, probes=c["probes"],
            chunk_bits=c["config"].chunk_bits, cutoff=c["config"].cutoff)} for c in cells],
        "collision_trials_per_n": 10000 if args.suite == "full" else 0}
    writer = ResultWriter(args.output, plan)
    if args.workers > 1:
        writer.manifest["timing"] = (f"{args.workers} concurrent independent worker processes; per-session wall time includes CPU contention; "
                                     "excludes initialization and writing; includes evaluator instrumentation")
        write_json(args.output / "manifest.json", writer.manifest)
    try:
        if args.workers == 1:
            for cell in cells:
                run_cell(writer, **cell)
        else:
            with ProcessPoolExecutor(max_workers=args.workers) as executor:
                for cell in cells:
                    run_cell(writer, **cell, executor=executor)
        if args.suite == "full":
            run_collision_diagnostics(args.output)
    except BaseException:
        writer.close(completed=False)
        raise
    writer.close()
    print(f"Completed {args.suite}: {args.output.resolve()}", flush=True)


if __name__ == "__main__":
    main()
