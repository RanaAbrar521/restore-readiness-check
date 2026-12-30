"""Producer/consumer size boundaries for real UTF-8 manifest files."""

from __future__ import annotations

import contextlib
import copy
import io
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from restore_readiness_check import core
from restore_readiness_check.__main__ import main
from restore_readiness_check.reporting import json_text


class ManifestLimitTests(unittest.TestCase):
    def setUp(self):
        workspace = tempfile.TemporaryDirectory()
        self.addCleanup(workspace.cleanup)
        self.base = Path(workspace.name)
        self.root = self.base / "source"
        self.root.mkdir()
        (self.root / "example.txt").write_bytes(b"synthetic fixture\n")

    def invoke(self, arguments):
        stdout, stderr = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(stdout), contextlib.redirect_stderr(stderr):
            code = main(arguments)
        return code, stdout.getvalue(), stderr.getvalue()

    def paths(self):
        return {path.relative_to(self.base) for path in self.base.rglob("*")}

    def test_generated_manifest_keeps_existing_format_and_round_trips(self):
        document = core.scan_directory(self.root)
        before = copy.deepcopy(document)
        first = core.serialize_manifest(document)
        self.assertEqual(first, json_text(document))
        self.assertEqual(first, core.serialize_manifest(document))
        self.assertEqual(document, before)
        target = self.base / "manifest.json"
        target.write_bytes(first.encode("utf-8"))
        self.assertEqual(core.load_manifest(target), document)

    def test_exact_utf8_byte_limit_is_accepted_by_writer_and_reader(self):
        document = core.scan_directory(self.root)
        expected = json_text(document).encode("utf-8")
        target = self.base / "manifest.json"
        with patch.object(core, "MAX_MANIFEST_BYTES", len(expected)):
            encoded = core.serialize_manifest(document).encode("utf-8")
            self.assertEqual(encoded, expected)
            target.write_bytes(encoded)
            self.assertEqual(core.load_manifest(target), document)

    def test_trailing_newline_counts_toward_the_limit(self):
        document = core.scan_directory(self.root)
        expected = json_text(document).encode("utf-8")
        self.assertTrue(expected.endswith(b"\n"))
        # Everything before the final newline fits, but the whole file does not.
        with patch.object(core, "MAX_MANIFEST_BYTES", len(expected) - 1):
            with self.assertRaises(core.ValidationError):
                core.serialize_manifest(document)

    def test_non_ascii_paths_use_encoded_bytes_instead_of_character_count(self):
        (self.root / "example.txt").rename(self.root / "résumé-資料.txt")
        document = core.scan_directory(self.root)
        text = json_text(document)
        byte_count = len(text.encode("utf-8"))
        self.assertGreater(byte_count, len(text))
        with patch.object(core, "MAX_MANIFEST_BYTES", len(text)):
            with self.assertRaises(core.ValidationError):
                core.serialize_manifest(document)
        with patch.object(core, "MAX_MANIFEST_BYTES", byte_count):
            serialized = core.serialize_manifest(document)
            self.assertIn("résumé-資料.txt", serialized)
            target = self.base / "unicode-manifest.json"
            target.write_bytes(serialized.encode("utf-8"))
            self.assertEqual(core.load_manifest(target), document)

    def test_serializer_validates_and_canonicalizes_without_mutation(self):
        (self.root / "another.txt").write_bytes(b"another synthetic file\n")
        document = core.scan_directory(self.root)
        document["files"].reverse()
        before = copy.deepcopy(document)
        serialized = core.serialize_manifest(document)
        self.assertEqual(json.loads(serialized), core.validate_manifest(document))
        self.assertEqual(document, before)

        malformed = [
            {},
            {**document, "unexpected": True},
            {**document, "files": document["files"] + [document["files"][0]]},
            {
                **document,
                "files": [{**document["files"][0], "path": "../outside.txt"}],
            },
        ]
        for invalid in malformed:
            with self.subTest(document=invalid):
                unchanged = copy.deepcopy(invalid)
                with self.assertRaises(core.ValidationError):
                    core.serialize_manifest(invalid)
                self.assertEqual(invalid, unchanged)

    def test_cli_oversize_failure_leaves_no_output_or_temporary_artifacts(self):
        limit = 128
        document = core.scan_directory(self.root)
        self.assertGreater(len(json_text(document).encode("utf-8")), limit)
        target = self.base / "manifest.json"
        before_paths = self.paths()
        before_source = (self.root / "example.txt").read_bytes()
        with patch.object(core, "MAX_MANIFEST_BYTES", limit):
            code, stdout, stderr = self.invoke(
                ["manifest", str(self.root), "--out", str(target)]
            )
        self.assertEqual(code, 2)
        self.assertEqual(stdout, "")
        self.assertIn("error:", stderr)
        self.assertIn("manifest", stderr.lower())
        self.assertNotIn("Traceback", stderr)
        self.assertFalse(target.exists())
        self.assertEqual(self.paths(), before_paths)
        self.assertEqual((self.root / "example.txt").read_bytes(), before_source)

    def test_cli_preserves_existing_output_when_manifest_would_exceed_limit(self):
        target = self.base / "manifest.json"
        original = b"previous recovery record\n"
        target.write_bytes(original)
        before_paths = self.paths()
        with patch.object(core, "MAX_MANIFEST_BYTES", 128):
            code, stdout, stderr = self.invoke(
                ["manifest", str(self.root), "--out", str(target)]
            )
        self.assertEqual(code, 2)
        self.assertEqual(stdout, "")
        self.assertIn("error:", stderr)
        self.assertEqual(target.read_bytes(), original)
        self.assertEqual(self.paths(), before_paths)

    def test_cli_round_trip_at_limit_does_not_limit_verification_reports(self):
        document = core.scan_directory(self.root)
        limit = len(json_text(document).encode("utf-8"))
        manifest_path = self.base / "manifest.json"
        report_path = self.base / "report.json"
        with patch.object(core, "MAX_MANIFEST_BYTES", limit):
            code, stdout, stderr = self.invoke(
                ["manifest", str(self.root), "--out", str(manifest_path)]
            )
            self.assertEqual(code, 0, stderr)
            self.assertIn("Recorded", stdout)
            self.assertIn(str(manifest_path), stdout)
            self.assertEqual(manifest_path.stat().st_size, limit)
            self.assertEqual(core.load_manifest(manifest_path), document)
            code, _, stderr = self.invoke(
                [
                    "verify", str(self.root), "--manifest", str(manifest_path),
                    "--format", "json", "--out", str(report_path),
                ]
            )
        self.assertEqual(code, 0, stderr)
        self.assertGreater(report_path.stat().st_size, limit)
        report = json.loads(report_path.read_text(encoding="utf-8"))
        self.assertEqual(report["status"], "verified")
        self.assertEqual(report["summary"]["matched"], 1)
        self.assertFalse(list(self.base.glob(".restore-check-*")))


if __name__ == "__main__":
    unittest.main()
