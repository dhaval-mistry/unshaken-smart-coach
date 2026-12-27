"""Ownership-scoped workout capture and recovery operations."""

import sqlalchemy as sa
from uuid import uuid5
import hashlib
import json
from decimal import Decimal

from app.db.operations import seal_starting_plan
from app.db.schema import (body_parts, custom_exercises, exercise_categories, exercises,
                           session_exercises, session_sets, template_exercises, workout_template_update_candidates,
                           template_sets, workout_sessions, workout_templates)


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


def active_workout(connection, user_id):
    """Recover the caller's stored snapshot and current ordered progress."""
    workout = connection.execute(sa.select(workout_sessions).where(
        workout_sessions.c.user_id == user_id, workout_sessions.c.status == 'in_progress',
    )).mappings().one_or_none()
    if workout is None:
        raise WorkoutNotFound()
    entries = connection.execute(sa.select(session_exercises).where(
        session_exercises.c.session_id == workout['id']).order_by(session_exercises.c.position)).mappings().all()
    result = dict(workout)
    result['exercises'] = []
    for entry in entries:
        item = dict(entry)
        item['sets'] = [dict(row) for row in connection.execute(sa.select(session_sets).where(
            session_sets.c.session_exercise_id == entry['id']).order_by(session_sets.c.set_number)).mappings()]
        result['exercises'].append(item)
    return result


def start_workout(connection, user_id, template_id=None, name=None):
    """Capture a template or sealed empty ad-hoc plan in one transaction."""
    connection.exec_driver_sql('SELECT pg_advisory_xact_lock(746231901)')
    active = connection.execute(sa.select(workout_sessions.c.id).where(
        workout_sessions.c.user_id == user_id, workout_sessions.c.status == 'in_progress',
    )).scalar_one_or_none()
    if active is not None:
        raise ActiveWorkoutExists(active)
    source = None
    if template_id is not None:
        source = connection.execute(sa.select(workout_templates).where(
            workout_templates.c.id == template_id, workout_templates.c.archived_at.is_(None),
            sa.or_(workout_templates.c.template_type == 'sample',
                   workout_templates.c.owner_user_id == user_id),
        ).with_for_update()).mappings().one_or_none()
        if source is None:
            raise WorkoutNotFound()
    session_id = connection.execute(workout_sessions.insert().values(
        user_id=user_id, source_template_id=template_id, source_template_id_snapshot=template_id,
        source_template_type_snapshot=source['template_type'] if source else None,
        source_template_version=source['version'] if source else None,
        name_snapshot=source['name'] if source else name, status='in_progress',
        template_update_status='pending' if source else 'not_applicable',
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
                session_id=session_id, exercise_id=exercise_id, exercise_id_snapshot=exercise_id,
                exercise_source_type_snapshot=entry['source_type'], source_template_exercise_id=source_entry,
                source_template_exercise_id_snapshot=source_entry, name_snapshot=entry['name'],
                category_snapshot=entry['category_name'], body_part_snapshot=entry['body_name'],
                measurement_kind_snapshot=entry['measurement_kind'], position=entry['position'],
            ).returning(session_exercises.c.id)).scalar_one()
            targets = connection.execute(sa.select(template_sets).where(
                template_sets.c.template_exercise_id == source_entry).order_by(template_sets.c.set_number)
            ).mappings().all()
            for target in targets:
                connection.execute(session_sets.insert().values(
                    session_exercise_id=captured_id, source_template_set_id=target['id'],
                    source_template_set_id_snapshot=target['id'], set_number=target['set_number'],
                    target_reps_snapshot=target['target_reps'],
                    target_duration_seconds_snapshot=target['target_duration_seconds'],
                    target_distance_meters_snapshot=target['target_distance_meters'],
                    suggested_weight_snapshot=target['suggested_weight'],
                    suggested_weight_unit_snapshot=target['weight_unit'], rest_seconds=target['rest_seconds'],
                    status='pending', was_in_starting_plan=True,
                ))
    seal_starting_plan(connection, session_id)
    return {'id': session_id, 'status': 'in_progress'}


def _owned_adhoc(connection, user_id, session_id):
    """Lock the parent's operation boundary before inspecting mutable draft rows."""
    connection.exec_driver_sql('SELECT pg_advisory_xact_lock(746231901)')
    session = connection.execute(sa.select(workout_sessions).where(
        workout_sessions.c.id == session_id, workout_sessions.c.user_id == user_id,
    ).with_for_update()).mappings().one_or_none()
    if session is None:
        raise WorkoutNotFound()
    if session['status'] != 'in_progress':
        raise WorkoutAlreadyFinished()
    if session['source_template_id_snapshot'] is not None:
        raise WorkoutConflict()
    return session


