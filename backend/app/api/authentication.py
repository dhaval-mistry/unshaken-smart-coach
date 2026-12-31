"""Same-origin authentication routes and the shared current-user boundary."""

import base64
import hmac
import json
import time
from hashlib import sha256
from typing import Annotated, Literal
from urllib.parse import parse_qs

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import JSONResponse, RedirectResponse, Response
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator
from pydantic.json_schema import SkipJsonSchema
from sqlalchemy.exc import SQLAlchemyError
from starlette.concurrency import run_in_threadpool

from app.api.errors import ErrorResponse, SHARED_RESPONSE_HEADERS, error_response
from app.auth.encryption import EncryptionError
from app.auth.provider_proof import APPLE_ISSUER, InvalidProviderProof, verify_apple_notification
from app.auth.providers import ProviderUnavailable
from app.auth.sessions import (
    CSRF_HEADER, SESSION_COOKIE, SESSION_SECONDS, csrf_token, new_token,
    resolve_session, revoke_session, token_hash, valid_token,
)
from app.telemetry import mark_error, operation_span, record_operation

router = APIRouter(prefix="/api/v1/auth", tags=["authentication"])
profile_router = APIRouter(prefix="/api/v1", tags=["authentication"])
_BINDING = "__Host-unshaken_login"
_ONBOARDING = "__Host-unshaken_onboarding"
# These routes remain available to code review without entering the application.
_deferred_router = APIRouter(prefix="/api/v1/auth", tags=["authentication"])
_PROVIDERS = frozenset({"google"})
_DISPLAY_NAME_MAX_LENGTH = 150


class Onboarding(BaseModel):
    """Only explicit display name and unit are accepted for a new profile."""

    display_name: str = Field(min_length=1, max_length=_DISPLAY_NAME_MAX_LENGTH)
    preferred_weight_unit: str


class ProfilePatch(BaseModel):
    """One or both editable preferences, with omissions left untouched."""

    model_config = ConfigDict(extra="forbid", json_schema_extra={"minProperties": 1})
    display_name: Annotated[str, Field(min_length=1, max_length=_DISPLAY_NAME_MAX_LENGTH)] | SkipJsonSchema[None] = None
    preferred_weight_unit: Literal["kg", "lb"] | SkipJsonSchema[None] = None

    @field_validator("display_name")
    @classmethod
    def trim_display_name(cls, value):
        """Follow onboarding's trimmed, nonblank name rule."""
        if value is None:
            return value
        name = value.strip()
        if not name or "\x00" in name:
            raise ValueError("Invalid display name.")
        name.encode("utf-8")  # PostgreSQL text cannot store isolated Unicode surrogates.
        return name

    @model_validator(mode="after")
    def require_preferences(self):
        """Distinguish optional omissions from explicit null values."""
        fields = self.model_fields_set
        if not fields or any(getattr(self, field) is None for field in fields):
            raise ValueError("Supply at least one non-null preference.")
        return self


class ProfilePreferences(BaseModel):
    """Editable values returned after the profile transaction commits."""

    display_name: str
    preferred_weight_unit: Literal["kg", "lb"]


def _runtime(request: Request):
    """Require private settings and a configured authentication database."""
    runtime = getattr(request.app.state, "authentication", None)
    if runtime is None:
        raise HTTPException(503)
    return runtime


def _cookie(response, name, value, max_age, same_site):
    """Set a host-only browser credential on the canonical path."""
    response.set_cookie(
        name, value, max_age=max_age, secure=True, httponly=True, path="/", samesite=same_site
    )


def _opaque_cookie(request: Request, name: str, status: int = 401) -> str:
    """Read an opaque application cookie without accepting malformed inputs."""
    value = request.cookies.get(name)
    if not valid_token(value):
        raise HTTPException(status)
    return value


