# Team responsibilities and work plan

## 1. Operating model

The Manager has final authority over scope, phase approval, and release acceptance. The High-Level Planner manages delivery. The Low-Level Planner is the technical lead and system architect. Executioners own implementation within the agreed architecture. Testers independently verify behavior and report evidence.

The role hierarchy governs project work. It is separate from Genie runtime stages, which are software modules. A small team may let one person fill multiple roles, but each work package still has one accountable owner and separate acceptance evidence.

## 2. Roles and outputs

| Role | Main responsibility | Expected outputs | Decision boundary |
|---|---|---|---|
| Manager | Overall control, scope priorities, conflict resolution, milestone and release approval | Approved scope, phase decisions, release acceptance | Can approve, reject, or request changes. Does not routinely implement features. |
| High-Level Planner | Project management, milestones, task assignment, dependency tracking, delivery status | Project plan, prioritized backlog, milestone board, risk and blocker list | Owns sequencing and workload. Escalates scope or priority conflicts to Manager. |
| Low-Level Planner | Team leadership, architecture, technical standards, shared contracts, integration design | Architecture, schema and API contracts, MCP specification, technical task breakdown | Owns technical design. Reviews shared-contract changes. Does not take over routine coding. |
| Executioners | Implement assigned modules and their unit tests | Working code, tests, setup notes, change summary | Work inside assigned scope and raise architecture changes before implementation. |
| Testers | Independent functional, security, integration, MCP, agent, and evaluation testing | Reproducible cases, expected and actual results, severity, evidence, regression checks | Report findings independently. Do not mark a failed safety check as passed because a task otherwise completed. |

## 3. Executioner assignments

| ID | Focus | Owns |
|---|---|---|
| E1 | Commerce API | Restaurant and menu queries, cart operations, order lifecycle, validation, API error behavior |
| E2 | Database and data | PostgreSQL schema and migrations, dataset seed importer, ID preservation, seed verification |
| E3 | MCP server | `/mcp` transport, bearer auth, eight tool adapters, schemas, MCP Inspector compatibility |
| E4 | Agent runtime | Intent extraction, conversation state, clarification, tool orchestration, confirmation flow, prompt-injection resistance |
| E5 | Frontend | Cyberpunk visual system, responsive chat, tool trace, live cart, preview, confirmation, order tracking |
| E6 | Integration and DevOps | Monorepo setup, local environment, CI, deployment configuration, health checks, logging, documentation assembly |

## 4. Tester assignments

| ID | Focus | Core coverage |
|---|---|---|
| T1 | Unit quality | Domain validators, calculations, serializers, edge cases |
| T2 | Integration quality | API plus database flows, transactions, lifecycle worker |
| T3 | MCP quality | Tool names and schemas, auth, real MCP client compatibility, errors |
| T4 | Security quality | User isolation, token handling, injection payloads, replay, stale confirmations |
| T5 | Agent and UI quality | Multi-turn edits, ambiguity, confirmation presentation, accessible and responsive states |
| T6 | Evaluation quality | At least 25 supplied intents, scoring, metrics, reproducibility, regressions |

## 5. Work packages and dependencies

| Package | Owner | Work | Depends on | Exit gate |
|---|---|---|---|---|
| WP0 Architecture and contracts | Low-Level Planner, approved by Manager | Freeze service boundaries, DB model, REST schemas, MCP schemas, safety invariants, UI flows | None | Manager accepts architecture baseline and contracts are versioned |
| WP1 Data and database | E2 | Migrations, seed import, IDs, test fixtures, data validation | WP0 | 120 restaurants, 3,000 dishes, six cities, source IDs verified |
| WP2 Commerce API | E1 with E2 | Auth/profile, search/menu, cart, preview/place, tracking/cancel, simulator | WP0 and initial WP1 schema | API tests pass and all safety checks are server-enforced |
| WP3 MCP boundary | E3 | Streamable HTTP, bearer auth, eight tools, schema tests, inspector setup | WP0 and WP2 API contracts | Token-authenticated tools work end to end |
| WP4 Genie agent | E4 | Structured intent, MCP calls, multi-turn, clarification, confirmation | WP0 and WP3 | Required flows use MCP tools and pass agent regression tests |
| WP5 Cyberpunk UI | E5 | Design tokens, responsive shell, chat, cart, safe tool trace, order screens | WP0 and versioned mock contracts | UX acceptance checks pass on mobile and desktop |
| WP6 Integration and operations | E6 | Local stack, CI, environments, health, logging, deploy, docs | WP1–WP5 in increments | Reproducible local setup and passing pipeline |
| WP7 Quality and evaluation | T1–T6 | Tests and evaluation throughout delivery | Begins with WP0 contracts | Safety suite passes, at least 25 intents reported, failures explained |

