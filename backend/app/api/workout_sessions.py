"""Authenticated workout session entry points."""

import time
from datetime import datetime
from decimal import Decimal
from functools import wraps
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, HTTPException, Request, Response
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.api.authentication import _csrf, _opaque_cookie, _runtime
from app.api.errors import ErrorResponse, error_response
from app.api.exercises import _profile
from app.api.lookups import _get_database_resources
from app.auth.sessions import SESSION_COOKIE
from app.api.workout_templates import MAX_INTEGER, Plan
from app.telemetry import operation_span, record_operation

router = APIRouter(prefix='/api/v1/workout-sessions', tags=['workouts'])
ERROR_RESPONSES = {
    401: {'model': ErrorResponse, 'description': 'Authentication is required.'},
    403: {'model': ErrorResponse, 'description': 'Origin or CSRF validation failed.'},
    404: {'model': ErrorResponse, 'description': 'The workout or referenced resource is unavailable.'},
    409: {'model': ErrorResponse, 'description': 'The workout state conflicts with this request.'},
    422: {'model': ErrorResponse, 'description': 'The request is invalid or confirmation is required.'},
    500: {'model': ErrorResponse, 'description': 'Unexpected internal failure.'},
    503: {'model': ErrorResponse, 'description': 'The database is unavailable.'},
}
READ_ERROR_RESPONSES = {
    401: ERROR_RESPONSES[401],
    404: ERROR_RESPONSES[404],
    500: ERROR_RESPONSES[500],
    503: ERROR_RESPONSES[503],
}


class StartWorkout(BaseModel):
    """Start from a template, from a past workout, or empty with a name."""
    model_config = ConfigDict(extra='forbid')
    template_id: UUID | None = None
    past_workout_id: UUID | None = None
    name: str | None = Field(default=None, min_length=1, max_length=150)

    @field_validator('name', mode='before')
    @classmethod
    def trim_name(cls, value):
        """Use the same whitespace convention as stored session names."""
        return value.strip() if isinstance(value, str) else value

    @model_validator(mode='after')
    def exactly_one_mode(self):
        """Reject ambiguous or missing workout source."""
        if [self.template_id, self.past_workout_id, self.name].count(None) != 2:
            raise ValueError('One workout start mode is required')
        return self


class AppendExercise(BaseModel):
    """A catalog exercise and number of initially empty sets."""
    model_config = ConfigDict(extra='forbid')
    exercise_id: UUID
    position: int = Field(gt=0, le=MAX_INTEGER)
    set_count: int = Field(ge=1, le=100)


class AppendSets(BaseModel):
    """A retry-safe batch of extra sets."""
    model_config = ConfigDict(extra='forbid')
    client_operation_id: UUID
    set_count: int = Field(ge=1, le=100)


class Actuals(BaseModel):
    """Explicit actual performance with optional weight and unit."""
    model_config = ConfigDict(extra='forbid')
    actual_reps: int | None = Field(default=None, gt=0, le=MAX_INTEGER)
    actual_duration_seconds: int | None = Field(default=None, gt=0, le=MAX_INTEGER)
    actual_distance_meters: Decimal | None = Field(default=None, gt=0, max_digits=12, decimal_places=3)
    actual_weight: Decimal | None = Field(default=None, ge=0, max_digits=10, decimal_places=3)
    weight_unit: Literal['kg', 'lb'] | None = None


class CancelWorkout(BaseModel):
    """Choose retained partial work or explicitly confirmed discard."""
    model_config = ConfigDict(extra='forbid')
    action: Literal['save', 'discard']
    confirm_discard_completed_work: bool = False


class FinishWorkout(BaseModel):
    """Choose full or partial finish and an optional explicit target plan."""
    model_config = ConfigDict(extra='forbid')
    mode: Literal['complete', 'save_partial'] = 'complete'
    update_template: bool = False
    expected_version: int | None = Field(default=None, gt=0, le=MAX_INTEGER)
    target_plan: Plan | None = None


