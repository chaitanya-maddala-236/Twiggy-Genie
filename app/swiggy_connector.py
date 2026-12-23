"""Feature-gated, per-user Swiggy Food MCP OAuth and read-only client."""

from __future__ import annotations

import asyncio
import base64
import hashlib
import json
import os
import secrets
from datetime import timedelta
from typing import Any
from urllib.parse import urlencode, urlparse

import httpx
from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client
from sqlalchemy import select
from sqlalchemy.orm import Session

from .db import SwiggyConnection, SwiggyOAuthAttempt, utc_naive, utcnow
from .security import token_digest


BASE_URL = "https://mcp.swiggy.com"
FOOD_URL = f"{BASE_URL}/food"
AUTH_URL = f"{BASE_URL}/auth/authorize"
TOKEN_URL = f"{BASE_URL}/auth/token"
REGISTER_URL = f"{BASE_URL}/auth/register"
LOGOUT_URL = f"{BASE_URL}/auth/logout"
READ_ONLY_TOOLS = frozenset({
    "get_addresses",
    "search_restaurants",
    "search_menu",
    "get_restaurant_menu",
})


class SwiggyConnectorError(RuntimeError):
    def __init__(self, code: str, message: str, status_code: int = 400):
        super().__init__(message)
        self.code = code
        self.status_code = status_code


def _truthy(name: str) -> bool:
    return os.getenv(name, "").strip().lower() in {"1", "true", "yes", "on"}


def _deployed_production() -> bool:
    return (
        os.getenv("VERCEL_ENV", "").lower() == "production"
        or os.getenv("APP_ENV", "").lower() == "production"
        or os.getenv("ENVIRONMENT", "").lower() == "production"
    )


def _redirect_uri() -> str:
    value = os.getenv("SWIGGY_REDIRECT_URI", "http://localhost:8000/api/swiggy/callback").strip()
    parsed = urlparse(value)
    local_http = parsed.scheme == "http" and parsed.hostname in {"localhost", "127.0.0.1"}
    if not parsed.netloc or not parsed.path or not (parsed.scheme == "https" or local_http):
        raise SwiggyConnectorError("SWIGGY_CONFIGURATION_INVALID", "Swiggy callback must use HTTPS, except for localhost development.", 503)
    if parsed.query or parsed.fragment:
        raise SwiggyConnectorError("SWIGGY_CONFIGURATION_INVALID", "Swiggy callback must not contain a query or fragment.", 503)
    if _deployed_production() and not _truthy("SWIGGY_PRODUCTION_ACCESS_APPROVED"):
        raise SwiggyConnectorError("SWIGGY_APPROVAL_REQUIRED", "Swiggy production access is disabled until platform onboarding is approved.", 503)
    if _deployed_production() and not _truthy("SWIGGY_REDIRECT_ALLOWLISTED"):
        raise SwiggyConnectorError("SWIGGY_REDIRECT_NOT_ALLOWLISTED", "Swiggy must allowlist this callback before production connection is enabled.", 503)
    if _deployed_production() and not _truthy("SWIGGY_DATA_PROCESSING_APPROVED"):
        raise SwiggyConnectorError("SWIGGY_DATA_REVIEW_REQUIRED", "Swiggy data-processing approval is required before production connection is enabled.", 503)
    if _deployed_production() and (parsed.scheme != "https" or parsed.hostname in {"localhost", "127.0.0.1"}):
        raise SwiggyConnectorError("SWIGGY_CONFIGURATION_INVALID", "Production Swiggy callbacks must use the deployed HTTPS hostname.", 503)
    return value


