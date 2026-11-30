"""Regression checks for the observed guard drift on disposable PostgreSQL."""

from pathlib import Path

import pytest
import sqlalchemy as sa
from alembic import command
from alembic.migration import MigrationContext

from app.db.cli import alembic_config
from app.db.config import database_engine
from test_database import engine, new_disposable_database, session


def _legacy(connection):
    sql = (Path(__file__).parent / "fixtures" / "legacy_workout_guards.sql").read_text(encoding="utf-8")
    with connection.connection.driver_connection.cursor() as cursor:
        cursor.execute(sql)
        cursor.execute("ALTER FUNCTION public.usc_write_guard() RESET ALL")
        cursor.execute("ALTER FUNCTION public.usc_validate_database() RESET ALL")


def test_observed_drift_is_corrected_without_data_rewrite(engine, monkeypatch):
    url = new_disposable_database(engine, "guard_drift")
    monkeypatch.setenv("DATABASE_URL", url.render_as_string(hide_password=False))
    cfg = alembic_config()
    cfg.attributes["disposable_test"] = True
    command.upgrade(cfg, "0006_workout_update_candidates")
    db = database_engine(url)
    try:
        with db.begin() as c:
            owner, workout, _, _ = session(c)
            before = c.exec_driver_sql("SELECT to_jsonb(w) FROM public.workout_sessions w WHERE id=%s", (workout,)).scalar_one()
            _legacy(c)
            c.exec_driver_sql("CREATE ROLE drift_test_executor NOLOGIN")
            c.exec_driver_sql("GRANT USAGE ON SCHEMA public TO drift_test_executor")
            c.exec_driver_sql("GRANT EXECUTE ON FUNCTION public.usc_discard_active_session(uuid,uuid,boolean) TO drift_test_executor")
        with pytest.raises(sa.exc.DBAPIError) as failure:
            with db.begin() as c:
                c.exec_driver_sql("SET LOCAL ROLE drift_test_executor")
                c.exec_driver_sql("SELECT public.usc_discard_active_session(%s,%s,true)", (workout, owner))
        assert failure.value.orig.sqlstate == "42704"
        command.upgrade(cfg, "head")
        command.upgrade(cfg, "head")
        with db.begin() as c:
            assert c.exec_driver_sql("SELECT to_jsonb(w) FROM public.workout_sessions w WHERE id=%s", (workout,)).scalar_one() == before
            assert not c.exec_driver_sql("SELECT has_table_privilege('drift_test_executor','public.exercises','SELECT')").scalar_one()
            c.exec_driver_sql("SET LOCAL ROLE drift_test_executor")
            c.exec_driver_sql("SELECT public.usc_discard_active_session(%s,%s,true)", (workout, owner))
        with db.connect() as c:
            assert c.exec_driver_sql("SELECT count(*) FROM public.workout_sessions WHERE id=%s", (workout,)).scalar_one() == 0
    finally:
        db.dispose()


def test_unknown_guard_drift_aborts_atomically(engine, monkeypatch):
    url = new_disposable_database(engine, "guard_unknown")
    monkeypatch.setenv("DATABASE_URL", url.render_as_string(hide_password=False))
    cfg = alembic_config()
    cfg.attributes["disposable_test"] = True
    command.upgrade(cfg, "0006_workout_update_candidates")
    db = database_engine(url)
    try:
        with db.begin() as c:
            c.exec_driver_sql("CREATE OR REPLACE FUNCTION public.usc_write_guard() RETURNS trigger LANGUAGE plpgsql AS $$ BEGIN RETURN NEW; END $$")
        with pytest.raises(RuntimeError, match="unknown function"):
            command.upgrade(cfg, "head")
        with db.connect() as c:
            assert MigrationContext.configure(c).get_current_revision() == "0006_workout_update_candidates"
    finally:
        db.dispose()


def test_disabled_trigger_drift_aborts_atomically(engine, monkeypatch):
    url = new_disposable_database(engine, "guard_trigger")
    monkeypatch.setenv("DATABASE_URL", url.render_as_string(hide_password=False))
    cfg = alembic_config()
    cfg.attributes["disposable_test"] = True
    command.upgrade(cfg, "0006_workout_update_candidates")
    db = database_engine(url)
    try:
        with db.begin() as c:
            c.exec_driver_sql("ALTER TABLE public.workout_sessions DISABLE TRIGGER usc_deferred_workout_sessions")
        with pytest.raises(RuntimeError, match="unexpected triggers"):
            command.upgrade(cfg, "head")
        with db.connect() as c:
            assert MigrationContext.configure(c).get_current_revision() == "0006_workout_update_candidates"
    finally:
        db.dispose()
