"""Atomic personal template writes with verified exercise ownership."""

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
