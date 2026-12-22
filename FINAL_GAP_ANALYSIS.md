# Final Gap Analysis

This status is based on repository code and test evidence in this checkout. Documentation alone is not counted as implementation. The report does not claim that an external partner API, payment rail or physical fulfillment integration exists.

| Requirement | Priority | Status before this change | Work and evidence in this change | Remaining work |
| --- | --- | --- | --- | --- |
| Exact evaluation token contract | P0 | Tested and verified | REST route still accepts the required four profile fields and returns a bearer token. Existing API tests cover it | Add contract schema compatibility test in CI if request changes |
| Diet and Jain rules | P0 | Partially implemented | Jain now requires both veg type and `jain_friendly`. New unit test covers egg misclassification | Add wider mutation/property tests |
| Allergen aliases and unknown metadata | P0 | Partially implemented | Canonical aliases expanded. Missing metadata fails closed for profile allergens. New tests cover aliases and null metadata | Dataset quality remains source-bounded |
| Opening hours and availability | P0 | Partially implemented | Search, cart, agent and group checks now intersect the dataset switch with Asia/Kolkata hours. Overnight intervals tested | No live inventory synchronization |
| Location and ETA | P0 | Specified and partially tested | Formula is documented. Response marks user coordinates or city-center fallback | Address geocoding and address validation are not included |
| Price and budget rules | P0 | Partially implemented | Profile budget remains ceiling, request max can tighten. Preview checks current menu price. Price mutation test added | No tax, fee or discount source exists |
| ₹2,000 additional approval | P0 | Specified but not fully enforced | Preview now fails closed above threshold without `high_value_approved`. API and MCP accept the flag. Test verifies 2118 rupee order gate | Independent audit of every future agent state transition |
| Confirmation snapshot | P0 | Partially implemented | Hash binds cart, profile, delivery details and current catalog. Placement rechecks availability, safety and price. Profile-change test added | Production PostgreSQL race test remains |
| Duplicate order and safe retry | P0 | Missing idempotent response | Unique confirmation digest added to Order and additive startup migration. Same-user replay returns the existing order. API test updated | Simultaneous Postgres placement stress test |
| Genie-to-MCP parity | P0 | In-process direct handlers | First-party agent now uses official MCP Python client over the mounted MCP Streamable HTTP ASGI route with the authenticated bearer. Test spies on `view_cart` protocol calls | External production smoke should be run for each release |
| Typed MCP input and output constraints | P0 | Basic inferred schemas | MCP inputs expose numeric and string bounds. All eight tools now publish structured output schemas. A test checks each tool and the high-value field | Review output models when provider payloads evolve |
| Prompt injection defenses | P0 | Implemented and tested | Untrusted catalog text remains data and existing adversarial tests continue to run | Add more injection variants and a human-reviewed benchmark |
| Supplied intent evaluation | P0 | Existing 40-intent runner | Existing script reports task success, safety violations, actual first-party MCP call count, latency and local deterministic cost | Groq token usage cost is not collected |
| Groq secure configuration | P0 | Implemented and tested | Server environment configuration and provider failure behavior have tests | Live Groq success cannot be verified in an offline test run without exposing a secret |
| Local commerce and order lifecycle | P0 | Implemented and tested | Local dataset provider and simulator remain the default. Preview and orders label simulation and no-charge state | Real restaurant, payment and courier integrations require separate authorized providers |
| REST contracts and error catalog | P0 | Incomplete documentation | Added `API_CONTRACTS.md` and `ERROR_CATALOG.md` | Complete response JSON Schema generation and versioning remain |
| Data dictionary and spice discrepancy | P0 | Inconsistent dataset docs | Updated dataset README and added `DATA_DICTIONARY.md` | None known for current source rows |
| State machine and business rules | P0 | Partially documented | Added `BUSINESS_RULES.md` and `STATE_MACHINE.md` | Extend as product features change |
| Concurrent cart edits | P1 | No stale-writer detection | Cart revision is an optimistic SQLAlchemy version. A two-session test verifies a stale writer receives `CART_STALE` | Active-cart creation race still needs a portable uniqueness migration |
| Threat model | P1 | Not present | Added `THREAT_MODEL.md` with controls and gaps | Rate limiting and centralized redaction remain |
| Runbook, monitoring and recovery | P1 | Partial | Added `RUNBOOK.md`. Existing CI, health/readiness and deployment configuration are documented | Automated backups, restore validation, alerting and rollback automation remain outside repo |
| Development-agent orchestration | P1 | Role plan only | Added `AGENT_PROTOCOL.md` with task states and acceptance gates | Persistent task store and scheduler are not implemented |
| Full mobile and desktop interaction audit | P1 | Partial | Existing app is responsive and includes tests for backend flows | Manual device/browser accessibility pass was not performed here |

## Release conclusion

The core local ordering path has stronger backend enforcement and more explicit contracts after this change. It should not be described as fully production-complete yet. Main remaining release risks are production concurrency verification, operational backup/restore and monitoring setup, and broader adversarial coverage. The eight MCP tools publish generated input and output JSON schemas. A hosted smoke test should be repeated after the deployment finishes.
