# Technical PRD addendum

## Objective

Close operational and interaction gaps without replacing the working FastAPI, SQLAlchemy, MCP, commerce-provider, or Genie architecture.

## Requirements and status

| Requirement | Status | Owner | Evidence | Remaining limitation |
| --- | --- | --- | --- | --- |
| AES-GCM encrypted backup format with checksum | Implemented | Application | Backup/restore unit tests and PostgreSQL CI restore | No live archive generated |
| Groq per-response usage capture | Implemented | Application | Provider usage unit test | No live request usage evidence |
| Separate Groq evaluator | Implemented, unrun | Application/operator | scripts/evaluate_groq.py | Requires replacement Groq key |
| Staging concurrency benchmark | Implemented, unrun | Application/operator | scripts/neon_concurrency_benchmark.py | Requires verified Neon staging URL |
| Speech Manager | Implemented baseline | Application | web/speech-manager.js, static accessibility checks | Device testing pending |
| Existing order confirmation guard | Preserved | Application | Existing API/MCP/Groq ordering tests | Continue testing every voice path |

## Engineering constraints

The LLM key remains server-side. Chat/tool errors never become fabricated order success. Speech output is presentation only. The local commerce provider remains the default and external delivery integrations remain unimplemented until authorized partner access is available.
