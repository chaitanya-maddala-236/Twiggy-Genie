"""Small operational maintenance tasks for the local and hosted database."""

from __future__ import annotations

from datetime import timedelta

from sqlalchemy import delete

from .db import RateLimitBucket, SessionLocal, utcnow


def prune_rate_limit_buckets(retain_hours: int = 24) -> int:
    if retain_hours < 1:
        raise ValueError("Rate-limit bucket retention must be at least one hour.")
    with SessionLocal() as db:
        result = db.execute(delete(RateLimitBucket).where(RateLimitBucket.updated_at < utcnow() - timedelta(hours=retain_hours)))
        db.commit()
        return int(result.rowcount or 0)


if __name__ == "__main__":
    print(f"Deleted {prune_rate_limit_buckets()} expired rate-limit rows.")
