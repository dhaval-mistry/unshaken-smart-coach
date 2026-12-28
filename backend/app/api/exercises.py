"""Private stored search, bounded provider previews, and custom creation."""

import asyncio
import time
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, HTTPException, Query, Request, Response
from fastapi.exceptions import RequestValidationError
from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.api.authentication import _csrf, _opaque_cookie, _runtime
from app.api.errors import ErrorResponse, SHARED_RESPONSE_HEADERS, error_response
from app.api.lookups import _get_database_resources
from app.exercise_providers import (
    configured_provider, validated_reference, ProviderUnavailable, RetentionNotPermitted,
)
from app.auth.sessions import SESSION_COOKIE, resolve_session
from app.telemetry import operation_span, record_operation
from app.telemetry.tracing import mark_error

router = APIRouter(prefix='/api/v1/exercises', tags=['exercises'])
provider_router = APIRouter(prefix='/api/v1/provider-exercises', tags=['exercises'])
ERROR_RESPONSES = {code: {'model': ErrorResponse, 'headers': SHARED_RESPONSE_HEADERS}
                   for code in (401, 403, 404, 409, 422, 500, 503)}
SEARCH_BODY_READ_TIMEOUT_SECONDS = 0.25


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


class SelectProviderExercise(BaseModel):
    """Provider identity and explicit application-owned classification only."""

    model_config = ConfigDict(extra='forbid', strict=True)
    provider: str = Field(pattern=r'^[a-z][a-z0-9_-]{0,49}$')
    provider_id: str = Field(min_length=1, max_length=200)
    category_id: int = Field(gt=0, le=32767)
    body_part_id: int = Field(gt=0, le=32767)
    measurement_kind: Literal['reps', 'duration', 'duration_distance'] | None = None


class ProviderExerciseResult(ExerciseResult):
    """An internal catalog identity without extended vendor content."""

    source_type: Literal['provider']
    provider: str
    provider_id: str


class StoredExercise(BaseModel):
    """One accessible stored exercise with its actual classification."""

    source: Literal['stored']
    id: UUID
    name: str
    category_id: int
    body_part_id: int
    measurement_kind: Literal['reps', 'duration', 'duration_distance']


class LivePreview(BaseModel):
    """A reference-only preview with no guessed application mapping."""

    source: Literal['live_provider']
    provider: str = Field(min_length=1, max_length=50)
    provider_id: str
    name: str


class LibraryExercise(StoredExercise):
    """Visible stored exercise with its persisted source type."""

    source_type: Literal['custom', 'provider']
    picture: str | None = Field(description='Address of a small still picture.')


class Credit(BaseModel):
    """Who made the shared exercise. Their license asks us to show it."""

    name: str
    author: str
    url: str
    license: str
    license_url: str


class ExerciseDetail(BaseModel):
    """How to do one exercise."""

    id: UUID
    name: str
    type: str
    body_part: str
    measurement_kind: Literal['reps', 'duration', 'duration_distance']
    source_type: Literal['custom', 'provider']
    picture: str | None
    moving_picture: str | None
    steps: list[str]
    muscles: list[str]
    helper_muscles: list[str]
    equipment: list[str] = Field(description='Everything it needs. Not known for custom exercises.')
    credit: Credit | None


class LibraryPage(BaseModel):
    """A page from the stored library with a filter-bound continuation."""

    items: list[LibraryExercise]
    next_cursor: str | None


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


async def _reject_search_body(request: Request) -> None:
    """Reject forbidden body bytes without buffering or waiting for a full stream.

    The search contract allows zero body bytes. A declared body is rejected
    before reading, and unknown-length bodies stop at their first nonempty
    chunk. The absolute read deadline bounds a stalled receive.
    """
    lengths = request.headers.getlist('content-length')
    if lengths:
        declared = lengths[0].strip()
        if len(lengths) != 1 or not declared or declared.strip('0'):
            _bad_input()
    deadline = time.monotonic() + SEARCH_BODY_READ_TIMEOUT_SECONDS
    try:
        async with asyncio.timeout(SEARCH_BODY_READ_TIMEOUT_SECONDS):
            while True:
                message = await request.receive()
                if (message['type'] != 'http.request' or message.get('body')
                        or time.monotonic() >= deadline):
                    _bad_input()
                if not message.get('more_body', False):
                    return
    except TimeoutError:
        _bad_input()


