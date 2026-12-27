"""Real PostgreSQL integration checks; refuses non-disposable database targets."""
import os
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from pathlib import Path
from uuid import UUID, uuid4

import pytest
import sqlalchemy as sa
from alembic import command
from alembic.migration import MigrationContext

from app.db.cli import alembic_config, migration_plan
from app.db.config import database_engine, database_url
from app.db.operations import complete_set, seal_starting_plan
from app.db import schema as s


@pytest.fixture(scope="session")
def engine():
    """Use only the independently created test target, never root development settings."""
    if not os.environ.get("TEST_DATABASE_URL"):
        pytest.fail("Set TEST_DATABASE_URL to a fresh disposable PostgreSQL 17 database.")
    os.environ["DATABASE_URL"]=os.environ["TEST_DATABASE_URL"]
    url=database_url()
    if not url.database.startswith("unshaken_foundation_test_"):
        pytest.fail("Integration tests refuse this database name.")
    result=database_engine(url)
    with result.connect() as c:
        if c.exec_driver_sql("SELECT current_database()").scalar_one()!=url.database:
            pytest.fail("Unexpected database target.")
    yield result
    result.dispose()


def user(c):
    """Insert a synthetic owner with an explicit unit preference."""
    return c.execute(s.users.insert().values(display_name="Synthetic participant",preferred_weight_unit="kg",status="active").returning(s.users.c.id)).scalar_one()


def exercise(c, owner=None, category=1, kind=None):
    """Insert a matching exercise and source subtype atomically."""
    effective_kind = kind or c.execute(sa.select(s.exercise_categories.c.measurement_kind).where(s.exercise_categories.c.id==category)).scalar_one()
    identifier=c.execute(s.exercises.insert().values(name="Synthetic exercise",category_id=category,body_part_id=1,source_type="custom" if owner else "provider",measurement_kind=effective_kind).returning(s.exercises.c.id)).scalar_one()
    if owner:
        c.execute(s.custom_exercises.insert().values(exercise_id=identifier,created_by_user_id=owner))
    else:
        c.execute(s.provider_exercises.insert().values(exercise_id=identifier,provider_name="exercisedb",provider_exercise_id=str(uuid4()),last_synced_at=sa.func.now()))
    return identifier


def template(c, owner=None, exercise_id=None, category=1):
    """Create an ordered synthetic live plan and its one planned set."""
    identifier=c.execute(s.workout_templates.insert().values(name="Synthetic plan",template_type="personal" if owner else "sample",owner_user_id=owner).returning(s.workout_templates.c.id)).scalar_one()
    ex=exercise_id or exercise(c,category=category)
    entry=c.execute(s.template_exercises.insert().values(template_id=identifier,exercise_id=ex,position=1).returning(s.template_exercises.c.id)).scalar_one()
    kind=c.execute(sa.select(s.exercises.c.measurement_kind).where(s.exercises.c.id==ex)).scalar_one()
    targets={"target_reps":8} if kind=="reps" else {"target_duration_seconds":600}
    if kind=="duration_distance": targets["target_distance_meters"]="1500.000"
    planned=c.execute(s.template_sets.insert().values(template_exercise_id=entry,set_number=1,**targets).returning(s.template_sets.c.id)).scalar_one()
    return identifier,ex,entry,planned


def session(c, owner=None, ex=None, source=None, seal=True, category=1):
    """Capture real source rows into separate immutable initial plan and execution rows."""
    owner=owner or user(c)
    source_id,source_entry,source_set=(None,None,None)
    if source:
        source_id,ex,source_entry,source_set=source
    ex=ex or exercise(c,owner=owner,category=category)
    original=c.execute(sa.select(s.exercises,s.exercise_categories.c.name.label("category_name"),s.body_parts.c.name.label("body_name")).join(s.exercise_categories).join(s.body_parts).where(s.exercises.c.id==ex)).mappings().one()
    source_row=c.execute(sa.select(s.workout_templates).where(s.workout_templates.c.id==source_id)).mappings().one() if source_id else None
    w=c.execute(s.workout_sessions.insert().values(user_id=owner,name_snapshot="Synthetic workout",status="in_progress",
      source_template_id=source_id,source_template_id_snapshot=source_id,
      source_template_type_snapshot=source_row["template_type"] if source_row else None,
      source_template_version=source_row["version"] if source_row else None,
      template_update_status="pending" if source_id else "not_applicable").returning(s.workout_sessions.c.id)).scalar_one()
    e=c.execute(s.session_exercises.insert().values(session_id=w,exercise_id=ex,exercise_id_snapshot=ex,
      exercise_source_type_snapshot=original["source_type"],source_template_exercise_id=source_entry,
      source_template_exercise_id_snapshot=source_entry,name_snapshot=original["name"],category_snapshot=original["category_name"],
      body_part_snapshot=original["body_name"],measurement_kind_snapshot=original["measurement_kind"],position=1).returning(s.session_exercises.c.id)).scalar_one()
    targets={}
    if source_set:
        row=c.execute(sa.select(s.template_sets).where(s.template_sets.c.id==source_set)).mappings().one()
        for key in ("target_reps","target_duration_seconds","target_distance_meters","suggested_weight"):
            targets[key+"_snapshot"]=row[key]
        targets["suggested_weight_unit_snapshot"]=row["weight_unit"]
    st=c.execute(s.session_sets.insert().values(session_exercise_id=e,set_number=1,status="pending",was_in_starting_plan=True,
      source_template_set_id=source_set,source_template_set_id_snapshot=source_set,**targets).returning(s.session_sets.c.id)).scalar_one()
    if seal: seal_starting_plan(c,w)
    return owner,w,e,st


def rejects(engine, operation):
    """Include commit-time constraint failures, not only immediate row checks."""
    with pytest.raises(sa.exc.IntegrityError):
        with engine.begin() as c:
            operation(c)


def test_schema_and_seed_contract(engine):
    """Verify the published dictionary, keys, deletion actions, indexes and ordered seed values."""
    with engine.connect() as c:
        inspector=sa.inspect(c)
        assert set(inspector.get_table_names())==set(s.metadata.tables)|{"alembic_version"}
        assert sum(len(inspector.get_columns(t)) for t in s.metadata.tables)==165
        # The human-readable dictionary is an independent nullability contract.
        import re
        design=(Path(__file__).resolve().parents[2]/'docs/database/design.md').read_text(encoding='utf-8')
        for match in re.finditer(r'^### ([a-z_]+)\n\n\| Column[^\n]*\n\|[-|]+\n((?:\|[^\n]*\n)+)',design,re.M):
            actual={col['name']:col['nullable'] for col in inspector.get_columns(match[1])}
            for line in match[2].strip().splitlines():
                name,kind,rule=[part.strip() for part in line.split('|')[1:-1]]
                expected=rule.startswith(('Nullable','Physically nullable')) or (match[1],name) in {
                    ('workout_sessions','finished_at'),('session_sets','completed_at'),('session_sets','rest_started_at')}
                assert actual[name]==expected, (match[1],name,'dictionary nullability')
                reflected=next(col['type'] for col in inspector.get_columns(match[1]) if col['name']==name)
                if kind.startswith('VARCHAR'):
                    assert reflected.length==int(kind.split('(')[1][:-1])
                elif kind.startswith('NUMERIC'):
                    precision,scale=map(int,kind.split('(')[1][:-1].split(','))
                    assert (reflected.precision,reflected.scale)==(precision,scale)
                elif kind=='TIMESTAMPTZ':
                    assert reflected.timezone is True
                else:
                    assert str(reflected)==kind
        for table in s.metadata.sorted_tables:
            assert [x["name"] for x in inspector.get_columns(table.name)]==list(table.columns.keys())
            assert inspector.get_pk_constraint(table.name)["constrained_columns"]==[x.name for x in table.primary_key]
            actual={tuple(fk["constrained_columns"]):fk["options"].get("ondelete") for fk in inspector.get_foreign_keys(table.name)}
            for fk in table.foreign_key_constraints:
                assert actual[tuple(fk.column_keys)]==fk.ondelete
            actual_indexes={i["name"] for i in inspector.get_indexes(table.name)}
            assert {i.name for i in table.indexes}<=actual_indexes
            assert {i.name for i in table.constraints if isinstance(i,sa.CheckConstraint) and i.name is not None} <= {
                i["name"] for i in inspector.get_check_constraints(table.name)}
        assert MigrationContext.configure(c).get_current_revision()=="0009_template_delete"
        cats=c.execute(sa.select(s.exercise_categories).order_by(s.exercise_categories.c.sort_order)).mappings().all()
        assert [x["name"] for x in cats]==["Barbell","Dumbbell","Machine/Other","Bodyweight","Assisted Bodyweight","Reps Only","Cardio","Duration"]
        assert [x["id"] for x in cats]==list(range(1,9))
        assert [x["measurement_kind"] for x in cats]==["reps"]*6+["duration_distance","duration"]
        parts=c.execute(sa.select(s.body_parts).order_by(s.body_parts.c.sort_order)).mappings().all()
        assert [x["name"] for x in parts]==["None","Arms","Back","Cardio","Chest","Core","Full Body","Legs","Olympic","Other","Shoulders"]
        assert all(x["is_active"] for x in [*cats,*parts])


@pytest.mark.parametrize("category,actuals",[(1,{"actual_reps":8}),(7,{"actual_duration_seconds":600,"actual_distance_meters":"1500"}),(8,{"actual_duration_seconds":30})])
def test_measurements_atomic_rest_and_retry(engine,category,actuals):
    """All three modes complete without required weight and retry preserves actuals/timer."""
    with engine.begin() as c:
        owner,w,e,st=session(c,category=category)
        first=complete_set(c,st,owner,**actuals)
        repeated=complete_set(c,st,owner,actual_reps=999)
        assert first==repeated
        assert first["completed_at"]==first["rest_started_at"]
        assert first["rest_seconds"]==120
        assert first["actual_weight"] is None


@pytest.mark.parametrize("category,actuals",[(1,{}),(1,{"actual_reps":0}),(1,{"actual_duration_seconds":5}),
 (7,{"actual_duration_seconds":10}),(7,{"actual_distance_meters":10}),(7,{"actual_reps":1,"actual_duration_seconds":10,"actual_distance_meters":10}),
 (8,{"actual_reps":1,"actual_duration_seconds":10}),(8,{"actual_duration_seconds":-1})])
def test_invalid_measurements(engine,category,actuals):
    """Missing, wrong-mode, zero and negative actual values fail at row/commit boundaries."""
    def operation(c):
        owner,w,e,st=session(c,category=category)
        complete_set(c,st,owner,**actuals)
    rejects(engine,operation)


@pytest.mark.parametrize("weight,unit",[(None,"kg"),(1,None),(1,"oz"),(-1,"kg"),("NaN","kg")])
def test_weight_pairs_invalid(engine,weight,unit):
    """Missing unit/value, unsupported units, negative and nonfinite weight are rejected."""
    def operation(c):
        owner,w,e,st=session(c)
        complete_set(c,st,owner,actual_reps=4,actual_weight=weight,weight_unit=unit)
    rejects(engine,operation)


def test_zero_weight_is_explicit_and_optional_units(engine):
    """Zero is retained as a supplied value rather than treated as missing."""
    with engine.begin() as c:
        owner,w,e,st=session(c)
        result=complete_set(c,st,owner,actual_reps=2,actual_weight=0,weight_unit="kg")
        assert result["actual_weight"]==0 and result["weight_unit"]=="kg"


@pytest.mark.parametrize("case",["missing","wrong","both"])
def test_exact_source_subtype(engine,case):
    """Subtype guards run at transaction end and reject missing, wrong and duplicate subtypes."""
    def operation(c):
        u=user(c)
        ex=c.execute(s.exercises.insert().values(name="Invalid source",source_type="provider",category_id=1,body_part_id=1,measurement_kind="reps").returning(s.exercises.c.id)).scalar_one()
        if case in ("wrong","both"): c.execute(s.custom_exercises.insert().values(exercise_id=ex,created_by_user_id=u))
        if case=="both": c.execute(s.provider_exercises.insert().values(exercise_id=ex,provider_name="exercisedb",provider_exercise_id=str(uuid4()),last_synced_at=sa.func.now()))
    rejects(engine,operation)


@pytest.mark.parametrize("case",["template","sample","session","owner_edit","source_edit"])
def test_ownership_and_parent_changes(engine,case):
    """Check direct attachment and later parent edits, not just unguessable IDs."""
    def operation(c):
        a,b=user(c),user(c)
        ex=exercise(c,owner=a)
        if case=="template": template(c,owner=b,exercise_id=ex)
        elif case=="sample": template(c,exercise_id=ex)
        elif case=="session": session(c,owner=b,ex=ex)
        else:
            template(c,owner=a,exercise_id=ex)
            if case=="owner_edit": c.execute(s.custom_exercises.update().where(s.custom_exercises.c.exercise_id==ex).values(created_by_user_id=b))
            else: c.execute(s.exercises.update().where(s.exercises.c.id==ex).values(source_type="provider"))
    rejects(engine,operation)


def test_unsealed_and_malformed_capture(engine):
    """A half-capture cannot commit; malformed/reordered/extra/missing JSON cannot be sealed."""
    rejects(engine,lambda c:session(c,seal=False))
    for mode in ("empty","unknown","wrong_type","missing","changed_target"):
        def operation(c):
            owner,w,e,st=session(c,seal=False)
            snap=c.execute(sa.text("SELECT usc_snapshot(to_jsonb(w)) FROM workout_sessions w WHERE id=:id"),{"id":w}).scalar_one()
            if mode=="empty": snap["exercises"]=[]
            if mode=="unknown": snap["unknown"]=1
            if mode=="wrong_type": snap["exercises"][0]["position"]="1"
            if mode=="missing": del snap["exercises"][0]["sets"][0]["target_reps"]
            if mode=="changed_target": snap["exercises"][0]["sets"][0]["target_reps"]=100
            c.execute(s.workout_sessions.update().where(s.workout_sessions.c.id==w).values(starting_plan_snapshot=snap))
        rejects(engine,operation)


def test_permanent_source_and_unperformed_removal_preserve_start(engine):
    """Delete live plan/catalog/unused execution rows without losing initial targets or UUIDs."""
    with engine.begin() as c:
        owner=user(c)
        plan=template(c,owner=owner,category=7)
        owner,w,e,st=session(c,owner=owner,source=plan)
        original=c.execute(sa.select(s.workout_sessions.c.starting_plan_snapshot).where(s.workout_sessions.c.id==w)).scalar_one()
        c.execute(s.session_sets.delete().where(s.session_sets.c.id==st))
        c.execute(s.workout_templates.delete().where(s.workout_templates.c.id==plan[0]))
        c.execute(s.exercises.delete().where(s.exercises.c.id==plan[1]))
        row=c.execute(sa.select(s.workout_sessions).where(s.workout_sessions.c.id==w)).mappings().one()
        assert row["starting_plan_snapshot"]==original and row["source_template_id"] is None
        assert row["source_template_id_snapshot"]==plan[0]
        assert original["exercises"][0]["sets"][0]["target_distance_meters"]=="1500.000"


@pytest.mark.parametrize("kind",["source_id_reuse","initial_id_reuse","initial_number_reuse","snapshot_edit","live_detach"])
def test_historical_identity_and_detachment(engine,kind):
    """Historical UUIDs cannot be forged, reattached or used to recreate an initial row."""
    def operation(c):
        owner=user(c); plan=template(c,owner=owner)
        owner,w,e,st=session(c,owner=owner,source=plan)
        if kind=="snapshot_edit":
            c.execute(s.workout_sessions.update().where(s.workout_sessions.c.id==w).values(starting_plan_snapshot={}))
        elif kind=="live_detach":
            c.execute(s.session_exercises.update().where(s.session_exercises.c.id==e).values(exercise_id=None))
        else:
            c.execute(s.session_sets.delete().where(s.session_sets.c.id==st))
            if kind=="source_id_reuse":
                c.execute(s.workout_templates.delete().where(s.workout_templates.c.id==plan[0]))
                c.execute(s.workout_templates.insert().values(id=plan[0],name="Impersonation",template_type="personal",owner_user_id=owner))
            else:
                c.execute(s.session_sets.insert().values(id=st if kind=="initial_id_reuse" else uuid4(),session_exercise_id=e,set_number=1,status="pending",was_in_starting_plan=False))
    rejects(engine,operation)


@pytest.mark.parametrize("case",["set_delete","rewind","actual_edit","parent_delete","exercise_parent_delete","timestamp_edit"])
def test_completed_history_guards(engine,case):
    """Protect completed actuals and parents including attempts to rewind then delete."""
    def operation(c):
        owner,w,e,st=session(c); complete_set(c,st,owner,actual_reps=8)
        if case=="set_delete": c.execute(s.session_sets.delete().where(s.session_sets.c.id==st))
        elif case=="rewind": c.execute(s.session_sets.update().where(s.session_sets.c.id==st).values(status="pending",completed_at=None,rest_started_at=None))
        elif case=="actual_edit": c.execute(s.session_sets.update().where(s.session_sets.c.id==st).values(actual_reps=20))
        elif case=="parent_delete": c.execute(s.workout_sessions.delete().where(s.workout_sessions.c.id==w))
        elif case=="exercise_parent_delete": c.execute(s.session_exercises.delete().where(s.session_exercises.c.id==e))
        else: c.execute(s.session_sets.update().where(s.session_sets.c.id==st).values(completed_at=sa.func.now()))
    rejects(engine,operation)


@pytest.mark.parametrize("case",["terminal_missing_time","early_set","late_finish","rest_end","terminal_rewind"])
def test_chronology_and_terminal_rules(engine,case):
    """Validate both row-local timestamps and the parent session chronology."""
    def operation(c):
        owner,w,e,st=session(c)
        started=c.execute(sa.select(s.workout_sessions.c.started_at).where(s.workout_sessions.c.id==w)).scalar_one()
        if case=="terminal_missing_time": c.execute(s.workout_sessions.update().where(s.workout_sessions.c.id==w).values(status="completed"))
        elif case=="early_set": c.execute(s.session_sets.update().where(s.session_sets.c.id==st).values(status="completed",actual_reps=1,completed_at=started-timedelta(seconds=1),rest_started_at=started-timedelta(seconds=1)))
        else:
            complete_set(c,st,owner,actual_reps=1)
            if case=="rest_end": c.execute(s.session_sets.update().where(s.session_sets.c.id==st).values(rest_ended_at=started-timedelta(seconds=1)))
            elif case=="late_finish": c.execute(s.workout_sessions.update().where(s.workout_sessions.c.id==w).values(status="completed",finished_at=started))
            else:
                c.execute(s.workout_sessions.update().where(s.workout_sessions.c.id==w).values(status="completed",finished_at=sa.func.clock_timestamp()))
                c.execute(s.workout_sessions.update().where(s.workout_sessions.c.id==w).values(status="in_progress",finished_at=None))
    rejects(engine,operation)


def test_one_active_concurrency_and_release(engine):
    """Competing transactions cannot reserve two active slots; terminal status releases it."""
    with engine.begin() as c: owner=user(c)
    def start():
        try:
            with engine.begin() as c: return session(c,owner=owner)[1]
        except sa.exc.IntegrityError: return None
    with ThreadPoolExecutor(max_workers=2) as pool:
        ids=list(pool.map(lambda _:start(),range(2)))
    assert sum(x is not None for x in ids)==1
    with engine.begin() as c:
        c.execute(s.workout_sessions.update().where(s.workout_sessions.c.id==next(x for x in ids if x)).values(status="completed",finished_at=sa.func.clock_timestamp()))
        session(c,owner=owner)


def test_plan_and_repeat_upgrade_are_read_only_at_head(engine):
    """No migration/seed recreation at head and stale approval tokens fail."""
    with engine.connect() as c:
        details,token=migration_plan(c,database_url())
        assert details["current_revision"]=="0009_template_delete" and details["planned_migrations"]==[]
        count=c.execute(sa.select(sa.func.count()).select_from(s.exercise_categories)).scalar_one()
    config=alembic_config()
    config.attributes["disposable_test"]=True
    command.upgrade(config,"head")
    with engine.connect() as c:
        assert c.execute(sa.select(sa.func.count()).select_from(s.exercise_categories)).scalar_one()==count


def test_timestamp_server_maintenance(engine):
    """Ignore caller-supplied modification time and reject edits to creation time."""
    with engine.begin() as c:
        owner=user(c)
        before=c.execute(sa.select(s.users).where(s.users.c.id==owner)).mappings().one()
        c.execute(s.users.update().where(s.users.c.id==owner).values(display_name="Updated synthetic participant",updated_at=datetime(2000,1,1,tzinfo=timezone.utc)))
        after=c.execute(sa.select(s.users).where(s.users.c.id==owner)).mappings().one()
        assert after["created_at"]==before["created_at"] and after["updated_at"]>=before["updated_at"]
    rejects(engine,lambda c:c.execute(s.users.update().where(s.users.c.id==owner).values(created_at=datetime(2000,1,1,tzinfo=timezone.utc))))


def new_disposable_database(engine, suffix):
    """Create another isolated test database for lifecycle cases with no application rows."""
    name="unshaken_foundation_test_"+suffix+"_"+uuid4().hex[:8]
    assert name.startswith("unshaken_foundation_test_")
    with engine.connect().execution_options(isolation_level="AUTOCOMMIT") as c:
        c.exec_driver_sql("CREATE DATABASE "+c.dialect.identifier_preparer.quote(name))
    return database_url().set(database=name)


def test_fresh_downgrade_upgrade_and_seed_conflict(engine,monkeypatch):
    """Rollback fresh disposable data; conflicts leave custom data/revision unchanged."""
    url=new_disposable_database(engine,"rollback")
    with monkeypatch.context() as patch:
        patch.setenv("DATABASE_URL",url.render_as_string(hide_password=False))
        cfg=alembic_config()
        cfg.attributes["disposable_test"]=True
        command.upgrade(cfg,"head")
        command.check(cfg)
        with pytest.raises(RuntimeError,match="disposable"):
            patch.delenv("USC_ALLOW_DISPOSABLE_DOWNGRADE",raising=False)
            command.downgrade(cfg,"base")
        patch.setenv("USC_ALLOW_DISPOSABLE_DOWNGRADE","1")
        command.downgrade(cfg,"base")
        with database_engine(url).connect() as c:
            assert set(sa.inspect(c).get_table_names())=={"alembic_version"}
        command.upgrade(cfg,"head")
        with database_engine(url).connect() as c:
            assert c.exec_driver_sql("SELECT count(*) FROM body_parts").scalar_one()==11
    url=new_disposable_database(engine,"conflict")
    with monkeypatch.context() as patch:
        patch.setenv("DATABASE_URL",url.render_as_string(hide_password=False))
        cfg=alembic_config(); cfg.attributes["disposable_test"]=True
        command.upgrade(cfg,"0001_database_foundation")
        with database_engine(url).begin() as c:
            c.exec_driver_sql("INSERT INTO body_parts(id,name,sort_order,is_active) VALUES (1,'Custom retained choice',1,true)")
        with pytest.raises(RuntimeError,match="conflict"):
            command.upgrade(cfg,"head")
        with database_engine(url).connect() as c:
            assert c.exec_driver_sql("SELECT name FROM body_parts WHERE id=1").scalar_one()=="Custom retained choice"
            assert c.exec_driver_sql("SELECT count(*) FROM exercise_categories").scalar_one()==0
            assert MigrationContext.configure(c).get_current_revision()=="0001_database_foundation"