def status_payload(db: Session, user_id: str) -> dict[str, Any]:
    enabled = _truthy("SWIGGY_INTEGRATION_ENABLED")
    connection = db.get(SwiggyConnection, user_id)
    reason = ""
    if not enabled:
        reason = "Swiggy connection is disabled. Twiggy's local simulator remains active."
    elif _deployed_production() and not all(_truthy(name) for name in (
        "SWIGGY_PRODUCTION_ACCESS_APPROVED", "SWIGGY_REDIRECT_ALLOWLISTED", "SWIGGY_DATA_PROCESSING_APPROVED"
    )):
        reason = "Swiggy production onboarding and data-processing approval are still required."
        enabled = False
    else:
        try:
            _encryption_key()
            _redirect_uri()
        except SwiggyConnectorError as error:
            reason = str(error)
            enabled = False
    return {
        "available": enabled,
        "connected": bool(connection),
        "mode": "PRODUCTION_APPROVED" if _deployed_production() and enabled else ("LOCAL_DEVELOPMENT" if enabled else "LOCAL_SIMULATOR"),
        "message": reason or ("Swiggy is connected for this Twiggy account." if connection else "Connect a Swiggy account to browse its Food MCP tools."),
    }


def _encryption_key() -> bytes:
    encoded = os.getenv("SWIGGY_TOKEN_ENCRYPTION_KEY", "").strip()
    if not encoded:
        raise SwiggyConnectorError("SWIGGY_ENCRYPTION_KEY_MISSING", "Set SWIGGY_TOKEN_ENCRYPTION_KEY in the server environment before enabling Swiggy.", 503)
    try:
        raw = base64.urlsafe_b64decode(encoded + "=" * (-len(encoded) % 4))
    except (ValueError, TypeError) as error:
        raise SwiggyConnectorError("SWIGGY_ENCRYPTION_KEY_INVALID", "SWIGGY_TOKEN_ENCRYPTION_KEY must be URL-safe base64 for 32 random bytes.", 503) from error
    if len(raw) != 32:
        raise SwiggyConnectorError("SWIGGY_ENCRYPTION_KEY_INVALID", "SWIGGY_TOKEN_ENCRYPTION_KEY must decode to exactly 32 random bytes.", 503)
    return raw


def encrypt_secret(value: str, associated_data: str, key: bytes | None = None) -> str:
    nonce = secrets.token_bytes(12)
    ciphertext = AESGCM(key or _encryption_key()).encrypt(nonce, value.encode("utf-8"), associated_data.encode("utf-8"))
    return base64.urlsafe_b64encode(nonce + ciphertext).decode("ascii").rstrip("=")


def decrypt_secret(value: str, associated_data: str, key: bytes | None = None) -> str:
    try:
        payload = base64.urlsafe_b64decode(value + "=" * (-len(value) % 4))
        if len(payload) < 29:
            raise ValueError("ciphertext too short")
        plaintext = AESGCM(key or _encryption_key()).decrypt(payload[:12], payload[12:], associated_data.encode("utf-8"))
        return plaintext.decode("utf-8")
    except (ValueError, InvalidTag, UnicodeDecodeError) as error:
        raise SwiggyConnectorError("SWIGGY_TOKEN_DECRYPT_FAILED", "Stored Swiggy credentials could not be decrypted. Reconnect Swiggy.", 503) from error


def _challenge(verifier: str) -> str:
    digest = hashlib.sha256(verifier.encode("ascii")).digest()
    return base64.urlsafe_b64encode(digest).decode("ascii").rstrip("=")


def _post_json(url: str, payload: dict[str, Any]) -> dict[str, Any]:
    try:
        with httpx.Client(timeout=httpx.Timeout(15.0, connect=5.0), follow_redirects=False) as client:
            response = client.post(url, json=payload, headers={"Accept": "application/json"})
    except httpx.HTTPError as error:
        raise SwiggyConnectorError("SWIGGY_UPSTREAM_UNAVAILABLE", "Swiggy OAuth is temporarily unavailable. Please retry.", 502) from error
    try:
        body = response.json()
    except ValueError:
        body = {}
    if response.is_redirect:
        raise SwiggyConnectorError("SWIGGY_UNEXPECTED_REDIRECT", "Swiggy OAuth returned an unexpected redirect.", 502)
    if not isinstance(body, dict):
        body = {}
    if not response.is_success:
        detail = body.get("error_description") or body.get("error") or "Swiggy OAuth request failed."
        raise SwiggyConnectorError("SWIGGY_OAUTH_FAILED", str(detail)[:300], 502)
    if not isinstance(body, dict):
        raise SwiggyConnectorError("SWIGGY_RESPONSE_INVALID", "Swiggy OAuth returned an invalid response.", 502)
    return body


