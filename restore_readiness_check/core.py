"""Strict manifest parsing and descriptor-relative, no-follow directory scans.

Only the standard library's SHA-256 implementation is used, for file integrity.
This module neither restores files nor writes to the directory it inspects.
"""

from __future__ import annotations

import hashlib
import io
import json
import os
from pathlib import Path, PurePosixPath
import re
import stat
from typing import Any

SCHEMA_VERSION = 1
MAX_FILES = 100_000
MAX_MANIFEST_BYTES = 32 * 1024 * 1024
CHUNK_SIZE = 1024 * 1024


class ValidationError(ValueError):
    """Input cannot be safely or meaningfully evaluated."""


def _require_platform() -> None:
    if not all(hasattr(os, flag) for flag in ("O_NOFOLLOW", "O_DIRECTORY")):
        raise ValidationError("This version requires Linux with no-follow directory opens.")
    if os.open not in os.supports_dir_fd or os.scandir not in os.supports_fd:
        raise ValidationError("This version requires descriptor-relative directory access.")


def canonical_root(value: str | Path) -> Path:
    """Resolve the root's parent, but reject a root that is itself a symlink."""
    root = Path(os.path.abspath(os.path.expanduser(str(value))))
    try:
        metadata = root.lstat()
    except OSError as exc:
        raise ValidationError(f"Cannot access directory: {root}") from exc
    if not stat.S_ISDIR(metadata.st_mode) or stat.S_ISLNK(metadata.st_mode):
        raise ValidationError("The scan root must be a real directory, not a symlink.")
    return root.resolve(strict=True)


def validate_relative_path(value: Any) -> str:
    if not isinstance(value, str) or not value:
        raise ValidationError("Every file path must be a non-empty string.")
    if "\\" in value or ":" in value or any(ord(char) < 32 or ord(char) == 127 or 0xD800 <= ord(char) <= 0xDFFF for char in value):
        raise ValidationError("File paths must use forward slashes and contain no control characters or colons.")
    parts = value.split("/")
    if any(part in ("", ".", "..") for part in parts) or PurePosixPath(value).is_absolute():
        raise ValidationError("File paths must be canonical relative paths without traversal.")
    return value


def _fingerprint(metadata: os.stat_result) -> tuple[int, int, int, int, int]:
    return (metadata.st_dev, metadata.st_ino, metadata.st_size, metadata.st_mtime_ns, metadata.st_ctime_ns)


def _hash_at(directory_fd: int, name: str, path: str) -> dict[str, Any]:
    # O_NONBLOCK avoids blocking if a regular file is replaced by a FIFO before open.
    flags = os.O_RDONLY | os.O_NOFOLLOW | getattr(os, "O_NONBLOCK", 0)
    try:
        fd = os.open(name, flags, dir_fd=directory_fd)
    except OSError as exc:
        raise ValidationError(f"Cannot safely open file: {path}") from exc
    try:
        before = os.fstat(fd)
        if not stat.S_ISREG(before.st_mode):
            raise ValidationError(f"Only regular files are supported: {path}")
        digest = hashlib.sha256()
        byte_count = 0
        while True:
            chunk = os.read(fd, CHUNK_SIZE)
            if not chunk:
                break
            digest.update(chunk)
            byte_count += len(chunk)
        after = os.fstat(fd)
        current = os.stat(name, dir_fd=directory_fd, follow_symlinks=False)
        if _fingerprint(before) != _fingerprint(after) or _fingerprint(after) != _fingerprint(current):
            raise ValidationError(f"File changed during scan; retry on a stable snapshot: {path}")
        if byte_count != before.st_size:
            raise ValidationError(f"File size changed during scan: {path}")
        return {"path": path, "size": byte_count, "sha256": digest.hexdigest()}
    except OSError as exc:
        raise ValidationError(f"Cannot finish reading file: {path}") from exc
    finally:
        os.close(fd)


