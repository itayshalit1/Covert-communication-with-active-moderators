"""Build and verify a publication archive without including private replay data.

The allowlist is deliberately narrower than ``git archive`` or a recursive ZIP
of the working directory.  It includes reviewed source, documentation, final
figures/reports, and named public evaluation files.  It never includes virtual
environments, private keys/challenges, pilot records, or temporary files.

JSON/JSONL data are parsed before they are archived.  Private field names are
rejected recursively, including in duplicate-object-key values.  Error messages
identify only the filename and field name, never any private value.
"""

from __future__ import annotations

import argparse
import hashlib
import io
import json
import os
from pathlib import Path, PurePosixPath
import tempfile
import zipfile

ARCHIVE_ROOT = "scheduling_experiment"
ROOT_FILES = frozenset({
    "README.md", "pyproject.toml", ".gitignore", "requirements-plotting-lock.txt",
})
RESULT_FILES = frozenset({
    "manifest.json", "metrics.jsonl", "public_views.jsonl", "collision_trials.jsonl",
    "collision_summary.json", "enumerated_buckets.json", "audit.json",
})
ARTIFACT_SUFFIXES = frozenset({".csv", ".tsv", ".png", ".pdf", ".svg", ".md", ".json"})
REPORT_PDFS = frozenset({"main.pdf", "implementation.pdf"})
EXCLUDED_PARTS = frozenset({
    ".venv", "venv", "private_results", "__pycache__", ".pytest_cache", ".git",
    "tmp", "temp", "pilot", "private", "evaluator_only", "node_modules",
})
PRIVATE_FIELDS = frozenset({
    "key_hex", "wrong_key_hex", "challenge", "decoded", "wrong_key_decoded", "proposal_labels",
})
MANIFEST_NAME = f"{ARCHIVE_ROOT}/MANIFEST.sha256"


def _allowed(relative: PurePosixPath) -> bool:
    """One auditable allowlist, shared by collection and post-write validation."""
    parts = relative.parts
    if not parts or any(p in ("", ".", "..") or p.lower() in EXCLUDED_PARTS for p in parts):
        return False
    if len(parts) == 1:
        return parts[0] in ROOT_FILES
    if len(parts) == 2 and parts[0] in {"scheduling_channel", "tests"}:
        return relative.suffix == ".py"
    if len(parts) == 2 and parts[0] == "docs":
        return relative.suffix == ".md"
    if len(parts) == 2 and parts[0] == "report":
        return relative.suffix == ".tex" or parts[1] in REPORT_PDFS or parts[1] == "implementation.md"
    if parts[0] == "artifacts":
        return relative.suffix in ARTIFACT_SUFFIXES or parts == ("artifacts", "test_results.txt")
    if len(parts) == 3 and parts[0] == "results" and parts[1] in {"evaluation", "timing"}:
        return parts[2] in RESULT_FILES
    return False


def _is_link(path: Path) -> bool:
    """Reject directory junctions too, when this Python version exposes them."""
    is_junction = getattr(path, "is_junction", None)
    return path.is_symlink() or (is_junction is not None and is_junction())


def _checked_file(path: Path, project: Path) -> Path:
    relative = path.relative_to(project)
    current = project
    for part in relative.parts:
        current = current / part
        if _is_link(current):
            raise ValueError(f"Publication candidate is a symbolic link or junction: {relative.as_posix()}")
    resolved = path.resolve(strict=True)
    if not resolved.is_relative_to(project):
        raise ValueError(f"Publication candidate resolves outside the project: {relative.as_posix()}")
    if not resolved.is_file():
        raise ValueError(f"Publication candidate is not a regular file: {relative.as_posix()}")
    return resolved


