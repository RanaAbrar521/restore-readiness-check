# Synthetic recovery drill

All files in this directory were created specifically for this project. They contain no employer, customer, patient, or incident data.

| Path | Purpose |
| --- | --- |
| `source/` | Three known-good sample files |
| `manifest.json` | Manifest generated from `source/` by the actual CLI |
| `restore-with-differences/` | A deliberately incomplete restored copy |
| `report.md` | Markdown report generated from that incomplete copy |

The incomplete copy has one intentional change in each category:

- `README.txt` is missing.
- `records/inventory.csv` has a changed quantity but the same file length.
- `unexpected-note.txt` is present only in the restored copy.
- `service-config.json` matches the reference.

The fixtures represent ordinary restore differences. No attack, malware, encryption, or destructive simulation is performed.
