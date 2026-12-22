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

## Incident response and known gaps

- For missing Groq configuration, inspect server-side environment names and provider selection. Do not share key values in logs or chat.
- For partner provider errors, use the local provider until authorized partner access is configured.
- For a suspected placement timeout, query the user's order history before retrying. Reusing the same confirmation is idempotent for an already committed order.
- `/ready` checks database connectivity. Centralized metrics, alerting, rate limits, automated backups, tested restore procedures and deployment rollback automation are not currently provided by this repository. Configure and verify them in the hosting and database services before relying on production operations.
