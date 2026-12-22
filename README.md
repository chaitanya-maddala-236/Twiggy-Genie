# Twiggy Genie

Twiggy Genie is a working local food-ordering prototype with a cyberpunk chat UI, a commerce API, a Streamable HTTP MCP endpoint, and an order simulator. The original restaurant and dish identifiers are preserved from the supplied dataset.

## What is implemented

- Signup, login, logout, editable profile, diet, allergens, address, city, and default budget
- Dataset-backed restaurant search and menus, cart management, order preview and placement, cancellation, and order history
- Per-user bearer tokens and browser sessions
- Eight typed MCP tools at `/mcp`, with per-user bearer authentication
- Streaming chat and concise, user-facing search summaries, multi-turn clarification and cart edits, and a backend preview/confirmation gate
- Server-side diet, allergen, restaurant-open, cart-ownership, confirmation-expiry, replay, and stale-cart checks
- Order lifecycle worker and SSE updates
- Voice input and spoken responses through browser Web Speech APIs, with English and Hinglish (Romanized or Devanagari) transcript handling and best-effort preference for an Indian female voice
- Meal-aware discovery for breakfast, lunch, and dinner, with clearer handling when an exact dish is not present in the local catalog
- Up to three distinct, profile-eligible dish alternatives with a safe choose-instead flow that revalidates the pick and refreshes the order preview
- Story-driven, cyberpunk interface with a warm Genie character, crave-to-delivery journey rail, illustrated dish categories, order previews, and delivery art tied to actual order status
- Subtle interaction and lifecycle motion with `prefers-reduced-motion` support
- Group orders and time/weather-aware suggestions
- Groq tool-calling agent using the same eight commerce tools, with a deterministic local fallback when no Groq key is configured

## Visual and voice experience

The app is a usable ordering workspace with profile/session controls, chat, live cart, group ordering, checkout preview, order history and status tracking. The opening screen gives new users suggested cravings, demo/sign-in actions, and a visual five-step journey. The Genie illustration enters from the upper-left and settles into its hero position. During a search, an animated Genie status stays visible for at least three seconds. Completed searches show a short menu-check summary instead of raw MCP tool names, along with up to three distinct eligible alternatives. Choosing another option rechecks availability and restrictions, replaces the current preview, and still requires explicit confirmation before an order is placed. Ambiguous acknowledgements do not place orders, and a new request invalidates a previous preview. Delivery artwork appears only for orders whose backend status is `OUT_FOR_DELIVERY` or `DELIVERED`. A Twiggy Genie SVG favicon is included for browser tabs.

Illustrations in `web/assets/` share a cream-and-saffron Genie style. Available category art covers paneer, dosa, chicken biryani, and vegetable biryani. The source catalog does not include restaurant photography, so these are explicitly labeled category illustrations and are not presented as exact photos of a restaurant dish. The visual system uses CSS motion for the Genie, journey stages, tool traces, cards and delivery state, with reduced-motion preferences honored.

The microphone and spoken-response controls use browser Web Speech APIs. Speech synthesis ranks available `hi-IN` and `en-IN` voices and names commonly associated with female voices, with a warm rate and pitch setting. Browser voice catalogs vary, so the requested voice cannot be guaranteed on every device. Recognition and speech synthesis depend on browser support, and microphone input also needs user permission. If a browser lacks either API, the composer explains which voice capability is unavailable while typed chat remains available. Hinglish support includes common Romanized and Devanagari food, dietary, budget, meal-time and quantity phrases.

Food discovery is grounded in the supplied local catalog of 120 restaurants and 3,000 menu entries across six cities and eight cuisine groups. Meal-time scoring covers common Indian breakfast, lunch and dinner dishes. A particular dish still has to exist on an open restaurant menu in the selected city and satisfy the user's diet, allergen, budget and ETA limits. Missing inventory is surfaced as unavailable rather than fabricated. Live Swiggy and Zomato menus, prices, ordering and tracking are not connected in this prototype. See [Provider integration readiness](PROVIDER_INTEGRATION.md) for current access conditions and the adapter plan.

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

Set `GROQ_API_KEY` in the process environment or deployment secret store to enable the hosted LLM. `GROQ_MODEL` defaults to `openai/gpt-oss-20b`. The agent calls the same registered restaurant, menu, cart and order tool handlers used by `/mcp`. Without the key, chat uses the deterministic local agent. Never commit a real key or put it in browser-side JavaScript. Chat text is sent to Groq when the key is configured. The app does not send the user's delivery address to the model.

