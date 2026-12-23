# Neon concurrency report

## Status

**Benchmark implemented. Live staging validation not run.**

The repository has PostgreSQL CI race tests for atomic rate-limit updates and one-active-cart creation. The new scripts/neon_concurrency_benchmark.py adds an opt-in benchmark for a dedicated Neon staging branch. It exercises concurrent cart edits, concurrent previews, repeated placement using one confirmation, cross-user confirmation replay, expired confirmation, rollback, and database pool probes. It reports throughput, P50/P95/P99 latency, database errors, deadlocks, transaction rollback evidence, and duplicate order count.

| Requirement | Status | Owner | Evidence | Remaining limitation |
| --- | --- | --- | --- | --- |
| PostgreSQL CI races | Implemented | Application | .github/workflows/ci.yml and tests/test_ops_hardening.py | Disposable CI PostgreSQL is not Neon |
| Neon staging benchmark | Implemented, unrun | Operator | scripts/neon_concurrency_benchmark.py | No staging URL or verified branch name is available in this workspace |
| Production smoke test | Not run | Operator | No evidence | Requires staging success, a reviewed traffic cap, and explicit change window |

## Run against staging

First create and verify a Neon staging branch. Then provide its direct PostgreSQL URL without saving it to the repository:

    $env:STAGING_DATABASE_URL = '<direct Neon staging branch URL>'
    $env:NEON_STAGING_BRANCH = 'twiggy-staging-<branch-label>'
    python scripts/neon_concurrency_benchmark.py --confirm-staging --workers 20 --out reports/neon-concurrency-staging.json

The command refuses to run unless the URL is Neon PostgreSQL, the branch label contains staging, and --confirm-staging is present. The benchmark creates fresh test users, cart rows, confirmation records, rate-limit rows, and simulated orders on the selected branch. It never invokes Swiggy/Zomato or real payment. It applies a deterministic lunch-time opening check for stable test behavior.

The report contains summary counts and the staging label only. Do not place credentials or user emails in the report. Review failures before rerunning. Creating more than one order is a release-blocking result.

## Current measured data

No Neon-specific P50/P95/P99, throughput, deadlock, or duplicate-order measurements are available. The report has not been created because no verified Neon staging branch connection was available. Existing CI evidence is limited to the repository's disposable PostgreSQL service.
