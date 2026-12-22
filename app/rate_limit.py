"""Shared database-backed fixed-window rate limits for SQLite and PostgreSQL."""

from __future__ import annotations

import hashlib
import time

from sqlalchemy import case
from sqlalchemy.dialects.postgresql import insert as postgres_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.orm import Session

from .db import RateLimitBucket, utcnow


class RateLimitExceeded(Exception):
    def __init__(self, retry_after: int):
        self.retry_after = retry_after
        super().__init__(f"Request limit exceeded. Retry after {retry_after} seconds.")


def consume(db: Session, scope: str, identity: str, limit: int, window_seconds: int = 60) -> None:
    """Atomically account for a request across all app instances sharing the DB.

    Only a one-way digest of the route/client key is persisted. SQLite and
    PostgreSQL both execute the conflict update atomically, including when
    concurrent requests reach different serverless instances.
    """
    if limit < 1 or window_seconds < 1:
        raise ValueError("Rate-limit size and window must be positive.")

    now = int(time.time())
    window_start = (now // window_seconds) * window_seconds
    key = hashlib.sha256(f"v1:{scope}:{identity}".encode("utf-8")).hexdigest()
    table = RateLimitBucket.__table__
    values = {
        "bucket_key": key,
        "window_started_at": window_start,
        "hits": 1,
        "updated_at": utcnow(),
    }
    update_values = {
        "hits": case(
            (RateLimitBucket.window_started_at == window_start, RateLimitBucket.hits + 1),
            else_=1,
        ),
        "window_started_at": window_start,
        "updated_at": utcnow(),
    }

    dialect = db.get_bind().dialect.name
    if dialect == "sqlite":
        statement = sqlite_insert(table).values(**values).on_conflict_do_update(
            index_elements=[RateLimitBucket.bucket_key], set_=update_values
        )
    elif dialect == "postgresql":
        statement = postgres_insert(table).values(**values).on_conflict_do_update(
            index_elements=[RateLimitBucket.bucket_key], set_=update_values
        )
    else:
        raise RuntimeError(f"Rate limiting is not supported for database dialect {dialect!r}.")

    hits = db.execute(statement.returning(RateLimitBucket.hits)).scalar_one()
    db.commit()
    if hits > limit:
        raise RateLimitExceeded(max(1, window_start + window_seconds - now))
