"""The list of registered people, which only the owner of the app may read."""

import time
from datetime import datetime

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel
from sqlalchemy.exc import SQLAlchemyError

from app.api.authentication import _opaque_cookie, _runtime
from app.api.errors import ErrorResponse, SHARED_RESPONSE_HEADERS, error_response
from app.auth.sessions import SESSION_COOKIE, resolve_session
from app.telemetry import mark_error, operation_span, record_operation

router = APIRouter(tags=['people'])


class Person(BaseModel):
    """One registered person. The email is empty until their next sign-in, if they joined before emails were kept."""

    display_name: str
    email: str | None
    joined_at: datetime
    last_sign_in_at: datetime | None
    is_you: bool


class People(BaseModel):
    """Everyone, newest first."""

    items: list[Person]


@router.get(
    '/api/v1/people', response_model=People,
    responses={code: {'model': ErrorResponse, 'headers': SHARED_RESPONSE_HEADERS} for code in (401, 403, 500, 503)},
)
async def read_people(request: Request):
    """List who has registered. Everyone but the owner is refused."""
    from app.api.lookups import _get_database_resources
    from app.db.people import list_people
    from app.db.readiness import DatabaseWorkUnavailable

    started = time.monotonic()
    outcome = 'error'
    with operation_span('people.list') as span:
        try:
            token = _opaque_cookie(request, SESSION_COOKIE)
            settings = _runtime(request).settings

            def read(connection):
                """Check who is asking before reading anyone else's details."""
                profile = resolve_session(connection, token)
                if profile is None:
                    raise HTTPException(401)
                if not settings.is_owner(profile['email_at_login']):
                    raise HTTPException(403)
                return list_people(connection, profile['id'])

            # Reading the session also refreshes it, which is a write.
            items = await _get_database_resources(request.app).execute(read, write=True)
            outcome = 'success'
            return {'items': items}
        except (DatabaseWorkUnavailable, SQLAlchemyError):
            mark_error(span)
            return error_response(request, 503, 'database_unavailable', 'The database is temporarily unavailable.')
        finally:
            record_operation('people.list', outcome, time.monotonic() - started)
