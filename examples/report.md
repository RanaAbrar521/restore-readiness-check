# Restore readiness report

Result: differences

| Measure | Files |
| --- | ---: |
| Expected | 3 |
| Scanned | 3 |
| Matched | 1 |
| Missing | 1 |
| Modified | 1 |
| Unexpected | 1 |

## Differences

| Path | Status | Expected bytes | Actual bytes |
| --- | --- | ---: | ---: |
| README.txt | Missing | | |
| records/inventory.csv | Modified | 83 | 83 |
| unexpected-note.txt | Unexpected | | |

This checks file bytes and relative names against the supplied manifest. It does not test application startup, permissions, database consistency, backup authenticity, or recovery time.
