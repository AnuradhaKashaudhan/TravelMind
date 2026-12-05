"""FastAPI application factory and foundational endpoints."""

import asyncio
import ipaddress
import threading
import time
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Any
from uuid import uuid4

import structlog
from alembic.config import Config
from alembic.runtime.migration import MigrationContext
from alembic.script import ScriptDirectory
from fastapi import FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, Response
from redis.asyncio import Redis
from redis.exceptions import RedisError
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from starlette.middleware.base import RequestResponseEndpoint

from app.agents.registry import build_default_agent_registry
from app.api.routes.ws import router as websocket_router
from app.api.routes_api import router as api_router
from app.api.routes_auth import router as auth_router
from app.core.cache import RedisCache, close_cache
from app.core.config import get_settings
from app.core.exceptions import register_exception_handlers
from app.core.logging import bind_contextvars, clear_contextvars, configure_logging
from app.core.metrics import metrics as runtime_metrics
from app.core.security import ensure_jwt_secret, validate_production_settings
from app.db.session import SessionFactory, engine
from app.llm.factory import build_llm_router
from app.orchestration.checkpoint import postgres_checkpointer
from app.orchestration.events import EventBus, PersistentEventBus
from app.services.memory_service import MemoryService
from app.services.planning_service import PlanningService
from app.services.replanning_service import ReplanningService
from app.tools.registry import build_default_tool_registry

logger = structlog.get_logger(__name__)
VERSION = "0.1.0"
_REQUEST_DURATION_BUCKETS = (0.01, 0.05, 0.1, 0.5, 1.0, 5.0)


class RequestMetrics:
    """Thread-safe in-process request counters and latency histograms."""

    def __init__(self) -> None:
        """Create empty metric collections and a lock for middleware updates."""
        self._lock = threading.Lock()
        self._counts: dict[tuple[str, str, int], int] = {}
        self._duration_counts: dict[tuple[str, str, float | None], int] = {}
        self._duration_sums: dict[tuple[str, str], float] = {}

    def observe(
        self,
        method: str,
        path: str,
        status_code: int,
        duration_s: float,
    ) -> None:
        """Record one HTTP request and its duration."""
        with self._lock:
            request_key = (method, path, status_code)
            self._counts[request_key] = self._counts.get(request_key, 0) + 1
            duration_key = (method, path)
            self._duration_sums[duration_key] = (
                self._duration_sums.get(duration_key, 0.0) + duration_s
            )
            for bucket in (*_REQUEST_DURATION_BUCKETS, None):
                if bucket is None or duration_s <= bucket:
                    histogram_key = (method, path, bucket)
                    self._duration_counts[histogram_key] = (
                        self._duration_counts.get(histogram_key, 0) + 1
                    )

    def render(self, gauges: dict[str, int]) -> str:
        """Render collected HTTP metrics and process gauges in Prometheus format."""
        lines = [
            "# HELP travelmind_http_requests_total HTTP requests by route and status.",
            "# TYPE travelmind_http_requests_total counter",
        ]
        with self._lock:
            for (method, path, status_code), count in sorted(self._counts.items()):
                labels = _prometheus_labels(
                    {"method": method, "path": path, "status": str(status_code)}
                )
                lines.append(f"travelmind_http_requests_total{labels} {count}")
            lines.extend(
                [
                    "# HELP travelmind_http_request_duration_seconds "
                    "HTTP request duration.",
                    "# TYPE travelmind_http_request_duration_seconds histogram",
                ]
            )
            for (method, path), total in sorted(self._duration_sums.items()):
                for bucket in (*_REQUEST_DURATION_BUCKETS, None):
                    count = self._duration_counts.get((method, path, bucket), 0)
                    bound = "+Inf" if bucket is None else str(bucket)
                    labels = _prometheus_labels(
                        {"method": method, "path": path, "le": bound}
                    )
                    lines.append(
                        f"travelmind_http_request_duration_seconds_bucket"
                        f"{labels} {count}"
                    )
                labels = _prometheus_labels({"method": method, "path": path})
                lines.append(
                    f"travelmind_http_request_duration_seconds_sum{labels} {total:.6f}"
                )
                lines.append(
                    f"travelmind_http_request_duration_seconds_count{labels} "
                    f"{self._duration_counts.get((method, path, None), 0)}"
                )
        for name, value in sorted(gauges.items()):
            lines.extend(
                [
                    f"# TYPE {name} gauge",
                    f"{name} {value}",
                ]
            )
        return "\n".join(lines) + "\n"


