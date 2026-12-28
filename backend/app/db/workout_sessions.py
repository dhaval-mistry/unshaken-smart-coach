"""Ownership-scoped workout capture and recovery operations."""

import sqlalchemy as sa
from uuid import uuid5

from app.db.exercises import picture
from app.db.schema import (body_parts, custom_exercises, exercise_categories, exercises,
                           provider_exercises, session_exercises, session_sets, template_exercises,
                           template_sets, users, workout_sessions, workout_templates)


class WorkoutNotFound(ValueError):
    """The requested owned workout or source is unavailable."""


class WorkoutConflict(ValueError):
    """The current workout state conflicts with this request."""


class WorkoutAlreadyFinished(WorkoutConflict):
    """The owned workout is no longer active."""


class SetAlreadyCompleted(WorkoutConflict):
    """A completed set was resubmitted with different actuals."""


class NoCompletedSets(WorkoutConflict):
    """Partial save requires at least one completed set."""


class UnfinishedSets(WorkoutConflict):
    """Normal finish requires every set to be completed."""


class ActiveWorkoutExists(WorkoutConflict):
    """Return only the caller's active identifier for reconciliation."""
    def __init__(self, session_id):
        self.session_id = session_id


def lock_user(connection, user_id):
    """Make one user's saves take turns without delaying anyone else."""
    connection.execute(sa.select(users.c.id).where(users.c.id == user_id).with_for_update(key_share=True))


def active_workout(connection, user_id):
    """Read the caller's active workout and current ordered progress."""
    workout = connection.execute(sa.select(workout_sessions).where(
        workout_sessions.c.user_id == user_id, workout_sessions.c.status == 'in_progress',
    )).mappings().one_or_none()
    if workout is None:
        raise WorkoutNotFound()
    entries = connection.execute(sa.select(session_exercises, picture()).outerjoin(
        provider_exercises, provider_exercises.c.exercise_id == session_exercises.c.exercise_id,
    ).where(session_exercises.c.session_id == workout['id']).order_by(session_exercises.c.position)).mappings().all()
    result = dict(workout)
    result['exercises'] = []
    for entry in entries:
        item = dict(entry)
        item['sets'] = [dict(row) for row in connection.execute(sa.select(session_sets).where(
            session_sets.c.session_exercise_id == entry['id']).order_by(session_sets.c.set_number)).mappings()]
        result['exercises'].append(item)
    return result


def _usable_exercises(user_id):
    """Select exercises this user can add to a workout today."""
    return sa.select(exercises, exercise_categories.c.name.label('category_name'),
        body_parts.c.name.label('body_name')).join(exercise_categories).join(body_parts).where(
        exercises.c.is_active.is_(True),
        sa.or_(exercises.c.source_type == 'provider', sa.exists(sa.select(1).where(
            custom_exercises.c.exercise_id == exercises.c.id,
            custom_exercises.c.created_by_user_id == user_id))),
    ).with_for_update(read=True, of=exercises)


