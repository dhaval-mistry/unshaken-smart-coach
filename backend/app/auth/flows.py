"""Atomic authentication transactions and persistence."""

import json
from hashlib import sha256

import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.engine import Connection

from app.auth.encryption import (
    decrypt_pending_token, decrypt_refresh_token,
    encrypt_pending_token,
    encrypt_refresh_token,
)
from app.auth.providers import AppleRefreshRejected, ExchangeResult, Providers
from app.auth.sessions import create_session, new_token, replace_session, token_hash
from app.auth.settings import AuthSettings
from app.db.auth_storage import cancel_deletion
from app.db.schema import (
    apple_onboarding_credentials,
    apple_revocation_credentials,
    apple_revoked_proofs,
    auth_sessions,
    auth_transactions,
    user_identities,
    users,
)

FIVE_MINUTES = sa.text("interval '5 minutes'")


class AuthenticationFailed(ValueError):
    """The supplied proof or transaction did not authorize authentication."""


class NotInvited(ValueError):
    """The person proved who they are, but is not on the allowed list."""


class AuthenticationBusy(RuntimeError):
    """The system cannot accept another pending authentication flow."""


def create_transaction(
    c: Connection, *, provider: str, purpose: str, binding: str, state: str,
    nonce: str, user_id=None, issuer=None, subject=None, email=None, link_session_hash=None,
) -> None:
    """Bind a five-minute flow to a browser and fixed completion destination."""
    # Serialize admission briefly across workers without waiting behind calls.
    if not c.execute(sa.select(sa.func.pg_try_advisory_xact_lock(746231902))).scalar_one():
        raise AuthenticationBusy("Authentication capacity unavailable")
    t = auth_transactions.c
    active = c.execute(sa.select(sa.func.count()).select_from(auth_transactions).where(
        t.consumed_at.is_(None), t.expires_at > sa.func.clock_timestamp(),
    )).scalar_one()
    if active >= 1000:
        raise AuthenticationBusy("Authentication capacity unavailable")
    from app.db.auth_storage import clear_stale_auth_rows

    clear_stale_auth_rows(c, limit=10)
    c.execute(auth_transactions.insert().values(
        binding_hash=token_hash(binding), state_hash=token_hash(state),
        nonce_hash=token_hash(nonce), provider=provider, purpose=purpose,
        user_id=user_id, verified_issuer=issuer, verified_subject=subject, verified_email=email,
        link_session_hash=link_session_hash,
        return_path="/auth/complete", expires_at=sa.func.statement_timestamp() + FIVE_MINUTES,
    ))


def consume(c: Connection, state: str, binding: str, provider: str | None, purposes: tuple):
    """Claim one live transaction without accepting another browser or purpose."""
    t = auth_transactions.c
    criteria = [
        t.state_hash == token_hash(state), t.binding_hash == token_hash(binding),
        t.purpose.in_(purposes), t.consumed_at.is_(None),
        t.expires_at > sa.func.clock_timestamp(),
    ]
    if provider is not None:
        criteria.append(t.provider == provider)
    row = c.execute(
        auth_transactions.update().where(*criteria)
        .values(consumed_at=sa.func.clock_timestamp()).returning(auth_transactions)
    ).mappings().one_or_none()
    if row is None:
        raise AuthenticationFailed("Invalid authentication flow")
    return row


def _store_apple(c: Connection, settings: AuthSettings, identity, refresh: bytes) -> None:
    """Encrypt a credential for durable identity storage before writing it."""
    version = settings.active_key_version
    value = encrypt_refresh_token(refresh, identity, version, settings.encryption_keys)
    stmt = insert(apple_revocation_credentials).values(
        identity_id=identity, ciphertext=value, key_version=version,
    )
    c.execute(stmt.on_conflict_do_update(
        index_elements=[apple_revocation_credentials.c.identity_id],
        set_=dict(ciphertext=stmt.excluded.ciphertext, key_version=stmt.excluded.key_version),
    ))


def _lock_apple_proof(c: Connection, issuer: str, subject: str) -> bytes:
    """Serialize mutations of this Apple identity, even before a user exists."""
    material = json.dumps(["apple", issuer, subject]).encode("ascii")
    digest = sha256(material).digest()
    key = int.from_bytes(digest[:8], "big", signed=True)
    c.execute(sa.select(sa.func.pg_advisory_xact_lock(key)))
    return digest


def _require_live_apple_proof(c: Connection, issuer: str, subject: str) -> None:
    """Reject an identity whose signed revocation has already been recorded."""
    digest = _lock_apple_proof(c, issuer, subject)
    if c.execute(sa.select(apple_revoked_proofs.c.proof_hash)
                 .where(apple_revoked_proofs.c.proof_hash == digest)).scalar_one_or_none():
        raise AuthenticationFailed("Identity unavailable")