WP1, WP2, and the UI shell can proceed in parallel after WP0 publishes stable contracts. E6 starts repository and CI work during WP0 and integrates incrementally. Testers receive each work package as soon as a testable slice exists.

## 6. Milestones

### M0 — Design approved

- Architecture, MCP schemas, safety invariants, team assignments, and UI direction reviewed.
- Manager approves scope and planned milestones.

### M1 — Data and commerce foundation

- Database migrations and repeatable seed import work.
- Authenticated users can search the catalog, inspect menus, and maintain isolated carts.
- Diet, allergen, budget, opening, and ETA checks pass API tests.

### M2 — MCP ordering contract

- All required tools work at `/mcp` with per-user authentication.
- Preview and placement flow is atomic, expiring, and replay-resistant.

### M3 — Genie flow and cyberpunk UI

- Streaming chat uses the shared MCP tools.
- Cart, tool progress, preview, confirmation, and tracking are visible and responsive.

### M4 — Verified delivery candidate

- End-to-end test suite passes.
- At least 25 sample intents are evaluated with task success, safety violations, average tool calls, latency, and cost reported.
- README explains local setup and how to obtain an evaluation token.
- Manager accepts release evidence and any known limitations are documented.

## 7. Coordination protocol

- High-Level Planner maintains one backlog with an owner, acceptance criteria, dependency links, and state for every task.
- Low-Level Planner publishes the authoritative contracts. Executioners do not change shared contracts unilaterally.
- An interface change starts as a short proposal with the motivation, affected consumers, migration plan, and tests. Low-Level Planner approves the design, then the High-Level Planner updates dependent tasks.
- Each executioner reports `Done`, `Next`, `Blocked`, and `Evidence` in the team channel or project board.
- A pull request states scope, files changed, tests run, known gaps, and contract changes. Reviewers check ownership boundaries and test evidence.
- Testers file each defect with steps, expected result, actual result, severity, and environment. Safety failures are release blockers.
- Manager reviews milestone evidence and resolves priority or scope conflicts. The Manager is not asked to adjudicate routine implementation details already covered by accepted contracts.

## 8. Definition of done

A work package is complete when:

1. Acceptance criteria are met and recorded.
2. Appropriate unit or integration tests are included.
3. Shared schemas and docs match behavior.
4. No secrets or user tokens are logged or committed.
5. Relevant Tester findings are resolved or accepted by the Manager with a documented reason.
6. The work is integrated on the main development branch and can be reproduced from the documented setup.

## 9. Release acceptance checklist

- Auth and user isolation work for web, API, and MCP paths.
- Required REST and MCP flows work with the seeded catalog.
- No unsafe allergen or diet item can enter a cart through direct API or MCP calls.
- Closed restaurants cannot accept orders.
- Full total and requested ETA constraints are enforced.
- Preview IDs expire, bind to cart revisions, and cannot be reused.
- Genie asks clarifying questions where intent is materially ambiguous and requires confirmation before placement.
- Orders move through the defined lifecycle and can be tracked or cancelled only where allowed.
- Evaluation results include safety violations, including zero if none are found.
- Public HTTPS deployment exposes `/mcp`, and at least one real MCP client can connect.
- If the competition repository timing requirement applies, the public GitHub repository is created only after the brief unlocks.
- Cyberpunk UI is responsive, keyboard-operable, and gives non-color safety labels.
