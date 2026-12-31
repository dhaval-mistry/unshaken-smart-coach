"""One person's body numbers by day, always in kg and cm."""

import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.engine import Connection

from app.db.schema import BODY_NUMBERS, body_entries, users

_ENTRY = tuple(body_entries.c[name] for name in ('measured_on', *BODY_NUMBERS))
_MY_BODY = (users.c.preferred_weight_unit, users.c.length_unit, users.c.height_cm, users.c.target_weight_kg)


def read_progress(connection: Connection, user_id) -> dict:
    """Return the units, height and target, and every saved day, oldest first."""
    my_body = connection.execute(sa.select(*_MY_BODY).where(users.c.id == user_id)).mappings().one()
    entries = connection.execute(
        sa.select(*_ENTRY).where(body_entries.c.user_id == user_id).order_by(body_entries.c.measured_on)
    ).mappings()
    return {'my_body': dict(my_body), 'entries': [dict(row) for row in entries]}


def save_my_body(connection: Connection, user_id, values: dict) -> dict:
    """Save the units, height and target together."""
    return dict(connection.execute(
        users.update().where(users.c.id == user_id).values(**values).returning(*_MY_BODY)
    ).mappings().one())


def save_entry(connection: Connection, user_id, measured_on, numbers: dict) -> dict:
    """Save a day. If the day is there already, the new numbers replace all of it."""
    statement = insert(body_entries).values(user_id=user_id, measured_on=measured_on, **numbers)
    return dict(connection.execute(statement.on_conflict_do_update(
        index_elements=[body_entries.c.user_id, body_entries.c.measured_on],
        set_={**{name: statement.excluded[name] for name in BODY_NUMBERS}, 'updated_at': sa.func.clock_timestamp()},
    ).returning(*_ENTRY)).mappings().one())


def delete_entry(connection: Connection, user_id, measured_on) -> bool:
    """Delete a day for good. False means there was none."""
    return connection.execute(body_entries.delete().where(
        body_entries.c.user_id == user_id, body_entries.c.measured_on == measured_on,
    )).rowcount == 1
