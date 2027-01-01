"""Owner-scoped template reads and atomic personal template writes."""

import sqlalchemy as sa

from app.db.exercises import picture
from app.db.schema import (custom_exercises, exercises, provider_exercises, template_exercises, template_sets,
                           workout_sessions, workout_templates)
from app.db.workout_sessions import lock_user
from app.template_cursor import decode_template_cursor, encode_template_cursor


class TemplateNotFound(ValueError):
    """The template or referenced exercise is unavailable to this user."""


class TemplateConflict(ValueError):
    """An edit used a stale template version, or an order that misses a template."""


class TemplateInvalid(ValueError):
    """A target does not match the exercise's effective measurement kind."""


class TemplateIncomplete(ValueError):
    """A required target is missing from an otherwise well-formed plan."""


_SUMMARY = (workout_templates.c.id, workout_templates.c.name,
            workout_templates.c.template_type, workout_templates.c.version)
_TARGET_FIELDS = ('set_number', 'target_reps', 'target_duration_seconds',
                  'target_distance_meters', 'suggested_weight', 'weight_unit', 'rest_seconds')


def _visible_to(user_id):
    """Match the same owned or shared, non-archived templates as workout start."""
    return sa.and_(workout_templates.c.archived_at.is_(None),
                   sa.or_(workout_templates.c.template_type == 'sample',
                          workout_templates.c.owner_user_id == user_id))


def list_templates(connection, user_id, limit, cursor):
    """Page through visible template summaries in the person's own order."""
    identifier = workout_templates.c.id
    order = (workout_templates.c.position, workout_templates.c.name, identifier)
    exercise_count = (sa.select(sa.func.count()).select_from(template_exercises)
                      .where(template_exercises.c.template_id == identifier)
                      .correlate(workout_templates).scalar_subquery())
    query = sa.select(*_SUMMARY, workout_templates.c.position, exercise_count.label('exercise_count')).where(_visible_to(user_id))
    if cursor is not None:
        query = query.where(sa.tuple_(*order) > decode_template_cursor(cursor))
    rows = connection.execute(query.order_by(*order).limit(limit + 1)).mappings().all()
    last = rows[limit - 1] if len(rows) > limit else None
    next_cursor = encode_template_cursor(last['position'], last['name'], last['id']) if last else None
    return {'items': [dict(row) for row in rows[:limit]], 'next_cursor': next_cursor}


