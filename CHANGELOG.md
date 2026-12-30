# Changelog

## 0.1.1 - 2026-12-30

- Fixed manifest creation accepting output larger than the verifier's 32 MiB input limit. A generated file could previously be reported as successfully created and then rejected by the same tool during verification.
- Added incremental manifest serialization that counts UTF-8 bytes, including the final newline, and enforces the shared reader/writer limit.
- Return exit code `2` for an oversized generated manifest before creating a temporary or final output file.
- Preserve existing JSON formatting for accepted manifests and the existing behavior of verification report exports.
- Added regression coverage for exact byte boundaries, Unicode paths, round-trip loading, malformed documents, and protected output files.

## 0.1.0 - 2026-12-29

- Added read-only directory scans, strict JSON manifests, deterministic comparisons, JSON and Markdown reports, and synthetic recovery-drill examples.
- Added filesystem safety checks, protected output creation, and a Python test matrix in GitHub Actions.
