"""Command-line interface. Exit 0 verified, 1 differences, 2 invalid input."""

from __future__ import annotations

import argparse
from pathlib import Path
import sys

from .core import ValidationError, load_manifest, scan_directory, serialize_manifest, verify_directory
from .reporting import json_text, markdown_report, validate_output_path, write_new_output


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Read-only restored-file verification against a trusted manifest.")
    subparsers = parser.add_subparsers(dest="command", required=True)
    manifest_parser = subparsers.add_parser("manifest", help="Record regular file hashes from a known-good directory.")
    manifest_parser.add_argument("directory", type=Path)
    manifest_parser.add_argument("--out", type=Path, required=True, help="New JSON filename outside the scanned directory.")
    verify_parser = subparsers.add_parser("verify", help="Compare a restored directory with a trusted manifest.")
    verify_parser.add_argument("directory", type=Path)
    verify_parser.add_argument("--manifest", type=Path, required=True)
    verify_parser.add_argument("--format", choices=("json", "markdown"), default="json")
    verify_parser.add_argument("--out", type=Path, help="Optional new output filename outside the scanned directory.")
    args = parser.parse_args(argv)
    try:
        if args.command == "manifest":
            output = validate_output_path(args.out, args.directory)
            document = scan_directory(args.directory)
            text = serialize_manifest(document)
            # Recheck after scanning and serialization in case the output path changed.
            output = validate_output_path(output, args.directory)
            write_new_output(output, text)
            print(f"Recorded {len(document['files'])} files in {output}")
            return 0
        protected = [args.manifest]
        output = validate_output_path(args.out, args.directory, protected) if args.out else None
        manifest = load_manifest(args.manifest)
        report = verify_directory(args.directory, manifest)
        text = markdown_report(report) if args.format == "markdown" else json_text(report)
        if output is not None:
            output = validate_output_path(output, args.directory, protected)
            write_new_output(output, text)
        else:
            sys.stdout.write(text)
        return 0 if report["status"] == "verified" else 1
    except (ValidationError, OSError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
