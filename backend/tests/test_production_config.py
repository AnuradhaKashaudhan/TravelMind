"""Production configuration safety-guard tests."""

import pytest

from app.core.config import Settings
from app.core.security import validate_production_settings

_SAFE_SETTINGS = {
    "environment": "production",
    "jwt_secret": "production-secret-with-at-least-thirty-two-bytes",
    "db_url": "postgresql+asyncpg://appuser:database-secret@db.example/travelmind",
    "redis_url": "redis://:redis-secret@cache.example:6379/0",
    "use_fake_providers": False,
    "docs_enabled": False,
    "cors_origins": "https://travelmind.example",
}


@pytest.mark.parametrize(
    ("override", "message"),
    [
        ({"jwt_secret": "short"}, "at least 32 bytes"),
        ({"cors_origins": "*"}, "wildcard"),
        ({"docs_enabled": True}, "documentation"),
        ({"use_fake_providers": True}, "fake providers"),
        (
            {"db_url": "postgresql+asyncpg://travelmind:travelmind@db.example/app"},
            "database URL",
        ),
        ({"redis_url": "redis://redis:6379/0"}, "Redis URL"),
        ({"redis_url": "redis://:travelmind@redis:6379/0"}, "Redis URL"),
    ],
)
def test_production_guard_rejects_unsafe_defaults(
    override: dict[str, object],
    message: str,
) -> None:
    """Reject each unsafe production setting without disclosing its value."""
    settings = Settings(_env_file=None, **(_SAFE_SETTINGS | override))

    with pytest.raises(RuntimeError, match=message):
        validate_production_settings(settings)


def test_production_guard_accepts_explicit_secure_configuration() -> None:
    """Allow production settings with explicit credentials and safe defaults."""
    settings = Settings(_env_file=None, **_SAFE_SETTINGS)

    validate_production_settings(settings)


def test_production_guard_does_not_change_development_configuration() -> None:
    """Keep local development defaults valid."""
    validate_production_settings(Settings(_env_file=None))
