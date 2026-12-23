# DevOps PRD addendum

## Objective

Make backups, scheduled cleanup, and operational notification reproducible while keeping any workflow that can access production disabled until its secrets and destination are explicitly configured.

## Requirements and status

| Requirement | Status | Owner | Evidence | Remaining limitation |
| --- | --- | --- | --- | --- |
| Nightly encrypted database backup | Implemented behind BACKUP_ENABLED | Operator | .github/workflows/encrypted-backup.yml | Not enabled. Requires database URL and encryption key secrets |
| Retention | 35-day artifact retention configured in workflow | Operator | actions/upload-artifact configuration | No external bucket lifecycle or independent provider |
| Daily rate-limit cleanup | Implemented behind OPERATIONS_ENABLED | Operator | .github/workflows/rate-limit-cleanup.yml | Not enabled. Requires maintenance database secret |
| External failure notification | Implemented behind ALERTS_ENABLED | Operator | .github/workflows/ops-alerts.yml and mocked notifier test | No webhook recipient configured or delivery verified |
| RPO/RTO | Targets proposed as 24 hours / 8 hours | Operator | BACKUP_AND_RECOVERY.md | No restore rehearsal to measure actual objectives |
| Neon concurrency evidence | Benchmark implemented, run pending | Operator | NEON_CONCURRENCY_REPORT.md | Staging access is missing |

## Activation controls

Backup, cleanup, and alert workflows do nothing unless their repository variables are set to true. This makes the code available while accurately leaving operations inactive until secrets and recipients exist.