def _candidates(project: Path) -> list[tuple[PurePosixPath, Path]]:
    candidates: list[tuple[PurePosixPath, Path]] = []

    def add(path: Path) -> None:
        relative = PurePosixPath(path.relative_to(project).as_posix())
        if _allowed(relative):
            candidates.append((relative, _checked_file(path, project)))

    for name in sorted(ROOT_FILES):
        path = project / name
        if path.exists() or path.is_symlink():
            add(path)
    for name in ("scheduling_channel", "tests", "docs", "report"):
        directory = project / name
        if _is_link(directory):
            raise ValueError(f"Publication directory is a symbolic link or junction: {name}")
        if directory.is_dir():
            for path in directory.iterdir():
                if path.is_file() or path.is_symlink():
                    add(path)
    artifacts = project / "artifacts"
    if _is_link(artifacts):
        raise ValueError("Publication directory is a symbolic link or junction: artifacts")
    if artifacts.is_dir():
        for directory, dirs, files in os.walk(artifacts, followlinks=False):
            # Excluded trees are never entered or packaged.  Any remaining
            # symlink/junction is rejected rather than silently dereferenced.
            dirs[:] = [name for name in dirs if name.lower() not in EXCLUDED_PARTS]
            for name in dirs:
                if _is_link(Path(directory) / name):
                    raise ValueError("Publication artifact directory is a symbolic link or junction")
            for name in files:
                add(Path(directory) / name)
    results = project / "results"
    if _is_link(results):
        raise ValueError("Publication directory is a symbolic link or junction: results")
    for run_name in ("evaluation", "timing"):
        directory = results / run_name
        if _is_link(directory):
            raise ValueError(f"Publication result directory is a symbolic link or junction: {run_name}")
        if directory.is_dir():
            for name in sorted(RESULT_FILES):
                path = directory / name
                if path.exists() or path.is_symlink():
                    add(path)
    return sorted(candidates, key=lambda entry: entry[0].as_posix())


class _PrivateFieldError(ValueError):
    pass


def _checked_object(pairs):
    # object_pairs_hook is invoked for every nested object and sees duplicate
    # fields before a later duplicate could overwrite a sensitive value.
    result = {}
    for key, value in pairs:
        if key in PRIVATE_FIELDS:
            raise _PrivateFieldError(key)
        if key in result:
            raise ValueError("duplicate JSON field")
        result[key] = value
    return result


def _reject_constant(value):
    raise ValueError("non-finite JSON numeric literal")


def _check_public_data(relative: PurePosixPath, data: bytes) -> None:
    if relative.suffix not in {".json", ".jsonl"}:
        return

    def parse(text, line=None):
        location = relative.as_posix() + (f" line {line}" if line is not None else "")
        try:
            return json.loads(text, object_pairs_hook=_checked_object, parse_constant=_reject_constant)
        except _PrivateFieldError as exc:
            raise ValueError(f"Private field {exc.args[0]!r} found in publication data: {location}") from None
        except (ValueError, UnicodeDecodeError, RecursionError):
            raise ValueError(f"Invalid or ambiguous JSON publication data: {location}") from None

    if relative.suffix == ".json":
        parse(data)
    else:
        for line_number, line in enumerate(io.BytesIO(data), 1):
            if not line.strip():
                raise ValueError(f"Blank JSONL record in {relative.as_posix()} line {line_number}")
            parse(line, line_number)


