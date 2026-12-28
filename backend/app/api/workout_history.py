"""Authenticated read-only workout history and previous performances."""

from datetime import datetime
from decimal import Decimal
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Query, Request
from pydantic import BaseModel

from app.api.authentication import _opaque_cookie
from app.api.errors import error_response
from app.api.exercises import _profile
from app.api.lookups import _get_database_resources
from app.api.workout_sessions import ActiveExercise, ActiveWorkout, READ_ERROR_RESPONSES, instrument_workout
from app.auth.sessions import SESSION_COOKIE
from app.telemetry import operation_span

router = APIRouter(tags=['workout history'])


class BestSet(BaseModel):
    """The heaviest set, or without weight the most reps or the longest time."""
    actual_reps: int | None
    actual_duration_seconds: int | None
    actual_distance_meters: Decimal | None
    actual_weight: Decimal | None
    weight_unit: Literal['kg', 'lb'] | None


class DoneExercise(BaseModel):
    """An exercise with at least one set done."""
    name_snapshot: str
    set_count: int
    best_set: BestSet


class TotalWeight(BaseModel):
    """Weight times reps for all sets logged in one unit."""
    weight: Decimal
    unit: Literal['kg', 'lb']


class HistorySummary(BaseModel):
    """Captured summary of a retained workout."""
    id: UUID
    name_snapshot: str
    status: Literal['completed', 'cancelled']
    started_at: datetime
    finished_at: datetime
    source_template_id: UUID | None
    source_template_version: int | None
    exercises: list[DoneExercise]
    total_weight: list[TotalWeight]


class HistoryPage(BaseModel):
    """A bounded page of retained workouts."""
    items: list[HistorySummary]
    next_cursor: str | None


class HistoryDetail(ActiveWorkout):
    """A retained workout with its exercises and sets."""
    status: Literal['completed', 'cancelled']
    user_id: UUID | None = None
    exercises: list[ActiveExercise]
    total_weight: list[TotalWeight]


class Performance(BaseModel):
    """A completed set occurrence from a retained workout."""
    id: UUID
    set_number: int
    completed_at: datetime
    actual_reps: int | None
    actual_duration_seconds: int | None
    actual_distance_meters: Decimal | None
    actual_weight: Decimal | None
    weight_unit: Literal['kg', 'lb'] | None
    rest_started_at: datetime | None
    rest_ended_at: datetime | None
    exercise_id: UUID
    measurement_kind_snapshot: Literal['reps', 'duration', 'duration_distance']
    position: int
    session_id: UUID
    started_at: datetime
    finished_at: datetime
    session_status: Literal['completed', 'cancelled']


class PerformancePage(BaseModel):
    """A bounded page of completed performance occurrences."""
    items: list[Performance]
    next_cursor: str | None


async def _read(request, callback):
    """Resolve the session and its history in a bounded database transaction."""
    from app.db.readiness import DatabaseWorkUnavailable
    token = _opaque_cookie(request, SESSION_COOKIE)
    try:
        def read(connection):
            """Derive ownership from the authenticated session on this connection."""
            with operation_span('workout.database'):
                user = _profile(connection, token)
                return callback(connection, user['id'])
        return await _get_database_resources(request.app).execute(read, write=True)
    except DatabaseWorkUnavailable:
        return error_response(request, 503, 'database_unavailable', 'The database is temporarily unavailable.')
    except ValueError:
        return error_response(request, 422, 'invalid_request', 'The request contains unsupported input.')


@router.get('/api/v1/workout-history', responses={**READ_ERROR_RESPONSES, 200: {'model': HistoryPage}})
@instrument_workout('workout.history.list')
async def list_history(request: Request, limit: int = Query(default=20, ge=1, le=100),
                       cursor: str | None = Query(default=None, max_length=256)):
    """List the caller's completed and saved-partial workouts."""
    from app.db.workout_history import list_history as query_history
    return await _read(request, lambda c, user: query_history(c, user, limit, cursor))


@router.get('/api/v1/workout-history/{session_id}', responses={**READ_ERROR_RESPONSES, 200: {'model': HistoryDetail}})
@instrument_workout('workout.history.detail')
async def get_history(request: Request, session_id: UUID):
    """Return one owned terminal workout with captured exercises and sets."""
    from app.db.workout_history import history_detail
    result = await _read(request, lambda c, user: history_detail(c, user, session_id))
    if result is None:
        return error_response(request, 404, 'not_found', 'The requested resource was not found.')
    return result


@router.get('/api/v1/exercises/{original_exercise_id}/performances',
            responses={**READ_ERROR_RESPONSES, 200: {'model': PerformancePage}})
@instrument_workout('workout.performance.list')
async def performances(request: Request, original_exercise_id: UUID,
                       limit: int = Query(default=20, ge=1, le=100),
                       cursor: str | None = Query(default=None, max_length=256)):
    """Read completed occurrences by original exercise identity."""
    from app.db.workout_history import previous_performance
    return await _read(request, lambda c, user: previous_performance(c, user, original_exercise_id, limit, cursor))