def begin_authorization(db: Session, user_id: str) -> str:
    if not _truthy("SWIGGY_INTEGRATION_ENABLED"):
        raise SwiggyConnectorError("SWIGGY_DISABLED", "Swiggy connection is disabled until the operator enables its development or approved production configuration.", 503)
    _encryption_key()
    redirect_uri = _redirect_uri()
    registration = _post_json(REGISTER_URL, {
        "client_name": "Twiggy Genie",
        "redirect_uris": [redirect_uri],
        "grant_types": ["authorization_code", "refresh_token"],
        "response_types": ["code"],
        "token_endpoint_auth_method": "none",
    })
    client_id = registration.get("client_id")
    if not isinstance(client_id, str) or not client_id.strip():
        raise SwiggyConnectorError("SWIGGY_REGISTRATION_INVALID", "Swiggy did not return a client identifier.", 502)
    state = secrets.token_urlsafe(32)
    verifier = secrets.token_urlsafe(48)
    state_hash = token_digest(state)
    db.add(SwiggyOAuthAttempt(
        state_hash=state_hash,
        user_id=user_id,
        client_id=client_id,
        redirect_uri=redirect_uri,
        verifier_ciphertext=encrypt_secret(verifier, f"oauth-verifier:{user_id}:{state_hash}"),
        expires_at=utcnow() + timedelta(minutes=5),
    ))
    db.commit()
    query = urlencode({
        "response_type": "code",
        "client_id": client_id,
        "redirect_uri": redirect_uri,
        "code_challenge": _challenge(verifier),
        "code_challenge_method": "S256",
        "state": state,
        "scope": "mcp:tools",
    })
    return f"{AUTH_URL}?{query}"


def complete_authorization(db: Session, code: str, state: str) -> str:
    state_hash = token_digest(state)
    attempt = db.get(SwiggyOAuthAttempt, state_hash)
    if attempt is None or utc_naive(attempt.expires_at) <= utcnow():
        if attempt is not None:
            db.delete(attempt)
            db.commit()
        raise SwiggyConnectorError("SWIGGY_OAUTH_STATE_INVALID", "Swiggy sign-in expired or could not be verified. Start again.", 400)
    verifier = decrypt_secret(attempt.verifier_ciphertext, f"oauth-verifier:{attempt.user_id}:{state_hash}")
    user_id = attempt.user_id
    client_id = attempt.client_id
    redirect_uri = attempt.redirect_uri
    # Consume state before the network call so an authorization code cannot be replayed.
    db.delete(attempt)
    db.commit()
    token_body = _post_json(TOKEN_URL, {
        "grant_type": "authorization_code",
        "code": code,
        "code_verifier": verifier,
        "client_id": client_id,
        "redirect_uri": redirect_uri,
    })
    access_token = token_body.get("access_token")
    refresh_token = token_body.get("refresh_token") or access_token
    if not isinstance(access_token, str) or not access_token or not isinstance(refresh_token, str) or not refresh_token:
        raise SwiggyConnectorError("SWIGGY_TOKEN_RESPONSE_INVALID", "Swiggy did not return a usable session.", 502)
    expires_in = token_body.get("expires_in", 432000)
    try:
        lifetime = max(60, min(int(expires_in), 60 * 60 * 24 * 30))
    except (TypeError, ValueError):
        lifetime = 432000
    connection = db.get(SwiggyConnection, user_id)
    if connection is None:
        connection = SwiggyConnection(user_id=user_id, client_id=client_id,
                                      access_token_ciphertext="", refresh_token_ciphertext="",
                                      expires_at=utcnow())
        db.add(connection)
    connection.client_id = client_id
    connection.access_token_ciphertext = encrypt_secret(access_token, f"swiggy-access:{user_id}")
    connection.refresh_token_ciphertext = encrypt_secret(refresh_token, f"swiggy-refresh:{user_id}")
    connection.expires_at = utcnow() + timedelta(seconds=lifetime)
    db.commit()
    return user_id


