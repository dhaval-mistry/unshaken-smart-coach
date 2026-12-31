"""Everyone who has registered, for the owner only."""

import sqlalchemy as sa
from sqlalchemy.engine import Connection

from app.db.schema import user_identities, users


def list_people(connection: Connection, caller) -> list[dict]:
    """Return each person's name, email and dates, newest first. Never their workouts."""
    user, identity = users.c, user_identities.c
    rows = connection.execute(
        sa.select(
            user.display_name, identity.email_at_login.label('email'),
            user.created_at.label('joined_at'), identity.last_login_at.label('last_sign_in_at'),
            (user.id == caller).label('is_you'),
        ).join(user_identities, identity.user_id == user.id)
        .where(identity.provider == 'google')
        .order_by(user.created_at.desc(), user.id)
    ).mappings()
    return [dict(row) for row in rows]