def _csrf(request: Request, secret: str, origin: str, purpose: str = "session") -> None:
    """Require both exact origin and a valid purpose-bound custom header."""
    supplied = request.headers.get(CSRF_HEADER, "")
    expected = csrf_token(secret, purpose)
    if (request.headers.get("Origin") != origin or not valid_token(supplied)
            or not hmac.compare_digest(supplied, expected)):
        raise HTTPException(403)


def _session_response(token: str, response=None):
    """Send the bearer only in the secure cookie after the database commit."""
    if response is None:
        response = JSONResponse({"status": "signed_in"})
    _cookie(response, SESSION_COOKIE, token, SESSION_SECONDS, "lax")
    return response


def _database_failure(request: Request):
    """Return a fixed response without emitting provider or database exception text."""
    return error_response(request, 503, "authentication_unavailable", "Authentication is unavailable.")


def current_user(request: Request):
    """Resolve an active user exclusively through the database session."""
    runtime = _runtime(request)
    token = _opaque_cookie(request, SESSION_COOKIE)
    try:
        with runtime.engine.begin() as connection:
            profile = resolve_session(connection, token)
    except SQLAlchemyError:
        raise HTTPException(503) from None
    if profile is None:
        raise HTTPException(401)
    return profile


def _admit_source(request: Request, connection, settings) -> bool:
    """Rate-limit the ASGI peer without storing its IP or reading raw forwarding headers."""
    from ipaddress import ip_address
    from app.db.auth_storage import admit_auth_source

    try:
        address = str(ip_address(request.client.host)) if request.client else "unknown"
    except ValueError:
        address = "unknown"
    key = settings.google_client_secret.encode("utf-8")
    digest = hmac.digest(key, b"unshaken:auth-source:v1:" + address.encode("ascii"), "sha256")
    return admit_auth_source(connection, digest)


def _rate_limit(request: Request):
    """Return a fixed response for a full source window."""
    return error_response(request, 429, "rate_limited", "Try again later.", {"Retry-After": "300"})


@router.get("/{provider}/start")
def start(provider: str, request: Request):
    """Start a five-minute browser-bound Google or Apple flow."""
    if provider not in _PROVIDERS:
        raise HTTPException(404)
    if request.query_params:
        raise HTTPException(422)
    runtime = _runtime(request)
    from app.auth.flows import AuthenticationBusy, create_transaction

    binding, state, nonce = new_token(), new_token(), new_token()
    verifier = csrf_token(binding, state)
    challenge = base64.urlsafe_b64encode(sha256(verifier.encode()).digest()).decode().rstrip("=")
    try:
        with runtime.engine.begin() as connection:
            if not _admit_source(request, connection, runtime.settings):
                return _rate_limit(request)
            create_transaction(connection, provider=provider, purpose="login",
                               binding=binding, state=state, nonce=nonce)
    except (SQLAlchemyError, AuthenticationBusy):
        return _database_failure(request)
    response = RedirectResponse(runtime.providers.authorization_url(provider, state, nonce, challenge), 303)
    _cookie(response, _BINDING, binding, 300, "none")
    return response


def _callback_error(request: Request, category: str, page: str = "/auth/error"):
    """Navigate to a fixed same-origin UI page without encoding failure details."""
    request.state.telemetry_failure_category = category
    return RedirectResponse(page, 303)


