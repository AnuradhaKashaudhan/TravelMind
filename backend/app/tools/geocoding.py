"""Google Geocoding API address and coordinate conversion tools."""

from __future__ import annotations

from typing import Any

import httpx
import structlog
from pydantic import BaseModel, Field, SecretStr, ValidationError

from app.core.config import get_settings
from app.core.exceptions import ToolError
from app.tools.base import Tool
from app.tools.google_maps import GoogleMapsClient
from app.tools.schemas import (
    GeocodeInput,
    GeocodeOutput,
    ReverseGeocodeInput,
)

logger = structlog.get_logger(__name__)


class _GoogleLatLng(BaseModel):
    """Google Geocoding coordinate object."""

    lat: float
    lng: float


class _GoogleGeometry(BaseModel):
    """Google Geocoding result geometry."""

    location: _GoogleLatLng


class _GoogleGeocodeResult(BaseModel):
    """Subset of a Google Geocoding result."""

    formatted_address: str
    geometry: _GoogleGeometry
    place_id: str | None = None
    types: list[str] = Field(default_factory=list)


class _GoogleGeocodeResponse(BaseModel):
    """Google Geocoding response envelope."""

    status: str
    results: list[_GoogleGeocodeResult] = Field(default_factory=list)
    error_message: str | None = None


class _GoogleGeocodeTool(Tool[Any, GeocodeOutput]):
    """Shared Google Geocoding endpoint behavior."""

    provider = "google_geocoding"
    output_schema = GeocodeOutput

    def __init__(
        self,
        *,
        maps: GoogleMapsClient | None = None,
        api_key: SecretStr | None = None,
        http_client: httpx.AsyncClient | None = None,
    ) -> None:
        """Create a geocoding tool with the configured cache duration."""
        self.maps = maps or GoogleMapsClient(api_key, http_client=http_client)
        super().__init__(cache_ttl_s=get_settings().geocoding_cache_ttl_s)

    def _normalize(self, result: _GoogleGeocodeResult) -> GeocodeOutput:
        """Convert Google result fields to the normalized contract."""
        return GeocodeOutput(
            formatted_address=result.formatted_address,
            lat=result.geometry.location.lat,
            lng=result.geometry.location.lng,
            place_id=result.place_id,
            types=result.types,
        )

    def _first_result(self, response_data: object) -> _GoogleGeocodeResult:
        """Validate the response and require a first geocoding result."""
        try:
            response = _GoogleGeocodeResponse.model_validate(response_data)
        except ValidationError as error:
            raise ToolError("Google Geocoding returned an invalid response") from error
        logger.info(
            "geocoding_response",
            status=response.status,
            error_message=response.error_message,
        )
        if response.status == "ZERO_RESULTS":
            raise ToolError("Google Geocoding returned no results (ZERO_RESULTS)")
        if response.status == "REQUEST_DENIED":
            detail = response.error_message or "API not enabled or key restricted"
            raise ToolError(
                f"Google Geocoding request denied (REQUEST_DENIED): {detail}"
            )
        if response.status == "OVER_QUERY_LIMIT":
            detail = response.error_message or "request quota exceeded"
            raise ToolError(
                f"Google Geocoding quota exceeded (OVER_QUERY_LIMIT): {detail}"
            )
        if response.status != "OK":
            detail = response.error_message or "provider returned no details"
            raise ToolError(f"Google Geocoding failed ({response.status}): {detail}")
        if not response.results:
            raise ToolError("Google Geocoding returned no results (OK)")
        return response.results[0]


class GeocodeTool(_GoogleGeocodeTool):
    """Convert an address to geographic coordinates."""

    name = "geocode"
    description = "Convert an address into latitude and longitude."
    input_schema = GeocodeInput

    async def _run(self, payload: GeocodeInput) -> GeocodeOutput:
        """Call Google Geocoding and normalize its first result."""
        params = self.maps.authenticated_params({"address": payload.address})
        response = await self.maps.http.get(
            "https://maps.googleapis.com/maps/api/geocode/json",
            params=params,
        )
        if response.status_code == 429 or response.status_code >= 500:
            _raise_safe_http_error(response.status_code)
        result = self._first_result(response.json())
        if not response.is_success:
            _raise_safe_http_error(response.status_code)
        return self._normalize(result)


class ReverseGeocodeTool(_GoogleGeocodeTool):
    """Convert coordinates to a formatted address."""

    name = "reverse_geocode"
    description = "Convert latitude and longitude into a formatted address."
    input_schema = ReverseGeocodeInput

    async def _run(self, payload: ReverseGeocodeInput) -> GeocodeOutput:
        """Call Google reverse geocoding and normalize its first result."""
        params = self.maps.authenticated_params(
            {"latlng": f"{payload.lat},{payload.lng}"}
        )
        response = await self.maps.http.get(
            "https://maps.googleapis.com/maps/api/geocode/json",
            params=params,
        )
        if response.status_code == 429 or response.status_code >= 500:
            _raise_safe_http_error(response.status_code)
        result = self._first_result(response.json())
        if not response.is_success:
            _raise_safe_http_error(response.status_code)
        return self._normalize(result)


def _raise_safe_http_error(status_code: int) -> None:
    """Preserve transient status handling without retaining a credential URL."""
    request = httpx.Request(
        "GET", "https://maps.googleapis.com/maps/api/geocode/json"
    )
    response = httpx.Response(status_code, request=request)
    response.raise_for_status()


class GeocodingTools:
    """Facade exposing geocode and reverse_geocode as named methods."""

    def __init__(
        self,
        *,
        api_key: SecretStr | None = None,
        http_client: httpx.AsyncClient | None = None,
    ) -> None:
        """Create both geocoding operations over a shared Google client."""
        maps = GoogleMapsClient(api_key, http_client=http_client)
        self.geocode_tool = GeocodeTool(maps=maps)
        self.reverse_geocode_tool = ReverseGeocodeTool(maps=maps)

    async def geocode(self, address: str) -> GeocodeOutput:
        """Convert an address to coordinates."""
        return await self.geocode_tool.run({"address": address})

    async def reverse_geocode(self, lat: float, lng: float) -> GeocodeOutput:
        """Convert coordinates to a formatted address."""
        return await self.reverse_geocode_tool.run({"lat": lat, "lng": lng})