def _repeat(connection, user_id, past_id):
    """Start again with the sets done in a past workout. Exercises that are gone are left out."""
    past = connection.execute(sa.select(workout_sessions).where(
        workout_sessions.c.id == past_id, workout_sessions.c.user_id == user_id,
        workout_sessions.c.status != 'in_progress')).mappings().one_or_none()
    if past is None:
        raise WorkoutNotFound()
    done = connection.execute(sa.select(
        session_exercises.c.position, session_exercises.c.exercise_id,
        session_exercises.c.measurement_kind_snapshot, session_sets,
    ).select_from(session_exercises.join(session_sets)).where(
        session_exercises.c.session_id == past_id, session_sets.c.status == 'completed',
    ).order_by(session_exercises.c.position, session_sets.c.set_number)).mappings().all()
    usable = {item['id']: item for item in connection.execute(_usable_exercises(user_id).where(
        exercises.c.id.in_({row['exercise_id'] for row in done if row['exercise_id']}))).mappings()}
    entries = {}
    for row in done:
        if row['exercise_id'] in usable:
            entries.setdefault(row['position'], []).append(row)
    if not entries:
        raise WorkoutNotFound()
    session_id = connection.execute(workout_sessions.insert().values(
        user_id=user_id, name_snapshot=past['name_snapshot'], status='in_progress',
    ).returning(workout_sessions.c.id)).scalar_one()
    for position, sets in enumerate(entries.values(), 1):
        item = usable[sets[0]['exercise_id']]
        entry_id = connection.execute(session_exercises.insert().values(
            session_id=session_id, exercise_id=item['id'],
            exercise_source_type_snapshot=item['source_type'], name_snapshot=item['name'],
            category_snapshot=item['category_name'], body_part_snapshot=item['body_name'],
            measurement_kind_snapshot=item['measurement_kind'], position=position,
        ).returning(session_exercises.c.id)).scalar_one()
        # Old numbers make no sense if the exercise now counts something else.
        same_kind = sets[0]['measurement_kind_snapshot'] == item['measurement_kind']
        connection.execute(session_sets.insert(), [{
            'session_exercise_id': entry_id, 'set_number': number, 'status': 'pending', 'rest_seconds': row['rest_seconds'],
            'target_reps_snapshot': row['actual_reps'] if same_kind else None,
            'target_duration_seconds_snapshot': row['actual_duration_seconds'] if same_kind else None,
            'target_distance_meters_snapshot': row['actual_distance_meters'] if same_kind else None,
            'suggested_weight_snapshot': row['actual_weight'] if same_kind else None,
            'suggested_weight_unit_snapshot': row['weight_unit'] if same_kind else None,
        } for number, row in enumerate(sets, 1)])
    return {'id': session_id, 'status': 'in_progress'}


def start_workout(connection, user_id, template_id=None, name=None, past_id=None):
    """Copy a template or a past workout, or start empty, in one transaction."""
    lock_user(connection, user_id)
    active = connection.execute(sa.select(workout_sessions.c.id).where(
        workout_sessions.c.user_id == user_id, workout_sessions.c.status == 'in_progress',
    )).scalar_one_or_none()
    if active is not None:
        raise ActiveWorkoutExists(active)
    if past_id is not None:
        return _repeat(connection, user_id, past_id)
    source = None
    if template_id is not None:
        source = connection.execute(sa.select(workout_templates).where(
            workout_templates.c.id == template_id, workout_templates.c.archived_at.is_(None),
            sa.or_(workout_templates.c.template_type == 'sample',
                   workout_templates.c.owner_user_id == user_id),
        ).with_for_update(read=True)).mappings().one_or_none()
        if source is None:
            raise WorkoutNotFound()
    session_id = connection.execute(workout_sessions.insert().values(
        user_id=user_id, source_template_id=template_id,
        source_template_version=source['version'] if source else None,
        name_snapshot=source['name'] if source else name, status='in_progress',
    ).returning(workout_sessions.c.id)).scalar_one()
    if source:
        entries = connection.execute(sa.select(template_exercises, exercises,
            exercise_categories.c.name.label('category_name'), body_parts.c.name.label('body_name'))
            .join(exercises, exercises.c.id == template_exercises.c.exercise_id)
            .join(exercise_categories, exercises.c.category_id == exercise_categories.c.id)
            .join(body_parts, exercises.c.body_part_id == body_parts.c.id)
            .where(template_exercises.c.template_id == template_id)
            .order_by(template_exercises.c.position)).mappings().all()
        for entry in entries:
            exercise_id = entry['exercise_id']
            if entry['source_type'] == 'custom' and not connection.execute(sa.select(
                custom_exercises.c.exercise_id).where(custom_exercises.c.exercise_id == exercise_id,
                custom_exercises.c.created_by_user_id == user_id)).scalar_one_or_none():
                raise WorkoutNotFound()
            source_entry = entry['id']
            captured_id = connection.execute(session_exercises.insert().values(
                session_id=session_id, exercise_id=exercise_id,
                exercise_source_type_snapshot=entry['source_type'], name_snapshot=entry['name'],
                category_snapshot=entry['category_name'], body_part_snapshot=entry['body_name'],
                measurement_kind_snapshot=entry['measurement_kind'], position=entry['position'],
            ).returning(session_exercises.c.id)).scalar_one()
            targets = connection.execute(sa.select(template_sets).where(
                template_sets.c.template_exercise_id == source_entry).order_by(template_sets.c.set_number)
            ).mappings().all()
            for target in targets:
                connection.execute(session_sets.insert().values(
                    session_exercise_id=captured_id, set_number=target['set_number'],
                    target_reps_snapshot=target['target_reps'],
                    target_duration_seconds_snapshot=target['target_duration_seconds'],
                    target_distance_meters_snapshot=target['target_distance_meters'],
                    suggested_weight_snapshot=target['suggested_weight'],
                    suggested_weight_unit_snapshot=target['weight_unit'], rest_seconds=target['rest_seconds'],
                    status='pending',
                ))
    return {'id': session_id, 'status': 'in_progress'}


