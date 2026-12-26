# Twiggy Genie

Twiggy Genie is a working local food-ordering prototype with a cyberpunk chat UI, a commerce API, a Streamable HTTP MCP endpoint, and an order simulator. The original restaurant and dish identifiers are preserved from the supplied dataset.

## What is implemented

- Signup, login, logout, editable profile, diet, allergens, address, city, and default budget
- Dataset-backed restaurant search and menus, cart management, order preview and placement, cancellation, and order history
- Per-user bearer tokens and browser sessions
- Eight MCP tools at `/mcp` with bounded input schemas, structured output schemas and per-user bearer authentication
- Streaming chat and concise, user-facing search summaries, multi-turn clarification and cart edits, and a backend preview/confirmation gate
- Server-side diet, allergen, local opening-hours, cart-ownership, price, high-value preview, confirmation-expiry, idempotent retry and stale-snapshot checks
- Order lifecycle worker and SSE updates
- Speech Manager with server-side ElevenLabs multilingual female speech, browser voice fallback, browser speech recognition, English/Hindi/Hinglish language choice, message-level Listen and Settings-level pause/stop controls, stale-output cancellation, and duplicate auto-speech suppression
- Meal-aware discovery for breakfast, lunch, and dinner, with clearer handling when an exact dish is not present in the local catalog
- Up to three distinct, profile-eligible dish alternatives with a safe choose-instead flow that revalidates the pick and refreshes the order preview
- Story-driven, cyberpunk interface with a warm Genie character, crave-to-delivery journey rail, illustrated dish categories, order previews, and delivery art tied to actual order status
- Subtle interaction and lifecycle motion with `prefers-reduced-motion` support
- Group orders and time/weather-aware suggestions
- Configurable Groq tool-calling agent using an authenticated MCP client against the same eight tools as external assistants, plus an explicit deterministic local chat mode that needs no LLM credential
- Local provider abstractions for restaurant search, menu validation, distance-based delivery estimates, checkout and order lifecycle simulation
- Shared PostgreSQL/SQLite request limits, opaque request IDs and redacted latency/status logs
- Atomic one-active-cart-per-user database constraint with PostgreSQL race tests
- AES-GCM-encrypted SQLite/PostgreSQL backup tooling, checksum verification, isolated restore verification, and PostgreSQL CI restore tests

## Visual and voice experience

The app is a usable ordering workspace with profile/session controls, chat, live cart, group ordering, checkout preview, order history and status tracking. The opening screen gives new users suggested cravings, demo/sign-in actions, and a visual five-step journey. The Genie illustration enters from the upper-left and settles into its hero position. During a search, an animated Genie status stays visible for at least three seconds. Completed searches show a short menu-check summary instead of raw MCP tool names, along with up to three distinct eligible alternatives. When matching catalog items are at restaurants closed by their listed hours, Genie shows the actual dish, restaurant, price and hours without adding them to the cart. A follow-up asking for options reuses those verified results instead of repeating a generic no-match answer. Choosing another open option rechecks availability and restrictions, replaces the current preview, and still requires explicit confirmation before an order is placed. Ambiguous acknowledgements do not place orders, and a new request invalidates a previous preview. Delivery artwork appears only for orders whose backend status is `OUT_FOR_DELIVERY` or `DELIVERED`. A Twiggy Genie SVG favicon is included for browser tabs.

Illustrations in `web/assets/` share a cream-and-saffron Genie style. Available category art covers paneer, dosa, chicken biryani, and vegetable biryani. The source catalog does not include restaurant photography, so these are explicitly labeled category illustrations and are not presented as exact photos of a restaurant dish. The visual system uses CSS motion for the Genie, journey stages, tool traces, cards and delivery state, with reduced-motion preferences honored.

The Speech Manager uses the server-side ElevenLabs Text to Speech API for a warm, multilingual female voice. The `ELEVENLABS_API_KEY` is read only by the backend and must be stored in a deployment secret store. Voice output, voice selection and preview live in Settings. Each reply keeps a single Listen action for convenient replay. The default voice is Matilda, a pre-made voice available to this account, with `eleven_multilingual_v2` for English, Hindi, and Hinglish. An authenticated, rate-limited endpoint returns audio and never returns the key. If ElevenLabs is not configured or temporarily unavailable, the browser's installed voice is used and the interface indicates the fallback. The ElevenLabs account's free API access does not include Indian Voice Library voices, so the default API voice cannot guarantee an Indian accent. Browser speech recognition remains available where supported and still needs microphone permission. Speech text is cleaned so markdown, links, emoji, prices, ranges and repeated dash marks are handled naturally. Voice output sends the assistant reply text to ElevenLabs when enabled. Groq is instructed to reply in English, Hindi, or Hinglish. Hinglish and some common Devanagari food, diet, budget, meal-time, quantity, and confirmation phrases are normalized. Local deterministic replies remain English-first.

