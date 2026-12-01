"""Opt-in live Phase 6 smoke coverage."""

import os

import pytest
from structlog.testing import capture_logs

from app.models.enums import ItineraryItemType
from app.schemas.agent_io import AccommodationOutput, ActivityOutput
from app.tools.schemas import GeocodeOutput
from scripts.run_full_plan_demo import run


@pytest.mark.asyncio
async def test_full_plan_demo_normal_fake_path(
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Run the non-fault-injected fake demo through metrics calculation."""
    result = await run("Manali, India", fake=True)
    output = capsys.readouterr().out

    assert result.itinerary is not None
    assert "repair_iterations=0" in output


@pytest.mark.live
@pytest.mark.asyncio
async def test_live_full_plan_runs_against_real_providers() -> None:
    """Run the Manali plan against configured providers when explicitly enabled."""
    if os.getenv("RUN_LIVE_TESTS") != "1":
        pytest.skip("Set RUN_LIVE_TESTS=1 to run live provider coverage.")
    with capture_logs() as records:
        result = await run("Manali, India", fake=False)

    assert isinstance(result.geocode, GeocodeOutput)
    activities = ActivityOutput.model_validate(
        result.agent_results["activity"].data or {}
    )
    accommodation = AccommodationOutput.model_validate(
        result.agent_results["accommodation"].data or {}
    )
    assert sum(activity.verified for activity in activities.activities) >= 3
    assert any(option.verified for option in accommodation.options)
    assert not any(record.get("event") == "llm_provider_failed" for record in records)

    assert result.itinerary is not None
    itinerary_items = [
        item for day in result.itinerary.days for item in day.items
    ]
    assert any(item.item_type == ItineraryItemType.ACTIVITY for item in itinerary_items)
    assert any(
        item.item_type == ItineraryItemType.ACCOMMODATION
        and "check-in" in item.title.casefold()
        for item in itinerary_items
    )