def _callback(request: Request, provider: str, values: dict):
    """Consume proof once before provider exchange and issue an approved result."""
    from app.auth.flows import (
        AuthenticationBusy, AuthenticationFailed, NotInvited, consume, finish_link, finish_login,
    )

    state, code = values.get("state"), values.get("code")
    binding = request.cookies.get(_BINDING)
    response = None
    started = time.monotonic()
    try:
        if not valid_token(state) or not valid_token(binding):
            raise AuthenticationFailed("Invalid authentication flow")
        runtime = _runtime(request)
        with runtime.engine.begin() as connection:
            transaction = consume(connection, state, binding, provider, ("login",))
        if not code or len(code) > 4096 or "error" in values:
            raise AuthenticationFailed("Invalid authentication proof")
        verified = runtime.providers.exchange(provider, code, csrf_token(binding, state),
                                              transaction["nonce_hash"])
        if not runtime.settings.allows(verified.identity.email):
            raise NotInvited("Not on the allowed list")
        with runtime.engine.begin() as connection:
            if transaction["purpose"] == "link":
                result = "session"
                token = finish_link(connection, transaction, verified, runtime.settings)
            else:
                result, token = finish_login(
                    connection, verified, binding, runtime.settings, runtime.providers,
                    previous_session=request.cookies.get(SESSION_COOKIE),
                )
        if result == "revoked":
            raise AuthenticationFailed("Identity unavailable")
        returned = result == "returned"
        if returned:
            record_operation("account.return", "success", time.monotonic() - started)
        page = "/auth/welcome-back" if returned else transaction["return_path"]
        response = RedirectResponse(runtime.settings.origin + page, 303)
        if returned or result == "session":
            _session_response(token, response)
        else:
            _cookie(response, _ONBOARDING, token, 300, "lax")
            _cookie(response, _BINDING, binding, 300, "lax")
            return response
    except NotInvited:
        response = _callback_error(request, "not_invited", "/auth/not-invited")
    except (AuthenticationFailed, InvalidProviderProof):
        response = _callback_error(request, "authentication_failed")
    except (SQLAlchemyError, ProviderUnavailable, EncryptionError, AuthenticationBusy, HTTPException):
        response = _callback_error(request, "authentication_unavailable")
    response.delete_cookie(_BINDING, path="/", secure=True, httponly=True, samesite="none")
    return response


@router.get("/google/callback")
def google_callback(request: Request):
    """Complete Google's query callback without logging query values."""
    query = request.query_params
    if sum(len(value) for _, value in query.multi_items()) > 8192 or len(query.multi_items()) != len(query):
        return _callback(request, "google", {})
    return _callback(request, "google", dict(query))


@_deferred_router.post("/apple/callback")
async def apple_callback(request: Request):
    """Read a bounded Apple form POST and ignore optional user profile data."""
    try:
        if request.headers.get("content-type", "").split(";")[0] != "application/x-www-form-urlencoded":
            raise ValueError
        body = bytearray()
        async for chunk in request.stream():
            if len(body) + len(chunk) > 8192:
                raise ValueError
            body.extend(chunk)
        query = parse_qs(body.decode(), max_num_fields=12, keep_blank_values=True)
        if any(len(items) != 1 for items in query.values()):
            raise ValueError
        values = {name: items[0] for name, items in query.items()}
    except (ValueError, UnicodeError):
        values = {}
    return await run_in_threadpool(_callback, request, "apple", values)


@router.get("/session")
def read_session(request: Request):
    """Return the minimal session profile, whether this is the owner, and CSRF proof."""
    token = request.cookies.get(SESSION_COOKIE)
    profile = current_user(request)
    return {"display_name": profile["display_name"],
            "preferred_weight_unit": profile["preferred_weight_unit"],
            "is_owner": _runtime(request).settings.is_owner(profile["email_at_login"]),
            "csrf_token": csrf_token(token)}


@router.get("/onboarding")
def onboarding_csrf(request: Request):
    """Give a browser-bound pending flow its own no-store CSRF token."""
    from app.auth.flows import onboarding_pending

    runtime = _runtime(request)
    state = _opaque_cookie(request, _ONBOARDING)
    binding = _opaque_cookie(request, _BINDING)
    try:
        with runtime.engine.connect() as connection:
            if not onboarding_pending(connection, state, binding, provider="google"):
                raise HTTPException(401)
    except SQLAlchemyError:
        return _database_failure(request)
    return {"csrf_token": csrf_token(state, "onboarding")}