def template_detail(connection, user_id, template_id):
    """Load the version and full plan from a single PostgreSQL statement snapshot."""
    query = sa.select(
        *_SUMMARY, template_exercises.c.position, template_exercises.c.exercise_id,
        exercises.c.name.label('exercise_name'), exercises.c.measurement_kind, picture(),
        *(template_sets.c[key] for key in _TARGET_FIELDS),
    ).select_from(workout_templates.join(template_exercises).join(exercises).join(template_sets)
                  .outerjoin(provider_exercises, provider_exercises.c.exercise_id == exercises.c.id))
    rows = connection.execute(query.where(
        workout_templates.c.id == template_id, _visible_to(user_id),
    ).order_by(template_exercises.c.position, template_sets.c.set_number)).mappings().all()
    if not rows:
        return None
    entries = {}
    for row in rows:
        entry = entries.setdefault(row['position'], {
            'exercise_id': row['exercise_id'], 'name': row['exercise_name'],
            'picture': row['picture'], 'measurement_kind': row['measurement_kind'], 'position': row['position'], 'sets': [],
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



def hide_template(connection, user_id, template_id):
    """Soft delete one owned personal template without touching its workouts."""
    lock_user(connection, user_id)
    hidden = connection.execute(workout_templates.update().where(
        workout_templates.c.id == template_id,
        workout_templates.c.owner_user_id == user_id,
        workout_templates.c.template_type == 'personal',
        workout_templates.c.archived_at.is_(None),
    ).values(archived_at=sa.func.clock_timestamp())
     .returning(workout_templates.c.id)).scalar_one_or_none()
    if hidden is None:
        raise TemplateNotFound()


def next_template(connection, user_id):
    """Find the own template after the last one finished. Basic templates and other workouts don't count."""
    template, workout = workout_templates.c, workout_sessions.c
    place = (template.position, template.name, template.id)
    mine = sa.and_(template.owner_user_id == user_id, template.template_type == 'personal')
    finished = sa.and_(workout.user_id == user_id, workout.status == 'completed')
    last = connection.execute(sa.select(*place, template.archived_at).join(workout_sessions, workout.source_template_id == template.id)
                              .where(mine, finished).order_by(workout.finished_at.desc(), workout.id.desc()).limit(1)).one_or_none()
    exercise_count = (sa.select(sa.func.count()).select_from(template_exercises)
                      .where(template_exercises.c.template_id == template.id).correlate(workout_templates).scalar_subquery())
    last_done = (sa.select(sa.func.max(workout.started_at)).where(finished, workout.source_template_id == template.id)
                 .correlate(workout_templates).scalar_subquery())
    query = sa.select(*_SUMMARY, exercise_count.label('exercise_count'), last_done.label('last_done_at')).where(
        mine, template.archived_at.is_(None))
    # The ones after the last come first. When there are none, it starts again from the top.
    after = []
    if last:
        # A deleted template keeps its number. After a new order, the one that now has that number comes next.
        later = (sa.tuple_(*place) > tuple(last)[:3]) if last.archived_at is None else template.position >= last.position
        after = [sa.case((later, 0), else_=1)]
    row = connection.execute(query.order_by(*after, *place).limit(1)).mappings().one_or_none()
    if row is None:
        return {'template': None, 'last_done_at': None}
    return {'template': dict(row), 'last_done_at': row['last_done_at']}


def order_templates(connection, user_id, template_ids):
    """Save the order of all the person's own templates. The plans and versions stay as they are."""
    lock_user(connection, user_id)
    template = workout_templates.c
    mine = sa.and_(template.owner_user_id == user_id, template.template_type == 'personal', template.archived_at.is_(None))
    if sorted(template_ids) != sorted(connection.execute(sa.select(template.id).where(mine)).scalars()):
        raise TemplateConflict()
    places = {identifier: place for place, identifier in enumerate(template_ids, 1)}
    connection.execute(workout_templates.update().where(mine).values(
        position=sa.case(places, value=template.id), updated_at=template.updated_at))


def save_template(connection, user_id, plan, template_id=None, expected_version=None):
    """Validate the complete plan and replace its rows in the caller transaction."""
    lock_user(connection, user_id)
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
        if current['version'] != expected_version:
            raise TemplateConflict()
    validate_plan(connection, user_id, plan)
    if current is None:
        last = connection.execute(sa.select(sa.func.coalesce(sa.func.max(workout_templates.c.position), 0)).where(
            workout_templates.c.owner_user_id == user_id)).scalar_one()
        row = connection.execute(workout_templates.insert().values(
            owner_user_id=user_id, template_type='personal', name=plan.name, position=last + 1,
        ).returning(workout_templates.c.id, workout_templates.c.version)).one()
        template_id, version = row
    else:
        connection.execute(template_exercises.delete().where(template_exercises.c.template_id == template_id))
        version = current['version'] + 1
        connection.execute(workout_templates.update().where(workout_templates.c.id == template_id).values(
            name=plan.name, version=version,
        ))
    for entry in plan.exercises:
        entry_id = connection.execute(template_exercises.insert().values(
            template_id=template_id, exercise_id=entry.exercise_id, position=entry.position,
        ).returning(template_exercises.c.id)).scalar_one()
        for target in entry.sets:
            values = target.model_dump(exclude_none=True)
            connection.execute(template_sets.insert().values(template_exercise_id=entry_id, **values))
    return {'id': template_id, 'version': version, 'exercise_count': len(plan.exercises)}
