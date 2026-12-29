"""Local report formatting and atomic creation of new output files."""

from __future__ import annotations

import html
import json
import os
from pathlib import Path
import tempfile
from typing import Any

from .core import ValidationError, canonical_root


def json_text(document: dict[str, Any]) -> str:
    return json.dumps(document, indent=2, ensure_ascii=False, allow_nan=False) + "\n"


def _cell(value: Any) -> str:
    text = html.escape(str(value), quote=True)
    for character in ("\\", "`", "*", "_", "[", "]", "|", "~"):
        text = text.replace(character, "\\" + character)
    return text


def markdown_report(report: dict[str, Any]) -> str:
    summary = report["summary"]
    lines = ["# Restore readiness report", "", f"Result: {report['status']}", "", "| Measure | Files |", "| --- | ---: |"]
    for key, label in (("expected_files", "Expected"), ("scanned_files", "Scanned"), ("matched", "Matched"), ("missing", "Missing"), ("modified", "Modified"), ("unexpected", "Unexpected")):
        lines.append(f"| {label} | {summary[key]} |")
    lines += ["", "## Differences", "", "| Path | Status | Expected bytes | Actual bytes |", "| --- | --- | ---: | ---: |"]
    for path in report["missing"]:
        lines.append(f"| {_cell(path)} | Missing | | |")
    for item in report["modified"]:
        lines.append(f"| {_cell(item['path'])} | Modified | {item['expected_size']} | {item['actual_size']} |")
    for path in report["unexpected"]:
        lines.append(f"| {_cell(path)} | Unexpected | | |")
    if report["status"] == "verified":
        lines.append("| No file differences | | | |")
    lines += ["", "This checks file bytes and relative names against the supplied manifest. It does not test application startup, permissions, database consistency, backup authenticity, or recovery time.", ""]
    if summary["expected_files"] == 0:
        lines += ["The manifest contains no files. This result provides no evidence that application data was restored.", ""]
    return "\n".join(lines)


def validate_output_path(output: str | Path, root: str | Path, protected: list[Path] | None = None) -> Path:
    directory = canonical_root(root)
    candidate = Path(output).expanduser().absolute()
    resolved = candidate.resolve(strict=False)
    if resolved == directory or directory in resolved.parents:
        raise ValidationError("Output must be outside the scanned directory.")
    if any(resolved == item.resolve(strict=False) for item in protected or []):
        raise ValidationError("Output must not replace the input manifest.")
    if candidate.exists() or candidate.is_symlink():
        raise ValidationError("Output already exists; choose a new filename.")
    if not candidate.parent.is_dir():
        raise ValidationError("Output parent directory must already exist.")
    return candidate


def write_new_output(output: Path, text: str) -> None:
    """Publish a complete file without overwriting any existing path."""
    temporary: str | None = None
    try:
        with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", newline="\n", prefix=".restore-check-", dir=output.parent, delete=False) as stream:
            temporary = stream.name
            stream.write(text)
            stream.flush()
            os.fsync(stream.fileno())
        os.link(temporary, output, follow_symlinks=False)
    except OSError as exc:
        raise ValidationError("Could not create the output file; no existing output was overwritten.") from exc
    finally:
        if temporary is not None:
            try:
                os.unlink(temporary)
            except FileNotFoundError:
                pass
