"""Ownership-scoped exercise reads and atomic custom subtype creation."""

import base64
import json
from uuid import UUID

import sqlalchemy as sa

from app.db.schema import body_parts, custom_exercises, exercise_categories, exercises
from app.telemetry import operation_span


class InvalidExerciseInput(ValueError):
    """Input cannot represent the approved exercise contract."""


def decode_cursor(value: str | None, query: str):
    """Bind keyset ordering to the normalized query, without accepting SQL."""
    if value is None:
        return None
    try:
        if len(value) > 2048:
            raise ValueError
        fields = json.loads(base64.b64decode(value, altchars=b'-_', validate=True))
        if (not isinstance(fields, list) or len(fields) != 3 or fields[0] != query
                or not isinstance(fields[1], str) or len(fields[1]) > 200
                or not isinstance(fields[2], str)):
            raise ValueError
        return fields[1], UUID(fields[2])
    except (ValueError, TypeError, UnicodeError):
        raise InvalidExerciseInput() from None


def search_stored(connection, user_id, query: str, limit: int, cursor):
    """Filter private ownership in SQL before fetching any result."""
    table, owner = exercises.c, custom_exercises.c
    normalized = sa.func.lower(table.name)
    statement = sa.select(table.id, table.name, normalized.label('_sort_name'), table.category_id, table.body_part_id,
                          table.measurement_kind).where(
        table.is_active.is_(True), normalized.contains(query, autoescape=True),
        sa.or_(table.source_type == 'provider', sa.exists(sa.select(1).where(
            owner.exercise_id == table.id, owner.created_by_user_id == user_id))),
    )
    if cursor:
        statement = statement.where(sa.tuple_(normalized, table.id) > sa.tuple_(*cursor))
    with operation_span('database') as span:
        span.set_attribute('db.system.name', 'postgresql')
        span.set_attribute('db.operation.name', 'select')
        span.set_attribute('db.collection.name', 'exercises')
        rows = connection.execute(statement.order_by(normalized, table.id).limit(limit + 1)).mappings().all()
    truncated = len(rows) > limit
    items = [{key: value for key, value in dict(row, source='stored').items()
              if key != '_sort_name'} for row in rows[:limit]]
    next_cursor = None
    if truncated:
        last = rows[limit - 1]
        next_cursor = base64.urlsafe_b64encode(json.dumps(
            [query, last['_sort_name'], str(last['id'])], ensure_ascii=False,
        ).encode()).decode()
    return items, next_cursor, truncated


def create_custom(connection, user_id, values):
    """Lock active choices and write base/subtype rows in one caller transaction."""
    category = connection.execute(sa.select(exercise_categories).where(
        exercise_categories.c.id == values.category_id,
        exercise_categories.c.is_active.is_(True),
    ).with_for_update(read=True)).mappings().one_or_none()
    # None is a real active master row, never a null or omitted classification.
    body = connection.execute(sa.select(body_parts.c.id).where(
        body_parts.c.id == values.body_part_id, body_parts.c.is_active.is_(True),
    ).with_for_update(read=True)).scalar_one_or_none()
    if category is None or body is None:
        raise InvalidExerciseInput()
    kind = values.measurement_kind
    if category['name'] == 'Bodyweight':
        if kind not in {'reps', 'duration'}:
            raise InvalidExerciseInput()
    else:
        if kind is not None and kind != category['measurement_kind']:
            raise InvalidExerciseInput()
        kind = category['measurement_kind']
    with operation_span('database') as span:
        span.set_attribute('db.system.name', 'postgresql')
        span.set_attribute('db.operation.name', 'insert')
        span.set_attribute('db.collection.name', 'exercises')
        row = connection.execute(exercises.insert().values(
            name=values.name, category_id=values.category_id, body_part_id=body,
            source_type='custom', measurement_kind=kind,
        ).returning(exercises.c.id, exercises.c.name, exercises.c.category_id,
                    exercises.c.body_part_id, exercises.c.measurement_kind,
                    exercises.c.source_type)).mappings().one()
        connection.execute(custom_exercises.insert().values(
            exercise_id=row['id'], created_by_user_id=user_id,
        ))
    return dict(row)