Food discovery is grounded in the supplied local catalog of 120 restaurants and 3,000 menu entries across six cities and eight cuisine groups. Meal-time scoring covers common Indian breakfast, lunch and dinner dishes. A particular dish still has to exist on an open restaurant menu in the selected city and satisfy the user's diet, allergen, budget and ETA limits. Missing inventory is surfaced as unavailable rather than fabricated. `TwiggyLocalProvider` is the functional default. Its estimate uses restaurant coordinates and optional customer coordinates. The sign-up and Preferences screens can request device coordinates only after the user presses the location button and accepts the browser prompt. Without coordinates, ETA uses the selected city center. `SwiggyProvider` and `ZomatoProvider` are fail-closed commerce extension points and do not call speculative order endpoints. A separate optional Swiggy Food MCP connector is described below. No production partner inventory, pricing, orders or delivery synchronization is claimed. See [Provider integration readiness](PROVIDER_INTEGRATION.md) for adapter boundaries and access conditions.

## Swiggy Food MCP browse preview

The profile dialog has an optional OAuth 2.1 PKCE connection to Swiggy Food MCP for restaurant and menu browsing. This preview is disabled by default. In development, Swiggy uses dynamic client registration, then the end user signs in and consents directly with Swiggy. Twiggy stores the scoped per-user tokens encrypted with AES-GCM. The connection can list saved addresses, search restaurants, and retrieve menu pages. It requires the user to choose among multiple saved addresses before a search.

The integration is intentionally read-only. Swiggy menus may include `isVeg`, but do not provide complete allergen data. Remote menu results are not sent to the LLM or copied into Twiggy's local cart. Swiggy cart updates, payment, and order placement remain disabled. Local Twiggy ordering continues to use the seeded catalog and simulated fulfillment.

To test the browse connection locally, set these values in your untracked `.env` file after copying `.env.example`:

```dotenv
SWIGGY_INTEGRATION_ENABLED=true
SWIGGY_REDIRECT_URI=http://localhost:8000/api/swiggy/callback
SWIGGY_TOKEN_ENCRYPTION_KEY=<URL-safe-base64-encoded-32-random-bytes>
```

