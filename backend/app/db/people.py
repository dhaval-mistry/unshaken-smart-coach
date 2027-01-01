"""Everyone who has registered, for the owner only."""

import sqlalchemy as sa
from sqlalchemy.engine import Connection

from app.db.schema import (
    apple_revocation_credentials, auth_sessions, auth_transactions, body_entries, custom_exercises, exercises,
    session_exercises, session_sets, user_identities, users, workout_sessions, workout_templates,
)


def list_people(connection: Connection, caller) -> list[dict]:
    """Return each person's name, email and dates, newest first. Never their workouts."""
    user, identity = users.c, user_identities.c
    rows = connection.execute(
        sa.select(
            user.id, user.display_name, user.deletion_requested_at, identity.email_at_login.label('email'),
            user.created_at.label('joined_at'), identity.last_login_at.label('last_sign_in_at'),
            (user.id == caller).label('is_you'),
        ).join(user_identities, identity.user_id == user.id)
        .where(identity.provider == 'google')
        .order_by(user.created_at.desc(), user.id)
    ).mappings()
    return [dict(row) for row in rows]


def delete_person(connection: Connection, person, seen_request) -> str:
    """Remove a person and everything they own. Shared exercises and templates stay.

    `seen_request` is the request date the owner saw. If it changed since, nothing is deleted.
    """
    # Stops new changes. If the person saves or signs in at this very moment, the database may refuse one
    # of the two. Then that one changes nothing, and trying again works.
    row = connection.execute(sa.select(users.c.deletion_requested_at).where(
        users.c.id == person).with_for_update()).one_or_none()
    if row is None:
        return 'missing'
    if row.deletion_requested_at != seen_request:
        return 'changed'

    mine = user_identities.c.user_id == person
    identities = sa.select(user_identities.c.id).where(mine)
    sessions = sa.select(workout_sessions.c.id).where(workout_sessions.c.user_id == person)
    entries = sa.select(session_exercises.c.id).where(session_exercises.c.session_id.in_(sessions))
    own_exercises = sa.select(custom_exercises.c.exercise_id).where(custom_exercises.c.created_by_user_id == person)
    transaction = auth_transactions.c
    # The rows that point to others go first. The database removes template lines and exercise details itself.
    for statement in (
        auth_sessions.delete().where(auth_sessions.c.user_id == person),
        apple_revocation_credentials.delete().where(apple_revocation_credentials.c.identity_id.in_(identities)),
        # A sign-in that never finished can hold their email.
        auth_transactions.delete().where(sa.or_(transaction.user_id == person, sa.exists().where(
            mine, user_identities.c.issuer == transaction.verified_issuer,
            user_identities.c.subject == transaction.verified_subject))),
        user_identities.delete().where(mine),
        body_entries.delete().where(body_entries.c.user_id == person),
        session_sets.delete().where(session_sets.c.session_exercise_id.in_(entries)),
        session_exercises.delete().where(session_exercises.c.session_id.in_(sessions)),
        workout_sessions.delete().where(workout_sessions.c.user_id == person),
        workout_templates.delete().where(workout_templates.c.owner_user_id == person),
        exercises.delete().where(exercises.c.id.in_(own_exercises)),
        users.delete().where(users.c.id == person),
    ):
        connection.execute(statement)
    return 'deleted'
