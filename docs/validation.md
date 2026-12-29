# Validation record

## Executed locally

Environment: Python 3.12 on Linux.

```bash
python3 -m unittest discover -s tests -v
```

Result: 34 tests passed. The suite covers real file content comparisons and command-line behavior, including separate-process module invocation and oversized JSON integer rejection.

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
