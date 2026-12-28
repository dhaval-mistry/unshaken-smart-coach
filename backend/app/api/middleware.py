"""Shared HTTP behavior applied to every response."""

from uuid import uuid4

from fastapi import Request

from app.telemetry import SETTINGS, track_request

REQUEST_ID_HEADER = "X-Request-ID"


async def request_context(request: Request, call_next):
    """Give every request a server-generated ID and disable client caching.

    The ID exists only to correlate one request across responses and logs,
    for example when a user reports an error. It is never authorization or
    identity, so any `X-Request-ID` the caller sends is deliberately not read:
    a fresh UUID is always generated here.

    The ID is stored in `request.state` so error handlers can put the same
    value in the error body. If the route raises an unexpected exception,
    `track_request` does not return and the header lines below are skipped; the
    500 handler sets these headers itself (see `app.api.errors`).
    """
    request_id = str(uuid4())
    request.state.request_id = request_id
    response = await track_request(request, call_next, request_id=request_id, failure_category=_failure_category)
    response.headers[REQUEST_ID_HEADER] = request_id
    # Health results and lookup choices must be fresh, so nothing is cached.
    response.headers["Cache-Control"] = "no-store"
    return response


def _failure_category(request: Request, status_code: int) -> str:
    """Read only a known error category set by the shared response builder."""
    category = getattr(request.state, "telemetry_failure_category", None)
    if category in SETTINGS.failure_categories | {"internal_error"}:
        return category
    return "none" if status_code < 400 else "other"
