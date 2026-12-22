# Threat Model

## Assets

- User bearer tokens, sessions and profile restrictions.
- Cart contents, delivery details, confirmations and orders.
- Groq API key and provider configuration.
- Restaurant and dish catalog integrity.

## Threats and current controls

| Threat | Current control | Remaining exposure |
| --- | --- | --- |
| Cross-user cart or order access | Token-derived identity and owner-filtered queries | Needs broader automated authorization matrix |
| Token disclosure | Opaque random token, digest in DB, HttpOnly cookie for browser | No revocation UI besides logout and no periodic rotation policy |
| Replay or duplicate placement | One confirmation digest per order, transaction, retry returns same owned order | Race behavior should be exercised against production Postgres |
| Stale price or profile | Preview hash contains current catalog and profile snapshots, placement revalidates | Does not synchronize live partner stock or pricing |
| Allergen or diet trap | Canonical aliases, server-side eligibility, unknown allergen metadata fails closed | Metadata quality remains bounded by supplied catalog |
| Restaurant prompt injection | Catalog strings treated as untrusted data, agent prompt and candidate checks | Continuous adversarial regression is required |
| CSRF | Same-site browser cookie settings and same-origin app | No separate CSRF token. Cross-origin cookie posture should be revisited if origins change |
| Brute force and API abuse | Password hashing and token expiry | Production rate limiting and abuse detection are not implemented |
| Secret leakage | Groq key read server-side from environment, placeholder `.env.example`, ignored local `.env` | Repository history and deployment secrets still require normal rotation hygiene |
| Unavailable database | Readiness route returns database connectivity | No automated backup or restore service is included in this repository |

## Untrusted inputs

User text is not a source of catalog facts. Restaurant descriptions, names and menu labels are untrusted content. Model output is not trusted for authorization, totals, menu eligibility or placement. Tool arguments are validated by MCP and business logic. Confirmation IDs are opaque capabilities bound to a user and a snapshot.

## Data and logging

Do not log bearer values, password fields, raw confirmation IDs or the Groq key. The current app uses routine framework logging and does not yet define a production retention schedule or centralized redaction pipeline.
