"""Ownership-scoped exercise reads and atomic custom subtype creation."""

import base64
import hashlib
import json
from uuid import UUID

import sqlalchemy as sa

from app.db.schema import (body_parts, custom_exercises, equipment, exercise_categories,
                           exercise_equipment, exercises, provider_exercises)
from app.telemetry import operation_span


# Who to thank for a vendor's exercises. A new vendor adds one entry here.
CREDITS = {
    'open-exercises': {
        'name': 'Open Exercises Dataset', 'author': 'Laurent Wu',
        'url': 'https://github.com/laurentwu/open-exercises-dataset',
        'license': 'CC BY 4.0', 'license_url': 'https://creativecommons.org/licenses/by/4.0/',
    },
}


class InvalidExerciseInput(ValueError):
    """Input cannot represent the approved exercise contract."""


class ExerciseNotFound(ValueError):
    """The exercise does not exist for this user."""


def picture(size='small'):
    """The address of an exercise picture, or NULL. Needs an outer join to provider_exercises."""
    return (sa.literal('/pictures/') + provider_exercises.c.media_references[(0, size)].astext).label('picture')


def _visible_to(user_id):
    """Shared exercises, and the ones this user made."""
    return sa.or_(exercises.c.source_type == 'provider', sa.exists(sa.select(1).where(
        custom_exercises.c.exercise_id == exercises.c.id, custom_exercises.c.created_by_user_id == user_id)))


def exercise_detail(connection, user_id, exercise_id):
    """How to do one exercise, and everything it needs."""
    details = provider_exercises.c
    row = connection.execute(sa.select(
        exercises.c.id, exercises.c.name, exercises.c.measurement_kind, exercises.c.source_type,
        body_parts.c.name.label('body_part'), exercise_categories.c.name.label('type'),
        picture(), picture('moving').label('moving_picture'), details.instructions.label('steps'),
        details.target_muscles.label('muscles'), details.secondary_muscles.label('helper_muscles'),
        details.provider_name,
    ).select_from(exercises.join(body_parts).join(exercise_categories).outerjoin(provider_exercises)).where(
        exercises.c.id == exercise_id, exercises.c.is_active.is_(True), _visible_to(user_id),
    )).mappings().one_or_none()
    if row is None:
        raise ExerciseNotFound()
    result = dict(row)
    for key in ('steps', 'muscles', 'helper_muscles'):
        result[key] = result[key] or []
    result['credit'] = CREDITS.get(result.pop('provider_name'))
    result['equipment'] = list(connection.execute(sa.select(equipment.c.name).join(exercise_equipment).where(
        exercise_equipment.c.exercise_id == exercise_id).order_by(equipment.c.name)).scalars())
    return result


def decode_cursor(value: str | None, scope):
    """Bind keyset ordering to the normalized query, without accepting SQL."""
    if value is None:
        return None
    try:
        if len(value) > 2048:
            raise ValueError
        fields = json.loads(base64.b64decode(value, altchars=b'-_', validate=True))
        if (not isinstance(fields, list) or len(fields) != 3 or fields[0] != scope
                or not isinstance(fields[1], str) or len(fields[1]) > 200 or '\x00' in fields[1]
                or not isinstance(fields[2], str)):
            raise ValueError
        fields[1].encode('utf-8')
        return fields[1], UUID(fields[2])
    except (ValueError, TypeError, UnicodeError, RecursionError):
        raise InvalidExerciseInput() from None


def search_stored(connection, user_id, query: str, limit: int, cursor):
    """Filter private ownership in SQL before fetching any result."""
    return _stored_page(connection, user_id, query, limit, cursor, scope=query)


def browse_stored(connection, user_id, query, limit, cursor, category_id, body_part_id, source_type):
    """Bind a library cursor to the normalized query and all optional filters."""
    criteria = json.dumps([query, category_id, body_part_id, source_type], ensure_ascii=False).encode()
    # The list namespace cannot match a legacy search cursor's string scope.
    # Hashing the criteria also bounds the encoded size for long escaped names.
    scope = ['library', hashlib.sha256(criteria).hexdigest()]
    items, next_cursor, _ = _stored_page(
        connection, user_id, query, limit, decode_cursor(cursor, scope), scope=scope,
        category_id=category_id, body_part_id=body_part_id, source_type=source_type,
        include_source=True,
    )
    return {'items': items, 'next_cursor': next_cursor}


