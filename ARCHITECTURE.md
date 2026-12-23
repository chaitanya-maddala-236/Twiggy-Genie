# Twiggy Genie system architecture

## 1. Goal and boundaries

Twiggy Genie accepts natural-language food requests, finds suitable restaurants and dishes, maintains a user-owned cart, and places an order only after the user has reviewed and confirmed it. External MCP clients and the Genie web app share the same ordering tools and server-side commerce rules.

There are two separate architectures.

1. The development team hierarchy plans, builds, tests, and accepts the product.
2. The runtime product architecture handles user requests and orders.

The team hierarchy is documented in [TEAM_WORK_PLAN.md](TEAM_WORK_PLAN.md). Runtime agent stages are modules in one orchestration workflow. They are not separate autonomous services for the first release.

## 2. Implemented stack

| Area | Current implementation |
|---|---|
| API and commerce domain | Python 3.11+, FastAPI, SQLAlchemy |
| Browser UI | Static HTML, CSS, and JavaScript served by FastAPI |
| MCP | Official Python MCP SDK, Streamable HTTP, mounted at `/mcp` |
| Database | SQLite for local use, managed Neon PostgreSQL in production |
| Agent | Optional Groq tool-calling workflow with a deterministic local fallback |
| Live updates | Server-Sent Events for chat and order status |
| Evaluation | Python end-to-end sample-intent runner |
| Tests | Pytest API, safety, auth, MCP protocol, and group-order tests |

The API and MCP transport run in one FastAPI process. The simulator runs as a separate process locally. The Genie agent uses the official MCP Python client against the mounted Streamable HTTP app through an in-process ASGI transport and forwards the authenticated user's bearer token. External clients use the same endpoint over HTTP. Both paths exercise the registered tool schemas, authentication middleware and business guards. This avoids a serverless network self-call. When `GROQ_API_KEY` is configured, Genie uses Groq function/tool calling. Without the key, the deterministic workflow is used. The current deployment's LLM configuration must be checked in Vercel before claiming which mode is live.

The Docker Compose setup uses PostgreSQL for local container testing. The single-process FastAPI app and local SQLite default keep direct development simple.

## 3. Runtime component view

```mermaid
flowchart LR
    Browser[Genie web browser] --> API[FastAPI app and static web]
    API --> Agent[Groq tool caller or deterministic fallback]
    Agent --> Domain[Shared commerce domain]
    External[External MCP client] --> MCP[Streamable HTTP at /mcp]
    MCP --> Domain
    API --> Domain
    Domain --> DB[(SQLite local or Neon PostgreSQL production)]
    Browser --> SwiggyRoutes[Optional read-only Swiggy routes]
    SwiggyRoutes --> SwiggyMCP[Swiggy Food MCP]
    SwiggyRoutes --> DB
    Worker[Order lifecycle worker] --> DB
    API --> Events[Order event stream]
    Events --> Browser
```

### Deployable responsibilities

- **Web UI** handles signup, chat, profile controls, cart display, group ordering, and order views. It uses browser cookies for its web session.
- **Genie workflow** extracts intent, manages conversation state, asks for clarification, applies hard constraints in server code, and waits for preview confirmation. It uses Groq tool calling when configured and a deterministic fallback otherwise. Tool traces are sent through SSE.
- **MCP server** authenticates the bearer token, exposes the eight bounded-input and structured-output tools, and calls the commerce domain. The first-party agent reaches it through `app/mcp_client.py` and the same Streamable HTTP route.
- **Commerce domain** owns profile data, restaurant/menu queries, carts, previews, orders, cancellation, authorization, and safety guards.
- **Database** is the source of truth for users, catalogue, carts, confirmations, orders, group orders, and order events.
- **Order lifecycle worker** advances accepted orders through the simulator and records each transition once.
- **Optional Swiggy browse connector** uses per-user OAuth 2.1 PKCE and encrypted token storage to list Swiggy addresses, search open restaurants, and read menus. The browser calls dedicated routes. Remote content stays outside the Genie agent, local carts, and local order simulator. The connector is disabled by default and production-gated. It does not place Swiggy orders.

Use stateless Streamable HTTP for the MCP server initially because cart and order state already lives in PostgreSQL. Add session state only if a later MCP feature needs resumability or server-to-client notifications.

## 4. Request flows

### External assistant ordering

