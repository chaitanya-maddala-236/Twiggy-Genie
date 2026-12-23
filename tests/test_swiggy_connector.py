import base64
from urllib.parse import parse_qs, urlparse

import pytest
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from app import swiggy_connector as swiggy
from app.db import Base, SwiggyConnection, SwiggyOAuthAttempt
from app.security import create_user


@pytest.fixture
def swiggy_db():
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    with Session(engine, expire_on_commit=False) as db:
        user, _, _ = create_user(
            db,
            email="swiggy-user@example.test",
            city="Bengaluru",
            diet="veg",
            allergens=["peanut"],
            budget=500,
        )
        yield db, user.id
    engine.dispose()


def set_enabled(monkeypatch):
    key = base64.urlsafe_b64encode(b"x" * 32).decode().rstrip("=")
    monkeypatch.setenv("SWIGGY_INTEGRATION_ENABLED", "true")
    monkeypatch.setenv("SWIGGY_TOKEN_ENCRYPTION_KEY", key)
    monkeypatch.setenv("SWIGGY_REDIRECT_URI", "http://localhost:8000/api/swiggy/callback")
    monkeypatch.delenv("APP_ENV", raising=False)
    monkeypatch.delenv("ENVIRONMENT", raising=False)
    monkeypatch.delenv("VERCEL_ENV", raising=False)


def test_secret_encryption_is_authenticated_and_user_scoped():
    key = b"k" * 32
    encrypted = swiggy.encrypt_secret("access-token-value", "user:1", key)
    assert "access-token-value" not in encrypted
    assert swiggy.decrypt_secret(encrypted, "user:1", key) == "access-token-value"
    with pytest.raises(swiggy.SwiggyConnectorError):
        swiggy.decrypt_secret(encrypted, "user:2", key)


def test_status_stays_disabled_without_operator_flag(swiggy_db, monkeypatch):
    db, user_id = swiggy_db
    monkeypatch.setenv("SWIGGY_INTEGRATION_ENABLED", "false")
    result = swiggy.status_payload(db, user_id)
    assert result["available"] is False
    assert result["connected"] is False
    assert "local simulator remains active" in result["message"]


def test_status_route_requires_twiggy_auth_and_keeps_local_commerce_default(client, user_factory, monkeypatch):
    monkeypatch.setenv("SWIGGY_INTEGRATION_ENABLED", "false")
    assert client.get("/api/swiggy/status", headers={"Authorization": "Bearer invalid"}).status_code == 401
    result = client.get("/api/swiggy/status", headers=user_factory()).json()
    assert result["available"] is False
    assert result["mode"] == "LOCAL_SIMULATOR"


def test_production_status_fails_closed_until_all_gates_are_enabled(swiggy_db, monkeypatch):
    db, user_id = swiggy_db
    set_enabled(monkeypatch)
    monkeypatch.setenv("APP_ENV", "production")
    result = swiggy.status_payload(db, user_id)
    assert result["available"] is False
    assert result["connected"] is False
    assert "approval are still required" in result["message"]


def test_production_callback_requires_access_and_data_gates(monkeypatch):
    monkeypatch.setenv("APP_ENV", "production")
    monkeypatch.setenv("SWIGGY_REDIRECT_URI", "https://example.test/api/swiggy/callback")
    with pytest.raises(swiggy.SwiggyConnectorError, match="platform onboarding"):
        swiggy._redirect_uri()


def test_invalid_redirect_is_rejected(monkeypatch):
    monkeypatch.setenv("SWIGGY_REDIRECT_URI", "http://attacker.example/callback")
    monkeypatch.delenv("APP_ENV", raising=False)
    with pytest.raises(swiggy.SwiggyConnectorError, match="must use HTTPS"):
        swiggy._redirect_uri()


