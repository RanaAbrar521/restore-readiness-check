# Security policy

This project is an early portfolio tool for local backup verification. It does not provide an availability guarantee or a supported production service.

## Expected use

- Inspect a stable snapshot on a trusted Linux host.
- Store reference manifests separately from the restored tree and protect them with existing access controls.
- Use an account with the minimum required read access to the inspected files and write access to a separate report directory.
- Treat file names, hashes, and reports as potentially sensitive operational data.
- Keep input and output directory layouts stable for the duration of a run.

The manifest parser accepts untrusted input only after strict validation. A valid manifest can still contain dishonest reference data. The tool cannot establish who created it or whether it represents a healthy backup.

The scanner rejects symbolic links and special files. It checks for common concurrent changes, but it is not a sandbox against a privileged local attacker and does not produce an atomic filesystem snapshot.

## Reporting

Use GitHub private vulnerability reporting if it is enabled for this repository. Otherwise, contact the maintainer through the contact options on [the GitHub profile](https://github.com/RanaAbrar521) to arrange a private report. Do not attach real backups, private manifests, credentials, or exploit payloads to a public issue.

Include the affected commit, Linux and Python versions, observed behavior, and a minimal synthetic reproduction. This project does not promise a response or patch deadline.
