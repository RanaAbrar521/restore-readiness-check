from __future__ import annotations

import contextlib
import copy
import hashlib
import io
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from restore_readiness_check.__main__ import main
from restore_readiness_check.core import ValidationError, load_manifest, scan_directory, validate_manifest, verify_directory
from restore_readiness_check.reporting import json_text, markdown_report, validate_output_path, write_new_output


class IntegrityTests(unittest.TestCase):
    def setUp(self):
        self.workspace = tempfile.TemporaryDirectory()
        self.addCleanup(self.workspace.cleanup)
        self.base = Path(self.workspace.name)
        self.root = self.base / "source"
        self.root.mkdir()
        (self.root / "nested").mkdir()
        (self.root / "a.txt").write_bytes(b"known-good\n")
        (self.root / "nested" / "b.bin").write_bytes(bytes(range(256)))

    def snapshot(self):
        return scan_directory(self.root)

    def valid_entry(self, path="a.txt"):
        return {"path": path, "size": 11, "sha256": "0" * 64}

    def manifest(self, files):
        return {"schema_version": 1, "algorithm": "sha256", "files": files}

    def test_manifest_is_deterministic_and_streams_regular_files(self):
        first = self.snapshot()
        with patch("restore_readiness_check.core.CHUNK_SIZE", 7):
            second = self.snapshot()
        self.assertEqual(first, second)
        self.assertEqual(first["files"][0]["sha256"], hashlib.sha256(b"known-good\n").hexdigest())
        self.assertEqual([item["path"] for item in first["files"]], ["a.txt", "nested/b.bin"])

    def test_healthy_restore_matches(self):
        result = verify_directory(self.root, self.snapshot())
        self.assertEqual(result["status"], "verified")
        self.assertEqual(result["summary"], {"expected_files": 2, "scanned_files": 2, "matched": 2, "missing": 0, "modified": 0, "unexpected": 0})

    def test_missing_modified_and_unexpected_are_distinct(self):
        manifest = self.snapshot()
        (self.root / "a.txt").write_bytes(b"other-good\n")
        (self.root / "nested" / "b.bin").unlink()
        (self.root / "extra.txt").write_text("extra", encoding="utf-8")
        report = verify_directory(self.root, manifest)
        self.assertEqual(report["status"], "differences")
        self.assertEqual(report["missing"], ["nested/b.bin"])
        self.assertEqual(report["unexpected"], ["extra.txt"])
        self.assertEqual(report["modified"][0]["path"], "a.txt")
        self.assertNotEqual(report["modified"][0]["expected_sha256"], report["modified"][0]["actual_sha256"])

    def test_same_size_corruption_is_detected(self):
        manifest = self.snapshot()
        content = (self.root / "nested" / "b.bin").read_bytes()
        (self.root / "nested" / "b.bin").write_bytes(content[::-1])
        report = verify_directory(self.root, manifest)
        self.assertEqual(report["summary"]["modified"], 1)
        self.assertEqual(report["modified"][0]["expected_size"], report["modified"][0]["actual_size"])

    def test_empty_tree_is_explicit(self):
        empty = self.base / "empty"
        empty.mkdir()
        report = verify_directory(empty, scan_directory(empty))
        self.assertEqual(report["status"], "verified")
        self.assertEqual(report["summary"]["expected_files"], 0)
        self.assertIn("contains no files", markdown_report(report))

    def test_zero_byte_file_is_verified(self):
        (self.root / "zero").touch()
        manifest = self.snapshot()
        self.assertEqual(manifest["files"][-1]["size"], 0)
        self.assertEqual(verify_directory(self.root, manifest)["summary"]["matched"], 3)

    def test_scan_has_no_content_side_effects(self):
        paths = [path for path in self.root.rglob("*") if path.is_file()]
        before = {path: (path.read_bytes(), path.stat().st_mtime_ns, path.stat().st_mode) for path in paths}
        verify_directory(self.root, self.snapshot())
        after = {path: (path.read_bytes(), path.stat().st_mtime_ns, path.stat().st_mode) for path in paths}
        self.assertEqual(before, after)

    def test_unicode_paths_work(self):
        (self.root / "résumé.txt").write_text("example", encoding="utf-8")
        manifest = self.snapshot()
        self.assertIn("résumé.txt", [item["path"] for item in manifest["files"]])

    def test_symlink_file_fails_without_following(self):
        secret = self.base / "outside.txt"
        secret.write_text("outside", encoding="utf-8")
        (self.root / "link").symlink_to(secret)
        with self.assertRaisesRegex(ValidationError, "Symlinks"):
            self.snapshot()

    def test_symlink_directory_fails_without_following(self):
        (self.root / "loop").symlink_to(self.root, target_is_directory=True)
        with self.assertRaisesRegex(ValidationError, "Symlinks"):
            self.snapshot()

    def test_symlink_root_is_rejected(self):
        alias = self.base / "alias"
        alias.symlink_to(self.root, target_is_directory=True)
        with self.assertRaisesRegex(ValidationError, "real directory"):
            scan_directory(alias)

    def test_fifo_is_rejected(self):
        os.mkfifo(self.root / "pipe")
        with self.assertRaisesRegex(ValidationError, "Special files"):
            self.snapshot()

    def test_directory_change_during_scan_is_reported(self):
        from restore_readiness_check import core
        original = core._hash_at
        added = False

        def changing_hash(fd, name, path):
            nonlocal added
            result = original(fd, name, path)
            if not added:
                added = True
                (self.root / "arrived-during-scan").write_text("new", encoding="utf-8")
            return result

        with patch.object(core, "_hash_at", side_effect=changing_hash):
            with self.assertRaisesRegex(ValidationError, "Directory changed"):
                self.snapshot()

    def test_file_change_during_read_is_reported(self):
        original = os.read
        changed = False

        def changing_read(fd, size):
            nonlocal changed
            chunk = original(fd, size)
            if chunk and not changed:
                changed = True
                with (self.root / "a.txt").open("ab") as stream:
                    stream.write(b"changed")
            return chunk

        with patch("restore_readiness_check.core.os.read", side_effect=changing_read):
            with self.assertRaisesRegex(ValidationError, "File changed"):
                self.snapshot()

    def test_file_limit_stops_instead_of_truncating(self):
        with patch("restore_readiness_check.core.MAX_FILES", 1):
            with self.assertRaisesRegex(ValidationError, "file limit"):
                self.snapshot()

    def test_unsafe_manifest_paths_are_rejected(self):
        paths = ["../outside", "/etc/passwd", "a/../b", "a//b", "./a", "C:/Windows/file", "a\\b", "a/", "", "a\x00b", "a\nb", "a\udcff"]
        for path in paths:
            with self.subTest(path=repr(path)):
                with self.assertRaises(ValidationError):
                    validate_manifest(self.manifest([self.valid_entry(path)]))

    def test_duplicate_paths_are_rejected(self):
        entry = self.valid_entry()
        with self.assertRaisesRegex(ValidationError, "Duplicate manifest path"):
            validate_manifest(self.manifest([entry, entry]))

    def test_file_parent_conflict_is_rejected(self):
        with self.assertRaisesRegex(ValidationError, "conflicts"):
            validate_manifest(self.manifest([self.valid_entry("a"), self.valid_entry("a/b")]))

    def test_invalid_schema_and_entry_types_are_rejected(self):
        base = self.manifest([self.valid_entry()])
        invalid = []
        for key, value in (("schema_version", True), ("schema_version", 2), ("algorithm", "md5"), ("files", {})):
            mutation = copy.deepcopy(base)
            mutation[key] = value
            invalid.append(mutation)
        for key, value in (("size", True), ("size", -1), ("size", 1.5), ("sha256", "x" * 64), ("sha256", "A" * 64), ("path", 5)):
            mutation = copy.deepcopy(base)
            mutation["files"][0][key] = value
            invalid.append(mutation)
        invalid += [{}, [], {**base, "unknown": "field"}, self.manifest([{**self.valid_entry(), "extra": 1}])]
        for document in invalid:
            with self.subTest(document=document):
                with self.assertRaises(ValidationError):
                    validate_manifest(document)

    def test_duplicate_json_fields_are_rejected(self):
        manifest = self.base / "duplicate.json"
        manifest.write_text('{"schema_version":1,"algorithm":"sha256","files":[],"files":[]}', encoding="utf-8")
        with self.assertRaisesRegex(ValidationError, "Duplicate JSON field"):
            load_manifest(manifest)

    def test_invalid_json_and_encoding_are_rejected(self):
        for raw in (b"not-json", b"\xff", b"[NaN]", b"null"):
            manifest = self.base / "invalid.json"
            manifest.write_bytes(raw)
            with self.subTest(raw=raw):
                with self.assertRaises(ValidationError):
                    load_manifest(manifest)

    def test_oversized_manifest_is_rejected(self):
        manifest = self.base / "large.json"
        manifest.write_bytes(b" " * 33)
        with patch("restore_readiness_check.core.MAX_MANIFEST_BYTES", 32):
            with self.assertRaises(ValidationError):
                load_manifest(manifest)

    def test_oversized_integer_is_invalid_input_not_difference(self):
        manifest = self.base / "large-integer.json"
        raw = '{"schema_version":1,"algorithm":"sha256","files":[{"path":"a.txt","size":' + "1" * 5000 + ',"sha256":"' + "0" * 64 + '"}]}'
        manifest.write_text(raw, encoding="utf-8")
        previous = sys.get_int_max_str_digits()
        self.addCleanup(sys.set_int_max_str_digits, previous)
        sys.set_int_max_str_digits(4300)
        with self.assertRaisesRegex(ValidationError, "valid UTF-8 JSON"):
            load_manifest(manifest)
        stderr = io.StringIO()
        with contextlib.redirect_stderr(stderr):
            code = main(["verify", str(self.root), "--manifest", str(manifest)])
        self.assertEqual(code, 2)
        self.assertIn("error:", stderr.getvalue())
        self.assertNotIn("Traceback", stderr.getvalue())

    def test_symlink_manifest_is_rejected(self):
        manifest = self.base / "manifest.json"
        manifest.write_text(json_text(self.snapshot()), encoding="utf-8")
        alias = self.base / "manifest-link.json"
        alias.symlink_to(manifest)
        with self.assertRaises(ValidationError):
            load_manifest(alias)

    def test_input_manifest_is_not_mutated(self):
        manifest = self.snapshot()
        before = copy.deepcopy(manifest)
        verify_directory(self.root, manifest)
        self.assertEqual(before, manifest)

    def test_output_inside_scan_tree_is_rejected(self):
        for output in (self.root / "manifest.json", self.root / "nested" / "report.md"):
            with self.subTest(output=output):
                with self.assertRaisesRegex(ValidationError, "outside"):
                    validate_output_path(output, self.root)

    def test_output_symlink_parent_into_scan_tree_is_rejected(self):
        alias = self.base / "alias"
        alias.symlink_to(self.root, target_is_directory=True)
        with self.assertRaisesRegex(ValidationError, "outside"):
            validate_output_path(alias / "report.json", self.root)

    def test_output_cannot_replace_manifest_or_existing_file(self):
        output = self.base / "report.json"
        output.write_text("keep", encoding="utf-8")
        with self.assertRaisesRegex(ValidationError, "already exists"):
            validate_output_path(output, self.root)
        with self.assertRaisesRegex(ValidationError, "input manifest"):
            validate_output_path(output, self.root, [output])
        self.assertEqual(output.read_text(encoding="utf-8"), "keep")

    def test_atomic_output_never_overwrites_racing_file(self):
        output = validate_output_path(self.base / "report.json", self.root)
        output.write_text("keep", encoding="utf-8")
        with self.assertRaisesRegex(ValidationError, "no existing output"):
            write_new_output(output, "replace")
        self.assertEqual(output.read_text(encoding="utf-8"), "keep")
        self.assertFalse(list(self.base.glob(".restore-check-*")))

    def test_markdown_escapes_untrusted_paths(self):
        (self.root / "<script>|[text].txt").write_text("synthetic", encoding="utf-8")
        report = verify_directory(self.root, self.manifest([]))
        output = markdown_report(report)
        self.assertNotIn("<script>", output)
        self.assertIn("&lt;script&gt;\\|\\[text\\].txt", output)

    def test_cli_codes_and_json_output(self):
        manifest_path = self.base / "manifest.json"
        stdout = io.StringIO()
        with contextlib.redirect_stdout(stdout):
            self.assertEqual(main(["manifest", str(self.root), "--out", str(manifest_path)]), 0)
        stdout = io.StringIO()
        with contextlib.redirect_stdout(stdout):
            code = main(["verify", str(self.root), "--manifest", str(manifest_path)])
        self.assertEqual(code, 0)
        self.assertEqual(json.loads(stdout.getvalue())["status"], "verified")
        (self.root / "a.txt").unlink()
        stdout = io.StringIO()
        with contextlib.redirect_stdout(stdout):
            code = main(["verify", str(self.root), "--manifest", str(manifest_path)])
        self.assertEqual(code, 1)
        self.assertEqual(json.loads(stdout.getvalue())["summary"]["missing"], 1)
        stderr = io.StringIO()
        with contextlib.redirect_stderr(stderr):
            code = main(["verify", str(self.root), "--manifest", str(self.base / "absent.json")])
        self.assertEqual(code, 2)
        self.assertIn("error:", stderr.getvalue())

    def test_cli_rejects_inside_output_before_writing(self):
        stderr = io.StringIO()
        target = self.root / "manifest.json"
        with contextlib.redirect_stderr(stderr):
            code = main(["manifest", str(self.root), "--out", str(target)])
        self.assertEqual(code, 2)
        self.assertFalse(target.exists())

    def test_cli_markdown_report_file(self):
        manifest = self.base / "manifest.json"
        manifest.write_text(json_text(self.snapshot()), encoding="utf-8")
        output = self.base / "report.md"
        self.assertEqual(main(["verify", str(self.root), "--manifest", str(manifest), "--format", "markdown", "--out", str(output)]), 0)
        self.assertIn("Result: verified", output.read_text(encoding="utf-8"))

    def test_module_entrypoint_works_in_separate_process(self):
        project = Path(__file__).resolve().parents[1]
        result = subprocess.run([sys.executable, "-m", "restore_readiness_check", "--help"], cwd=project, capture_output=True, text=True, check=False)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("manifest", result.stdout)


if __name__ == "__main__":
    unittest.main()
