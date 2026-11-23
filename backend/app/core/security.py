"""Password hashing, JWT tokens, and authenticated-user primitives."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import UUID, uuid4

import jwt
from argon2 import PasswordHasher
from argon2.exceptions import VerificationError, VerifyMismatchError
from fastapi import HTTPException, status

from app.core.config import Settings, get_settings
from app.models.enums import UserRole
from app.models.user import User

_password_hasher = PasswordHasher()
_revoked_refresh_tokens: set[str] = set()


def hash_password(password: str) -> str:
    """Hash a password with Argon2id."""
    return _password_hasher.hash(password)


def verify_password(password: str, password_hash: str) -> bool:
    """Verify a password without exposing hashing details to callers."""
    try:
        return _password_hasher.verify(password_hash, password)
    except (VerifyMismatchError, VerificationError):
        return False


def _encode_token(
    subject: UUID,
    *,
    token_type: str,
    expires_delta: timedelta,
    settings: Settings,
    jti: str | None = None,
) -> str:
    now = datetime.now(UTC)
    payload: dict[str, Any] = {
        "sub": str(subject),
        "type": token_type,
        "iat": now,
        "exp": now + expires_delta,
        "jti": jti or str(uuid4()),
    }
    return jwt.encode(
        payload, settings.jwt_secret.get_secret_value(), algorithm="HS256"
    )


def create_access_token(subject: UUID, settings: Settings | None = None) -> str:
    """Create a short-lived access token."""
    config = settings or get_settings()
    return _encode_token(
        subject,
        token_type="access",
        expires_delta=timedelta(minutes=config.access_token_expire_minutes),
        settings=config,
    )


def create_refresh_token(
    subject: UUID,
    settings: Settings | None = None,
) -> tuple[str, str]:
    """Create a refresh token and return its opaque rotation identifier."""
    config = settings or get_settings()
    jti = str(uuid4())
    return (
        _encode_token(
            subject,
            token_type="refresh",
            expires_delta=timedelta(days=config.refresh_token_expire_days),
            settings=config,
            jti=jti,
        ),
        jti,
    )


def decode_token(
    token: str, *, expected_type: str, settings: Settings
) -> dict[str, Any]:
    """Decode and validate a signed token of the expected type."""
    try:
        payload = jwt.decode(
            token,
            settings.jwt_secret.get_secret_value(),
            algorithms=["HS256"],
        )
    except jwt.PyJWTError as error:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired token",
            headers={"WWW-Authenticate": "Bearer"},
        ) from error
    if payload.get("type") != expected_type or not payload.get("sub"):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired token",
            headers={"WWW-Authenticate": "Bearer"},
        )
    return payload


def ensure_jwt_secret(settings: Settings | None = None) -> None:
    """Reject the development placeholder outside development environments."""
    config = settings or get_settings()
    if (
        config.environment.lower() not in {"development", "test"}
        and config.jwt_secret.get_secret_value() == "development-only-change-me"
    ):
        raise RuntimeError("JWT_SECRET must be changed outside development")


def role_allows(user: User, roles: set[UserRole]) -> bool:
    """Return whether a user has one of the required roles."""
    return user.role in roles


def revoke_refresh_jti(jti: str) -> None:
    """Revoke a refresh token identifier for the process fallback store."""
    _revoked_refresh_tokens.add(jti)


def is_refresh_revoked(jti: str) -> bool:
    """Return whether a refresh identifier has been revoked."""
    return jti in _revoked_refresh_tokens