def _profile(connection, token):
    """Resolve ownership in the same bounded transaction as private data work."""
    from fastapi import HTTPException

    profile = resolve_session(connection, token)
    if profile is None:
        raise HTTPException(401)
    return profile


def _provider_name(adapter):
    """Allow a bounded server-selected namespace, never a request-selected URL."""
    import re
    if not isinstance(adapter.name, str) or not re.fullmatch(r"[a-z][a-z0-9_-]{0,49}", adapter.name):
        raise ProviderUnavailable()
    return adapter.name


async def _preview(adapter, query: str, budget: float):
    """Instrument provider-independent previews without retaining vendor payloads."""
    started = time.monotonic()
    outcome, reason = 'unavailable', 'invalid_response'
    with operation_span('provider.search') as span:
        try:
            name = _provider_name(adapter)
            if budget <= 0:
                raise TimeoutError
            async with asyncio.timeout(min(3.0, budget)):
                references, truncated = await adapter.search(query, budget)
            if not isinstance(references, list) or len(references) > 20 or not isinstance(truncated, bool):
                raise ProviderUnavailable()
            items = []
            for reference in references:
                reference = validated_reference(reference)
                items.append({'source': 'live_provider', 'provider': name,
                              'provider_id': reference.provider_id, 'name': reference.name})
            outcome = 'available'
            return items, {'status': outcome}, truncated
        except TimeoutError:
            reason = 'timeout'
        except ProviderUnavailable as exc:
            reason = 'not_configured' if exc.args == ('not_configured',) else 'invalid_response'
        finally:
            span.set_attribute('provider.name', 'exercisedb' if adapter.name == 'exercisedb' else 'other')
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
    if (len(request.query_params.multi_items()) != len(set(request.query_params))
            or set(request.query_params) - {'q', 'live', 'limit', 'cursor'}):
        _bad_input()
    await _reject_search_body(request)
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
                previews, provider, live_truncated = await _preview(configured_provider(request.app), query, budget)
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


@router.get('', response_model=LibraryPage,
            responses={code: ERROR_RESPONSES[code] for code in (401, 422, 500, 503)})
async def browse(request: Request, q: str | None = None,
                 category_id: int | None = Query(default=None, gt=0, le=32767),
                 body_part_id: int | None = Query(default=None, gt=0, le=32767),
                 source_type: Literal['custom', 'provider'] | None = None,
                 limit: int = Query(default=20, ge=1, le=50),
                 cursor: str | None = Query(default=None, min_length=1, max_length=2048)):
    """Browse active, accessible stored exercises with optional filters."""
    from app.db.exercises import InvalidExerciseInput, browse_stored
    from app.db.readiness import DatabaseWorkUnavailable

    params = request.query_params
    if (len(params.multi_items()) != len(params)
            or set(params) - {'q', 'category_id', 'body_part_id', 'source_type', 'limit', 'cursor'}):
        _bad_input()
    for key in ('category_id', 'body_part_id', 'limit'):
        if key in params and (not params[key].isascii() or not params[key].isdecimal()):
            _bad_input()
    token = _opaque_cookie(request, SESSION_COOKIE)
    await _reject_search_body(request)
    if q is not None:
        q = q.strip()
        if not 1 <= len(q) <= 100 or '\x00' in q:
            _bad_input()
        q = q.lower()

    started = time.monotonic()
    outcome = 'error'
    with operation_span('exercise.browse') as span:
        try:
            def read(connection):
                """Resolve ownership and return the page within one transaction."""
                user = _profile(connection, token)
                return browse_stored(connection, user['id'], q, limit, cursor,
                                     category_id, body_part_id, source_type)

            result = await _get_database_resources(request.app).execute(read, write=True)
            outcome = 'success'
            return result
        except InvalidExerciseInput:
            _bad_input()
        except DatabaseWorkUnavailable:
            mark_error(span)
            return error_response(request, 503, 'database_unavailable', 'The database is temporarily unavailable.')
        finally:
            record_operation('exercise.browse', outcome, time.monotonic() - started)


@router.get('/{exercise_id}', response_model=ExerciseDetail,
            responses={code: ERROR_RESPONSES[code] for code in (401, 404, 422, 500, 503)})