@pytest.mark.parametrize("case",["entry","set","orphan_session","orphan_copy"])
def test_source_lineage_is_not_merely_a_uuid(engine,case):
    """Reject another plan's entries/sets and fabricated original-only identities."""
    def operation(c):
        owner=user(c); a=template(c,owner=owner); b=template(c,owner=owner)
        if case=="entry": session(c,owner=owner,source=(a[0],a[1],b[2],a[3]))
        elif case=="set": session(c,owner=owner,source=(a[0],a[1],a[2],b[3]))
        elif case=="orphan_copy": c.execute(s.workout_templates.insert().values(name="Forged copy",owner_user_id=owner,template_type="personal",copied_from_template_id_snapshot=uuid4()))
        else: c.execute(s.workout_sessions.insert().values(user_id=owner,name_snapshot="Forged session",status="in_progress",source_template_id_snapshot=uuid4(),source_template_type_snapshot="personal",source_template_version=1,template_update_status="pending"))
    rejects(engine,operation)


def test_saved_performance_survives_source_deletion(engine):
    """Completed values and starting evidence survive real catalog/template deletion."""
    with engine.begin() as c:
        owner=user(c); plan=template(c,owner=owner)
        owner,w,e,st=session(c,owner=owner,source=plan)
        complete_set(c,st,owner,actual_reps=9,actual_weight=0,weight_unit="lb")
        c.execute(s.workout_sessions.update().where(s.workout_sessions.c.id==w).values(status="completed",finished_at=sa.func.clock_timestamp(),template_update_requested=False,template_update_status="declined"))
        original=c.execute(sa.select(s.workout_sessions.c.starting_plan_snapshot).where(s.workout_sessions.c.id==w)).scalar_one()
        c.execute(s.workout_templates.delete().where(s.workout_templates.c.id==plan[0]))
        c.execute(s.exercises.delete().where(s.exercises.c.id==plan[1]))
        row=c.execute(sa.select(s.session_sets).where(s.session_sets.c.id==st)).mappings().one()
        assert row["actual_reps"]==9 and row["actual_weight"]==0 and row["source_template_set_id"] is None
        assert row["source_template_set_id_snapshot"]==plan[3]
        assert c.execute(sa.select(s.workout_sessions.c.starting_plan_snapshot).where(s.workout_sessions.c.id==w)).scalar_one()==original


def test_apply_copy_outcome_survives_target_deletion(engine):
    """A valid personal update outcome persists after its source is removed."""
    from app.db.operations import locked_template_update
    with engine.begin() as c:
        owner=user(c); plan=template(c, owner=owner)
        owner,w,e,st=session(c,owner=owner,source=plan)
        c.execute(s.workout_sessions.update().where(s.workout_sessions.c.id==w).values(status="completed",finished_at=sa.func.clock_timestamp(),template_update_requested=True))
        c.execute(s.workout_template_update_candidates.insert().values(session_id=w, expected_source_version=1,
                  target_plan={'name': 'Synthetic plan'}, request_fingerprint=b'\x01' * 32))
        with locked_template_update(c,w,owner):
            target=plan[0]
            c.execute(s.workout_sessions.update().where(s.workout_sessions.c.id==w).values(template_update_status="applied",applied_template_id=target,applied_template_id_snapshot=target,template_updated_at=sa.func.clock_timestamp()))
        c.execute(s.workout_templates.delete().where(s.workout_templates.c.id.in_([target,plan[0]])))
        row=c.execute(sa.select(s.workout_sessions).where(s.workout_sessions.c.id==w)).mappings().one()
        assert row["template_update_status"]=="applied" and row["applied_template_id"] is None
        assert row["applied_template_id_snapshot"]==target and row["source_template_id_snapshot"]==plan[0]


def test_template_version_preflight_requires_recorded_version(engine):
    """The service primitive detects a changed version before any mapping operation."""
    from app.db.operations import locked_template_update
    with engine.begin() as c:
        owner=user(c); plan=template(c,owner=owner)
        owner,w,e,st=session(c,owner=owner,source=plan)
        c.execute(s.workout_sessions.update().where(s.workout_sessions.c.id==w).values(status="completed",finished_at=sa.func.clock_timestamp(),template_update_requested=True))
        c.execute(s.workout_template_update_candidates.insert().values(session_id=w, expected_source_version=1,
                  target_plan={'name': 'Synthetic plan'}, request_fingerprint=b'\x01' * 32))
        c.execute(s.workout_templates.update().where(s.workout_templates.c.id==plan[0]).values(version=2))
        with pytest.raises(ValueError,match="version"):
            with locked_template_update(c,w,owner):
                pytest.fail("Changed source was allowed to enter optional mapping.")


def test_master_rename_does_not_change_captured_mode(engine):
    """Captured Cardio remains duration+distance after an editable display-name change."""
    with engine.connect() as c:
        transaction=c.begin()
        try:
            owner,w,e,st=session(c,category=7)
            c.execute(s.exercise_categories.update().where(s.exercise_categories.c.id==7).values(name="Renamed cardio choice"))
            result=complete_set(c,st,owner,actual_duration_seconds=20,actual_distance_meters=50)
            c.exec_driver_sql("SET CONSTRAINTS ALL IMMEDIATE")
            assert result["actual_reps"] is None
        finally: transaction.rollback()


@pytest.mark.parametrize("case",["wrong_owner","wrong_copy_source","missing_target","finish_without_choice"])
def test_optional_update_ownership_and_choice(engine,case):
    """Applied results require a real authorized target/source and an explicit finish answer."""
    def operation(c):
        owner=user(c); plan=template(c)
        owner,w,e,st=session(c,owner=owner,source=plan)
        if case=="finish_without_choice":
            c.execute(s.workout_sessions.update().where(s.workout_sessions.c.id==w).values(status="completed",finished_at=sa.func.clock_timestamp()))
            return
        c.execute(s.workout_sessions.update().where(s.workout_sessions.c.id==w).values(status="completed",finished_at=sa.func.clock_timestamp(),template_update_requested=True))
        target=uuid4()
        if case!="missing_target":
            target=c.execute(s.workout_templates.insert().values(name="Invalid optional target",template_type="personal",owner_user_id=user(c) if case=="wrong_owner" else owner).returning(s.workout_templates.c.id)).scalar_one()
        c.execute(s.workout_sessions.update().where(s.workout_sessions.c.id==w).values(template_update_status="applied",applied_template_id=target,applied_template_id_snapshot=target,template_updated_at=sa.func.clock_timestamp()))
    rejects(engine,operation)


@pytest.mark.parametrize("field,value",[("suggested_weight",2),("weight_unit","kg"),("target_reps",0),("target_duration_seconds",5)])
def test_template_measurement_and_weight_guards(engine,field,value):
    """Planned measurements/unit pairs are enforced independently of actual values."""
    def operation(c):
        owner=user(c); plan=template(c,owner=owner)
        c.execute(s.template_sets.update().where(s.template_sets.c.id==plan[3]).values(**{field:value}))
    rejects(engine,operation)


def test_completed_history_survives_failed_optional_transaction(engine):
    """A rolled-back optional update cannot roll back an already committed workout."""
    from app.db.operations import locked_template_update
    with engine.begin() as c:
        owner=user(c); plan=template(c,owner=owner)
        owner,w,e,st=session(c,owner=owner,source=plan)
        complete_set(c,st,owner,actual_reps=7)
        c.execute(s.workout_sessions.update().where(s.workout_sessions.c.id==w).values(status="completed",finished_at=sa.func.clock_timestamp(),template_update_requested=True))
        c.execute(s.workout_template_update_candidates.insert().values(session_id=w, expected_source_version=1,
                  target_plan={'name': 'Synthetic plan'}, request_fingerprint=b'\x01' * 32))
    with pytest.raises(RuntimeError,match="Synthetic"):
        with engine.begin() as c:
            with locked_template_update(c,w,owner):
                c.execute(s.workout_templates.update().where(s.workout_templates.c.id==plan[0]).values(name="Rolled back optional edit",version=2))
                raise RuntimeError("Synthetic optional failure")
    with engine.connect() as c:
        row=c.execute(sa.select(s.workout_sessions).where(s.workout_sessions.c.id==w)).mappings().one()
        assert row["status"]=="completed" and row["template_update_status"]=="pending"
        assert c.execute(sa.select(s.session_sets.c.actual_reps).where(s.session_sets.c.id==st)).scalar_one()==7
        assert c.execute(sa.select(s.workout_templates.c.version).where(s.workout_templates.c.id==plan[0])).scalar_one()==1


def test_concurrent_completion_returns_original_event(engine):
    """Two competing completion calls return one saved result and one timer start."""
    with engine.begin() as c: owner,w,e,st=session(c)
    def finish(reps):
        """Complete in a separate transaction and return its saved event record."""
        with engine.begin() as c: return complete_set(c,st,owner,actual_reps=reps)
    with ThreadPoolExecutor(max_workers=2) as pool:
        first,second=list(pool.map(finish,[6,12]))
    assert first==second and first["actual_reps"] in (6,12)


def test_existing_matching_seeds_and_unrelated_records_are_preserved(engine,monkeypatch):
    """Versioned seeding preserves custom rows and accepts exact matching seed identities."""
    url=new_disposable_database(engine,"preserve")
    with monkeypatch.context() as patch:
        patch.setenv("DATABASE_URL",url.render_as_string(hide_password=False))
        cfg=alembic_config(); cfg.attributes["disposable_test"]=True
        command.upgrade(cfg,"0001_database_foundation")
        with database_engine(url).begin() as c:
            c.exec_driver_sql("INSERT INTO body_parts(id,name,sort_order,is_active) VALUES (1,'None',1,true),(99,'Unrelated retained choice',99,true)")
        command.upgrade(cfg,"head"); command.upgrade(cfg,"head")
        with database_engine(url).connect() as c:
            assert c.exec_driver_sql("SELECT name FROM body_parts WHERE id=99").scalar_one()=="Unrelated retained choice"
            assert c.exec_driver_sql("SELECT count(*) FROM body_parts").scalar_one()==12
            assert c.exec_driver_sql("SELECT count(*) FROM exercise_categories").scalar_one()==8


def test_cli_target_confirmation_and_safe_errors(engine):
    """Only the exact current target/revision token can authorize an upgrade."""
    import subprocess
    import sys
    with engine.connect() as c:
        details,token=migration_plan(c,database_url())
    base=[sys.executable,"-m","app.db.cli"]
    rejected=subprocess.run(base+["upgrade","--approve-target","wrong-token"],capture_output=True,text=True)
    assert rejected.returncode==2 and "No migrations applied" in rejected.stdout
    accepted=subprocess.run(base+["upgrade","--approve-target",token],capture_output=True,text=True)
    assert accepted.returncode==0 and "Already at head" in accepted.stdout
    environment=dict(os.environ,DATABASE_URL="invalid SECRET_SENTINEL setting")
    failed=subprocess.run(base+["plan"],env=environment,capture_output=True,text=True)
    assert failed.returncode==1 and "SECRET_SENTINEL" not in failed.stdout+failed.stderr


def test_truncate_cannot_bypass_history_guards(engine):
    """Even a writer with TRUNCATE privilege cannot accidentally bypass row-delete guards."""
    rejects(engine,lambda c:c.exec_driver_sql("TRUNCATE workout_sessions CASCADE"))


@pytest.mark.parametrize("column",["category_id","body_part_id"])
def test_invalid_master_reference_is_rejected(engine,column):
    """A nonexistent master key fails the real FK rather than a later subtype check."""
    with pytest.raises(sa.exc.IntegrityError) as error:
        with engine.begin() as c:
            ex=exercise(c)
            c.execute(s.exercises.update().where(s.exercises.c.id==ex).values(**{column:32000}))
    assert error.value.orig.sqlstate=="23503"


@pytest.mark.parametrize("column,value",[("instructions",[12]),("target_muscles",["valid",12]),("raw_payload",[])])
def test_provider_json_shapes(engine,column,value):
    """Provider metadata is typed data, not arbitrary arrays or scalar payloads."""
    def operation(c):
        ex=exercise(c)
        c.execute(s.provider_exercises.update().where(s.provider_exercises.c.exercise_id==ex).values(**{column:value}))
    rejects(engine,operation)


def test_auth_storage_ownership_and_ciphertext_shape(engine):
    """Store multiple sessions and opaque Apple ciphertext with valid ownership."""
    with engine.begin() as c:
        owner, other = user(c), user(c)
        apple = c.execute(s.user_identities.insert().values(
            user_id=owner, provider="apple", issuer="synthetic-apple", subject=str(uuid4()),
        ).returning(s.user_identities.c.id)).scalar_one()
        google = c.execute(s.user_identities.insert().values(
            user_id=owner, provider="google", issuer="synthetic-google", subject=str(uuid4()),
        ).returning(s.user_identities.c.id)).scalar_one()
        c.execute(s.auth_sessions.insert(), [
            dict(token_hash=os.urandom(32), identity_id=apple, user_id=owner),
            dict(token_hash=os.urandom(32), identity_id=apple, user_id=owner),
        ])
        c.execute(s.apple_revocation_credentials.insert().values(
            identity_id=apple, ciphertext=b"synthetic opaque bytes", key_version="test-v1",
        ))
    rejects(engine, lambda c: c.execute(s.auth_sessions.insert().values(
        token_hash=os.urandom(32), identity_id=apple, user_id=other,
    )))
    rejects(engine, lambda c: c.execute(s.apple_revocation_credentials.insert().values(
        identity_id=google, ciphertext=b"synthetic opaque bytes", key_version="test-v1",
    )))
    rejects(engine, lambda c: c.execute(s.apple_revocation_credentials.update().where(
        s.apple_revocation_credentials.c.identity_id == apple,
    ).values(ciphertext=b"")))
    rejects(engine, lambda c: c.execute(s.user_identities.insert().values(
        user_id=owner, provider="microsoft", issuer="synthetic-microsoft", subject=str(uuid4()),
    )))


def test_auth_transaction_expiry(engine):
    """Reject consumption of an already expired authentication transaction."""
    tx = s.auth_transactions
    state = os.urandom(32)
    with engine.begin() as c:
        c.execute(tx.insert().values(
            state_hash=state, binding_hash=os.urandom(32), nonce_hash=os.urandom(32),
            provider="apple", purpose="login", return_path="/",
            created_at=sa.func.statement_timestamp() - sa.text("interval '6 minutes'"),
            expires_at=sa.func.statement_timestamp() - sa.text("interval '1 minute'"),
        ))

    rejects(engine, lambda c: c.execute(tx.update().where(tx.c.state_hash == state)
                                      .values(consumed_at=sa.func.statement_timestamp())))
    with engine.connect() as c:
        assert c.execute(sa.select(tx.c.consumed_at).where(tx.c.state_hash == state)).scalar_one() is None


def test_auth_transaction_concurrent_consumption(engine):
    """Only one consumer can claim the bound transaction, and replay cannot reset it."""
    tx = s.auth_transactions
    state, binding = os.urandom(32), os.urandom(32)
    with engine.begin() as c:
        c.execute(tx.insert().values(
            state_hash=state, binding_hash=binding, nonce_hash=os.urandom(32),
            provider="apple", purpose="login", return_path="/",
            expires_at=sa.func.statement_timestamp() + sa.text("interval '5 minutes'"),
        ))

    def consume(browser):
        """Claim the transaction only when its state and browser binding match."""
        with engine.begin() as c:
            return c.execute(tx.update().where(
                tx.c.state_hash == state, tx.c.binding_hash == browser,
                tx.c.provider == "apple", tx.c.purpose == "login", tx.c.consumed_at.is_(None),
            ).values(consumed_at=sa.func.statement_timestamp())).rowcount

    assert consume(os.urandom(32)) == 0
    with ThreadPoolExecutor(max_workers=2) as pool:
        assert sorted(pool.map(consume, (binding, binding))) == [0, 1]
    rejects(engine, lambda c: c.execute(tx.update().where(tx.c.state_hash == state).values(consumed_at=None)))


def test_pending_apple_cleanup(engine):
    """Delete expired credentials in bounded batches and retain live ones."""
    from app.db.auth_storage import admit_auth_source, clear_stale_auth_rows

    tx = s.auth_transactions
    pending = s.apple_onboarding_credentials
    expired = [os.urandom(32), os.urandom(32)]
    live = os.urandom(32)
    with engine.begin() as c:
        while any(clear_stale_auth_rows(c)):
            pass
        for state in (*expired, live):
            age = "6 minutes" if state in expired else "0 minutes"
            created = sa.func.statement_timestamp() - sa.cast(age, sa.Interval)
            c.execute(tx.insert().values(
                state_hash=state, binding_hash=os.urandom(32), nonce_hash=os.urandom(32),
                provider="apple", purpose="onboarding", return_path="/",
                verified_issuer="https://appleid.apple.com", verified_subject=str(uuid4()),
                created_at=created, expires_at=created + sa.text("interval '5 minutes'"),
            ))
            c.execute(pending.insert().values(
                state_hash=state, ciphertext=b"synthetic opaque bytes", key_version="test-v1",
            ))
        assert clear_stale_auth_rows(c, limit=1)[0] == 1
        assert clear_stale_auth_rows(c, limit=1)[0] == 1
        assert clear_stale_auth_rows(c, limit=1) == (0, 0)
        assert c.execute(sa.select(pending.c.state_hash)).scalars().all() == [live]
        source = os.urandom(32)
        other = os.urandom(32)
        for _ in range(10):
            assert admit_auth_source(c, source)
        assert not admit_auth_source(c, source)
        assert admit_auth_source(c, other)
        c.execute(s.auth_source_windows.update().where(s.auth_source_windows.c.source_hash == source)
                  .values(expires_at=sa.func.statement_timestamp() - sa.text("interval '1 second'")))
        assert clear_stale_auth_rows(c, limit=1) == (0, 1)
        assert admit_auth_source(c, source)


@pytest.mark.parametrize("exporter_outage", [False, True])
def test_browser_login_with_signed_google_fixture(engine, monkeypatch, tmp_path, exporter_outage):
    """Run signed Google proof through first login, session renewal and logout."""
    import json
    from types import SimpleNamespace
    from urllib.parse import parse_qs, urlsplit

    import httpx
    import jwt
    from cryptography.hazmat.primitives.asymmetric import rsa
    from fastapi.testclient import TestClient

    from app.auth.providers import Providers
    from app.auth.settings import load_auth_settings
    from app.main import app

    origin = "https://localhost:8443"
    issuer = "https://accounts.google.com"
    private_config = tmp_path / "synthetic-google.json"
    private_config.write_text(json.dumps({
        "origin": origin,
        "google_client_id": "google-fixture",
        "google_client_secret": "synthetic-secret",
    }))
    monkeypatch.setenv("USC_AUTH_SETTINGS_FILE", str(private_config))
    settings = load_auth_settings()
    assert settings.encryption_keys == {}
    subject = str(uuid4())
    issuer_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    jwk = jwt.algorithms.RSAAlgorithm.to_jwk(issuer_key.public_key(), as_dict=True)
    jwk["kid"] = "test-id"
    flow = {}
    exchanges = 0
    provider_available = True

    exporter = None
    if exporter_outage:
        from opentelemetry import trace
        from opentelemetry.sdk.trace import TracerProvider
        from opentelemetry.sdk.trace.export import SimpleSpanProcessor, SpanExporter

        class UnavailableExporter(SpanExporter):
            """Simulate a transport that raises on every span export."""

            def __init__(self):
                """Count failed export attempts by canonical HTTP operation."""
                self.attempted = set()

            def export(self, spans):
                """Fail after observing sanitized request span names."""
                self.attempted.update(span.name for span in spans)
                raise OSError("Synthetic telemetry transport outage")

        exporter = UnavailableExporter()
        provider = TracerProvider()
        provider.add_span_processor(SimpleSpanProcessor(exporter))
        monkeypatch.setattr(trace, "get_tracer", provider.get_tracer)

    def exchange(request):
        """Serve only the fixed Google endpoints with a local signed proof."""
        nonlocal exchanges
        if request.method == "GET":
            assert request.url == "https://www.googleapis.com/oauth2/v3/certs"
            return httpx.Response(200, json={"keys": [jwk]})
        assert request.url == "https://oauth2.googleapis.com/token"
        exchanges += 1
        if not provider_available:
            return httpx.Response(503)
        data = parse_qs(request.content.decode())
        assert data["redirect_uri"] == [f"{origin}/api/v1/auth/google/callback"]
        assert data["code"] == ["synthetic-code"]
        assert len(data["code_verifier"][0]) == 43
        now = datetime.now(timezone.utc)
        token = jwt.encode(
            dict(iss=issuer, sub=subject, aud="google-fixture", nonce=flow["nonce"][0],
                 iat=now, exp=now + timedelta(minutes=1)),
            issuer_key, algorithm="RS256", headers={"kid": "test-id"},
        )
        return httpx.Response(200, json={"id_token": token})

    with httpx.Client(transport=httpx.MockTransport(exchange)) as transport:
        providers = Providers(settings, transport)
        monkeypatch.setattr(app.state, "authentication", SimpleNamespace(
            settings=settings, engine=engine, providers=providers,
        ), raising=False)
        browser = TestClient(app, base_url=origin, follow_redirects=False,
                             client=("127.0.0.2" if exporter_outage else "127.0.0.1", 12345))
        initiated = browser.get("/api/v1/auth/google/start")
        assert initiated.status_code == 303
        flow.update(parse_qs(urlsplit(initiated.headers["location"]).query))
        callback_data = {"state": flow["state"][0], "code": "synthetic-code"}
        original_binding = browser.cookies["__Host-unshaken_login"]
        callback = browser.get("/api/v1/auth/google/callback", params=callback_data)
        assert callback.status_code == 303, callback.text
        assert callback.headers["location"] == f"{origin}/auth/complete"
        replay = TestClient(app, base_url=origin, follow_redirects=False)
        replay.cookies.set("__Host-unshaken_login", original_binding)
        denied = replay.get("/api/v1/auth/google/callback", params=callback_data)
        assert (denied.status_code, denied.headers["location"]) == (303, "/auth/error")
        assert denied.headers["cache-control"] == "no-store"
        assert exchanges == 1
        assert browser.get("/api/v1/auth/session").status_code == 401
        pending = browser.get("/api/v1/auth/onboarding").json()
        data = {"display_name": "Synthetic User", "preferred_weight_unit": "lb"}
        assert browser.post("/api/v1/auth/onboarding", json=data).status_code == 403
        completed = browser.post("/api/v1/auth/onboarding", json=data, headers={
            "Origin": origin, "X-CSRF-Token": pending["csrf_token"],
        })
        assert completed.status_code == 200, completed.text
        cookies = completed.headers.get_list("set-cookie")
        assert any("__Host-unshaken_session=" in cookie and "Secure" in cookie
                   and "HttpOnly" in cookie and "SameSite=lax" in cookie for cookie in cookies)
        current = browser.get("/api/v1/auth/session")
        assert current.status_code == 200, current.text
        assert set(current.json()) == {"display_name", "preferred_weight_unit", "csrf_token"}
        assert current.json()["preferred_weight_unit"] == "lb"
        assert current.headers["cache-control"] == "no-store"
        def sign_in(target):
            """Finish a fresh verified flow in the specified synthetic browser."""
            consent = target.get("/api/v1/auth/google/start")
            flow.update(parse_qs(urlsplit(consent.headers["location"]).query))
            return target.get("/api/v1/auth/google/callback", params={
                "code": "synthetic-code", "state": flow["state"][0],
            })

        provider_available = False
        unavailable = sign_in(browser)
        assert (unavailable.status_code, unavailable.headers["location"]) == (303, "/auth/error")
        assert unavailable.headers["cache-control"] == "no-store"
        assert browser.get("/api/v1/auth/session").status_code == 200
        provider_available = True

        other = TestClient(app, base_url=origin, follow_redirects=False,
                           client=("127.0.0.3" if exporter_outage else "127.0.0.4", 12345))
        assert sign_in(other).status_code == 303
        other_cookie = other.cookies["__Host-unshaken_session"]
        previous = browser.cookies["__Host-unshaken_session"]
        rotated = sign_in(browser)
        assert rotated.headers["location"] == f"{origin}/auth/complete"
        assert browser.cookies["__Host-unshaken_session"] != previous
        assert other.cookies["__Host-unshaken_session"] == other_cookie
        from app.auth.sessions import token_hash

        with engine.connect() as connection:
            sessions = s.auth_sessions.c
            assert connection.execute(sa.select(sessions.revoked_at).where(
                sessions.token_hash == token_hash(previous),
            )).scalar_one() is not None
            assert connection.execute(sa.select(sessions.revoked_at).where(
                sessions.token_hash == token_hash(other_cookie),
            )).scalar_one() is None
        assert other.get("/api/v1/auth/session").status_code == 200
        current = browser.get("/api/v1/auth/session")
        logout = browser.post("/api/v1/auth/logout", headers={
            "Origin": origin, "X-CSRF-Token": current.json()["csrf_token"],
        })
        assert logout.status_code == 200
        assert browser.get("/api/v1/auth/session").status_code == 401
        if exporter is not None:
            assert {
                "HTTP GET /api/v1/auth/google/callback",
                "HTTP POST /api/v1/auth/logout",
            } <= exporter.attempted