def append_exercise(connection, user_id, session_id, exercise_id, position, set_count):
    """Add an accessible exercise and unplanned pending sets to an ad-hoc draft."""
    _owned_adhoc(connection, user_id, session_id)
    next_position = connection.execute(sa.select(sa.func.coalesce(sa.func.max(
        session_exercises.c.position), 0) + 1).where(session_exercises.c.session_id == session_id)).scalar_one()
    if position != next_position:
        raise WorkoutConflict()
    item = connection.execute(sa.select(exercises, exercise_categories.c.name.label('category_name'),
        body_parts.c.name.label('body_name')).join(exercise_categories).join(body_parts).where(
        exercises.c.id == exercise_id, exercises.c.is_active.is_(True),
        sa.or_(exercises.c.source_type == 'provider', sa.exists(sa.select(1).where(
            custom_exercises.c.exercise_id == exercises.c.id,
            custom_exercises.c.created_by_user_id == user_id))),
    ).with_for_update(read=True)).mappings().one_or_none()
    if item is None:
        raise WorkoutNotFound()
    entry_id = connection.execute(session_exercises.insert().values(
        session_id=session_id, exercise_id=exercise_id, exercise_id_snapshot=exercise_id,
        exercise_source_type_snapshot=item['source_type'], name_snapshot=item['name'],
        category_snapshot=item['category_name'], body_part_snapshot=item['body_name'],
        measurement_kind_snapshot=item['measurement_kind'], position=position,
    ).returning(session_exercises.c.id)).scalar_one()
    sets = []
    for number in range(1, set_count + 1):
        set_id = connection.execute(session_sets.insert().values(
            session_exercise_id=entry_id, set_number=number, status='pending',
            was_in_starting_plan=False,
        ).returning(session_sets.c.id)).scalar_one()
        sets.append({'id': set_id, 'set_number': number})
    return {'id': entry_id, 'position': position, 'sets': sets}


def append_sets(connection, user_id, session_id, entry_id, operation_id, set_count):
    """Return the same deterministic set batch for a repeated operation ID."""
    _owned_adhoc(connection, user_id, session_id)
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
            status='pending', was_in_starting_plan=False,
        ))
        result.append({'id': all_ids[index], 'set_number': start + index + 1})
    return result


def complete_owned_set(connection, user_id, session_id, set_id, actuals):
    """Commit one set event, preserving prior actuals on an identical retry."""
    connection.exec_driver_sql('SELECT pg_advisory_xact_lock(746231901)')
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


def verify_active_owner(connection, user_id, session_id):
    """Resolve the active owner on the normal writer before privileged discard."""
    row = connection.execute(sa.select(workout_sessions.c.status).where(
        workout_sessions.c.id == session_id, workout_sessions.c.user_id == user_id,
    )).scalar_one_or_none()
    if row is None:
        raise WorkoutNotFound()
    if row != 'in_progress':
        raise WorkoutAlreadyFinished()
    return user_id


def save_partial(connection, user_id, session_id):
    """Save completed work and cancel pending sets in one locked transaction."""
    from app.db.operations import save_cancelled_session
    connection.exec_driver_sql('SELECT pg_advisory_xact_lock(746231901)')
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
    saved = save_cancelled_session(connection, session_id, user_id)
    return {'id': session_id, 'status': 'cancelled', 'completed_sets': counts['completed'],
            'cancelled_sets': counts.get('pending', 0), 'finished_at': saved['finished_at']}


def candidate_fingerprint(version, plan):
    """Create a stable nonsecret comparison of the exact submitted update intent."""
    payload = json.dumps({'version': version, 'plan': plan}, sort_keys=True, separators=(',', ':'), ensure_ascii=False)
    if len(payload.encode('utf-8')) > 262144:
        raise ValueError('Target plan is too large')
    return hashlib.sha256(payload.encode('utf-8')).digest()


def canonical_plan(plan):
    """Serialize exact decimal quantities in a deterministic three-place form."""
    values = plan.model_dump(mode='json')
    for entry, submitted_entry in zip(values['exercises'], plan.exercises, strict=True):
        for target, submitted_target in zip(entry['sets'], submitted_entry.sets, strict=True):
            # Before planned rest was configurable, this key never appeared
            # in persisted candidates or the bytes used to fingerprint them.
            if 'rest_seconds' not in submitted_target.model_fields_set:
                del target['rest_seconds']
            for key in ('target_distance_meters', 'suggested_weight'):
                if target[key] is not None:
                    target[key] = format(Decimal(target[key]).quantize(Decimal('0.001')), 'f')
    return values


