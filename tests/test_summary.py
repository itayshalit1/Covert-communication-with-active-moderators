"""Aggregation checks focus on denominators and artifact regeneration."""

import json
from pathlib import Path
import tempfile
import unittest

from scheduling_channel.summarize import aggregate_metrics, collision_rows, summarize


def record(identifier, *, complete=True, success=True, chunks=32, bit_errors=0, elapsed=1.):
    return {
        "session_id": identifier, "cell": "main_random", "mode": "covert", "policy": "random",
        "n": 20, "rounds": 32, "chunk_bits": 4, "cutoff": 183, "probes": 4,
        "complete": complete, "complete_and_correct": success,
        "delivered_chunks": chunks, "delivered_bits": chunks*4, "chunk_errors": int(bit_errors > 0),
        "bit_errors": bit_errors, "wrong_key_bit_errors": chunks*2,
        "wrong_key_complete_and_correct": False, "wrong_offered_proposals": int(bit_errors > 0),
        "equal_proposal_pairs": 0, "reference_samples": 23424, "prf_evaluations": 23424,
        "proposal_queries": 128, "fallbacks": int(bit_errors > 0),
        "elapsed_seconds": elapsed, "generation_seconds": elapsed*.8,
        "moderation_seconds": elapsed*.1, "mean_delivered_inversions": 90.,
    }


class SummaryTests(unittest.TestCase):
    def test_abort_stays_in_session_denominator(self):
        rows = [record("a"), record("b", complete=False, success=False, chunks=8, bit_errors=2, elapsed=3.)]
        group, = aggregate_metrics(rows)
        self.assertEqual(group["sessions"], 2)
        self.assertEqual(group["successful_sessions"], 1)
        self.assertEqual(group["session_recovery_rate"], .5)
        self.assertEqual(group["delivered_bits"], 160)
        self.assertEqual(group["bit_error_rate_on_delivered"], 2/160)
        self.assertEqual(group["wrong_key_bit_accuracy_on_delivered"], .5)
        self.assertEqual(group["elapsed_seconds_mean"], 2)
        self.assertAlmostEqual(group["elapsed_seconds_p95"], 2.9)
        self.assertEqual(group["mean_delivered_inversions"], 90)

    def test_configuration_mixing_and_duplicates_fail(self):
        one, two = record("a"), record("b")
        two["n"] = 4
        with self.assertRaises(ValueError):
            aggregate_metrics([one, two])
        with self.assertRaises(ValueError):
            aggregate_metrics([one, one])

    def test_collision_intervals_use_pair_count(self):
        honest, covert = collision_rows([{
            "n": 4, "trials": 10, "honest_collisions": 0, "covert_collisions": 5,
            "proposal_errors": 4, "proposals": 20, "elapsed_seconds": .1,
        }])
        self.assertEqual(honest["trials"], 10)
        self.assertAlmostEqual(honest["collision_ci95_high"], 1 - .025**.1)
        self.assertEqual(covert["observed_collision_probability"], .5)
        self.assertEqual(covert["observed_proposal_error_fraction"], .2)

    def test_artifacts_regenerate_without_private_data(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            inputs, outputs = root / "input", root / "output"
            inputs.mkdir()
            manifest = {"status": "complete", "run_id": "test", "plan": {"workers": 4},
                        "timing": "Elapsed session time under four CPU workers."}
            (inputs / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
            (inputs / "metrics.jsonl").write_text(json.dumps(record("a")) + "\n", encoding="utf-8")
            result = summarize(inputs, outputs)
            self.assertEqual(result["session_records"], 1)
            for filename in ("summary.json", "summary.csv", "results.md", "parameter_table.csv", "collision_table.csv"):
                self.assertTrue((outputs / filename).is_file())
            self.assertIn("Independent frozen-state collision trials", (outputs / "results.md").read_text(encoding="utf-8"))
            self.assertIn("4 workers concurrently", (outputs / "results.md").read_text(encoding="utf-8"))
            self.assertNotIn("measured sequentially", (outputs / "results.md").read_text(encoding="utf-8"))
            self.assertEqual(result["workers"], 4)
            self.assertEqual([row["cutoff"] for row in result["parameter_table"]], [17, 41, 183, 747, 3005])
            manifest["plan"]["workers"] = 1
            manifest["timing"] = "Sequential elapsed session time."
            (inputs / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
            summarize(inputs, outputs)
            self.assertIn("measured sequentially with one worker", (outputs / "results.md").read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
