# Restore Readiness Check

Verify that a restored directory contains the files you expected, with the bytes you recorded before the incident.

A small Python command-line tool for backup drills and recovery reviews. It creates a file manifest from a known-good directory, then compares a restored copy against that manifest. Missing, modified, and unexpected files appear separately in a JSON or Markdown report.

[Quick start](#quick-start) · [Example report](examples/report.md) · [Design](docs/design.md) · [Validation](docs/validation.md) · [Security](SECURITY.md)

## Why this exists

A backup job can finish successfully while a later restore is incomplete. File counts alone also miss content changes. This project supplies one concrete check for a recovery drill: every expected regular file has the expected relative name, size, and SHA-256 digest.

The result is an input to an administrator's recovery decision. Application startup, database consistency, access permissions, backup authenticity, and recovery time require separate checks.

## What it does

- Creates deterministic, portable JSON manifests without original absolute paths.
- Reads file contents in 1 MiB chunks with no third-party runtime dependencies.
- Reports matched, missing, modified, and unexpected files with useful exit codes.
- Rejects malformed manifests, duplicate entries, unsafe relative paths, symlinks, and special files.
- Detects common file or directory changes during a scan and fails instead of silently producing a partial result.
- Enforces the same 32 MiB UTF-8 size limit when creating and loading manifests, including the final newline.
- Creates reports outside the inspected directory and refuses to overwrite existing output.

Initial support: Linux with Python 3.11 or newer. The test suite was executed locally on Python 3.12. The GitHub workflow is configured for Python 3.11, 3.12, and 3.13 on Ubuntu; the Actions page is the source for actual hosted run status. Windows is not supported by this release.

## Quick start

Run from the repository root. No installation is needed for the module commands.

```bash
git clone https://github.com/RanaAbrar521/restore-readiness-check.git
cd restore-readiness-check
python3 -m unittest discover -s tests -v

# A complete, unchanged restore: exit 0.
python3 -m restore_readiness_check verify examples/source \
  --manifest examples/manifest.json

# An intentionally incomplete restore: exit 1.
python3 -m restore_readiness_check verify examples/restore-with-differences \
  --manifest examples/manifest.json --format markdown
```

The second command's report is generated from synthetic local files:

| Measure | Files |
| --- | ---: |
| Expected | 3 |
| Scanned | 3 |
| Matched | 1 |
| Missing | 1 |
| Modified | 1 |
| Unexpected | 1 |

The modified CSV has the same byte length as the reference CSV. Its content digest exposes the change. See the checked-in [report](examples/report.md) and [fixture notes](examples/README.md).

For an installed command, create a virtual environment and install the local package:

```bash
python3 -m venv .venv
.venv/bin/python -m pip install .
.venv/bin/restore-readiness-check --help
```

Installation may fetch build tooling. Running the module directly and running the tests require only Python's standard library.

## Run a recovery drill

1. Take a stable, known-good snapshot and store it using your backup system.
2. Record its manifest while the snapshot is mounted read-only.
3. Keep the manifest with a separately protected recovery record.
4. Restore to a separate directory, then compare the restored files with that trusted manifest.
5. Review the differences and perform the application's own recovery checks.

Example paths below are placeholders for your mounted snapshots and report directory:

```bash
python3 -m restore_readiness_check manifest /mnt/known-good-snapshot \
  --out /var/tmp/drill-01-manifest.json

python3 -m restore_readiness_check verify /mnt/restored-snapshot \
  --manifest /var/tmp/drill-01-manifest.json \
  --format markdown --out /var/tmp/drill-01-report.md
```

Use a new output filename for each run. The tool never repairs, deletes, renames, encrypts, or restores the inspected files. Normal filesystem reads may update access times according to mount settings.

If a generated manifest would exceed 32 MiB, creation exits with code `2` and leaves no new output file. Divide a large recovery drill into smaller directory scopes and retain one trusted manifest per scope. The limit counts the serialized UTF-8 bytes, so long paths and non-ASCII filenames can increase the manifest size even when the files themselves are small. The output cap applies to manifests; JSON and Markdown difference reports retain their existing behavior.

### Exit codes

| Code | Meaning | Automation response |
| --- | --- | --- |
| `0` | Manifest created, or all expected file bytes and names match | Continue to application-level checks |
| `1` | Missing, modified, or unexpected files found | Review the report |
| `2` | Invalid input, unsupported entry, permissions error, or scan failure | Fix the input or environment, then rerun |

A verification error produces no successful report. A manifest with no files can match an empty directory; the report explicitly calls out that it provides no evidence about restored application data.

## Manifest format

The schema contains only a version, algorithm, and regular-file entries. An example entry for an empty file is:

```json
{
  "schema_version": 1,
  "algorithm": "sha256",
  "files": [
    {
      "path": "records/empty.txt",
      "size": 0,
      "sha256": "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855"
    }
  ]
}
```

Paths use forward slashes and remain relative to the inspected root. Unknown fields, duplicate JSON keys, duplicate paths, file/parent conflicts, absolute paths, `..`, backslashes, colons, and control characters are rejected. Every directory entry is inspected; there are no automatic exclusions. Keep the manifest outside the restored directory unless you intentionally want it included in the comparison.

## Design

```mermaid
flowchart TD
    A[Known-good snapshot] --> B[Strict JSON manifest]
    C[Restored directory] --> D[Read and hash regular files]
    B --> E[Compare names and contents]
    D --> E
    E --> F[JSON or Markdown report]
```

The scanner opens directories by file descriptor and opens children relative to those descriptors with no-follow flags. It refuses symlinks and non-regular entries instead of silently skipping them. The comparison is deterministic and works on complete manifests; there is no pass result after a partial scan. Implementation details and tradeoffs are in [design.md](docs/design.md).

## Limits

- A manifest is a trusted reference, not a signed proof. An altered manifest can make altered files look expected. Protect it separately using your established backup and access controls.
- A scan is not an atomic filesystem snapshot. Change checks catch ordinary concurrent modifications, but cannot prove a consistent point in time or protect against a privileged local attacker. Use stable read-only snapshots.
- Only regular file bytes, sizes, and relative names are checked. Empty directories, ownership, ACLs, timestamps, extended attributes, and hard-link relationships are outside scope.
- Every file is read, including unexpected files. Scans therefore need time proportional to the bytes present. This release caps both loaded and generated manifest files at 32 MiB and scans at 100,000 regular files. The byte limit is checked during serialization after scanning; it is not a limit on scanned file contents or total process memory.
- Mount points below the selected directory are traversed. Select a prepared restore mount with the intended scope.
- Linux is the supported platform for this first release. Network filesystems and other operating systems have not been validated.
- The sample demonstrates functional behavior. It is not a production deployment, incident investigation, performance benchmark, or recovery certification.

## Development

```bash
python3 -m unittest discover -s tests -v
```

Tests exercise actual temporary files, same-size content changes, file deletion, malformed manifests, symlinks, FIFOs, concurrent-change detection, output containment, CLI return codes, and Markdown escaping. Manifest serialization tests cover exact byte boundaries, the trailing newline, Unicode filenames, loader round trips, and rejected writes that leave no partial output. The suite also runs the module entry point in a separate process. See [CONTRIBUTING.md](CONTRIBUTING.md) and the [changelog](CHANGELOG.md).

## Project context

Maintained by [Muhammad Ibrar](https://github.com/RanaAbrar521). This independent portfolio project complements work on cloud security, ransomware detection, and practical recovery workflows. The implementation and documentation were developed with AI assistance and tested on synthetic local fixtures. No production adoption or research result is implied.

Related projects: [CipherTell](https://github.com/RanaAbrar521/ciphertell) and [CloudMigrate Guard](https://github.com/RanaAbrar521/cloudmigrate-guard).

Released under the [MIT license](LICENSE). Technical references and fixture provenance are in [docs/design.md](docs/design.md#references) and [examples/README.md](examples/README.md).
