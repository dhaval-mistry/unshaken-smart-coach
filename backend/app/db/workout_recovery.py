"""Bounded recovery for persisted optional workout-template updates."""

import asyncio
import logging

import sqlalchemy as sa

from app.db.schema import workout_sessions, workout_template_update_candidates
from app.db.workout_sessions import recover_template_update

_LOG = logging.getLogger('app.workout.recovery')


async def recover_pending(resources):
    """Attempt at most fifty pending candidates with bounded independent transactions."""
    def select_pending(connection):
        """Find eligible candidates without exposing their payload in logs."""
        return connection.execute(sa.select(workout_template_update_candidates.c.session_id).join(
            workout_sessions, workout_sessions.c.id == workout_template_update_candidates.c.session_id)
            .where(workout_sessions.c.status == 'completed', workout_sessions.c.template_update_status == 'pending')
            .order_by(workout_template_update_candidates.c.created_at,
                      workout_template_update_candidates.c.session_id).limit(50)).scalars().all()
    try:
        pending = await resources.execute(select_pending, write=True)
        for session_id in pending:
            try:
                await resources.execute(lambda connection: recover_template_update(connection, session_id), write=True)
            except Exception:
                _LOG.warning('workout_recovery_attempt_failed')
    except Exception:
        _LOG.warning('workout_recovery_scan_failed')


async def periodic_recovery(resources):
    """Run at startup and retry bounded work every five minutes."""
    while True:
        await recover_pending(resources)
        await asyncio.sleep(300)