def _refresh(db: Session, connection: SwiggyConnection) -> str:
    old_refresh = decrypt_secret(connection.refresh_token_ciphertext, f"swiggy-refresh:{connection.user_id}")
    body = _post_json(TOKEN_URL, {
        "grant_type": "refresh_token",
        "refresh_token": old_refresh,
        "client_id": connection.client_id,
    })
    access = body.get("access_token")
    refresh = body.get("refresh_token") or access
    if not isinstance(access, str) or not access or not isinstance(refresh, str) or not refresh:
        raise SwiggyConnectorError("SWIGGY_TOKEN_RESPONSE_INVALID", "Swiggy did not return a refreshed session. Reconnect Swiggy.", 401)
    try:
        lifetime = max(60, min(int(body.get("expires_in", 2592000)), 60 * 60 * 24 * 30))
    except (TypeError, ValueError):
        lifetime = 2592000
    connection.access_token_ciphertext = encrypt_secret(access, f"swiggy-access:{connection.user_id}")
    connection.refresh_token_ciphertext = encrypt_secret(refresh, f"swiggy-refresh:{connection.user_id}")
    connection.expires_at = utcnow() + timedelta(seconds=lifetime)
    db.commit()
    return access


def access_token_for_user(db: Session, user_id: str) -> tuple[SwiggyConnection, str]:
    connection = db.get(SwiggyConnection, user_id)
    if connection is None:
        raise SwiggyConnectorError("SWIGGY_NOT_CONNECTED", "Connect your Swiggy account first.", 409)
    if utc_naive(connection.expires_at) <= utcnow() + timedelta(seconds=60):
        return connection, _refresh(db, connection)
    token = decrypt_secret(connection.access_token_ciphertext, f"swiggy-access:{user_id}")
    return connection, token


async def _list_tools_async(token: str) -> list[dict[str, Any]]:
    headers = {"Authorization": f"Bearer {token}", "Accept": "application/json, text/event-stream"}
    async with httpx.AsyncClient(headers=headers, timeout=httpx.Timeout(20.0, connect=8.0)) as http_client:
        async with streamable_http_client(FOOD_URL, http_client=http_client) as (read_stream, write_stream, _):
            async with ClientSession(read_stream, write_stream) as session:
                await session.initialize()
                result = await session.list_tools()
                tools = []
                for tool in result.tools:
                    if tool.name not in READ_ONLY_TOOLS:
                        continue
                    row = {"name": tool.name, "description": (tool.description or "")[:2000]}
                    schema = getattr(tool, "inputSchema", None)
                    if schema is None:
                        schema = getattr(tool, "input_schema", None)
                    if schema is not None:
                        row["input_schema"] = schema.model_dump(mode="json") if hasattr(schema, "model_dump") else schema
                    tools.append(row)
                return tools


