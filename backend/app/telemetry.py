"""This app's names for the shared logging library in `libs/telemetry-python`.

A new API address or action must be added here. Until then it is not followed,
or it shows as "other". Never add names, emails, workout values or body numbers.
"""

from pathlib import Path

from simple_telemetry import (
    Settings,
    configure,
    database_read_span,
    initialize,
    log_event,
    log_readiness_transition,
    mark_error,
    operation_span,
    record_operation,
    shutdown,
    track_request,
)

__all__ = [
    "SETTINGS",
    "database_read_span",
    "initialize",
    "log_event",
    "log_readiness_transition",
    "mark_error",
    "operation_span",
    "record_operation",
    "shutdown",
    "track_request",
]

HEALTH = ("/health/live", "/health/ready")
LOOKUPS = ("/api/v1/exercise-categories", "/api/v1/body-parts")
SIGN_IN = (
    "/api/v1/auth/google/start",
    "/api/v1/auth/google/callback",
    "/api/v1/auth/apple/start",
    "/api/v1/auth/apple/callback",
    "/api/v1/auth/session",
    "/api/v1/auth/onboarding",
    "/api/v1/auth/logout",
    "/api/v1/auth/identities/google/link",
    "/api/v1/auth/identities/apple/link",
    "/api/v1/auth/apple/notifications",
    "/api/v1/profile",
    "/api/v1/profile/delete-request",
    "/api/v1/people",
    "/api/v1/people/{person_id}/delete",
)
TRAINING = (
    "/api/v1/exercises",
    "/api/v1/exercises/search",
    "/api/v1/exercises/{exercise_id}",
    "/api/v1/exercises/{original_exercise_id}/performances",
    "/api/v1/provider-exercises",
    "/api/v1/workout-templates",
    "/api/v1/workout-templates/next",
    "/api/v1/workout-templates/order",
    "/api/v1/workout-templates/{template_id}",
    "/api/v1/workout-sessions",
    "/api/v1/workout-sessions/active",
    "/api/v1/workout-sessions/{session_id}/exercises",
    "/api/v1/workout-sessions/{session_id}/exercises/{entry_id}",
    "/api/v1/workout-sessions/{session_id}/exercises/{entry_id}/sets",
    "/api/v1/workout-sessions/{session_id}/sets/{set_id}",
    "/api/v1/workout-sessions/{session_id}/sets/{set_id}/complete",
    "/api/v1/workout-sessions/{session_id}/finish",
    "/api/v1/workout-sessions/{session_id}/cancel",
    "/api/v1/workout-history",
    "/api/v1/workout-history/{session_id}",
)
PROGRESS = (
    "/api/v1/progress",
    "/api/v1/progress/my-body",
    "/api/v1/progress/entries/{day}",
)

SETTINGS = Settings(
    name="unshaken",
    services=frozenset({"unshaken-backend", "unshaken-script", "unshaken-demo"}),
    operations=frozenset({
        "database", "lookup", "request", "script", "demo",
        "account.delete_request", "account.return",
        "exercise.browse", "exercise.create", "exercise.read", "exercise.search", "exercise.select",
        "people.delete", "people.list", "profile.update", "progress.body.save", "progress.database",
        "progress.entry.delete", "progress.entry.save", "progress.read", "provider.resolve", "provider.search",
        "workout.active", "workout.cancel", "workout.database", "workout.exercise.add",
        "workout.exercise.remove", "workout.finish", "workout.history.detail", "workout.history.list",
        "workout.performance.list", "workout.set.complete", "workout.set.remove", "workout.sets.add",
        "workout.start", "workout.template.delete", "workout.template.detail", "workout.template.list",
        "workout.template.next", "workout.template.order", "workout.template.save",
    }),
    routes={
        **dict.fromkeys(HEALTH),  # Counted only, because it is called all the time.
        **dict.fromkeys(LOOKUPS, "lookup"),
        **dict.fromkeys(SIGN_IN, "authentication"),
        **dict.fromkeys(TRAINING, "exercise"),
        **dict.fromkeys(PROGRESS, "progress"),
    },
    failure_categories=frozenset({
        "active_workout_exists", "authentication_failed", "authentication_required",
        "authentication_unavailable", "confirmation_required", "conflict", "database_unavailable",
        "forbidden", "http_error", "incomplete_template", "invalid_request", "method_not_allowed",
        "no_completed_sets", "not_found", "not_invited", "provider_retention_not_permitted", "provider_unavailable",
        "rate_limited", "reference_data_unavailable", "set_already_completed", "unfinished_sets",
        "version_conflict", "workout_already_finished", "workout_conflict",
    }),
    readiness_states=frozenset({
        "ready", "database_unavailable", "reference_data_unavailable", "internal_error",
    }),
    tables=frozenset({"exercise_categories", "body_parts"}),
    env_file=Path(__file__).resolve().parents[2] / ".env",
)
configure(SETTINGS)
