from __future__ import annotations

import hashlib
import base64
import secrets
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from threading import Barrier
from uuid import uuid4

import pytest
from sqlalchemy import create_engine, func, inspect, select, text

from app import main as main_module
from app.commerce import get_active_cart
from app.db import Cart, RateLimitBucket, SessionLocal, engine
from app.db import utcnow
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


def test_rate_limit_cleanup_is_idempotent_and_retains_recent_rows(client):
    from app.maintenance import prune_rate_limit_buckets

    old_key = hashlib.sha256(f"cleanup-old-{uuid4()}".encode()).hexdigest()
    current_key = hashlib.sha256(f"cleanup-current-{uuid4()}".encode()).hexdigest()
    now = utcnow()
    with SessionLocal() as db:
        db.add_all([
            RateLimitBucket(bucket_key=old_key, window_started_at=1, hits=2, updated_at=now - timedelta(hours=48)),
            RateLimitBucket(bucket_key=current_key, window_started_at=1, hits=1, updated_at=now),
        ])
        db.commit()
    assert prune_rate_limit_buckets(24) == 1
    assert prune_rate_limit_buckets(24) == 0
    with SessionLocal() as db:
        assert db.get(RateLimitBucket, old_key) is None
        assert db.get(RateLimitBucket, current_key) is not None


def test_ops_alert_requires_https_and_sends_no_webhook_secret_in_payload(monkeypatch, capsys):
    import scripts.send_ops_alert as alert

    monkeypatch.setenv("ALERT_WEBHOOK_URL", "https://hooks.example.invalid/team/private-token")
    monkeypatch.setenv("ALERT_WORKFLOW", "Twiggy Genie CI")
    captured = {}

    class Response:
        status_code = 200
        def raise_for_status(self):
            return None

    def fake_post(url, **kwargs):
        captured["url"] = url
        captured["payload"] = kwargs["json"]
        return Response()

    monkeypatch.setattr(alert.httpx, "post", fake_post)
    assert alert.main() == 0
    assert "private-token" not in captured["payload"]["text"]
    assert "Twiggy Genie CI" in captured["payload"]["text"]
    assert '"status": "sent"' in capsys.readouterr().out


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


@pytest.mark.skipif(engine.dialect.name != "sqlite", reason="Encrypted restore test uses the disposable SQLite source configured for the local test run.")
def test_encrypted_sqlite_backup_restores_and_rejects_wrong_key(client, tmp_path, monkeypatch):
    from scripts.db_backup import create_backup
    from scripts.verify_db_restore import _sqlite_restore, _verify_checksum

    key = base64.urlsafe_b64encode(secrets.token_bytes(32)).decode("ascii").rstrip("=")
    wrong_key = base64.urlsafe_b64encode(secrets.token_bytes(32)).decode("ascii").rstrip("=")
    backup = tmp_path / "twiggy-encrypted.backup"
    source_url = engine.url.render_as_string(hide_password=True)
    digest = create_backup(source_url, backup, encryption_key=key)
    assert len(digest) == 64
    assert backup.read_bytes().startswith(b"TGBAK001")
    _verify_checksum(backup)
    from scripts.db_backup import decrypt_file
    with pytest.raises(RuntimeError, match="key is wrong"):
        decrypt_file(backup, tmp_path / "wrong-key.sqlite", wrong_key)
    assert not (tmp_path / "wrong-key.sqlite").exists()
    truncated = tmp_path / "truncated.backup"
    truncated.write_bytes(backup.read_bytes()[:-16])
    with pytest.raises(RuntimeError, match="final integrity tag"):
        decrypt_file(truncated, tmp_path / "truncated.sqlite", key)

    decrypted = tmp_path / "decrypted.backup"
    decrypt_file(backup, decrypted, key)
    assert _sqlite_restore(decrypted, tmp_path / "encrypted-restored.sqlite") == (120, 3000)
    import scripts.verify_db_restore as restore_script
    monkeypatch.setenv("BACKUP_ENCRYPTION_KEY", key)
    monkeypatch.setattr("sys.argv", ["verify_db_restore.py", str(backup), "--sqlite-target", str(tmp_path / "cli-restored.sqlite")])
    assert restore_script.main() == 0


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
