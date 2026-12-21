# Requirements and self-check

Status reflects the local prototype and tests on 2026-12-21. The supplied competition brief sets the product requirements. The accompanying system architecture and PRDs add planning and operational expectations. Requirements embedded in those documents are tracked here as product guidance and do not override the user's request.

## Competition brief

| Requirement | Status | Evidence |
|---|---|---|
| M1. Signup/login, profile, preferences, per-user carts/orders | Implemented | `/api/auth/*`, `/api/profile`, ownership checks, isolation test |
| M2. Dataset, search, menus, cart, orders, ETA, lifecycle, reject closed restaurants | Implemented | `app/seed.py`, `app/commerce.py`, `app/worker.py`, API test |
| M3. Authenticated Streamable HTTP MCP with eight tools and confirmation ID | Implemented | `app/mcp_server.py`, MCP integration test, official-client smoke script |
| M4. Natural-language chat, multi-turn edits, ambiguity handling, preview then consent using the same tools | Implemented | `app/agent.py` invokes the registered MCP tool handlers in-process. External MCP clients use the Streamable HTTP transport. Chat tests and 40-intent evaluation pass. |
| M5. Diet/allergen/order guardrails, second approval over ₹2,000, catalog prompt-injection isolation | Implemented | Commerce validation, high-value branch, injected text treated as catalog data, evaluation |
| M6. At least 25 sample intents and success/safety/tool/latency/cost metrics | Implemented | `python -m app.evaluation --limit 40`, `reports/evaluation.json` |
| G1. Streaming and readable search activity | Implemented | SSE `/api/chat` and compact, localized menu-check summaries. Raw MCP tool names are not displayed in the chat UI. Search results are held for at least three seconds while Genie animates. |
| G2. Preference memory | Implemented | Previous-order lookup for “usual”, test covers replay |
| G3. Live order tracking | Implemented | Worker, `/api/events/orders`, browser EventSource |
| Voice input and output | Implemented with browser support dependency | Browser Web Speech controls are wired for English and Hinglish. Speech ranks Indian locales and female-voice name hints. The installed voice catalog can still limit the result. The composer explains unavailable APIs. Microphone input also needs user permission. |
| Hinglish | Implemented | Request normalization, localized response path, exercised in tests |
| Breakfast, lunch, and dinner discovery | Implemented against supplied catalog | Meal intent and dish affinities are covered by parametrized tests. Results remain limited to dishes on currently open local menus and the user's city/profile constraints. |
| Choice among eligible menu matches | Implemented | Chat presents up to three distinct alternatives. Choosing one rechecks the item against current profile, allergen, city, open/available, ETA, spice and price constraints, then replaces the preview and awaits confirmation. |
| First-visit landing and Genie entrance | Implemented | Guest landing has demo and sign-in actions. Genie motion enters from the upper-left and respects reduced-motion settings. |
| Group orders | Implemented | Shared link/code membership, per-member eligibility, host checkout |
| Time/weather suggestions | Implemented with external data fallback | `/api/recommendations/context`; Open-Meteo timeout with fallback |

## Engineering and delivery guidance from the attached PRDs

| Requirement | Status | Notes |
|---|---|---|
| Architecture, MCP contract, team hierarchy, UI spec | Implemented | See linked design docs and work plan |
| Story-led illustrations and motion | Implemented | Genie and dish category art, five-stage order journey, preview and delivery state visuals, reduced-motion CSS. Exact restaurant photography is unavailable in the supplied catalog. |
| Live Swiggy and Zomato integration | Blocked by provider access and credentials | The prototype uses its local catalog and simulator. Swiggy production requires provider approval and an OAuth-integrated deployment. The official Zomato manifest currently limits third-party access. See [Provider integration readiness](PROVIDER_INTEGRATION.md). |
| Docker local stack | Implemented | Dockerfile and Compose API, PostgreSQL, worker. Compose configuration validates. Image build and runtime were unavailable because Docker Desktop's engine is not running. |
| CI tests and evaluation | Implemented | `.github/workflows/ci.yml` runs syntax, test, and evaluation checks |
| Health and readiness routes | Implemented | `/health`, `/ready` |
| Production HTTPS deployment and public MCP URL | Not completed | No hosting target or deployment credentials were provided |
| Public GitHub repository | Not completed | Local Git repository exists. GitHub connector exposed no repository creation action or confirmed writable target, so no public push was made |
| Alembic migrations | Not implemented | SQLAlchemy creates tables on startup. Migration history is needed before production schema changes |
| Production rate limiting and structured observability | Not implemented | The evaluation-token endpoint is for local/automated testing and must be protected before public deployment |
| Hosted LLM planner | Not implemented | Deterministic local agent runs without provider credentials. Evaluation cost is therefore $0 |
| Independent human/agent acceptance review | Not performed | The self-check is automated and owned by this implementation pass |

## Verification run

- `python -m pytest -q` — 19 tests passed
- `node --check web/app.js` — passed
- `python -m compileall -q app tests scripts` — passed
- `python -m app.evaluation --limit 40` — 40/40 intents passed, zero safety violations
- Official Python MCP client smoke check — passed during implementation
- Browser review — a Hinglish “idli and vada for breakfast” search showed Idli Sambar and a Medu Vada alternative with the concise menu-check summary. Choosing Medu Vada replaced the preview and cart item, with no order placed. Raw MCP tool names were absent from the UI, and the test cart was cleared afterward. The search has a three-second minimum display. Live microphone input and spoken playback were not exercised end-to-end. Supported browsers still require microphone permission for recognition, and voice selection depends on installed browser voices.
- Mobile review found and fixed a hero-art overlap. The illustration now sits beside the welcome copy, with journey and suggestion controls below it.