def test_inactive_providers_do_not_use_database_or_transport(engine, monkeypatch):
    """The public rollout rejects every inactive handler before side effects."""
    from types import SimpleNamespace

    from fastapi.testclient import TestClient

    from app.auth.settings import AuthSettings
    from app.main import app

    class NoDatabase:
        """Fail the test if an inactive route tries to create or update state."""

        def begin(self):
            """No transaction is authorized for an inactive route."""
            pytest.fail("Inactive authentication route opened a database transaction")

    class NoProviders:
        """Fail the test if an inactive route accesses the provider client."""

        def __getattr__(self, _name):
            """No provider method is authorized for these routes."""
            pytest.fail("Inactive authentication route accessed the provider client")

    origin = "https://localhost:8443"
    settings = AuthSettings(
        origin, "google-fixture", "synthetic-secret", "apple-fixture",
        "synthetic-team", "synthetic-key", "synthetic-PEM", "test.v1", {"test.v1": b"x" * 32},
    )
    monkeypatch.setattr(app.state, "authentication", SimpleNamespace(
        settings=settings, engine=NoDatabase(), providers=NoProviders(),
    ), raising=False)
    browser = TestClient(app, base_url=origin, follow_redirects=False)
    for path in ("/apple/start", "/microsoft/start"):
        assert browser.get("/api/v1/auth" + path).status_code == 404
    for path in ("/apple/callback", "/apple/notifications",
                 "/identities/apple/link", "/identities/google/link"):
        assert browser.post("/api/v1/auth" + path).status_code == 404

    from app.auth.sessions import create_session

    with engine.begin() as c:
        owner = user(c)
        identity = c.execute(s.user_identities.insert().values(
            provider="apple", issuer="https://appleid.apple.com",
            subject=str(uuid4()), user_id=owner,
        ).returning(s.user_identities.c.id)).scalar_one()
        session = create_session(c, owner, identity)
    app.state.authentication.engine = engine
    browser.cookies.set("__Host-unshaken_session", session)
    assert browser.get("/api/v1/auth/session").status_code == 401
    with engine.connect() as c:
        row = c.execute(sa.select(s.auth_sessions).where(
            s.auth_sessions.c.identity_id == identity,
        )).mappings().one()
        assert row["last_seen_at"] == row["created_at"]


def test_session_replacement_rolls_back_on_storage_failure(engine):
    """Keep the previous session when persisting its replacement fails."""
    from app.auth.sessions import create_session, replace_session, token_hash

    with engine.begin() as connection:
        owner = user(connection)
        identity = connection.execute(s.user_identities.insert().values(
            provider="google", issuer="https://accounts.google.com",
            subject=str(uuid4()), user_id=owner,
        ).returning(s.user_identities.c.id)).scalar_one()
        previous = create_session(connection, owner, identity)
    with pytest.raises(sa.exc.IntegrityError):
        with engine.begin() as connection:
            replace_session(connection, owner, uuid4(), previous)
    with engine.connect() as connection:
        active = connection.execute(sa.select(s.auth_sessions.c.revoked_at).where(
            s.auth_sessions.c.token_hash == token_hash(previous),
        )).scalar_one()
    assert active is None


def _google_session_for_test(connection, display_name, *, status="active", age=None, idle=None):
    """Insert a synthetic Google user and session for API boundary tests."""
    from app.auth.sessions import new_token, token_hash

    owner = connection.execute(s.users.insert().values(
        display_name=display_name, preferred_weight_unit="kg", status=status,
    ).returning(s.users.c.id)).scalar_one()
    identity = connection.execute(s.user_identities.insert().values(
        provider="google", issuer="https://accounts.google.com", subject=str(uuid4()),
        user_id=owner,
    ).returning(s.user_identities.c.id)).scalar_one()
    token = new_token()
    now = datetime.now(timezone.utc)
    connection.execute(s.auth_sessions.insert().values(
        token_hash=token_hash(token), user_id=owner, identity_id=identity,
        created_at=now - (age or timedelta()), last_seen_at=now - (idle or timedelta()),
    ))
    return token


@pytest.fixture
def auth_test_app(engine, monkeypatch):
    """Configure the actual API with a disposable engine and no provider calls."""
    from types import SimpleNamespace

    from app.auth.settings import AuthSettings
    from app.main import app

    settings = AuthSettings("https://localhost:8443", "test-google", "synthetic-client")
    monkeypatch.setattr(app.state, "authentication", SimpleNamespace(
        engine=engine, settings=settings,
    ), raising=False)
    return app, settings.origin


def test_current_user_and_logout_are_isolated(engine, auth_test_app):
    """Profiles and logout remain scoped to each browser's authenticated user."""
    from fastapi.testclient import TestClient

    app, origin = auth_test_app
    with engine.begin() as c:
        alice = _google_session_for_test(c, "Synthetic Alpha")
        bob = _google_session_for_test(c, "Synthetic Beta")
    client_a = TestClient(app, base_url=origin)
    client_b = TestClient(app, base_url=origin)
    client_a.cookies.set("__Host-unshaken_session", alice)
    client_b.cookies.set("__Host-unshaken_session", bob)
    alpha = client_a.get("/api/v1/auth/session").json()
    beta = client_b.get("/api/v1/auth/session").json()
    assert alpha["display_name"] == "Synthetic Alpha"
    assert beta["display_name"] == "Synthetic Beta"
    assert alpha["csrf_token"] != beta["csrf_token"]

    def logout(browser, token):
        """Request logout with the given browser and CSRF proof."""
        return browser.post("/api/v1/auth/logout", headers={
            "Origin": origin, "X-CSRF-Token": token,
        })

    assert logout(client_b, alpha["csrf_token"]).status_code == 403
    assert client_b.get("/api/v1/auth/session").status_code == 200
    assert logout(client_a, alpha["csrf_token"]).status_code == 200
    assert client_a.get("/api/v1/auth/session").status_code == 401
    assert client_b.get("/api/v1/auth/session").json()["display_name"] == "Synthetic Beta"


@pytest.mark.parametrize("status,age,idle", [
    ("active", timedelta(hours=1), timedelta(minutes=31)),
    ("active", timedelta(hours=8, minutes=1), timedelta(minutes=2)),
    ("disabled", timedelta(minutes=2), timedelta(minutes=1)),
], ids=["idle-expiry", "absolute-expiry", "disabled-user"])
def test_nonactive_session_is_rejected_by_api(engine, auth_test_app, status, age, idle):
    """Idle expiry, absolute expiry and disabled users fail at the API boundary."""
    from fastapi.testclient import TestClient

    from app.auth.sessions import csrf_token, token_hash

    app, origin = auth_test_app
    with engine.begin() as c:
        token = _google_session_for_test(c, "Synthetic Inactive", status=status, age=age, idle=idle)
        before = c.execute(sa.select(s.auth_sessions.c.last_seen_at).where(
            s.auth_sessions.c.token_hash == token_hash(token),
        )).scalar_one()
    browser = TestClient(app, base_url=origin)
    browser.cookies.set("__Host-unshaken_session", token)
    for response in (
        browser.get("/api/v1/auth/session"),
        browser.post("/api/v1/auth/logout", headers={
            "Origin": origin, "X-CSRF-Token": csrf_token(token),
        }),
    ):
        assert response.status_code == 401
        assert response.json()["error"]["code"] == "authentication_required"
    with engine.connect() as c:
        row = c.execute(sa.select(s.auth_sessions).where(
            s.auth_sessions.c.token_hash == token_hash(token),
        )).mappings().one()
        assert row["last_seen_at"] == before
        assert row["revoked_at"] is None


def test_concurrent_first_onboarding_creates_one_account(engine, auth_test_app):
    """Two independently verified browsers for one identity create one account."""
    from threading import Barrier

    from fastapi.testclient import TestClient
    from app.auth.flows import create_transaction
    from app.auth.sessions import csrf_token, new_token

    app, origin = auth_test_app
    subject = str(uuid4())
    names = [f"Synthetic {uuid4()}" for _ in range(2)]
    flows = [(new_token(), new_token()) for _ in range(2)]
    with engine.begin() as c:
        for state, binding in flows:
            create_transaction(c, provider="google", purpose="onboarding", state=state,
                               binding=binding, nonce=new_token(),
                               issuer="https://accounts.google.com", subject=subject)
    barrier = Barrier(2)

    def complete(flow, name):
        """Submit one legitimate onboarding flow at the concurrent boundary."""
        state, binding = flow
        browser = TestClient(app, base_url=origin)
        browser.cookies.set("__Host-unshaken_onboarding", state)
        browser.cookies.set("__Host-unshaken_login", binding)
        barrier.wait(timeout=5)
        response = browser.post("/api/v1/auth/onboarding", json={
            "display_name": name, "preferred_weight_unit": "lb",
        }, headers={"Origin": origin, "X-CSRF-Token": csrf_token(state, "onboarding")})
        return response.status_code, "__Host-unshaken_session" in browser.cookies

    with ThreadPoolExecutor(max_workers=2) as pool:
        responses = [pool.submit(complete, flow, name) for flow, name in zip(flows, names)]
        assert sorted(future.result(timeout=10) for future in responses) == [
            (200, True), (401, False),
        ]
    with engine.connect() as c:
        owner = c.execute(sa.select(s.user_identities.c.user_id).where(
            s.user_identities.c.subject == subject,
        )).scalar_one()
        assert c.execute(sa.select(sa.func.count()).select_from(s.users).where(
            s.users.c.display_name.in_(names),
        )).scalar_one() == 1
        assert c.execute(sa.select(sa.func.count()).select_from(s.auth_sessions).where(
            s.auth_sessions.c.user_id == owner,
        )).scalar_one() == 1

@pytest.fixture
def exercise_api(engine, auth_test_app, monkeypatch):
    """Use the real bounded execution boundary against the disposable database."""
    from fastapi.testclient import TestClient
    from app.db.readiness import DatabaseReadiness
    from app.auth.sessions import csrf_token
    app, origin = auth_test_app
    resources = DatabaseReadiness(engine.url)
    monkeypatch.setattr(app.state, "database_readiness", resources, raising=False)
    with engine.begin() as c:
        first = _google_session_for_test(c, "Exercise owner")
        second = _google_session_for_test(c, "Other exercise owner")
    browser = TestClient(app, base_url=origin, raise_server_exceptions=False)
    other = TestClient(app, base_url=origin, raise_server_exceptions=False)
    browser.cookies.set("__Host-unshaken_session", first)
    other.cookies.set("__Host-unshaken_session", second)
    yield browser, other, {"Origin": origin, "X-CSRF-Token": csrf_token(first)}, resources
    resources.shutdown()


def test_profile_patch_updates_only_caller_preferences_and_preserves_history(engine, exercise_api):
    """Reflect partial preferences in the session without changing identity or retained sets."""
    from app.auth.sessions import token_hash

    browser, other, headers, _ = exercise_api
    path = '/api/v1/profile'
    session_path = '/api/v1/auth/session'
    token = browser.cookies.get('__Host-unshaken_session')
    with engine.begin() as connection:
        identity = connection.execute(sa.select(s.user_identities).join(
            s.auth_sessions, s.auth_sessions.c.identity_id == s.user_identities.c.id,
        ).where(s.auth_sessions.c.token_hash == token_hash(token))).mappings().one()
        owner, workout, _, saved_set = session(connection, owner=identity['user_id'])
        complete_set(connection, saved_set, owner, actual_reps=8, actual_weight=25, weight_unit='kg')
        connection.execute(s.workout_sessions.update().where(s.workout_sessions.c.id == workout).values(
            status='completed', finished_at=sa.func.clock_timestamp()))
    history_path = f'/api/v1/workout-history/{workout}'
    history_response = browser.get(history_path)
    assert history_response.status_code == 200, history_response.text
    before = history_response.json()
    assert before['exercises'][0]['sets'][0]['weight_unit'] == 'kg'
    other_before = other.get(session_path).json()

    renamed = browser.patch(path, headers=headers, json={'display_name': '  Updated Synthetic Name  '})
    assert renamed.status_code == 200, renamed.text
    assert renamed.json() == {'display_name': 'Updated Synthetic Name', 'preferred_weight_unit': 'kg'}
    unit = browser.patch(path, headers=headers, json={'preferred_weight_unit': 'lb'})
    assert unit.status_code == 200, unit.text
    assert unit.json() == {'display_name': 'Updated Synthetic Name', 'preferred_weight_unit': 'lb'}
    current = browser.get(session_path).json()
    assert current == {**unit.json(), 'csrf_token': headers['X-CSRF-Token']}
    both = browser.patch(path, headers=headers, json={'display_name': 'Synthetic Edit', 'preferred_weight_unit': 'kg'})
    assert both.status_code == 200 and both.json() == {'display_name': 'Synthetic Edit', 'preferred_weight_unit': 'kg'}
    assert other.get(session_path).json() == other_before
    assert browser.get(history_path).json() == before
    with engine.connect() as connection:
        assert connection.execute(sa.select(s.user_identities).where(
            s.user_identities.c.id == identity['id'],
        )).mappings().one() == identity


def test_profile_patch_rejects_invalid_data_and_unverified_sessions(engine, exercise_api):
    """Enforce caller authentication, Origin and CSRF before any preference write."""
    from app.auth.sessions import csrf_token

    browser, other, headers, _ = exercise_api
    path = '/api/v1/profile'
    session_path = '/api/v1/auth/session'
    before = browser.get(session_path).json()
    other_token = other.cookies.get('__Host-unshaken_session')
    edit = {'preferred_weight_unit': 'lb'}
    for invalid in ({}, {'display_name': None}, {'preferred_weight_unit': None},
                    {'display_name': ' '}, {'display_name': 'a' * 151}, {'display_name': 'a\x00b'},
                    {'preferred_weight_unit': 'stone'}, {**edit, 'user_id': str(uuid4())},
                    {**edit, 'display_name': 123}):
        result = browser.patch(path, headers=headers, json=invalid)
        assert result.status_code == 422, invalid
        assert result.json()['error']['code'] == 'invalid_request'
    for untrusted in ({'Origin': headers['Origin']}, {**headers, 'Origin': 'https://example.invalid'},
                      {**headers, 'X-CSRF-Token': csrf_token(other_token)}):
        assert browser.patch(path, headers=untrusted, json=edit).status_code == 403
    assert browser.get(session_path).json() == before
    browser.cookies.clear()
    assert browser.patch(path, headers=headers, json=edit).status_code == 401
    with engine.begin() as connection:
        disabled = _google_session_for_test(connection, 'Disabled user', status='disabled')
        expired = _google_session_for_test(connection, 'Expired user', age=timedelta(hours=9), idle=timedelta(hours=9))
    for token in (disabled, expired):
        browser.cookies.set('__Host-unshaken_session', token)
        assert browser.patch(path, headers={**headers, 'X-CSRF-Token': csrf_token(token)}, json=edit).status_code == 401


def test_profile_patch_documents_openapi_and_safe_telemetry():
    """Expose explicit schemas and bounded telemetry labels for the profile route."""
    from app.main import app
    from app.telemetry.logging import safe_http_attributes, safe_labels

    document = app.openapi()
    patch = document['paths']['/api/v1/profile']['patch']
    assert {'200', '401', '403', '422', '500', '503'} <= set(patch['responses'])
    assert patch['responses']['200']['content']['application/json']['schema']['$ref'].endswith('/ProfilePreferences')
    contract = document['components']['schemas']['ProfilePatch']
    assert contract['minProperties'] == 1 and contract['additionalProperties'] is False
    assert set(contract['properties']) == {'display_name', 'preferred_weight_unit'}
    assert safe_http_attributes('/api/v1/profile', 'PATCH', 200, 'none')['http.route'] == '/api/v1/profile'
    assert safe_labels('profile.update', 'success') == {'operation': 'profile.update', 'outcome': 'success'}


def test_exercise_creation_and_search_ownership(engine, exercise_api):
    """Create both Bodyweight kinds and keep another person's custom rows private."""
    browser, other, headers, _ = exercise_api
    name = "Private " + str(uuid4())
    for kind in ["reps", "duration"]:
        response = browser.post("/api/v1/exercises", headers=headers, json={
            "name": "  " + name + "  ", "category_id": 4,
            "body_part_id": 1, "measurement_kind": kind,
        })
        assert response.status_code == 201, response.text
        assert response.json()["measurement_kind"] == kind
        assert response.json()["name"] == name
        assert response.json()["source_type"] == "custom"
    params = {"q": name, "live": "false", "limit": 1}
    response = browser.get("/api/v1/exercises/search", params=params)
    assert response.status_code == 200, response.text
    assert response.headers["cache-control"] == "no-store"
    first = response.json()
    assert first["stored_truncated"] and first["next_cursor"]
    second = browser.get("/api/v1/exercises/search", params={
        **params, "cursor": first["next_cursor"],
    }).json()
    assert second["items"][0]["id"] != first["items"][0]["id"]
    assert second["next_cursor"] is None
    assert other.get("/api/v1/exercises/search", params=params).json()["items"] == []
    mismatch = browser.get("/api/v1/exercises/search", params={
        **params, "q": "Different", "cursor": first["next_cursor"],
    })
    assert mismatch.status_code == 422
    assert mismatch.json()["error"]["request_id"] == mismatch.headers["X-Request-ID"]


def test_exercise_library_paginates_after_filtering_and_keeps_rows_private(engine, exercise_api, monkeypatch):
    """Keep ownership and filters in the SQL page even when a provider is configured."""
    from app.api import exercises as exercise_routes
    from app.auth.sessions import csrf_token

    browser, other, headers, _ = exercise_api
    path = '/api/v1/exercises'
    token = other.cookies.get('__Host-unshaken_session')
    other_headers = {'Origin': headers['Origin'], 'X-CSRF-Token': csrf_token(token)}
    name = 'Library fixture ' + str(uuid4())

    def create_custom(client, auth, category=1, body=2):
        """Create a visible or private test row through the normal API."""
        response = client.post(path, headers=auth, json={
            'name': name, 'category_id': category, 'body_part_id': body,
        })
        assert response.status_code == 201, response.text
        return response.json()['id']

    owned = [create_custom(browser, headers) for _ in range(2)]
    mismatched = {create_custom(browser, headers, category=2), create_custom(browser, headers, body=1)}
    foreign = create_custom(other, other_headers)
    inactive = create_custom(browser, headers)
    with engine.begin() as c:
        c.execute(s.exercises.update().where(s.exercises.c.id == UUID(inactive)).values(
            is_active=False, updated_at=sa.func.clock_timestamp(),
        ))
        shared = exercise(c)
        c.execute(s.exercises.update().where(s.exercises.c.id == shared).values(
            name=name, body_part_id=2, updated_at=sa.func.clock_timestamp(),
        ))

    def reject_provider_selection(*args):
        """Fail this test if browsing tries even to find a provider adapter."""
        pytest.fail('Stored library called the live provider path')

    monkeypatch.setattr(exercise_routes, 'configured_provider', reject_provider_selection)
    unfiltered = browser.get(path, params={'source_type': 'custom'})
    assert unfiltered.status_code == 200, unfiltered.text
    assert {item['id'] for item in unfiltered.json()['items']} == set(owned) | mismatched

    criteria = {'q': name, 'category_id': 1, 'body_part_id': 2, 'source_type': 'custom', 'limit': 1}
    first = browser.get(path, params=criteria)
    assert first.status_code == 200, first.text
    cursor = first.json()['next_cursor']
    assert cursor
    second = browser.get(path, params={**criteria, 'q': name.upper(), 'cursor': cursor})
    assert second.status_code == 200, second.text
    assert second.json()['next_cursor'] is None
    items = first.json()['items'] + second.json()['items']
    assert [item['id'] for item in items] == sorted(owned)
    assert all(item['source_type'] == 'custom' and item['source'] == 'stored' for item in items)
    assert all(item['category_id'] == 1 and item['body_part_id'] == 2 for item in items)
    for different in ({'q': 'different'}, {'category_id': 2}, {'body_part_id': 1}, {'source_type': 'provider'}):
        assert browser.get(path, params={**criteria, **different, 'cursor': cursor}).status_code == 422
    alternate = other.get(path, params=criteria).json()
    assert [item['id'] for item in alternate['items']] == [foreign]

    providers = browser.get(path, params={**criteria, 'source_type': 'provider'})
    assert providers.status_code == 200, providers.text
    assert [item['id'] for item in providers.json()['items']] == [str(shared)]
    assert providers.json()['items'][0]['source_type'] == 'provider'
    assert browser.get(path, params={'category_id': 32767}).json() == {'items': [], 'next_cursor': None}
    legacy = browser.get(path + '/search', params={'q': name, 'live': 'false', 'limit': 1}).json()
    assert 'source_type' not in legacy['items'][0]
    assert browser.get(path, params={'q': name, 'cursor': legacy['next_cursor']}).status_code == 422


