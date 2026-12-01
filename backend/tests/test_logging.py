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
