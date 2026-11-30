"""Separate sequential timing study, without concurrent evaluation workers.

Run after the main evaluation has finished. Each block interleaves the three
policies in random order, and each pair randomizes honest/covert execution order.
Three unreported warm-up sessions run before the measured trials. Fresh secrets
and source randomness are used throughout; these sessions are never pooled into
the main reliability sample.
"""

from __future__ import annotations

import argparse
from dataclasses import asdict
from pathlib import Path
import random

from .analysis import theoretical_bounds
from .experiment import ResultWriter, run_session, run_trial
from .protocol import ProtocolConfig


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--trials", type=int, default=30)
    args = parser.parse_args(argv)
    if args.trials < 1:
        parser.error("trials must be positive")
    config = ProtocolConfig()
    policies = [("forward", 1), ("random", 4), ("ordering", 4)]
    cells = [{"cell": f"timing_{policy}", "config": asdict(config), "probes": probes,
              "policy": policy, "trials": args.trials,
              "bounds": theoretical_bounds(probes=probes)} for policy, probes in policies]
    writer = ResultWriter(args.output, {"suite": "timing", "workers": 1, "cells": cells,
                                       "warmup_covert_sessions_excluded": 3,
                                       "interleaved_policies": True, "collision_trials_per_n": 0})
    try:
        for policy, probes in policies:
            run_session(mode="covert", config=config, probes=probes, policy=policy)
        rng = random.SystemRandom()
        for trial in range(args.trials):
            order = list(policies)
            rng.shuffle(order)
            for policy, probes in order:
                for record in run_trial((f"timing_{policy}", config, probes, policy, trial)):
                    writer.record(*record)
            if trial == 0 or (trial + 1) % 5 == 0:
                print(f"Sequential timing: {trial + 1}/{args.trials} blocks", flush=True)
    except BaseException:
        writer.close(completed=False)
        raise
    writer.close()
    print(f"Sequential timing completed: {args.output.resolve()}", flush=True)


if __name__ == "__main__":
    main()
