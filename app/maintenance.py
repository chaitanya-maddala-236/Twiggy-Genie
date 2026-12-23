"""Small operational maintenance tasks for the local and hosted database."""

from __future__ import annotations

import argparse
import json
import logging
import sys
from datetime import timedelta

from sqlalchemy import delete

from .db import RateLimitBucket, SessionLocal, utcnow

logger = logging.getLogger("twiggy.maintenance")


def prune_rate_limit_buckets(retain_hours: int = 24) -> int:
    if retain_hours < 1:
        raise ValueError("Rate-limit bucket retention must be at least one hour.")
    with SessionLocal() as db:
        result = db.execute(delete(RateLimitBucket).where(RateLimitBucket.updated_at < utcnow() - timedelta(hours=retain_hours)))
        db.commit()
        return int(result.rowcount or 0)


def main() -> int:
    parser = argparse.ArgumentParser(description="Remove rate-limit rows older than the configured retention window.")
    parser.add_argument("--retain-hours", type=int, default=24)
    args = parser.parse_args()
    started_at = utcnow()
    try:
        deleted = prune_rate_limit_buckets(args.retain_hours)
        print(json.dumps({"event": "rate_limit_cleanup", "status": "success", "deleted_rows": deleted, "retention_hours": args.retain_hours, "started_at": started_at.isoformat(), "finished_at": utcnow().isoformat()}, separators=(",", ":")))
        return 0
    except Exception as error:
        logger.exception("Rate-limit cleanup failed")
        print(json.dumps({"event": "rate_limit_cleanup", "status": "failure", "error_type": type(error).__name__, "retention_hours": args.retain_hours, "started_at": started_at.isoformat(), "finished_at": utcnow().isoformat()}, separators=(",", ":")), file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
