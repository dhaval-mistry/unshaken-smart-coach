"""Private stored search, bounded provider previews, and custom creation."""

import asyncio
import json
import os
import time
from typing import Literal
from urllib.parse import quote
from uuid import UUID

import httpx
from fastapi import APIRouter, HTTPException, Query, Request
from fastapi.exceptions import RequestValidationError
from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.api.authentication import _csrf, _opaque_cookie, _runtime
from app.api.errors import ErrorResponse, SHARED_RESPONSE_HEADERS, error_response
from app.api.lookups import _get_database_resources
from app.auth.sessions import SESSION_COOKIE, resolve_session
from app.telemetry import operation_span, record_operation
from app.telemetry.tracing import mark_error

router = APIRouter(prefix='/api/v1/exercises', tags=['exercises'])
ERROR_RESPONSES = {code: {'model': ErrorResponse, 'headers': SHARED_RESPONSE_HEADERS}
                   for code in (401, 403, 422, 500, 503)}


class CreateExercise(BaseModel):
    """Only app-owned classification and independently authored names are input."""

    model_config = ConfigDict(extra='forbid', strict=True)
    name: str = Field(min_length=1, max_length=200)
    category_id: int = Field(gt=0, le=32767)
    body_part_id: int = Field(gt=0, le=32767)
    measurement_kind: Literal['reps', 'duration', 'duration_distance'] | None = None

    @field_validator('name', mode='before')
    @classmethod
    def trim_name(cls, value):
        """Apply the same whitespace rule as the stored name contract."""
        return value.strip() if isinstance(value, str) else value


class ExerciseResult(BaseModel):
    """Public classification excludes creator identity and provider payloads."""

    id: UUID
    name: str
    category_id: int
    body_part_id: int
    measurement_kind: Literal['reps', 'duration', 'duration_distance']
    source_type: Literal['custom']


class StoredExercise(BaseModel):
    """One accessible stored exercise with its actual classification."""

    source: Literal['stored']
    id: UUID
    name: str
    category_id: int
    body_part_id: int
    measurement_kind: Literal['reps', 'duration', 'duration_distance']


class LivePreview(BaseModel):
    """An unselectable vendor preview with no guessed application mapping."""

    source: Literal['live_provider']
    provider: Literal['exercisedb']
    provider_id: str
    name: str


class ProviderState(BaseModel):
    """A bounded provider availability result independent from local search."""

    status: Literal['not_requested', 'available', 'unavailable']
    reason: Literal['timeout', 'not_configured', 'invalid_response', 'unavailable'] | None = None


class SearchResult(BaseModel):
    """Bounded local and live results with independent availability and paging."""

    items: list[StoredExercise | LivePreview]
    provider: ProviderState
    next_cursor: str | None
    stored_truncated: bool
    live_truncated: bool


def _bad_input():
    """Use the shared validation envelope without echoing submitted values."""
    raise RequestValidationError([])


def _profile(connection, token):
    """Resolve ownership in the same bounded transaction as private data work."""
    from fastapi import HTTPException

    profile = resolve_session(connection, token)
    if profile is None:
        raise HTTPException(401)
    return profile


async def _preview(query: str, budget: float):
    """Fetch names/IDs only from the fixed vendor origin without retaining media."""
    started = time.monotonic()
    with operation_span('provider.search') as span:
        outcome = 'unavailable'
        reason = 'unavailable'
        try:
            if budget <= 0:
                raise TimeoutError
            key = os.environ.get('EXERCISE_DB_API_KEY', '')
            if not key:
                return [], {'status': outcome, 'reason': 'not_configured'}, False
            if (os.environ.get('EXERCISE_DB_BASE_URL', 'https://exercisedb.p.rapidapi.com')
                    != 'https://exercisedb.p.rapidapi.com'
                    or os.environ.get('EXERCISE_DB_HOST', 'exercisedb.p.rapidapi.com')
                    != 'exercisedb.p.rapidapi.com'):
                return [], {'status': outcome, 'reason': 'not_configured'}, False
            # Never accept a client URL or follow a vendor redirect with the key.
            async with asyncio.timeout(max(0.001, min(3.0, budget))):
                async with httpx.AsyncClient(timeout=min(3.0, budget), follow_redirects=False,
                                             trust_env=False) as client:
                    async with client.stream('GET',
                        'https://exercisedb.p.rapidapi.com/exercises/name/' + quote(query, safe=''),
                        params={'limit': 21, 'offset': 0}, headers={
                            'X-RapidAPI-Key': key, 'X-RapidAPI-Host': 'exercisedb.p.rapidapi.com',
                        }) as response:
                        if response.status_code != 200:
                            raise ValueError
                        content = bytearray()
                        async for chunk in response.aiter_bytes():
                            content.extend(chunk)
                            if len(content) > 262144:
                                raise ValueError
                    data = json.loads(content)
                    if not isinstance(data, list):
                        raise ValueError
                    items = []
                    for row in data[:21]:
                        if (not isinstance(row, dict) or not isinstance(row.get('id'), str)
                                or not 1 <= len(row['id']) <= 200
                                or not isinstance(row.get('name'), str)
                                or not 1 <= len(row['name'].strip()) <= 200):
                            raise ValueError
                        items.append({'source': 'live_provider', 'provider': 'exercisedb',
                                      'provider_id': row['id'], 'name': row['name'].strip()})
                    outcome = 'available'
                    return items[:20], {'status': outcome}, len(data) > 20
        except (TimeoutError, httpx.TimeoutException):
            reason = 'timeout'
        except (httpx.HTTPError, ValueError, TypeError):
            reason = 'invalid_response'
        finally:
            span.set_attribute('provider.name', 'exercisedb')
            span.set_attribute('provider.outcome', outcome)
            if outcome != 'available':
                span.set_attribute('provider.failure_category', reason)
                mark_error(span)
            record_operation('provider.search', outcome, time.monotonic() - started)
    return [], {'status': 'unavailable', 'reason': reason}, False