def _prometheus_labels(labels: dict[str, str]) -> str:
    """Escape Prometheus label values."""
    escaped = []
    for key, value in sorted(labels.items()):
        value = value.replace("\\", "\\\\").replace("\n", "\\n").replace('"', '\\"')
        escaped.append(f'{key}="{value}"')
    return "{" + ",".join(escaped) + "}"


async def drain_background_tasks(
    tasks: dict[object, asyncio.Task[Any]],
    event_bus: EventBus | None,
) -> None:
    """Cancel and await app-owned runs before flushing their event publications."""
    outstanding = tuple(tasks.values())
    for task in outstanding:
        if not task.done():
            task.cancel()
    if outstanding:
        await asyncio.gather(*outstanding, return_exceptions=True)
    if event_bus is not None:
        await event_bus.flush()


async def check_database() -> None:
    """Verify that PostgreSQL can execute a trivial query."""
    async with engine.connect() as connection:
        await connection.execute(text("SELECT 1"))


async def check_redis(request: Request) -> None:
    """Verify that the application Redis client responds to a ping."""
    redis_client: Redis = request.app.state.redis
    await redis_client.ping()


async def check_migrations() -> None:
    """Verify that the database is upgraded to every Alembic head."""
    config = Config("alembic.ini")
    script = ScriptDirectory.from_config(config)
    async with engine.connect() as connection:
        current_heads = await connection.run_sync(
            lambda sync_connection: set(
                MigrationContext.configure(sync_connection).get_current_heads()
            )
        )
    if current_heads != set(script.get_heads()):
        raise RuntimeError("Database migrations are not at head")


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    """Create shared orchestration resources and release them on shutdown."""
    settings = get_settings()
    ensure_jwt_secret(settings)
    validate_production_settings(settings)
    redis_client = Redis.from_url(settings.redis_url, decode_responses=True)
    cache = RedisCache(redis_client)
    llm_router = None
    tool_registry = None
    event_bus: PersistentEventBus | None = None
    try:
        async with engine.connect() as connection:
            await connection.execute(text("SELECT 1"))
        await redis_client.ping()
        llm_router = build_llm_router(settings)
        tool_registry = build_default_tool_registry(settings, cache=cache)
        app.state.redis = redis_client
        app.state.cache = cache
        app.state.llm_router = llm_router
        app.state.tool_registry = tool_registry
        app.state.agent_registry = build_default_agent_registry(
            settings, llm_router, tool_registry
        )
        if settings.use_fake_providers:
            required_agents = {
                "destination",
                "transport",
                "accommodation",
                "weather",
                "activity",
                "local_intelligence",
                "budget",
                "itinerary",
                "validation",
            }
            missing_agents = sorted(
                required_agents - set(app.state.agent_registry.names())
            )
            if missing_agents:
                raise RuntimeError(
                    "Fake-provider planning registry is missing: "
                    + ", ".join(missing_agents)
                )
        app.state.event_bus = PersistentEventBus(SessionFactory)
        app.state.background_tasks = {}
        app.state.websocket_connections = {}
        async with postgres_checkpointer(settings.db_url) as checkpointer:
            app.state.checkpointer = checkpointer
            app.state.planning_service = PlanningService(
                SessionFactory,
                llm_router,
                tool_registry,
                app.state.agent_registry,
                checkpointer,
                event_bus=app.state.event_bus,
                settings=settings,
            )
            app.state.replanning_service = ReplanningService(
                SessionFactory,
                app.state.event_bus,
                app.state.planning_service,
            )
            app.state.memory_service = MemoryService(SessionFactory, llm_router)
            resumable = (
                await app.state.planning_service.mark_interrupted_runs_resumable()
            )
            if resumable:
                logger.warning(
                    "interrupted_planning_runs_marked_resumable",
                    run_count=resumable,
                )
            logger.info("infrastructure_connected")
            yield
    finally:
        try:
            await drain_background_tasks(
                getattr(app.state, "background_tasks", {}),
                event_bus,
            )
        finally:
            try:
                if tool_registry is not None:
                    await tool_registry.aclose()
            finally:
                try:
                    if llm_router is not None:
                        await llm_router.aclose()
                finally:
                    try:
                        await close_cache(cache)
                    finally:
                        await engine.dispose()
                        logger.info("infrastructure_disconnected")


