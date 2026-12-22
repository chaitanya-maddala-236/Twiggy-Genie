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
- Voice input and spoken responses through browser Web Speech APIs, with English and Hinglish (Romanized or Devanagari) transcript handling and best-effort preference for an Indian female voice
- Meal-aware discovery for breakfast, lunch, and dinner, with clearer handling when an exact dish is not present in the local catalog
- Up to three distinct, profile-eligible dish alternatives with a safe choose-instead flow that revalidates the pick and refreshes the order preview
- Story-driven, cyberpunk interface with a warm Genie character, crave-to-delivery journey rail, illustrated dish categories, order previews, and delivery art tied to actual order status
- Subtle interaction and lifecycle motion with `prefers-reduced-motion` support
- Group orders and time/weather-aware suggestions
- Configurable Groq tool-calling agent using an authenticated MCP client against the same eight tools as external assistants, plus an explicit deterministic local chat mode that needs no LLM credential
- Local provider abstractions for restaurant search, menu validation, distance-based delivery estimates, checkout and order lifecycle simulation
- Shared PostgreSQL/SQLite request limits, opaque request IDs and redacted latency/status logs
- Atomic one-active-cart-per-user database constraint with PostgreSQL race tests
- SQLite and PostgreSQL backup/checksum scripts plus an isolated restore verifier exercised in CI

## Visual and voice experience

The app is a usable ordering workspace with profile/session controls, chat, live cart, group ordering, checkout preview, order history and status tracking. The opening screen gives new users suggested cravings, demo/sign-in actions, and a visual five-step journey. The Genie illustration enters from the upper-left and settles into its hero position. During a search, an animated Genie status stays visible for at least three seconds. Completed searches show a short menu-check summary instead of raw MCP tool names, along with up to three distinct eligible alternatives. Choosing another option rechecks availability and restrictions, replaces the current preview, and still requires explicit confirmation before an order is placed. Ambiguous acknowledgements do not place orders, and a new request invalidates a previous preview. Delivery artwork appears only for orders whose backend status is `OUT_FOR_DELIVERY` or `DELIVERED`. A Twiggy Genie SVG favicon is included for browser tabs.

Illustrations in `web/assets/` share a cream-and-saffron Genie style. Available category art covers paneer, dosa, chicken biryani, and vegetable biryani. The source catalog does not include restaurant photography, so these are explicitly labeled category illustrations and are not presented as exact photos of a restaurant dish. The visual system uses CSS motion for the Genie, journey stages, tool traces, cards and delivery state, with reduced-motion preferences honored.

The microphone and spoken-response controls use browser Web Speech APIs. Speech synthesis ranks available `hi-IN` and `en-IN` voices and names commonly associated with female voices, with a warm rate and pitch setting. Browser voice catalogs vary, so the requested voice cannot be guaranteed on every device. Recognition and speech synthesis depend on browser support, and microphone input also needs user permission. If a browser lacks either API, the composer explains which voice capability is unavailable while typed chat remains available. Hinglish support includes common Romanized and Devanagari food, dietary, budget, meal-time and quantity phrases.

Food discovery is grounded in the supplied local catalog of 120 restaurants and 3,000 menu entries across six cities and eight cuisine groups. Meal-time scoring covers common Indian breakfast, lunch and dinner dishes. A particular dish still has to exist on an open restaurant menu in the selected city and satisfy the user's diet, allergen, budget and ETA limits. Missing inventory is surfaced as unavailable rather than fabricated. `TwiggyLocalProvider` is the functional default. Its estimate uses restaurant coordinates and optional customer coordinates. The sign-up and Preferences screens can request device coordinates only after the user presses the location button and accepts the browser prompt. Without coordinates, ETA uses the selected city center. `SwiggyProvider` and `ZomatoProvider` are fail-closed extension points and do not call speculative endpoints. No live partner inventory, pricing, orders or delivery data are claimed. See [Provider integration readiness](PROVIDER_INTEGRATION.md) for the adapter boundaries and access conditions.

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