def test_exercise_library_validates_inputs_and_documents_openapi(exercise_api):
    """Reject unsupported and malformed library inputs through shared errors."""
    browser, _, _, _ = exercise_api
    path = '/api/v1/exercises'
    for query in ('source_type=live_provider', 'category_id=0', 'category_id=1.0',
                  'body_part_id=32768', 'body_part_id=1&body_part_id=2',
                  'q=', 'q=%00', 'owner=other', 'live=true', 'cursor=bad', 'limit=51'):
        response = browser.get(path + '?' + query)
        assert response.status_code == 422, query
        assert response.json()['error']['code'] == 'invalid_request'
    assert browser.request('GET', path, content=b'not allowed').status_code == 422
    browser.cookies.clear()
    assert browser.get(path).status_code == 401

    from app.main import app

    contract = app.openapi()['paths'][path]['get']
    assert {param['name'] for param in contract['parameters']} == {
        'q', 'category_id', 'body_part_id', 'source_type', 'limit', 'cursor',
    }
    assert contract['responses']['200']['content']['application/json']['schema']['$ref'].endswith('/LibraryPage')


def test_template_create_replace_ownership_and_version(engine, exercise_api):
    """Complete plans are private and stale replacements cannot overwrite them."""
    browser, other, headers, _ = exercise_api
    exercise = browser.post('/api/v1/exercises', headers=headers, json={
        'name': 'Synthetic template exercise', 'category_id': 4,
        'body_part_id': 1, 'measurement_kind': 'reps',
    })
    assert exercise.status_code == 201
    plan = {'name': 'Synthetic plan', 'exercises': [{'exercise_id': exercise.json()['id'],
            'position': 1, 'sets': [{'set_number': 1, 'target_reps': 8}]}]}
    created = browser.post('/api/v1/workout-templates', headers=headers, json=plan)
    assert created.status_code == 201, created.text
    template_id = created.json()['id']
    replacement = dict(plan, expected_version=1, name='Changed synthetic plan')
    updated = browser.put('/api/v1/workout-templates/' + template_id, headers=headers, json=replacement)
    assert updated.status_code == 200, updated.text
    assert updated.json()['version'] == 2
    assert browser.put('/api/v1/workout-templates/' + template_id, headers=headers, json=replacement).status_code == 409
    from app.auth.sessions import csrf_token
    other_token = other.cookies.get('__Host-unshaken_session')
    other_headers = {'Origin': headers['Origin'], 'X-CSRF-Token': csrf_token(other_token)}
    assert other.put('/api/v1/workout-templates/' + template_id, headers=other_headers, json=replacement).status_code == 404
    assert other.post('/api/v1/workout-templates', headers=other_headers, json=plan).status_code == 404


def test_template_invalid_replacement_preserves_original(engine, exercise_api):
    """A failed whole-plan edit leaves its prior version and children intact."""
    browser, _, headers, _ = exercise_api
    exercise = browser.post('/api/v1/exercises', headers=headers, json={
        'name': 'Synthetic invalid-edit exercise', 'category_id': 4,
        'body_part_id': 1, 'measurement_kind': 'duration',
    }).json()
    entry = {'exercise_id': exercise['id'], 'position': 1,
             'sets': [{'set_number': 1, 'target_duration_seconds': 30}]}
    result = browser.post('/api/v1/workout-templates', headers=headers,
                          json={'name': 'Original', 'exercises': [entry]})
    assert result.status_code == 201, result.text
    template_id = result.json()['id']
    invalid = {'name': 'Replacement', 'expected_version': 1, 'exercises': [dict(
        entry, sets=[{'set_number': 1, 'target_reps': 10}])]}
    response = browser.put('/api/v1/workout-templates/' + template_id, headers=headers, json=invalid)
    assert response.status_code == 422, response.text
    with engine.connect() as connection:
        row = connection.execute(sa.select(s.workout_templates).where(
            s.workout_templates.c.id == UUID(template_id))).mappings().one()
        assert row['name'] == 'Original' and row['version'] == 1
        targets = connection.execute(sa.select(s.template_sets.c.target_duration_seconds).select_from(
            s.template_sets.join(s.template_exercises)).where(
                s.template_exercises.c.template_id == UUID(template_id))).scalars().all()
        assert targets == [30]


def test_template_saves_kind_targets_weights_order_and_default_rest(engine, exercise_api):
    """Save each approved target kind, preserving order, zero weight, and 120-second rest."""
    browser, _, headers, _ = exercise_api
    exercise_specs = [
        (1, None, {'target_reps': 8, 'suggested_weight': '0.000', 'weight_unit': 'kg'}),
        (8, None, {'target_duration_seconds': 45}),
        (7, None, {'target_duration_seconds': 60, 'target_distance_meters': '25.500',
                   'suggested_weight': '2.500', 'weight_unit': 'lb'}),
        (4, 'duration', {'target_duration_seconds': 30}),
    ]
    entries = []
    exercise_ids = []
    for position, (category, kind, target) in enumerate(exercise_specs, start=1):
        body = {'name': f'Synthetic kind {position}', 'category_id': category, 'body_part_id': 1}
        if kind is not None:
            body['measurement_kind'] = kind
        response = browser.post('/api/v1/exercises', headers=headers, json=body)
        assert response.status_code == 201, response.text
        exercise_ids.append(UUID(response.json()['id']))
        entries.append({'exercise_id': response.json()['id'], 'position': position,
                        'sets': [{'set_number': 1, **target}]})

    entries[0]['sets'] = [
        {'set_number': 2, 'target_reps': 10},
        entries[0]['sets'][0],
    ]
    entries.reverse()
    created = browser.post('/api/v1/workout-templates', headers=headers,
                           json={'name': 'Complete kinds', 'exercises': entries})
    assert created.status_code == 201, created.text
    assert created.json()['exercise_count'] == 4
    with engine.connect() as connection:
        rows = connection.execute(sa.select(
            s.exercises.c.id,
            s.template_sets.c.target_reps,
            s.template_sets.c.target_duration_seconds,
            s.template_sets.c.target_distance_meters,
            s.template_sets.c.suggested_weight,
            s.template_sets.c.weight_unit,
            s.template_sets.c.rest_seconds,
        ).select_from(
            s.template_sets.join(s.template_exercises).join(s.exercises)
        ).where(s.template_exercises.c.template_id == UUID(created.json()['id']))
         .order_by(s.template_exercises.c.position, s.template_sets.c.set_number)
        ).mappings().all()
    assert [row['id'] for row in rows] == [
        exercise_ids[0], exercise_ids[0], *exercise_ids[1:],
    ]
    assert rows[0]['target_reps'] == 8 and rows[0]['suggested_weight'] == 0
    assert rows[0]['weight_unit'] == 'kg'
    assert rows[1]['target_reps'] == 10 and rows[1]['suggested_weight'] is None
    assert rows[1]['weight_unit'] is None
    assert rows[2]['target_duration_seconds'] == 45 and rows[2]['suggested_weight'] is None
    assert rows[2]['weight_unit'] is None
    assert rows[3]['target_duration_seconds'] == 60 and rows[3]['target_distance_meters'] == 25.5
    assert rows[3]['suggested_weight'] == 2.5 and rows[3]['weight_unit'] == 'lb'
    assert rows[4]['target_duration_seconds'] == 30
    assert all(row['rest_seconds'] == 120 for row in rows)


def test_template_keeps_repeated_exercise_entries_distinct_and_ordered(engine, exercise_api):
    """Repeated exercise IDs remain separate entries in their explicit position order."""
    browser, _, headers, _ = exercise_api
    exercise = browser.post('/api/v1/exercises', headers=headers, json={
        'name': 'Synthetic repeated exercise', 'category_id': 1, 'body_part_id': 1,
    }).json()
    created = browser.post('/api/v1/workout-templates', headers=headers, json={
        'name': 'Repeated exercise plan',
        'exercises': [
            {'exercise_id': exercise['id'], 'position': 2,
             'sets': [{'set_number': 1, 'target_reps': 6}]},
            {'exercise_id': exercise['id'], 'position': 1,
             'sets': [{'set_number': 1, 'target_reps': 9}]},
        ],
    })
    assert created.status_code == 201, created.text
    with engine.connect() as connection:
        rows = connection.execute(sa.select(
            s.template_exercises.c.position,
            s.template_exercises.c.exercise_id,
            s.template_sets.c.target_reps,
        ).select_from(
            s.template_exercises.join(s.template_sets),
        ).where(s.template_exercises.c.template_id == UUID(created.json()['id'])
        ).order_by(s.template_exercises.c.position)).all()
    assert rows == [(1, UUID(exercise['id']), 9), (2, UUID(exercise['id']), 6)]


@pytest.mark.parametrize('missing', ['name', 'exercises', 'sets', 'target'])
def test_incomplete_template_has_specific_error_and_writes_nothing(engine, exercise_api, missing):
    """Absent required plan content maps to incomplete_template before any write."""
    browser, _, headers, _ = exercise_api
    exercise = browser.post('/api/v1/exercises', headers=headers, json={
        'name': 'Synthetic incomplete exercise', 'category_id': 1, 'body_part_id': 1,
    }).json()
    entry = {'exercise_id': exercise['id'], 'position': 1, 'sets': [{'set_number': 1}]}
    plan = {'name': 'Incomplete plan', 'exercises': [entry]}
    if missing == 'name':
        del plan['name']
    elif missing == 'exercises':
        plan['exercises'] = []
    elif missing == 'sets':
        plan['exercises'][0]['sets'] = []
    before = engine.connect()
    try:
        count_before = before.execute(sa.select(sa.func.count()).select_from(s.workout_templates)).scalar_one()
    finally:
        before.close()
    response = browser.post('/api/v1/workout-templates', headers=headers, json=plan)
    assert response.status_code == 422
    assert response.json()['error']['code'] == 'incomplete_template'
    with engine.connect() as connection:
        count_after = connection.execute(sa.select(sa.func.count()).select_from(s.workout_templates)).scalar_one()
    assert count_after == count_before


def test_template_rejects_malformed_fields_and_invalid_planned_rest(engine, exercise_api):
    """Malformed targets, order, owner fields, and client timer controls fail safely."""
    browser, _, headers, _ = exercise_api
    exercise = browser.post('/api/v1/exercises', headers=headers, json={
        'name': 'Synthetic malformed exercise', 'category_id': 1, 'body_part_id': 1,
    }).json()
    valid_entry = {'exercise_id': exercise['id'], 'position': 1,
                   'sets': [{'set_number': 1, 'target_reps': 8}]}
    invalid_plans = [
        {'name': 'Bad target', 'exercises': [{'exercise_id': exercise['id'], 'position': 1,
                                               'sets': [{'set_number': 1, 'target_reps': 8,
                                                         'target_duration_seconds': 30}]}]},
        {'name': 'Bad order', 'exercises': [valid_entry, dict(valid_entry)]},
        {'name': 'Bad set order', 'exercises': [{'exercise_id': exercise['id'], 'position': 1,
                                                  'sets': [{'set_number': 1, 'target_reps': 8},
                                                           {'set_number': 1, 'target_reps': 9}]}]},
        {'name': 'Bad position', 'exercises': [{'exercise_id': exercise['id'], 'position': 0,
                                                'sets': [{'set_number': 1, 'target_reps': 8}]}]},
        {'name': 'Name too long', 'exercises': [valid_entry], 'name': 'x' * 151},
        {'name': 'Bad weight pair', 'exercises': [{'exercise_id': exercise['id'], 'position': 1,
                                                    'sets': [{'set_number': 1, 'target_reps': 8,
                                                              'weight_unit': 'kg'}]}]},
        {'name': 'Timer override', 'exercises': [{'exercise_id': exercise['id'], 'position': 1,
                                                  'sets': [{'set_number': 1, 'target_reps': 8,
                                                            'rest_seconds': 601}]}]},
        {'name': 'Forged owner', 'owner_user_id': str(uuid4()), 'exercises': [valid_entry]},
        {'owner_user_id': str(uuid4())},
    ]
    with engine.connect() as connection:
        count_before = connection.execute(
            sa.select(sa.func.count()).select_from(s.workout_templates),
        ).scalar_one()
    for plan in invalid_plans:
        response = browser.post('/api/v1/workout-templates', headers=headers, json=plan)
        assert response.status_code == 422, response.text
        assert response.json()['error']['code'] == 'invalid_request'
    with engine.connect() as connection:
        count_after = connection.execute(
            sa.select(sa.func.count()).select_from(s.workout_templates),
        ).scalar_one()
    assert count_after == count_before


def test_template_foreign_private_exercise_is_not_disclosed(engine, exercise_api):
    """Shared exercises are accessible while foreign/private IDs use safe not-found."""
    browser, other, headers, _ = exercise_api
    private_exercise = browser.post('/api/v1/exercises', headers=headers, json={
        'name': 'Synthetic private template exercise', 'category_id': 1, 'body_part_id': 1,
    }).json()
    with engine.begin() as connection:
        shared_id = exercise(connection)
        inactive_id = exercise(connection)
        connection.execute(s.exercises.update().where(
            s.exercises.c.id == inactive_id,
        ).values(is_active=False))
    from app.auth.sessions import csrf_token
    other_token = other.cookies.get('__Host-unshaken_session')
    other_headers = {'Origin': headers['Origin'], 'X-CSRF-Token': csrf_token(other_token)}
    shared = other.post('/api/v1/workout-templates', headers=other_headers, json={
        'name': 'Shared exercise allowed', 'exercises': [{
            'exercise_id': str(shared_id), 'position': 1,
            'sets': [{'set_number': 1, 'target_reps': 8}],
        }],
    })
    assert shared.status_code == 201, shared.text
    response = other.post('/api/v1/workout-templates', headers=other_headers, json={
        'name': 'Foreign reference', 'exercises': [{
            'exercise_id': private_exercise['id'], 'position': 1,
            'sets': [{'set_number': 1, 'target_reps': 8}],
        }],
    })
    assert response.status_code == 404
    assert response.json()['error']['code'] == 'not_found'
    inactive = other.post('/api/v1/workout-templates', headers=other_headers, json={
        'name': 'Inactive reference', 'exercises': [{
            'exercise_id': str(inactive_id), 'position': 1,
            'sets': [{'set_number': 1, 'target_reps': 8}],
        }],
    })
    assert inactive.status_code == 404
    assert inactive.json()['error']['code'] == 'not_found'


def test_template_failure_after_replacement_rolls_back_everything(engine, exercise_api, monkeypatch):
    """An exception after child replacement preserves the previous plan and version."""
    browser, _, headers, _ = exercise_api
    exercise = browser.post('/api/v1/exercises', headers=headers, json={
        'name': 'Synthetic rollback exercise', 'category_id': 1, 'body_part_id': 1,
    }).json()
    entry = {'exercise_id': exercise['id'], 'position': 1,
             'sets': [{'set_number': 1, 'target_reps': 8}]}
    created = browser.post('/api/v1/workout-templates', headers=headers, json={
        'name': 'Before injected failure', 'exercises': [entry],
    })
    assert created.status_code == 201, created.text
    import app.db.workout_templates as template_db
    save_template = template_db.save_template

    def fail_after_write(connection, user_id, plan, template_id=None):
        """Raise after the function has issued its full transactional replacement."""
        save_template(connection, user_id, plan, template_id)
        raise RuntimeError('Synthetic template write failure')

    monkeypatch.setattr(template_db, 'save_template', fail_after_write)
    response = browser.put(
        '/api/v1/workout-templates/' + created.json()['id'], headers=headers,
        json={'name': 'Must roll back', 'expected_version': 1, 'exercises': [entry]},
    )
    assert response.status_code == 500
    assert response.json()['error']['code'] == 'internal_error'
    with engine.connect() as connection:
        row = connection.execute(sa.select(
            s.workout_templates.c.name, s.workout_templates.c.version,
        ).where(s.workout_templates.c.id == UUID(created.json()['id']))).one()
        targets = connection.execute(sa.select(s.template_sets.c.target_reps).select_from(
            s.template_sets.join(s.template_exercises)).where(
                s.template_exercises.c.template_id == UUID(created.json()['id']))).scalars().all()
    assert row == ('Before injected failure', 1)
    assert targets == [8]


def test_template_edit_does_not_rewrite_history_snapshot_or_actuals(engine, exercise_api):
    """Replacing a template leaves retained snapshots and completed actuals unchanged."""
    browser, _, headers, _ = exercise_api
    exercise = browser.post('/api/v1/exercises', headers=headers, json={
        'name': 'Synthetic snapshot exercise', 'category_id': 1, 'body_part_id': 1,
    }).json()
    entry = {'exercise_id': exercise['id'], 'position': 1,
             'sets': [{'set_number': 1, 'target_reps': 8}]}
    template = browser.post('/api/v1/workout-templates', headers=headers, json={
        'name': 'Snapshot source', 'exercises': [entry],
    })
    assert template.status_code == 201, template.text
    started = browser.post('/api/v1/workout-sessions', headers=headers, json={
        'template_id': template.json()['id'],
    })
    assert started.status_code == 201, started.text
    set_id = browser.get('/api/v1/workout-sessions/active').json()['exercises'][0]['sets'][0]['id']
    completed = browser.post(
        f'/api/v1/workout-sessions/{started.json()["id"]}/sets/{set_id}/complete',
        headers=headers, json={'actual_reps': 7, 'actual_weight': '0.000', 'weight_unit': 'kg'},
    )
    assert completed.status_code == 200, completed.text
    finished = browser.post(
        f'/api/v1/workout-sessions/{started.json()["id"]}/finish',
        headers=headers, json={'mode': 'complete', 'update_template': False},
    )
    assert finished.status_code == 200, finished.text
    replacement_entry = {'exercise_id': exercise['id'], 'position': 1,
                         'sets': [{'set_number': 1, 'target_reps': 12}]}
    updated = browser.put(
        '/api/v1/workout-templates/' + template.json()['id'], headers=headers,
        json={'name': 'Changed source', 'expected_version': 1,
              'exercises': [replacement_entry]},
    )
    assert updated.status_code == 200, updated.text
    with engine.connect() as connection:
        session = connection.execute(sa.select(
            s.workout_sessions.c.starting_plan_snapshot,
        ).where(s.workout_sessions.c.id == UUID(started.json()['id']))).scalar_one()
        actual = connection.execute(sa.select(
            s.session_sets.c.target_reps_snapshot,
            s.session_sets.c.actual_reps,
            s.session_sets.c.actual_weight,
            s.session_sets.c.weight_unit,
        ).select_from(s.session_sets.join(s.session_exercises)).where(
            s.session_exercises.c.session_id == UUID(started.json()['id']),
        )).one()
    assert session['exercises'][0]['sets'][0]['target_reps'] == 8
    assert actual == (8, 7, 0, 'kg')


def test_template_concurrent_edits_reject_stale_version(engine, exercise_api):
    """Two edits from one version serialize so only one replacement is accepted."""
    from fastapi.testclient import TestClient
    from app.auth.sessions import csrf_token
    from app.main import app

    browser, _, headers, _ = exercise_api
    exercise = browser.post('/api/v1/exercises', headers=headers, json={
        'name': 'Synthetic concurrent exercise', 'category_id': 1, 'body_part_id': 1,
    }).json()
    entry = {'exercise_id': exercise['id'], 'position': 1,
             'sets': [{'set_number': 1, 'target_reps': 8}]}
    template = browser.post('/api/v1/workout-templates', headers=headers, json={
        'name': 'Concurrent source', 'exercises': [entry],
    })
    assert template.status_code == 201, template.text
    token = browser.cookies.get('__Host-unshaken_session')
    csrf = {'Origin': headers['Origin'], 'X-CSRF-Token': csrf_token(token)}

    def replace(name):
        """Submit one independent full replacement using the same observed version."""
        client = TestClient(app, base_url=headers['Origin'], raise_server_exceptions=False)
        try:
            client.cookies.set('__Host-unshaken_session', token)
            return client.put('/api/v1/workout-templates/' + template.json()['id'],
                              headers=csrf, json={'name': name, 'expected_version': 1,
                                                  'exercises': [entry]})
        finally:
            client.close()

    with ThreadPoolExecutor(max_workers=2) as pool:
        responses = list(pool.map(replace, ['Concurrent A', 'Concurrent B']))
    assert sorted(response.status_code for response in responses) == [200, 409]
    with engine.connect() as connection:
        row = connection.execute(sa.select(
            s.workout_templates.c.name, s.workout_templates.c.version,
        ).where(s.workout_templates.c.id == UUID(template.json()['id']))).one()
    assert row[0] in {'Concurrent A', 'Concurrent B'} and row[1] == 2


def test_template_list_pages_owned_and_shared_templates(engine, exercise_api):
    """List duplicate names deterministically and hide foreign or archived plans."""
    from app.template_cursor import encode_template_cursor

    browser, other, headers, _ = exercise_api
    path = '/api/v1/workout-templates'
    created_exercise = browser.post('/api/v1/exercises', headers=headers, json={
        'name': 'Template read fixture', 'category_id': 1, 'body_part_id': 1,
    })
    assert created_exercise.status_code == 201, created_exercise.text
    # Each character takes six JSON bytes, so these pages exceed the former
    # 1024-character cursor limit and exercise the actual API round trip.
    plan = {'name': '\x01' * 150, 'exercises': [{
        'exercise_id': created_exercise.json()['id'], 'position': 1,
        'sets': [{'set_number': 1, 'target_reps': 8}],
    }]}
    owned = [browser.post(path, headers=headers, json=plan) for _ in range(3)]
    assert all(response.status_code == 201 for response in owned)
    hidden = owned.pop().json()['id']
    with engine.begin() as connection:
        shared, *_ = template(connection)
        connection.execute(s.workout_templates.update().where(
            s.workout_templates.c.id == UUID(hidden),
        ).values(archived_at=sa.func.clock_timestamp(), version=2,
                 updated_at=sa.func.clock_timestamp()))

    cursor = None
    saw_long_cursor = False
    items = []
    for _ in range(100):
        params = {'limit': 1, 'cursor': cursor} if cursor else {'limit': 1}
        page = browser.get(path, params=params)
        assert page.status_code == 200, page.text
        body = page.json()
        items.extend(body['items'])
        cursor = body['next_cursor']
        saw_long_cursor |= bool(cursor and len(cursor) > 1024)
        if cursor is None:
            break
    assert cursor is None
    assert saw_long_cursor
    ids = [item['id'] for item in items]
    assert len(ids) == len(set(ids))
    assert [item['id'] for item in items if item['template_type'] == 'personal'] == sorted(
        item.json()['id'] for item in owned)
    assert {'id': str(shared), 'name': 'Synthetic plan', 'template_type': 'sample',
            'version': 1, 'exercise_count': 1} in items
    assert hidden not in ids
    last = items[-1]
    empty = browser.get(path, params={'cursor': encode_template_cursor(last['name'], last['id'])})
    assert empty.status_code == 200
    assert empty.json() == {'items': [], 'next_cursor': None}
    assert all(item['template_type'] == 'sample' for item in other.get(path).json()['items'])
    assert browser.get(path, params={'cursor': 'invalid'}).status_code == 422
    assert browser.get(path, params={'limit': 0}).status_code == 422
    assert browser.get(path + '/' + hidden).status_code == 404
    browser.cookies.clear()
    assert browser.get(path).status_code == 401