def _proven(email: str | None) -> dict:
    """Save an email only when the provider proved it. Otherwise forget the old one."""
    return {"email_at_login": email, "email_verified": True if email else None}


def finish_login(c: Connection, result: ExchangeResult, binding: str,
                 settings: AuthSettings, providers: Providers, *, previous_session: str | None = None):
    """Issue a session to an existing identity or begin browser-bound onboarding."""
    identity = result.identity
    if identity.provider == "apple":
        _require_live_apple_proof(c, identity.issuer, identity.subject)
    ids, user = user_identities.c, users.c
    current = c.execute(
        sa.select(ids.id, ids.user_id, ids.provider_revoked_at, user.status, user.deletion_requested_at)
        .join(users, user.id == ids.user_id)
        .where(ids.provider == identity.provider, ids.issuer == identity.issuer,
               ids.subject == identity.subject)
        .with_for_update(of=(user_identities, users))
    ).mappings().one_or_none()
    if current:
        returning = current["deletion_requested_at"] is not None
        if (current["status"] != "active" and not returning) or current["provider_revoked_at"] is not None:
            raise AuthenticationFailed("Identity unavailable")
        if result.refresh_token is not None:
            _store_apple(c, settings, current["id"], result.refresh_token)
        if identity.provider == "apple" and result.refresh_token is None:
            stored = apple_revocation_credentials
            credential = c.execute(sa.select(stored).where(
                stored.c.identity_id == current["id"],
            )).mappings().one_or_none()
            if credential is not None:
                token = decrypt_refresh_token(
                    credential["ciphertext"], current["id"], credential["key_version"],
                    settings.encryption_keys,
                )
                try:
                    providers.refresh_apple(token)
                except AppleRefreshRejected:
                    revoke_apple_identity(c, identity.issuer, identity.subject)
                    return "revoked", None
        c.execute(user_identities.update().where(ids.id == current["id"]).values(
            last_login_at=sa.func.clock_timestamp(), **_proven(identity.email)))
        if returning:
            cancel_deletion(c, current["user_id"])
        return "returned" if returning else "session", replace_session(c, current["user_id"], current["id"], previous_session)

    if identity.provider == "apple" and result.refresh_token is None:
        raise AuthenticationFailed("Restart Apple authorization")
    state = new_token()
    create_transaction(
        c, provider=identity.provider, purpose="onboarding", binding=binding, state=state,
        nonce=new_token(), issuer=identity.issuer, subject=identity.subject, email=identity.email,
    )
    if result.refresh_token is not None:
        version = settings.active_key_version
        state_digest = token_hash(state)
        cipher = encrypt_pending_token(
            result.refresh_token, state_digest, identity.issuer, identity.subject,
            version, settings.encryption_keys,
        )
        c.execute(apple_onboarding_credentials.insert().values(
            state_hash=state_digest, ciphertext=cipher, key_version=version,
        ))
    return "onboarding", state


def finish_onboarding(
    c: Connection, state: str, binding: str, name: str, unit: str, settings: AuthSettings, *, provider: str,
    previous_session: str | None = None,
) -> str:
    """Consume proof and atomically create the user, identity and session."""
    t = auth_transactions.c
    proof = c.execute(sa.select(t.provider, t.verified_issuer, t.verified_subject).where(
        t.state_hash == token_hash(state), t.binding_hash == token_hash(binding),
        t.provider == provider, t.purpose == "onboarding", t.consumed_at.is_(None),
    )).one_or_none()
    if proof is not None and proof.provider == "apple":
        _require_live_apple_proof(c, proof.verified_issuer, proof.verified_subject)
    tx = consume(c, state, binding, provider, ("onboarding",))
    pending = apple_onboarding_credentials
    refresh = None
    if tx["provider"] == "apple":
        envelope = c.execute(
            sa.select(pending).where(pending.c.state_hash == tx["state_hash"])
        ).mappings().one_or_none()
        if envelope is None:
            raise AuthenticationFailed("Restart Apple authorization")
        refresh = decrypt_pending_token(
            envelope["ciphertext"], tx["state_hash"], tx["verified_issuer"],
            tx["verified_subject"], envelope["key_version"], settings.encryption_keys,
        )
    owner = c.execute(users.insert().values(
        display_name=name, preferred_weight_unit=unit, status="active",
    ).returning(users.c.id)).scalar_one()
    identity = c.execute(insert(user_identities).values(
        user_id=owner, provider=tx["provider"], issuer=tx["verified_issuer"],
        subject=tx["verified_subject"], last_login_at=tx["created_at"], **_proven(tx["verified_email"]),
    ).on_conflict_do_nothing(
        index_elements=[user_identities.c.provider, user_identities.c.issuer,
                        user_identities.c.subject],
    ).returning(user_identities.c.id)).scalar_one_or_none()
    if identity is None:
        raise AuthenticationFailed("Identity unavailable")
    if refresh is not None:
        _store_apple(c, settings, identity, refresh)
        c.execute(pending.delete().where(pending.c.state_hash == tx["state_hash"]))
    return replace_session(c, owner, identity, previous_session)