async def read_one(request: Request, exercise_id: UUID):
    """Show how to do one exercise that this user can use."""
    from app.db.exercises import ExerciseNotFound, exercise_detail
    from app.db.readiness import DatabaseWorkUnavailable

    if request.query_params:
        _bad_input()
    token = _opaque_cookie(request, SESSION_COOKIE)
    await _reject_search_body(request)
    started = time.monotonic()
    outcome = 'error'
    with operation_span('exercise.read') as span:
        try:
            result = await _get_database_resources(request.app).execute(
                lambda connection: exercise_detail(connection, _profile(connection, token)['id'], exercise_id),
                write=True)
            outcome = 'success'
            return result
        except ExerciseNotFound:
            raise HTTPException(404) from None
        except DatabaseWorkUnavailable:
            mark_error(span)
            return error_response(request, 503, 'database_unavailable', 'The database is temporarily unavailable.')
        finally:
            record_operation('exercise.read', outcome, time.monotonic() - started)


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


@provider_router.post('', status_code=201, response_model=ProviderExerciseResult,
                      responses={**ERROR_RESPONSES, 200: {'model': ProviderExerciseResult}})
async def select_provider_exercise(request: Request, response: Response, values: SelectProviderExercise):
    """Resolve allowed content outside the transaction, then atomically reuse its ID."""
    from app.db.exercises import (
        InvalidExerciseInput, ProviderClassificationConflict, ProviderReferenceNotFound, select_provider,
    )
    from app.db.readiness import DatabaseWorkUnavailable

    if request.query_params or values.provider_id != values.provider_id.strip():
        _bad_input()
    runtime = _runtime(request)
    token = _opaque_cookie(request, SESSION_COOKIE)
    _csrf(request, token, runtime.settings.origin)
    started = time.monotonic()
    deadline = started + 5.0
    outcome = 'error'
    with operation_span('exercise.select') as span:
        try:
            resources = _get_database_resources(request.app)
            # Authenticate before network I/O, release the connection, then
            # recheck the session after I/O so mid-request revocation is honored.
            await resources.execute(lambda connection: _profile(connection, token),
                                    write=True, deadline=deadline)
            adapter = configured_provider(request.app)
            if values.provider != _provider_name(adapter):
                _bad_input()
            if adapter.retention_permitted is not True:
                raise RetentionNotPermitted()
            budget = min(3.0, deadline - time.monotonic() - 2.3)
            if budget <= 0:
                raise TimeoutError
            provider_started = time.monotonic()
            provider_outcome = 'error'
            with operation_span('provider.resolve') as provider_span:
                provider_span.set_attribute('provider.name',
                                            'exercisedb' if adapter.name == 'exercisedb' else 'other')
                try:
                    async with asyncio.timeout(budget):
                        reference = validated_reference(await adapter.resolve(values.provider_id, budget))
                    if reference.provider_id != values.provider_id:
                        raise ProviderUnavailable()
                    provider_outcome = 'success'
                finally:
                    record_operation('provider.resolve', provider_outcome,
                                     time.monotonic() - provider_started)

            def write(connection):
                """Serialize identity reuse only after the current user is revalidated."""
                _profile(connection, token)
                return select_provider(connection, values.provider, reference, values)

            result, created = await resources.execute(write, write=True, deadline=deadline)
            response.status_code = 201 if created else 200
            outcome = 'success'
            return result
        except InvalidExerciseInput:
            _bad_input()
        except RetentionNotPermitted:
            return error_response(request, 409, 'provider_retention_not_permitted',
                                  'Provider reference retention is not permitted.')
        except ProviderClassificationConflict:
            return error_response(request, 409, 'conflict', 'The stored classification conflicts with this request.')
        except ProviderReferenceNotFound:
            return error_response(request, 404, 'not_found', 'The requested resource was not found.')
        except DatabaseWorkUnavailable:
            mark_error(span)
            return error_response(request, 503, 'database_unavailable', 'The database is temporarily unavailable.')
        except (ProviderUnavailable, TimeoutError):
            mark_error(span)
            return error_response(request, 503, 'provider_unavailable', 'The exercise provider is temporarily unavailable.')
        except (HTTPException, RequestValidationError):
            raise
        except Exception:
            mark_error(span)
            return error_response(request, 500, 'internal_error', 'An unexpected error occurred.')
        finally:
            record_operation('exercise.select', outcome, time.monotonic() - started)
