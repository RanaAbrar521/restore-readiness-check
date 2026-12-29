# Contributing

Keep contributions focused on readable, deterministic file restoration checks.

## Local workflow

Use Linux and Python 3.11 or newer. From the repository root:

```bash
python3 -m unittest discover -s tests -v
python3 -m restore_readiness_check verify examples/source --manifest examples/manifest.json
```

There are no third-party runtime or test dependencies. If you add a dependency, explain why the standard library is insufficient and document the installation requirement.

For behavioral changes, add a test that demonstrates a meaningful failure or boundary condition. Preserve the exit-code contract and strict rejection of unsupported filesystem entries. Keep examples synthetic, small, and reproducible.

## Pull requests

Explain the problem, the new behavior, and the command used to verify it. Record changed limitations. A proposed platform extension needs tests for its filesystem traversal and symlink behavior before documentation presents it as supported.

Never submit real organizational file manifests, credentials, private path names, or backup data. For a defect report, use a small synthetic directory and include the Python version, operating system, command, and sanitized error.

See [SECURITY.md](SECURITY.md) for reporting a security issue.
