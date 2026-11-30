"""Restore the approved workout guards when their definitions are known."""

import hashlib
import os
from pathlib import Path

from alembic import op

revision = "0007_restore_workout_guards"
down_revision = "0006_workout_update_candidates"
branch_labels = None
depends_on = None

KNOWN = {
    "usc_write_guard": (
        "3c6f792fc8058897c1b658af82d5b754e0eb70c1ca3ed8880fd236aaa7eb5ded",
        "f2c2ded99e1bdb3f2263e33e3c5a60c32b2cd77e9a499d2d2a4e652d5f79c4bb",
    ),
    "usc_validate_database": (
        "2a339f10be0b3231553b968f3f2ed6194eb580098bc840e52c3b342858444ddc",
        "58b8c3f29c1e795195fefa8ad380f72f43dbf4da1e466be53d603247834592f7",
    ),
}
TABLES = (
    "users", "user_identities", "exercise_categories", "body_parts", "exercises",
    "provider_exercises", "custom_exercises", "workout_templates", "template_exercises",
    "template_sets", "workout_sessions", "session_exercises", "session_sets",
    "workout_template_update_candidates",
)
CATALOG = {
    "functions_except_guards": (12, "7e1e35e8c6979b0957a93e49928a2dd5c8ef611b8c23d75b67b34546de5ee438"),
    "guard_properties": (2, "5ed5dd6bc45b8b683fd52734e89658012c04bf662b385051119d96fcc0b573f1"),
    "triggers": (44, "b681e3af68a4fed50be1b61a345835c953f8d1d3bf1fba59ccb3bbeeddc35b72"),
    "constraints": (171, "09a40efeaaa94e74781b553188fff8a50715f363ba66db709d509aa23b82ec97"),
}
ALL_FUNCTIONS = (14, "107133444ef3dd8dba47e5824cc85f10f3b9d2a7b6a7ca74aeae591a753c29b1")


def _canonical_sql():
    return Path(__file__).with_name("0003_workout_guards.sql").read_text(encoding="utf-8")


def _catalog(connection):
    return connection.exec_driver_sql("""
        SELECT p.proname, p.prosrc, p.proconfig, p.prosecdef, p.proowner, p.proacl::text
        FROM pg_catalog.pg_proc p JOIN pg_catalog.pg_namespace n ON n.oid = p.pronamespace
        WHERE n.nspname = 'public' AND p.proname IN
            ('usc_write_guard', 'usc_validate_database')
          AND p.pronargs = 0
        ORDER BY p.proname
    """).mappings().all()


def _check_catalog(connection, *, corrected=False):
    """Fail closed on security-function, trigger, constraint or ownership drift."""
    if not connection.exec_driver_sql("""
        SELECT c.relowner = (SELECT oid FROM pg_catalog.pg_roles WHERE rolname=current_user)
        FROM pg_catalog.pg_class c WHERE c.oid='public.workout_sessions'::pg_catalog.regclass
    """).scalar_one():
        raise RuntimeError("Guard correction preflight: migration login is not the foundation owner.")
    if connection.exec_driver_sql("""
        SELECT pg_catalog.has_function_privilege(
          'public', 'public.usc_discard_active_session(uuid,uuid,boolean)', 'EXECUTE')
    """).scalar_one():
        raise RuntimeError("Guard correction preflight: PUBLIC can execute discard.")
    query = Path(__file__).with_name("0007_guard_catalog.sql").read_text(encoding="utf-8")
    prior = connection.exec_driver_sql("SHOW search_path").scalar_one()
    connection.exec_driver_sql("SET LOCAL search_path = pg_catalog")
    try:
        with connection.connection.driver_connection.cursor() as cursor:
            cursor.execute(query)
            result = {category: (count, digest) for category, count, digest in cursor.fetchall()}
    finally:
        connection.exec_driver_sql("SELECT pg_catalog.set_config('search_path', %s, true)", (prior,))
    for category, expected in CATALOG.items():
        if result.get(category) != expected:
            raise RuntimeError("Guard correction preflight: unexpected " + category + ".")
    if corrected and result.get("functions") != ALL_FUNCTIONS:
        raise RuntimeError("Guard correction verification: unexpected functions.")


def upgrade():
    """Validate data without writes, then restore only both known guard bodies."""
    connection = op.get_bind()
    connection.exec_driver_sql("SET LOCAL lock_timeout = '5s'")
    connection.exec_driver_sql("SET LOCAL statement_timeout = '30s'")
    if int(connection.exec_driver_sql("SHOW server_version_num").scalar_one()) // 10000 != 17:
        raise RuntimeError("Guard correction requires PostgreSQL 17.")
    connection.exec_driver_sql("SELECT pg_catalog.pg_advisory_xact_lock(746231901)")
    connection.exec_driver_sql("LOCK TABLE " + ", ".join("public." + x for x in TABLES)
                               + " IN ACCESS EXCLUSIVE MODE")
    _check_catalog(connection)
    before = _catalog(connection)
    if len(before) != 2 or len({row["proowner"] for row in before}) != 1:
        raise RuntimeError("Guard correction preflight: unexpected function ownership/count.")
    for row in before:
        digest = hashlib.sha256(row["prosrc"].encode("utf-8")).hexdigest()
        legacy, canonical = KNOWN[row["proname"]]
        valid = ((digest == legacy and row["proconfig"] is None)
                 or (digest == canonical and row["proconfig"] == ["search_path=pg_catalog, public, pg_temp"]))
        if row["prosecdef"] or not valid:
            raise RuntimeError("Guard correction preflight: unknown function definition or properties.")
    sql = _canonical_sql()
    validator = sql[sql.index("CREATE OR REPLACE FUNCTION public.usc_validate_database"):]
    # The frozen trigger validator's body contains only read-only checks. Run the
    # same checks as a temporary void function so no dummy UPDATE touches data.
    probe = validator.replace("public.usc_validate_database()", "pg_temp.usc_validate_preflight()", 1)
    probe = probe.replace("RETURNS trigger", "RETURNS void", 1).replace(" RETURN NULL;", " RETURN;")
    cursor = connection.connection.driver_connection.cursor()
    try:
        cursor.execute(probe)
        cursor.execute("SELECT pg_temp.usc_validate_preflight()")
        cursor.execute(sql)
    finally:
        cursor.close()
    after = _catalog(connection)
    for old, new in zip(before, after, strict=True):
        digest = hashlib.sha256(new["prosrc"].encode("utf-8")).hexdigest()
        if (new["proname"] != old["proname"] or new["proowner"] != old["proowner"]
                or new["proacl"] != old["proacl"] or new["prosecdef"]
                or digest != KNOWN[new["proname"]][1]
                or new["proconfig"] != ["search_path=pg_catalog, public, pg_temp"]):
            raise RuntimeError("Guard correction verification failed.")
    _check_catalog(connection, corrected=True)


def downgrade():
    """Only disposable databases may return to 0006; canonical guards remain."""
    database = op.get_bind().exec_driver_sql("SELECT current_database()").scalar_one()
    if os.environ.get("USC_ALLOW_DISPOSABLE_DOWNGRADE") != "1" or not database.startswith("unshaken_foundation_test_"):
        raise RuntimeError("Rollback requires explicit disposable-test authorization.")
