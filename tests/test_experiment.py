"""Integration checks of real records, controls, aborts, and independent replay."""

import copy
import random
import unittest
from dataclasses import asdict
from concurrent.futures import ProcessPoolExecutor

from scheduling_channel.audit import audit_plan, audit_session
from scheduling_channel.experiment import run_session, run_trial
from scheduling_channel.moderators import ForwardModerator
from scheduling_channel.protocol import ProtocolConfig
from scheduling_channel.source import UniformPermutationSource


class ExperimentTests(unittest.TestCase):
    def execute(self, mode="covert", **changes):
        args = dict(mode=mode, config=ProtocolConfig(n=8, rounds=4, chunk_bits=3, cutoff=80),
                    probes=4, policy="ordering", source=UniformPermutationSource(8, random.Random(42).randrange),
                    key=bytes(range(32)), wrong_key=bytes(reversed(range(32))),
                    challenge=[2, 7, 0, 5], session_id="integration")
        args.update(changes)
        return run_session(**args)

    def test_real_records_replay_and_fixed_work(self):
        public, private, metrics = self.execute()
        self.assertTrue(metrics["complete_and_correct"])
        self.assertEqual(metrics["reference_samples"], 4 * 4 * 80)
        self.assertEqual(audit_session(public, private, metrics)["proposals"], 16)

    def test_honest_public_outputs_ignore_secret_changes(self):
        first = self.execute("honest")
        second = self.execute("honest", key=b"k" * 32, challenge=[0, 0, 0, 0])
        self.assertEqual(first[0], second[0])
        self.assertEqual(first[2]["reference_samples"], 16)
        self.assertEqual(first[2]["prf_evaluations"], 0)
        audit_session(*first)

    def test_replay_detects_corrupted_label_and_extra_public_field(self):
        records = self.execute()
        damaged = copy.deepcopy(records)
        damaged[1]["slots"][0]["proposal_labels"][0] ^= 1
        with self.assertRaises(AssertionError):
            audit_session(*damaged)
        damaged = copy.deepcopy(records)
        damaged[0]["challenge"] = [1, 2, 3, 4]
        with self.assertRaises(AssertionError):
            audit_session(*damaged)

    def test_abort_is_incomplete_not_dropped(self):
        class Abort:
            def select(self, proposals):
                return None
        public, private, metrics = self.execute(policy="random", moderator=Abort())
        self.assertFalse(metrics["complete"])
        self.assertFalse(metrics["complete_and_correct"])
        self.assertEqual(metrics["delivered_bits"], 0)
        self.assertEqual(metrics["proposal_queries"], 4)
        audit_session(public, private, metrics)

    def test_invalid_moderator_index_is_rejected(self):
        class Invalid:
            def select(self, proposals):
                return -1
        with self.assertRaises(ValueError):
            self.execute(moderator=Invalid())

    def test_forward_session_is_independently_auditable(self):
        records = self.execute(policy="forward", probes=1, moderator=ForwardModerator())
        audit_session(*records)

    def test_plan_audit_rejects_truncation_and_duplicates(self):
        config = ProtocolConfig(n=4, rounds=1, chunk_bits=1, cutoff=4)
        records = run_trial(("test", config, 1, "forward", 0))
        rows = [r[2] for r in records]
        plan = {"cells": [{"cell": "test", "config": asdict(config), "probes": 1,
                            "policy": "forward", "trials": 1}]}
        audit_plan(plan, rows)
        with self.assertRaises(AssertionError):
            audit_plan(plan, rows[:1])
        with self.assertRaises(AssertionError):
            audit_plan(plan, rows + rows[:1])

    def test_spawned_workers_produce_independent_auditable_sessions(self):
        config = ProtocolConfig(n=4, rounds=1, chunk_bits=1, cutoff=4)
        tasks = [("parallel", config, 1, "forward", t) for t in range(2)]
        with ProcessPoolExecutor(max_workers=2) as executor:
            pairs = list(executor.map(run_trial, tasks))
        records = [record for pair in pairs for record in pair]
        self.assertEqual(len({r[0]["session_id"] for r in records}), 4)
        self.assertEqual(len({r[1]["key_hex"] for r in records}), 4)
        for record in records:
            audit_session(*record)


if __name__ == "__main__":
    unittest.main()