1. The user provides an MCP bearer token to a compatible client.
2. The client calls `https://<host>/mcp` using Streamable HTTP.
3. The MCP server validates the token and derives the user ID from it. Tool inputs never select another user.
4. The MCP server calls the Commerce API. The API applies ownership and safety rules before reading or changing state.
5. The client calls `preview_order`, presents its result, and calls `place_order` only after the user agrees.

### Genie web ordering

1. The user signs into Genie. The browser receives an HttpOnly session cookie.
2. FastAPI resolves the cookie to a server-side user identity.
3. The agent converts the message into structured constraints and merges current request constraints with the user's profile.
4. The agent calls the shared commerce domain operations also used by the MCP tools, so both paths enforce the same backend restrictions.
5. The UI renders tool progress, recommendations, and the authoritative cart snapshot.
6. Before placement, the user sees the complete preview with prices, address, and ETA. Changes after preview invalidate that preview.
7. The order worker updates status. The web app receives updates through SSE, while external clients can use `track_order`.

## 5. Repository layout

The tree immediately below was the proposed modular layout from the design phase. The working implementation is a compact single-process Python app with this layout:

```text
app/                FastAPI routes, SQLAlchemy models, commerce, MCP, agent, groups, worker, evaluation
web/                Static HTML, CSS, and JavaScript cyberpunk UI
data/source/        Supplied restaurant, dish, and intent data
tests/              Pytest API, auth, safety, MCP, group, and workflow tests
scripts/            Official MCP client smoke test
reports/            Evaluation JSON
```

```text
app/
  main.py              FastAPI routes, auth, chat, SSE, MCP mount
  db.py                SQLAlchemy models, engine, and sessions
  commerce.py          Catalog, safety, cart, preview, orders, ETA
  mcp_server.py        Streamable HTTP transport and eight MCP tools
  agent.py             Deterministic chat workflow and conversation memory
  groups.py            Shared group-order service
  worker.py            Order lifecycle simulator
  evaluation.py        End-to-end sample-intent runner
web/
  index.html           App shell and modals
  styles.css           Responsive cyberpunk theme
  app.js               Browser interactions and SSE clients
data/source/           Supplied catalog and intent JSON/CSV
tests/                 Pytest API, security, MCP, group, and workflow tests
scripts/mcp_smoke.py   Official Python MCP client smoke test
reports/               Evaluation JSON report
```

Keep the original restaurant and dish identifiers during import. Dataset descriptions and dish text are untrusted content. They must be rendered and searched as data, never concatenated into system prompts or treated as instructions.

## 6. Commerce domain and data model

### Core tables

| Table | Important fields and constraints |
|---|---|
| `users` | UUID primary key, email, password hash, created time |
| `user_profiles` | User ID, city, diet, allergens, budget, address, latitude, longitude |
| `restaurants` | Source ID such as `R001`, name, city, cuisine, description, coordinates, rating, hours, open flag |
| `dishes` | Source ID such as `D0001`, restaurant ID, name, veg type, Jain flag, spice, allergens, price, prep minutes, rating |
| `carts` | UUID, user ID, restaurant ID, status, monotonic revision |
| `cart_items` | Cart ID, dish ID, quantity, unit-price snapshot |
| `order_confirmations` | Opaque ID, user ID, cart ID, cart revision/hash, total snapshot, expiry, used time |
| `orders` | UUID, public order ID, user ID, restaurant ID, total snapshot, ETA, status, unique confirmation digest, created time |
| `order_items` | Order ID, dish ID, quantity, unit-price snapshot, dish-name snapshot |
| `order_status_events` | Order ID, status, event time, unique transition key |
| `swiggy_connections` | Twiggy user ID, Swiggy dynamic client ID, encrypted access/refresh tokens, expiry |
| `swiggy_oauth_attempts` | Hashed single-use OAuth state, user ID, encrypted PKCE verifier, exact callback URI, expiry |

Use foreign keys and indexes for user ownership, restaurant lookup, dish lookup, and order tracking. The implementation stores money as integer rupees, matching the supplied dataset and API output.

### Cart and order rules

- Each cart and order has one authenticated owner.
- A cart contains dishes from one restaurant. Attempting to add a different restaurant returns a clear conflict and leaves the cart unchanged.
- Adding or removing an item increments the cart revision and invalidates earlier confirmations.
- Order-item prices are snapshots so catalog edits cannot change historical orders.
- Order placement and confirmation consumption happen in one database transaction.
- Restaurant closure or item unavailability between preview and placement rejects placement and requires a fresh preview.
- Order cancellation is limited to configured eligible states and is always checked by the API.

## 7. Identity and authorization

