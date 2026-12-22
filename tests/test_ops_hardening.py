from __future__ import annotations

import hashlib
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from uuid import uuid4

import pytest
from sqlalchemy import create_engine, func, inspect, select, text

from app import main as main_module
from app.commerce import get_active_cart
from app.db import Cart, RateLimitBucket, SessionLocal, engine
from app.migrations import apply_additive_migrations
from app.rate_limit import RateLimitExceeded, consume
from app.security import resolve_token


def test_rate_limit_is_fixed_window_and_stores_only_a_digest(client):
    identity = f"test-client-{uuid4()}"
    scope = "ops-hardening-test"
    with SessionLocal() as db:
        for _ in range(3):
            consume(db, scope, identity, 3, 60)
        with pytest.raises(RateLimitExceeded) as rejected:
            consume(db, scope, identity, 3, 60)
        assert 1 <= rejected.value.retry_after <= 60

    key = hashlib.sha256(f"v1:{scope}:{identity}".encode()).hexdigest()
    with SessionLocal() as db:
        bucket = db.get(RateLimitBucket, key)
        assert bucket.hits == 4
        assert identity not in bucket.bucket_key


def test_authenticated_rate_limit_maps_to_retryable_429(client, user_factory, monkeypatch):
    headers = user_factory("veg", [], "Bengaluru", 500)

    def reject(*_args, **_kwargs):
        raise RateLimitExceeded(17)

    monkeypatch.setattr(main_module, "consume_rate_limit", reject)
    response = client.get("/api/profile", headers=headers)
    assert response.status_code == 429
    assert response.headers["retry-after"] == "17"
    assert response.json()["error"]["code"] == "RATE_LIMITED"


def test_security_headers_and_request_id_are_set(client):
    response = client.get("/health")
    assert response.status_code == 200
    assert response.headers.get("x-request-id")
    assert response.headers["x-content-type-options"] == "nosniff"
    assert response.headers["x-frame-options"] == "DENY"
    assert response.headers["referrer-policy"] == "strict-origin-when-cross-origin"
    assert "microphone=(self)" in response.headers["permissions-policy"]


def test_one_active_cart_per_user_partial_unique_index_exists(client):
    indexes = {row["name"] for row in inspect(engine).get_indexes("carts")}
    assert "uq_carts_one_active_per_user" in indexes


def test_active_cart_migration_is_idempotent_and_refuses_to_discard_duplicates():
    test_engine = create_engine("sqlite://")
    try:
        with test_engine.begin() as connection:
            connection.execute(text("CREATE TABLE carts (id VARCHAR(36), user_id VARCHAR(36), status VARCHAR(20))"))
            connection.execute(text("INSERT INTO carts VALUES ('a', 'user-1', 'ACTIVE'), ('b', 'user-1', 'ACTIVE')"))
            with pytest.raises(RuntimeError, match="Multiple active carts"):
                apply_additive_migrations(connection)
            connection.execute(text("DELETE FROM carts WHERE id = 'b'"))
            assert "carts.uq_carts_one_active_per_user" in apply_additive_migrations(connection)
            assert apply_additive_migrations(connection) == []
    finally:
        test_engine.dispose()


@pytest.mark.skipif(engine.dialect.name != "sqlite", reason="SQLite backup/restore script is validated locally. PostgreSQL restore requires an empty disposable Neon database.")
def test_sqlite_backup_restore_integrity_and_catalog_counts(client, tmp_path):
    from scripts.db_backup import create_backup
    from scripts.verify_db_restore import _sqlite_restore, _verify_checksum

    backup = tmp_path / "twiggy-test.backup"
    source_url = engine.url.render_as_string(hide_password=True)
    digest = create_backup(source_url, backup)
    assert len(digest) == 64
    _verify_checksum(backup)
    counts = _sqlite_restore(backup, tmp_path / "restored.sqlite")
    assert counts == (120, 3000)
    with backup.open("ab") as stream:
        stream.write(b"tampered")
    with pytest.raises(RuntimeError, match="checksum"):
        _verify_checksum(backup)


@pytest.mark.skipif(engine.dialect.name != "postgresql", reason="Concurrent session race is exercised against PostgreSQL in CI.")
def test_concurrent_active_cart_creation_on_postgres(client, user_factory):
    headers = user_factory("veg", [], "Pune", 1000)
    token = headers["Authorization"].split(" ", 1)[1]
    with SessionLocal() as db:
        user_id = resolve_token(db, token).id

    workers = 5
    barrier = Barrier(workers)

    def get_or_create() -> str:
        with SessionLocal() as db:
            barrier.wait(timeout=10)
            return get_active_cart(db, user_id).id

    with ThreadPoolExecutor(max_workers=workers) as pool:
        ids = list(pool.map(lambda _: get_or_create(), range(workers)))
    assert len(set(ids)) == 1
    with SessionLocal() as db:
        active_count = db.scalar(select(func.count()).select_from(Cart).where(Cart.user_id == user_id, Cart.status == "ACTIVE"))
    assert active_count == 1


@pytest.mark.skipif(engine.dialect.name != "postgresql", reason="Cross-instance upsert race is exercised against PostgreSQL in CI.")
def test_rate_limit_counter_upsert_is_atomic_on_postgres():
    identity = f"parallel-client-{uuid4()}"
    workers = 20
    barrier = Barrier(workers)

    def count_request(_: int) -> None:
        with SessionLocal() as db:
            barrier.wait(timeout=10)
            consume(db, "parallel-rate-limit-test", identity, 100, 60)

    with ThreadPoolExecutor(max_workers=workers) as pool:
        list(pool.map(count_request, range(workers)))
    key = hashlib.sha256(f"v1:parallel-rate-limit-test:{identity}".encode()).hexdigest()
    with SessionLocal() as db:
        assert db.get(RateLimitBucket, key).hits == workers
