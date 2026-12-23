# Groq evaluation and cost report

## Status

**Live evaluation code implemented. No live result is claimed.**

scripts/evaluate_groq.py runs the supplied intents through the live server-side Groq agent. It creates test users in a disposable local SQLite database by default, never puts the API key in a command argument, and writes a separate report from the deterministic local evaluation.

The live report includes model, provider-reported input/output/cached token usage, per-intent and aggregate latency, MCP call count, task success, constraint violations, clarification accuracy, and estimated cost. If usage is missing, cost is null. If the configured model differs from the pricing snapshot, the run stops instead of applying another model's rate.

| Requirement | Status | Owner | Evidence | Remaining limitation |
| --- | --- | --- | --- | --- |
| Deterministic sample-intent evaluation | Implemented | Application | python -m app.evaluation --limit 40 and reports/evaluation.json | Measures local deterministic logic only |
| Groq response usage collection | Implemented | Application | GroqProvider.usage_snapshot() and mocked unit test | No live provider response collected in this workspace |
| Live 40-intent Groq run | Ready, not run | Operator | scripts/evaluate_groq.py | Requires an uncompromised server-side GROQ_API_KEY |
| Current model price snapshot | Dated snapshot | Operator | data/groq_pricing.json | Must refresh before each evaluation. Prices can change |

## Pricing methodology

The dated snapshot is for openai/gpt-oss-20b. It records input $0.17, cached input $0.09, and output $0.36 per million tokens from Groq's [official model page](https://console.groq.com/docs/model/openai/gpt-oss-20b), retrieved 2026-12-22. Cost is an estimate calculated from provider-reported usage. It does not equal an invoice and excludes taxes, credits, or billing adjustments.

## Live run setup

After rotating any exposed key, add the replacement as a server environment secret and run the evaluation locally with it set through an approved secret manager. The script writes to .groq-eval.db unless GROQ_EVAL_DATABASE_URL is explicitly supplied. Use only a disposable database. Never commit the key, database URL, or an unredacted environment dump.

No successful live result, cost, or model-accuracy claim is included until the command completes with verified usage.
