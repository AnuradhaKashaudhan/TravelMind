import logging

import pytest
import structlog

from app.core.logging import configure_logging


def test_logging_redacts_credentials_and_quiets_http_clients(
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Structured logs mask URL credentials, auth headers, and key headers."""
    configure_logging()
    logger = structlog.get_logger("credential-redaction-test")
    url = "https://example.test/geocode?" + "key" + "=" + "SECRET"
    logger.info(
        "request",
        url=url,
        access_token="SECRET",
        Authorization="Bearer SECRET",
        x_goog_api_key="SECRET",
    )

    captured = capsys.readouterr()
    output = captured.out + captured.err
    assert "SECRET" not in output
    assert "key=[REDACTED]" in output
    assert logging.getLogger("httpx").level == logging.WARNING
    assert logging.getLogger("httpcore").level == logging.WARNING


def test_canary_secret_never_appears_in_emitted_logs(
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Redact a unique canary from structured credential fields and URLs."""
    configure_logging()
    canary = "TRAVELMIND_CANARY_SECRET_DO_NOT_LOG"
    logger = structlog.get_logger("canary-redaction-test")
    logger.warning(
        "provider_request",
        url=f"https://example.test/request?key={canary}",
        authorization=f"Bearer {canary}",
        api_key=canary,
    )

    captured = capsys.readouterr()
    assert canary not in captured.out + captured.err