@router.get('/search', response_model=SearchResult, responses=ERROR_RESPONSES)
async def search(request: Request, q: str, live: Literal['true', 'false'],
                 limit: int = Query(default=20, ge=1, le=50), cursor: str | None = None):
    """Return owner-scoped stored matches with optional read-only previews."""
    from app.db.exercises import InvalidExerciseInput, decode_cursor, search_stored
    from app.db.readiness import DatabaseWorkUnavailable
    started = time.monotonic()
    if (await request.body() or len(request.query_params.multi_items()) != len(set(request.query_params))
            or set(request.query_params) - {'q', 'live', 'limit', 'cursor'}):
        _bad_input()
    trimmed = q.strip()
    if not 1 <= len(trimmed) <= 100:
        _bad_input()
    query = trimmed.lower()
    try:
        position = decode_cursor(cursor, query)
    except InvalidExerciseInput:
        _bad_input()
    token = _opaque_cookie(request, SESSION_COOKIE)
    with operation_span('exercise.search') as span:
        outcome = 'error'
        try:
            resources = _get_database_resources(request.app)
            def read(connection):
                """Resolve the session before applying private ownership predicates."""
                user = _profile(connection, token)
                return search_stored(connection, user['id'], query, limit, position)
            # Session idle refresh is a write even though the exercise query is read-only.
            items, next_cursor, truncated = await resources.execute(read, write=True)
            provider, live_truncated = {'status': 'not_requested'}, False
            if live == 'true':
                budget = min(3.0, 5.0 - (time.monotonic() - started) - 0.1)
                previews, provider, live_truncated = await _preview(query, budget)
                items.extend(previews)
            outcome = 'success'
            return {'items': items, 'provider': provider, 'next_cursor': next_cursor,
                    'stored_truncated': truncated, 'live_truncated': live_truncated}
        except DatabaseWorkUnavailable:
            mark_error(span)
            return error_response(request, 503, 'database_unavailable', 'The database is temporarily unavailable.')
        except (HTTPException, RequestValidationError):
            raise
        except Exception:
            mark_error(span)
            return error_response(request, 500, 'internal_error', 'An unexpected error occurred.')
        finally:
            record_operation('exercise.search', outcome, time.monotonic() - started)


@router.post('', status_code=201, response_model=ExerciseResult, responses=ERROR_RESPONSES)
async def create(request: Request, values: CreateExercise):
    """Create a private base/subtype pair after session and browser validation."""
    from app.db.exercises import InvalidExerciseInput, create_custom
    from app.db.readiness import DatabaseWorkUnavailable
    if request.query_params:
        _bad_input()
    runtime = _runtime(request)
    token = _opaque_cookie(request, SESSION_COOKIE)
    _csrf(request, token, runtime.settings.origin)
    started = time.monotonic()
    outcome = 'error'
    with operation_span('exercise.create') as span:
        try:
            def write(connection):
                """Own every write under the transaction's resolved Google session."""
                user = _profile(connection, token)
                return create_custom(connection, user['id'], values)
            result = await _get_database_resources(request.app).execute(write, write=True)
            outcome = 'success'
            return result
        except InvalidExerciseInput:
            _bad_input()
        except DatabaseWorkUnavailable:
            mark_error(span)
            return error_response(request, 503, 'database_unavailable', 'The database is temporarily unavailable.')
        except (HTTPException, RequestValidationError):
            raise
        except Exception:
            mark_error(span)
            return error_response(request, 500, 'internal_error', 'An unexpected error occurred.')
        finally:
            record_operation('exercise.create', outcome, time.monotonic() - started)
