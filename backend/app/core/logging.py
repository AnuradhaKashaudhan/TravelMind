"""Structured JSON logging and request context helpers."""

import logging
import re

import structlog
from structlog.contextvars import bind_contextvars, clear_contextvars
from structlog.typing import EventDict, WrappedLogger

from app.core.config import get_settings

_QUERY_SECRET = re.compile(
    r"(?i)(\b(?:key|access_token)\s*=\s*)[^&\s,;\"'<>})]+"
)
_AUTHORIZATION_SECRET = re.compile(
    r"(?i)(\bauthorization\b[\"']?\s*[:=]\s*)(?:(?:bearer|basic)\s+)?[^,\s\"']+"
)
_HEADER_SECRET = re.compile(
    r"(?i)(\bx-goog-api-key\b[\"']?\s*[:=]\s*)[^,\s\"']+"
)
_SECRET_FIELDS = {
    "access_token",
    "authorization",
    "api_key",
    "key",
    "x-goog-api-key",
    "x_goog_api_key",
}


def _redact(value: object) -> object:
    """Redact credentials from nested log values and URL-like strings."""
    if isinstance(value, str):
        redacted = _QUERY_SECRET.sub(r"\1[REDACTED]", value)
        redacted = _AUTHORIZATION_SECRET.sub(r"\1[REDACTED]", redacted)
        return _HEADER_SECRET.sub(r"\1[REDACTED]", redacted)
    if isinstance(value, dict):
        return {
            key: "[REDACTED]" if key.casefold() in _SECRET_FIELDS else _redact(item)
            for key, item in value.items()
        }
    if isinstance(value, list):
        return [_redact(item) for item in value]
    if isinstance(value, tuple):
        return tuple(_redact(item) for item in value)
    return value


def redact_sensitive_data(
    logger: WrappedLogger, method_name: str, event_dict: EventDict
) -> EventDict:
    """Mask credentials in structured fields and rendered message text."""
    del logger, method_name
    for key, value in tuple(event_dict.items()):
        event_dict[key] = (
            "[REDACTED]" if key.casefold() in _SECRET_FIELDS else _redact(value)
        )
    return event_dict


def configure_logging() -> None:
    """Configure structlog to emit JSON with contextual request fields."""
    logging.getLogger("httpx").setLevel(logging.WARNING)
    logging.getLogger("httpcore").setLevel(logging.WARNING)
    logging.basicConfig(
        format="%(message)s",
        level=get_settings().log_level.upper(),
        force=True,
    )
    structlog.configure(
        processors=[
            structlog.contextvars.merge_contextvars,
            structlog.processors.add_log_level,
            structlog.processors.TimeStamper(fmt="iso"),
            structlog.processors.StackInfoRenderer(),
            structlog.processors.format_exc_info,
            redact_sensitive_data,
            structlog.processors.JSONRenderer(),
        ],
        wrapper_class=structlog.make_filtering_bound_logger(
            logging.getLevelName(get_settings().log_level.upper())
        ),
        logger_factory=structlog.stdlib.LoggerFactory(),
        cache_logger_on_first_use=True,
    )


__all__ = ["bind_contextvars", "clear_contextvars", "configure_logging"]
