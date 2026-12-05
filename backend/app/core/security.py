"""Password hashing, JWT tokens, and authenticated-user primitives."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any
from urllib.parse import urlsplit
from uuid import UUID, uuid4

import jwt
from argon2 import PasswordHasher
from argon2.exceptions import VerificationError, VerifyMismatchError
from fastapi import HTTPException, status
from sqlalchemy.engine import make_url
from sqlalchemy.exc import ArgumentError

from app.core.config import Settings, get_settings
from app.models.enums import UserRole
from app.models.user import User

_password_hasher = PasswordHasher()
_revoked_refresh_tokens: set[str] = set()
_DEVELOPMENT_JWT_PLACEHOLDER = "development-only-change-me"
_DEVELOPMENT_DATABASE_CREDENTIAL = "travelmind"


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
    purpose: str,
    expires_delta: timedelta,
    settings: Settings,
    jti: str | None = None,
) -> str:
    now = datetime.now(UTC)
    payload: dict[str, Any] = {
        "sub": str(subject),
        "type": purpose,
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
        purpose="access",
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
            purpose="refresh",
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
        and config.jwt_secret.get_secret_value() == _DEVELOPMENT_JWT_PLACEHOLDER
    ):
        raise RuntimeError("JWT_SECRET must be changed outside development")


def validate_production_settings(settings: Settings | None = None) -> None:
    """Reject unsafe development defaults in production configuration."""
    config = settings or get_settings()
    if config.environment.casefold() != "production":
        return

    secret = config.jwt_secret.get_secret_value()
    if secret == _DEVELOPMENT_JWT_PLACEHOLDER or len(secret.encode("utf-8")) < 32:
        raise RuntimeError("Production requires a JWT secret of at least 32 bytes")
    if "*" in config.cors_origin_list:
        raise RuntimeError("Production CORS origins must not include a wildcard")
    if config.docs_enabled:
        raise RuntimeError("Production API documentation must be disabled")
    if config.use_fake_providers:
        raise RuntimeError("Production must not use fake providers")

    try:
        database_url = make_url(config.db_url)
    except ArgumentError:
        raise RuntimeError("Production database URL is invalid") from None
    if (
        database_url.username == _DEVELOPMENT_DATABASE_CREDENTIAL
        or database_url.password == _DEVELOPMENT_DATABASE_CREDENTIAL
        or database_url.host in {"localhost", "127.0.0.1"}
    ):
        raise RuntimeError("Production database URL uses a development default")

    redis_url = urlsplit(config.redis_url)
    if (
        redis_url.hostname in {"localhost", "127.0.0.1", "redis"}
        and redis_url.port in {None, 6379}
        and redis_url.password in {None, "", "travelmind"}
    ):
        raise RuntimeError("Production Redis URL uses a development default")


def role_allows(user: User, roles: set[UserRole]) -> bool:
    """Return whether a user has one of the required roles."""
    return user.role in roles


def revoke_refresh_jti(jti: str) -> None:
    """Revoke a refresh token identifier for the process fallback store."""
    _revoked_refresh_tokens.add(jti)


def is_refresh_revoked(jti: str) -> bool:
    """Return whether a refresh identifier has been revoked."""
    return jti in _revoked_refresh_tokens