@profile_router.patch(
    "/profile", response_model=ProfilePreferences,
    responses={code: {"model": ErrorResponse, "headers": SHARED_RESPONSE_HEADERS}
               for code in (401, 403, 422, 500, 503)},
)
async def update_profile(request: Request, values: ProfilePatch):
    """Update only the active caller's explicitly supplied profile preferences."""
    from app.api.lookups import _get_database_resources
    from app.db.auth_storage import update_profile_preferences
    from app.db.readiness import DatabaseWorkUnavailable

    started = time.monotonic()
    outcome = "error"
    with operation_span("profile.update") as span:
        try:
            token = _opaque_cookie(request, SESSION_COOKIE)
            _csrf(request, token, _runtime(request).settings.origin)

            def write(connection):
                """Verify the session and update its owner in one bounded transaction."""
                profile = resolve_session(connection, token)
                if profile is None:
                    raise HTTPException(401)
                result = update_profile_preferences(connection, profile["id"], values.model_dump(exclude_unset=True))
                if result is None:
                    raise HTTPException(401)
                return result

            result = await _get_database_resources(request.app).execute(write, write=True)
            outcome = "success"
            return result
        except (DatabaseWorkUnavailable, SQLAlchemyError):
            mark_error(span)
            return _database_failure(request)
        finally:
            record_operation("profile.update", outcome, time.monotonic() - started)


@profile_router.post(
    "/profile/delete-request", status_code=204,
    responses={code: {"model": ErrorResponse, "headers": SHARED_RESPONSE_HEADERS}
               for code in (401, 403, 500, 503)},
)
async def ask_to_delete(request: Request):
    """Disable the caller's account until the owner deletes it. Signing in again brings it back."""
    from app.api.lookups import _get_database_resources
    from app.db.auth_storage import lock_person, request_deletion
    from app.db.readiness import DatabaseWorkUnavailable

    started = time.monotonic()
    outcome = "error"
    with operation_span("account.delete_request") as span:
        try:
            token = _opaque_cookie(request, SESSION_COOKIE)
            settings = _runtime(request).settings
            _csrf(request, token, settings.origin)

            def write(connection):
                """Check the session and disable its person in one transaction."""
                lock_person(connection, token_hash(token))
                profile = resolve_session(connection, token)
                if profile is None:
                    raise HTTPException(401)
                # The owner could lock themselves out, and nobody else can delete people.
                if settings.is_owner(profile["email_at_login"]):
                    raise HTTPException(403)
                request_deletion(connection, profile["id"])

            await _get_database_resources(request.app).execute(write, write=True)
            outcome = "success"
        except (DatabaseWorkUnavailable, SQLAlchemyError):
            mark_error(span)
            return _database_failure(request)
        finally:
            record_operation("account.delete_request", outcome, time.monotonic() - started)
    response = Response(status_code=204)
    response.delete_cookie(SESSION_COOKIE, path="/", secure=True, httponly=True, samesite="lax")
    return response


@router.post("/onboarding")
def onboard(profile: Onboarding, request: Request):
    """Complete exactly one verified onboarding transaction."""
    runtime = _runtime(request)
    from app.auth.flows import AuthenticationFailed, finish_onboarding

    state = _opaque_cookie(request, _ONBOARDING)
    binding = _opaque_cookie(request, _BINDING)
    _csrf(request, state, runtime.settings.origin, "onboarding")
    name = profile.display_name.strip()
    if not name or profile.preferred_weight_unit not in {"kg", "lb"}:
        raise HTTPException(422)
    try:
        with runtime.engine.begin() as connection:
            token = finish_onboarding(connection, state, binding, name,
                                      profile.preferred_weight_unit, runtime.settings, provider="google",
                                      previous_session=request.cookies.get(SESSION_COOKIE))
    except AuthenticationFailed:
        response = error_response(request, 401, "authentication_failed",
                                  "Sign-in failed. Start a fresh authorization.")
        for key in (_ONBOARDING, _BINDING):
            response.delete_cookie(key, path="/", secure=True, httponly=True, samesite="lax")
        return response
    except (SQLAlchemyError, EncryptionError):
        return _database_failure(request)
    response = _session_response(token)
    for key in (_ONBOARDING, _BINDING):
        response.delete_cookie(key, path="/", secure=True, httponly=True, samesite="lax")
    return response


