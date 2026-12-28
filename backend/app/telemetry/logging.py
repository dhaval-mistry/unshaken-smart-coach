"""Emit structured, allowlisted application events without user data."""

from uuid import UUID

from .setup import LOGGER

EVENTS = {
    "operation.started",
    "operation.completed",
    "operation.failed",
    "http.request.completed",
    "database_readiness.state_changed",
}
OPERATIONS = {"database", "lookup", "request", "script", "demo", "exercise.search", "exercise.create", "exercise.select", "provider.search", "provider.resolve"}
OPERATIONS.update({'workout.template.save', 'workout.template.list', 'workout.template.detail', 'workout.template.delete'})
OPERATIONS.update({'exercise.browse', 'exercise.read'})
OPERATIONS.add('profile.update')
OPERATIONS.update({'workout.database', 'workout.start', 'workout.active',
                   'workout.exercise.add', 'workout.sets.add', 'workout.set.complete',
                   'workout.exercise.remove', 'workout.set.remove',
                   'workout.finish', 'workout.cancel'})
OPERATIONS.update({'workout.history.list', 'workout.history.detail', 'workout.performance.list'})
OUTCOMES = {"started", "success", "error", "not_requested", "available", "unavailable"}
EXERCISE_ROUTES = {"/api/v1/exercises", "/api/v1/exercises/search", "/api/v1/provider-exercises"}
EXERCISE_ROUTES |= {'/api/v1/workout-templates', '/api/v1/workout-templates/{template_id}'}
EXERCISE_ROUTES |= {
    '/api/v1/workout-sessions', '/api/v1/workout-sessions/active',
    '/api/v1/workout-sessions/{session_id}/exercises',
    '/api/v1/workout-sessions/{session_id}/exercises/{entry_id}',
    '/api/v1/workout-sessions/{session_id}/sets/{set_id}',
    '/api/v1/workout-sessions/{session_id}/exercises/{entry_id}/sets',
    '/api/v1/workout-sessions/{session_id}/sets/{set_id}/complete',
    '/api/v1/workout-sessions/{session_id}/finish', '/api/v1/workout-sessions/{session_id}/cancel',
}
EXERCISE_ROUTES |= {'/api/v1/workout-history', '/api/v1/workout-history/{session_id}',
                    '/api/v1/exercises/{exercise_id}',
                    '/api/v1/exercises/{original_exercise_id}/performances'}
AUTH_ROUTES = {
    f"/api/v1/auth/{provider}/{action}"
    for provider in ("google", "apple")
    for action in ("start", "callback")
} | {
    "/api/v1/auth/session", "/api/v1/auth/onboarding", "/api/v1/auth/logout", "/api/v1/profile",
    "/api/v1/auth/identities/google/link", "/api/v1/auth/identities/apple/link",
    "/api/v1/auth/apple/notifications",
}
HTTP_ROUTES = {
    "/health/live",
    "/health/ready",
    "/api/v1/exercise-categories",
    "/api/v1/body-parts",
}
HTTP_ROUTES |= AUTH_ROUTES
HTTP_ROUTES |= EXERCISE_ROUTES
HTTP_METHODS = {"GET", "HEAD", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"}
FAILURE_CATEGORIES = {
    "authentication_required", "authentication_failed", "authentication_unavailable", "forbidden", "rate_limited",
    "none",
    "invalid_request",
    "not_found",
    "method_not_allowed",
    "database_unavailable",
    "reference_data_unavailable",
    "internal_error",
    "conflict", "provider_unavailable", "provider_retention_not_permitted",
    "http_error",
    "other",
}
READINESS_STATES = {
    "ready",
    "database_unavailable",
    "reference_data_unavailable",
    "internal_error",
}


def safe_labels(operation: str, outcome: str) -> dict[str, str]:
    """Map unknown values to bounded labels rather than exporting user input."""
    return {"operation": operation if operation in OPERATIONS else "other",
            "outcome": outcome if outcome in OUTCOMES else "other"}


def safe_http_attributes(
    route: str,
    method: str,
    status_code: int,
    failure_category: str,
) -> dict[str, str | int]:
    """Return bounded dimensions for one canonical foundation API route."""
    status = status_code if type(status_code) is int and 100 <= status_code <= 599 else 0
    return {
        "http.route": route if route in HTTP_ROUTES else "other",
        "http.request.method": method if method in HTTP_METHODS else "OTHER",
        "http.response.status_code": status,
        "failure.category": (
            failure_category if failure_category in FAILURE_CATEGORIES else "other"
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
        LOGGER.info(event, extra=safe_labels(operation, outcome))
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
    """Emit one safe lookup request event correlated with its active span."""
    attributes = safe_http_attributes(route, method, status_code, failure_category)
    correlation_id = safe_request_id(request_id)
    if attributes["http.route"] not in {
        "/api/v1/exercise-categories",
        "/api/v1/body-parts",
    } | AUTH_ROUTES | EXERCISE_ROUTES:
        return
    if not isinstance(duration_seconds, (int, float)) or duration_seconds < 0:
        return
    try:
        LOGGER.info(
            "http.request.completed",
            extra={
                **attributes,
                "operation": ("authentication" if route in AUTH_ROUTES else
                              "exercise" if route in EXERCISE_ROUTES else "lookup"),
                "outcome": "success" if status_code < 400 and failure_category == "none" else "error",
                "duration_seconds": float(duration_seconds),
                **({"request_id": correlation_id} if correlation_id else {}),
            },
        )
    except Exception:
        pass  # Logging must never change the lookup result.


def log_readiness_transition(state: str, request_id: str) -> None:
    """Log only a known readiness transition, with no request or database data."""
    if state not in READINESS_STATES:
        return
    correlation_id = safe_request_id(request_id)
    try:
        LOGGER.info(
            "database_readiness.state_changed",
            extra={
                "readiness_state": state,
                **({"request_id": correlation_id} if correlation_id else {}),
            },
        )
    except Exception:
        pass
