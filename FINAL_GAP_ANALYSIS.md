# Final production-readiness gap register

This register separates working features from operational work that still needs credentials, recipients, or a verified staging branch. It does not call the project fully production-ready without those proofs. Twiggy Genie uses the seeded local commerce provider and simulated fulfillment. It does not claim live Swiggy/Zomato inventory, checkout, payment, courier dispatch, or delivery synchronization.

## Latest verification snapshot

Commit `3648688` is on `main`. GitHub Actions CI passed for that commit. On 2026-12-25, the deployed landing page, `/health`, and `/ready` returned HTTP 200, and the deployed Speech Manager and app JavaScript matched the local files by SHA-256. The current local run passed 87 Python tests with 2 PostgreSQL-only skips, all 8 Speech Manager tests, and all 40 sample intents with no safety or constraint violations. The local official MCP client smoke test completed search, menu, cart, preview, place, track, and cancel. HTTP and automated checks do not replace manual keyboard, screen-reader, zoom, high-contrast, microphone, or device-specific voice verification.

## Status summary

| Category | Status | Evidence | Remaining limitation |
| --- | --- | --- | --- |
| Core commerce and MCP product | Implemented and deployed, HTTP checked | Existing auth, API, MCP, ordering and lifecycle tests; GitHub Actions run #24; `/`, `/health`, and `/ready` returned HTTP 200 at https://twiggy-genie-pi.vercel.app/ | No full production ordering or manual assistive-technology journey was performed in this update |
| Groq credential security | Outstanding P0 | Server-side Groq configuration and error handling exist | A replacement key is not configured or verified here. Treat any key previously exposed in chat as compromised |
| Encrypted backups | Code implemented, operation inactive | AES-GCM backup format, checksum, CI restore, daily workflow and 35-day artifact retention | BACKUP_ENABLED, source DB URL, encryption key and live restore rehearsal are not configured |
| External monitoring | Code implemented, operation inactive | Uptime workflow and Slack-compatible alert workflow | No webhook recipient is configured or delivery verified. Vercel runtime logs are not monitored |
| Rate-limit cleanup | Code implemented, operation inactive | Idempotent command and daily scheduled workflow | OPERATIONS_ENABLED and maintenance database secret are not configured |
| Neon concurrency | Benchmark ready, unrun | Disposable PostgreSQL CI tests and staging benchmark script | No verified Neon staging branch connection or measured p50/p95/p99 result |
| Accessibility | Baseline with gaps | Automated markup/palette checks and prior focused manual audit | Deployed keyboard flow after voice changes, screen reader, 200%/400% zoom, high contrast and reduced-motion checks remain |
| Groq evaluation and costs | Instrumentation and runner implemented, live run pending | Provider token usage snapshot, separate 40-intent Groq evaluator and dated pricing snapshot | Requires replacement key. No actual Groq accuracy or cost report exists. Production token usage is not durably aggregated |
| Speech Manager | Implemented baseline, device testing pending | Browser TTS/STT adapters, language choices, voice selection, playback controls, queue, cancellation and deduplication | Native browser voice availability varies. ElevenLabs TTS is not connected or verified. Hindi generation in deterministic local mode is limited |
| Partner delivery integrations | External access blocked | TwiggyLocalProvider is functional; provider interfaces preserve extension points | Authorized Swiggy/Zomato partner API access is required |

## Work completed in this update

- Added chunked AES-256-GCM archive encryption, key validation, integrity checks, and an encrypted restore path.
- Added a PostgreSQL CI backup and restore test using an isolated disposable database.
- Added opt-in daily encrypted backup, cleanup, and failure-notification workflows. They remain disabled until operator secrets and variables are set.
- Made cleanup idempotent and added structured success/failure records.
- Added Groq model and token-usage capture, a separate live evaluation runner, and a dated official price snapshot.
- Added a Neon staging concurrency benchmark that refuses to run without an explicit staging URL, staging label, and confirmation flag.
- Added the browser Speech Manager and voice settings. Existing order preview and explicit confirmation remain authoritative.
- Added production-readiness status and evidence docs, including Technical, DevOps, and UI PRD addenda.

## Operational setup required

Repository variables and secrets are not configured by code changes. Before calling these workflows operational, configure BACKUP_ENABLED, BACKUP_DATABASE_URL, BACKUP_ENCRYPTION_KEY, OPERATIONS_ENABLED, MAINTENANCE_DATABASE_URL, ALERTS_ENABLED, and ALERT_WEBHOOK_URL in GitHub Actions. Confirm that the alert recipient receives a failure test.

Before calling the live Groq evaluation complete, rotate the exposed credential, store its replacement only as a server-side secret, verify the old credential is rejected, and run scripts/evaluate_groq.py with a disposable database.

Before calling Neon concurrency validated, create and verify a dedicated Neon staging branch, set STAGING_DATABASE_URL and NEON_STAGING_BRANCH outside the repository, and run scripts/neon_concurrency_benchmark.py. Do not run the benchmark against production.

## Release conclusion

The local commerce, MCP and simulated ordering product remains the core working system. This update makes several production operations reproducible and adds verification tooling. Production readiness is still conditional on credential rotation, enabled backup and alert services, a Neon staging run, and deployed assistive-technology verification. Real Swiggy/Zomato fulfilment remains unavailable without authorized partner access.