def _owned_active(connection, user_id, session_id):
    """Lock the parent's operation boundary before inspecting mutable draft rows."""
    lock_user(connection, user_id)
    session = connection.execute(sa.select(workout_sessions).where(
        workout_sessions.c.id == session_id, workout_sessions.c.user_id == user_id,
    ).with_for_update()).mappings().one_or_none()
    if session is None:
        raise WorkoutNotFound()
    if session['status'] != 'in_progress':
        raise WorkoutAlreadyFinished()
    return session


def append_exercise(connection, user_id, session_id, exercise_id, position, set_count):
    """Add an accessible exercise and unplanned pending sets to an active workout."""
    _owned_active(connection, user_id, session_id)
    next_position = connection.execute(sa.select(sa.func.coalesce(sa.func.max(
        session_exercises.c.position), 0) + 1).where(session_exercises.c.session_id == session_id)).scalar_one()
    if position != next_position:
        raise WorkoutConflict()
    item = connection.execute(_usable_exercises(user_id).where(
        exercises.c.id == exercise_id)).mappings().one_or_none()
    if item is None:
        raise WorkoutNotFound()
    entry_id = connection.execute(session_exercises.insert().values(
        session_id=session_id, exercise_id=exercise_id,
        exercise_source_type_snapshot=item['source_type'], name_snapshot=item['name'],
        category_snapshot=item['category_name'], body_part_snapshot=item['body_name'],
        measurement_kind_snapshot=item['measurement_kind'], position=position,
    ).returning(session_exercises.c.id)).scalar_one()
    sets = []
    for number in range(1, set_count + 1):
        set_id = connection.execute(session_sets.insert().values(
            session_exercise_id=entry_id, set_number=number, status='pending',
        ).returning(session_sets.c.id)).scalar_one()
        sets.append({'id': set_id, 'set_number': number})
    return {'id': entry_id, 'position': position, 'sets': sets}


def append_sets(connection, user_id, session_id, entry_id, operation_id, set_count):
    """Return the same deterministic set batch for a repeated operation ID."""
    _owned_active(connection, user_id, session_id)
    entry = connection.execute(sa.select(session_exercises.c.id).where(
        session_exercises.c.id == entry_id, session_exercises.c.session_id == session_id,
    ).with_for_update()).scalar_one_or_none()
    if entry is None:
        raise WorkoutNotFound()
    all_ids = [uuid5(entry_id, f'{operation_id}:{number}') for number in range(1, 102)]
    existing = connection.execute(sa.select(session_sets.c.id, session_sets.c.set_number).where(
        session_sets.c.id.in_(all_ids), session_sets.c.session_exercise_id == entry_id,
    )).mappings().all()
    if existing:
        if {row['id'] for row in existing} != set(all_ids[:set_count]):
            raise WorkoutConflict()
        return sorted((dict(row) for row in existing), key=lambda row: row['set_number'])
    start = connection.execute(sa.select(sa.func.coalesce(sa.func.max(session_sets.c.set_number), 0))
        .where(session_sets.c.session_exercise_id == entry_id)).scalar_one()
    result = []
    for index in range(set_count):
        connection.execute(session_sets.insert().values(
            id=all_ids[index], session_exercise_id=entry_id, set_number=start + index + 1,
            status='pending',
        ))
        result.append({'id': all_ids[index], 'set_number': start + index + 1})
    return result