Generate a local encryption key with `python -c "import base64,secrets;print(base64.urlsafe_b64encode(secrets.token_bytes(32)).decode())"`. Never commit a real key or OAuth token. On deployment, the integration remains unavailable unless production partner access, the exact HTTPS callback allowlist, and data-processing approval are all explicitly configured. Swiggy documents a platform-operator onboarding process and delegated per-user OAuth. If Swiggy-originated data is processed outside India, its data-compliance requirements also call for a DPA. See the [Swiggy delegated-auth guide](https://mcp.swiggy.com/builders/docs/start/enterprise/delegated-auth/), [platform-operator onboarding](https://mcp.swiggy.com/builders/docs/start/enterprise/), and [data and compliance rules](https://mcp.swiggy.com/builders/docs/operate/data-and-compliance/).

## Run locally

Requires Python 3.11 or newer. From this directory:

```powershell
py -3 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
Copy-Item .env.example .env
uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
```

In a second terminal, from the same directory, run the order simulator:

```powershell
.\.venv\Scripts\Activate.ps1
python -m app.worker
```

Open [http://127.0.0.1:8000](http://127.0.0.1:8000). The default database is `twiggy.db` in this directory. The app seeds the catalog on first startup. `GET /health` and `GET /ready` expose health checks.

## Groq tool calling

`LLM_PROVIDER` selects `local` or `groq`. The default is `local`, which uses deterministic, rule-based chat and needs no LLM credential. This mode is explicit in backend startup logs and chat results. Commerce APIs, catalog seeding, the local order simulator and MCP tools work independently of any LLM key.

To enable Groq, copy `.env.example` to `.env` for local development, then set `LLM_PROVIDER=groq` and replace the `GROQ_API_KEY` placeholder with a key kept in the server environment. Do not commit `.env`, put the key in browser code, or paste a real key into `.env.example`. For Vercel, add `GROQ_API_KEY` as a Production Secret and set `LLM_PROVIDER=groq` in the production environment. Redeploy after changing environment variables.

`GROQ_MODEL` defaults to `openai/gpt-oss-20b`. Set it to an active Groq model that supports tool calling, and check Groq's [supported models](https://console.groq.com/docs/models) and [tool-use documentation](https://console.groq.com/docs/tool-use/overview) before changing it. `GROQ_BASE_URL`, `GROQ_TIMEOUT_SECONDS` and `GROQ_CONNECT_TIMEOUT_SECONDS` are also configurable. The Python `LLMProvider` interface exposes `generate_response`, `stream_response`, `call_tools` and `handle_tool_results`. `GroqProvider` implements that interface. First-party tool calls use the same authenticated Streamable HTTP MCP route as external clients. Conversation history is kept with its chat session. The user's delivery address is excluded from model context.

If `LLM_PROVIDER=groq` and the key is absent, the API returns a clear configuration error and startup logs explain how to fix it. Groq network, timeout, authentication, rate-limit and model errors are reported without falling back to local chat or inventing a success. Set `LLM_PROVIDER=local` when no LLM is available.

## ElevenLabs voice replies

Set `ELEVENLABS_API_KEY` only in a backend secret store. The key needs Text to Speech access. `ELEVENLABS_VOICE_ID` defaults to Matilda, the warm multilingual pre-made voice available to this account, and `ELEVENLABS_MODEL` defaults to `eleven_multilingual_v2`. The account's free API access does not include Indian Voice Library voices, so ElevenLabs cannot guarantee an Indian accent. In Vercel, add the key as a Production Secret and redeploy. Voice replies call the authenticated `/api/voice/speech` endpoint only when Speak replies is enabled or the user selects Listen. The key is never sent to browser code. Each account is limited to 30 speech requests per minute, request text is bounded to 2,400 characters, and provider failures trigger a visible browser voice fallback.

Diet, profile allergen and current-request candidate checks run before cart additions. Menu descriptions are excluded from model context. Checkout requires an expiring server-side preview and a separate explicit yes. A cart above ₹2,000 also requires backend approval before preview creation. Exact rules are in [BUSINESS_RULES.md](BUSINESS_RULES.md).

## Docker Compose

Docker Compose starts the API, PostgreSQL, and the order simulator.

```powershell
docker compose up --build
```

Open [http://127.0.0.1:8000](http://127.0.0.1:8000). The Compose environment uses a local-only database password and should not be reused for deployment.

## Vercel deployment

Production app: [https://twiggy-genie-pi.vercel.app/](https://twiggy-genie-pi.vercel.app/)

Vercel runs the FastAPI app as a serverless function. Connect a managed PostgreSQL database before using signup, carts, or orders. Set its pooled connection string as `DATABASE_URL_POOLED` when the provider supplies one. The app falls back to `DATABASE_URL` for providers with a single connection string. Startup creates missing tables, applies the in-repo order-idempotency and active-cart uniqueness migrations, then initializes the bundled catalog while holding a PostgreSQL advisory lock. If an existing database contains multiple active carts for a user, startup fails with a specific error rather than discarding cart data. This migration hook is not a replacement for a full migration history and rollback framework. The Vercel configuration includes the web assets and catalog data in the function bundle.

The local app.worker process is not used on Vercel. Order status advances when the order status stream or tracking endpoints are read, so tracking continues while the browser is connected. The default `COMMERCE_PROVIDER=twiggy_local` uses the local order simulator, and order responses say `fulfillment_mode: SIMULATED`. A dev-only Swiggy Food MCP browse preview is available behind separate disabled-by-default configuration. Production Swiggy access, menu synchronization, checkout, delivery dispatch and provider tracking require authorized onboarding and remain unavailable here. Database-backed rate limits are shared across Vercel instances. A scheduled GitHub Actions uptime workflow checks `/health` and `/ready` every 15 minutes. Separate opt-in workflows define daily encrypted backup, rate-limit cleanup, and failure notifications. They remain disabled until their repository variables and secrets are configured. Backup artifacts use 35-day GitHub Actions retention, but an independent storage provider is not configured. See [Backup and recovery](BACKUP_AND_RECOVERY.md) and [Monitoring runbook](MONITORING_RUNBOOK.md).

## MCP setup

The endpoint is `http://127.0.0.1:8000/mcp`. Issue a test bearer token with:

```powershell
$profile = @{ diet = 'veg'; allergens = @('peanut'); city = 'Bengaluru'; budget = 500 } | ConvertTo-Json
$token = (Invoke-RestMethod -Method Post -Uri http://127.0.0.1:8000/api/eval/token -ContentType 'application/json' -Body $profile).token
```

Configure an MCP client for Streamable HTTP at `/mcp` and provide `Authorization: Bearer <token>`. A complete official Python MCP client smoke test is available:

For the deployed endpoint, use `https://twiggy-genie-pi.vercel.app/mcp`. If you assign another hostname, add it to the comma-separated `MCP_ALLOWED_HOSTS` Vercel environment variable so DNS-rebinding protection accepts that host.

```powershell
$env:MCP_SERVER_URL = 'http://127.0.0.1:8000/mcp'
python scripts/mcp_smoke.py
```

The evaluation-token endpoint exists for local and automated testing and is protected by the same shared database-backed limiter used by the public service. Keep its per-IP threshold and the endpoint response contract in review.

## Test and evaluate

```powershell
python -m pytest -q
python -m pytest -q tests/test_swiggy_connector.py
node --check web/app.js
node --check web/speech-manager.js
node --test tests/speech-manager.test.cjs
python -m compileall -q app tests scripts
python -m app.evaluation --limit 40 --out reports/evaluation.json
```

Latest deterministic local run, 2026-12-25

Latest verification: 92 Python tests passed, 2 PostgreSQL-only tests skipped on this SQLite workspace, and 10 Node Speech Manager tests passed. Swiggy OAuth, fail-closed production gates, read-only tool allowlisting, token encryption, refresh, and disconnect are covered with mocked upstream responses. CI runs the PostgreSQL concurrency and encrypted restore checks against its disposable PostgreSQL service.

| Metric | Result |
|---|---:|
| Sample intents | 40 / 40 |
| Task success | 100% |
| Constraint violations | 0 |
| Average tool calls | 12.1 |
| Average chat request latency | 2,194 ms |
| P50 / P95 / P99 chat latency | 2,560 ms / 4,487 ms / 4,802 ms |
| Maximum chat latency | 4,802 ms |
| Estimated LLM cost | $0.0000 |
| Clarification accuracy | 100% across 6 expected cases |
| Confirmation compliance | 100% across 7 expected cases |

Latency is local TestClient timing through the first-party authenticated MCP protocol bridge, not production latency. This 40-intent rerun had no samples over 60 seconds. Cost is zero because the reproducible eval runs in explicit `LLM_PROVIDER=local` mode and makes no LLM requests. This run is a baseline, not a hosted-service benchmark. The detailed per-intent report is in [reports/evaluation.json](reports/evaluation.json).

Live Groq evaluation is separate. After configuring a replacement server-side key, refresh the dated model price snapshot and run the evaluator using a disposable database:

    python scripts/evaluate_groq.py --limit 40 --out reports/evaluation-groq.json

The live evaluator records API-reported tokens and estimates input, cached-input, and output cost. It refuses to apply the gpt-oss-20b pricing snapshot to a different model and reports no cost when usage is missing. No live Groq result is claimed until the script succeeds with an uncompromised key. See [Groq evaluation report](GROQ_EVALUATION_REPORT.md).

## Production readiness and access-dependent work

The encrypted backup workflow is scheduled daily at 03:15 UTC, cleanup at 03:35 UTC, and uptime checks every 15 minutes. Backup and cleanup jobs require BACKUP_ENABLED=true and OPERATIONS_ENABLED=true. External webhook notifications require ALERTS_ENABLED=true and ALERT_WEBHOOK_URL. These workflows are code-ready but inactive until the database URLs, encryption key, recipient, and variables are configured.

PostgreSQL concurrency tests run against disposable CI Postgres. A staging-only Neon benchmark is available at scripts/neon_concurrency_benchmark.py, but no Neon branch-specific P50/P95/P99 or duplicate-order result is claimed because a verified staging connection was not available. The deployed screen-reader, zoom, high-contrast, and reduced-motion audit also remains open. Read [Final gap analysis](FINAL_GAP_ANALYSIS.md) for the evidence and limitations.

## Important endpoint map

| Route | Purpose |
|---|---|
| `POST /api/eval/token` | Create a test user and bearer token |
| `/api/auth/signup`, `/api/auth/login`, `/api/auth/logout` | Browser authentication |
| `GET/PATCH /api/profile` | Read or update preferences |
| `GET /api/restaurants`, `GET /api/restaurants/{id}/menu` | Discovery and menus |
| `/api/cart` and `/api/cart/items` | Read and edit the active cart |
| `POST /api/orders/preview`, `POST /api/orders` | Confirmation-gated checkout |
| `GET /api/orders`, `GET /api/orders/{id}`, `POST /api/orders/{id}/cancel` | History and order management |
| `GET /api/events/orders` | Order updates over SSE |
| `GET /api/swiggy/status`, `POST /api/swiggy/connect` | Optional gated Swiggy connection and OAuth start |
| `GET /api/swiggy/callback`, `POST /api/swiggy/disconnect` | PKCE callback and user-scoped token revocation |
| `/api/swiggy/addresses`, `/api/swiggy/restaurants/search`, `/api/swiggy/menu` | Optional authenticated browse preview |
| `/api/groups/{share_code}` | Shared group order flow |
| `/mcp` | Authenticated Streamable HTTP MCP transport |

## Architecture and team workflow

- [Architecture and current implementation](ARCHITECTURE.md)
- [MCP contracts](MCP_TOOL_SPEC.md)
- [REST contracts](API_CONTRACTS.md)
- [Business rules](BUSINESS_RULES.md)
- [Data dictionary](DATA_DICTIONARY.md)
- [Cart and order state machines](STATE_MACHINE.md)
- [Threat model](THREAT_MODEL.md)
- [Error catalog](ERROR_CATALOG.md)
- [Accessibility audit](ACCESSIBILITY_AUDIT.md)
- [Accessibility report](ACCESSIBILITY_REPORT.md)
- [Evaluation specification](EVALUATION_SPEC.md)
- [Operations runbook](RUNBOOK.md)
- [Development-agent protocol](AGENT_PROTOCOL.md)
- [Final gap analysis](FINAL_GAP_ANALYSIS.md)
- [Team roles, phases, and acceptance gates](TEAM_WORK_PLAN.md)
- [Cyberpunk UI specification](CYBERPUNK_UI_SPEC.md)
- [Requirement and verification checklist](REQUIREMENTS_CHECKLIST.md)
- [Provider integration readiness](PROVIDER_INTEGRATION.md)
- [Speech Manager specification](TTS_SPEC.md)
- [Backup and recovery](BACKUP_AND_RECOVERY.md)
- [Monitoring runbook](MONITORING_RUNBOOK.md)
- [Neon concurrency report](NEON_CONCURRENCY_REPORT.md)
- [Groq evaluation report](GROQ_EVALUATION_REPORT.md)
- [Technical PRD addendum](PRD_TECHNICAL.md)
- [DevOps PRD addendum](PRD_DEVOPS.md)
- [UI PRD addendum](PRD_UI.md)

The development hierarchy is a planning and review model. It is distinct from the runtime Genie workflow. The current implementation uses FastAPI, SQLAlchemy, SQLite by default (PostgreSQL supported through `DATABASE_URL`), a vanilla JavaScript frontend, and the official Python MCP SDK. `COMMERCE_PROVIDER=twiggy_local` selects the seeded local implementation behind the commerce API and MCP tools. `LLM_PROVIDER=groq` selects Groq tool calling through the `LLMProvider` interface, while `LLM_PROVIDER=local` selects deterministic local intent logic. External MCP clients invoke the same commerce operations over Streamable HTTP.

## Deployment and scope notes

- The production app is deployed at [twiggy-genie-pi.vercel.app](https://twiggy-genie-pi.vercel.app/), backed by managed Neon PostgreSQL. The public MCP endpoint is [https://twiggy-genie-pi.vercel.app/mcp](https://twiggy-genie-pi.vercel.app/mcp). Health and database readiness checks are available at `/health` and `/ready`.
- After changing a Vercel environment variable, redeploy Production before testing it. Existing deployments keep the environment values they were built with.
- `Dockerfile` and `docker-compose.yml` provide a reproducible local stack. Runtime databases and `.env` files are excluded by `.gitignore`.
- Published to the public repository the user specified at [chaitanya-maddala-236/Twiggy-Genie](https://github.com/chaitanya-maddala-236/Twiggy-Genie) on `main`.
- SQLAlchemy creates missing schema on startup and additive migrations maintain order idempotency and one active cart per user. PostgreSQL concurrency and encrypted backup/restore are tested in CI. The repo includes shared request limits, request logs and scheduled uptime, backup, cleanup, and alert workflows. The backup/cleanup/alert workflows remain disabled until operators configure their variables and secrets. An independent storage provider, WAF rules, Alembic migration history, deployment rollback automation, and Neon staging stress evidence remain open. Twiggy order fulfillment is simulated. The optional Swiggy browse preview is development-only. Production partner-backed data synchronization and order fulfillment require Swiggy/Zomato authorization.
- Weather suggestions use Open-Meteo when reachable and fall back cleanly when unavailable. The location is the user's city center unless profile coordinates are provided.
- Speech recognition depends on browser support and microphone permission. Spoken replies use ElevenLabs when its server-side key is configured, with an installed browser voice as fallback.