Diet, profile allergen and request-level allergen checks run in server code before cart additions. Menu descriptions are excluded from model context. Checkout still requires an expiring server-side preview and a separate explicit yes. A cart above ₹2,000 adds a further confirmation before the preview is created.

## Docker Compose

Docker Compose starts the API, PostgreSQL, and the order simulator.

```powershell
docker compose up --build
```

Open [http://127.0.0.1:8000](http://127.0.0.1:8000). The Compose environment uses a local-only database password and should not be reused for deployment.

## Vercel deployment

Production app: [https://twiggy-genie-pi.vercel.app/](https://twiggy-genie-pi.vercel.app/)

Vercel runs the FastAPI app as a serverless function. Connect a managed PostgreSQL database before using signup, carts, or orders. Set its pooled connection string as `DATABASE_URL_POOLED` when the provider supplies one. The app falls back to `DATABASE_URL` for providers with a single connection string. Startup creates the schema and initializes the bundled catalog while holding a PostgreSQL advisory lock, so concurrent serverless cold starts do not race on table creation or dataset inserts. The Vercel configuration includes the web assets and catalog data in the function bundle.

The local `app.worker` process is not used on Vercel. Order status advances when the order status stream or tracking endpoints are read, so tracking continues while the browser is connected. This remains a simulated ordering prototype. Live Swiggy or Zomato menus, checkout, delivery dispatch, and provider tracking need the partner access described in [Provider integration readiness](PROVIDER_INTEGRATION.md). Public production use also needs deployment-grade abuse controls and monitoring.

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
$env:TWIGGY_TEST_TOKEN = $token
python scripts/mcp_smoke.py
```

The evaluation-token endpoint exists for local/automated testing. Do not expose it publicly without adding rate limits and a deployment-specific access policy.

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
| Average tool calls | 13.45 |
| Average chat request latency | 333.19 ms |
| Estimated LLM cost | $0.0000 |

Latency is local TestClient timing and the cost is zero because the reproducible eval runs with the deterministic fallback and does not call an LLM provider. This run is a baseline, not a hosted-service benchmark. The detailed per-intent report is in [reports/evaluation.json](reports/evaluation.json).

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
- [Team roles, phases, and acceptance gates](TEAM_WORK_PLAN.md)
- [Cyberpunk UI specification](CYBERPUNK_UI_SPEC.md)
- [Requirement and verification checklist](REQUIREMENTS_CHECKLIST.md)
- [Provider integration readiness](PROVIDER_INTEGRATION.md)

The development hierarchy is a planning and review model. It is distinct from the runtime Genie workflow. The current implementation uses FastAPI, SQLAlchemy, SQLite by default (PostgreSQL supported through `DATABASE_URL`), a vanilla JavaScript frontend, and the official Python MCP SDK. With `GROQ_API_KEY` set, Genie uses Groq tool calling and dispatches through the same registered MCP handlers in-process. External MCP clients invoke those handlers over Streamable HTTP. Without a provider key, chat falls back to deterministic local intent logic.

## Deployment and scope notes

- The production app is deployed at [twiggy-genie-pi.vercel.app](https://twiggy-genie-pi.vercel.app/), backed by managed Neon PostgreSQL. The public MCP endpoint is [https://twiggy-genie-pi.vercel.app/mcp](https://twiggy-genie-pi.vercel.app/mcp). Health and database readiness checks are available at `/health` and `/ready`.
- `Dockerfile` and `docker-compose.yml` provide a reproducible local stack. Runtime databases and `.env` files are excluded by `.gitignore`.
- Published to the public repository the user specified at [chaitanya-maddala-236/Twiggy-Genie](https://github.com/chaitanya-maddala-236/Twiggy-Genie) on `main`.
- Database schema creation is handled by SQLAlchemy at startup. Alembic migration history, production rate limiting, structured observability, and CI deployment promotion are not implemented in this prototype. Order fulfillment is simulated. Live Swiggy or Zomato menu, checkout, dispatch, and tracking integrations need partner API access.
- Weather suggestions use Open-Meteo when reachable and fall back cleanly when unavailable. The location is the user's city center unless profile coordinates are provided.
- Web Speech support depends on browser support and permissions. Voice controls do not grant permission automatically.