The local `app.worker` process is not used on Vercel. Order status advances when the order status stream or tracking endpoints are read, so tracking continues while the browser is connected. The default `COMMERCE_PROVIDER=twiggy_local` uses the local order simulator, and order responses say `fulfillment_mode: SIMULATED`. Live Swiggy or Zomato menus, checkout, delivery dispatch and provider tracking require authorized partner access. Database-backed rate limits are shared across Vercel instances. A scheduled GitHub Actions uptime workflow checks `/health` and `/ready` every 15 minutes. Configure alert recipients and log retention in GitHub/Vercel. Backups are not uploaded to repository or Actions storage. Use the scripts and secure offsite-storage procedure in [RUNBOOK.md](RUNBOOK.md).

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
node --check web/app.js
python -m compileall -q app tests scripts
python -m app.evaluation --limit 40 --out reports/evaluation.json
```

Latest local run, 2026-12-22

| Metric | Result |
|---|---:|
| Sample intents | 40 / 40 |
| Task success | 100% |
| Constraint violations | 0 |
| Average tool calls | 12.1 |
| Average chat request latency | 4176.33 ms |
| Estimated LLM cost | $0.0000 |
| Clarification accuracy | 100% across 6 expected cases |
| Confirmation compliance | 100% across 7 expected cases |

Latency is local TestClient timing through the first-party authenticated MCP protocol bridge. Cost is zero because the reproducible eval runs in explicit `LLM_PROVIDER=local` mode and makes no LLM requests. This run is a baseline, not a hosted-service benchmark. The detailed per-intent report is in [reports/evaluation.json](reports/evaluation.json).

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
- [Evaluation specification](EVALUATION_SPEC.md)
- [Operations runbook](RUNBOOK.md)
- [Development-agent protocol](AGENT_PROTOCOL.md)
- [Final gap analysis](FINAL_GAP_ANALYSIS.md)
- [Team roles, phases, and acceptance gates](TEAM_WORK_PLAN.md)
- [Cyberpunk UI specification](CYBERPUNK_UI_SPEC.md)
- [Requirement and verification checklist](REQUIREMENTS_CHECKLIST.md)
- [Provider integration readiness](PROVIDER_INTEGRATION.md)

The development hierarchy is a planning and review model. It is distinct from the runtime Genie workflow. The current implementation uses FastAPI, SQLAlchemy, SQLite by default (PostgreSQL supported through `DATABASE_URL`), a vanilla JavaScript frontend, and the official Python MCP SDK. `COMMERCE_PROVIDER=twiggy_local` selects the seeded local implementation behind the commerce API and MCP tools. `LLM_PROVIDER=groq` selects Groq tool calling through the `LLMProvider` interface, while `LLM_PROVIDER=local` selects deterministic local intent logic. External MCP clients invoke the same commerce operations over Streamable HTTP.

## Deployment and scope notes

- The production app is deployed at [twiggy-genie-pi.vercel.app](https://twiggy-genie-pi.vercel.app/), backed by managed Neon PostgreSQL. The public MCP endpoint is [https://twiggy-genie-pi.vercel.app/mcp](https://twiggy-genie-pi.vercel.app/mcp). Health and database readiness checks are available at `/health` and `/ready`.
- `Dockerfile` and `docker-compose.yml` provide a reproducible local stack. Runtime databases and `.env` files are excluded by `.gitignore`.
- Published to the public repository the user specified at [chaitanya-maddala-236/Twiggy-Genie](https://github.com/chaitanya-maddala-236/Twiggy-Genie) on `main`.
- SQLAlchemy creates missing schema on startup and additive migrations maintain order idempotency and one active cart per user. PostgreSQL concurrency and backup/restore are tested in CI. The repo includes shared request limits, request logs and a scheduled uptime workflow. Offsite backup scheduling/storage, external alerting, WAF rules, Alembic migration history, and deployment rollback automation remain operator responsibilities. Order fulfillment is simulated. Live Swiggy or Zomato menu, checkout, dispatch, and tracking integrations need partner API access.
- Weather suggestions use Open-Meteo when reachable and fall back cleanly when unavailable. The location is the user's city center unless profile coordinates are provided.
- Web Speech support depends on browser support and permissions. Voice controls do not grant permission automatically.
