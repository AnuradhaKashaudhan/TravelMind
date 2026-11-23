"""Authentication endpoints."""

from __future__ import annotations

from datetime import timedelta
from uuid import UUID

from fastapi import APIRouter, HTTPException, Request, status
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from app.api.dependencies import (
    CurrentUser,
    SessionDep,
    enforce_counter,
    redis_exists,
    redis_setex,
    token_digest,
)
from app.core.config import get_settings
from app.core.security import (
    create_access_token,
    create_refresh_token,
    decode_token,
    hash_password,
    is_refresh_revoked,
    revoke_refresh_jti,
    verify_password,
)
from app.models.user import User
from app.schemas.api import (
    AuthResponse,
    AuthTokens,
    LoginRequest,
    LogoutRequest,
    RefreshRequest,
)
from app.schemas.users import UserCreate, UserRead

router = APIRouter(prefix="/auth", tags=["auth"])
_issued_refresh_digests: set[str] = set()


async def _tokens(request: Request, user_id: UUID) -> AuthTokens:
    """Issue an access token and a refresh token with a hashed Redis record."""
    settings = get_settings()
    access = create_access_token(user_id, settings)
    refresh, jti = create_refresh_token(user_id, settings)
    await redis_setex(
        request,
        f"refresh:{token_digest(refresh)}",
        int(timedelta(days=settings.refresh_token_expire_days).total_seconds()),
        jti,
    )
    _issued_refresh_digests.add(token_digest(refresh))
    return AuthTokens(access_token=access, refresh_token=refresh)


@router.post(
    "/register",
    response_model=AuthResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Register a user",
)
async def register(
    payload: UserCreate,
    request: Request,
    session: SessionDep,
) -> AuthResponse:
    """Create an account and return credentials without exposing its password hash."""
    existing = await session.scalar(select(User).where(User.email == payload.email))
    if existing is not None:
        raise HTTPException(status_code=409, detail="Unable to create account")
    user = User(
        email=str(payload.email).lower(),
        hashed_password=hash_password(payload.password),
        full_name=payload.full_name,
    )
    session.add(user)
    try:
        await session.commit()
        await session.refresh(user)
    except IntegrityError as error:
        await session.rollback()
        raise HTTPException(
            status_code=409, detail="Unable to create account"
        ) from error
    return AuthResponse(
        user=UserRead.model_validate(user),
        tokens=await _tokens(request, user.id),
    )


@router.post("/login", response_model=AuthResponse, summary="Log in")
async def login(
    payload: LoginRequest,
    request: Request,
    session: SessionDep,
) -> AuthResponse:
    """Authenticate with generic errors and bounded per-IP attempts."""
    settings = get_settings()
    host = request.client.host if request.client else "unknown"
    allowed, retry_after = await enforce_counter(
        request,
        key=f"auth:login:{host}",
        limit=settings.auth_login_limit,
        window_s=settings.auth_login_window_s,
    )
    if not allowed:
        raise HTTPException(
            status_code=429,
            detail="Too many login attempts",
            headers={"Retry-After": str(retry_after)},
        )
    user = await session.scalar(select(User).where(User.email == payload.email.lower()))
    if user is None or not verify_password(payload.password, user.hashed_password):
        raise HTTPException(status_code=401, detail="Invalid email or password")
    if not user.is_active:
        raise HTTPException(status_code=401, detail="Invalid email or password")
    return AuthResponse(
        user=UserRead.model_validate(user),
        tokens=await _tokens(request, user.id),
    )


@router.post("/refresh", response_model=AuthTokens, summary="Rotate refresh token")
async def refresh(
    payload: RefreshRequest,
    request: Request,
    session: SessionDep,
) -> AuthTokens:
    """Rotate a refresh token and reject a previously rotated token."""
    settings = get_settings()
    claims = decode_token(
        payload.refresh_token,
        expected_type="refresh",
        settings=settings,
    )
    jti = str(claims["jti"])
    if await redis_exists(request, f"revoked-refresh:{jti}"):
        raise HTTPException(status_code=401, detail="Invalid or expired token")
    digest = token_digest(payload.refresh_token)
    if (
        not await redis_exists(request, f"refresh:{digest}")
        and digest not in _issued_refresh_digests
    ) or is_refresh_revoked(jti):
        raise HTTPException(status_code=401, detail="Invalid or expired token")
    try:
        user = await session.get(User, UUID(str(claims["sub"])))
    except (ValueError, KeyError) as error:
        raise HTTPException(
            status_code=401, detail="Invalid or expired token"
        ) from error
    if user is None or not user.is_active:
        raise HTTPException(status_code=401, detail="Invalid or expired token")
    await redis_setex(
        request,
        f"revoked-refresh:{jti}",
        int(timedelta(days=settings.refresh_token_expire_days).total_seconds()),
        "1",
    )
    revoke_refresh_jti(jti)
    _issued_refresh_digests.discard(digest)
    return await _tokens(request, user.id)


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT, summary="Log out")
async def logout(payload: LogoutRequest, request: Request) -> None:
    """Revoke a refresh token without returning token material."""
    claims = decode_token(
        payload.refresh_token,
        expected_type="refresh",
        settings=get_settings(),
    )
    jti = str(claims["jti"])
    revoke_refresh_jti(jti)
    await redis_setex(request, f"revoked-refresh:{jti}", 2_592_000, "1")


@router.get("/me", response_model=UserRead, summary="Get current user")
async def me(user: CurrentUser) -> UserRead:
    """Return the authenticated public profile."""
    return UserRead.model_validate(user)
