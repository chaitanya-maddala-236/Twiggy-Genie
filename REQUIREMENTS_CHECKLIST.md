# Requirements and self-check

Status reflects a code, test, and deployment check on 2026-12-25. The attached competition brief supplies the product requirements. Other attached design material is treated as planning guidance.

## Competition brief

| Requirement | Status | Evidence |
|---|---|---|
| M1. Signup/login, profile, preferences, per-user carts and orders | Implemented | `/api/auth/*`, `/api/profile`, session and bearer authentication, ownership checks, and isolation tests |
| M2. Dataset, search, menus, carts, orders, ETA, lifecycle, closed-restaurant rules | Implemented | 120 restaurants and 3,000 dishes in `app/seed.py`, commerce validation, distance-based ETA, order simulator, and API tests |
| Local commerce provider and partner extension points | Implemented | `RestaurantProvider`, `OrderProvider`, and `TwiggyLocalProvider` serve REST and MCP. `SwiggyProvider` and `ZomatoProvider` fail closed until authorized access exists. Orders are labeled `SIMULATED`. |
| M3. Authenticated Streamable HTTP MCP, eight tools, confirmation ID | Implemented; official SDK smoke-tested locally | `/mcp`, typed schemas, bearer auth, single-use expiring checkout confirmations, and a full local `scripts/mcp_smoke.py` run using the official Python MCP client |
| M4. Natural-language ordering, multi-turn edits, clarification, preview and consent | Implemented | Genie and the optional Groq tool-calling path use the shared registered MCP handlers. Ambiguous acknowledgements do not place orders, a new request invalidates an earlier preview, and quantity edits require one unambiguous active cart item. |
| M5. Diet, allergen, budget, restaurant-state and prompt-injection guardrails | Implemented in server code | Commerce validation and agent-level checks. Catalog text is treated as data, and allergen/diet failures are covered by tests and the evaluation set. |
| M6. At least 25 sample intents with success, violations, calls, latency and cost | Implemented | Fresh 40-intent run in `reports/evaluation.json`; 40/40 task success, no safety or constraint violations, 12.1 average tool calls, 2,194 ms average local latency, $0 because the evaluation explicitly selects local deterministic chat |
| G1. Streaming with readable tool-call trace | Implemented | SSE `/api/chat`, compact progress messages, and chat token events |
| G2. Preference memory from past orders | Implemented | “My usual” lookup with prior-order context, covered by `test_hinglish_multiturn_order_and_preference_memory` |
| G3. Live order updates in chat | Implemented | Authenticated SSE `/api/events/orders`, browser EventSource, and lifecycle simulator |
| Server-side LLM provider configuration | Implemented | `LLMProvider` and `GroqProvider`, server-only environment configuration, explicit local mode, sanitized timeout/provider errors, and no fallback after Groq failure |

## Bonus features

| Feature | Status | Evidence and limits |
|---|---|---|
| Voice ordering | Implemented with browser support dependency; enhanced TTS pending | Web Speech API input and output. Recognition requires browser support and microphone permission. Available voice catalogs differ by device. ElevenLabs is not connected yet. Its API key must be stored server-side before natural-voice playback can be verified. |
| Hinglish | Implemented | Romanized and Devanagari food, diet, budget, quantity and meal-time normalization |
| Group orders | Implemented | Shared link/code, participant membership, per-member eligibility, host checkout and tests |
| Time and weather suggestions | Implemented with fallback | `/api/recommendations/context`, time-of-day logic and Open-Meteo with local fallback |

## Additional product work

| Requirement | Status | Notes |
|---|---|---|
| Meal-aware breakfast, lunch and dinner discovery | Implemented | Recommendations use the supplied catalog and current city, profile and availability constraints. Missing menu items are reported as unavailable. |
| Alternatives and safe replacement | Implemented | Up to three eligible alternatives can be offered. A chosen item is revalidated and previewed again. |
| Cyberpunk landing, illustrations and motion | Implemented | Landing page, Genie entrance, dish-category art, order journey and status art with reduced-motion support |
| User trust and recovery details | Implemented | Checkout items show diet and catalog allergen notes, the UI explains cross-contact limits, failed chat responses preserve the draft, and modals restore keyboard focus |
| Browser favicon | Implemented | Original Twiggy Genie SVG favicon at `web/assets/favicon.svg` |
| Public repository and live deployment | Deployed | Public GitHub `chaitanya-maddala-236/Twiggy-Genie`; Vercel production app backed by managed Neon PostgreSQL |
| Groq tool-calling agent | Implemented; live credential verification pending | `LLM_PROVIDER=groq` and server-side `GROQ_API_KEY`; `GROQ_MODEL` is configurable. Provider and failure behavior are covered by mocked tests. No live Groq request was made in this audit. `LLM_PROVIDER=local` keeps commerce and deterministic chat available without credentials. |
| Live Swiggy/Zomato providers | Future adapters only | `SwiggyProvider` and `ZomatoProvider` fail closed. No partner credentials or live data are claimed. Current catalog, checkout and delivery are simulated. See [provider integration readiness](PROVIDER_INTEGRATION.md). |
| Operational hardening | Partial | Public abuse controls, rate limiting, structured monitoring and migration history remain production-hardening work. |

## Verification run

- `python -m pytest -q` — 87 passed, 2 PostgreSQL-only tests skipped on the local SQLite workspace
- `node --check web/app.js` and `node --check web/speech-manager.js` — passed
- `node --test tests/speech-manager.test.cjs` — 8 passed
- `python -m compileall -q app tests scripts` and `git diff --check` — passed
- `python -m app.evaluation --limit 40` — 40/40 success, zero safety or constraint violations, 12.1 average tool calls, 2,194 ms average, 2,560 ms P50, 4,487 ms P95, 4,802 ms P99, $0 local-mode cost
- `python scripts/mcp_smoke.py` against an isolated local FastAPI instance — official MCP client completed restaurant search, menu retrieval, cart add/view, preview, place, track, and cancel
- Production landing page, `GET /health`, and `GET /ready` — HTTP 200; readiness reported the database and shared limiter connected
- Deployed `app.js` and `speech-manager.js` matched the local files by SHA-256
- Public GitHub repository confirmed. GitHub Actions CI passed for current commit `3648688`
- Groq provider behavior passed mocked tests. No live Groq request was made during this audit. Browser speech tests passed, while microphone and device-specific voice playback were not manually exercised.

The evaluation timing is local TestClient timing, not production latency. Cost is zero because the reproducible evaluation uses `LLM_PROVIDER=local` and sends no requests to an LLM provider. Real Swiggy/Zomato ordering remains unavailable without partner authorization. Backups, alert delivery, and Neon staging stress validation remain operational gaps. The detailed per-intent report is in [reports/evaluation.json](reports/evaluation.json).
