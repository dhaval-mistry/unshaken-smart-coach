"""Read immutable, owner-scoped workout history and set occurrences."""

import base64
import binascii
import json
from datetime import datetime
from decimal import Decimal
from uuid import UUID

import sqlalchemy as sa

from app.db.exercises import picture
from app.db.schema import provider_exercises, session_exercises, session_sets, workout_sessions

_TERMINAL = ('completed', 'cancelled')
_LB_PER_KG = Decimal('2.20462')


def decode_cursor(value):
    """Validate a bounded opaque timestamp/UUID keyset cursor."""
    if value is None:
        return None
    try:
        if len(value) > 256:
            raise ValueError()
        payload = json.loads(base64.b64decode(value + '=' * (-len(value) % 4), altchars=b'-_', validate=True))
        if not isinstance(payload, list) or len(payload) != 2:
            raise ValueError()
        timestamp = datetime.fromisoformat(payload[0])
        if timestamp.utcoffset() is None:
            raise ValueError()
        return timestamp, UUID(payload[1])
    except (ValueError, TypeError, KeyError, OverflowError, UnicodeError, binascii.Error):
        raise ValueError('Invalid cursor') from None


def encode_cursor(timestamp, identifier):
    """Encode the last emitted unique ordering key."""
    payload = json.dumps([timestamp.isoformat(), str(identifier)], separators=(',', ':')).encode()
    return base64.urlsafe_b64encode(payload).decode().rstrip('=')


def _page(connection, query, timestamp, identifier, limit, cursor):
    """Apply exclusive descending keyset pagination with a one-row lookahead."""
    if cursor:
        time_value, id_value = decode_cursor(cursor)
        query = query.where(sa.tuple_(timestamp, identifier) < sa.tuple_(time_value, id_value))
    rows = connection.execute(query.order_by(timestamp.desc(), identifier.desc()).limit(limit + 1)).mappings().all()
    next_cursor = encode_cursor(rows[limit - 1][timestamp.name], rows[limit - 1][identifier.name]) if len(rows) > limit else None
    return {'items': [dict(row) for row in rows[:limit]], 'next_cursor': next_cursor}


def _strength(done):
    """Rank a set: the heaviest weight, then the most reps, then the longest time."""
    weight = (done['actual_weight'] or 0) * (_LB_PER_KG if done['weight_unit'] == 'kg' else 1)
    return weight, done['actual_reps'] or 0, done['actual_duration_seconds'] or 0


def _total_weight(sets):
    """Add up weight times reps. Pounds and kilograms stay apart."""
    totals = {}
    for done in sets:
        if done['actual_weight'] and done['actual_reps']:
            unit = done['weight_unit']
            totals[unit] = totals.get(unit, 0) + done['actual_weight'] * done['actual_reps']
    return [{'weight': totals[unit], 'unit': unit} for unit in sorted(totals, reverse=True)]


def list_history(connection, user_id, limit, cursor):
    """List only this user's retained sessions in stable terminal-time order, with what was done."""
    columns = [workout_sessions.c.id, workout_sessions.c.name_snapshot, workout_sessions.c.status,
               workout_sessions.c.started_at, workout_sessions.c.finished_at,
               workout_sessions.c.source_template_id,
               workout_sessions.c.source_template_version]
    query = sa.select(*columns).where(workout_sessions.c.user_id == user_id,
                                     workout_sessions.c.status.in_(_TERMINAL))
    page = _page(connection, query, workout_sessions.c.finished_at, workout_sessions.c.id, limit, cursor)
    done = connection.execute(sa.select(
        session_exercises.c.session_id, session_exercises.c.id.label('entry_id'), session_exercises.c.name_snapshot,
        session_sets.c.actual_reps, session_sets.c.actual_duration_seconds, session_sets.c.actual_distance_meters,
        session_sets.c.actual_weight, session_sets.c.weight_unit,
    ).select_from(session_exercises.join(session_sets)).where(
        session_exercises.c.session_id.in_([item['id'] for item in page['items']]), session_sets.c.status == 'completed',
    ).order_by(session_exercises.c.position, session_sets.c.set_number)).mappings().all()
    for item in page['items']:
        entries = {}
        for row in done:
            if row['session_id'] == item['id']:
                entries.setdefault(row['entry_id'], []).append(row)
        item['exercises'] = [{'name_snapshot': sets[0]['name_snapshot'], 'set_count': len(sets),
                              'best_set': dict(max(sets, key=_strength))} for sets in entries.values()]
        item['total_weight'] = _total_weight([one for sets in entries.values() for one in sets])
    return page


def history_detail(connection, user_id, session_id):
    """Read the captured plan and ordered sets. Only the picture comes from the live exercise."""
    workout = connection.execute(sa.select(workout_sessions).where(
        workout_sessions.c.user_id == user_id, workout_sessions.c.id == session_id,
        workout_sessions.c.status.in_(_TERMINAL))).mappings().one_or_none()
    if workout is None:
        return None
    result = dict(workout)
    result.pop('user_id')
    entries = connection.execute(sa.select(session_exercises, picture()).outerjoin(
        provider_exercises, provider_exercises.c.exercise_id == session_exercises.c.exercise_id,
    ).where(session_exercises.c.session_id == session_id).order_by(session_exercises.c.position)).mappings().all()
    result['exercises'] = []
    for entry in entries:
        item = dict(entry)
        item['sets'] = [dict(row) for row in connection.execute(sa.select(session_sets).where(
            session_sets.c.session_exercise_id == entry['id']).order_by(session_sets.c.set_number)).mappings()]
        result['exercises'].append(item)
    result['total_weight'] = _total_weight([one for item in result['exercises'] for one in item['sets']])
    return result


def previous_performance(connection, user_id, exercise_id, limit, cursor):
    """Return completed sets by original exercise identity across retained workouts."""
    query = sa.select(
        session_sets.c.id, session_sets.c.set_number, session_sets.c.completed_at,
        session_sets.c.actual_reps, session_sets.c.actual_duration_seconds,
        session_sets.c.actual_distance_meters, session_sets.c.actual_weight, session_sets.c.weight_unit,
        session_sets.c.rest_started_at, session_sets.c.rest_ended_at,
        session_exercises.c.exercise_id, session_exercises.c.measurement_kind_snapshot,
        session_exercises.c.position, workout_sessions.c.id.label('session_id'),
        workout_sessions.c.started_at, workout_sessions.c.finished_at,
        workout_sessions.c.status.label('session_status'),
    ).select_from(session_sets.join(session_exercises).join(workout_sessions)).where(
        workout_sessions.c.user_id == user_id, workout_sessions.c.status.in_(_TERMINAL),
        session_exercises.c.exercise_id == exercise_id, session_sets.c.status == 'completed')
    return _page(connection, query, session_sets.c.completed_at, session_sets.c.id, limit, cursor)
