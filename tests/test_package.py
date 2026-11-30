"""Publication packaging checks use isolated fake projects, never real results."""

import hashlib
import json
from pathlib import Path
import tempfile
import unittest
import zipfile

from scheduling_channel.package import build_archive, verify_archive


class PackageTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.root = Path(self.temporary.name)
        self.project = self.root / "project"
        self.project.mkdir()
        self.output = self.root / "publication.zip"

    def tearDown(self):
        self.temporary.cleanup()

    def write(self, relative, data):
        path = self.project / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(data, encoding="utf-8")
        return path

    def test_allowlist_manifest_hashes_and_private_directory_exclusions(self):
        self.write("README.md", "Public project\n")
        self.write("scheduling_channel/core.py", "# challenge and key_hex are code identifiers\n")
        self.write("tests/test_core.py", "# Test fixtures may name private fields.\n")
        self.write("docs/method.md", "Method\n")
        self.write("report/main.tex", "Report source\n")
        self.write("report/main.pdf", "stand-in bytes\n")
        self.write("report/implementation.md", "Readable report companion\n")
        self.write("artifacts/test_results.txt", "Final test log\n")
        self.write("artifacts/evaluation/summary.json", '{"successes":12}\n')
        self.write("results/evaluation/manifest.json", '{"status":"complete"}\n')
        self.write("results/evaluation/metrics.jsonl", '{"bit_errors":0}\n')
        self.write("results/timing/metrics.jsonl", '{"elapsed_seconds":1}\n')
        self.write("private_results/session/replay.jsonl", '{"key_hex":"must stay private"}\n')
        self.write("results/pilot/metrics.jsonl", '{"challenge":"excluded pilot"}\n')
        self.write("artifacts/pilot/summary.json", '{"challenge":"excluded artifact pilot"}\n')
        self.write("results/evaluation/replay.jsonl", '{"challenge":"nonallowlisted file"}\n')
        self.write(".venv/secret.py", "excluded environment\n")
        self.write("scheduling_channel/__pycache__/core.pyc", "excluded cache\n")
        self.write("report/main.log", "excluded log\n")
        self.write("report/draft.pdf", "excluded draft PDF\n")
        self.write("report/draft.md", "excluded draft Markdown\n")
        self.write("artifacts/debug.txt", "excluded arbitrary text\n")
        summary = build_archive(self.project, self.output)
        self.assertTrue(summary["verified"])
        self.assertEqual(summary["payload_files"], 12)
        self.assertEqual(summary["private_data_scan"], "passed")
        self.assertEqual(summary["archive_sha256"], hashlib.sha256(self.output.read_bytes()).hexdigest())
        with zipfile.ZipFile(self.output) as archive:
            names = archive.namelist()
            self.assertEqual(len(names), 13)
            self.assertTrue(all(name.startswith("scheduling_experiment/") for name in names))
            self.assertFalse(any("private_results" in name or "/pilot/" in name or "replay.jsonl" in name for name in names))
            manifest = archive.read("scheduling_experiment/MANIFEST.sha256").decode()
            for line in manifest.splitlines():
                expected, name = line.split("  ", 1)
                self.assertEqual(hashlib.sha256(archive.read(name)).hexdigest(), expected)
        self.assertEqual(verify_archive(self.output)["payload_files"], 12)

    def test_nested_private_fields_are_rejected_without_exposing_values(self):
        for field in ("key_hex", "wrong_key_hex", "challenge", "decoded", "wrong_key_decoded", "proposal_labels"):
            with self.subTest(field=field):
                self.write("artifacts/summary.json", json.dumps({"outer": [{"inner": {field: "SECRET_VALUE"}}]}))
                with self.assertRaises(ValueError) as error:
                    build_archive(self.project, self.output)
                self.assertIn(field, str(error.exception))
                self.assertNotIn("SECRET_VALUE", str(error.exception))
                self.assertFalse(self.output.exists())
                self.assertEqual(list(self.root.glob("*.tmp")), [])

    def test_duplicate_keys_cannot_hide_a_private_object(self):
        self.write("results/evaluation/metrics.jsonl", '{"nested":{"key_hex":"SECRET_VALUE"},"nested":{}}\n')
        with self.assertRaises(ValueError) as error:
            build_archive(self.project, self.output)
        self.assertNotIn("SECRET_VALUE", str(error.exception))
        self.assertFalse(self.output.exists())

    def test_invalid_json_and_blank_jsonl_records_are_rejected(self):
        path = self.write("results/evaluation/metrics.jsonl", '{"x":NaN}\n')
        with self.assertRaises(ValueError):
            build_archive(self.project, self.output)
        path.write_text('{"x":1}\n\n', encoding="utf-8")
        with self.assertRaises(ValueError):
            build_archive(self.project, self.output)

    def test_public_candidate_symlink_is_rejected_when_supported(self):
        target = self.root / "outside.py"
        target.write_text("outside bytes", encoding="utf-8")
        directory = self.project / "scheduling_channel"
        directory.mkdir()
        try:
            (directory / "linked.py").symlink_to(target)
        except (OSError, NotImplementedError):
            self.skipTest("This environment does not permit creating symbolic links")
        with self.assertRaisesRegex(ValueError, "symbolic link|outside"):
            build_archive(self.project, self.output)

    def test_output_inside_project_or_existing_output_is_refused(self):
        self.write("README.md", "public\n")
        with self.assertRaisesRegex(ValueError, "outside"):
            build_archive(self.project, self.project / "package.zip")
        self.output.write_bytes(b"existing")
        with self.assertRaisesRegex(ValueError, "already exists"):
            build_archive(self.project, self.output)
        self.assertEqual(self.output.read_bytes(), b"existing")

    def test_modified_archive_content_fails_hash_verification(self):
        self.write("README.md", "public\n")
        build_archive(self.project, self.output)
        altered = self.root / "altered.zip"
        with zipfile.ZipFile(self.output) as original, zipfile.ZipFile(altered, "w") as replacement:
            for name in original.namelist():
                data = original.read(name)
                replacement.writestr(name, b"changed" if name.endswith("README.md") else data)
        with self.assertRaisesRegex(ValueError, "SHA-256"):
            verify_archive(altered)

    def test_archive_paths_cannot_use_aliases_or_escape_the_root(self):
        data = b"public"
        digest = hashlib.sha256(data).hexdigest()
        for name in ("scheduling_experiment//README.md", "scheduling_experiment/../README.md",
                     "/scheduling_experiment/README.md", "scheduling_experiment\\README.md"):
            with self.subTest(name=name):
                with zipfile.ZipFile(self.output, "w") as archive:
                    archive.writestr(name, data)
                    archive.writestr("scheduling_experiment/MANIFEST.sha256", f"{digest}  {name}\n")
                with self.assertRaises(ValueError):
                    verify_archive(self.output)


if __name__ == "__main__":
    unittest.main()