def complete_owned_set(connection, user_id, session_id, set_id, actuals):
    """Commit one set event, preserving prior actuals on an identical retry."""
    lock_user(connection, user_id)
    row = connection.execute(sa.select(session_sets, session_exercises.c.measurement_kind_snapshot,
        workout_sessions.c.status.label('workout_status')).select_from(
        session_sets.join(session_exercises).join(workout_sessions)).where(
        session_sets.c.id == set_id, workout_sessions.c.id == session_id,
        workout_sessions.c.user_id == user_id,
    ).with_for_update(of=[session_sets, workout_sessions])).mappings().one_or_none()
    if row is None:
        raise WorkoutNotFound()
    if row['workout_status'] != 'in_progress':
        raise WorkoutAlreadyFinished()
    kind = row['measurement_kind_snapshot']
    if ((kind == 'reps') != (actuals.actual_reps is not None)
        or (kind in ('duration', 'duration_distance')) != (actuals.actual_duration_seconds is not None)
        or (kind == 'duration_distance') != (actuals.actual_distance_meters is not None)
        or (actuals.actual_weight is None) != (actuals.weight_unit is None)):
        raise ValueError('Invalid actual measurement')
    values = actuals.model_dump()
    if row['status'] == 'completed':
        if any(row[key] != value for key, value in values.items()):
            raise SetAlreadyCompleted()
        return {key: row[key] for key in ('id', 'status', *values, 'completed_at', 'rest_started_at', 'rest_seconds')}
    if row['status'] != 'pending':
        raise WorkoutConflict()
    event = connection.execute(sa.select(sa.func.clock_timestamp())).scalar_one()
    saved = connection.execute(session_sets.update().where(session_sets.c.id == set_id).values(
        **values, status='completed', completed_at=event, rest_started_at=event,
    ).returning(session_sets)).mappings().one()
    return {key: saved[key] for key in ('id', 'status', *values, 'completed_at', 'rest_started_at', 'rest_seconds')}


def remove_undone(connection, user_id, session_id, *, entry_id=None, set_id=None):
    """Delete one exercise or set the caller has not done from their active workout."""
    lock_user(connection, user_id)
    status = connection.execute(sa.select(workout_sessions.c.status).where(
        workout_sessions.c.id == session_id, workout_sessions.c.user_id == user_id,
    ).with_for_update()).scalar_one_or_none()
    if status is None:
        raise WorkoutNotFound()
    if status != 'in_progress':
        raise WorkoutAlreadyFinished()
    if set_id is not None:
        entry_id = connection.execute(sa.select(session_sets.c.session_exercise_id).join(session_exercises).where(
            session_sets.c.id == set_id, session_exercises.c.session_id == session_id)).scalar_one_or_none()
    rows = connection.execute(sa.select(session_sets.c.id, session_sets.c.status).join(session_exercises).where(
        session_exercises.c.id == entry_id, session_exercises.c.session_id == session_id)).all()
    if not rows:
        raise WorkoutNotFound()
    chosen = [row for row in rows if set_id in (None, row.id)]
    if any(row.status != 'pending' for row in chosen):
        raise SetAlreadyCompleted()
    connection.execute(session_sets.delete().where(session_sets.c.id.in_([row.id for row in chosen])))
    if len(chosen) == len(rows):
        # An exercise with no sets left has nothing to show.
        connection.execute(session_exercises.delete().where(session_exercises.c.id == entry_id))


def discard_workout(connection, user_id, session_id):
    """Delete the caller's own active workout and everything in it."""
    lock_user(connection, user_id)
    status = connection.execute(sa.select(workout_sessions.c.status).where(
        workout_sessions.c.id == session_id, workout_sessions.c.user_id == user_id,
    ).with_for_update()).scalar_one_or_none()
    if status is None:
        raise WorkoutNotFound()
    if status != 'in_progress':
        raise WorkoutAlreadyFinished()
    entries = sa.select(session_exercises.c.id).where(session_exercises.c.session_id == session_id)
    connection.execute(session_sets.delete().where(session_sets.c.session_exercise_id.in_(entries)))
    connection.execute(session_exercises.delete().where(session_exercises.c.session_id == session_id))
    connection.execute(workout_sessions.delete().where(workout_sessions.c.id == session_id))
    return {'id': session_id, 'status': 'discarded'}


