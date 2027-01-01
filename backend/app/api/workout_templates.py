"""Authenticated template discovery, plan reads, and personal writes."""

import time
from datetime import datetime
from decimal import Decimal
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, HTTPException, Query, Request, Response
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator
from pydantic_core import PydanticCustomError

from app.api.authentication import _csrf, _opaque_cookie, _runtime
from app.api.errors import ErrorResponse, error_response
from app.api.exercises import _profile
from app.api.lookups import _get_database_resources
from app.auth.sessions import SESSION_COOKIE
from app.template_cursor import TEMPLATE_CURSOR_MAX_LENGTH, TEMPLATE_NAME_MAX_LENGTH
from app.telemetry import operation_span, record_operation

MAX_INTEGER = 2_147_483_647  # Largest value a PostgreSQL integer column holds.
router = APIRouter(prefix='/api/v1/workout-templates', tags=['workouts'])
ERROR_RESPONSES = {
    401: {'model': ErrorResponse, 'description': 'Authentication is required.'},
    403: {'model': ErrorResponse, 'description': 'Origin or CSRF validation failed.'},
    404: {'model': ErrorResponse, 'description': 'Template or exercise is unavailable.'},
    409: {'model': ErrorResponse, 'description': 'The template version is stale.'},
    422: {'model': ErrorResponse, 'description': 'Incomplete template or invalid request.'},
    500: {'model': ErrorResponse, 'description': 'Unexpected internal failure.'},
    503: {'model': ErrorResponse, 'description': 'Database is unavailable.'},
}
READ_ERROR_RESPONSES = {code: ERROR_RESPONSES[code] for code in (401, 404, 422, 500, 503)}


class Target(BaseModel):
    """One explicitly numbered target set."""
    model_config = ConfigDict(extra='forbid')
    set_number: int = Field(gt=0, le=MAX_INTEGER)
    target_reps: int | None = Field(default=None, gt=0, le=MAX_INTEGER)
    target_duration_seconds: int | None = Field(default=None, gt=0, le=MAX_INTEGER)
    target_distance_meters: Decimal | None = Field(default=None, gt=0, max_digits=12, decimal_places=3)
    suggested_weight: Decimal | None = Field(default=None, ge=0, max_digits=10, decimal_places=3)
    weight_unit: Literal['kg', 'lb'] | None = None
    rest_seconds: int = Field(default=120, strict=True, ge=0, le=600)


class TemplateEntry(BaseModel):
    """An ordered exercise with at least one target set."""
    model_config = ConfigDict(extra='forbid')
    exercise_id: UUID
    position: int = Field(gt=0, le=MAX_INTEGER)
    sets: list[Target] = Field(min_length=1, max_length=100)


class Plan(BaseModel):
    """A bounded complete personal workout plan."""
    model_config = ConfigDict(extra='forbid')
    name: str = Field(min_length=1, max_length=TEMPLATE_NAME_MAX_LENGTH)
    exercises: list[TemplateEntry] = Field(min_length=1, max_length=100)

    @model_validator(mode='before')
    @classmethod
    def require_complete_plan(cls, value):
        """Classify absent plan content separately from malformed input."""
        if not isinstance(value, dict):
            return value
        if set(value) - set(cls.model_fields):
            return value
        name = value.get('name')
        exercises = value.get('exercises')
        if name is None or (isinstance(name, str) and not name.strip()):
            raise PydanticCustomError('incomplete_template', 'Template name is required.')
        if exercises is None or exercises == []:
            raise PydanticCustomError('incomplete_template', 'At least one exercise is required.')
        if isinstance(exercises, list):
            for entry in exercises:
                if isinstance(entry, dict) and (entry.get('sets') is None or entry.get('sets') == []):
                    raise PydanticCustomError('incomplete_template', 'Each exercise requires at least one set.')
        return value

    @field_validator('name', mode='before')
    @classmethod
    def trim_name(cls, value):
        """Apply the database's name whitespace rule before validation."""
        return value.strip() if isinstance(value, str) else value