def verify_archive(archive_path: Path) -> dict:
    """Verify CRCs, exact entry names, allowlist, private fields, and SHA-256s."""
    with zipfile.ZipFile(archive_path, "r") as archive:
        names = archive.namelist()
        if len(names) != len(set(names)):
            raise ValueError("Archive contains duplicate entries")
        if MANIFEST_NAME not in names:
            raise ValueError("Archive has no SHA-256 manifest")
        bad_crc = archive.testzip()
        if bad_crc is not None:
            raise ValueError("Archive CRC verification failed")
        expected = {}
        for line in archive.read(MANIFEST_NAME).decode("ascii").splitlines():
            digest, separator, name = line.partition("  ")
            if not separator or len(digest) != 64 or any(c not in "0123456789abcdef" for c in digest):
                raise ValueError("Archive manifest has an invalid entry")
            if name in expected:
                raise ValueError("Archive manifest contains duplicate entries")
            expected[name] = digest
        payload_names = set(names) - {MANIFEST_NAME}
        if payload_names != set(expected):
            raise ValueError("Archive entries do not match the SHA-256 manifest")
        for name in sorted(payload_names):
            path = PurePosixPath(name)
            if ("\\" in name or path.as_posix() != name or path.is_absolute() or len(path.parts) < 2
                    or path.parts[0] != ARCHIVE_ROOT):
                raise ValueError("Archive contains an invalid entry name")
            relative = PurePosixPath(*path.parts[1:])
            if not _allowed(relative):
                raise ValueError(f"Archive contains a nonallowlisted entry: {relative.as_posix()}")
            info = archive.getinfo(name)
            if info.is_dir() or ((info.external_attr >> 16) & 0o170000) == 0o120000:
                raise ValueError("Archive contains a directory or symbolic-link entry")
            data = archive.read(name)
            if hashlib.sha256(data).hexdigest() != expected[name]:
                raise ValueError(f"Archive SHA-256 verification failed: {relative.as_posix()}")
            _check_public_data(relative, data)
    return {"verified": True, "payload_files": len(expected), "archive_entries": len(names)}


def build_archive(project: Path, output: Path) -> dict:
    """Write an independently verified ZIP atomically, returning a small summary.

    ``output`` must be outside the project so that a future collection cannot
    accidentally include an earlier archive. Existing outputs are refused; use
    a new filename for a new publication snapshot.
    """
    supplied_project = Path(project).absolute()
    if _is_link(supplied_project):
        raise ValueError("Project root must not be a symbolic link or junction")
    project = supplied_project.resolve(strict=True)
    if not project.is_dir():
        raise ValueError("Project root must be a directory")
    output = Path(output).absolute()
    if _is_link(output):
        raise ValueError("Archive output must not be a symbolic link or junction")
    output = output.resolve(strict=False)
    if output.is_relative_to(project):
        raise ValueError("Archive output must be outside the project")
    if output.exists():
        raise ValueError("Archive output already exists; choose a new filename")
    candidates = _candidates(project)
    if not candidates:
        raise ValueError("Project contains no publication candidates")
    output.parent.mkdir(parents=True, exist_ok=True)
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(prefix="scheduling_publication_", suffix=".zip.tmp",
                                         dir=output.parent, delete=False) as handle:
            temporary = Path(handle.name)
        hashes = {}
        uncompressed_bytes = 0
        with zipfile.ZipFile(temporary, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as archive:
            for relative, path in candidates:
                # Scan exactly the bytes that are added, avoiding a second read
                # of a possibly changed publication file between scan and ZIP.
                data = path.read_bytes()
                _check_public_data(relative, data)
                name = f"{ARCHIVE_ROOT}/{relative.as_posix()}"
                hashes[name] = hashlib.sha256(data).hexdigest()
                archive.writestr(name, data)
                uncompressed_bytes += len(data)
            manifest = "".join(f"{digest}  {name}\n" for name, digest in sorted(hashes.items()))
            archive.writestr(MANIFEST_NAME, manifest.encode("ascii"))
        verification = verify_archive(temporary)
        # Refuse replacement even if a file appeared after the initial check.
        # The unique temporary archive has already passed every verification.
        if output.exists():
            raise ValueError("Archive output appeared during packaging; choose a new filename")
        temporary.rename(output)
        temporary = None
        return {
            "output": str(output),
            **verification,
            "uncompressed_payload_bytes": uncompressed_bytes,
            "archive_bytes": output.stat().st_size,
            "archive_sha256": hashlib.sha256(output.read_bytes()).hexdigest(),
            "private_data_scan": "passed",
        }
    finally:
        if temporary is not None and temporary.exists():
            temporary.unlink()


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--project", type=Path, default=Path(__file__).resolve().parents[1])
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args(argv)
    print(json.dumps(build_archive(args.project, args.output), indent=2))


if __name__ == "__main__":
    main()