def test_template_detail_is_ordered_and_version_consistent(engine, exercise_api):
    """Read a complete old or new plan and keep foreign template IDs private."""
    from app.api.workout_templates import Replacement
    from app.db.workout_templates import save_template

    browser, other, headers, _ = exercise_api
    path = '/api/v1/workout-templates'
    ex = browser.post('/api/v1/exercises', headers=headers, json={
        'name': 'Template details fixture', 'category_id': 1, 'body_part_id': 1,
    })
    assert ex.status_code == 201, ex.text
    exercise_id = ex.json()['id']
    weighted = {'set_number': 1, 'target_reps': 8, 'suggested_weight': '25.000', 'weight_unit': 'lb'}
    plan = {'name': 'Template detail ordering', 'exercises': [
        {'exercise_id': exercise_id, 'position': 2, 'sets': [{'set_number': 1, 'target_reps': 3}]},
        {'exercise_id': exercise_id, 'position': 1, 'sets': [{'set_number': 2, 'target_reps': 5}, weighted]},
    ]}
    created = browser.post(path, headers=headers, json=plan)
    assert created.status_code == 201, created.text
    template_id = UUID(created.json()['id'])
    detail_path = f'{path}/{template_id}'
    with engine.begin() as connection:
        owner = connection.execute(sa.select(s.workout_templates.c.owner_user_id).where(
            s.workout_templates.c.id == template_id,
        )).scalar_one()
        replacement = Replacement.model_validate(dict(plan, expected_version=1, exercises=[{
            'exercise_id': exercise_id, 'position': 3, 'sets': [{'set_number': 1, 'target_reps': 10}],
        }]))
        save_template(connection, owner, replacement, template_id)
        old = browser.get(detail_path)
        assert old.status_code == 200, old.text
        assert old.json()['version'] == 1
        assert [entry['position'] for entry in old.json()['exercises']] == [1, 2]
        entry = old.json()['exercises'][0]
        assert entry['name'] == 'Template details fixture' and entry['measurement_kind'] == 'reps'
        assert [target['set_number'] for target in entry['sets']] == [1, 2]
        assert {key: entry['sets'][0][key] for key in weighted} == weighted
    new = browser.get(detail_path)
    assert new.status_code == 200, new.text
    assert new.json()['version'] == 2 and new.json()['exercise_count'] == 1
    assert new.json()['exercises'][0]['position'] == 3
    missing = other.get(f'{path}/{uuid4()}')
    foreign = other.get(detail_path)
    assert missing.status_code == foreign.status_code == 404
    assert missing.json()['error']['code'] == foreign.json()['error']['code'] == 'not_found'
    with engine.begin() as connection:
        shared, *_ = template(connection)
    assert other.get(f'{path}/{shared}').json()['template_type'] == 'sample'


def test_template_openapi_documents_safe_responses_and_planned_rest():
    """OpenAPI exposes the read and write contracts and planned rest bounds."""
    from app.main import app

    document = app.openapi()
    create = document['paths']['/api/v1/workout-templates']['post']
    replace = document['paths']['/api/v1/workout-templates/{template_id}']['put']
    listing = document['paths']['/api/v1/workout-templates']['get']
    detail = document['paths']['/api/v1/workout-templates/{template_id}']['get']
    delete = document['paths']['/api/v1/workout-templates/{template_id}']['delete']
    assert {'201', '401', '403', '404', '409', '422', '500', '503'} <= set(create['responses'])
    assert {'200', '401', '403', '404', '409', '422', '500', '503'} <= set(replace['responses'])
    for route, model in [(listing, 'TemplatePage'), (detail, 'TemplateDetail')]:
        assert {'200', '401', '404', '422', '500', '503'} <= set(route['responses'])
        assert route['responses']['200']['content']['application/json']['schema']['$ref'].endswith('/' + model)
    target = document['components']['schemas']['Target']
    rest = target['properties']['rest_seconds']
    assert (rest['minimum'], rest['maximum'], rest['default']) == (0, 600, 120)
    assert {'204', '401', '403', '404', '422', '500', '503'} <= set(delete['responses'])
    assert 'content' not in delete['responses']['204']


def test_template_rest_bounds_readback_and_immutable_capture(exercise_api):
    """Default omitted rest, accept integer boundaries, and preserve active captures."""
    browser, _, headers, _ = exercise_api
    path = '/api/v1/workout-templates'
    ex = browser.post('/api/v1/exercises', headers=headers, json={
        'name': 'Planned rest fixture', 'category_id': 1, 'body_part_id': 1,
    }).json()['id']
    sets = [{'set_number': 1, 'target_reps': 8, 'rest_seconds': 0},
            {'set_number': 2, 'target_reps': 8, 'rest_seconds': 600},
            {'set_number': 3, 'target_reps': 8}]
    entry = {'exercise_id': ex, 'position': 1, 'sets': sets}
    plan = {'name': 'Planned rest', 'exercises': [entry]}
    created = browser.post(path, headers=headers, json=plan)
    assert created.status_code == 201, created.text
    identifier = created.json()['id']
    detail_path = f'{path}/{identifier}'
    detail = browser.get(detail_path).json()
    assert [target['rest_seconds'] for target in detail['exercises'][0]['sets']] == [0, 600, 120]
    started = browser.post('/api/v1/workout-sessions', headers=headers, json={'template_id': identifier})
    assert started.status_code == 201, started.text
    active_path = '/api/v1/workout-sessions/active'
    captured = browser.get(active_path).json()['starting_plan_snapshot']
    assert [target['rest_seconds'] for target in captured['exercises'][0]['sets']] == [0, 600, 120]
    for invalid in (-1, 601, None, True, '30', 30.5):
        bad = dict(entry, sets=[dict(sets[0], rest_seconds=invalid)])
        response = browser.put(detail_path, headers=headers, json=dict(plan, expected_version=1, exercises=[bad]))
        assert response.status_code == 422, (invalid, response.text)
    assert browser.get(detail_path).json() == detail
    replacement = dict(entry, sets=[dict(sets[0], rest_seconds=90)])
    updated = browser.put(detail_path, headers=headers, json=dict(plan, expected_version=1, exercises=[replacement]))
    assert updated.status_code == 200, updated.text
    assert browser.get(detail_path).json()['exercises'][0]['sets'][0]['rest_seconds'] == 90
    assert browser.get(active_path).json()['starting_plan_snapshot'] == captured


def test_template_rest_legacy_candidate_retry(engine, exercise_api):
    """Read a pre-rest candidate shape and digest without rewriting it on recovery."""
    import hashlib
    import json

    from app.auth.sessions import token_hash

    browser, _, headers, _ = exercise_api
    token = browser.cookies.get('__Host-unshaken_session')
    with engine.begin() as c:
        owner = c.execute(sa.select(s.auth_sessions.c.user_id).where(
            s.auth_sessions.c.token_hash == token_hash(token),
        )).scalar_one()
        plan = template(c, owner=owner)
        template_id, exercise_id, _, _ = plan
        _, workout, _, set_id = session(c, owner=owner, source=plan)
        complete_set(c, set_id, owner, actual_reps=7)
        # This is the old JSON shape, constructed independently of the new
        # Pydantic model and canonicalization implementation.
        old_plan = {'name': 'Legacy rest candidate', 'exercises': [{
            'exercise_id': str(exercise_id), 'position': 1, 'sets': [{
                'set_number': 1, 'target_reps': 9, 'target_duration_seconds': None,
                'target_distance_meters': None, 'suggested_weight': '25.000', 'weight_unit': 'kg',
            }],
        }]}
        old_bytes = json.dumps({'version': 1, 'plan': old_plan}, sort_keys=True,
                               separators=(',', ':'), ensure_ascii=False).encode()
        digest = hashlib.sha256(old_bytes).digest()
        c.execute(s.workout_sessions.update().where(s.workout_sessions.c.id == workout).values(
            status='completed', finished_at=sa.func.clock_timestamp(), template_update_requested=True,
        ))
        c.execute(s.workout_template_update_candidates.insert().values(
            session_id=workout, expected_source_version=1, target_plan=old_plan, request_fingerprint=digest,
        ))
    finish = f'/api/v1/workout-sessions/{workout}/finish'
    request = {'update_template': True, 'expected_version': 1, 'target_plan': old_plan}
    result = browser.post(finish, headers=headers, json=request)
    assert result.status_code == 200, result.text
    assert result.json()['template_update'] == 'applied'
    assert browser.post(finish, headers=headers, json=request).json() == result.json()
    detail = browser.get(f'/api/v1/workout-templates/{template_id}').json()
    assert detail['version'] == 2 and detail['exercises'][0]['sets'][0]['rest_seconds'] == 120
    with engine.connect() as c:
        stored = c.execute(sa.select(s.workout_template_update_candidates).where(
            s.workout_template_update_candidates.c.session_id == workout,
        )).mappings().one()
        assert stored['target_plan'] == old_plan and stored['request_fingerprint'] == digest


@pytest.fixture
def template_delete_url(engine):
    """Provision the synthetic execute-only login and remove it afterward."""
    role = 'usc_template_delete_executor'
    with engine.begin() as c:
        c.exec_driver_sql(f"CREATE ROLE {role} LOGIN NOINHERIT NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS PASSWORD 'synthetic-template-delete-only'")
        c.exec_driver_sql(f'GRANT USAGE ON SCHEMA public TO {role}')
        c.exec_driver_sql(f'GRANT EXECUTE ON FUNCTION public.usc_delete_personal_template(uuid,uuid) TO {role}')
    yield engine.url.set(username=role, password='synthetic-template-delete-only')
    with engine.begin() as c:
        c.exec_driver_sql(f'DROP OWNED BY {role}')
        c.exec_driver_sql(f'DROP ROLE {role}')


def test_template_delete_executor_detaches_live_links_and_retains_workouts(
        engine, exercise_api, monkeypatch, template_delete_url):
    """Exercise the real execute-only role, HTTP ownership and retained sessions."""
    from app.auth.sessions import csrf_token, token_hash
    from app.db.discard import template_delete_resource
    from app.db.workout_sessions import save_partial
    from app.main import app

    browser, other, headers, _ = exercise_api
    session_cookie = '__Host-unshaken_session'
    token = browser.cookies.get(session_cookie)
    other_headers = {**headers, 'X-CSRF-Token': csrf_token(other.cookies.get(session_cookie))}
    with engine.begin() as c:
        c.exec_driver_sql('CREATE ROLE usc_template_delete_test_runtime NOLOGIN')
        c.exec_driver_sql('GRANT USAGE ON SCHEMA public TO usc_template_delete_test_runtime')
        owner = c.execute(sa.select(s.auth_sessions.c.user_id).where(
            s.auth_sessions.c.token_hash == token_hash(token),
        )).scalar_one()
        plan = template(c, owner=owner)
        template_id, exercise_id, _, _ = plan
        _, completed, _, completed_set = session(c, owner=owner, source=plan)
        complete_set(c, completed_set, owner, actual_reps=7, actual_weight=25, weight_unit='kg')
        c.execute(s.workout_sessions.update().where(s.workout_sessions.c.id == completed).values(
            status='completed', finished_at=sa.func.clock_timestamp(), template_update_requested=False,
            template_update_status='declined',
        ))
        _, partial, _, partial_set = session(c, owner=owner, source=plan)
        complete_set(c, partial_set, owner, actual_reps=6)
        save_partial(c, owner, partial)
        _, active, _, active_set = session(c, owner=owner, source=plan)
        sample, *_ = template(c)

    path = f'/api/v1/workout-templates/{template_id}'
    assert browser.delete(path, headers={'Origin': headers['Origin']}).status_code == 403
    assert browser.delete(path, headers=headers).status_code == 503
    source = template_delete_url
    monkeypatch.setenv('DATABASE_TEMPLATE_DELETE_URL', source.set(database='wrong_database').render_as_string(hide_password=False))
    assert template_delete_resource() is None
    monkeypatch.setenv('DATABASE_TEMPLATE_DELETE_URL', engine.url.render_as_string(hide_password=False))
    assert template_delete_resource() is None
    monkeypatch.setenv('DATABASE_TEMPLATE_DELETE_URL', source.render_as_string(hide_password=False))
    resources = template_delete_resource()
    assert resources is not None
    monkeypatch.setattr(app.state, 'template_delete_database', resources, raising=False)
    try:
        with engine.connect() as c:
            assert not c.exec_driver_sql("SELECT has_function_privilege('public','public.usc_delete_personal_template(uuid,uuid)','EXECUTE')").scalar_one()
            assert not c.exec_driver_sql("SELECT has_function_privilege('usc_template_delete_test_runtime','public.usc_delete_personal_template(uuid,uuid)','EXECUTE')").scalar_one()
            for privilege in ('SELECT', 'DELETE'):
                assert not c.exec_driver_sql('SELECT has_table_privilege(%s,%s,%s)',
                    ('usc_template_delete_executor', 'public.workout_templates', privilege)).scalar_one()
            assert not c.exec_driver_sql("SELECT has_table_privilege('usc_template_delete_test_runtime','public.workout_templates','DELETE')").scalar_one()
        with pytest.raises(sa.exc.DBAPIError) as denied:
            with engine.begin() as c:
                c.exec_driver_sql('SET LOCAL ROLE usc_template_delete_test_runtime')
                c.exec_driver_sql('SELECT public.usc_delete_personal_template(%s,%s)', (template_id, owner))
        assert denied.value.orig.sqlstate == '42501'
        missing = other.delete(f'/api/v1/workout-templates/{uuid4()}', headers=other_headers)
        private = other.delete(path, headers=other_headers)
        shared = browser.delete(f'/api/v1/workout-templates/{sample}', headers=headers)
        assert missing.status_code == private.status_code == shared.status_code == 404
        assert private.json()['error']['code'] == missing.json()['error']['code'] == shared.json()['error']['code']

        # Confirm a successful protected statement rolls back as one operation,
        # even if a temporary table uses the same name as the real source table.
        with resources._engine.begin() as c:
            c.exec_driver_sql('SET LOCAL transaction_read_only = off')
            c.exec_driver_sql('CREATE TEMP TABLE workout_templates (id uuid) ON COMMIT DROP')
            c.exec_driver_sql('SET LOCAL search_path = pg_temp, public')
            assert c.exec_driver_sql('SELECT public.usc_delete_personal_template(%s,%s)',
                                     (template_id, owner)).scalar_one()
            c.rollback()
        assert browser.get(path).status_code == 200
        history_paths = [f'/api/v1/workout-history/{workout}' for workout in (completed, partial)]
        before = [browser.get(url).json() for url in history_paths]
        active_path = '/api/v1/workout-sessions/active'
        capture = browser.get(active_path).json()['starting_plan_snapshot']
        # The replacement and protected delete share the same operation lock.
        # Contention must time out without deleting any of the source plan.
        with engine.begin() as c:
            c.exec_driver_sql('SELECT pg_advisory_xact_lock(746231901)')
            with pytest.raises(sa.exc.DBAPIError) as blocked:
                with resources._engine.begin() as executor:
                    executor.exec_driver_sql('SET LOCAL transaction_read_only = off')
                    executor.exec_driver_sql("SET LOCAL lock_timeout = '150ms'")
                    executor.exec_driver_sql('SELECT public.usc_delete_personal_template(%s,%s)', (template_id, owner))
            assert blocked.value.orig.sqlstate == '55P03'
        assert browser.get(path).status_code == 200
        deleted = browser.delete(path, headers=headers)
        assert deleted.status_code == 204, deleted.text
        assert not deleted.content and browser.get(path).status_code == 404
        assert browser.delete(path, headers=headers).status_code == 404
        assert browser.get(active_path).json()['starting_plan_snapshot'] == capture
        for old, url in zip(before, history_paths, strict=True):
            current = browser.get(url).json()
            assert current['starting_plan_snapshot'] == old['starting_plan_snapshot']
            assert current['source_template_id_snapshot'] == str(template_id)
            assert current['exercises'][0]['sets'][0]['actual_reps'] == old['exercises'][0]['sets'][0]['actual_reps']

        with engine.connect() as c:
            assert c.execute(sa.select(s.workout_sessions.c.source_template_id).where(
                s.workout_sessions.c.id.in_((active, completed, partial)),
            )).scalars().all() == [None, None, None]
            assert c.execute(sa.select(s.template_exercises.c.id).where(
                s.template_exercises.c.template_id == template_id,
            )).all() == []
        finished_set = browser.post(f'/api/v1/workout-sessions/{active}/sets/{active_set}/complete',
                                    headers=headers, json={'actual_reps': 8})
        assert finished_set.status_code == 200, finished_set.text
        finish = {'update_template': True, 'expected_version': 1, 'target_plan': {'name': 'Unavailable source',
            'exercises': [{'exercise_id': str(exercise_id), 'position': 1,
                           'sets': [{'set_number': 1, 'target_reps': 8}]}]}}
        result = browser.post(f'/api/v1/workout-sessions/{active}/finish', headers=headers, json=finish)
        assert result.status_code == 200, result.text
        assert result.json()['template_update'] == 'conflict'
        assert browser.get(f'/api/v1/workout-history/{active}').status_code == 200
    finally:
        resources.shutdown()
        with engine.begin() as c:
            c.exec_driver_sql('DROP OWNED BY usc_template_delete_test_runtime')
            c.exec_driver_sql('DROP ROLE usc_template_delete_test_runtime')


@pytest.mark.parametrize(('break_capability', 'restore_capability'), [
    ('REVOKE EXECUTE ON FUNCTION public.usc_delete_personal_template(uuid,uuid) FROM usc_template_delete_executor',
     'GRANT EXECUTE ON FUNCTION public.usc_delete_personal_template(uuid,uuid) TO usc_template_delete_executor'),
    ('ALTER FUNCTION public.usc_delete_personal_template(uuid,uuid) RENAME TO usc_delete_personal_template_absent',
     'ALTER FUNCTION public.usc_delete_personal_template_absent(uuid,uuid) RENAME TO usc_delete_personal_template'),
    ('ALTER ROLE usc_template_delete_executor NOLOGIN', 'ALTER ROLE usc_template_delete_executor LOGIN'),
], ids=['execute-revoked', 'function-missing', 'login-refused'])
def test_template_delete_is_unavailable_until_fully_provisioned(
        engine, exercise_api, monkeypatch, template_delete_url, break_capability, restore_capability):
    """Return a safe 503, keep the plan, and recover once the capability is restored."""
    from app.db.discard import template_delete_resource
    from app.main import app

    browser, _, headers, _ = exercise_api
    exercise_id = browser.post('/api/v1/exercises', headers=headers, json={
        'name': 'Unprovisioned delete fixture', 'category_id': 1, 'body_part_id': 1,
    }).json()['id']
    created = browser.post('/api/v1/workout-templates', headers=headers, json={
        'name': 'Unprovisioned delete', 'exercises': [{
            'exercise_id': exercise_id, 'position': 1, 'sets': [{'set_number': 1, 'target_reps': 8}]}],
    })
    assert created.status_code == 201, created.text
    path = f'/api/v1/workout-templates/{created.json()["id"]}'
    monkeypatch.setenv('DATABASE_TEMPLATE_DELETE_URL', template_delete_url.render_as_string(hide_password=False))
    resources = template_delete_resource()
    assert resources is not None
    monkeypatch.setattr(app.state, 'template_delete_database', resources, raising=False)
    try:
        with engine.begin() as c:
            c.exec_driver_sql(break_capability)
        try:
            refused = browser.delete(path, headers=headers)
            assert refused.status_code == 503, refused.text
            assert refused.json()['error']['code'] == 'database_unavailable'
            assert 'usc_' not in refused.text
            assert browser.get(path).status_code == 200
        finally:
            with engine.begin() as c:
                c.exec_driver_sql(restore_capability)
        assert browser.delete(path, headers=headers).status_code == 204
        assert browser.get(path).status_code == 404
    finally:
        resources.shutdown()


def test_template_delete_after_applied_finish_update_retains_history(
        engine, exercise_api, monkeypatch, template_delete_url):
    """Detach a template that a finished workout already updated without losing that record."""
    from app.db.discard import template_delete_resource
    from app.main import app

    browser, _, headers, _ = exercise_api
    exercise_id = browser.post('/api/v1/exercises', headers=headers, json={
        'name': 'Applied delete fixture', 'category_id': 1, 'body_part_id': 1,
    }).json()['id']
    entry = {'exercise_id': exercise_id, 'position': 1,
             'sets': [{'set_number': 1, 'target_reps': 8, 'rest_seconds': 45}]}
    created = browser.post('/api/v1/workout-templates', headers=headers,
                           json={'name': 'Applied then deleted', 'exercises': [entry]})
    assert created.status_code == 201, created.text
    template_id = created.json()['id']
    path = f'/api/v1/workout-templates/{template_id}'
    workout = browser.post('/api/v1/workout-sessions', headers=headers, json={'template_id': template_id}).json()['id']
    active = browser.get('/api/v1/workout-sessions/active').json()
    completed = browser.post(
        f'/api/v1/workout-sessions/{workout}/sets/{active["exercises"][0]["sets"][0]["id"]}/complete',
        headers=headers, json={'actual_reps': 9, 'actual_weight': '20.000', 'weight_unit': 'kg'})
    assert completed.status_code == 200, completed.text
    finish_path = f'/api/v1/workout-sessions/{workout}/finish'
    finish = {'update_template': True, 'expected_version': 1, 'target_plan': {
        'name': 'Applied then deleted', 'exercises': [dict(entry, sets=[dict(entry['sets'][0], target_reps=10)])]}}
    finished = browser.post(finish_path, headers=headers, json=finish)
    assert finished.status_code == 200, finished.text
    assert finished.json()['template_update'] == 'applied'
    history_path = f'/api/v1/workout-history/{workout}'
    before = browser.get(history_path)
    assert before.status_code == 200, before.text
    query = sa.select(s.workout_sessions).where(s.workout_sessions.c.id == UUID(workout))
    candidates = sa.select(s.workout_template_update_candidates).where(
        s.workout_template_update_candidates.c.session_id == UUID(workout))
    with engine.connect() as c:
        row_before = dict(c.execute(query).mappings().one())
        candidate_before = c.execute(candidates).mappings().one()
    assert row_before['applied_template_id'] == UUID(template_id)

    monkeypatch.setenv('DATABASE_TEMPLATE_DELETE_URL', template_delete_url.render_as_string(hide_password=False))
    resources = template_delete_resource()
    assert resources is not None
    monkeypatch.setattr(app.state, 'template_delete_database', resources, raising=False)
    try:
        deleted = browser.delete(path, headers=headers)
        assert deleted.status_code == 204, deleted.text
    finally:
        resources.shutdown()
    assert browser.get(path).status_code == 404
    with engine.connect() as c:
        row_after = dict(c.execute(query).mappings().one())
        assert c.execute(candidates).mappings().one() == candidate_before
    # Only the two live links and the maintained row timestamp may change.
    assert row_after == dict(row_before, source_template_id=None, applied_template_id=None,
                             updated_at=row_after['updated_at'])
    after = browser.get(history_path)
    assert after.status_code == 200, after.text
    assert after.json()['starting_plan_snapshot'] == before.json()['starting_plan_snapshot']
    assert after.json()['exercises'][0]['sets'] == before.json()['exercises'][0]['sets']
    assert browser.post(finish_path, headers=headers, json=finish).json() == finished.json()