class SetReference(BaseModel):
    """Identify a newly captured set in its exercise order."""
    id: UUID
    set_number: int


class WorkoutStarted(BaseModel):
    """Identify the newly captured active workout."""
    id: UUID
    status: Literal['in_progress']


class ExerciseAdded(BaseModel):
    """Identify an appended exercise and its initial sets."""
    id: UUID
    position: int
    sets: list[SetReference]


class SetsAdded(BaseModel):
    """Return the stable identities of the appended sets."""
    sets: list[SetReference]


class CompletedSet(Actuals):
    """Return committed actual values and the original rest event."""
    id: UUID
    status: Literal['completed']
    completed_at: datetime
    rest_started_at: datetime
    rest_seconds: int


class SavedPartial(BaseModel):
    """Describe retained partial history and its cancelled pending sets."""
    id: UUID
    status: Literal['cancelled']
    completed_sets: int
    cancelled_sets: int
    finished_at: datetime


class DiscardedWorkout(BaseModel):
    """Acknowledge a confirmed draft discard."""
    id: UUID
    status: Literal['discarded']


class FinishedWorkout(BaseModel):
    """Describe completed history and optional template update outcome."""
    id: UUID
    status: Literal['completed']
    template_update: Literal['not_applicable', 'declined', 'applied', 'conflict']


class ActiveSet(BaseModel):
    """A captured target, actual performance, and rest event."""
    id: UUID
    session_exercise_id: UUID
    set_number: int
    target_reps_snapshot: int | None
    target_duration_seconds_snapshot: int | None
    target_distance_meters_snapshot: float | None
    suggested_weight_snapshot: float | None
    suggested_weight_unit_snapshot: Literal['kg', 'lb'] | None
    actual_reps: int | None
    actual_duration_seconds: int | None
    actual_distance_meters: float | None
    actual_weight: float | None
    weight_unit: Literal['kg', 'lb'] | None
    status: Literal['pending', 'completed', 'skipped', 'cancelled']
    completed_at: datetime | None
    rest_seconds: int
    rest_started_at: datetime | None
    rest_ended_at: datetime | None
    created_at: datetime
    updated_at: datetime


class ActiveExercise(BaseModel):
    """A captured exercise and its current ordered sets."""
    id: UUID
    session_id: UUID
    exercise_id: UUID | None
    exercise_source_type_snapshot: Literal['provider', 'custom']
    position: int
    name_snapshot: str
    picture: str | None
    category_snapshot: str
    body_part_snapshot: str
    measurement_kind_snapshot: Literal['reps', 'duration', 'duration_distance']
    notes: str | None
    sets: list[ActiveSet]


class ActiveWorkout(BaseModel):
    """The active captured workout and current ordered progress."""
    id: UUID
    user_id: UUID
    source_template_id: UUID | None
    source_template_version: int | None
    status: Literal['in_progress']
    name_snapshot: str
    started_at: datetime
    finished_at: datetime | None
    notes: str | None
    template_update_status: Literal['not_applicable', 'declined', 'applied', 'conflict']
    created_at: datetime
    updated_at: datetime
    exercises: list[ActiveExercise]


def instrument_workout(operation):
    """Trace each bounded workout operation without recording input values."""
    def decorate(function):
        @wraps(function)
        async def wrapped(*args, **kwargs):
            started = time.monotonic()
            outcome = 'error'
            with operation_span(operation):
                try:
                    result = await function(*args, **kwargs)
                    if not isinstance(result, Response) or result.status_code < 400:
                        outcome = 'success'
                    return result
                finally:
                    record_operation(operation, outcome, time.monotonic() - started)
        return wrapped
    return decorate


