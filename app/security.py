from __future__ import annotations

import hashlib
import secrets
from datetime import timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from .db import ApiToken, User, UserProfile, utc_naive, utcnow


def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, 240_000)
    return f"pbkdf2_sha256${salt.hex()}${digest.hex()}"


def verify_password(password: str, stored: str) -> bool:
    try:
        _, salt_hex, expected = stored.split("$", 2)
        actual = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), bytes.fromhex(salt_hex), 240_000)
        return secrets.compare_digest(actual.hex(), expected)
    except (ValueError, TypeError):
        return False


def token_digest(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def issue_token(db: Session, user_id: str, ttl_hours: int | None = None) -> tuple[str, object]:
    import os

    hours = ttl_hours or int(os.getenv("TOKEN_TTL_HOURS", "24"))
    token = secrets.token_urlsafe(36)
    expires = utcnow() + timedelta(hours=hours)
    db.add(ApiToken(token_hash=token_digest(token), user_id=user_id, expires_at=expires))
    return token, expires


def resolve_token(db: Session, token: str | None) -> User | None:
    if not token:
        return None
    record = db.scalar(select(ApiToken).where(ApiToken.token_hash == token_digest(token)))
    if record is None or utc_naive(record.expires_at) <= utcnow():
        return None
    return db.get(User, record.user_id)


def create_user(
    db: Session,
    *,
    email: str,
    password: str = "",
    display_name: str = "Genie user",
    city: str,
    diet: str,
    allergens: list[str] | None,
    budget: int,
    address: str = "",
    latitude: float | None = None,
    longitude: float | None = None,
) -> tuple[User, str, object]:
    user = User(email=email.lower().strip(), password_hash=hash_password(password) if password else "", display_name=display_name)
    user.profile = UserProfile(
        city=city,
        diet=diet,
        allergens=[a.strip().lower() for a in (allergens or [])],
        budget_rupees=budget,
        address=address,
        latitude=latitude,
        longitude=longitude,
    )
    db.add(user)
    db.flush()
    token, expires = issue_token(db, user.id)
    db.commit()
    db.refresh(user)
    return user, token, expires
