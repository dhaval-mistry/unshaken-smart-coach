"""Provide a protected transaction-scoped classification lock."""

import os

from alembic import op

revision = "0008_classification_lock"
down_revision = "0007_restore_workout_guards"
branch_labels = None
depends_on = None


def upgrade():
    """Create the owner-held helper without granting it to any login."""
    op.execute("SET LOCAL lock_timeout = '5s'")
    op.execute("SET LOCAL statement_timeout = '30s'")
    if not op.get_bind().exec_driver_sql("""
        SELECT pg_catalog.bool_and(c.relowner =
                 (SELECT oid FROM pg_catalog.pg_roles WHERE rolname=current_user))
        FROM pg_catalog.pg_class c WHERE c.oid IN (
            'public.exercise_categories'::pg_catalog.regclass,
            'public.body_parts'::pg_catalog.regclass)
    """).scalar_one():
        raise RuntimeError("Classification lock migration requires the foundation owner.")
    op.execute("""
        CREATE FUNCTION public.usc_lock_classifications(category_id integer, body_id integer)
        RETURNS TABLE(category_name text, category_kind text, selected_body_id smallint)
        LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $function$
        DECLARE c_name text; c_kind text; b_id smallint;
        BEGIN
            -- Keep the existing category-then-body order and hold both locks
            -- until the caller's transaction ends.
            SELECT c.name, c.measurement_kind INTO c_name, c_kind
              FROM public.exercise_categories AS c
             WHERE c.id = category_id AND c.is_active FOR SHARE;
            SELECT b.id INTO b_id FROM public.body_parts AS b
             WHERE b.id = body_id AND b.is_active FOR SHARE;
            IF c_name IS NOT NULL AND b_id IS NOT NULL THEN
                RETURN QUERY SELECT c_name, c_kind, b_id;
            END IF;
        END $function$
    """)
    # PostgreSQL otherwise allows every role to call a newly created function.
    op.execute("REVOKE ALL ON FUNCTION public.usc_lock_classifications(integer, integer) FROM PUBLIC")


def downgrade():
    """Only disposable databases may drop the protected helper."""
    database = op.get_bind().exec_driver_sql("SELECT current_database()").scalar_one()
    if os.environ.get("USC_ALLOW_DISPOSABLE_DOWNGRADE") != "1" or not database.startswith("unshaken_foundation_test_"):
        raise RuntimeError("Rollback requires explicit disposable-test authorization.")
    op.execute("DROP FUNCTION public.usc_lock_classifications(integer, integer)")
