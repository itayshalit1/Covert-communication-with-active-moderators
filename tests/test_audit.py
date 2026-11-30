"""Audit checks reject incomplete or altered diagnostic and session records."""

from __future__ import annotations

import copy
import json
import math
from pathlib import Path
import random
import tempfile
import unittest

from scheduling_channel.analysis import ideal_pair_statistics
from scheduling_channel.audit import audit_diagnostics, audit_session
from scheduling_channel.experiment import run_session
from scheduling_channel.protocol import ProtocolConfig
from scheduling_channel.source import UniformPermutationSource


def conditional_fixture(support, size):
    """Direct formula, separate from the production bucket-statistics helper."""
    error = (1 - size / support) ** 183
    collision = (1 / support if size in (0, support)
                 else (1 - error) ** 2 / size + error ** 2 / (support - size))
    return {"proposal_error": error, "collision_probability": collision}


class DiagnosticAuditTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.directory = Path(self.temporary.name)
        self.plan = {"collision_trials_per_n": 2}
        self.trials = []
        self.summaries = []
        self.domains = []
        for n in (4, 6, 8):
            self.trials.extend([
                {"n": n, "trial": 0, "honest_equal": False,
                 "covert_equal": True, "proposal_errors": 0},
                {"n": n, "trial": 1, "honest_equal": True,
                 "covert_equal": False, "proposal_errors": 1},
            ])
            self.summaries.append({
                "n": n, "trials": 2, "honest_collisions": 1,
                "covert_collisions": 1, "proposal_errors": 1,
                "proposals": 4, "fallbacks": 1, "elapsed_seconds": .01,
                "ideal": ideal_pair_statistics(n, chunk_bits=4, cutoff=183),
            })
            support = math.factorial(n)
            quotient, remainder = divmod(support, 16)
            sizes = [quotient + (label < remainder) for label in range(16)]
            statistics = [conditional_fixture(support, size) for size in sizes]
            for trial in range(20):
                self.domains.append({"n": n, "trial": trial, "bucket_sizes": sizes[:],
                                     "statistics": copy.deepcopy(statistics)})

    def write_records(self):
        (self.directory / "collision_trials.jsonl").write_text(
            "".join(json.dumps(row) + "\n" for row in self.trials), encoding="utf-8")
        for name, records in (("collision_summary.json", self.summaries),
                              ("enumerated_buckets.json", self.domains)):
            (self.directory / name).write_text(json.dumps(records), encoding="utf-8")

    def audit(self):
        self.write_records()
        return audit_diagnostics(self.directory, self.plan)

    def test_complete_diagnostic_records_have_checked_totals(self):
        self.assertEqual(self.audit(), {"collision_trials": 6, "enumerated_bucket_domains": 60})

    def test_consistent_truncation_is_rejected_against_plan(self):
        self.trials.pop()
        self.summaries[-1].update(trials=1, honest_collisions=0, proposal_errors=0,
                                  proposals=2, fallbacks=0)
        with self.assertRaisesRegex(AssertionError, "matrix is incomplete"):
            self.audit()

    def test_duplicate_trial_is_rejected(self):
        self.trials[-1] = self.trials[-2].copy()
        with self.assertRaisesRegex(AssertionError, "duplicate diagnostic trial"):
            self.audit()

    def test_summary_must_equal_recorded_events(self):
        self.summaries[0]["covert_collisions"] += 1
        with self.assertRaisesRegex(AssertionError, "aggregate differs"):
            self.audit()

    def test_equal_proposals_cannot_have_one_decoding_error(self):
        self.trials[0]["proposal_errors"] = 1
        with self.assertRaisesRegex(AssertionError, "identical proposals"):
            self.audit()

    def test_bucket_sizes_must_partition_support(self):
        self.domains[0]["bucket_sizes"][0] += 1
        with self.assertRaisesRegex(AssertionError, "partition n!"):
            self.audit()

    def test_bucket_calculation_is_recomputed(self):
        self.domains[-1]["statistics"][0]["collision_probability"] += .01
        with self.assertRaisesRegex(AssertionError, "calculation differs"):
            self.audit()

    def test_ideal_calculation_is_recomputed(self):
        self.summaries[0]["ideal"]["covert_collision_probability"] += .01
        with self.assertRaisesRegex(AssertionError, "calculation differs"):
            self.audit()

    def test_missing_enumerated_domain_is_rejected(self):
        self.domains.pop()
        with self.assertRaisesRegex(AssertionError, "domain matrix is incomplete"):
            self.audit()

    def test_nonfinite_duration_is_rejected(self):
        self.summaries[0]["elapsed_seconds"] = float("nan")
        with self.assertRaisesRegex(AssertionError, "invalid diagnostic duration"):
            self.audit()

    def test_no_diagnostics_required_for_main_or_pilot(self):
        self.assertEqual(audit_diagnostics(self.directory, {"collision_trials_per_n": 0}),
                         {"collision_trials": 0, "enumerated_bucket_domains": 0})


class SessionAuditTests(unittest.TestCase):
    def records(self):
        return run_session(mode="honest", config=ProtocolConfig(n=4, rounds=2, chunk_bits=2, cutoff=4),
                           probes=1, policy="forward", source=UniformPermutationSource(4, random.Random(19).randrange),
                           key=b"k" * 32, wrong_key=b"w" * 32, challenge=(1, 2), session_id="audit-fixture")

    def test_unknown_mode_is_not_treated_as_honest(self):
        records = self.records()
        records[2]["mode"] = "unrecognized"
        with self.assertRaisesRegex(AssertionError, "unknown experimental mode"):
            audit_session(*records)

    def test_inversion_measurement_must_match_delivered_schedules(self):
        records = self.records()
        audit_session(*records)
        records[2]["mean_delivered_inversions"] += 1
        with self.assertRaisesRegex(AssertionError, "mean_delivered_inversions"):
            audit_session(*records)


if __name__ == "__main__":
    unittest.main()