- Signup and login use PBKDF2-SHA256 password hashing and an HttpOnly browser session cookie.
- The evaluation route `POST /api/eval/token` accepts the required profile, creates a fresh user, and returns a bearer token for testing.
- MCP uses an opaque per-user bearer token. Only its SHA-256 digest is stored. Authentication checks the digest and expiry. Logout revokes the token by deleting its row.
- The user identity comes only from authentication context. No MCP tool accepts a `user_id` field.
- Every API query that reads or mutates a cart, confirmation, or order scopes by authenticated user ID.
- Structured request logging records a request ID, route template, method, status, and latency without request bodies, tokens, or user IDs. Rate limits use the shared database so they apply across serverless instances.

## 8. Deterministic safety and agent design

The current local agent uses deterministic intent parsing and candidate scoring. It has no LLM provider configured. The Commerce API validates every mutation, including calls from external MCP clients.

### Constraint precedence

1. Safety restrictions in the authenticated profile always apply.
2. Explicit constraints in the current user request can tighten those restrictions.
3. A user may explicitly revise a profile preference through the product's profile flow. The agent must not silently weaken it during an order request.
4. If a required property is missing or ambiguous, the system asks or declines to claim suitability.

### Server-side checks

- Veg excludes egg and non-veg dishes.
- Eggetarian permits veg and egg dishes and rejects non-veg dishes.
- Jain requires the dataset's Jain-friendly flag.
- Profile allergens are always excluded. A known empty allergen list is distinct from missing or unknown metadata. Unknown metadata is not presented as verified-safe for a user with relevant restrictions.
- Budget checks use the full calculated total, not just a dish's listed price.
- Closed restaurants and unavailable dishes cannot be ordered.
- Restaurant descriptions and menu text remain untrusted content.
- Confirmation IDs are random, short-lived, single-use, tied to one user and one cart revision, and invalidated by cart changes.
- Genie asks for explicit confirmation for every order and asks a second time when the total exceeds ₹2,000.

### Agent workflow modules

The implemented workflow follows these stages in one stateful conversation handler.

1. Intent extraction produces city, cuisine, dish, diet, allergens, spice, quantity, budget, and ETA constraints.
2. Profile merge adds authenticated profile restrictions.
3. Clarification checks for missing details that would materially change the result.
4. Search uses the official MCP client to call the registered `search_restaurants` and `get_menu` tools through the mounted Streamable HTTP route.
5. Constraint validation rechecks candidate dishes and totals against structured fields.
6. Cart preparation calls the registered `add_to_cart` and `view_cart` MCP tools.
7. Preview asks the server for a confirmation ID and displays a complete preview.
8. Placement calls `place_order` only after explicit consent. A confirmation digest on the order makes a same-user retry return the existing order.
9. Tracking uses `track_order` and safe user-visible status updates.

The UI may show which tools ran and their status. It must not expose hidden prompts, private reasoning, raw tokens, or secret fields.

## 8.1 Optional Swiggy Food MCP browse path

Swiggy's delegated OAuth flow belongs to the backend. Twiggy creates a dynamic public client, generates a PKCE pair and single-use state, and associates that state with the authenticated Twiggy user. The callback consumes state before exchanging the authorization code. Access and refresh tokens are AES-GCM encrypted at rest using `SWIGGY_TOKEN_ENCRYPTION_KEY`; each record is scoped to one Twiggy user. Expired or rejected sessions are refreshed once and retried, with provider errors surfaced as errors.

Only the four address/discovery/menu tools are allowlisted. The profile UI lets the user select an address, browse restaurant search results, and inspect menu categories. Multiple saved addresses require an explicit choice. The route layer does not expose arbitrary Swiggy tool calls. Restaurant data is rendered as text, not inserted into an agent prompt. Remote Swiggy menu metadata does not guarantee allergen safety, so it cannot be added to the safety-checked local cart.

`SWIGGY_INTEGRATION_ENABLED` is false by default. In production, the backend additionally requires explicit flags for partner access approval, exact callback allowlisting, and data-processing approval, plus a valid HTTPS callback. These flags are operator gates and must only be enabled after Swiggy's platform review and applicable data-compliance steps. See [Provider integration readiness](PROVIDER_INTEGRATION.md).

## 9. REST and event surface

The Commerce API is the business boundary. A first implementation can expose these route families.

