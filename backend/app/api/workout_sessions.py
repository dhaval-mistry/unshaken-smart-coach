"""Authenticated workout session entry points."""

import logging
import time
from datetime import datetime
from decimal import Decimal
from functools import wraps
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, HTTPException, Request, Response
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator
from sqlalchemy.exc import DBAPIError

from app.api.authentication import _csrf, _opaque_cookie, _runtime
from app.api.errors import ErrorResponse, error_response
from app.api.exercises import _profile
from app.api.lookups import _get_database_resources
from app.auth.sessions import SESSION_COOKIE
from app.api.workout_templates import Plan
from app.telemetry import operation_span, record_operation

router = APIRouter(prefix='/api/v1/workout-sessions', tags=['workouts'])
_LOG = logging.getLogger('app.workout.sessions')
ERROR_RESPONSES = {
    401: {'model': ErrorResponse, 'description': 'Authentication is required.'},
    403: {'model': ErrorResponse, 'description': 'Origin or CSRF validation failed.'},
    404: {'model': ErrorResponse, 'description': 'The workout or referenced resource is unavailable.'},
    409: {'model': ErrorResponse, 'description': 'The workout state conflicts with this request.'},
    422: {'model': ErrorResponse, 'description': 'The request is invalid or confirmation is required.'},
    500: {'model': ErrorResponse, 'description': 'Unexpected internal failure.'},
    503: {'model': ErrorResponse, 'description': 'The database or Discard capability is unavailable.'},
}
READ_ERROR_RESPONSES = {
    401: ERROR_RESPONSES[401],
    404: ERROR_RESPONSES[404],
    500: ERROR_RESPONSES[500],
    503: ERROR_RESPONSES[503],
}


class StartWorkout(BaseModel):
    """Select exactly one template or ad-hoc start mode."""
    model_config = ConfigDict(extra='forbid')
    template_id: UUID | None = None
    name: str | None = Field(default=None, min_length=1, max_length=150)

    @field_validator('name', mode='before')
    @classmethod
    def trim_name(cls, value):
        """Use the same whitespace convention as stored session names."""
        return value.strip() if isinstance(value, str) else value

    @model_validator(mode='after')
    def exactly_one_mode(self):
        """Reject ambiguous or missing workout source."""
        if (self.template_id is None) == (self.name is None):
            raise ValueError('One workout start mode is required')
        return self


class AppendExercise(BaseModel):
    """A catalog exercise and number of initially empty sets."""
    model_config = ConfigDict(extra='forbid')
    exercise_id: UUID
    position: int = Field(gt=0)
    set_count: int = Field(ge=1, le=100)


class AppendSets(BaseModel):
    """A retry-safe batch of extra sets."""
    model_config = ConfigDict(extra='forbid')
    client_operation_id: UUID
    set_count: int = Field(ge=1, le=100)


class Actuals(BaseModel):
    """Explicit actual performance with optional weight and unit."""
    model_config = ConfigDict(extra='forbid')
    actual_reps: int | None = Field(default=None, gt=0)
    actual_duration_seconds: int | None = Field(default=None, gt=0)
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
    expected_version: int | None = Field(default=None, gt=0)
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
    template_update: Literal['not_applicable', 'pending', 'declined', 'applied', 'conflict']


class ActiveSet(BaseModel):
    """A captured target, actual performance, and rest event."""
    id: UUID
    session_exercise_id: UUID
    source_template_set_id: UUID | None
    source_template_set_id_snapshot: UUID | None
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
    was_in_starting_plan: bool
    rest_started_at: datetime | None
    rest_ended_at: datetime | None
    created_at: datetime
    updated_at: datetime


class ActiveExercise(BaseModel):
    """A captured exercise and its current ordered sets."""
    id: UUID
    session_id: UUID
    exercise_id: UUID | None
    exercise_id_snapshot: UUID
    exercise_source_type_snapshot: Literal['provider', 'custom']
    source_template_exercise_id: UUID | None
    source_template_exercise_id_snapshot: UUID | None
    position: int
    name_snapshot: str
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
    source_template_id_snapshot: UUID | None
    source_template_type_snapshot: Literal['sample', 'personal'] | None
    source_template_version: int | None
    status: Literal['in_progress']
    name_snapshot: str
    starting_plan_snapshot: dict | None
    started_at: datetime
    finished_at: datetime | None
    notes: str | None
    template_updated_at: datetime | None
    template_update_requested: bool | None
    template_update_status: Literal['not_applicable', 'pending', 'declined', 'applied', 'conflict']
    applied_template_id: UUID | None
    applied_template_id_snapshot: UUID | None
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
                return start_workout(connection, user['id'], values.template_id, values.name)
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
    """Append an exercise to the caller's ad-hoc workout."""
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


@router.post('/{session_id}/cancel', responses={**ERROR_RESPONSES, 200: {'model': SavedPartial | DiscardedWorkout}})
@instrument_workout('workout.cancel')
async def cancel(request: Request, session_id: UUID, values: CancelWorkout):
    """Save partial work or invoke the isolated approved discard capability."""
    from app.db.workout_sessions import save_partial, verify_active_owner
    if values.action == 'save':
        return await _write(request, lambda c, user: save_partial(c, user, session_id))
    if not values.confirm_discard_completed_work:
        return error_response(request, 422, 'confirmation_required', 'Explicit confirmation is required.')
    owner = await _write(request, lambda c, user: verify_active_owner(c, user, session_id))
    if not isinstance(owner, UUID):
        return owner
    from app.db.readiness import DatabaseWorkUnavailable
    resources = getattr(request.app.state, 'discard_database', None)
    if resources is None:
        return error_response(request, 503, 'discard_unavailable', 'Discard is temporarily unavailable.')
    try:
        def discard(connection):
            """The function independently rechecks the owner and active state."""
            with operation_span('workout.database'):
                connection.exec_driver_sql('SELECT public.usc_discard_active_session(%s,%s,%s)',
                                           (session_id, owner, True))
        await resources.execute(discard, write=True)
        return {'id': session_id, 'status': 'discarded'}
    except DatabaseWorkUnavailable:
        return error_response(request, 503, 'discard_unavailable', 'Discard is temporarily unavailable.')
    except DBAPIError as exc:
        sqlstate = getattr(getattr(exc, 'orig', None), 'sqlstate', None)
        if sqlstate == '23514':
            return error_response(request, 409, 'workout_conflict', 'The workout has changed.')
        raise


@router.post('/{session_id}/finish', responses={**ERROR_RESPONSES, 200: {'model': SavedPartial | FinishedWorkout}})
@instrument_workout('workout.finish')
async def finish(request: Request, session_id: UUID, values: FinishWorkout):
    """Commit history before attempting the optional target-plan update."""
    from app.db.workout_sessions import finish_workout, recover_template_update
    result = await _write(request, lambda c, user: finish_workout(c, user, session_id, values))
    if isinstance(result, dict) and result.get('template_update') == 'pending':
        try:
            recovered = await _write(request, lambda c, user: recover_template_update(c, session_id, user))
        except DBAPIError:
            _LOG.warning('workout_template_update_recovery_deferred')
            return result
        if isinstance(recovered, Response) and recovered.status_code >= 500:
            _LOG.warning('workout_template_update_recovery_deferred')
            return result
        if isinstance(recovered, dict):
            return recovered
    return result