def _stored_page(connection, user_id, query, limit, cursor, *, scope,
                 category_id=None, body_part_id=None, source_type=None, include_source=False):
    """Apply visibility, filters and pagination in one bounded database query."""
    table = exercises.c
    normalized = sa.func.lower(table.name)
    columns = [table.id, table.name, normalized.label('_sort_name'), table.category_id,
               table.body_part_id, table.measurement_kind]
    if include_source:
        columns += [table.source_type, picture()]
    statement = sa.select(*columns).select_from(exercises.outerjoin(provider_exercises)).where(
        table.is_active.is_(True),
        _visible_to(user_id),
    )
    if query is not None:
        # "barbell squat" also finds "Barbell Back Squat". Other names count too.
        for word in query.replace(',', ' ').split() or [query]:
            other_name = sa.func.jsonb_array_elements_text(
                provider_exercises.c.raw_payload['other_names']).column_valued('other_name')
            statement = statement.where(sa.or_(
                normalized.contains(word, autoescape=True),
                sa.exists(sa.select(other_name).where(
                    sa.func.lower(other_name).contains(word, autoescape=True)).correlate(provider_exercises))))
    for column, value in ((table.category_id, category_id), (table.body_part_id, body_part_id),
                          (table.source_type, source_type)):
        if value is not None:
            statement = statement.where(column == value)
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
            [scope, last['_sort_name'], str(last['id'])], ensure_ascii=False,
        ).encode()).decode()
    return items, next_cursor, truncated


def _classification(connection, values):
    """Lock explicitly selected active choices and derive their compatible kind."""
    # The owner-held helper acquires both row locks without giving the runtime
    # login UPDATE privileges on classification records.
    category = connection.execute(sa.text(
        'SELECT * FROM public.usc_lock_classifications(:category, :body)'
    ), {'category': values.category_id, 'body': values.body_part_id}).mappings().one_or_none()
    if category is None:
        raise InvalidExerciseInput()
    kind = values.measurement_kind
    if category['category_name'] == 'Bodyweight':
        if kind not in {'reps', 'duration'}:
            raise InvalidExerciseInput()
    else:
        if kind is not None and kind != category['category_kind']:
            raise InvalidExerciseInput()
        kind = category['category_kind']
    return category['selected_body_id'], kind


def create_custom(connection, user_id, values):
    """Lock active choices and write base/subtype rows in one caller transaction."""
    body, kind = _classification(connection, values)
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


class ProviderClassificationConflict(ValueError):
    """A retained provider identity cannot silently change its classification."""


class ProviderReferenceNotFound(ValueError):
    """An existing inactive reference is unavailable for selection."""


def select_provider(connection, provider: str, reference, values):
    """Serialize provider identity reuse and atomically persist only allowed fields."""
    with operation_span('database') as span:
        span.set_attribute('db.system.name', 'postgresql')
        span.set_attribute('db.operation.name', 'insert')
        span.set_attribute('db.collection.name', 'provider_exercises')
        # The unique index remains the backstop. This transaction lock also avoids
        # a losing race leaving an orphan base row or overwriting historical names.
        connection.execute(sa.text(
            'SELECT pg_advisory_xact_lock(hashtextextended(:reference, 829147))'
        ), {'reference': f'{len(provider)}:{provider}{reference.provider_id}'})
        body, kind = _classification(connection, values)
        existing = connection.execute(sa.select(exercises).join(provider_exercises).where(
            provider_exercises.c.provider_name == provider,
            provider_exercises.c.provider_exercise_id == reference.provider_id,
        ).with_for_update(read=True, of=exercises)).mappings().one_or_none()
        if existing is not None:
            if not existing['is_active']:
                raise ProviderReferenceNotFound()
            if (existing['category_id'], existing['body_part_id'], existing['measurement_kind']) != (
                    values.category_id, body, kind):
                raise ProviderClassificationConflict()
            row = {key: existing[key] for key in (
                'id', 'name', 'category_id', 'body_part_id', 'measurement_kind', 'source_type')}
            created = False
        else:
            row = dict(connection.execute(exercises.insert().values(
                name=reference.name, category_id=values.category_id, body_part_id=body,
                source_type='provider', measurement_kind=kind,
            ).returning(exercises.c.id, exercises.c.name, exercises.c.category_id,
                        exercises.c.body_part_id, exercises.c.measurement_kind,
                        exercises.c.source_type)).mappings().one())
            # All optional vendor payload columns deliberately remain NULL.
            connection.execute(provider_exercises.insert().values(
                exercise_id=row['id'], provider_name=provider,
                provider_exercise_id=reference.provider_id, last_synced_at=sa.func.clock_timestamp(),
            ))
            created = True
        return {**row, 'provider': provider, 'provider_id': reference.provider_id}, created