def test_authorization_uses_pkce_and_callback_state_is_single_use(swiggy_db, monkeypatch):
    db, user_id = swiggy_db
    set_enabled(monkeypatch)
    calls = []

    def fake_post(url, payload):
        calls.append((url, payload))
        if url == swiggy.REGISTER_URL:
            return {"client_id": "test-public-client"}
        if url == swiggy.TOKEN_URL:
            return {"access_token": "access-secret", "refresh_token": "refresh-secret", "expires_in": 3600}
        raise AssertionError(f"unexpected OAuth URL {url}")

    monkeypatch.setattr(swiggy, "_post_json", fake_post)
    authorization_url = swiggy.begin_authorization(db, user_id)
    query = parse_qs(urlparse(authorization_url).query)
    assert query["code_challenge_method"] == ["S256"]
    assert query["redirect_uri"] == ["http://localhost:8000/api/swiggy/callback"]
    assert calls[0][1]["token_endpoint_auth_method"] == "none"

    state = query["state"][0]
    attempt = db.get(SwiggyOAuthAttempt, swiggy.token_digest(state))
    assert attempt is not None
    assert "verifier" not in attempt.verifier_ciphertext
    assert swiggy.decrypt_secret(attempt.verifier_ciphertext, f"oauth-verifier:{user_id}:{attempt.state_hash}")

    assert swiggy.complete_authorization(db, "one-time-code", state) == user_id
    connection = db.get(SwiggyConnection, user_id)
    assert connection is not None
    assert "access-secret" not in connection.access_token_ciphertext
    assert swiggy.decrypt_secret(connection.access_token_ciphertext, f"swiggy-access:{user_id}") == "access-secret"
    assert swiggy.decrypt_secret(connection.refresh_token_ciphertext, f"swiggy-refresh:{user_id}") == "refresh-secret"
    assert db.get(SwiggyOAuthAttempt, swiggy.token_digest(state)) is None
    with pytest.raises(swiggy.SwiggyConnectorError, match="expired or could not be verified"):
        swiggy.complete_authorization(db, "replay", state)


def test_ordering_and_mutation_tools_are_never_forwarded(swiggy_db, monkeypatch):
    db, user_id = swiggy_db
    monkeypatch.setattr(swiggy, "access_token_for_user", lambda *_: (None, "test"))
    for name in ("place_food_order", "update_food_cart", "add_to_food_cart", "pay_for_order"):
        with pytest.raises(swiggy.SwiggyConnectorError) as error:
            swiggy.call_read_only_tool(db, user_id, name, {})
        assert error.value.code == "SWIGGY_TOOL_NOT_ALLOWED"


def test_allowed_tool_is_scoped_through_the_user_token(swiggy_db, monkeypatch):
    db, user_id = swiggy_db
    monkeypatch.setattr(swiggy, "access_token_for_user", lambda *_: (None, "user-bound-token"))
    seen = []

    async def fake_call(token, name, arguments):
        seen.append((token, name, arguments))
        return {"restaurants": []}

    monkeypatch.setattr(swiggy, "_call_tool_async", fake_call)
    result = swiggy.call_read_only_tool(db, user_id, "search_restaurants", {"addressId": "a1", "query": "dosa"})
    assert result == {"restaurants": []}
    assert seen == [("user-bound-token", "search_restaurants", {"addressId": "a1", "query": "dosa"})]


def test_expired_upstream_session_is_refreshed_once(swiggy_db, monkeypatch):
    db, user_id = swiggy_db
    connection = object()
    monkeypatch.setattr(swiggy, "access_token_for_user", lambda *_: (connection, "old-token"))
    monkeypatch.setattr(swiggy, "_refresh", lambda *_: "new-token")
    seen = []

    async def fake_call(token, _name, _arguments):
        seen.append(token)
        if token == "old-token":
            raise swiggy.SwiggyConnectorError("SWIGGY_AUTH_EXPIRED", "unauthorized", 401)
        return {"ok": True}

    monkeypatch.setattr(swiggy, "_call_tool_async", fake_call)
    result = swiggy.call_read_only_tool(db, user_id, "search_restaurants", {"query": "dosa"})
    assert result == {"ok": True}
    assert seen == ["old-token", "new-token"]


def test_disconnect_removes_only_that_users_records(swiggy_db, monkeypatch):
    db, user_id = swiggy_db
    set_enabled(monkeypatch)
    db.add(SwiggyConnection(
        user_id=user_id,
        client_id="client",
        access_token_ciphertext=swiggy.encrypt_secret("access", f"swiggy-access:{user_id}"),
        refresh_token_ciphertext=swiggy.encrypt_secret("refresh", f"swiggy-refresh:{user_id}"),
        expires_at=swiggy.utcnow(),
    ))
    db.add(SwiggyOAuthAttempt(
        state_hash="a" * 64,
        user_id=user_id,
        client_id="client",
        redirect_uri="http://localhost:8000/api/swiggy/callback",
        verifier_ciphertext=swiggy.encrypt_secret("verifier", f"oauth-verifier:{user_id}:{'a' * 64}"),
        expires_at=swiggy.utcnow(),
    ))
    db.commit()

    class LogoutResponse:
        pass

    class LogoutClient:
        def __init__(self, **_): pass
        def __enter__(self): return self
        def __exit__(self, *_): return False
        def post(self, *_args, **_kwargs): return LogoutResponse()

    monkeypatch.setattr(swiggy.httpx, "Client", LogoutClient)
    swiggy.disconnect(db, user_id)
    assert db.get(SwiggyConnection, user_id) is None
    assert db.scalars(select(SwiggyOAuthAttempt).where(SwiggyOAuthAttempt.user_id == user_id)).all() == []

