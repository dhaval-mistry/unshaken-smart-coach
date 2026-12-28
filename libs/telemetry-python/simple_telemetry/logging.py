"""Emit structured, allowlisted application events without user data."""

import logging
from uuid import UUID

from .settings import current

EVENTS = {
    "operation.started",
    "operation.completed",
    "operation.failed",
    "http.request.completed",
    "database_readiness.state_changed",
}
OUTCOMES = {"started", "success", "error", "not_requested", "available", "unavailable"}
HTTP_METHODS = {"GET", "HEAD", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"}
# Used by the library itself, so every program has them.
FAILURE_CATEGORIES = {"none", "internal_error", "other"}


def logger() -> logging.Logger:
    """Return the logger whose records are sent."""
    return logging.getLogger(f"{current().name}.telemetry")


def safe_labels(operation: str, outcome: str) -> dict[str, str]:
    """Map unknown values to bounded labels rather than exporting user input."""
    return {"operation": operation if operation in current().operations else "other",
            "outcome": outcome if outcome in OUTCOMES else "other"}


def safe_http_attributes(
    route: str,
    method: str,
    status_code: int,
    failure_category: str,
) -> dict[str, str | int]:
    """Return bounded dimensions for one known API route."""
    status = status_code if type(status_code) is int and 100 <= status_code <= 599 else 0
    return {
        "http.route": route if route in current().routes else "other",
        "http.request.method": method if method in HTTP_METHODS else "OTHER",
        "http.response.status_code": status,
        "failure.category": (
            failure_category
            if failure_category in FAILURE_CATEGORIES | current().failure_categories else "other"
        ),
    }


def safe_request_id(request_id: str) -> str | None:
    """Accept only a server-generated UUID-shaped correlation identifier."""
    try:
        return str(UUID(request_id))
    except (AttributeError, TypeError, ValueError):
        return None


def log_event(event: str, *, operation: str = "other", outcome: str = "other") -> None:
    """Log a known event; unknown text and unsupported fields are not exported."""
    if event not in EVENTS:
        return
    try:
        logger().info(event, extra=safe_labels(operation, outcome))
    except Exception:
        pass  # A logging failure must not change the business operation.


def log_http_request(
    *,
    route: str,
    method: str,
    status_code: int,
    duration_seconds: float,
    failure_category: str,
    request_id: str,
) -> None:
    """Emit one safe request event correlated with its active span."""
    attributes = safe_http_attributes(route, method, status_code, failure_category)
    correlation_id = safe_request_id(request_id)
    group = current().routes.get(route)
    if group is None:
        return
    if not isinstance(duration_seconds, (int, float)) or duration_seconds < 0:
        return
    try:
        logger().info(
            "http.request.completed",
            extra={
                **attributes,
                "operation": group,
                "outcome": "success" if status_code < 400 and failure_category == "none" else "error",
                "duration_seconds": float(duration_seconds),
                **({"request_id": correlation_id} if correlation_id else {}),
            },
        )
    except Exception:
        pass  # Logging must never change the result.


def log_readiness_transition(state: str, request_id: str) -> None:
    """Log only a known readiness transition, with no request or database data."""
    if state not in current().readiness_states:
        return
    correlation_id = safe_request_id(request_id)
    try:
        logger().info(
            "database_readiness.state_changed",
            extra={
                "readiness_state": state,
                **({"request_id": correlation_id} if correlation_id else {}),
            },
        )
    except Exception:
        pass