def test_template_delete_upgrade_from_0008_preserves_plan_and_history(engine, monkeypatch):
    """Install the new function on a populated disposable 0008 database."""
    url = new_disposable_database(engine, 'template_delete_upgrade')
    monkeypatch.setenv('DATABASE_URL', url.render_as_string(hide_password=False))
    cfg = alembic_config()
    cfg.attributes['disposable_test'] = True
    command.upgrade(cfg, '0008_classification_lock')
    db = database_engine(url)
    try:
        with db.begin() as c:
            owner = user(c)
            plan = template(c, owner=owner)
            _, workout, _, _ = session(c, owner=owner, source=plan)
            expected = c.execute(sa.select(s.workout_sessions).where(s.workout_sessions.c.id == workout)).mappings().one()
        command.upgrade(cfg, 'head')
        command.upgrade(cfg, 'head')
        with db.begin() as c:
            assert MigrationContext.configure(c).get_current_revision() == '0009_template_delete'
            assert c.execute(sa.select(s.workout_sessions).where(s.workout_sessions.c.id == workout)).mappings().one() == expected
            assert c.execute(sa.select(s.workout_templates.c.id).where(s.workout_templates.c.id == plan[0])).scalar_one() == plan[0]
            assert not c.exec_driver_sql("SELECT has_function_privilege('public','public.usc_delete_personal_template(uuid,uuid)','EXECUTE')").scalar_one()
    finally:
        db.dispose()


def test_start_template_and_adhoc_capture(engine, exercise_api):
    """Start seals source snapshots and prevents a second active draft."""
    browser, other, headers, _ = exercise_api
    exercise = browser.post('/api/v1/exercises', headers=headers, json={
        'name': 'Synthetic captured exercise', 'category_id': 4,
        'body_part_id': 1, 'measurement_kind': 'reps',
    }).json()
    plan = {'name': 'Captured plan', 'exercises': [{'exercise_id': exercise['id'],
            'position': 1, 'sets': [{'set_number': 1, 'target_reps': 8}]}]}
    template = browser.post('/api/v1/workout-templates', headers=headers, json=plan)
    assert template.status_code == 201, template.text
    started = browser.post('/api/v1/workout-sessions', headers=headers,
                           json={'template_id': template.json()['id']})
    assert started.status_code == 201, started.text
    from app.api.workout_sessions import ActiveWorkout, ActiveExercise, ActiveSet
    from app.main import app
    active = browser.get('/api/v1/workout-sessions/active').json()
    ActiveWorkout.model_validate(active)
    exercise_snapshot = active['exercises'][0]
    set_snapshot = exercise_snapshot['sets'][0]
    components = app.openapi()['components']['schemas']
    for actual, model in ((active, ActiveWorkout), (exercise_snapshot, ActiveExercise),
                          (set_snapshot, ActiveSet)):
        assert set(actual) == set(components[model.__name__]['properties'])
    assert active['source_template_id_snapshot'] == template.json()['id']
    assert exercise_snapshot['exercise_id_snapshot'] == exercise['id']
    assert set_snapshot['target_reps_snapshot'] == 8
    assert set_snapshot['actual_reps'] is None
    assert set_snapshot['weight_unit'] is None
    active_conflict = browser.post('/api/v1/workout-sessions', headers=headers,
                                   json={'name': 'Second'})
    assert active_conflict.status_code == 409
    assert active_conflict.json()['error']['code'] == 'active_workout_exists'
    with engine.connect() as connection:
        row = connection.execute(sa.select(s.workout_sessions).where(
            s.workout_sessions.c.id == UUID(started.json()['id']))).mappings().one()
        assert row['starting_plan_snapshot'] is not None
        assert row['source_template_id'] == UUID(template.json()['id'])
    from app.auth.sessions import csrf_token
    other_token = other.cookies.get('__Host-unshaken_session')
    other_headers = {'Origin': headers['Origin'], 'X-CSRF-Token': csrf_token(other_token)}
    adhoc = other.post('/api/v1/workout-sessions', headers=other_headers,
                       json={'name': 'Synthetic ad hoc'})
    assert adhoc.status_code == 201, adhoc.text
    other_exercise = other.post('/api/v1/exercises', headers=other_headers, json={
        'name': 'Synthetic other exercise', 'category_id': 4,
        'body_part_id': 1, 'measurement_kind': 'reps',
    }).json()
    session_id = adhoc.json()['id']
    appended = other.post(f'/api/v1/workout-sessions/{session_id}/exercises', headers=other_headers,
        json={'exercise_id': other_exercise['id'], 'position': 1, 'set_count': 1})
    assert appended.status_code == 201, appended.text
    entry_id = appended.json()['id']
    set_id = appended.json()['sets'][0]['id']
    complete = other.post(f'/api/v1/workout-sessions/{session_id}/sets/{set_id}/complete',
                          headers=other_headers, json={'actual_reps': 5})
    assert complete.status_code == 200, complete.text
    retry = other.post(f'/api/v1/workout-sessions/{session_id}/sets/{set_id}/complete',
                       headers=other_headers, json={'actual_reps': 5})
    assert retry.json() == complete.json()
    conflict = other.post(f'/api/v1/workout-sessions/{session_id}/sets/{set_id}/complete',
                          headers=other_headers, json={'actual_reps': 6})
    assert conflict.status_code == 409
    assert conflict.json()['error']['code'] == 'set_already_completed'
    operation = str(uuid4())
    batch_url = f'/api/v1/workout-sessions/{session_id}/exercises/{entry_id}/sets'
    batch = other.post(batch_url, headers=other_headers, json={'client_operation_id': operation, 'set_count': 2})
    assert batch.status_code == 201, batch.text
    assert other.post(batch_url, headers=other_headers,
                      json={'client_operation_id': operation, 'set_count': 2}).json() == batch.json()
    assert other.post(batch_url, headers=other_headers,
                      json={'client_operation_id': operation, 'set_count': 1}).status_code == 409
    partial = other.post(f'/api/v1/workout-sessions/{session_id}/cancel', headers=other_headers,
                         json={'action': 'save'})
    assert partial.status_code == 200, partial.text
    assert partial.json()['status'] == 'cancelled'
    assert partial.json()['completed_sets'] == 1 and partial.json()['cancelled_sets'] == 2
    original_id = started.json()['id']
    active = browser.get('/api/v1/workout-sessions/active')
    assert active.status_code == 200, active.text
    source_set = active.json()['exercises'][0]['sets'][0]['id']
    response = browser.post(f'/api/v1/workout-sessions/{original_id}/sets/{source_set}/complete',
                            headers=headers, json={'actual_reps': 9})
    assert response.status_code == 200, response.text
    recovered = browser.get('/api/v1/workout-sessions/active')
    assert recovered.status_code == 200
    recovered_set = recovered.json()['exercises'][0]['sets'][0]
    assert recovered_set['actual_reps'] == 9
    assert recovered_set['completed_at'] == recovered_set['rest_started_at']
    target = dict(plan, name='Explicit updated plan')
    finish = {'mode': 'complete', 'update_template': True, 'expected_version': 1, 'target_plan': target}
    response = browser.post(f'/api/v1/workout-sessions/{original_id}/finish', headers=headers, json=finish)
    assert response.status_code == 200, response.text
    assert response.json()['template_update'] == 'applied'
    repeated = browser.post(f'/api/v1/workout-sessions/{original_id}/finish', headers=headers, json=finish)
    assert repeated.json() == response.json()
    changed = dict(finish, target_plan=dict(target, name='A different plan'))
    assert browser.post(f'/api/v1/workout-sessions/{original_id}/finish', headers=headers, json=changed).status_code == 409
    with engine.connect() as connection:
        assert connection.execute(sa.select(s.workout_templates.c.version).where(
            s.workout_templates.c.id == UUID(template.json()['id']))).scalar_one() == 2


def test_workout_routes_enforce_ownership_and_terminal_conflicts(engine, exercise_api):
    """Keep private templates, active progress and ad-hoc additions owner-scoped."""
    from app.auth.sessions import csrf_token

    browser, other, headers, _ = exercise_api
    csrf_rejected = browser.post('/api/v1/workout-sessions', json={'name': 'No CSRF proof'})
    assert csrf_rejected.status_code == 403
    wrong_origin = browser.post(
        '/api/v1/workout-sessions',
        headers={'Origin': 'https://attacker.invalid', 'X-CSRF-Token': headers['X-CSRF-Token']},
        json={'name': 'Wrong origin'},
    )
    assert wrong_origin.status_code == 403
    exercise = browser.post('/api/v1/exercises', headers=headers, json={
        'name': 'Synthetic lifecycle ownership', 'category_id': 4,
        'body_part_id': 1, 'measurement_kind': 'reps',
    }).json()
    entry = {'exercise_id': exercise['id'], 'position': 1,
             'sets': [{'set_number': 1, 'target_reps': 8}]}
    template = browser.post('/api/v1/workout-templates', headers=headers, json={
        'name': 'Private lifecycle source', 'exercises': [entry],
    })
    assert template.status_code == 201, template.text
    other_token = other.cookies.get('__Host-unshaken_session')
    other_headers = {'Origin': headers['Origin'], 'X-CSRF-Token': csrf_token(other_token)}
    hidden_template = other.post('/api/v1/workout-sessions', headers=other_headers,
                                 json={'template_id': template.json()['id']})
    assert hidden_template.status_code == 404
    assert hidden_template.json()['error']['code'] == 'not_found'
    unknown_template = other.post('/api/v1/workout-sessions', headers=other_headers,
                                  json={'template_id': str(uuid4())})
    assert unknown_template.status_code == 404
    assert (unknown_template.json()['error']['code'],
            unknown_template.json()['error']['message']) == (
        hidden_template.json()['error']['code'], hidden_template.json()['error']['message'],
    )

    started = browser.post('/api/v1/workout-sessions', headers=headers,
                           json={'template_id': template.json()['id']})
    assert started.status_code == 201, started.text
    session_id = started.json()['id']
    set_id = browser.get('/api/v1/workout-sessions/active').json()['exercises'][0]['sets'][0]['id']
    assert other.get('/api/v1/workout-sessions/active').status_code == 404
    hidden_set = other.post(f'/api/v1/workout-sessions/{session_id}/sets/{set_id}/complete',
                            headers=other_headers, json={'actual_reps': 8})
    assert hidden_set.status_code == 404
    invalid_actual = browser.post(
        f'/api/v1/workout-sessions/{session_id}/sets/{set_id}/complete',
        headers=headers, json={'actual_duration_seconds': 30},
    )
    assert invalid_actual.status_code == 422
    completed = browser.post(
        f'/api/v1/workout-sessions/{session_id}/sets/{set_id}/complete',
        headers=headers, json={'actual_reps': 8},
    )
    assert completed.status_code == 200, completed.text
    finished = browser.post(f'/api/v1/workout-sessions/{session_id}/finish',
                            headers=headers, json={'update_template': False})
    assert finished.status_code == 200, finished.text
    assert finished.json()['template_update'] == 'declined'

    adhoc = browser.post('/api/v1/workout-sessions', headers=headers,
                         json={'name': 'Synthetic active draft'})
    assert adhoc.status_code == 201, adhoc.text
    session_id = adhoc.json()['id']
    with engine.connect() as connection:
        session = connection.execute(sa.select(s.workout_sessions).where(
            s.workout_sessions.c.id == UUID(session_id))).mappings().one()
    assert session['source_template_id'] is None
    assert session['source_template_id_snapshot'] is None
    assert session['starting_plan_snapshot']['exercises'] == []
    added = browser.post(f'/api/v1/workout-sessions/{session_id}/exercises', headers=headers,
                         json={'exercise_id': exercise['id'], 'position': 1, 'set_count': 2})
    assert added.status_code == 201, added.text
    hidden_append = other.post(
        f'/api/v1/workout-sessions/{session_id}/exercises/{added.json()["id"]}/sets',
        headers=other_headers, json={'client_operation_id': str(uuid4()), 'set_count': 1},
    )
    assert hidden_append.status_code == 404
    active = browser.get('/api/v1/workout-sessions/active').json()
    appended_set = active['exercises'][0]['sets'][0]
    assert appended_set['rest_seconds'] == 120
    assert appended_set['was_in_starting_plan'] is False
    assert appended_set['target_reps_snapshot'] is None

    invalid_actual = browser.post(
        f'/api/v1/workout-sessions/{session_id}/sets/{appended_set["id"]}/complete',
        headers=headers, json={'actual_duration_seconds': 30},
    )
    assert invalid_actual.status_code == 422
    completed = browser.post(
        f'/api/v1/workout-sessions/{session_id}/sets/{appended_set["id"]}/complete',
        headers=headers, json={'actual_reps': 5},
    )
    assert completed.status_code == 200, completed.text
    partial = browser.post(f'/api/v1/workout-sessions/{session_id}/finish', headers=headers,
                           json={'mode': 'save_partial'})
    assert partial.status_code == 200, partial.text
    assert partial.json()['status'] == 'cancelled'
    assert partial.json()['completed_sets'] == 1
    assert partial.json()['cancelled_sets'] == 1
    assert browser.post(f'/api/v1/workout-sessions/{session_id}/finish', headers=headers,
                        json={'mode': 'save_partial'}).json() == partial.json()
    terminal_append = browser.post(
        f'/api/v1/workout-sessions/{session_id}/exercises', headers=headers,
        json={'exercise_id': exercise['id'], 'position': 2, 'set_count': 1},
    )
    assert terminal_append.status_code == 409
    assert terminal_append.json()['error']['code'] == 'workout_already_finished'


def test_template_partial_save_keeps_frozen_choice_semantics(engine, exercise_api):
    """A saved partial has no update choice and cannot enter candidate recovery."""
    browser, _, headers, _ = exercise_api
    exercise = browser.post('/api/v1/exercises', headers=headers, json={
        'name': 'Partial source exercise', 'category_id': 4,
        'body_part_id': 1, 'measurement_kind': 'reps',
    }).json()
    entry = {'exercise_id': exercise['id'], 'position': 1,
             'sets': [{'set_number': 1, 'target_reps': 8}, {'set_number': 2, 'target_reps': 8}]}
    template = browser.post('/api/v1/workout-templates', headers=headers,
                            json={'name': 'Partial source', 'exercises': [entry]})
    session = browser.post('/api/v1/workout-sessions', headers=headers,
                           json={'template_id': template.json()['id']}).json()['id']
    set_id = browser.get('/api/v1/workout-sessions/active').json()['exercises'][0]['sets'][0]['id']
    assert browser.post(f'/api/v1/workout-sessions/{session}/sets/{set_id}/complete',
                        headers=headers, json={'actual_reps': 7}).status_code == 200
    assert browser.post(f'/api/v1/workout-sessions/{session}/finish', headers=headers,
                        json={'mode': 'save_partial'}).status_code == 200
    with engine.connect() as connection:
        row = connection.execute(sa.select(s.workout_sessions).where(
            s.workout_sessions.c.id == UUID(session))).mappings().one()
        assert row['status'] == 'cancelled'
        assert row['template_update_requested'] is None
        assert row['template_update_status'] == 'pending'
        assert connection.execute(sa.select(sa.func.count()).select_from(
            s.workout_template_update_candidates).where(
            s.workout_template_update_candidates.c.session_id == UUID(session))).scalar_one() == 0


def test_finish_target_foreign_and_unknown_exercises_are_not_found(engine, exercise_api):
    """A target plan cannot reveal another user's private exercise or finish history."""
    browser, other, headers, _ = exercise_api
    from app.auth.sessions import csrf_token
    other_headers = {'Origin': headers['Origin'], 'X-CSRF-Token': csrf_token(
        other.cookies.get('__Host-unshaken_session'))}
    def create(client, auth, name):
        return client.post('/api/v1/exercises', headers=auth, json={
            'name': name, 'category_id': 4, 'body_part_id': 1, 'measurement_kind': 'reps',
        }).json()['id']
    owned = create(browser, headers, 'Owned synthetic')
    foreign = create(other, other_headers, 'Foreign synthetic')
    def plan(exercise):
        return {'name': 'Owned plan', 'exercises': [{'exercise_id': exercise, 'position': 1,
                'sets': [{'set_number': 1, 'target_reps': 8}]}]}
    template = browser.post('/api/v1/workout-templates', headers=headers, json=plan(owned)).json()
    session = browser.post('/api/v1/workout-sessions', headers=headers,
                           json={'template_id': template['id']}).json()['id']
    set_id = browser.get('/api/v1/workout-sessions/active').json()['exercises'][0]['sets'][0]['id']
    assert browser.post(f'/api/v1/workout-sessions/{session}/sets/{set_id}/complete',
                        headers=headers, json={'actual_reps': 8}).status_code == 200
    for exercise in (foreign, str(uuid4())):
        response = browser.post(f'/api/v1/workout-sessions/{session}/finish', headers=headers,
                                json={'update_template': True, 'expected_version': 1,
                                      'target_plan': plan(exercise)})
        assert response.status_code == 404
        assert response.json()['error']['code'] == 'not_found'
    with engine.connect() as connection:
        assert connection.execute(sa.select(s.workout_sessions.c.status).where(
            s.workout_sessions.c.id == UUID(session))).scalar_one() == 'in_progress'


def test_adhoc_append_failure_rolls_back_parent_and_children(engine, exercise_api, monkeypatch):
    """An injected failure after child writes leaves the empty draft unchanged."""
    browser, _, headers, _ = exercise_api
    exercise = browser.post('/api/v1/exercises', headers=headers, json={
        'name': 'Synthetic append rollback', 'category_id': 4,
        'body_part_id': 1, 'measurement_kind': 'reps',
    }).json()
    started = browser.post('/api/v1/workout-sessions', headers=headers,
                           json={'name': 'Synthetic rollback draft'})
    session_id = started.json()['id']
    import app.db.workout_sessions as workout_db
    append_exercise = workout_db.append_exercise

    def fail_after_append(connection, *args):
        append_exercise(connection, *args)
        raise RuntimeError('Synthetic append failure')

    monkeypatch.setattr(workout_db, 'append_exercise', fail_after_append)
    response = browser.post(f'/api/v1/workout-sessions/{session_id}/exercises', headers=headers,
                            json={'exercise_id': exercise['id'], 'position': 1, 'set_count': 2})
    assert response.status_code == 500
    assert response.json()['error']['code'] == 'internal_error'
    with engine.connect() as connection:
        assert connection.execute(sa.select(sa.func.count()).select_from(
            s.session_exercises).where(s.session_exercises.c.session_id == UUID(session_id))
        ).scalar_one() == 0
        assert connection.execute(sa.select(s.workout_sessions.c.starting_plan_snapshot).where(
            s.workout_sessions.c.id == UUID(session_id))).scalar_one()['exercises'] == []


def test_finish_returns_committed_pending_outcome_when_recovery_is_unavailable(
    engine, exercise_api, monkeypatch,
):
    """An unavailable optional update does not turn committed history into an error."""
    from app.db.readiness import DatabaseWorkUnavailable

    browser, _, headers, resources = exercise_api
    exercise = browser.post('/api/v1/exercises', headers=headers, json={
        'name': 'Synthetic pending recovery', 'category_id': 4,
        'body_part_id': 1, 'measurement_kind': 'reps',
    }).json()
    entry = {'exercise_id': exercise['id'], 'position': 1,
             'sets': [{'set_number': 1, 'target_reps': 8}]}
    template = browser.post('/api/v1/workout-templates', headers=headers, json={
        'name': 'Recovery source', 'exercises': [entry],
    })
    started = browser.post('/api/v1/workout-sessions', headers=headers,
                           json={'template_id': template.json()['id']})
    session_id = started.json()['id']
    set_id = browser.get('/api/v1/workout-sessions/active').json()['exercises'][0]['sets'][0]['id']
    assert browser.post(f'/api/v1/workout-sessions/{session_id}/sets/{set_id}/complete',
                        headers=headers, json={'actual_reps': 8}).status_code == 200
    candidate = {
        'mode': 'complete', 'update_template': True, 'expected_version': 1,
        'target_plan': {'name': 'Recovery target', 'exercises': [dict(entry, sets=[dict(entry['sets'][0], rest_seconds=90)])]},
    }

    original_execute = resources.execute
    calls = 0

    async def fail_recovery(work, *, write=False, deadline=None):
        nonlocal calls
        calls += 1
        if calls == 2:
            raise DatabaseWorkUnavailable()
        return await original_execute(work, write=write, deadline=deadline)

    monkeypatch.setattr(resources, 'execute', fail_recovery)
    response = browser.post(f'/api/v1/workout-sessions/{session_id}/finish',
                            headers=headers, json=candidate)
    assert response.status_code == 200, response.text
    assert response.json() == {
        'id': session_id, 'status': 'completed', 'template_update': 'pending',
    }
    with engine.connect() as connection:
        assert connection.execute(sa.select(s.workout_sessions.c.status).where(
            s.workout_sessions.c.id == UUID(session_id))).scalar_one() == 'completed'
        assert connection.execute(sa.select(s.workout_sessions.c.template_update_status).where(
            s.workout_sessions.c.id == UUID(session_id))).scalar_one() == 'pending'

    retried = browser.post(f'/api/v1/workout-sessions/{session_id}/finish',
                           headers=headers, json=candidate)
    assert retried.status_code == 200, retried.text
    assert retried.json()['template_update'] == 'applied'
    detail = browser.get(f'/api/v1/workout-templates/{template.json()["id"]}').json()
    assert detail['exercises'][0]['sets'][0]['rest_seconds'] == 90
    candidate['target_plan']['exercises'][0]['sets'][0]['rest_seconds'] = 91
    assert browser.post(f'/api/v1/workout-sessions/{session_id}/finish', headers=headers, json=candidate).status_code == 409