def save_partial(connection, user_id, session_id):
    """Save completed work and cancel pending sets in one locked transaction."""
    lock_user(connection, user_id)
    row = connection.execute(sa.select(workout_sessions).where(
        workout_sessions.c.id == session_id, workout_sessions.c.user_id == user_id,
    ).with_for_update()).mappings().one_or_none()
    if row is None:
        raise WorkoutNotFound()
    if row['status'] not in ('in_progress', 'cancelled'):
        raise WorkoutAlreadyFinished()
    counts = connection.execute(sa.select(session_sets.c.status, sa.func.count()).select_from(
        session_sets.join(session_exercises)).where(session_exercises.c.session_id == session_id)
        .group_by(session_sets.c.status)).all()
    counts = dict(counts)
    if counts.get('completed', 0) < 1:
        raise NoCompletedSets()
    if row['status'] == 'cancelled':
        return {'id': session_id, 'status': 'cancelled', 'completed_sets': counts['completed'],
                'cancelled_sets': counts.get('cancelled', 0), 'finished_at': row['finished_at']}
    entries = sa.select(session_exercises.c.id).where(session_exercises.c.session_id == session_id)
    connection.execute(session_sets.update().where(
        session_sets.c.session_exercise_id.in_(entries), session_sets.c.status == 'pending',
    ).values(status='cancelled'))
    finished_at = connection.execute(workout_sessions.update().where(workout_sessions.c.id == session_id).values(
        status='cancelled', finished_at=sa.func.clock_timestamp(),
    ).returning(workout_sessions.c.finished_at)).scalar_one()
    return {'id': session_id, 'status': 'cancelled', 'completed_sets': counts['completed'],
            'cancelled_sets': counts.get('pending', 0), 'finished_at': finished_at}


def finish_workout(connection, user_id, session_id, values):
    """Save the finished workout and, if asked, its template together."""
    from app.db.workout_templates import TemplateConflict, TemplateNotFound, save_template, validate_plan
    if values.mode == 'save_partial':
        if values.update_template or values.target_plan is not None or values.expected_version is not None:
            raise ValueError('Partial update is unsupported')
        return save_partial(connection, user_id, session_id)
    if values.update_template and (values.target_plan is None or values.expected_version is None):
        raise ValueError('A complete target plan and version are required')
    if not values.update_template and (values.target_plan is not None or values.expected_version is not None):
        raise ValueError('Unexpected target plan')
    lock_user(connection, user_id)
    workout = connection.execute(sa.select(workout_sessions, workout_templates.c.template_type).outerjoin(
        workout_templates, workout_templates.c.id == workout_sessions.c.source_template_id).where(
        workout_sessions.c.id == session_id, workout_sessions.c.user_id == user_id,
    ).with_for_update(of=workout_sessions)).mappings().one_or_none()
    if workout is None:
        raise WorkoutNotFound()
    if workout['status'] == 'completed':
        # A repeated request reports what was saved the first time.
        return {'id': session_id, 'status': 'completed', 'template_update': workout['template_update_status']}
    if workout['status'] != 'in_progress':
        raise WorkoutAlreadyFinished()
    counts = dict(connection.execute(sa.select(session_sets.c.status, sa.func.count()).select_from(
        session_sets.join(session_exercises)).where(session_exercises.c.session_id == session_id)
        .group_by(session_sets.c.status)).all())
    if not counts or any(key != 'completed' for key in counts):
        raise UnfinishedSets()
    outcome = 'declined' if workout['source_template_id'] else 'not_applicable'
    if values.update_template:
        if workout['template_type'] != 'personal':
            raise WorkoutConflict()
        # A bad plan is the caller's mistake: report it and leave the workout active.
        validate_plan(connection, user_id, values.target_plan)
        try:
            save_template(connection, user_id, values.target_plan, workout['source_template_id'],
                          values.expected_version)
            outcome = 'applied'
        except (TemplateConflict, TemplateNotFound):
            # The template changed or was deleted meanwhile. Keep the workout.
            outcome = 'conflict'
    connection.execute(workout_sessions.update().where(workout_sessions.c.id == session_id).values(
        status='completed', finished_at=sa.func.clock_timestamp(), template_update_status=outcome,
    ))
    return {'id': session_id, 'status': 'completed', 'template_update': outcome}