async def _write(request, operation):
    """Run an owned session operation with the existing bounded transaction."""
    from app.db.readiness import DatabaseWorkUnavailable
    from app.db.workout_sessions import (
        NoCompletedSets, SetAlreadyCompleted, UnfinishedSets, WorkoutAlreadyFinished,
        WorkoutConflict, WorkoutNotFound,
    )
    from app.db.workout_templates import TemplateIncomplete, TemplateNotFound
    token = _opaque_cookie(request, SESSION_COOKIE)
    _csrf(request, token, _runtime(request).settings.origin)
    try:
        def write(connection):
            """Recheck session ownership in the database transaction."""
            with operation_span('workout.database'):
                user = _profile(connection, token)
                return operation(connection, user['id'])
        return await _get_database_resources(request.app).execute(write, write=True)
    except (WorkoutNotFound, TemplateNotFound):
        return error_response(request, 404, 'not_found', 'The requested resource was not found.')
    except TemplateIncomplete:
        return error_response(request, 422, 'incomplete_template', 'Complete the template before saving.')
    except NoCompletedSets:
        return error_response(request, 409, 'no_completed_sets', 'No sets have been completed.')
    except UnfinishedSets:
        return error_response(request, 409, 'unfinished_sets', 'The workout has unfinished sets.')
    except SetAlreadyCompleted:
        return error_response(request, 409, 'set_already_completed', 'The completed set cannot be changed.')
    except WorkoutAlreadyFinished:
        return error_response(request, 409, 'workout_already_finished', 'The workout is no longer active.')
    except WorkoutConflict:
        return error_response(request, 409, 'workout_conflict', 'The workout has changed.')
    except ValueError:
        return error_response(request, 422, 'invalid_request', 'The request contains unsupported input.')
    except DatabaseWorkUnavailable:
        return error_response(request, 503, 'database_unavailable', 'The database is temporarily unavailable.')


@router.get('/active', responses={**READ_ERROR_RESPONSES, 200: {'model': ActiveWorkout}})
@instrument_workout('workout.active')
async def get_active(request: Request):
    """Recover the caller's active workout without exposing another user's ID."""
    from app.db.readiness import DatabaseWorkUnavailable
    from app.db.workout_sessions import WorkoutNotFound, active_workout
    token = _opaque_cookie(request, SESSION_COOKIE)
    try:
        def read(connection):
            """Resolve the caller and read progress in the same bounded transaction."""
            with operation_span('workout.database'):
                user = _profile(connection, token)
                return active_workout(connection, user['id'])
        return await _get_database_resources(request.app).execute(read, write=True)
    except WorkoutNotFound:
        return error_response(request, 404, 'not_found', 'The requested resource was not found.')
    except DatabaseWorkUnavailable:
        return error_response(request, 503, 'database_unavailable', 'The database is temporarily unavailable.')


@router.post('', status_code=201, responses={**ERROR_RESPONSES, 201: {'model': WorkoutStarted}})
@instrument_workout('workout.start')
async def start(request: Request, values: StartWorkout):
    """Capture the verified user's initial workout plan atomically."""
    from app.db.readiness import DatabaseWorkUnavailable
    from app.db.workout_sessions import ActiveWorkoutExists, WorkoutConflict, WorkoutNotFound, start_workout
    token = _opaque_cookie(request, SESSION_COOKIE)
    _csrf(request, token, _runtime(request).settings.origin)
    try:
        def write(connection):
            """Derive ownership inside the transaction that captures the plan."""
            with operation_span('workout.database'):
                user = _profile(connection, token)
                return start_workout(connection, user['id'], values.template_id, values.name, values.past_workout_id)
        return await _get_database_resources(request.app).execute(write, write=True)
    except WorkoutNotFound:
        return error_response(request, 404, 'not_found', 'The requested resource was not found.')
    except ActiveWorkoutExists as exc:
        return error_response(request, 409, 'active_workout_exists',
                              f'A workout is already active. Resume {exc.session_id}.')
    except WorkoutConflict:
        return error_response(request, 409, 'workout_conflict', 'The workout has changed.')
    except DatabaseWorkUnavailable:
        return error_response(request, 503, 'database_unavailable', 'The database is temporarily unavailable.')
    except HTTPException:
        raise


