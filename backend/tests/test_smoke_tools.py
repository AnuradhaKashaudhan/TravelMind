import pytest
from pydantic import SecretStr

from app.core.config import Settings
from scripts import smoke_tools


def test_live_smoke_refuses_fake_provider_mode(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """The live flag stops before registry construction when fake mode is set."""
    monkeypatch.setattr(
        smoke_tools,
        "get_settings",
        lambda: Settings(
            _env_file=None,
            use_fake_providers=True,
            google_maps_api_key=SecretStr("test-key"),
        ),
    )

    assert smoke_tools.main(["--live"]) == 2
    assert "USE_FAKE_PROVIDERS is true" in capsys.readouterr().out
