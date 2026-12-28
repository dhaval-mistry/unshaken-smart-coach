"""Exercise classification helper security on disposable PostgreSQL 17."""

from types import SimpleNamespace
from uuid import uuid4

import pytest
import sqlalchemy as sa
from alembic import command

from app.db.cli import alembic_config
from app.db.config import database_engine
from app.db.exercises import InvalidExerciseInput, create_custom, select_provider
from test_database import engine, new_disposable_database, user


@pytest.fixture
def runtime(engine):
    """Provision and clean up a unique restricted synthetic runtime role."""
    role = 'usc_test_' + uuid4().hex[:12]
    with engine.begin() as c:
        owner = user(c)
        c.exec_driver_sql(f'CREATE ROLE {role} NOLOGIN')
        c.exec_driver_sql(f'GRANT USAGE ON SCHEMA public TO {role}')
        c.exec_driver_sql(f'GRANT SELECT ON ALL TABLES IN SCHEMA public TO {role}')
        c.exec_driver_sql(f'GRANT INSERT, UPDATE ON public.exercises, public.custom_exercises, public.provider_exercises TO {role}')
        c.exec_driver_sql(f'GRANT EXECUTE ON FUNCTION public.usc_lock_classifications(integer,integer) TO {role}')
    try:
        yield role, owner
    finally:
        with engine.begin() as c:
            c.exec_driver_sql(f'DROP OWNED BY {role}')
            c.exec_driver_sql(f'DROP ROLE {role}')


def test_acl_and_real_exercise_paths(engine, runtime):
    """A granted writer can create both exercise types, but cannot update masters."""
    role, owner = runtime
    with engine.begin() as c:
        assert not c.exec_driver_sql("SELECT has_function_privilege('public', 'public.usc_lock_classifications(integer,integer)', 'EXECUTE')").scalar_one()
        assert not c.exec_driver_sql("SELECT has_table_privilege(%s, 'public.exercise_categories', 'UPDATE')", (role,)).scalar_one()
        assert not c.exec_driver_sql("SELECT has_column_privilege(%s, 'public.body_parts', 'id', 'UPDATE')", (role,)).scalar_one()
        c.exec_driver_sql(f'SET LOCAL ROLE {role}')
        values = SimpleNamespace(name='Synthetic locked exercise', category_id=1, body_part_id=2, measurement_kind=None)
        assert create_custom(c, owner, values)['source_type'] == 'custom'
        ref = SimpleNamespace(name='Synthetic provider exercise', provider_id=str(uuid4()))
        assert select_provider(c, 'synthetic', ref, values)[1]
    with pytest.raises(sa.exc.DBAPIError) as e:
        with engine.begin() as c:
            c.exec_driver_sql(f'SET LOCAL ROLE {role}')
            c.exec_driver_sql('UPDATE public.body_parts SET id=id WHERE id=1')
    assert e.value.orig.sqlstate == '42501'


def test_lock_shadowing_validation_and_rollback(engine, runtime):
    """Temp relations cannot affect choices and locks last until rollback."""
    role, _ = runtime
    with engine.connect() as locked:
        transaction = locked.begin()
        locked.exec_driver_sql(f'SET LOCAL ROLE {role}')
        locked.exec_driver_sql('CREATE TEMP TABLE exercise_categories (id integer, name text, measurement_kind text, is_active boolean) ON COMMIT DROP')
        locked.exec_driver_sql('CREATE TEMP TABLE body_parts (id integer, is_active boolean) ON COMMIT DROP')
        locked.exec_driver_sql("SET LOCAL search_path = pg_temp, public")
        row = locked.exec_driver_sql('SELECT * FROM public.usc_lock_classifications(2,2)').one()
        assert row.selected_body_id == 2 and row.category_name
        for table, change in (('exercise_categories', "measurement_kind='duration'"),
                              ('body_parts', 'is_active=false')):
            with pytest.raises(sa.exc.DBAPIError) as e:
                with engine.begin() as other:
                    other.exec_driver_sql("SET LOCAL lock_timeout='100ms'")
                    other.exec_driver_sql(f'UPDATE public.{table} SET {change} WHERE id=2')
            assert e.value.orig.sqlstate == '55P03'
        transaction.rollback()
    with engine.begin() as c:
        c.exec_driver_sql("SET LOCAL lock_timeout='1s'")
        c.exec_driver_sql('UPDATE public.body_parts SET is_active=is_active WHERE id=1')
        c.exec_driver_sql(f'SET LOCAL ROLE {role}')
        values = SimpleNamespace(category_id=32000, body_part_id=2, measurement_kind=None)
        with pytest.raises(InvalidExerciseInput):
            from app.db.exercises import _classification
            _classification(c, values)


def test_ungranted_role_cannot_execute(engine):
    """A random writer cannot invoke the protected helper through PUBLIC."""
    role = 'usc_test_' + uuid4().hex[:12]
    try:
        with engine.begin() as c:
            c.exec_driver_sql(f'CREATE ROLE {role} NOLOGIN')
            c.exec_driver_sql(f'GRANT USAGE ON SCHEMA public TO {role}')
        with pytest.raises(sa.exc.DBAPIError) as e:
            with engine.begin() as c:
                c.exec_driver_sql(f'SET LOCAL ROLE {role}')
                c.exec_driver_sql('SELECT * FROM public.usc_lock_classifications(1,1)')
        assert e.value.orig.sqlstate == '42501'
    finally:
        with engine.begin() as c:
            c.exec_driver_sql(f'DROP OWNED BY {role}')
            c.exec_driver_sql(f'DROP ROLE {role}')


def test_upgrade_from_0007_preserves_existing_rows(engine, monkeypatch):
    """Upgrade an existing disposable database without rewriting master data."""
    url = new_disposable_database(engine, 'classification_upgrade')
    monkeypatch.setenv('DATABASE_URL', url.render_as_string(hide_password=False))
    cfg = alembic_config()
    cfg.attributes['disposable_test'] = True
    command.upgrade(cfg, '0007_restore_workout_guards')
    db = database_engine(url)
    try:
        with db.begin() as c:
            before = c.exec_driver_sql('SELECT row_to_json(c) FROM public.exercise_categories c ORDER BY id').all()
        command.upgrade(cfg, 'head')
        command.upgrade(cfg, 'head')
        # The shorter lists only hide and reorder, so going back brings every choice back.
        command.downgrade(cfg, '0010_exercise_equipment')
        with db.begin() as c:
            assert c.exec_driver_sql('SELECT row_to_json(c) FROM public.exercise_categories c WHERE id < 9 ORDER BY id').all() == before
            assert not c.exec_driver_sql("SELECT has_function_privilege('public', 'public.usc_lock_classifications(integer,integer)', 'EXECUTE')").scalar_one()
    finally:
        db.dispose()