def test_stale_template_update_keeps_finished_workout_history(engine, exercise_api):
    """A changed source conflicts only the optional update, not completed history."""
    browser, _, headers, _ = exercise_api
    exercise = browser.post('/api/v1/exercises', headers=headers, json={
        'name': 'Synthetic stale update source', 'category_id': 4,
        'body_part_id': 1, 'measurement_kind': 'reps',
    }).json()
    initial_entry = {'exercise_id': exercise['id'], 'position': 1,
                     'sets': [{'set_number': 1, 'target_reps': 8}]}
    template = browser.post('/api/v1/workout-templates', headers=headers, json={
        'name': 'Stale update source', 'exercises': [initial_entry],
    })
    started = browser.post('/api/v1/workout-sessions', headers=headers,
                           json={'template_id': template.json()['id']})
    session_id = started.json()['id']
    set_id = browser.get('/api/v1/workout-sessions/active').json()['exercises'][0]['sets'][0]['id']
    completed = browser.post(
        f'/api/v1/workout-sessions/{session_id}/sets/{set_id}/complete',
        headers=headers, json={'actual_reps': 7, 'actual_weight': '0.000', 'weight_unit': 'kg'},
    )
    assert completed.status_code == 200, completed.text

    changed_source = browser.put(
        f'/api/v1/workout-templates/{template.json()["id"]}', headers=headers,
        json={
            'name': 'Changed while active', 'expected_version': 1,
            'exercises': [{
                'exercise_id': exercise['id'], 'position': 1,
                'sets': [{'set_number': 1, 'target_reps': 12}],
            }],
        },
    )
    assert changed_source.status_code == 200, changed_source.text
    finish_values = {
        'mode': 'complete', 'update_template': True, 'expected_version': 1,
        'target_plan': {
            'name': 'Workout target candidate',
            'exercises': [{
                'exercise_id': exercise['id'], 'position': 1,
                'sets': [{'set_number': 1, 'target_reps': 10}],
            }],
        },
    }
    finished = browser.post(f'/api/v1/workout-sessions/{session_id}/finish',
                            headers=headers, json=finish_values)
    assert finished.status_code == 200, finished.text
    assert finished.json()['status'] == 'completed'
    assert finished.json()['template_update'] == 'conflict'
    assert browser.post(f'/api/v1/workout-sessions/{session_id}/finish',
                        headers=headers, json=finish_values).json() == finished.json()

    with engine.connect() as connection:
        history = connection.execute(sa.select(
            s.workout_sessions.c.status, s.workout_sessions.c.template_update_status,
            s.workout_sessions.c.starting_plan_snapshot,
        ).where(s.workout_sessions.c.id == UUID(session_id))).one()
        actuals = connection.execute(sa.select(
            s.session_sets.c.actual_reps, s.session_sets.c.actual_weight,
            s.session_sets.c.weight_unit,
        ).where(s.session_sets.c.id == UUID(set_id))).one()
        current_source = connection.execute(sa.select(
            s.workout_templates.c.name, s.workout_templates.c.version,
            s.template_sets.c.target_reps,
        ).select_from(s.workout_templates.join(s.template_exercises).join(s.template_sets))
         .where(s.workout_templates.c.id == UUID(template.json()['id']))).one()
    assert history[0:2] == ('completed', 'conflict')
    assert history[2]['exercises'][0]['sets'][0]['target_reps'] == 8
    assert actuals == (7, 0, 'kg')
    assert current_source == ('Changed while active', 2, 12)


@pytest.mark.parametrize(('failure_kind', 'status_code', 'error_code'), [
    ('domain_conflict', 409, 'workout_conflict'),
    ('unexpected', 500, 'internal_error'),
])
def test_discard_reports_domain_conflicts_and_surfaces_unexpected_failures(
    engine, exercise_api, monkeypatch, failure_kind, status_code, error_code,
):
    """A broken privileged executor must not disguise internal failures as conflicts."""
    from app.main import app

    browser, _, headers, _ = exercise_api
    started = browser.post('/api/v1/workout-sessions', headers=headers,
                           json={'name': 'Synthetic error handling draft'})
    session_id = started.json()['id']

    class SyntheticConstraintFailure(Exception):
        sqlstate = '23514'

    if failure_kind == 'domain_conflict':
        failure = sa.exc.DBAPIError('synthetic discard', {}, SyntheticConstraintFailure())
    else:
        failure = RuntimeError('synthetic unexpected failure')

    class FailedDiscardResources:
        async def execute(self, *_args, **_kwargs):
            raise failure

    monkeypatch.setattr(app.state, 'discard_database', FailedDiscardResources(), raising=False)
    response = browser.post(
        f'/api/v1/workout-sessions/{session_id}/cancel', headers=headers,
        json={'action': 'discard', 'confirm_discard_completed_work': True},
    )
    assert response.status_code == status_code
    assert response.json()['error']['code'] == error_code


def test_workout_openapi_documents_safe_error_envelopes():
    """Workout endpoints publish the shared safe errors for their operations."""
    from app.main import app

    document = app.openapi()
    for path, method in (
        ('/api/v1/workout-sessions', 'post'),
        ('/api/v1/workout-sessions/{session_id}/sets/{set_id}/complete', 'post'),
        ('/api/v1/workout-sessions/{session_id}/finish', 'post'),
        ('/api/v1/workout-sessions/{session_id}/cancel', 'post'),
    ):
        responses = document['paths'][path][method]['responses']
        assert {'401', '403', '404', '409', '422', '500', '503'} <= set(responses)
        assert responses['409']['content']['application/json']['schema']['$ref'].endswith('/ErrorResponse')
    active = document['paths']['/api/v1/workout-sessions/active']['get']['responses']
    assert {'401', '404', '500', '503'} <= set(active)
    for path, method, status in (
        ('/api/v1/workout-sessions', 'post', '201'),
        ('/api/v1/workout-sessions/active', 'get', '200'),
        ('/api/v1/workout-sessions/{session_id}/exercises', 'post', '201'),
        ('/api/v1/workout-sessions/{session_id}/exercises/{entry_id}/sets', 'post', '201'),
        ('/api/v1/workout-sessions/{session_id}/sets/{set_id}/complete', 'post', '200'),
        ('/api/v1/workout-sessions/{session_id}/finish', 'post', '200'),
        ('/api/v1/workout-sessions/{session_id}/cancel', 'post', '200'),
    ):
        schema = document['paths'][path][method]['responses'][status]['content']['application/json']['schema']
        assert '$ref' in schema or 'anyOf' in schema


def test_discard_uses_dedicated_executor(engine, exercise_api, monkeypatch):
    """A privileged invoker can discard only the verified owner's active draft."""
    from app.db.readiness import DatabaseReadiness
    browser, other, headers, _ = exercise_api
    from app.main import app
    with engine.begin() as connection:
        connection.exec_driver_sql("CREATE ROLE usc_discard_executor LOGIN NOINHERIT NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS PASSWORD 'synthetic-discard-only'")
        connection.exec_driver_sql('GRANT USAGE ON SCHEMA public TO usc_discard_executor')
        connection.exec_driver_sql('GRANT EXECUTE ON FUNCTION public.usc_discard_active_session(uuid,uuid,boolean) TO usc_discard_executor')
    resources = DatabaseReadiness(engine.url.set(username='usc_discard_executor', password='synthetic-discard-only'), pool_size=1)
    app.state.discard_database = resources
    try:
        started = browser.post('/api/v1/workout-sessions', headers=headers, json={'name': 'Discard draft'})
        assert started.status_code == 201, started.text
        session_id = started.json()['id']
        exercise = browser.post('/api/v1/exercises', headers=headers, json={
            'name': 'Synthetic discard exercise', 'category_id': 4,
            'body_part_id': 1, 'measurement_kind': 'reps',
        }).json()
        added = browser.post(f'/api/v1/workout-sessions/{session_id}/exercises', headers=headers,
                             json={'exercise_id': exercise['id'], 'position': 1, 'set_count': 2})
        assert added.status_code == 201, added.text
        completed = browser.post(f'/api/v1/workout-sessions/{session_id}/sets/{added.json()["sets"][0]["id"]}/complete',
                                 headers=headers, json={'actual_reps': 8})
        assert completed.status_code == 200, completed.text
        with engine.connect() as connection:
            owner = connection.execute(sa.select(s.workout_sessions.c.user_id).where(
                s.workout_sessions.c.id == UUID(session_id))).scalar_one()
            assert not connection.exec_driver_sql("SELECT has_table_privilege('usc_discard_executor','public.exercises','SELECT')").scalar_one()
            assert not connection.exec_driver_sql("SELECT has_table_privilege('usc_discard_executor','public.workout_sessions','DELETE')").scalar_one()
        with resources._engine.begin() as connection:
            connection.exec_driver_sql('SET LOCAL transaction_read_only = off')
            connection.exec_driver_sql('CREATE TEMP TABLE exercises (id uuid)')
            connection.exec_driver_sql("SET LOCAL search_path = pg_temp, public")
            connection.exec_driver_sql('SELECT public.usc_discard_active_session(%s,%s,%s)',
                                       (UUID(session_id), owner, True))
            # An explicit outer rollback must restore even completed draft work.
            connection.rollback()
        with engine.connect() as connection:
            assert connection.execute(sa.select(sa.func.count()).select_from(s.session_sets.join(s.session_exercises))
                .where(s.session_exercises.c.session_id == UUID(session_id))).scalar_one() == 2
        with resources._engine.begin() as connection:
            gate = connection.exec_driver_sql("SELECT current_setting('usc.discard_session_id', true)").scalar_one()
            assert gate in (None, '')
        denied = browser.post(f'/api/v1/workout-sessions/{session_id}/cancel', headers=headers,
                              json={'action': 'discard'})
        assert denied.status_code == 422
        deleted = browser.post(f'/api/v1/workout-sessions/{session_id}/cancel', headers=headers,
                               json={'action': 'discard', 'confirm_discard_completed_work': True})
        assert deleted.status_code == 200, deleted.text
        assert deleted.json()['status'] == 'discarded'
        assert browser.post(f'/api/v1/workout-sessions/{session_id}/cancel', headers=headers,
                            json={'action': 'discard', 'confirm_discard_completed_work': True}).status_code == 404
    finally:
        resources.shutdown()
        app.state.discard_database = None
        with engine.begin() as connection:
            connection.exec_driver_sql('REVOKE EXECUTE ON FUNCTION public.usc_discard_active_session(uuid,uuid,boolean) FROM usc_discard_executor')
            connection.exec_driver_sql('REVOKE USAGE ON SCHEMA public FROM usc_discard_executor')
            connection.exec_driver_sql('DROP ROLE usc_discard_executor')


@pytest.mark.parametrize("values", [
    {"name": " "}, {"name": "x" * 201}, {"created_by_user_id": "forged"},
    {"category_id": 32000}, {"body_part_id": 32000}, {"body_part_id": None},
    {"measurement_kind": "duration"}, {"category_id": 4},
])
def test_custom_exercise_rejects_invalid_fields(exercise_api, values):
    """Reject invalid classifications and owner forgery without partial writes."""
    browser, _, headers, _ = exercise_api
    response = browser.post("/api/v1/exercises", headers=headers, json={
        "name": "Synthetic input", "category_id": 1, "body_part_id": 1, **values,
    })
    assert response.status_code == 422, response.text


def test_exercise_auth_csrf_and_strict_search(exercise_api):
    """Reject missing identities, cross-site writes and unsupported search input."""
    from fastapi.testclient import TestClient
    from app.main import app
    browser, _, _, _ = exercise_api
    assert TestClient(app).get("/api/v1/exercises/search?q=test&live=false").status_code == 401
    assert browser.post("/api/v1/exercises", json={
        "name": "Synthetic", "category_id": 1, "body_part_id": 1,
    }).status_code == 403
    for query in ["q=&live=false", "q=a", "q=a&live=maybe", "q=a&live=false&limit=51",
                  "q=a&live=false&owner=forged", "q=a&live=false&cursor=bad",
                  "q=a&live=false&q=b"]:
        assert browser.get("/api/v1/exercises/search?" + query).status_code == 422


def test_custom_subtype_failure_rolls_back(engine, exercise_api, monkeypatch):
    """Failure after the base insertion cannot leave an orphan exercise."""
    from sqlalchemy.engine import Connection
    original = Connection.execute
    name = str(uuid4())
    def fail_subtype(self, statement, *args, **kwargs):
        """Inject a synthetic storage fault only at the subtype insert."""
        if getattr(statement, "table", None) is s.custom_exercises and statement.is_insert:
            raise RuntimeError("synthetic storage failure")
        return original(self, statement, *args, **kwargs)
    browser, _, headers, _ = exercise_api
    with monkeypatch.context() as patch:
        patch.setattr(Connection, "execute", fail_subtype)
        response = browser.post("/api/v1/exercises", headers=headers, json={
            "name": name, "category_id": 1, "body_part_id": 1,
        })
    assert response.status_code == 500
    with engine.connect() as c:
        assert c.execute(sa.select(sa.func.count()).select_from(s.exercises).where(
            s.exercises.c.name == name)).scalar_one() == 0


@pytest.mark.parametrize("response_kind", ["available", "empty", "truncated", "malformed", "timeout"])
def test_exercise_preview_is_bounded_and_never_persisted(engine, exercise_api, monkeypatch, response_kind):
    """A fixed transport stub tests response validation and local fallback without real keys."""
    import httpx
    import app.exercise_providers as routes
    original = httpx.AsyncClient
    name = "Provider private " + str(uuid4())
    seen = []
    def serve(request):
        """Return synthetic vendor data only for the reviewed host and endpoint."""
        seen.append(request)
        if response_kind == "timeout":
            raise httpx.ReadTimeout("synthetic private error")
        if response_kind == "malformed":
            return httpx.Response(200, json={"unexpected": "payload"})
        count = 0 if response_kind == "empty" else 21 if response_kind == "truncated" else 1
        return httpx.Response(200, json=[
            {"id": str(i), "name": name, "gifUrl": "synthetic-secret-media"}
            for i in range(count)
        ])
    def client(**kwargs):
        """Use the real HTTPX stream API with a deterministic transport."""
        return original(**kwargs, transport=httpx.MockTransport(serve))
    monkeypatch.setenv("EXERCISE_DB_API_KEY", "synthetic-secret-key")
    monkeypatch.setattr(routes.httpx, "AsyncClient", client)
    browser, _, _, _ = exercise_api
    result = browser.get("/api/v1/exercises/search", params={"q": name, "live": "true"})
    assert result.status_code == 200, result.text
    payload = result.json()
    assert payload["provider"]["status"] == (
        "unavailable" if response_kind in {"malformed", "timeout"} else "available")
    assert payload["live_truncated"] == (response_kind == "truncated")
    assert len(payload["items"]) <= 20
    assert "gifUrl" not in result.text and "synthetic-secret" not in result.text
    assert len(seen) == 1 and seen[0].url.host == "exercisedb.p.rapidapi.com"
    with engine.connect() as c:
        assert c.execute(sa.select(sa.func.count()).select_from(s.exercises).where(
            s.exercises.c.name == name)).scalar_one() == 0


@pytest.mark.parametrize("export_failure", [False, True])
def test_api_sdk_signals_correlate_and_preserve_privacy(
        exercise_api, synthetic_exercise_provider, monkeypatch, caplog, export_failure):
    """Workout and exercise signals stay correlated and omit private operation data."""
    import logging
    import httpx
    from opentelemetry import metrics, trace
    from opentelemetry.sdk.metrics import MeterProvider
    from opentelemetry.sdk.metrics.export import InMemoryMetricReader
    from opentelemetry.sdk.trace import TracerProvider
    from opentelemetry.sdk.trace.export import SimpleSpanProcessor, SpanExporter, SpanExportResult
    from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter
    from app import exercise_providers as routes
    from app.main import app
    monkeypatch.setitem(app.state._state, 'exercise_provider', None)

    class FailingExporter(SpanExporter):
        """Observe failed delivery while keeping business operations independent."""
        attempts = 0
        def export(self, spans):
            """Return a synthetic transport failure without exposing payloads."""
            self.attempts += 1
            return SpanExportResult.FAILURE
        def shutdown(self):
            """No external resources are owned by this fixture."""

    collector = InMemorySpanExporter()
    provider = TracerProvider(shutdown_on_exit=False)
    provider.add_span_processor(SimpleSpanProcessor(collector))
    failing = FailingExporter()
    if export_failure:
        provider.add_span_processor(SimpleSpanProcessor(failing))
    reader = InMemoryMetricReader()
    meters = MeterProvider(metric_readers=[reader], shutdown_on_exit=False)
    from opentelemetry.sdk._logs import LoggerProvider, LoggingHandler
    from opentelemetry.sdk._logs.export import InMemoryLogRecordExporter, SimpleLogRecordProcessor
    log_exporter = InMemoryLogRecordExporter()
    logs_provider = LoggerProvider(shutdown_on_exit=False)
    logs_provider.add_log_record_processor(SimpleLogRecordProcessor(log_exporter))
    log_handler = LoggingHandler(logger_provider=logs_provider)
    logging.getLogger('unshaken.telemetry').addHandler(log_handler)
    monkeypatch.setattr(trace, "get_tracer", lambda *args, **kwargs: provider.get_tracer("exercise-test"))
    monkeypatch.setattr(metrics, "get_meter", lambda *args, **kwargs: meters.get_meter("exercise-test"))
    original = httpx.AsyncClient
    sentinel = "Synthetic-private-" + str(uuid4())
    provider_identifier = "private-provider-" + str(uuid4())
    workout_id = str(uuid4())
    actual_reps = 94731
    def client(**kwargs):
        """Return safe vendor ID/name with intentionally private discarded fields."""
        return original(**kwargs, transport=httpx.MockTransport(lambda request: httpx.Response(
            200, json=[{"id": "synthetic-id", "name": sentinel, "gifUrl": "private-media"}])))
    monkeypatch.setattr(routes.httpx, "AsyncClient", client)
    monkeypatch.setenv("EXERCISE_DB_API_KEY", "private-test-api-key")
    browser, _, headers, resources = exercise_api
    try:
        with caplog.at_level(logging.INFO, logger="unshaken.telemetry"):
            created = browser.post("/api/v1/exercises", json={
                "name": sentinel, "category_id": 1, "body_part_id": 1,
            }, headers={**headers, "X-Request-ID": "private-client-id"})
            found = browser.get("/api/v1/exercises/search", params={
                "q": sentinel, "live": "true",
            })
            synthetic_exercise_provider.reference = routes.ProviderReference(provider_identifier, sentinel)
            monkeypatch.setitem(app.state._state, 'exercise_provider', synthetic_exercise_provider)
            selected = browser.post('/api/v1/provider-exercises', headers=headers, json={
                'provider': 'synthetic', 'provider_id': provider_identifier,
                'category_id': 1, 'body_part_id': 1,
            })
            invalid = browser.get("/api/v1/exercises/search?q=&live=false")
            missing_workout = browser.post(
                f'/api/v1/workout-sessions/{workout_id}/cancel', headers=headers,
                json={'action': 'discard', 'confirm_discard_completed_work': True},
            )
            template = browser.post('/api/v1/workout-templates', headers=headers, json={
                'name': 'Synthetic telemetry template',
                'exercises': [{
                    'exercise_id': created.json()['id'], 'position': 1,
                    'sets': [{'set_number': 1, 'target_reps': 8}],
                }],
            })
            workout = browser.post('/api/v1/workout-sessions', headers=headers,
                                   json={'template_id': template.json()['id']})
            active_workout = browser.get('/api/v1/workout-sessions/active')
            workout_set_id = active_workout.json()['exercises'][0]['sets'][0]['id']
            completed = browser.post(
                f'/api/v1/workout-sessions/{workout.json()["id"]}/sets/{workout_set_id}/complete',
                headers=headers, json={'actual_reps': actual_reps},
            )
        with caplog.at_level(logging.INFO, logger='unshaken.telemetry'):
            finished = browser.post(f'/api/v1/workout-sessions/{workout.json()["id"]}/finish', headers=headers, json={})
            history = browser.get('/api/v1/workout-history')
            detail = browser.get(f'/api/v1/workout-history/{workout.json()["id"]}')
            performance = browser.get(f'/api/v1/exercises/{created.json()["id"]}/performances')
        assert all(r.status_code == 200 for r in (finished, history, detail, performance))
        assert created.status_code == 201, created.text
        assert found.status_code == 200, found.text
        assert invalid.status_code == 422
        assert selected.status_code == 201, selected.text
        assert missing_workout.status_code == 404
        assert template.status_code == 201, template.text
        assert workout.status_code == 201, workout.text
        assert active_workout.status_code == 200, active_workout.text
        assert completed.status_code == 200, completed.text
        spans = collector.get_finished_spans()
        http_spans = [span for span in spans if span.name.startswith("HTTP ")]
        assert len(http_spans) == 13
        indexed = {span.attributes["request.id"]: span for span in http_spans}
        logs = [record for record in caplog.records if record.message == "http.request.completed"]
        assert len(logs) == 13
        for response in [created, found, selected, invalid, missing_workout, template,
                         workout, active_workout, completed, finished, history, detail, performance]:
            request_id = response.headers["X-Request-ID"]
            assert request_id in indexed
            assert any(record.request_id == request_id for record in logs)
        workout_span = indexed[missing_workout.headers['X-Request-ID']]
        assert workout_span.attributes['http.route'] == '/api/v1/workout-sessions/{session_id}/cancel'
        completion_span = indexed[completed.headers['X-Request-ID']]
        assert completion_span.attributes['http.route'] == (
            '/api/v1/workout-sessions/{session_id}/sets/{set_id}/complete'
        )
        sdk_logs = [entry.log_record for entry in log_exporter.get_finished_logs()
                    if entry.log_record.body == 'http.request.completed']
        assert len(sdk_logs) == 13
        for record in sdk_logs:
            parent = indexed[record.attributes['request_id']]
            assert record.trace_id == parent.context.trace_id
            assert record.span_id == parent.context.span_id
        for operation in ["unshaken.exercise.search", "unshaken.exercise.create",
                          "unshaken.provider.search", "unshaken.exercise.select",
                          "unshaken.provider.resolve", "unshaken.workout.template.save"]:
            matching = [span for span in spans if span.name == operation]
            assert matching and all(span.parent is not None for span in matching)
        db = [span for span in spans if span.name == "unshaken.database"]
        assert len(db) == 3
        assert all(any(span.parent.span_id == parent.context.span_id and
                       parent.name in {"unshaken.exercise.create", "unshaken.exercise.search", "unshaken.exercise.select"}
                       for parent in spans) for span in db)
        for response, operation in ((template, 'workout.template.save'),
                                    (workout, 'workout.start'),
                                    (active_workout, 'workout.active'),
                                    (completed, 'workout.set.complete'), (finished, 'workout.finish'),
                                    (history, 'workout.history.list'),
                                    (detail, 'workout.history.detail'),
                                    (performance, 'workout.performance.list')):
            http_parent = indexed[response.headers['X-Request-ID']]
            operation_span = next(span for span in spans if span.name == f'unshaken.{operation}'
                                  and span.parent.span_id == http_parent.context.span_id)
            assert any(span.name == 'unshaken.workout.database'
                       and span.parent.span_id == operation_span.context.span_id for span in spans)
        data = reader.get_metrics_data()
        exported = [metric for resource in data.resource_metrics
                    for scope in resource.scope_metrics for metric in scope.metrics]
        counts = [point for metric in exported if metric.name == "unshaken.http.server.request.count"
                  for point in metric.data.data_points]
        assert sum(point.value for point in counts) == 13
        durations = [point for metric in exported if metric.name == "unshaken.http.server.request.duration"
                     for point in metric.data.data_points]
        assert sum(point.count for point in durations) == 13
        dimensions = str([point.attributes for point in counts + durations])
        span_fields = str([(span.name, dict(span.attributes)) for span in spans])
        log_fields = str([record.__dict__ for record in logs])
        for value in [sentinel, "private-test-api-key", "private-client-id", "private-media",
                      headers["X-CSRF-Token"], provider_identifier, workout_id,
                      workout.json()['id'], created.json()['id'], str(actual_reps)]:
            assert value not in dimensions + span_fields + log_fields
        if export_failure:
            assert failing.attempts > 0
    finally:
        logging.getLogger('unshaken.telemetry').removeHandler(log_handler)
        logs_provider.shutdown()
        provider.shutdown()
        meters.shutdown()