async def _call_tool_async(token: str, name: str, arguments: dict[str, Any]) -> dict[str, Any]:
    headers = {"Authorization": f"Bearer {token}", "Accept": "application/json, text/event-stream"}
    async with httpx.AsyncClient(headers=headers, timeout=httpx.Timeout(20.0, connect=8.0)) as http_client:
        async with streamable_http_client(FOOD_URL, http_client=http_client) as (read_stream, write_stream, _):
            async with ClientSession(read_stream, write_stream) as session:
                await session.initialize()
                result = await session.call_tool(name, arguments)
                if result.isError:
                    message = result.content[0].text if result.content else "Swiggy MCP tool failed."
                    message = str(message)[:400]
                    if _looks_like_auth_error(message):
                        raise SwiggyConnectorError("SWIGGY_AUTH_EXPIRED", "Swiggy session expired. Refreshing the user's authorized session is required.", 401)
                    raise SwiggyConnectorError("SWIGGY_TOOL_FAILED", message, 502)
                structured = getattr(result, "structuredContent", None)
                if isinstance(structured, dict):
                    return structured
                if result.content:
                    for content in result.content:
                        raw = getattr(content, "text", None)
                        if not raw:
                            continue
                        try:
                            value = json.loads(raw)
                        except (TypeError, ValueError):
                            continue
                        if isinstance(value, dict):
                            return value
                return {"content": [getattr(item, "text", "") for item in (result.content or [])]}


def _looks_like_auth_error(error: Any) -> bool:
    status = getattr(error, "status_code", None) or getattr(error, "status", None)
    response = getattr(error, "response", None)
    status = status or getattr(response, "status_code", None)
    if status in {401, 419}:
        return True
    message = str(error).lower()
    return any(term in message for term in ("401 unauthorized", "401: unauthorized", "session expired", "token expired", "invalid token", "status code 419"))


def _run_with_refresh(db: Session, user_id: str, operation):
    connection, token = access_token_for_user(db, user_id)
    try:
        return asyncio.run(operation(token))
    except Exception as error:
        if not _looks_like_auth_error(error):
            raise
    token = _refresh(db, connection)
    return asyncio.run(operation(token))


def list_read_only_tools(db: Session, user_id: str) -> list[dict[str, Any]]:
    try:
        return _run_with_refresh(db, user_id, _list_tools_async)
    except SwiggyConnectorError:
        raise
    except Exception as error:
        raise SwiggyConnectorError("SWIGGY_MCP_UNAVAILABLE", "Swiggy Food MCP could not be reached. Reconnect if your session expired, then retry.", 502) from error


def call_read_only_tool(db: Session, user_id: str, name: str, arguments: dict[str, Any]) -> dict[str, Any]:
    if name not in READ_ONLY_TOOLS:
        raise SwiggyConnectorError("SWIGGY_TOOL_NOT_ALLOWED", "This Swiggy operation is not available through the read-only connector.", 403)
    if not isinstance(arguments, dict):
        raise SwiggyConnectorError("SWIGGY_ARGUMENTS_INVALID", "Tool arguments must be an object.", 422)
    try:
        return _run_with_refresh(db, user_id, lambda token: _call_tool_async(token, name, arguments))
    except SwiggyConnectorError:
        raise
    except Exception as error:
        raise SwiggyConnectorError("SWIGGY_MCP_UNAVAILABLE", "Swiggy Food MCP could not be reached. Reconnect if your session expired, then retry.", 502) from error


def disconnect(db: Session, user_id: str) -> None:
    connection = db.get(SwiggyConnection, user_id)
    if connection is None:
        return
    try:
        access = decrypt_secret(connection.access_token_ciphertext, f"swiggy-access:{user_id}")
        with httpx.Client(timeout=httpx.Timeout(8.0, connect=5.0), follow_redirects=False) as client:
            client.post(LOGOUT_URL, headers={"Authorization": f"Bearer {access}", "Accept": "application/json"})
    except Exception:
        # Local deletion still happens if Swiggy logout is temporarily unavailable.
        pass
    db.delete(connection)
    attempts = db.scalars(select(SwiggyOAuthAttempt).where(SwiggyOAuthAttempt.user_id == user_id)).all()
    for attempt in attempts:
        db.delete(attempt)
    db.commit()

