"""Password hashing (Argon2) and JWT token helpers."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta
from typing import Literal

import jwt
from pwdlib import PasswordHash

from app.core.config import Settings

TokenType = Literal["access", "refresh"]

_password_hasher = PasswordHash.recommended()


class TokenError(ValueError):
    """Raised when a JWT token is invalid, expired, or of the wrong type."""


def hash_password(password: str) -> str:
    """Return an Argon2 hash for the given plaintext password."""
    return _password_hasher.hash(password)


def verify_password(password: str, password_hash: str) -> bool:
    """Verify a plaintext password against a stored Argon2 hash."""
    return _password_hasher.verify(password, password_hash)


def _create_token(
    user_id: uuid.UUID,
    *,
    token_type: TokenType,
    expires_delta: timedelta,
    settings: Settings,
) -> str:
    now = datetime.now(UTC)
    payload = {
        "sub": str(user_id),
        "type": token_type,
        "iat": int(now.timestamp()),
        "exp": int((now + expires_delta).timestamp()),
    }
    return jwt.encode(payload, settings.jwt_secret, algorithm=settings.jwt_algorithm)


def create_access_token(user_id: uuid.UUID, settings: Settings) -> str:
    """Create a signed short-lived access JWT."""
    return _create_token(
        user_id,
        token_type="access",
        expires_delta=timedelta(minutes=settings.jwt_access_token_minutes),
        settings=settings,
    )


def create_refresh_token(user_id: uuid.UUID, settings: Settings) -> str:
    """Create a signed refresh JWT."""
    return _create_token(
        user_id,
        token_type="refresh",
        expires_delta=timedelta(days=settings.jwt_refresh_token_days),
        settings=settings,
    )


def decode_token(
    token: str,
    settings: Settings,
    *,
    expected_type: TokenType,
) -> uuid.UUID:
    """Decode and validate a JWT token, returning its user UUID."""
    try:
        payload = jwt.decode(
            token,
            settings.jwt_secret,
            algorithms=[settings.jwt_algorithm],
        )
    except jwt.PyJWTError as exc:
        raise TokenError(f"Invalid or expired token: {exc}") from exc

    if payload.get("type") != expected_type:
        raise TokenError(f"Expected {expected_type} token")
    sub = payload.get("sub")
    if not sub:
        raise TokenError("Token missing subject")
    try:
        return uuid.UUID(str(sub))
    except ValueError as exc:
        raise TokenError("Token subject is not a valid UUID") from exc