@router.post('/{session_id}/exercises', status_code=201, responses={**ERROR_RESPONSES, 201: {'model': ExerciseAdded}})
@instrument_workout('workout.exercise.add')
async def add_exercise(request: Request, session_id: UUID, values: AppendExercise):
    """Append an exercise to the caller's active workout."""
    from app.db.workout_sessions import append_exercise
    return await _write(request, lambda c, user: append_exercise(
        c, user, session_id, values.exercise_id, values.position, values.set_count))


@router.post('/{session_id}/exercises/{entry_id}/sets', status_code=201, responses={**ERROR_RESPONSES, 201: {'model': SetsAdded}})
@instrument_workout('workout.sets.add')
async def add_sets(request: Request, session_id: UUID, entry_id: UUID, values: AppendSets):
    """Add a retry-safe batch of unplanned sets."""
    from app.db.workout_sessions import append_sets
    return await _write(request, lambda c, user: {'sets': append_sets(
        c, user, session_id, entry_id, values.client_operation_id, values.set_count)})


@router.post('/{session_id}/sets/{set_id}/complete', responses={**ERROR_RESPONSES, 200: {'model': CompletedSet}})
@instrument_workout('workout.set.complete')
async def complete(request: Request, session_id: UUID, set_id: UUID, values: Actuals):
    """Commit or reconcile a completed set without resetting its rest timer."""
    from app.db.workout_sessions import complete_owned_set
    return await _write(request, lambda c, user: complete_owned_set(c, user, session_id, set_id, values))


@router.delete('/{session_id}/exercises/{entry_id}', status_code=204, response_class=Response, responses=ERROR_RESPONSES)
@instrument_workout('workout.exercise.remove')
async def remove_exercise(request: Request, session_id: UUID, entry_id: UUID):
    """Remove an exercise the caller has not started from today's workout."""
    from app.db.workout_sessions import remove_undone
    failed = await _write(request, lambda c, user: remove_undone(c, user, session_id, entry_id=entry_id))
    return failed or Response(status_code=204)


@router.delete('/{session_id}/sets/{set_id}', status_code=204, response_class=Response, responses=ERROR_RESPONSES)
@instrument_workout('workout.set.remove')
async def remove_set(request: Request, session_id: UUID, set_id: UUID):
    """Remove a set the caller has not done; an exercise's last set removes the exercise."""
    from app.db.workout_sessions import remove_undone
    failed = await _write(request, lambda c, user: remove_undone(c, user, session_id, set_id=set_id))
    return failed or Response(status_code=204)


@router.post('/{session_id}/cancel', responses={**ERROR_RESPONSES, 200: {'model': SavedPartial | DiscardedWorkout}})
@instrument_workout('workout.cancel')
async def cancel(request: Request, session_id: UUID, values: CancelWorkout):
    """Save partial work, or delete the workout after explicit confirmation."""
    from app.db.workout_sessions import discard_workout, save_partial
    if values.action == 'save':
        return await _write(request, lambda c, user: save_partial(c, user, session_id))
    if not values.confirm_discard_completed_work:
        return error_response(request, 422, 'confirmation_required', 'Explicit confirmation is required.')
    return await _write(request, lambda c, user: discard_workout(c, user, session_id))


@router.post('/{session_id}/finish', responses={**ERROR_RESPONSES, 200: {'model': SavedPartial | FinishedWorkout}})
@instrument_workout('workout.finish')
async def finish(request: Request, session_id: UUID, values: FinishWorkout):
    """Save the finished workout and its optional template update together."""
    from app.db.workout_sessions import finish_workout
    return await _write(request, lambda c, user: finish_workout(c, user, session_id, values))
