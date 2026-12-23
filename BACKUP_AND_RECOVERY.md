# Backup and recovery

## Current status

| Requirement | Status | Owner | Evidence | Remaining limitation |
| --- | --- | --- | --- | --- |
| Encrypted PostgreSQL archive | Implemented | Application | scripts/db_backup.py uses chunked AES-256-GCM with authenticated chunks and a SHA-256 sidecar | Key custody and an offsite destination must be configured by the operator |
| Automated schedule | Implemented behind an opt-in gate | Operator | .github/workflows/encrypted-backup.yml runs daily at 03:15 UTC when BACKUP_ENABLED=true | Not enabled in GitHub because repository secrets and destination ownership are not available here |
| Offsite retention | Implemented behind the same gate | Operator | GitHub Actions artifact upload stores only the encrypted archive and checksum for 35 days | Artifact storage is outside Neon but still within GitHub. A second provider or immutable bucket has not been configured |
| Integrity check | Implemented | Application | Workflow verifies the AES-GCM archive by decrypting to runner temp storage. SHA-256 manifest is uploaded | No production archive has been generated |
| Restore verification | Implemented in CI | Application | PostgreSQL CI restores an encrypted backup into a disposable empty database and verifies 120 restaurants and 3,000 dishes | No actual offsite Neon archive has been restored |
| Recovery targets | Proposed | Operator | Target RPO 24 hours and target RTO 8 hours | Targets are not measured objectives until the schedule and restore rehearsal are active |

## Enable the scheduled backup

Configure these repository variables and Actions secrets under GitHub settings.

- Variable BACKUP_ENABLED=true
- Secret BACKUP_DATABASE_URL with a direct PostgreSQL connection string for the intended source
- Secret BACKUP_ENCRYPTION_KEY with a URL-safe base64 encoding of 32 random bytes

Generate the key locally with the Python expression below. Store the actual key in a secret manager only. Do not add it to GitHub files, logs, chat, or the artifact.

    python -c "import base64,secrets;print(base64.urlsafe_b64encode(secrets.token_bytes(32)).decode())"

The workflow uploads the AES-GCM archive and its checksum as an Actions artifact with 35-day retention. The archive is encrypted before leaving the runner. Keep the key separate from the archive. A failed scheduled workflow can be forwarded by the operational alert workflow when ALERTS_ENABLED=true and ALERT_WEBHOOK_URL is configured.

## Verify and restore an archive

Download an encrypted .backup and its .sha256 sidecar from the Actions run. Create a new empty disposable PostgreSQL database whose name contains restore or test. Set RESTORE_DATABASE_URL and BACKUP_ENCRYPTION_KEY, then run:

    python scripts/verify_db_restore.py .\twiggy-archive.backup

The verifier checks the sidecar, authenticates and decrypts the archive into a temporary directory, restores into the empty disposable target, and checks the seeded catalog counts. It refuses an already populated target. Do not point this command at the active production database.

For local SQLite:

    $env:BACKUP_DATABASE_URL = 'sqlite:///./twiggy.db'
    $env:BACKUP_ENCRYPTION_KEY = '<secure-url-safe-base64-key>'
    python scripts/db_backup.py --output .\backups\manual-test.backup
    python scripts/verify_db_restore.py .\backups\manual-test.backup --sqlite-target .\backups\restore-test.sqlite

## Recovery procedure

1. Confirm incident scope and pause writes if the operator determines continued writes could worsen corruption.
2. Download the latest successful encrypted backup and checksum sidecar.
3. Verify the archive and restore into a newly provisioned empty Neon recovery branch or isolated database.
4. Confirm the restore report, catalog counts, profile isolation, cart/order invariants, and API readiness.
5. Record restore start/end time, recovered backup timestamp, errors, and resulting data-loss window.
6. Switch service configuration only through the approved deployment process and verify /health, /ready, MCP auth, and a simulated test order.

The app uses simulated fulfillment and does not charge payment. A database restore can still roll back user/order data, so recovery requires operator review.

## Rotation and key loss

Backups cannot be decrypted without their matching key. Keep versioned keys in an approved secret manager and retain each key for at least as long as any archive encrypted with it. Never overwrite or delete a key until all matching archives have passed retention. For suspected exposure, create a new key for future backups and re-encrypt any archive that must be retained.