def revoke_apple_identity(c: Connection, issuer: str, subject: str) -> None:
    """Record revocation and clear matching pending and established credentials."""
    digest = _lock_apple_proof(c, issuer, subject)
    c.execute(insert(apple_revoked_proofs).values(proof_hash=digest).on_conflict_do_nothing())
    t = auth_transactions.c
    c.execute(auth_transactions.delete().where(
        t.provider == "apple", t.purpose == "onboarding",
        t.verified_issuer == issuer, t.verified_subject == subject,
    ))
    ids = user_identities.c
    identity = c.execute(
        user_identities.update().where(
            ids.provider == "apple", ids.issuer == issuer, ids.subject == subject,
            ids.provider_revoked_at.is_(None),
        ).values(provider_revoked_at=sa.func.clock_timestamp()).returning(ids.id)
    ).scalar_one_or_none()
    if identity is not None:
        sessions = auth_sessions.c
        c.execute(auth_sessions.update().where(
            sessions.identity_id == identity, sessions.revoked_at.is_(None),
        ).values(revoked_at=sa.func.clock_timestamp()))

def freshly_verified_owner(c: Connection, session_hash: bytes, provider: str):
    """Resolve a live, freshly verified session for a different provider."""
    sessions, user, ids = auth_sessions.c, users.c, user_identities.c
    now = sa.func.clock_timestamp()
    return c.execute(
        sa.select(user.id)
        .select_from(auth_sessions.join(users, sessions.user_id == user.id)
                     .join(user_identities, ids.id == sessions.identity_id))
        .where(sessions.token_hash == session_hash, user.status == "active",
               ids.provider != provider, ids.provider_revoked_at.is_(None),
               sessions.revoked_at.is_(None), sessions.created_at > now - FIVE_MINUTES,
               ids.last_login_at > now - FIVE_MINUTES)
        .with_for_update(of=auth_sessions)
    ).scalar_one_or_none()


def finish_link(c: Connection, tx, result: ExchangeResult, settings: AuthSettings) -> str:
    """Attach only an unowned identity and rotate all old sessions atomically."""
    identity = result.identity
    if identity.provider == "apple":
        _require_live_apple_proof(c, identity.issuer, identity.subject)
    owner = tx["user_id"]
    active = c.execute(
        sa.select(users.c.id).where(users.c.id == owner, users.c.status == "active")
        .with_for_update()
    ).scalar_one_or_none()
    source = tx["link_session_hash"]
    if (active is None or source is None
            or freshly_verified_owner(c, source, identity.provider) != owner):
        raise AuthenticationFailed("Fresh verification is required")
    if identity.provider == "apple" and result.refresh_token is None:
        raise AuthenticationFailed("Restart Apple authorization")
    ids = user_identities.c
    attached = c.execute(insert(user_identities).values(
        user_id=owner, provider=identity.provider, issuer=identity.issuer,
        subject=identity.subject, last_login_at=sa.func.clock_timestamp(),
    ).on_conflict_do_nothing(
        index_elements=[ids.provider, ids.issuer, ids.subject],
    ).returning(ids.id)).scalar_one_or_none()
    if attached is None:
        raise AuthenticationFailed("Identity unavailable")
    if result.refresh_token is not None:
        _store_apple(c, settings, attached, result.refresh_token)
    sessions = auth_sessions.c
    c.execute(auth_sessions.update().where(
        sessions.user_id == owner, sessions.revoked_at.is_(None),
    ).values(revoked_at=sa.func.clock_timestamp()))
    return create_session(c, owner, attached)


def onboarding_pending(c: Connection, state: str, binding: str, *, provider: str) -> bool:
    """Check whether the browser still has a live verified onboarding flow."""
    t = auth_transactions.c
    return c.execute(sa.select(sa.exists().where(
        t.state_hash == token_hash(state), t.binding_hash == token_hash(binding),
        t.provider == provider, t.purpose == "onboarding", t.consumed_at.is_(None),
        t.expires_at > sa.func.clock_timestamp(),
    ))).scalar_one()
