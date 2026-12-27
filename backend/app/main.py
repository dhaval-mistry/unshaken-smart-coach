"""FastAPI application entry point for the UNShaken backend."""

from contextlib import asynccontextmanager
import os
import asyncio

from fastapi import FastAPI

from app.api.authentication import profile_router, router as authentication_router
from app.auth.runtime import authentication_runtime
from app.api.errors import register_error_handlers
from app.api.health import router as health_router, shutdown_database_readiness
from app.api.lookups import router as lookups_router
from app.api.exercises import router as exercises_router
from app.api.exercises import provider_router
from app.api.workout_templates import router as workout_templates_router
from app.api.workout_sessions import router as workout_sessions_router
from app.api.middleware import request_context
from app.telemetry import initialize, shutdown

API_DESCRIPTION = """
Every response carries a server-generated `X-Request-ID` (UUID) and
`Cache-Control: no-store`. Errors use one JSON envelope:
`{"error": {"code": "...", "message": "...", "request_id": "..."}}`, where
`request_id` matches the `X-Request-ID` header.

Application-wide routing errors, which no single operation lists:

- Unknown paths return `404` with code `not_found`. Paths are matched exactly;
  a trailing slash such as `/health/live/` is an unknown path, not a redirect.
- Unsupported methods return `405` with code `method_not_allowed` and an
  `Allow` header listing the supported methods (for `/health/live`: `GET`).
"""


@asynccontextmanager
async def lifespan(_app: FastAPI):
    """Own shared database and telemetry resources for this server process.

    Telemetry is started once here, not at import time or per request, so a
    process never installs duplicate exporters. The shared helpers decide
    failure behavior: `initialize()` returns False instead of raising when
    telemetry is disabled or exporter setup fails, and exports then fail in
    background workers without changing HTTP responses. `shutdown()` waits at
    most a few seconds to flush and reports, rather than raises, a failed
    flush. `finally` makes shutdown run even if serving stops with an error.
    """
    _app.state.database_readiness = None
    _app.state.discard_database = None
    _app.state.template_delete_database = None
    recovery_task = None
    initialize(service="unshaken-backend")
    try:
        async with authentication_runtime(_app):
            if os.environ.get('DATABASE_DISCARD_URL'):
                from app.db.discard import discard_resource
                _app.state.discard_database = discard_resource()
            if os.environ.get('DATABASE_TEMPLATE_DELETE_URL'):
                from app.db.discard import template_delete_resource
                _app.state.template_delete_database = template_delete_resource()
            if _app.state.authentication is not None:
                from app.api.lookups import _get_database_resources
                from app.db.workout_recovery import periodic_recovery
                recovery_task = asyncio.create_task(periodic_recovery(_get_database_resources(_app)))
            yield
    finally:
        if recovery_task is not None:
            recovery_task.cancel()
            try:
                await recovery_task
            except asyncio.CancelledError:
                pass
        if _app.state.discard_database is not None:
            _app.state.discard_database.shutdown()
            _app.state.discard_database = None
        if _app.state.template_delete_database is not None:
            _app.state.template_delete_database.shutdown()
            _app.state.template_delete_database = None
        shutdown_database_readiness(_app)
        shutdown()


app = FastAPI(
    title="UNShaken Smart Coach API",
    description=API_DESCRIPTION,
    lifespan=lifespan,
    # FastAPI's native telemetry would add parallel exporters/spans, include
    # raw URL queries, and trace every health poll. Foundation APIs use the
    # shared app.telemetry package instead.
    telemetry={
        "tracing": False,
        "metrics": False,
        "logs": False,
        "operation_spans": False,
        "auto_configure": False,
    },
    # Without this, Starlette answers /health/live/ with an empty 307 redirect
    # that is not JSON. Disabling it sends slash variants to the shared JSON
    # 404 handler, keeping /health/live as the single canonical path.
    redirect_slashes=False,
)

# Registered once for the whole app, so routing errors (404/405) get the same
# request ID and no-cache headers as route responses.
app.middleware("http")(request_context)
register_error_handlers(app)
app.include_router(health_router)
app.include_router(lookups_router)

app.include_router(authentication_router)
app.include_router(profile_router)
app.include_router(exercises_router)
app.include_router(provider_router)
app.include_router(workout_templates_router)
app.include_router(workout_sessions_router)

from app.api.workout_history import router as workout_history_router
app.include_router(workout_history_router)
