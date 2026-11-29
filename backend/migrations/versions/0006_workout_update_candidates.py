"""Persist immutable optional-template update candidates beside workout history."""

import os
from pathlib import Path

from alembic import op

revision = '0006_workout_update_candidates'
down_revision = '0005_apple_onboarding'
branch_labels = None
depends_on = None


def discard_definition(*, flush_deferred):
    """Preserve the frozen definition while changing only validation timing."""
    sql = Path(__file__).with_name('0003_discard.sql').read_text(encoding='utf-8')
    sql = sql.replace('CREATE FUNCTION public.usc_discard_active_session',
                      'CREATE OR REPLACE FUNCTION public.usc_discard_active_session', 1)
    if flush_deferred:
        needle = " DELETE FROM public.workout_sessions WHERE id=workout.id;"
        replacement = needle + "\n SET CONSTRAINTS public.usc_deferred_session_sets, public.usc_deferred_session_exercises, public.usc_deferred_workout_sessions IMMEDIATE;"
        if sql.count(needle) != 1:
            raise RuntimeError('Unexpected frozen Discard definition.')
        sql = sql.replace(needle, replacement, 1)
    return sql


def upgrade():
    """Install candidate storage and fail before changing incompatible history."""
    connection = op.get_bind()
    op.execute("SET LOCAL lock_timeout = '5s'")
    op.execute('SELECT pg_catalog.pg_advisory_xact_lock(746231901)')
    op.execute('LOCK TABLE public.workout_sessions IN ACCESS EXCLUSIVE MODE')
    conflicts = connection.exec_driver_sql("""
        SELECT count(*) FROM public.workout_sessions
        WHERE status = 'completed' AND template_update_requested IS TRUE
          AND template_update_status IN ('pending', 'applied', 'conflict')
    """).scalar_one()
    if conflicts:
        raise RuntimeError(f'Workout update candidate preflight conflicts: {conflicts}')
    op.execute("""
        CREATE TABLE public.workout_template_update_candidates (
          session_id uuid PRIMARY KEY REFERENCES public.workout_sessions(id) ON DELETE RESTRICT,
          expected_source_version integer NOT NULL CHECK (expected_source_version > 0),
          target_plan jsonb NOT NULL CHECK (jsonb_typeof(target_plan) = 'object'
            AND octet_length(target_plan::text) <= 262144),
          request_fingerprint bytea NOT NULL CHECK (octet_length(request_fingerprint) = 32),
          created_at timestamptz NOT NULL DEFAULT statement_timestamp()
        );
        CREATE FUNCTION public.usc_template_candidate_guard() RETURNS trigger
        LANGUAGE plpgsql SET search_path = pg_catalog, pg_temp AS $$
        DECLARE parent public.workout_sessions;
        BEGIN
          IF TG_OP <> 'INSERT' THEN
            RAISE EXCEPTION 'Template update candidates are immutable' USING ERRCODE = '23514';
          END IF;
          SELECT * INTO parent FROM public.workout_sessions WHERE id=NEW.session_id FOR UPDATE;
          IF NOT FOUND OR parent.status <> 'completed' OR parent.source_template_type_snapshot <> 'personal'
             OR parent.template_update_requested IS DISTINCT FROM TRUE
             OR parent.source_template_version IS DISTINCT FROM NEW.expected_source_version THEN
            RAISE EXCEPTION 'Invalid template update candidate parent' USING ERRCODE = '23514';
          END IF;
          RETURN NEW;
        END $$;
        CREATE TRIGGER usc_template_candidate_guard BEFORE INSERT OR UPDATE OR DELETE
          ON public.workout_template_update_candidates FOR EACH ROW
          EXECUTE FUNCTION public.usc_template_candidate_guard();
        CREATE FUNCTION public.usc_template_candidate_consistency() RETURNS trigger
        LANGUAGE plpgsql SET search_path = pg_catalog, pg_temp AS $$
        BEGIN
          IF EXISTS (SELECT FROM public.workout_sessions w
              WHERE w.status='completed' AND w.template_update_requested IS TRUE
                AND w.template_update_status IN ('pending','applied','conflict')
                AND NOT EXISTS (SELECT FROM public.workout_template_update_candidates c WHERE c.session_id=w.id)) THEN
            RAISE EXCEPTION 'Completed update request requires a durable candidate' USING ERRCODE = '23514';
          END IF;
          RETURN NULL;
        END $$;
        CREATE CONSTRAINT TRIGGER usc_template_candidate_consistency
          AFTER INSERT OR UPDATE ON public.workout_sessions DEFERRABLE INITIALLY DEFERRED
          FOR EACH ROW EXECUTE FUNCTION public.usc_template_candidate_consistency();
    """)
    op.execute(discard_definition(flush_deferred=True))


def downgrade():
    """Remove candidate storage only on an explicitly disposable target."""
    db = op.get_bind().exec_driver_sql('SELECT current_database()').scalar_one()
    if os.environ.get('USC_ALLOW_DISPOSABLE_DOWNGRADE') != '1' or not db.startswith('unshaken_foundation_test_'):
        raise RuntimeError('Rollback requires explicit disposable-test authorization.')
    op.execute("SET LOCAL lock_timeout = '5s'")
    op.execute('SELECT pg_catalog.pg_advisory_xact_lock(746231901)')
    if op.get_bind().exec_driver_sql('SELECT EXISTS (SELECT FROM public.workout_template_update_candidates)').scalar_one():
        raise RuntimeError('Rollback requires empty workout update candidates.')
    op.execute(discard_definition(flush_deferred=False))
    op.execute('DROP TRIGGER usc_template_candidate_consistency ON public.workout_sessions')
    op.execute('DROP FUNCTION public.usc_template_candidate_consistency()')
    op.execute('DROP TABLE public.workout_template_update_candidates')
    op.execute('DROP FUNCTION public.usc_template_candidate_guard()')
