"""Send a short operational failure alert to an HTTPS Slack-compatible webhook."""

from __future__ import annotations

import json
import os
import sys
from urllib.parse import urlparse

import httpx


def main() -> int:
    webhook = os.getenv("ALERT_WEBHOOK_URL", "").strip()
    if not webhook:
        print(json.dumps({"event": "ops_alert", "status": "failure", "reason": "ALERT_WEBHOOK_URL is not configured"}), file=sys.stderr)
        return 2
    parsed = urlparse(webhook)
    if parsed.scheme != "https" or not parsed.netloc:
        print(json.dumps({"event": "ops_alert", "status": "failure", "reason": "ALERT_WEBHOOK_URL must be HTTPS"}), file=sys.stderr)
        return 2
    workflow = os.getenv("ALERT_WORKFLOW", "Twiggy Genie workflow")[:160]
    conclusion = os.getenv("ALERT_CONCLUSION", "failure")[:40]
    url = os.getenv("ALERT_URL", "")[:500]
    branch = os.getenv("ALERT_BRANCH", "")[:120]
    sha = os.getenv("ALERT_SHA", "")[:40]
    payload = {"text": f"Twiggy Genie operations alert: {workflow} ended with {conclusion} on {branch} ({sha}). Run: {url}"}
    try:
        response = httpx.post(webhook, json=payload, timeout=httpx.Timeout(8, connect=4), follow_redirects=False)
        response.raise_for_status()
    except httpx.HTTPError as error:
        print(json.dumps({"event": "ops_alert", "status": "failure", "error_type": type(error).__name__}), file=sys.stderr)
        return 1
    print(json.dumps({"event": "ops_alert", "status": "sent", "workflow": workflow, "http_status": response.status_code}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