def test_exercise_database_unavailable_and_inactive_choices(engine, exercise_api):
    """Unavailable storage is distinct from an empty search and inactive form choices."""
    browser, _, headers, resources = exercise_api
    with engine.begin() as c:
        c.execute(s.body_parts.insert().values(
            id=31000, name="Inactive synthetic", sort_order=31000, is_active=False))
    invalid = browser.post("/api/v1/exercises", headers=headers, json={
        "name": "Invalid body", "category_id": 1, "body_part_id": 31000,
    })
    assert invalid.status_code == 422
    with engine.begin() as c:
        c.execute(s.body_parts.delete().where(s.body_parts.c.id == 31000))
    resources.shutdown()
    result = browser.get("/api/v1/exercises/search?q=example&live=false")
    assert result.status_code == 503
    assert result.json()["error"]["code"] == "database_unavailable"

def test_provider_deadline_releases_call_and_keeps_stored_matches(exercise_api, monkeypatch):
    """A real async cancellation closes the vendor stream and retains local results."""
    import asyncio
    import time
    import httpx
    import app.exercise_providers as routes
    browser, _, headers, _ = exercise_api
    name = "Deadline " + str(uuid4())
    assert browser.post("/api/v1/exercises", headers=headers, json={
        "name": name, "category_id": 1, "body_part_id": 1,
    }).status_code == 201
    closed = []
    class SlowStream(httpx.AsyncByteStream):
        """An unresponsive synthetic vendor stream with observable cleanup."""
        async def __aiter__(self):
            """Wait beyond the application budget rather than raising a mock timeout."""
            await asyncio.sleep(10)
            yield b"[]"
        async def aclose(self):
            """Observe disposal on cancellation."""
            closed.append(True)
    original = httpx.AsyncClient
    def client(**kwargs):
        """Attach only the synthetic stream transport."""
        return original(**kwargs, transport=httpx.MockTransport(
            lambda request: httpx.Response(200, stream=SlowStream())))
    monkeypatch.setattr(routes.httpx, "AsyncClient", client)
    monkeypatch.setenv("EXERCISE_DB_API_KEY", "synthetic-deadline-key")
    started = time.monotonic()
    response = browser.get("/api/v1/exercises/search", params={"q": name, "live": "true"})
    assert time.monotonic() - started < 5
    assert response.status_code == 200
    assert response.json()["items"][0]["name"] == name
    assert response.json()["provider"] == {"status": "unavailable", "reason": "timeout"}
    assert closed


def test_database_work_deadline_cancels_then_reuses_pool(exercise_api):
    """Bounded database cancellation drains the driver before subsequent work."""
    import asyncio
    from app.db.readiness import DatabaseWorkUnavailable
    _, _, _, resources = exercise_api
    async def probe():
        """Run an actual blocked SQL operation followed by an independent query."""
        with pytest.raises(DatabaseWorkUnavailable):
            await resources.execute(lambda connection: connection.exec_driver_sql("SELECT pg_sleep(5)"))
        assert await resources.execute(lambda connection: connection.exec_driver_sql("SELECT 1").scalar_one()) == 1
    asyncio.run(probe())

def test_inactive_category_and_stored_only_skip_vendor(engine, exercise_api, monkeypatch):
    """Inactive classifications are invalid and stored-only work never opens HTTP."""
    import app.exercise_providers as routes
    with engine.begin() as c:
        c.execute(s.exercise_categories.insert().values(
            id=31000, name="Inactive category", sort_order=31000,
            measurement_kind="reps", is_active=False))
    def unexpected_client(**kwargs):
        """A stored-only query or custom create must never contact the provider."""
        raise AssertionError("Unexpected provider request")
    monkeypatch.setattr(routes.httpx, "AsyncClient", unexpected_client)
    browser, _, headers, _ = exercise_api
    assert browser.post("/api/v1/exercises", headers=headers, json={
        "name": "Invalid category", "category_id": 31000, "body_part_id": 1,
    }).status_code == 422
    response = browser.get("/api/v1/exercises/search", params={"q": "synthetic", "live": "false"})
    assert response.status_code == 200
    assert response.json()["provider"]["status"] == "not_requested"
    with engine.begin() as c:
        c.execute(s.exercise_categories.delete().where(s.exercise_categories.c.id == 31000))


def test_exercise_native_logging_filters():
    """Private query and low-level transport diagnostics cannot enter server logs."""
    import logging
    from app.auth.runtime import AuthAccessFilter, ProviderTransportFilter
    private_line = logging.LogRecord("uvicorn.access", logging.INFO, "", 0, "%s", (
        "127.0.0.1", "GET", "/api/v1/exercises/search?q=private-synthetic", "HTTP/1.1", 200), None)
    assert not AuthAccessFilter().filter(private_line)
    history_line = logging.LogRecord('uvicorn.access', logging.INFO, '', 0, '%s',
        ('127.0.0.1', 'GET', '/api/v1/workout-history/synthetic?cursor=private', 'HTTP/1.1', 200), None)
    assert not AuthAccessFilter().filter(history_line)
    assert not ProviderTransportFilter().filter(private_line)

def test_search_shared_active_rows_and_literal_substrings(engine, exercise_api):
    """Shared records reach both users while SQL wildcard input stays literal."""
    browser, other, _, _ = exercise_api
    suffix = str(uuid4())
    name = "Shared_%" + suffix
    with engine.begin() as c:
        identifier = exercise(c)
        misleading = exercise(c)
        inactive = exercise(c)
        c.execute(s.exercises.update().where(s.exercises.c.id == identifier).values(name=name))
        c.execute(s.exercises.update().where(s.exercises.c.id == misleading).values(name="SharedXX" + suffix))
        c.execute(s.exercises.update().where(s.exercises.c.id == inactive).values(name=name, is_active=False))
    for client in [browser, other]:
        response = client.get("/api/v1/exercises/search", params={"q": name.upper(), "live": "false"})
        assert response.status_code == 200
        assert [item["id"] for item in response.json()["items"]] == [str(identifier)]
    assert browser.post("/api/v1/exercises/provider", json={}).status_code == 404
    assert browser.request("GET", "/api/v1/exercises/search?q=test&live=false", content=b"private-body").status_code == 422


def test_cursor_rejects_non_string_uuid(exercise_api):
    """An invalid cursor shape is validation failure rather than a server error."""
    import base64
    browser, _, _, _ = exercise_api
    cursor = base64.urlsafe_b64encode(b'["test","name",123]').decode()
    assert browser.get("/api/v1/exercises/search", params={
        "q": "test", "live": "false", "cursor": cursor,
    }).status_code == 422

@pytest.fixture
def synthetic_exercise_provider(exercise_api, monkeypatch):
    """Install a rights-cleared synthetic adapter only inside the test process."""
    from app.exercise_providers import ProviderReference, ProviderUnavailable
    from app.main import app

    class SyntheticProvider:
        """A provider-independent fixture without public configuration switches."""
        name = "synthetic"
        retention_permitted = True
        resolve_barrier = None
        calls = 0

        def __init__(self):
            """Give each test an independent catalog identity."""
            self.reference = ProviderReference(str(uuid4()), "Synthetic selected " + str(uuid4()))

        async def search(self, query, budget):
            """Return only app-owned preview references from synthetic data."""
            return [self.reference], False

        async def resolve(self, provider_id, budget):
            """Resolve a known fixture ID without trusting a submitted name."""
            import asyncio
            self.calls += 1
            if self.resolve_barrier is not None:
                await asyncio.to_thread(self.resolve_barrier.wait, 3)
            if provider_id != self.reference.provider_id:
                raise ProviderUnavailable()
            return self.reference

    adapter = SyntheticProvider()
    monkeypatch.setitem(app.state._state, "exercise_provider", adapter)
    return adapter


def test_provider_selection_minimal_reuse_and_offline_search(
        engine, exercise_api, synthetic_exercise_provider, monkeypatch):
    """Retain ID/name only, reuse UUIDs, and keep stored results available offline."""
    from app.exercise_providers import ProviderUnavailable
    browser, other, headers, _ = exercise_api
    adapter = synthetic_exercise_provider
    body = {"provider": adapter.name, "provider_id": adapter.reference.provider_id,
            "category_id": 4, "body_part_id": 1, "measurement_kind": "duration"}
    preview = browser.get("/api/v1/exercises/search", params={"q": "synthetic", "live": "true"})
    assert preview.status_code == 200, preview.text
    assert preview.json()["items"][-1] == {
        "source": "live_provider", "provider": "synthetic",
        "provider_id": adapter.reference.provider_id, "name": adapter.reference.name,
    }
    first = browser.post("/api/v1/provider-exercises", headers=headers, json=body)
    assert first.status_code == 201, first.text
    second = browser.post("/api/v1/provider-exercises", headers=headers, json=body)
    assert second.status_code == 200, second.text
    assert first.json() == second.json()
    assert first.json()["name"] == adapter.reference.name
    assert first.json()["source_type"] == "provider"
    assert first.json()["measurement_kind"] == "duration"
    with engine.connect() as c:
        record = c.execute(sa.select(s.provider_exercises).where(
            s.provider_exercises.c.exercise_id == first.json()["id"],
        )).mappings().one()
        for column in ["instructions", "target_muscles", "secondary_muscles",
                       "media_references", "raw_payload", "provider_body_part",
                       "provider_equipment", "provider_updated_at"]:
            assert record[column] is None
        assert record["provider_name"] == adapter.name
        assert record["provider_exercise_id"] == adapter.reference.provider_id
        assert c.execute(sa.select(s.exercises.c.description).where(
            s.exercises.c.id == first.json()["id"])).scalar_one() is None
    async def unavailable(query, budget):
        """Model a later vendor outage without touching the retained reference."""
        raise ProviderUnavailable()
    monkeypatch.setattr(adapter, "search", unavailable)
    for client in [browser, other]:
        response = client.get("/api/v1/exercises/search", params={
            "q": adapter.reference.name, "live": "true",
        })
        assert response.status_code == 200
        assert response.json()["provider"]["status"] == "unavailable"
        assert response.json()["items"][0]["id"] == first.json()["id"]
    conflict = browser.post("/api/v1/provider-exercises", headers=headers, json={
        **body, "measurement_kind": "reps",
    })
    assert conflict.status_code == 409
    assert conflict.json()["error"]["code"] == "conflict"


def test_provider_selection_denies_exercisedb_before_lookup(exercise_api, monkeypatch):
    """Real provider retention cannot be enabled by a client or the presence of a key."""
    from app.exercise_providers import ExerciseDBProvider
    browser, _, headers, _ = exercise_api
    async def unexpected_resolve(*args):
        """A restricted provider must never be fetched for persistent selection."""
        raise AssertionError("restricted provider detail call")
    monkeypatch.setattr(ExerciseDBProvider, "resolve", unexpected_resolve)
    monkeypatch.setenv("EXERCISE_DB_API_KEY", "synthetic-present-key")
    response = browser.post("/api/v1/provider-exercises", headers=headers, json={
        "provider": "exercisedb", "provider_id": "synthetic-restricted-id",
        "category_id": 1, "body_part_id": 1,
    })
    assert response.status_code == 409, response.text
    assert response.json()["error"]["code"] == "provider_retention_not_permitted"


def test_provider_selection_requires_auth_csrf_and_valid_reference(
        exercise_api, synthetic_exercise_provider):
    """Only the configured adapter and validated classification may create a reference."""
    from fastapi.testclient import TestClient
    from app.main import app
    browser, _, headers, _ = exercise_api
    adapter = synthetic_exercise_provider
    body = {"provider": adapter.name, "provider_id": adapter.reference.provider_id,
            "category_id": 1, "body_part_id": 1}
    assert TestClient(app).post("/api/v1/provider-exercises", json=body).status_code == 401
    assert browser.post("/api/v1/provider-exercises", json=body).status_code == 403
    for invalid in [{"name": "forged"}, {"provider": "unknown"}, {"category_id": 32000},
                    {"body_part_id": None}, {"created_by_user_id": str(uuid4())},
                    {"measurement_kind": "duration"}, {"provider_id": " padded "}]:
        assert browser.post("/api/v1/provider-exercises", headers=headers,
                            json={**body, **invalid}).status_code == 422
    unavailable = browser.post("/api/v1/provider-exercises", headers=headers, json={
        **body, "provider_id": "unknown-synthetic-id",
    })
    assert unavailable.status_code == 503
    assert unavailable.json()["error"]["code"] == "provider_unavailable"


def test_provider_selection_concurrent_reuse(engine, exercise_api, synthetic_exercise_provider):
    """Independent users selecting the same provider identity commit only one base/subtype."""
    from threading import Barrier
    from app.auth.sessions import csrf_token
    browser, other, headers, _ = exercise_api
    adapter = synthetic_exercise_provider
    adapter.resolve_barrier = Barrier(2)
    other_headers = {"Origin": headers["Origin"], "X-CSRF-Token": csrf_token(
        other.cookies.get("__Host-unshaken_session"))}
    body = {"provider": adapter.name, "provider_id": adapter.reference.provider_id,
            "category_id": 1, "body_part_id": 1}
    with ThreadPoolExecutor(max_workers=2) as pool:
        pending = [pool.submit(client.post, "/api/v1/provider-exercises", headers=csrf, json=body)
                   for client, csrf in [(browser, headers), (other, other_headers)]]
        responses = [future.result(timeout=10) for future in pending]
    assert sorted(response.status_code for response in responses) == [200, 201], [
        response.text for response in responses]
    assert responses[0].json()["id"] == responses[1].json()["id"]
    with engine.connect() as c:
        assert c.execute(sa.select(sa.func.count()).select_from(s.provider_exercises).where(
            s.provider_exercises.c.provider_name == adapter.name,
            s.provider_exercises.c.provider_exercise_id == adapter.reference.provider_id,
        )).scalar_one() == 1
        assert c.execute(sa.select(sa.func.count()).select_from(s.exercises).where(
            s.exercises.c.name == adapter.reference.name)).scalar_one() == 1


def test_provider_selection_failure_rolls_back(engine, exercise_api, synthetic_exercise_provider, monkeypatch):
    """A subtype insertion failure rolls back both the new base row and reference."""
    from sqlalchemy.engine import Connection
    original = Connection.execute
    def fail_provider(self, statement, *args, **kwargs):
        """Inject storage failure after the synthetic exercise base row is written."""
        if getattr(statement, "table", None) is s.provider_exercises and statement.is_insert:
            raise RuntimeError("synthetic provider storage failure")
        return original(self, statement, *args, **kwargs)
    monkeypatch.setattr(Connection, "execute", fail_provider)
    browser, _, headers, _ = exercise_api
    adapter = synthetic_exercise_provider
    response = browser.post("/api/v1/provider-exercises", headers=headers, json={
        "provider": adapter.name, "provider_id": adapter.reference.provider_id,
        "category_id": 1, "body_part_id": 1,
    })
    assert response.status_code == 500
    with engine.connect() as c:
        assert c.execute(sa.select(sa.func.count()).select_from(s.exercises).where(
            s.exercises.c.name == adapter.reference.name)).scalar_one() == 0

def test_provider_resolution_rechecks_revoked_session(
        engine, exercise_api, synthetic_exercise_provider, monkeypatch):
    """A session revoked while the adapter resolves cannot persist a reference."""
    from app.auth.sessions import revoke_session
    browser, _, headers, _ = exercise_api
    adapter = synthetic_exercise_provider
    async def resolve_then_revoke(provider_id, budget):
        """Simulate revocation after network admission and before final writes."""
        with engine.begin() as c:
            revoke_session(c, browser.cookies.get("__Host-unshaken_session"))
        return adapter.reference
    monkeypatch.setattr(adapter, "resolve", resolve_then_revoke)
    response = browser.post("/api/v1/provider-exercises", headers=headers, json={
        "provider": adapter.name, "provider_id": adapter.reference.provider_id,
        "category_id": 1, "body_part_id": 1,
    })
    assert response.status_code == 401
    with engine.connect() as c:
        assert c.execute(sa.select(sa.func.count()).select_from(s.exercises).where(
            s.exercises.c.name == adapter.reference.name)).scalar_one() == 0


def test_provider_resolution_rejects_mismatched_identity(
        engine, exercise_api, synthetic_exercise_provider, monkeypatch):
    """Only the adapter-verified exact requested reference reaches persistence."""
    from app.exercise_providers import ProviderReference
    browser, _, headers, _ = exercise_api
    adapter = synthetic_exercise_provider
    async def wrong_identity(provider_id, budget):
        """Supply synthetic malformed lookup output."""
        return ProviderReference("different-id", adapter.reference.name)
    monkeypatch.setattr(adapter, "resolve", wrong_identity)
    response = browser.post("/api/v1/provider-exercises", headers=headers, json={
        "provider": adapter.name, "provider_id": adapter.reference.provider_id,
        "category_id": 1, "body_part_id": 1,
    })
    assert response.status_code == 503
    with engine.connect() as c:
        assert c.execute(sa.select(sa.func.count()).select_from(s.exercises).where(
            s.exercises.c.name == adapter.reference.name)).scalar_one() == 0


def test_history_reads_actual_completed_and_partial_lifecycle(engine, exercise_api):
    """Retain owner-scoped pages, captured units and completed occurrences."""
    browser, other, headers, _ = exercise_api
    exercise = browser.post('/api/v1/exercises', headers=headers, json={
        'name': 'Synthetic history source', 'category_id': 4,
        'body_part_id': 1, 'measurement_kind': 'reps',
    }).json()
    template = browser.post('/api/v1/workout-templates', headers=headers, json={
        'name': 'History plan', 'exercises': [{
            'exercise_id': exercise['id'], 'position': 1,
            'sets': [{'set_number': 1, 'target_reps': 8}],
        }],
    })
    assert template.status_code == 201, template.text
    started = browser.post('/api/v1/workout-sessions', headers=headers,
                           json={'template_id': template.json()['id']})
    assert started.status_code == 201, started.text
    completed_id = started.json()['id']
    assert browser.get(f'/api/v1/workout-history/{completed_id}').status_code == 404
    assert browser.get('/api/v1/workout-history').json()['items'] == []
    set_id = browser.get('/api/v1/workout-sessions/active').json()['exercises'][0]['sets'][0]['id']
    assert browser.post(f'/api/v1/workout-sessions/{completed_id}/sets/{set_id}/complete',
                        headers=headers, json={'actual_reps': 8, 'actual_weight': 0, 'weight_unit': 'lb'}).status_code == 200
    assert browser.post(f'/api/v1/workout-sessions/{completed_id}/finish',
                        headers=headers, json={'update_template': False}).status_code == 200
    started = browser.post('/api/v1/workout-sessions', headers=headers, json={'name': 'Partial history'})
    assert started.status_code == 201, started.text
    partial_id = started.json()['id']
    added = browser.post(f'/api/v1/workout-sessions/{partial_id}/exercises', headers=headers,
                         json={'exercise_id': exercise['id'], 'position': 1, 'set_count': 2})
    assert added.status_code == 201, added.text
    set_id = added.json()['sets'][0]['id']
    assert browser.post(f'/api/v1/workout-sessions/{partial_id}/sets/{set_id}/complete',
                        headers=headers, json={'actual_reps': 5}).status_code == 200
    assert browser.post(f'/api/v1/workout-sessions/{partial_id}/finish', headers=headers,
                        json={'mode': 'save_partial'}).status_code == 200
    page = browser.get('/api/v1/workout-history', params={'limit': 1})
    assert page.status_code == 200, page.text
    assert page.json()['items'][0]['id'] == partial_id
    assert page.json()['items'][0]['status'] == 'cancelled'
    older = browser.get('/api/v1/workout-history', params={'limit': 1, 'cursor': page.json()['next_cursor']})
    assert older.status_code == 200, older.text
    assert older.json()['items'][0]['id'] == completed_id
    # Updating the source template after completion cannot rewrite history.
    renamed = browser.put(f'/api/v1/workout-templates/{template.json()["id"]}', headers=headers, json={
        'expected_version': 1, 'name': 'Renamed source',
        'exercises': [{'exercise_id': exercise['id'], 'position': 1,
                       'sets': [{'set_number': 1, 'target_reps': 9}]}],
    })
    assert renamed.status_code == 200, renamed.text
    completed_detail = browser.get(f'/api/v1/workout-history/{completed_id}')
    assert completed_detail.status_code == 200
    assert completed_detail.json()['name_snapshot'] == 'History plan'
    assert completed_detail.json()['exercises'][0]['sets'][0]['target_reps_snapshot'] == 8
    detail = browser.get(f'/api/v1/workout-history/{partial_id}')
    assert detail.status_code == 200, detail.text
    assert [row['status'] for row in detail.json()['exercises'][0]['sets']] == ['completed', 'cancelled']
    assert other.get(f'/api/v1/workout-history/{partial_id}').status_code == 404
    assert browser.get(f'/api/v1/workout-history/{uuid4()}').status_code == 404
    assert browser.get(f'/api/v1/workout-history/{completed_id}').json()['exercises'][0]['sets'][0]['weight_unit'] == 'lb'
    assert other.get('/api/v1/workout-history').json()['items'] == []
    # Foreign-key detachment must not hide retained snapshots or original IDs.
    with engine.begin() as connection:
        connection.execute(s.workout_templates.delete().where(
            s.workout_templates.c.id == UUID(template.json()['id'])))
        connection.execute(s.exercises.delete().where(s.exercises.c.id == UUID(exercise['id'])))
    detached = browser.get(f'/api/v1/workout-history/{completed_id}')
    assert detached.status_code == 200, detached.text
    assert detached.json()['source_template_id'] is None
    assert detached.json()['source_template_id_snapshot'] == template.json()['id']
    assert detached.json()['exercises'][0]['exercise_id'] is None
    assert detached.json()['exercises'][0]['exercise_id_snapshot'] == exercise['id']
    first = browser.get(f'/api/v1/exercises/{exercise["id"]}/performances', params={'limit': 1})
    assert first.status_code == 200, first.text
    assert first.json()['items'][0]['session_id'] == partial_id
    second = browser.get(f'/api/v1/exercises/{exercise["id"]}/performances',
                         params={'limit': 1, 'cursor': first.json()['next_cursor']})
    assert second.status_code == 200, second.text
    assert second.json()['items'][0]['session_id'] == completed_id
    assert second.json()['items'][0]['weight_unit'] == 'lb'
    assert float(second.json()['items'][0]['actual_weight']) == 0
    assert other.get(f'/api/v1/exercises/{exercise["id"]}/performances').json()['items'] == []
    assert browser.get('/api/v1/workout-history', params={'cursor': 'invalid'}).status_code == 422
    assert browser.get('/api/v1/workout-history', params={'limit': 101}).status_code == 422


def test_history_cursor_tie_order_is_stable_in_postgresql(engine):
    """Both descending keysets use UUID tie-breakers without duplicates."""
    from datetime import datetime, timezone
    from app.db.workout_history import _page
    stamp = datetime(2026, 1, 1, tzinfo=timezone.utc)
    ids = sorted([uuid4() for _ in range(3)], reverse=True)
    values = sa.values(sa.column('at', sa.DateTime(timezone=True)),
                       sa.column('id', sa.Uuid()), name='items').data([(stamp, item) for item in ids])
    query = sa.select(values.c.at, values.c.id)
    with engine.connect() as c:
        first = _page(c, query, values.c.at, values.c.id, 2, None)
        second = _page(c, query, values.c.at, values.c.id, 2, first['next_cursor'])
    assert [row['id'] for row in first['items'] + second['items']] == ids
    assert second['next_cursor'] is None
