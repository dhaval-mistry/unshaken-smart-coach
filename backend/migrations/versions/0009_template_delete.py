"""Install the protected personal-template deletion operation."""

import os

from alembic import op

revision = '0009_template_delete'
down_revision = '0008_classification_lock'
branch_labels = None
depends_on = None


def upgrade():
    """Create the owner-held operation without granting it to any login."""
    op.execute("SET LOCAL lock_timeout = '5s'")
    op.execute("SET LOCAL statement_timeout = '30s'")
    if not op.get_bind().exec_driver_sql("""
        SELECT c.relowner = (SELECT oid FROM pg_catalog.pg_roles WHERE rolname = current_user)
        FROM pg_catalog.pg_class c WHERE c.oid = 'public.workout_templates'::pg_catalog.regclass
    """).scalar_one():
        raise RuntimeError('Template delete migration requires the foundation owner.')
    op.execute("""
        CREATE FUNCTION public.usc_delete_personal_template(template_id uuid, owner_id uuid)
        RETURNS boolean LANGUAGE plpgsql SECURITY DEFINER
        SET search_path = pg_catalog, pg_temp AS $function$
        BEGIN
            PERFORM pg_catalog.pg_advisory_xact_lock(746231901);
            DELETE FROM public.workout_templates AS t
            WHERE t.id = template_id AND t.owner_user_id = owner_id
              AND t.template_type = 'personal' AND t.archived_at IS NULL;
            IF NOT FOUND THEN RETURN false; END IF;

            -- Validate cascading live-link detachments under this owner. The
            -- execute-only caller cannot read the validator's tables at commit.
            SET CONSTRAINTS public.usc_deferred_workout_templates,
                public.usc_deferred_template_exercises, public.usc_deferred_template_sets,
                public.usc_deferred_workout_sessions, public.usc_deferred_session_exercises,
                public.usc_deferred_session_sets, public.usc_template_candidate_consistency IMMEDIATE;
            RETURN true;
        END $function$;
        REVOKE ALL ON FUNCTION public.usc_delete_personal_template(uuid,uuid) FROM PUBLIC;
    """)


def downgrade():
    """Only disposable databases may remove the deletion capability."""
    database = op.get_bind().exec_driver_sql('SELECT current_database()').scalar_one()
    if os.environ.get('USC_ALLOW_DISPOSABLE_DOWNGRADE') != '1' or not database.startswith('unshaken_foundation_test_'):
        raise RuntimeError('Rollback requires explicit disposable-test authorization.')
    op.execute('DROP FUNCTION public.usc_delete_personal_template(uuid,uuid)')