def scan_directory(root: str | Path) -> dict[str, Any]:
    """Return a deterministic file manifest; fail the whole scan on unsafe entries."""
    _require_platform()
    directory = canonical_root(root)
    entries: list[dict[str, Any]] = []

    def visit(fd: int, prefix: str = "") -> None:
        before = os.fstat(fd)
        with os.scandir(fd) as iterator:
            names = sorted(entry.name for entry in iterator)
        for name in names:
            path = validate_relative_path(f"{prefix}/{name}" if prefix else name)
            metadata = os.stat(name, dir_fd=fd, follow_symlinks=False)
            if stat.S_ISLNK(metadata.st_mode):
                raise ValidationError(f"Symlinks are not supported: {path}")
            if stat.S_ISDIR(metadata.st_mode):
                child_fd = os.open(name, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=fd)
                try:
                    if _fingerprint(metadata) != _fingerprint(os.fstat(child_fd)):
                        raise ValidationError(f"Directory changed during scan: {path}")
                    visit(child_fd, path)
                    current = os.stat(name, dir_fd=fd, follow_symlinks=False)
                    if _fingerprint(current) != _fingerprint(os.fstat(child_fd)):
                        raise ValidationError(f"Directory changed during scan: {path}")
                finally:
                    os.close(child_fd)
            elif stat.S_ISREG(metadata.st_mode):
                if len(entries) >= MAX_FILES:
                    raise ValidationError(f"Scan exceeds the {MAX_FILES:,}-file limit.")
                entries.append(_hash_at(fd, name, path))
            else:
                raise ValidationError(f"Special files are not supported: {path}")
        if _fingerprint(before) != _fingerprint(os.fstat(fd)):
            raise ValidationError("Directory changed during scan; retry on a stable snapshot.")

    root_fd = -1
    try:
        root_fd = os.open(directory, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
        visit(root_fd)
    except (OSError, RecursionError) as exc:
        raise ValidationError("Directory scan failed; check permissions, nesting depth, and concurrent changes.") from exc
    finally:
        if root_fd != -1:
            os.close(root_fd)
    return {"schema_version": SCHEMA_VERSION, "algorithm": "sha256", "files": sorted(entries, key=lambda item: item["path"])}


def _unique_object(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for key, value in pairs:
        if key in result:
            raise ValidationError(f"Duplicate JSON field: {key}")
        result[key] = value
    return result


def validate_manifest(document: Any) -> dict[str, Any]:
    if not isinstance(document, dict) or set(document) != {"schema_version", "algorithm", "files"}:
        raise ValidationError("Manifest must contain exactly schema_version, algorithm, and files.")
    if type(document["schema_version"]) is not int or document["schema_version"] != SCHEMA_VERSION:
        raise ValidationError("Unsupported manifest schema_version; expected integer 1.")
    if document["algorithm"] != "sha256":
        raise ValidationError("Unsupported manifest algorithm; expected sha256.")
    files = document["files"]
    if not isinstance(files, list) or len(files) > MAX_FILES:
        raise ValidationError(f"Manifest files must be a list with at most {MAX_FILES:,} entries.")
    paths: set[str] = set()
    clean: list[dict[str, Any]] = []
    for entry in files:
        if not isinstance(entry, dict) or set(entry) != {"path", "size", "sha256"}:
            raise ValidationError("Each manifest file must contain exactly path, size, and sha256.")
        path = validate_relative_path(entry["path"])
        if path in paths:
            raise ValidationError(f"Duplicate manifest path: {path}")
        if type(entry["size"]) is not int or entry["size"] < 0:
            raise ValidationError(f"File size must be a non-negative integer: {path}")
        if not isinstance(entry["sha256"], str) or not re.fullmatch(r"[0-9a-f]{64}", entry["sha256"]):
            raise ValidationError(f"Invalid lowercase SHA-256 digest: {path}")
        paths.add(path)
        clean.append(dict(entry))
    for path in paths:
        parts = path.split("/")
        if any("/".join(parts[:length]) in paths for length in range(1, len(parts))):
            raise ValidationError(f"Manifest path conflicts with a file parent: {path}")
    return {"schema_version": SCHEMA_VERSION, "algorithm": "sha256", "files": sorted(clean, key=lambda item: item["path"])}


def serialize_manifest(document: Any) -> str:
    """Encode a validated manifest that fits the reader's UTF-8 byte limit.

    Account for encoded bytes as JSON chunks are produced, including the final
    newline. A size failure returns no partial text for the CLI to publish.
    """
    manifest = validate_manifest(document)
    encoder = json.JSONEncoder(indent=2, ensure_ascii=False, allow_nan=False)
    # Reserve the single-byte newline before accepting any JSON content.
    byte_count = 1
    try:
        with io.StringIO() as stream:
            for chunk in encoder.iterencode(manifest):
                byte_count += len(chunk.encode("utf-8"))
                if byte_count > MAX_MANIFEST_BYTES:
                    raise ValidationError(
                        f"Serialized manifest exceeds the {MAX_MANIFEST_BYTES:,}-byte limit; "
                        "choose a smaller directory scope. No manifest was written."
                    )
                stream.write(chunk)
            stream.write("\n")
            return stream.getvalue()
    except ValidationError:
        raise
    except (UnicodeError, ValueError) as exc:
        raise ValidationError("Cannot serialize a valid UTF-8 JSON manifest.") from exc


def load_manifest(path: str | Path) -> dict[str, Any]:
    _require_platform()
    fd = -1
    try:
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | getattr(os, "O_NONBLOCK", 0))
        before = os.fstat(fd)
        if not stat.S_ISREG(before.st_mode) or before.st_size > MAX_MANIFEST_BYTES:
            raise ValidationError("Manifest must be a regular file no larger than 32 MiB.")
        with os.fdopen(fd, "rb", closefd=False) as stream:
            raw = stream.read(MAX_MANIFEST_BYTES + 1)
        if len(raw) > MAX_MANIFEST_BYTES or _fingerprint(before) != _fingerprint(os.fstat(fd)):
            raise ValidationError("Manifest changed while reading or exceeds 32 MiB.")
        document = json.loads(raw.decode("utf-8"), object_pairs_hook=_unique_object)
        return validate_manifest(document)
    except ValidationError:
        raise
    except (OSError, UnicodeError, ValueError, RecursionError) as exc:
        raise ValidationError("Cannot read a valid UTF-8 JSON manifest from the supplied path.") from exc
    finally:
        if fd != -1:
            os.close(fd)


def compare_manifests(expected: dict[str, Any], actual: dict[str, Any]) -> dict[str, Any]:
    expected = validate_manifest(expected)
    actual = validate_manifest(actual)
    want = {item["path"]: item for item in expected["files"]}
    got = {item["path"]: item for item in actual["files"]}
    missing = sorted(want.keys() - got.keys())
    unexpected = sorted(got.keys() - want.keys())
    modified = []
    matched = []
    for path in sorted(want.keys() & got.keys()):
        if want[path]["size"] == got[path]["size"] and want[path]["sha256"] == got[path]["sha256"]:
            matched.append(path)
        else:
            modified.append({"path": path, "expected_size": want[path]["size"], "actual_size": got[path]["size"], "expected_sha256": want[path]["sha256"], "actual_sha256": got[path]["sha256"]})
    return {
        "schema_version": SCHEMA_VERSION,
        "status": "differences" if missing or unexpected or modified else "verified",
        "summary": {"expected_files": len(want), "scanned_files": len(got), "matched": len(matched), "missing": len(missing), "modified": len(modified), "unexpected": len(unexpected)},
        "missing": missing,
        "modified": modified,
        "unexpected": unexpected,
        "matched": matched,
    }


def verify_directory(root: str | Path, manifest: dict[str, Any]) -> dict[str, Any]:
    expected = validate_manifest(manifest)
    return compare_manifests(expected, scan_directory(root))
