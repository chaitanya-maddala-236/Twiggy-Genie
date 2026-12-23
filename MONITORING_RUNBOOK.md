# Monitoring and operational alerts

## Current status

| Area | Status | Owner | Evidence | Remaining limitation |
| --- | --- | --- | --- | --- |
| Health and readiness | Implemented | Application | .github/workflows/uptime.yml checks /health and /ready every 15 minutes | GitHub Actions is the only checker configured here |
| External notification delivery | Implemented behind an opt-in gate | Operator | .github/workflows/ops-alerts.yml sends a Slack-compatible HTTPS webhook notification after a failed CI, uptime, backup, or cleanup workflow | No recipient URL is configured or delivery test performed |
| API request telemetry | Implemented baseline | Application | Request ID, route, status, and duration are logged with credentials omitted | No external log sink, retention policy, dashboard, or paging rule is configured |
| MCP and LLM live alerting | Partial | Operator | MCP and LLM failures return errors and are covered by tests | Production MCP/LLM failure-rate alerting needs a monitoring service or authenticated synthetic probe |
| Backup and maintenance failures | Ready behind gates | Operator | Failed backup and cleanup workflow runs can trigger the webhook workflow | Both scheduled workflows remain disabled until their database secrets are configured |

## Configure notifications

Set repository variable ALERTS_ENABLED=true and the Actions secret ALERT_WEBHOOK_URL to a Slack-compatible HTTPS incoming webhook. The notifier does not follow redirects, uses a short timeout, and never prints the secret URL. It emits a compact status log without the webhook value.

The alert workflow listens for failures from Twiggy Genie CI, uptime, encrypted backups, and rate-limit cleanup. It does not currently consume Vercel runtime logs or detect elevated production MCP error rates. Add those signals before describing production paging as complete.

## Configure rate-limit cleanup

Set repository variable OPERATIONS_ENABLED=true and Actions secret MAINTENANCE_DATABASE_URL to the direct database URL for the intended deployment. The daily 03:35 UTC job prunes buckets older than 24 hours. The deletion is idempotent and is based on updated_at, so recently used buckets remain.

Manual invocation:

    $env:DATABASE_URL = '<maintenance-database-url>'
    python -m app.maintenance --retain-hours 24

Each run prints one JSON success or failure record with row count, retention, and timestamps. The job does not change application rate-limit thresholds.

## Failure response

For an uptime alert, first compare /health and /ready. Check database reachability and latest GitHub Actions logs. For backup failures, preserve prior artifacts and inspect the error type without printing secret environment variables. For database recovery follow BACKUP_AND_RECOVERY.md. For LLM failures, check LLM_PROVIDER, model availability, and server-side Groq secret status. Commerce and MCP can be tested independently with local mode and a test token.

## Evidence required for sign-off

Before marking notifications active, run a controlled failing workflow and confirm the configured recipient receives the message. Before marking scheduled maintenance active, verify a successful run and its JSON result. Repository code and mocked webhook tests do not prove actual recipient delivery.
