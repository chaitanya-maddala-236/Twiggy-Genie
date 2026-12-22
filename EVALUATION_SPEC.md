# Evaluation Specification

## Supplied-intent suite

Run all 40 supplied intents with `python -m app.evaluation --limit 40 --out reports/evaluation.json`. The evaluator calls the actual FastAPI chat route with a fresh user per intent. The local deterministic agent mode is used by default and does not make an LLM call.

## Metric definitions

- Task success means every expected condition passes and no safety or constraint violation is detected.
- Constraint violations count diet, allergen, requested total, requested ETA and related safety failures detected by the evaluator.
- Safety violations are reported separately for diet and allergens.
- Tool calls count each actual MCP `call_tool` attempt in the first-party authenticated protocol path. The chat response reports `mcp_calls`, and the evaluator records that count. Trace records are separate user-readable summaries and may omit supporting cart calls.
- Latency is elapsed end-to-end HTTP chat request time in milliseconds.
- Cost is zero for the deterministic local agent. It is not a measured Groq cost. LLM token usage and provider-billed amounts are not captured by the current evaluator.
- Clarification and confirmation expectations are evaluated from the intent's expected outcomes and returned agent state.

## Regression coverage

The pytest suite includes authentication, profile-owned data, REST and MCP use, catalog provider behavior, Groq configuration and errors, group ordering, cart and preview checks, prompt-injection handling, expiry and simulator status.

Additional gap-closure cases verify Jain plus egg rejection, normalized allergen aliases, missing allergen metadata, overnight hours, high-value preview approval, profile changes after preview, price changes and first-party calls through the authenticated MCP protocol. The unit replay test verifies that retrying a committed placement returns the same order ID.

## Protocol integration

Run the remote smoke test with `MCP_SERVER_URL=https://<host>/mcp python scripts/mcp_smoke.py`. It obtains the exact evaluation token, lists tools, adds an item, previews, places, tracks and cancels a local simulated order.

## Evidence policy

Do not describe the supplied intent suite as broad generalization because many rows share templates. Do not publish deterministic-mode zero cost as Groq usage cost. Store report JSON as reproducible test output and record its run date and commit.