@router.post("/logout")
def logout(request: Request):
    """Commit revocation of the authenticated session before clearing the cookie."""
    runtime = _runtime(request)
    token = _opaque_cookie(request, SESSION_COOKIE)
    _csrf(request, token, runtime.settings.origin)
    try:
        with runtime.engine.begin() as connection:
            if resolve_session(connection, token) is None or not revoke_session(connection, token):
                raise HTTPException(401)
    except SQLAlchemyError:
        return _database_failure(request)
    response = JSONResponse({"status": "signed_out"})
    response.delete_cookie(SESSION_COOKIE, path="/", secure=True, httponly=True, samesite="lax")
    return response

def _process_notification(request: Request, token: str):
    """Verify a notification before applying identity revocation."""
    from app.auth.flows import revoke_apple_identity

    runtime = _runtime(request)
    try:
        kind, subject = verify_apple_notification(
            token, runtime.settings.apple_client_id, runtime.providers.keys("apple", token)
        )
        if kind in {"consent-revoked", "account-deleted"}:
            with runtime.engine.begin() as connection:
                revoke_apple_identity(connection, APPLE_ISSUER, subject)
    except InvalidProviderProof:
        return error_response(request, 401, "authentication_failed", "Invalid notification.")
    except (SQLAlchemyError, ProviderUnavailable):
        return _database_failure(request)
    return {"status": "accepted"}


@_deferred_router.post("/apple/notifications")
async def apple_notifications(request: Request):
    """Accept bounded JSON for Apple's signed server-to-server events."""
    try:
        body = bytearray()
        async for chunk in request.stream():
            if len(body) + len(chunk) > 20000:
                raise ValueError
            body.extend(chunk)
        token = json.loads(body)["payload"]
        if not isinstance(token, str) or not 1 <= len(token) <= 16384:
            raise ValueError
    except (ValueError, KeyError, TypeError):
        raise HTTPException(422) from None
    return await run_in_threadpool(_process_notification, request, token)

@_deferred_router.post("/identities/{provider}/link")
def link(provider: str, request: Request):
    """Start a separate linking flow after checking the source session and CSRF."""
    if provider not in _PROVIDERS:
        raise HTTPException(404)
    runtime = _runtime(request)
    session = _opaque_cookie(request, SESSION_COOKIE)
    _csrf(request, session, runtime.settings.origin)
    from app.auth.flows import AuthenticationBusy, create_transaction

    binding, state, nonce = new_token(), new_token(), new_token()
    from app.auth.flows import freshly_verified_owner

    source = token_hash(session)
    verifier = csrf_token(binding, state)
    challenge = base64.urlsafe_b64encode(sha256(verifier.encode()).digest()).decode().rstrip("=")
    try:
        with runtime.engine.begin() as connection:
            owner = freshly_verified_owner(connection, source, provider)
            if owner is None:
                return error_response(request, 403, "forbidden", "Sign in again before linking.")
            if not _admit_source(request, connection, runtime.settings):
                return _rate_limit(request)
            create_transaction(connection, provider=provider, purpose="link", binding=binding,
                               state=state, nonce=nonce, user_id=owner, link_session_hash=source)
    except (SQLAlchemyError, AuthenticationBusy):
        return _database_failure(request)
    response = JSONResponse({
        "authorization_url": runtime.providers.authorization_url(provider, state, nonce, challenge),
    })
    _cookie(response, _BINDING, binding, 300, "none")
    return response
