"""Simplify workout storage: basic rules only, one copy of the plan, one template link."""

from alembic import op

revision = '0009_simple_workouts'
down_revision = '0008_classification_lock'
branch_labels = None
depends_on = None

TABLES = (
    'users', 'user_identities', 'exercise_categories', 'body_parts', 'exercises',
    'provider_exercises', 'custom_exercises', 'workout_templates', 'template_exercises',
    'template_sets', 'workout_sessions', 'session_exercises', 'session_sets',
)
# Checks and indexes that use a dropped column are removed with it.
DROPPED_COLUMNS = {
    'workout_templates': ('copied_from_template_id', 'copied_from_template_id_snapshot'),
    'workout_sessions': ('source_template_id_snapshot', 'source_template_type_snapshot',
                         'starting_plan_snapshot', 'template_updated_at', 'template_update_requested',
                         'applied_template_id', 'applied_template_id_snapshot'),
    'session_exercises': ('exercise_id_snapshot', 'source_template_exercise_id',
                          'source_template_exercise_id_snapshot'),
    'session_sets': ('source_template_set_id', 'source_template_set_id_snapshot', 'was_in_starting_plan'),
}


def upgrade():
    """Remove the heavy rules and duplicate data; keep every workout, exercise and set."""
    op.execute("SET LOCAL lock_timeout = '5s'")
    for table in TABLES:
        for prefix in ('usc_before_', 'usc_deferred_', 'usc_no_truncate_'):
            op.execute(f'DROP TRIGGER {prefix}{table} ON public.{table}')
    op.execute('DROP TRIGGER usc_template_candidate_consistency ON public.workout_sessions')
    op.execute('DROP TABLE public.workout_template_update_candidates')
    for function in ('usc_template_candidate_consistency()', 'usc_template_candidate_guard()',
                     'usc_discard_active_session(uuid,uuid,boolean)', 'usc_write_guard()',
                     'usc_validate_database()', 'usc_no_truncate()'):
        op.execute(f'DROP FUNCTION public.{function}')
    # Helpers used only by the functions above.
    op.execute("""
        DO $$ DECLARE helper regprocedure; BEGIN
          FOR helper IN SELECT p.oid::regprocedure FROM pg_catalog.pg_proc p
            WHERE p.pronamespace = 'public'::regnamespace AND p.proname IN
              ('usc_snapshot', 'usc_normalize_snapshot', 'usc_historical_uuid', 'usc_measurement', 'usc_fail')
          LOOP EXECUTE 'DROP FUNCTION ' || helper; END LOOP;
        END $$
    """)
    for table, columns in DROPPED_COLUMNS.items():
        op.execute(f'ALTER TABLE public.{table} ' + ', '.join(f'DROP COLUMN {name}' for name in columns))
    # A template update still waiting to be applied is reported as not applied.
    op.execute("""
        UPDATE public.workout_sessions SET template_update_status =
          CASE WHEN status = 'completed' THEN 'conflict' ELSE 'not_applicable' END
        WHERE template_update_status = 'pending'
    """)
    op.drop_constraint('ck_workout_sessions_3', 'workout_sessions', type_='check')
    op.create_check_constraint('ck_workout_sessions_3', 'workout_sessions',
                               "template_update_status IN ('not_applicable', 'declined', 'applied', 'conflict')")
    op.alter_column('workout_sessions', 'template_update_status', server_default='not_applicable')


def downgrade():
    """The removed copies cannot be rebuilt."""
    raise RuntimeError('This step cannot be undone. Restore the backup taken before the upgrade.')
