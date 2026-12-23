# Runbook

## Local setup

1. Use Python 3.11 or newer.
2. Copy `.env.example` to an ignored local `.env` if you need local overrides.
3. Install `requirements.txt`.
4. Run `python -m app.seed` to idempotently seed the supplied catalog.
5. Start with `uvicorn app.main:app --host 127.0.0.1 --port 8000` or `docker compose up --build`.
6. Check `/health` and `/ready`.

Commerce, seed and MCP tests work without a Groq key. Use `LLM_PROVIDER=local` for deterministic local Genie. To enable Groq set `LLM_PROVIDER=groq`, `GROQ_API_KEY` and `GROQ_MODEL` in the server environment. Never place a real key in the frontend or repository.

## Vercel and database

The app uses `DATABASE_URL` or `DATABASE_URL_POOLED`. The deployment database is Neon PostgreSQL. The in-repo migration hook is additive and idempotently adds the order confirmation digest and unique index. It is not a general migration framework and has no automated rollback engine.

Vercel's deployment configuration and CI workflow are in the repository. Confirm deployment health, `/ready`, catalog counts and a fresh evaluator token after a release. Do not print database or LLM secrets during checks.

## Provider status

`COMMERCE_PROVIDER=twiggy_local` uses the seeded local catalog and simulator. Swiggy and Zomato providers fail closed until authorized partner credentials and an approved API contract exist. A local `PLACED` order is not a partner order. Payment mode is `NOT_CHARGED`.

## Checks

```powershell
python -m compileall -q app tests scripts
python -m pytest -q
python -m app.evaluation --limit 40 --out reports/evaluation.json
python scripts/mcp_smoke.py
```

The remote MCP smoke test uses the production URL only when `MCP_SERVER_URL` is set. It creates a test identity and simulated order.

## Rate limits and request logs

The app uses atomic fixed-window counters stored in PostgreSQL or SQLite, so limits are shared by Vercel instances that use the same database. Defaults are 10 signup attempts, 20 login attempts, and 120 evaluator-token requests per client IP per minute. Authenticated REST and MCP have a 300-request per user per minute ceiling. Chat has a stricter 60-request per user per minute ceiling. `429` responses include `Retry-After`. On Vercel, IP rules use the platform's `X-Forwarded-For` header. Local deployments use the socket peer address.

Request logs include an opaque request ID, route template, method, status and elapsed milliseconds. They exclude request bodies, tokens, user identifiers and delivery addresses. Configure log retention and alerting in Vercel before public production use. The opt-in GitHub Actions cleanup workflow removes rate-limit buckets inactive for 24 hours when its operator variable and database secret are configured.

## Backups and restore checks

Create a backup with `python scripts/db_backup.py --output backups/twiggy-<utc>.backup`. For SQLite it uses the online backup API and verifies database integrity. For PostgreSQL it requires `pg_dump` and `pg_restore` and creates a custom-format archive. Set `BACKUP_DATABASE_URL` to a direct, non-pooled PostgreSQL URL for Neon because dump tools need a direct PostgreSQL connection. When `BACKUP_ENCRYPTION_KEY` is set, the script encrypts the custom or SQLite archive using AES-GCM and writes a SHA-256 sidecar. Keep the key in a secret manager and restrict file permissions on POSIX systems.

The opt-in daily workflow uploads only the encrypted archive and checksum to GitHub Actions artifacts with 35-day retention. It is disabled until BACKUP_ENABLED, BACKUP_DATABASE_URL, and BACKUP_ENCRYPTION_KEY are configured. The artifact is stored outside Neon but no second provider is configured. Verify an archive in an empty disposable SQLite target with `python scripts/verify_db_restore.py backups/twiggy-<utc>.backup --sqlite-target C:/safe/tmp/twiggy-restore.sqlite`. For PostgreSQL set `RESTORE_DATABASE_URL` to an empty non-production database whose name contains `restore` or `test`, then run the same command. Set BACKUP_ENCRYPTION_KEY for encrypted archives. The verifier refuses non-empty PostgreSQL targets and checks that 120 restaurants and 3,000 dishes are present. Retain the result without logging customer data.

## Incident response and known gaps

- For missing Groq configuration, inspect server-side environment names and provider selection. Do not share key values in logs or chat.
- For partner provider errors, use the local provider until authorized partner access is configured.
- For a suspected placement timeout, query the user's order history before retrying. Reusing the same confirmation is idempotent for an already committed order.
- `/ready` checks catalog and rate-limiter database access. Encrypted backup, rate-limit cleanup, and external alert workflows are available but inactive until operators configure their secrets and variables. WAF rules, external log retention and deployment rollback automation remain unconfigured.
