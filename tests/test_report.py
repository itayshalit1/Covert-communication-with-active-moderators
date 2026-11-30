"""Report provenance checks reject stale audits even when session counts agree."""

import hashlib
import json
from pathlib import Path
import tempfile
import unittest

from scheduling_channel.audit import PUBLIC_AUDIT_FILES, public_input_hashes
from scheduling_channel.write_report import load_verified_summary


class ReportProvenanceTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)
        self.results = self.root / "results"
        self.artifacts = self.root / "artifacts"
        self.results.mkdir()
        self.artifacts.mkdir()
        self.manifest = {
            "run_id": "independent-test-run", "status": "complete",
            "plan": {"suite": "full", "collision_trials_per_n": 10000, "workers": 1},
            "timing": "sequential benchmark",
        }
        self.write_json(self.results / "manifest.json", self.manifest)
        for filename in PUBLIC_AUDIT_FILES[1:]:
            (self.results / filename).write_text("[]\n" if filename.endswith(".json") else "{}\n", encoding="utf-8")
        self.audit = {
            "passed": True, "run_id": self.manifest["run_id"], "sessions": 2,
            "collision_trials": 30000, "enumerated_bucket_domains": 60,
            "input_sha256": public_input_hashes(self.results),
        }
        self.summary = {
            "run_status": "complete", "run_id": self.manifest["run_id"], "session_records": 2,
            "groups": [{"cell": "main_random", "mode": mode, "sessions": 1}
                       for mode in ("honest", "covert")],
            "input_sha256": {name: self.audit["input_sha256"][name]
                             for name in ("manifest.json", "metrics.jsonl", "collision_summary.json")},
        }
        self.save_attestations()

    @staticmethod
    def write_json(path, value):
        path.write_text(json.dumps(value) + "\n", encoding="utf-8")

    def save_attestations(self):
        self.write_json(self.results / "audit.json", self.audit)
        self.write_json(self.artifacts / "summary.json", self.summary)

    def test_valid_matching_public_hashes_and_identity_are_accepted(self):
        summary, manifest = load_verified_summary(self.artifacts, self.results)
        self.assertEqual(summary, self.summary)
        self.assertEqual(manifest, self.manifest)

    def test_audit_from_another_run_is_rejected_even_with_matching_counts(self):
        self.audit["run_id"] = "different-run-with-two-sessions"
        self.save_attestations()
        with self.assertRaisesRegex(ValueError, "Audit and source run IDs differ"):
            load_verified_summary(self.artifacts, self.results)

    def test_regenerated_summary_cannot_make_an_old_audit_current(self):
        path = self.results / "metrics.jsonl"
        path.write_text('{"changed":true}\n', encoding="utf-8")
        self.summary["input_sha256"][path.name] = hashlib.sha256(path.read_bytes()).hexdigest()
        self.save_attestations()
        with self.assertRaisesRegex(ValueError, "Audit is stale.*metrics.jsonl"):
            load_verified_summary(self.artifacts, self.results)

    def test_changes_to_transcripts_or_diagnostics_invalidate_audit(self):
        for filename in ("public_views.jsonl", "collision_trials.jsonl", "enumerated_buckets.json"):
            with self.subTest(filename=filename):
                path = self.results / filename
                original = path.read_bytes()
                path.write_bytes(original + b" ")
                with self.assertRaisesRegex(ValueError, "Audit is stale"):
                    load_verified_summary(self.artifacts, self.results)
                path.write_bytes(original)

    def test_missing_audit_provenance_or_required_files_is_rejected(self):
        del self.audit["input_sha256"]["public_views.jsonl"]
        self.save_attestations()
        with self.assertRaisesRegex(ValueError, "Audit lacks required"):
            load_verified_summary(self.artifacts, self.results)
        self.audit["input_sha256"] = public_input_hashes(self.results)
        self.save_attestations()
        (self.results / "collision_trials.jsonl").unlink()
        with self.assertRaisesRegex(ValueError, "Required audited public inputs are missing"):
            load_verified_summary(self.artifacts, self.results)

    def test_summary_and_audit_must_use_the_same_source_digests(self):
        self.summary["input_sha256"]["metrics.jsonl"] = "0" * 64
        self.save_attestations()
        with self.assertRaisesRegex(ValueError, "Summary and audit source hashes differ"):
            load_verified_summary(self.artifacts, self.results)

    def test_public_hash_snapshot_never_reads_private_replay(self):
        private = self.results / "private_results"
        private.mkdir()
        (private / "replay.jsonl").write_text('{"key_hex":"not public"}\n', encoding="utf-8")
        self.assertEqual(set(public_input_hashes(self.results)), set(PUBLIC_AUDIT_FILES))
        self.assertEqual(public_input_hashes(self.results), self.audit["input_sha256"])

    def test_timing_without_diagnostics_still_requires_transcript_hash(self):
        self.manifest["plan"] = {"suite": "timing", "workers": 1, "collision_trials_per_n": 0}
        self.write_json(self.results / "manifest.json", self.manifest)
        for filename in PUBLIC_AUDIT_FILES[3:]:
            (self.results / filename).unlink()
        self.audit["input_sha256"] = public_input_hashes(self.results)
        self.summary["input_sha256"] = {name: self.audit["input_sha256"][name]
                                        for name in ("manifest.json", "metrics.jsonl")}
        self.save_attestations()
        load_verified_summary(self.artifacts, self.results, timing=True)
        (self.results / "public_views.jsonl").write_text('{"changed":true}\n', encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "Audit is stale.*public_views.jsonl"):
            load_verified_summary(self.artifacts, self.results, timing=True)


if __name__ == "__main__":
    unittest.main()
