"""Body numbers by day: weight, body fat, muscle and measurements. Always kg and cm."""

import time
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from typing import Annotated, Literal

from fastapi import APIRouter, HTTPException, Request, Response
from fastapi.exceptions import RequestValidationError
from pydantic import BaseModel, ConfigDict, Field, model_validator
from sqlalchemy.exc import SQLAlchemyError

from app.api.authentication import _csrf, _opaque_cookie, _runtime
from app.api.errors import ErrorResponse, SHARED_RESPONSE_HEADERS, error_response
from app.api.exercises import _profile
from app.auth.sessions import SESSION_COOKIE
from app.telemetry import mark_error, operation_span, record_operation

router = APIRouter(prefix='/api/v1/progress', tags=['progress'])

# The limits only catch typing mistakes.
Weight = Annotated[Decimal, Field(ge=1, le=700, decimal_places=3)]
Percent = Annotated[Decimal, Field(ge=1, le=100, decimal_places=2)]
Size = Annotated[Decimal, Field(ge=1, le=300, decimal_places=2)]
FIRST_DAY = date(1900, 1, 1)


def _errors(*codes):
    return {code: {'model': ErrorResponse, 'headers': SHARED_RESPONSE_HEADERS} for code in codes}


class MyBody(BaseModel):
    """What a person sets once. Send all four; null means "not set"."""

    model_config = ConfigDict(extra='forbid')
    preferred_weight_unit: Literal['kg', 'lb']
    length_unit: Literal['in', 'cm']
    height_cm: Size | None
    target_weight_kg: Weight | None


class Numbers(BaseModel):
    """One day's numbers. Leave out what was not measured, but send at least one."""

    model_config = ConfigDict(extra='forbid')
    weight_kg: Weight | None = None
    body_fat_percent: Percent | None = None
    muscle_percent: Percent | None = None
    neck_cm: Size | None = None
    chest_cm: Size | None = None
    bicep_cm: Size | None = None
    forearm_cm: Size | None = None
    waist_cm: Size | None = None
    hips_cm: Size | None = None
    thigh_cm: Size | None = None
    calf_cm: Size | None = None

    @model_validator(mode='after')
    def require_a_number(self):
        """An empty day says nothing. Deleting has its own call."""
        if not any(value is not None for value in self.model_dump().values()):
            raise ValueError('Send at least one number.')
        return self


class SavedBody(BaseModel):
    """The saved units, height and target."""

    preferred_weight_unit: Literal['kg', 'lb']
    length_unit: Literal['in', 'cm']
    height_cm: float | None
    target_weight_kg: float | None


class Entry(BaseModel):
    """One saved day. Null means "not measured"."""

    measured_on: date
    weight_kg: float | None
    body_fat_percent: float | None
    muscle_percent: float | None
    neck_cm: float | None
    chest_cm: float | None
    bicep_cm: float | None
    forearm_cm: float | None
    waist_cm: float | None
    hips_cm: float | None
    thigh_cm: float | None
    calf_cm: float | None


class Progress(BaseModel):
    """Everything the Progress tab shows, oldest day first."""

    my_body: SavedBody
    entries: list[Entry]


def _possible_day(day: date) -> date:
    """Refuse future days. It can already be tomorrow where the person is, so allow the earliest time zone."""
    if not FIRST_DAY <= day <= (datetime.now(timezone.utc) + timedelta(hours=14)).date():
        raise RequestValidationError([])
    return day


async def _run(request: Request, operation: str, work, change: bool = True):
    """Do one piece of work for the signed-in person, and record how it went, never the numbers."""
    from app.api.lookups import _get_database_resources
    from app.db.readiness import DatabaseWorkUnavailable

    started = time.monotonic()
    outcome = 'error'
    with operation_span(operation) as span:
        try:
            token = _opaque_cookie(request, SESSION_COOKIE)
            if change:
                _csrf(request, token, _runtime(request).settings.origin)

            def act(connection):
                """Find out who is asking in the same transaction."""
                with operation_span('progress.database'):
                    return work(connection, _profile(connection, token)['id'])

            # Reading the session also refreshes it, which is a write.
            result = await _get_database_resources(request.app).execute(act, write=True)
            outcome = 'success'
            return result
        except (DatabaseWorkUnavailable, SQLAlchemyError):
            mark_error(span)
            return error_response(request, 503, 'database_unavailable', 'The database is temporarily unavailable.')
        finally:
            record_operation(operation, outcome, time.monotonic() - started)


@router.get('', response_model=Progress, responses=_errors(401, 500, 503))
async def read(request: Request):
    """Open the Progress tab: units, height, target and every saved day."""
    from app.db.progress import read_progress

    return await _run(request, 'progress.read', read_progress, change=False)


@router.put('/my-body', response_model=SavedBody, responses=_errors(401, 403, 422, 500, 503))
async def save_body(request: Request, values: MyBody):
    """Save the units, height and target weight."""
    from app.db.progress import save_my_body

    return await _run(request, 'progress.body.save', lambda c, user: save_my_body(c, user, values.model_dump()))


@router.put('/entries/{day}', response_model=Entry, responses=_errors(401, 403, 422, 500, 503))
async def save_day(request: Request, day: date, numbers: Numbers):
    """Save a day's numbers. They replace everything already saved for that day."""
    from app.db.progress import save_entry

    _possible_day(day)
    return await _run(request, 'progress.entry.save', lambda c, user: save_entry(c, user, day, numbers.model_dump()))


@router.delete('/entries/{day}', status_code=204, response_class=Response,
               responses=_errors(401, 403, 404, 422, 500, 503))
async def delete_day(request: Request, day: date):
    """Delete a day for good."""
    from app.db.progress import delete_entry

    def remove(connection, user):
        if not delete_entry(connection, user, day):
            raise HTTPException(404)

    return await _run(request, 'progress.entry.delete', remove) or Response(status_code=204)
