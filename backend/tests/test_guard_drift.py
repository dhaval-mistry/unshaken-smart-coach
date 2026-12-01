"""Regression checks for the observed guard drift on disposable PostgreSQL."""

from pathlib import Path
from uuid import uuid4

import pytest
import psycopg
import sqlalchemy as sa
from alembic import command
from alembic.migration import MigrationContext

from app.db.cli import alembic_config
from app.db.config import database_engine
from app.db import schema
from app.db.operations import save_cancelled_session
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
            owner, workout, entry, set_id = session(c)
            before = [
                c.exec_driver_sql("SELECT to_jsonb(w) FROM public.workout_sessions w WHERE id=%s", (workout,)).scalar_one(),
                c.exec_driver_sql("SELECT to_jsonb(e) FROM public.session_exercises e WHERE id=%s", (entry,)).scalar_one(),
                c.exec_driver_sql("SELECT to_jsonb(s) FROM public.session_sets s WHERE id=%s", (set_id,)).scalar_one(),
            ]
            _legacy(c)
            c.exec_driver_sql("CREATE ROLE drift_test_executor NOLOGIN")
            c.exec_driver_sql("GRANT USAGE ON SCHEMA public TO drift_test_executor")
            c.exec_driver_sql("GRANT EXECUTE ON FUNCTION public.usc_discard_active_session(uuid,uuid,boolean) TO drift_test_executor")
            acl = c.exec_driver_sql("SELECT proacl::text FROM pg_proc WHERE oid='public.usc_discard_active_session(uuid,uuid,boolean)'::regprocedure").scalar_one()
        with pytest.raises(sa.exc.DBAPIError) as failure:
            with db.begin() as c:
                c.exec_driver_sql("SET LOCAL ROLE drift_test_executor")
                c.exec_driver_sql("SELECT public.usc_discard_active_session(%s,%s,true)", (workout, owner))
        assert failure.value.orig.sqlstate == "42704"
        command.upgrade(cfg, "head")
        command.upgrade(cfg, "head")
        with pytest.raises(sa.exc.DBAPIError) as failure:
            with db.begin() as c:
                c.exec_driver_sql("SET LOCAL ROLE drift_test_executor")
                c.exec_driver_sql("SELECT public.usc_discard_active_session(%s,%s,true)", (workout, uuid4()))
        assert failure.value.orig.sqlstate == "23514"
        with db.begin() as c:
            after = [
                c.exec_driver_sql("SELECT to_jsonb(w) FROM public.workout_sessions w WHERE id=%s", (workout,)).scalar_one(),
                c.exec_driver_sql("SELECT to_jsonb(e) FROM public.session_exercises e WHERE id=%s", (entry,)).scalar_one(),
                c.exec_driver_sql("SELECT to_jsonb(s) FROM public.session_sets s WHERE id=%s", (set_id,)).scalar_one(),
            ]
            assert after == before
            assert c.exec_driver_sql("SELECT proacl::text FROM pg_proc WHERE oid='public.usc_discard_active_session(uuid,uuid,boolean)'::regprocedure").scalar_one() == acl
            assert not c.exec_driver_sql("SELECT has_table_privilege('drift_test_executor','public.exercises','SELECT')").scalar_one()
            c.exec_driver_sql("SET LOCAL ROLE drift_test_executor")
            c.exec_driver_sql("CREATE TEMP TABLE exercises (id uuid) ON COMMIT DROP")
            c.exec_driver_sql("SET LOCAL search_path = pg_temp, public")
            c.exec_driver_sql("SELECT public.usc_discard_active_session(%s,%s,true)", (workout, owner))
        with db.connect() as c:
            assert c.exec_driver_sql("SELECT count(*) FROM public.workout_sessions WHERE id=%s", (workout,)).scalar_one() == 0
        with db.begin() as c:
            _, terminal, _, _ = session(c, owner=owner)
            save_cancelled_session(c, terminal, owner)
        with pytest.raises(sa.exc.DBAPIError) as failure:
            with db.begin() as c:
                c.exec_driver_sql("SET LOCAL ROLE drift_test_executor")
                c.exec_driver_sql("SELECT public.usc_discard_active_session(%s,%s,true)", (terminal, owner))
        assert failure.value.orig.sqlstate == "23514"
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


def test_lock_wait_is_bounded_and_revision_unchanged(engine, monkeypatch):
    url = new_disposable_database(engine, "guard_locked")
    monkeypatch.setenv("DATABASE_URL", url.render_as_string(hide_password=False))
    cfg = alembic_config()
    cfg.attributes["disposable_test"] = True
    command.upgrade(cfg, "0006_workout_update_candidates")
    db = database_engine(url)
    try:
        with db.begin() as blocker:
            blocker.exec_driver_sql("LOCK TABLE public.workout_sessions IN ACCESS EXCLUSIVE MODE")
            with pytest.raises(sa.exc.DBAPIError) as failure:
                command.upgrade(cfg, "head")
            assert failure.value.orig.sqlstate == "55P03"
        with db.connect() as c:
            assert MigrationContext.configure(c).get_current_revision() == "0006_workout_update_candidates"
    finally:
        db.dispose()


def test_incomplete_deferred_plan_fails_preflight_and_rolls_back(engine, monkeypatch):
    url = new_disposable_database(engine, "guard_invalid")
    monkeypatch.setenv("DATABASE_URL", url.render_as_string(hide_password=False))
    cfg = alembic_config()
    cfg.attributes["disposable_test"] = True
    command.upgrade(cfg, "0006_workout_update_candidates")
    db = database_engine(url)
    try:
        with pytest.raises(psycopg.errors.CheckViolation):
            with db.begin() as c:
                c.execute(schema.workout_templates.insert().values(name="Incomplete synthetic", template_type="sample"))
                cfg.attributes["connection"] = c
                command.upgrade(cfg, "head")
        cfg.attributes.pop("connection", None)
        with db.connect() as c:
            assert MigrationContext.configure(c).get_current_revision() == "0006_workout_update_candidates"
            assert c.execute(sa.select(sa.func.count()).select_from(schema.workout_templates)
                             .where(schema.workout_templates.c.name == "Incomplete synthetic")).scalar_one() == 0
    finally:
        db.dispose()