class Replacement(Plan):
    """A plan carrying the version observed by the editor."""
    expected_version: int = Field(gt=0, le=MAX_INTEGER)


class Order(BaseModel):
    """Every own template, from first to last."""
    model_config = ConfigDict(extra='forbid')
    template_ids: list[UUID] = Field(min_length=1, max_length=1000)


class TemplateResult(BaseModel):
    """Public acknowledgement after a complete template transaction commits."""
    id: UUID
    version: int = Field(gt=0)
    exercise_count: int = Field(gt=0)


class TemplateSummary(TemplateResult):
    """Visible template identity, type and current version."""

    name: str
    template_type: Literal['personal', 'sample']


class TemplatePage(BaseModel):
    """A keyset page of accessible saved templates."""

    items: list[TemplateSummary]
    next_cursor: str | None


class NextTemplate(BaseModel):
    """The own template to do next, and when it was last done. Empty without own templates."""

    template: TemplateSummary | None
    last_done_at: datetime | None


class TemplateTarget(Target):
    """Saved set values exposed on a template read."""

    # The storage contract permits older plans with any nonnegative duration.
    rest_seconds: int = Field(ge=0)


class TemplateDetailEntry(BaseModel):
    """Saved exercise identity and its current classification for the editor."""

    exercise_id: UUID
    name: str
    picture: str | None
    measurement_kind: Literal['reps', 'duration', 'duration_distance']
    position: int
    sets: list[TemplateTarget]


class TemplateDetail(TemplateSummary):
    """The complete ordered plan and version from the same statement snapshot."""

    exercises: list[TemplateDetailEntry]


async def _read(request, operation, query):
    """Resolve template visibility through the current authenticated session."""
    from app.db.readiness import DatabaseWorkUnavailable

    started = time.monotonic()
    outcome = 'error'
    with operation_span(operation):
        try:
            token = _opaque_cookie(request, SESSION_COOKIE)

            def read(connection):
                """Resolve identity and load data in the same bounded transaction."""
                with operation_span('workout.database'):
                    user = _profile(connection, token)
                    return query(connection, user['id'])

            # Session resolution refreshes its idle deadline, so this uses the
            # same transaction mode as the existing authenticated history reads.
            result = await _get_database_resources(request.app).execute(read, write=True)
            if result is None:
                return error_response(request, 404, 'not_found', 'The requested resource was not found.')
            outcome = 'success'
            return result
        except ValueError:
            return error_response(request, 422, 'invalid_request', 'The request is invalid.')
        except DatabaseWorkUnavailable:
            return error_response(request, 503, 'database_unavailable', 'The database is temporarily unavailable.')
        finally:
            record_operation(operation, outcome, time.monotonic() - started)


@router.get('', response_model=TemplatePage, responses=READ_ERROR_RESPONSES)
async def list_templates(request: Request, limit: int = Query(default=20, ge=1, le=100),
                         cursor: str | None = Query(default=None, min_length=1, max_length=TEMPLATE_CURSOR_MAX_LENGTH)):
    """List personal templates in the person's own order, and eligible shared samples."""
    from app.db.workout_templates import list_templates as query_templates

    return await _read(request, 'workout.template.list', lambda c, user: query_templates(c, user, limit, cursor))


# Before the address with an ID, or "next" would be read as one.
@router.get('/next', response_model=NextTemplate,
            responses={code: ERROR_RESPONSES[code] for code in (401, 500, 503)})
async def get_next_template(request: Request):
    """The own template after the last one finished, in the person's own order."""
    from app.db.workout_templates import next_template

    return await _read(request, 'workout.template.next', next_template)


@router.get('/{template_id}', response_model=TemplateDetail, responses=READ_ERROR_RESPONSES)
async def get_template(request: Request, template_id: UUID):
    """Load the current version and complete ordered plan for an accessible template."""
    from app.db.workout_templates import template_detail

    return await _read(request, 'workout.template.detail', lambda c, user: template_detail(c, user, template_id))


