# Final gap analysis

This status distinguishes implemented work from access-dependent work. Evidence is repository code, automated tests, a focused browser audit, or the hosted checks identified below. Twiggy Genie uses its own seeded commerce backend and simulated fulfillment. It does not claim live Swiggy/Zomato inventory, ordering, payment, courier dispatch, or delivery synchronization.

| Area | Status now | Evidence | Remaining gap |
| --- | --- | --- | --- |
| Auth, profile, and test-token contract | Implemented | Existing auth/API tests and evaluator endpoint contract | Add external penetration review and abuse monitoring |
| Commerce, catalog, and ETA | Implemented with local data assumptions | Dataset seed and commerce tests cover 120 restaurants, 3,000 dishes, filters, menus, availability, and estimated travel time | No live address geocoding, taxes, fees, discounts, inventory, or pricing feed |
| Carts and order lifecycle | Implemented as simulation | Cart/order API and lifecycle tests. Orders identify simulated fulfillment | Real restaurant acceptance, payment, courier dispatch, and fulfillment require an authorized provider |
| MCP contract and authentication | Implemented | Eight typed tools, per-user bearer authentication, preview-bound confirmation, MCP protocol tests and client smoke script | Repeat hosted MCP-client smoke tests during release verification |
| Genie agent and guardrails | Implemented with local deterministic mode and optional Groq | Multi-turn and tool tests, server-side diet/allergen/budget checks, confirmation gate, injected-catalog tests | Broader adversarial benchmark and production traffic review |
| Groq configuration | Implemented | Server-only environment configuration, provider error paths, and tool-calling workflow tests | Live provider operation depends on a valid private Groq key and an available configured model. Never add the key to Git |
| Rate limits | Implemented | Shared database-backed limits cover signup, login, evaluator-token route, authenticated API, chat, and MCP; 429 behavior tested | Tune limits from real traffic and add abuse alerting. Current identity uses forwarded client IP in Vercel and authenticated user IDs for private routes |
| Request/security telemetry | Implemented baseline | Request IDs, route/status/latency logs, response security headers, and tests | Configure retention, dashboards, external paging, and privacy review in the hosting environment |
| Concurrent active carts | Implemented with safe migration | Partial unique database index and conflict recovery. PostgreSQL CI job tests concurrent creation | Production database concurrency stress testing has not been run against Neon. Existing duplicate active carts cause migration to stop for operator cleanup rather than deleting data |
| Backups and restores | Scripts and CI verification implemented | SQLite online backup and restore/checksum tested locally. PostgreSQL CI backs up and restores into a disposable database | Configure scheduled encrypted offsite storage, retention, access control, and a recovery owner. No backup artifact is stored in GitHub |
| Uptime checks | Implemented baseline | GitHub Actions checks `/health` and `/ready` every 15 minutes | External notification recipients and an independent monitoring service are not configured |
| Data cleanup | Implemented command | `python -m app.maintenance` prunes expired rate-limit buckets | Schedule it in the hosting environment if table volume requires it |
| Accessibility | Focused audit complete | Automated markup/contrast checks and manual desktop/mobile keyboard and layout audit in `ACCESSIBILITY_AUDIT.md` | Screen-reader, zoom, reduced-motion, high-contrast, and additional-browser review remain |
| Evals | Implemented | Reproducible supplied-intent runner with task success, constraint violations, tool calls, latency, and cost fields | Groq spend is not measured from provider billing/token accounting. Re-run and attach fresh results to each release |
| Swiggy/Zomato partner providers | Future integration | Provider abstraction and local provider are implemented. Docs state partner access boundary | Partner credentials, approval, API contracts, certification, and authorized test environment are required before implementing or claiming a live adapter |
| Payments and physical delivery | Future integration | Orders remain explicitly simulated and no-charge | Requires an authorized payment provider and fulfillment partner, along with reconciliation and support operations |

## Release conclusion

The local end-to-end product and MCP path have operational protections, repeatable backup/restore tooling, rate limiting, and a focused accessibility audit. A production rollout still needs an operator-owned backup destination and schedule, alert recipients, a production database concurrency exercise, and wider assistive-technology testing. Real Swiggy/Zomato orders and payments remain unavailable until authorized integrations are supplied.