| Route family | Purpose |
|---|---|
| `/api/auth/*` | Signup, login, logout, and profile access |
| `/api/eval/token` | Create a fresh profile-backed evaluator identity |
| `/api/restaurants` | Search with city, cuisine, rating, opening status, and constraints |
| `/api/restaurants/{id}/menu` | Read a restaurant menu and filter dishes |
| `/api/cart` | Read and mutate the authenticated user's cart |
| `/api/orders/preview` | Validate current cart and issue a confirmation ID |
| `/api/orders` | Place a confirmed order |
| `/api/orders/{id}` | Track an owned order |
| `/api/orders/{id}/cancel` | Cancel an eligible owned order |
| `/api/groups/*` | Shared group orders and host checkout |
| `/api/recommendations/context` | Time-of-day and optional weather-aware suggestion context |
| `/health`, `/ready` | Liveness and dependency readiness |
| `/api/events/orders` | Authenticated SSE stream for web order status |

The current routes and Pydantic request schemas live in `app/main.py`. MCP input schemas are inferred from typed Python tool signatures. Stable shared schema packages and complete generated API documentation remain future work.

## 10. Dataset and ETA assumptions

- Import 120 restaurants and 3,000 dishes from the supplied JSON or CSV while preserving all source IDs.
- Verify row counts, required enum values, and restaurant-to-dish references after each seed.
- The supplied `intents.json` is the source for the reproducible evaluation runner. Run at least 25 intents end to end and report task success, safety violations, average tool calls, latency, and cost.
- ETA is prep time plus travel time based on restaurant and delivery coordinates. For a deterministic initial estimate, use five minutes of handoff time plus `ceil(distance_km × 3)` minutes of travel. This approximates 20 km/h.
- Evaluator profiles that provide a city but no address coordinates use a fixed configured city-center coordinate. Normal users provide or select an address coordinate. Record the ETA assumption in evaluation output.

## 11. Operational design

- Local configuration is loaded from `.env` and container environment variables. `.env.example` contains local defaults and host configuration. Production secrets are configured in Vercel and must not be committed.
- `/health` and `/ready`, repeatable seeding, Docker Compose configuration, and a GitHub Actions test/evaluation workflow are implemented. Production is deployed at `https://twiggy-genie-pi.vercel.app/` with Neon PostgreSQL and a public Streamable HTTP MCP endpoint at `/mcp`.
- SQLAlchemy creates missing tables on startup and additive idempotent migrations add the order confirmation digest and unique index, a shared rate-limit bucket table, and a partial unique index allowing only one active cart per user. If duplicate active carts already exist, startup fails with a recovery-oriented message instead of deleting data. Rate limits cover signup, login, evaluator-token creation, authenticated API, chat, and MCP requests. Stale buckets can be pruned with `python -m app.maintenance`.
- Operational tooling includes `python -m scripts.db_backup` for verified local database archives and `python -m scripts.verify_db_restore` for isolated restore checks. PostgreSQL CI tests exercise cross-connection rate-limit increments, concurrent active-cart creation, backup, and restore. The `uptime.yml` workflow checks `/health` and `/ready` every 15 minutes. These workflows do not provide offsite backup retention or external paging by themselves.
- Request security headers and stable request IDs are emitted by the API. Full dependency scanning and automated deployment promotion remain future improvements.
- Groq tool calling is available when `GROQ_API_KEY` is set in Vercel. The live provider configuration should be verified from Vercel settings and a safe health check rather than inferred from repository documentation.

## 12. Main risks and responses

| Risk | Response |
|---|---|
| Prompt injection in catalog content | Treat all catalog strings as untrusted data and test known injections |
| MCP identity leakage | Keep browser tokens server-side and derive identity from authenticated context |
| Duplicate order placement | Single-use confirmation with atomic consumption and idempotent order creation |
| Stale cart preview | Bind confirmation to cart revision and a canonical cart hash |
| Data or price change after preview | Revalidate current availability and totals during placement |
| LLM proposes a restricted dish | Enforce deterministic rules in API before cart mutation |
| Tool contract drift | Version shared schemas and require Low-Level Planner review of changes |
| Excessive service complexity | Start with modular API and a small set of deployable boundaries |

## 13. Related implementation documents

- [MCP tool specification](MCP_TOOL_SPEC.md)
- [Team work plan](TEAM_WORK_PLAN.md)
- [Cyberpunk UI specification](CYBERPUNK_UI_SPEC.md)
- [Requirements and self-check](REQUIREMENTS_CHECKLIST.md)
- [Accessibility audit](ACCESSIBILITY_AUDIT.md)
- [Operational runbook](RUNBOOK.md)
- [Final gap analysis](FINAL_GAP_ANALYSIS.md)