async def _save(request, plan, template_id=None):
    """Authenticate and persist a plan through the bounded database executor."""
    from app.db.readiness import DatabaseWorkUnavailable
    from app.db.workout_templates import (
        TemplateConflict, TemplateIncomplete, TemplateInvalid, TemplateNotFound, save_template,
    )
    token = _opaque_cookie(request, SESSION_COOKIE)
    _csrf(request, token, _runtime(request).settings.origin)
    started = time.monotonic()
    outcome = 'error'
    with operation_span('workout.template.save'):
        try:
            def write(connection):
                """Resolve identity in the same transaction as the template write."""
                with operation_span('workout.database'):
                    user = _profile(connection, token)
                    return save_template(connection, user['id'], plan, template_id,
                                         getattr(plan, 'expected_version', None))
            result = await _get_database_resources(request.app).execute(write, write=True)
            outcome = 'success'
            return result
        except TemplateNotFound:
            return error_response(request, 404, 'not_found', 'The requested resource was not found.')
        except TemplateConflict:
            return error_response(request, 409, 'version_conflict', 'The template has changed.')
        except TemplateIncomplete:
            return error_response(request, 422, 'incomplete_template', 'Complete the template before saving.')
        except TemplateInvalid:
            return error_response(request, 422, 'invalid_request', 'The request is invalid.')
        except DatabaseWorkUnavailable:
            return error_response(request, 503, 'database_unavailable', 'The database is temporarily unavailable.')
        except HTTPException:
            raise
        finally:
            record_operation('workout.template.save', outcome, time.monotonic() - started)


@router.post('', status_code=201, response_model=TemplateResult, responses=ERROR_RESPONSES)
async def create_template(request: Request, plan: Plan):
    """Create a complete personal template."""
    return await _save(request, plan)


# Before the address with an ID, or "order" would be read as one.
@router.put('/order', status_code=204, response_class=Response,
            responses={code: ERROR_RESPONSES[code] for code in (401, 403, 409, 422, 500, 503)})
async def order_templates(request: Request, order: Order):
    """Save the order of all own templates. A list that isn't up to date returns 409."""
    from app.db.workout_templates import order_templates as save_order

    return await _change(request, 'workout.template.order', lambda c, user: save_order(c, user, order.template_ids))


@router.put('/{template_id}', response_model=TemplateResult, responses=ERROR_RESPONSES)
async def replace_template(request: Request, template_id: UUID, plan: Replacement):
    """Replace a personal template only if its version is current."""
    return await _save(request, plan, template_id)


@router.delete('/{template_id}', status_code=204, response_class=Response,
               responses={code: ERROR_RESPONSES[code] for code in (401, 403, 404, 422, 500, 503)})
async def delete_template(request: Request, template_id: UUID):
    """Hide an owned personal template while past workouts keep their link to it."""
    from app.db.workout_templates import hide_template

    return await _change(request, 'workout.template.delete', lambda c, user: hide_template(c, user, template_id))


async def _change(request, operation, work):
    """Make one small change for the signed-in person and answer without content."""
    from app.db.readiness import DatabaseWorkUnavailable
    from app.db.workout_templates import TemplateConflict, TemplateNotFound

    token = _opaque_cookie(request, SESSION_COOKIE)
    _csrf(request, token, _runtime(request).settings.origin)
    started = time.monotonic()
    outcome = 'error'
    with operation_span(operation):
        try:
            def write(connection):
                """Resolve the owner in the same transaction as the change."""
                with operation_span('workout.database'):
                    work(connection, _profile(connection, token)['id'])

            await _get_database_resources(request.app).execute(write, write=True)
            outcome = 'success'
            return Response(status_code=204)
        except TemplateNotFound:
            return error_response(request, 404, 'not_found', 'The requested resource was not found.')
        except TemplateConflict:
            return error_response(request, 409, 'version_conflict', 'The list of templates has changed.')
        except DatabaseWorkUnavailable:
            return error_response(request, 503, 'database_unavailable', 'The database is temporarily unavailable.')
        finally:
            record_operation(operation, outcome, time.monotonic() - started)
