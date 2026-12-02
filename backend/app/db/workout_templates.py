"""Owner-scoped template reads and atomic personal template writes."""

import base64
import binascii
import json
from uuid import UUID

import sqlalchemy as sa

from app.db.schema import custom_exercises, exercises, template_exercises, template_sets, workout_templates


class TemplateNotFound(ValueError):
    """The template or referenced exercise is unavailable to this user."""


class TemplateConflict(ValueError):
    """An edit used a stale template version."""


class TemplateInvalid(ValueError):
    """A target does not match the exercise's effective measurement kind."""


class TemplateIncomplete(ValueError):
    """A required target is missing from an otherwise well-formed plan."""


_SUMMARY = (workout_templates.c.id, workout_templates.c.name,
            workout_templates.c.template_type, workout_templates.c.version)
_TARGET_FIELDS = ('set_number', 'target_reps', 'target_duration_seconds',
                  'target_distance_meters', 'suggested_weight', 'weight_unit')


def _visible_to(user_id):
    """Match the same owned or shared, non-archived templates as workout start."""
    return sa.and_(workout_templates.c.archived_at.is_(None),
                   sa.or_(workout_templates.c.template_type == 'sample',
                          workout_templates.c.owner_user_id == user_id))


def _encode_cursor(name, identifier):
    """Encode the last emitted name and UUID without exposing an SQL expression."""
    payload = json.dumps([name, str(identifier)], ensure_ascii=False, separators=(',', ':')).encode()
    return base64.urlsafe_b64encode(payload).decode().rstrip('=')


def _decode_cursor(value):
    """Validate the bounded, canonical template keyset cursor."""
    try:
        if not 1 <= len(value) <= 1024:
            raise ValueError()
        payload = base64.b64decode(value + '=' * (-len(value) % 4), altchars=b'-_', validate=True)
        name, identifier = json.loads(payload.decode())
        if not isinstance(name, str) or not 1 <= len(name) <= 150 or '\x00' in name:
            raise ValueError()
        identifier = UUID(identifier)
        if _encode_cursor(name, identifier) != value:
            raise ValueError()
        return name, identifier
    except (ValueError, TypeError, AttributeError, UnicodeError, binascii.Error, RecursionError):
        raise ValueError('Invalid template cursor') from None


def list_templates(connection, user_id, limit, cursor):
    """Page through visible template summaries by name and UUID."""
    name, identifier = workout_templates.c.name, workout_templates.c.id
    exercise_count = (sa.select(sa.func.count()).select_from(template_exercises)
                      .where(template_exercises.c.template_id == identifier)
                      .correlate(workout_templates).scalar_subquery())
    query = sa.select(*_SUMMARY, exercise_count.label('exercise_count')).where(_visible_to(user_id))
    if cursor is not None:
        query = query.where(sa.tuple_(name, identifier) > _decode_cursor(cursor))
    rows = connection.execute(query.order_by(name, identifier).limit(limit + 1)).mappings().all()
    next_cursor = _encode_cursor(rows[limit - 1]['name'], rows[limit - 1]['id']) if len(rows) > limit else None
    return {'items': [dict(row) for row in rows[:limit]], 'next_cursor': next_cursor}


def template_detail(connection, user_id, template_id):
    """Load the version and full plan from a single PostgreSQL statement snapshot."""
    query = sa.select(
        *_SUMMARY, template_exercises.c.position, template_exercises.c.exercise_id,
        exercises.c.name.label('exercise_name'), exercises.c.measurement_kind,
        *(template_sets.c[key] for key in _TARGET_FIELDS),
    ).select_from(workout_templates.join(template_exercises).join(exercises).join(template_sets))
    rows = connection.execute(query.where(
        workout_templates.c.id == template_id, _visible_to(user_id),
    ).order_by(template_exercises.c.position, template_sets.c.set_number)).mappings().all()
    if not rows:
        return None
    entries = {}
    for row in rows:
        entry = entries.setdefault(row['position'], {
            'exercise_id': row['exercise_id'], 'name': row['exercise_name'],
            'measurement_kind': row['measurement_kind'], 'position': row['position'], 'sets': [],
        })
        entry['sets'].append({key: row[key] for key in _TARGET_FIELDS})
    return {**{column.name: rows[0][column.name] for column in _SUMMARY},
            'exercise_count': len(entries), 'exercises': list(entries.values())}


def validate_plan(connection, user_id, plan):
    """Check accessible exercise references and measurement compatibility."""
    positions = set()
    for entry in plan.exercises:
        if entry.position in positions:
            raise TemplateInvalid()
        positions.add(entry.position)
        item = connection.execute(sa.select(exercises.c.measurement_kind).where(
            exercises.c.id == entry.exercise_id, exercises.c.is_active.is_(True),
            sa.or_(exercises.c.source_type == 'provider', sa.exists(sa.select(1).where(
                custom_exercises.c.exercise_id == exercises.c.id,
                custom_exercises.c.created_by_user_id == user_id))),
        ).with_for_update(read=True)).scalar_one_or_none()
        if item is None:
            raise TemplateNotFound()
        numbers = set()
        for target in entry.sets:
            if target.set_number in numbers:
                raise TemplateInvalid()
            numbers.add(target.set_number)
            if ((item != 'reps' and target.target_reps is not None)
                or (item == 'reps' and (target.target_duration_seconds is not None or target.target_distance_meters is not None))
                or (item == 'duration' and target.target_distance_meters is not None)
                or (item != 'duration_distance' and target.target_distance_meters is not None)
                or ((target.suggested_weight is None) != (target.weight_unit is None))):
                raise TemplateInvalid()
            if ((item == 'reps' and target.target_reps is None)
                or (item in ('duration', 'duration_distance') and target.target_duration_seconds is None)
                or (item == 'duration_distance' and target.target_distance_meters is None)):
                raise TemplateIncomplete()



def save_template(connection, user_id, plan, template_id=None):
    """Validate the complete plan and replace its rows in the caller transaction."""
    connection.exec_driver_sql('SELECT pg_advisory_xact_lock(746231901)')
    current = None
    if template_id is not None:
        current = connection.execute(sa.select(workout_templates).where(
            workout_templates.c.id == template_id,
            workout_templates.c.owner_user_id == user_id,
            workout_templates.c.template_type == 'personal',
            workout_templates.c.archived_at.is_(None),
        ).with_for_update()).mappings().one_or_none()
        if current is None:
            raise TemplateNotFound()
        if current['version'] != plan.expected_version:
            raise TemplateConflict()
    validate_plan(connection, user_id, plan)
    if current is None:
        row = connection.execute(workout_templates.insert().values(
            owner_user_id=user_id, template_type='personal', name=plan.name,
        ).returning(workout_templates.c.id, workout_templates.c.version)).one()
        template_id, version = row
    else:
        connection.execute(template_exercises.delete().where(template_exercises.c.template_id == template_id))
        version = current['version'] + 1
        connection.execute(workout_templates.update().where(workout_templates.c.id == template_id).values(
            name=plan.name, version=version, updated_at=sa.func.clock_timestamp(),
        ))
    for entry in plan.exercises:
        entry_id = connection.execute(template_exercises.insert().values(
            template_id=template_id, exercise_id=entry.exercise_id, position=entry.position,
        ).returning(template_exercises.c.id)).scalar_one()
        for target in entry.sets:
            values = target.model_dump(exclude_none=True)
            connection.execute(template_sets.insert().values(template_exercise_id=entry_id, **values))
    return {'id': template_id, 'version': version, 'exercise_count': len(plan.exercises)}
