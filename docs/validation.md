# Validation record

## Executed locally

Environment: Python 3.12 on Linux.

```bash
python3 -m unittest discover -s tests -v
```

Result for version 0.1.1: 42 tests passed. The suite covers real file content comparisons and command-line behavior, including separate-process module invocation, oversized JSON integer rejection, and manifest writer/reader size boundaries.

The package was also built and installed into an isolated target directory using existing local build tooling. Its installed console entry point was checked outside the source directory.

| Scenario | Observed outcome |
| --- | --- |
| Unchanged reference fixture | 3 expected files, 3 matched, exit 0 |
| Intentionally incomplete fixture | 1 matched, 1 missing, 1 modified, 1 unexpected, exit 1 |
| Same-size file content change | Reported as modified |
| Empty manifest against empty directory | Verified with explicit zero-file notice in Markdown |
| Malformed or duplicate manifest data | Rejected |
| Traversal or absolute manifest paths | Rejected |
| Symlink file, directory, root, or manifest | Rejected |
| FIFO in inspected tree | Rejected without reading it |
| File or directory changed during controlled test | Scan failed with an error |
| Output inside the inspected tree | Rejected before writing |
| Output file created after initial path check | Existing content retained; new output rejected |
| Markdown path containing markup | Escaped |
| Manifest exactly at its UTF-8 byte limit | Created and loaded successfully |
| Manifest one byte over the limit, including its final newline | Rejected |
| Non-ASCII filename with more UTF-8 bytes than characters | Limit applied to bytes |
| Oversized generated manifest | Exit 2; no output or temporary file created |
| Existing output during rejected creation | Existing content retained |
| JSON verification report larger than the manifest cap | Report still created successfully |

## Manifest-size regression

Previously, creation could report success for a manifest exceeding the loader's 32 MiB limit. A small reproduction reduced the shared limit to 128 bytes, then created a 221-byte manifest from a synthetic directory: creation returned `0`, but the loader rejected that file. The updated CLI returns `2` before writing it.

The eight focused regression tests use reduced limits to exercise exact boundaries without generating large fixtures. They cover the trailing newline and multibyte filenames, compare accepted output with the previous JSON formatting, and load accepted files through the actual manifest reader. The limit remains 32 MiB in the shipped code.

```bash
python3 -m unittest tests.test_manifest_limits -v
```

## Reproduce the sample

```bash
python3 -m restore_readiness_check verify examples/source \
  --manifest examples/manifest.json

python3 -m restore_readiness_check verify examples/restore-with-differences \
  --manifest examples/manifest.json --format markdown
```

The second command intentionally returns 1. That is the expected differences result, not a tool crash. The generated sample report is checked into `examples/report.md`.

To regenerate a reference without overwriting the checked-in manifest:

```bash
python3 -m restore_readiness_check manifest examples/source \
  --out /tmp/restore-readiness-manifest-check.json
```

Use a different output filename if it already exists.

## Boundaries of this evidence

The checks establish behavior on small synthetic fixtures and controlled temporary files. They do not establish enterprise performance, completeness of a specific organization's backups, resistance to a privileged local attacker, application recoverability, or compatibility with network filesystems.

GitHub Actions is configured for Ubuntu with Python 3.11, 3.12, and 3.13. This file records the local run only. Consult the repository's Actions page for hosted results.