def create_app() -> FastAPI:
    """Create and configure the TravelMind API application."""
    configure_logging()
    settings = get_settings()
    application = FastAPI(
        title="TravelMind API",
        version=VERSION,
        lifespan=lifespan,
        docs_url="/docs" if settings.docs_enabled else None,
        redoc_url="/redoc" if settings.docs_enabled else None,
    )
    application.state.request_metrics = RequestMetrics()
    application.include_router(auth_router, prefix="/api/v1")
    application.include_router(api_router)
    application.include_router(websocket_router)
    application.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origin_list,
        allow_credentials="*" not in settings.cors_origin_list,
        allow_methods=["*"],
        allow_headers=["*"],
    )
    register_exception_handlers(application)

    @application.middleware("http")
    async def request_context_middleware(
        request: Request,
        call_next: RequestResponseEndpoint,
    ) -> Response:
        """Attach request and trace identifiers to logs and response headers."""
        request_id = request.headers.get("x-request-id") or str(uuid4())
        trace_id = request.headers.get("x-trace-id") or request_id
        bind_contextvars(request_id=request_id, trace_id=trace_id)
        request.state.request_id = request_id
        started = time.perf_counter()
        try:
            content_length = request.headers.get("content-length")
            if (
                content_length is not None
                and int(content_length) > settings.request_body_max_bytes
            ):
                return JSONResponse(
                    status_code=413,
                    content={
                        "error": {
                            "code": "request_too_large",
                            "message": "Request body is too large",
                            "request_id": request_id,
                        }
                    },
                )
            chunks = bytearray()
            async for chunk in request.stream():
                chunks.extend(chunk)
                if len(chunks) > settings.request_body_max_bytes:
                    return JSONResponse(
                        status_code=413,
                        content={
                            "error": {
                                "code": "request_too_large",
                                "message": "Request body is too large",
                                "request_id": request_id,
                            }
                        },
                    )
            body = bytes(chunks)
            request._body = body
            response = await call_next(request)
            response.headers["X-Request-ID"] = request_id
            response.headers["X-Trace-ID"] = trace_id
            response.headers["X-Content-Type-Options"] = "nosniff"
            response.headers["X-Frame-Options"] = "DENY"
            response.headers["Referrer-Policy"] = "no-referrer"
            if settings.environment.casefold() == "production":
                response.headers["Strict-Transport-Security"] = (
                    "max-age=63072000; includeSubDomains"
                )
            route = request.scope.get("route")
            path = getattr(route, "path", request.url.path)
            application.state.request_metrics.observe(
                request.method,
                str(path),
                response.status_code,
                time.perf_counter() - started,
            )
            return response
        finally:
            clear_contextvars()

    @application.get("/health", tags=["system"])
    async def health(request: Request) -> JSONResponse:
        """Report PostgreSQL and Redis availability."""
        components: dict[str, str] = {"database": "healthy", "redis": "healthy"}
        try:
            await check_database()
        except SQLAlchemyError:
            components["database"] = "unhealthy"
            logger.warning("database_health_check_failed")
        try:
            await check_redis(request)
        except RedisError:
            components["redis"] = "unhealthy"
            logger.warning("redis_health_check_failed")

        healthy = all(status == "healthy" for status in components.values())
        return JSONResponse(
            status_code=200 if healthy else 503,
            content={
                "status": "healthy" if healthy else "unhealthy",
                "components": components,
            },
        )

    @application.get("/ready", tags=["system"])
    async def readiness(request: Request) -> JSONResponse:
        """Report readiness only when services and database migrations are ready."""
        components: dict[str, str] = {
            "database": "healthy",
            "redis": "healthy",
            "migrations": "healthy",
        }
        try:
            await check_database()
        except SQLAlchemyError:
            components["database"] = "unhealthy"
        try:
            await check_redis(request)
        except RedisError:
            components["redis"] = "unhealthy"
        try:
            await check_migrations()
        except (SQLAlchemyError, RuntimeError):
            components["migrations"] = "unhealthy"
        healthy = all(status == "healthy" for status in components.values())
        return JSONResponse(
            status_code=200 if healthy else 503,
            content={
                "status": "ready" if healthy else "not_ready",
                "components": components,
            },
        )

    @application.get("/metrics", tags=["system"], include_in_schema=False)
    async def metrics(request: Request) -> Response:
        """Expose Prometheus metrics only to local monitoring clients."""
        client_host = request.client.host if request.client else ""
        try:
            is_local = ipaddress.ip_address(client_host).is_loopback
        except ValueError:
            is_local = False
        if not is_local:
            raise HTTPException(status_code=404, detail="Not found")
        background_tasks = getattr(application.state, "background_tasks", {})
        websocket_connections = getattr(
            application.state,
            "websocket_connections",
            {},
        )
        llm_router = getattr(application.state, "llm_router", None)
        for provider, breaker in getattr(llm_router, "breakers", {}).items():
            state_name = breaker.state.value
            for name in ("closed", "open", "half_open"):
                runtime_metrics.set_gauge(
                    "travelmind_circuit_breaker_state",
                    float(state_name == name),
                    provider=provider,
                    state=name,
                )
        tool_registry = getattr(application.state, "tool_registry", None)
        if tool_registry is not None:
            for tool_name in tool_registry.names():
                tool = tool_registry.get(tool_name)
                state_name = tool.breaker.state.value
                for name in ("closed", "open", "half_open"):
                    runtime_metrics.set_gauge(
                        "travelmind_circuit_breaker_state",
                        float(state_name == name),
                        provider=tool.provider,
                        state=name,
                    )
        return Response(
            content=(
                application.state.request_metrics.render(
                    {
                        "travelmind_active_runs": sum(
                            not task.done() for task in background_tasks.values()
                        ),
                        "travelmind_websocket_connections": sum(
                            websocket_connections.values()
                        ),
                    }
                )
                + runtime_metrics.render()
            ),
            media_type="text/plain; version=0.0.4; charset=utf-8",
        )

    @application.get("/version", tags=["system"])
    async def version() -> dict[str, str]:
        """Return service identity and runtime environment."""
        return {
            "name": "TravelMind API",
            "version": VERSION,
            "environment": settings.environment,
        }

    @application.exception_handler(HTTPException)
    async def http_error(request: Request, exc: HTTPException) -> JSONResponse:
        """Return the consistent public error envelope."""
        message = exc.detail if isinstance(exc.detail, str) else "Request failed"
        response = JSONResponse(
            status_code=exc.status_code,
            content={
                "error": {
                    "code": "http_error",
                    "message": message,
                    "request_id": getattr(request.state, "request_id", None),
                }
            },
            headers=exc.headers,
        )
        return response

    @application.exception_handler(RequestValidationError)
    async def validation_error(
        request: Request,
        exc: RequestValidationError,
    ) -> JSONResponse:
        """Return validation failures without exposing internals."""
        return JSONResponse(
            status_code=422,
            content={
                "error": {
                    "code": "validation_error",
                    "message": "Request validation failed",
                    "request_id": getattr(request.state, "request_id", None),
                }
            },
        )

    return application


app = create_app()