def finish_workout(connection, user_id, session_id, values):
    """Commit finished history and its immutable update candidate together."""
    from app.db.workout_templates import validate_plan
    connection.exec_driver_sql('SELECT pg_advisory_xact_lock(746231901)')
    workout = connection.execute(sa.select(workout_sessions).where(
        workout_sessions.c.id == session_id, workout_sessions.c.user_id == user_id,
    ).with_for_update()).mappings().one_or_none()
    if workout is None:
        raise WorkoutNotFound()
    if values.mode == 'save_partial':
        if values.update_template or values.target_plan is not None or values.expected_version is not None:
            raise ValueError('Partial update is unsupported')
        return save_partial(connection, user_id, session_id)
    if values.update_template and (values.target_plan is None or values.expected_version is None):
        raise ValueError('A complete target plan and version are required')
    if not values.update_template and (values.target_plan is not None or values.expected_version is not None):
        raise ValueError('Unexpected target plan')
    plan_json = canonical_plan(values.target_plan) if values.target_plan else None
    fingerprint = candidate_fingerprint(values.expected_version, plan_json) if values.update_template else None
    if workout['status'] == 'completed':
        if bool(workout['template_update_requested']) != values.update_template:
            raise WorkoutConflict()
        if values.update_template:
            previous = connection.execute(sa.select(workout_template_update_candidates).where(
                workout_template_update_candidates.c.session_id == session_id)).mappings().one_or_none()
            if previous is None or previous['request_fingerprint'] != fingerprint:
                raise WorkoutConflict()
        return {'id': session_id, 'status': 'completed', 'template_update': workout['template_update_status']}
    if workout['status'] != 'in_progress':
        raise WorkoutAlreadyFinished()
    counts = dict(connection.execute(sa.select(session_sets.c.status, sa.func.count()).select_from(
        session_sets.join(session_exercises)).where(session_exercises.c.session_id == session_id)
        .group_by(session_sets.c.status)).all())
    if not counts or counts.get('completed', 0) < 1 or any(key != 'completed' for key in counts):
        raise UnfinishedSets()
    if values.update_template:
        if (workout['source_template_type_snapshot'] != 'personal' or plan_json is None
            or values.expected_version != workout['source_template_version']):
            raise WorkoutConflict()
        validate_plan(connection, user_id, values.target_plan)
    status = 'pending' if values.update_template else ('declined' if workout['source_template_id_snapshot'] else 'not_applicable')
    connection.execute(workout_sessions.update().where(workout_sessions.c.id == session_id).values(
        status='completed', finished_at=sa.func.clock_timestamp(),
        template_update_requested=values.update_template if workout['source_template_id_snapshot'] else None,
        template_update_status=status,
    ))
    if values.update_template:
        connection.execute(workout_template_update_candidates.insert().values(
            session_id=session_id, expected_source_version=values.expected_version,
            target_plan=plan_json, request_fingerprint=fingerprint,
        ))
    return {'id': session_id, 'status': 'completed', 'template_update': status}


def recover_template_update(connection, session_id, user_id=None):
    """Apply a persisted update exactly once or record a durable source conflict."""
    from app.api.workout_templates import Replacement
    from app.db.workout_templates import TemplateConflict, TemplateInvalid, TemplateNotFound, save_template
    connection.exec_driver_sql('SELECT pg_advisory_xact_lock(746231901)')
    query = sa.select(workout_sessions).where(workout_sessions.c.id == session_id)
    if user_id is not None:
        query = query.where(workout_sessions.c.user_id == user_id)
    workout = connection.execute(query.with_for_update()).mappings().one_or_none()
    if workout is None:
        raise WorkoutNotFound()
    if workout['template_update_status'] != 'pending' or workout['status'] != 'completed':
        return {'id': session_id, 'status': workout['status'], 'template_update': workout['template_update_status']}
    candidate = connection.execute(sa.select(workout_template_update_candidates).where(
        workout_template_update_candidates.c.session_id == session_id)).mappings().one()
    try:
        plan = Replacement.model_validate(dict(candidate['target_plan'], expected_version=candidate['expected_source_version']))
        if workout['source_template_id'] is None:
            raise TemplateNotFound()
        save_template(connection, workout['user_id'], plan, workout['source_template_id'])
    except (TemplateConflict, TemplateInvalid, TemplateNotFound):
        connection.execute(workout_sessions.update().where(workout_sessions.c.id == session_id)
                           .values(template_update_status='conflict'))
        outcome = 'conflict'
    else:
        connection.execute(workout_sessions.update().where(workout_sessions.c.id == session_id).values(
            template_update_status='applied', applied_template_id=workout['source_template_id'],
            applied_template_id_snapshot=workout['source_template_id_snapshot'],
            template_updated_at=sa.func.clock_timestamp(),
        ))
        outcome = 'applied'
    return {'id': session_id, 'status': 'completed', 'template_update': outcome}
