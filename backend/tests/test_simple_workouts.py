"""Saving, finishing and discarding workouts, on disposable PostgreSQL 17."""

import time
from uuid import UUID, uuid4

import pytest
import sqlalchemy as sa
from alembic import command

from app.db import schema as s
from app.db.cli import alembic_config
from app.db.config import database_engine
from test_database import (_session_owner, auth_test_app, complete_set, engine, exercise, exercise_api,  # noqa: F401
                           new_disposable_database, session, template, user)

SESSIONS, TEMPLATES = '/api/v1/workout-sessions', '/api/v1/workout-templates'


def _other_headers(headers, other):
    from app.auth.sessions import csrf_token
    return {**headers, 'X-CSRF-Token': csrf_token(other.cookies.get('__Host-unshaken_session'))}


def _exercise(browser, headers, category=4, kind='reps'):
    created = browser.post('/api/v1/exercises', headers=headers, json={
        'name': f'Synthetic {uuid4().hex[:8]}', 'category_id': category, 'body_part_id': 2, 'measurement_kind': kind})
    assert created.status_code == 201, created.text
    return created.json()['id']


def _started(browser, headers, sets=1):
    """Create a template, start it, and return the ids and the plan."""
    plan = {'name': 'Push Day', 'exercises': [{'exercise_id': _exercise(browser, headers), 'position': 1,
            'sets': [{'set_number': n + 1, 'target_reps': 8} for n in range(sets)]}]}
    template_id = browser.post(TEMPLATES, headers=headers, json=plan).json()['id']
    workout = browser.post(SESSIONS, headers=headers, json={'template_id': template_id})
    assert workout.status_code == 201, workout.text
    ids = [row['id'] for row in browser.get(f'{SESSIONS}/active').json()['exercises'][0]['sets']]
    return template_id, workout.json()['id'], ids, plan


def _log(browser, headers, workout, set_id, reps=8):
    done = browser.post(f'{SESSIONS}/{workout}/sets/{set_id}/complete', headers=headers, json={'actual_reps': reps})
    assert done.status_code == 200, done.text


def _count(engine, workout):
    """Count the rows a workout still owns."""
    with engine.connect() as c:
        entries = sa.select(s.session_exercises.c.id).where(s.session_exercises.c.session_id == UUID(workout))
        return tuple(c.execute(sa.select(sa.func.count()).select_from(table).where(clause)).scalar_one() for table, clause in (
            (s.workout_sessions, s.workout_sessions.c.id == UUID(workout)),
            (s.session_exercises, s.session_exercises.c.session_id == UUID(workout)),
            (s.session_sets, s.session_sets.c.session_exercise_id.in_(entries))))


@pytest.mark.parametrize(('category', 'kind', 'good', 'bad'), [
    (4, 'reps', {'actual_reps': 8}, [{}, {'actual_reps': 0}, {'actual_reps': 3_000_000_000}, {'actual_duration_seconds': 5}]),
    (7, 'duration_distance', {'actual_duration_seconds': 600, 'actual_distance_meters': '1500'},
     [{'actual_duration_seconds': 10}, {'actual_distance_meters': '10'},
      {'actual_reps': 1, 'actual_duration_seconds': 10, 'actual_distance_meters': '10'}]),
    (8, 'duration', {'actual_duration_seconds': 30},
     [{'actual_reps': 1, 'actual_duration_seconds': 10}, {'actual_duration_seconds': -1}]),
])
def test_each_exercise_kind_accepts_only_its_own_results(engine, exercise_api, category, kind, good, bad):
    """The app checks results now that the database keeps only basic rules."""
    browser, _, headers, _ = exercise_api
    workout = browser.post(SESSIONS, headers=headers, json={'name': 'Kinds'}).json()['id']
    with engine.begin() as c:
        made = str(exercise(c, category=category, kind=kind))
    added = browser.post(f'{SESSIONS}/{workout}/exercises', headers=headers, json={
        'exercise_id': made, 'position': 1, 'set_count': 1}).json()
    path = f'{SESSIONS}/{workout}/sets/{added["sets"][0]["id"]}/complete'
    for values in bad:
        assert browser.post(path, headers=headers, json=values).status_code == 422, values
    saved = browser.post(path, headers=headers, json=good)
    assert saved.status_code == 200, saved.text
    assert saved.json()['completed_at'] == saved.json()['rest_started_at']
    assert browser.post(path, headers=headers, json=good).json() == saved.json()


def test_finish_saves_the_workout_and_template_together(engine, exercise_api, monkeypatch):
    """A failure saves neither, so the user can simply finish again."""
    import app.db.workout_templates as templates

    browser, _, headers, _ = exercise_api
    template_id, workout, (set_id,), plan = _started(browser, headers)
    _log(browser, headers, workout, set_id, reps=10)
    plan['exercises'][0]['sets'][0].update(target_reps=10, rest_seconds=90)
    body = {'update_template': True, 'expected_version': 1, 'target_plan': plan}
    save = templates.save_template

    def fail_after_saving(*args):
        save(*args)
        raise RuntimeError('Synthetic failure')

    with monkeypatch.context() as patch:
        patch.setattr(templates, 'save_template', fail_after_saving)
        assert browser.post(f'{SESSIONS}/{workout}/finish', headers=headers, json=body).status_code == 500
    assert browser.get(f'{TEMPLATES}/{template_id}').json()['version'] == 1
    assert browser.get(f'{SESSIONS}/active').json()['id'] == workout

    done = browser.post(f'{SESSIONS}/{workout}/finish', headers=headers, json=body)
    assert done.json() == {'id': workout, 'status': 'completed', 'template_update': 'applied'}
    detail = browser.get(f'{TEMPLATES}/{template_id}').json()
    target = detail['exercises'][0]['sets'][0]
    assert (detail['version'], target['target_reps'], target['rest_seconds']) == (2, 10, 90)
    # The workout keeps the plan it started with.
    kept = browser.get(f'/api/v1/workout-history/{workout}').json()['exercises'][0]['sets'][0]
    assert (kept['target_reps_snapshot'], kept['actual_reps'], kept['rest_seconds']) == (8, 10, 120)


def test_finish_with_a_wrong_plan_keeps_the_workout_active(exercise_api):
    """A plan that uses someone else's exercise is refused and saves nothing."""
    browser, other, headers, _ = exercise_api
    template_id, workout, (set_id,), plan = _started(browser, headers)
    _log(browser, headers, workout, set_id)
    plan['exercises'][0]['exercise_id'] = _exercise(other, _other_headers(headers, other))
    refused = browser.post(f'{SESSIONS}/{workout}/finish', headers=headers, json={
        'update_template': True, 'expected_version': 1, 'target_plan': plan})
    assert refused.status_code == 404
    assert browser.get(f'{SESSIONS}/active').json()['id'] == workout
    assert browser.get(f'{TEMPLATES}/{template_id}').json()['version'] == 1


def test_discard_deletes_only_my_own_active_workout(engine, exercise_api):
    """Discard needs a clear yes, and never touches finished or other people's workouts."""
    browser, other, headers, _ = exercise_api
    template_id, finished, (set_id,), _ = _started(browser, headers)
    _log(browser, headers, finished, set_id)
    assert browser.post(f'{SESSIONS}/{finished}/finish', headers=headers, json={}).status_code == 200
    active = browser.post(SESSIONS, headers=headers, json={'template_id': template_id}).json()['id']
    entry = browser.get(f'{SESSIONS}/active').json()['exercises'][0]
    _log(browser, headers, active, entry['sets'][0]['id'])
    yes = {'action': 'discard', 'confirm_discard_completed_work': True}
    path = f'{SESSIONS}/{active}/cancel'
    assert browser.post(path, headers=headers, json={'action': 'discard'}).status_code == 422
    assert browser.post(path, headers={'Origin': headers['Origin']}, json=yes).status_code == 403
    assert other.post(path, headers=_other_headers(headers, other), json=yes).status_code == 404
    done = browser.post(f'{SESSIONS}/{finished}/cancel', headers=headers, json=yes)
    assert (done.status_code, done.json()['error']['code']) == (409, 'workout_already_finished')
    assert _count(engine, active) == _count(engine, finished) == (1, 1, 1)

    assert browser.post(path, headers=headers, json=yes).json() == {'id': active, 'status': 'discarded'}
    assert browser.post(path, headers=headers, json=yes).status_code == 404
    assert _count(engine, active) == (0, 0, 0) and _count(engine, finished) == (1, 1, 1)
    assert browser.post(SESSIONS, headers=headers, json={'name': 'New start'}).status_code == 201


def test_remove_what_i_will_not_do_and_still_complete(exercise_api):
    """Do upper, delete lower, finish: history shows only what was done."""
    browser, other, headers, _ = exercise_api
    upper, lower = _exercise(browser, headers), _exercise(browser, headers)
    template_id = browser.post(TEMPLATES, headers=headers, json={'name': 'Upper and lower', 'exercises': [
        {'exercise_id': exercise, 'position': n + 1, 'sets': [{'set_number': k + 1, 'target_reps': 8} for k in range(2)]}
        for n, exercise in enumerate((upper, lower))]}).json()['id']
    before = browser.get(f'{TEMPLATES}/{template_id}').json()
    workout = browser.post(SESSIONS, headers=headers, json={'template_id': template_id}).json()['id']
    first, second = browser.get(f'{SESSIONS}/active').json()['exercises']
    done, undone = (row['id'] for row in first['sets'])
    _log(browser, headers, workout, done)
    root = f'{SESSIONS}/{workout}'

    # Logged work, other people and unknown IDs are refused, and nothing changes.
    for path in (f'sets/{done}', f"exercises/{first['id']}"):
        refused = browser.delete(f'{root}/{path}', headers=headers)
        assert (refused.status_code, refused.json()['error']['code']) == (409, 'set_already_completed')
    for path in (f'sets/{undone}', f"exercises/{second['id']}"):
        assert other.delete(f'{root}/{path}', headers=_other_headers(headers, other)).status_code == 404
        assert browser.delete(f'{root}/{path}', headers={'Origin': headers['Origin']}).status_code == 403
        assert browser.delete(f'{SESSIONS}/{uuid4()}/{path}', headers=headers).status_code == 404
    for path in (f'sets/{uuid4()}', f'exercises/{uuid4()}'):
        assert browser.delete(f'{root}/{path}', headers=headers).status_code == 404
    assert [len(entry['sets']) for entry in browser.get(f'{SESSIONS}/active').json()['exercises']] == [2, 2]

    for path in (f'sets/{undone}', f"exercises/{second['id']}"):
        removed = browser.delete(f'{root}/{path}', headers=headers)
        assert (removed.status_code, removed.content) == (204, b'')
        assert browser.delete(f'{root}/{path}', headers=headers).status_code == 404
    finished = browser.post(f'{root}/finish', headers=headers, json={}).json()
    assert finished == {'id': workout, 'status': 'completed', 'template_update': 'declined'}
    history = browser.get(f'/api/v1/workout-history/{workout}').json()
    assert (history['status'], len(history['exercises'])) == ('completed', 1)
    assert [(row['id'], row['status']) for row in history['exercises'][0]['sets']] == [(done, 'completed')]
    assert browser.get(f'{TEMPLATES}/{template_id}').json() == before
    late = browser.delete(f'{root}/sets/{done}', headers=headers)
    assert (late.status_code, late.json()['error']['code']) == (409, 'workout_already_finished')


def test_every_workout_route_is_logged_without_ids(exercise_api, caplog):
    """A new route can't be forgotten: each request logs its route pattern, never the real ID."""
    import logging
    import re
    from app.main import app

    browser, _, headers, _ = exercise_api
    caplog.set_level(logging.INFO, logger='unshaken.telemetry')
    calls = [(path, method) for path, methods in app.openapi()['paths'].items()
             if path.startswith('/api/v1/workout-') or path.endswith('/performances') for method in methods]
    assert ('/api/v1/workout-sessions/{session_id}/sets/{set_id}', 'delete') in calls
    for path, method in calls:
        caplog.clear()
        browser.request(method.upper(), re.sub(r'{\w+}', lambda _: str(uuid4()), path), headers=headers)
        logged = [vars(record)['http.route'] for record in caplog.records
                  if record.message == 'http.request.completed']
        assert logged == [path], (method, path)


def test_removing_the_last_set_removes_the_exercise(exercise_api):
    """An emptied workout stays active: add an exercise or discard it."""
    browser, _, headers, _ = exercise_api
    workout = browser.post(SESSIONS, headers=headers, json={'name': 'My workout'}).json()['id']
    add = {'exercise_id': _exercise(browser, headers), 'position': 1, 'set_count': 1}
    entry = browser.post(f'{SESSIONS}/{workout}/exercises', headers=headers, json=add).json()
    assert browser.delete(f"{SESSIONS}/{workout}/sets/{entry['sets'][0]['id']}", headers=headers).status_code == 204
    assert browser.get(f'{SESSIONS}/active').json()['exercises'] == []
    empty = browser.post(f'{SESSIONS}/{workout}/finish', headers=headers, json={})
    assert (empty.status_code, empty.json()['error']['code']) == (409, 'unfinished_sets')
    assert browser.post(f'{SESSIONS}/{workout}/exercises', headers=headers, json=add).status_code == 201


@pytest.mark.parametrize('pair', [('log', 'finish'), ('log', 'partial'), ('log', 'discard'), ('finish', 'finish'),
                                  ('finish', 'discard'), ('partial', 'discard'), ('log', 'remove')])
def test_two_taps_at_once_leave_one_clear_result(engine, exercise_api, pair):
    """Whichever request wins, the saved workout matches what both were told."""
    from concurrent.futures import ThreadPoolExecutor
    from threading import Barrier
    from fastapi.testclient import TestClient
    from app.main import app

    browser, _, headers, _ = exercise_api
    template_id, workout, ids, _ = _started(browser, headers, sets=2)
    for turn in range(4):
        if turn:
            workout = browser.post(SESSIONS, headers=headers, json={'template_id': template_id}).json()['id']
            ids = [row['id'] for row in browser.get(f'{SESSIONS}/active').json()['exercises'][0]['sets']]
        for set_id in ids if 'log' not in pair else ids[:1]:
            _log(browser, headers, workout, set_id)
        calls = {'log': (f'sets/{ids[1]}/complete', {'actual_reps': 8}), 'finish': ('finish', {}),
                 'partial': ('cancel', {'action': 'save'}), 'remove': (f'sets/{ids[1]}', None),
                 'discard': ('cancel', {'action': 'discard', 'confirm_discard_completed_work': True})}
        ready = Barrier(2)

        def tap(name):
            client = TestClient(app, base_url=headers['Origin'], raise_server_exceptions=False)
            client.cookies.update(browser.cookies)
            path, body = calls[name]
            ready.wait(timeout=5)
            return client.request('DELETE' if name == 'remove' else 'POST', f'{SESSIONS}/{workout}/{path}',
                                  headers=headers, json=body).status_code

        with ThreadPoolExecutor(2) as pool:
            first, second = pool.map(tap, pair)
        assert {first, second} <= {200, 204, 404, 409} and {200, 204} & {first, second}, (first, second)
        with engine.connect() as c:
            status = c.execute(sa.select(s.workout_sessions.c.status).where(
                s.workout_sessions.c.id == UUID(workout))).scalar_one_or_none()
            second_set = c.execute(sa.select(s.session_sets.c.status).where(
                s.session_sets.c.id == UUID(ids[1]))).scalar_one_or_none()
        if pair == ('finish', 'finish'):
            assert (first, second, status) == (200, 200, 'completed')
        elif pair[0] != 'log':
            assert [first, second].count(200) == 1
            assert status == (None if second == 200 else {'finish': 'completed', 'partial': 'cancelled'}[pair[0]])
        elif pair[1] == 'remove':
            assert (first, second, second_set) in ((200, 409, 'completed'), (404, 204, None))
        elif pair[1] == 'discard':
            assert second == 200 and status is None and second_set is None
        elif pair[1] == 'partial':
            assert second == 200 and (status, second_set) == ('cancelled', 'completed' if first == 200 else 'cancelled')
        else:
            assert (first, second_set) == (200, 'completed')
            assert status == ('completed' if second == 200 else 'in_progress')
        if status == 'in_progress':
            assert browser.post(f'{SESSIONS}/{workout}/finish', headers=headers, json={}).status_code == 200


def test_only_the_same_user_waits(engine):
    """Two people can save at once, even from one shared template."""
    from app.db.workout_sessions import start_workout

    with engine.begin() as c:
        me, sam = user(c), user(c)
        shared, *_ = template(c)
    with engine.begin() as mine:
        start_workout(mine, me, shared)
        with engine.begin() as sams:
            sams.exec_driver_sql("SET LOCAL lock_timeout = '300ms'")
            assert start_workout(sams, sam, shared)['status'] == 'in_progress'
        with pytest.raises(sa.exc.DBAPIError) as waited:
            with engine.begin() as again:
                again.exec_driver_sql("SET LOCAL lock_timeout = '300ms'")
                start_workout(again, me, shared)
        assert waited.value.orig.sqlstate == '55P03'


def test_start_edit_and_finish_stay_fast_with_300_workouts(engine, exercise_api):
    """Use the real request limits after 300 finished workouts from one template."""
    browser, _, headers, _ = exercise_api
    with engine.begin() as c:
        owner = _session_owner(c, browser)
        plan = template(c, owner=owner)
        for _ in range(300):
            _, workout, _, set_id = session(c, owner=owner, source=plan)
            complete_set(c, set_id, owner, actual_reps=8)
            c.execute(s.workout_sessions.update().where(s.workout_sessions.c.id == workout).values(
                status='completed', finished_at=sa.func.clock_timestamp(), template_update_status='declined'))
    template_id = str(plan[0])
    target = {'name': 'Edited', 'exercises': [{'exercise_id': str(plan[1]), 'position': 1,
                                               'sets': [{'set_number': 1, 'target_reps': 9}]}]}
    past = sa.select(s.workout_sessions).where(s.workout_sessions.c.status == 'completed',
                                               s.workout_sessions.c.user_id == owner).order_by(s.workout_sessions.c.id)
    with engine.connect() as c:
        before = c.execute(past).all()
    assert len(before) == 300

    def timed(call, status):
        begin = time.monotonic()
        response = call()
        assert response.status_code == status, response.text
        assert time.monotonic() - begin < 1
        return response

    timed(lambda: browser.put(f'{TEMPLATES}/{template_id}', headers=headers, json={**target, 'expected_version': 1}), 200)
    workout = timed(lambda: browser.post(SESSIONS, headers=headers, json={'template_id': template_id}), 201).json()['id']
    set_id = browser.get(f'{SESSIONS}/active').json()['exercises'][0]['sets'][0]['id']
    _log(browser, headers, workout, set_id)
    done = timed(lambda: browser.post(f'{SESSIONS}/{workout}/finish', headers=headers, json={
        'update_template': True, 'expected_version': 2, 'target_plan': target}), 200)
    assert done.json()['template_update'] == 'applied'
    with engine.connect() as c:
        assert [row for row in c.execute(past).all() if str(row.id) != workout] == before


def test_the_app_login_can_do_everything(engine, exercise_api):
    """Start, add, remove, discard, finish and delete with only the permissions in the setup guide."""
    browser, _, headers, resources = exercise_api
    assert resources._engine.url.username.startswith('usc_test_')

    # An empty workout, then a shared and an own exercise, as the app sends them.
    with engine.begin() as c:
        shared = str(exercise(c))
    empty = browser.post(SESSIONS, headers=headers, json={'name': 'Evening workout'})
    assert empty.status_code == 201, empty.text
    empty = empty.json()['id']
    for position, exercise_id in enumerate((shared, _exercise(browser, headers)), 1):
        added = browser.post(f'{SESSIONS}/{empty}/exercises', headers=headers, json={
            'exercise_id': exercise_id, 'position': position, 'set_count': 3})
        assert added.status_code == 201, added.text
    entries = browser.get(f'{SESSIONS}/active').json()['exercises']
    assert [len(entry['sets']) for entry in entries] == [3, 3]
    more = browser.post(f"{SESSIONS}/{empty}/exercises/{entries[0]['id']}/sets", headers=headers, json={
        'client_operation_id': str(uuid4()), 'set_count': 1})
    assert more.status_code == 201, more.text
    _log(browser, headers, empty, entries[0]['sets'][0]['id'])
    assert browser.delete(f"{SESSIONS}/{empty}/sets/{entries[0]['sets'][1]['id']}", headers=headers).status_code == 204
    assert browser.delete(f"{SESSIONS}/{empty}/exercises/{entries[1]['id']}", headers=headers).status_code == 204
    assert browser.post(f'{SESSIONS}/{empty}/finish', headers=headers, json={'mode': 'save_partial'}).status_code == 200

    template_id, workout, ids, plan = _started(browser, headers, sets=2)
    _log(browser, headers, workout, ids[0])
    gone = browser.post(f'{SESSIONS}/{workout}/cancel', headers=headers, json={
        'action': 'discard', 'confirm_discard_completed_work': True})
    assert gone.status_code == 200, gone.text
    workout = browser.post(SESSIONS, headers=headers, json={'template_id': template_id}).json()['id']
    for row in browser.get(f'{SESSIONS}/active').json()['exercises'][0]['sets']:
        _log(browser, headers, workout, row['id'])
    done = browser.post(f'{SESSIONS}/{workout}/finish', headers=headers, json={
        'update_template': True, 'expected_version': 1, 'target_plan': plan})
    assert done.json()['template_update'] == 'applied', done.text
    assert browser.delete(f'{TEMPLATES}/{template_id}', headers=headers).status_code == 204


def test_upgrade_keeps_every_existing_workout(engine, monkeypatch):
    """Fill the previous database version, upgrade it, and compare what users see."""
    url = new_disposable_database(engine, 'simple_upgrade')
    monkeypatch.setenv('DATABASE_URL', url.render_as_string(hide_password=False))
    cfg = alembic_config()
    cfg.attributes['disposable_test'] = True
    command.upgrade(cfg, '0008_classification_lock')
    db = database_engine(url)
    seen = """SELECT w.id, w.user_id, w.source_template_id, w.source_template_version, w.name_snapshot, w.status,
                     w.started_at, w.finished_at, w.created_at, w.updated_at,
                     e.id AS entry, e.exercise_id, e.name_snapshot AS exercise, e.position, x.id AS set_id,
                     x.target_reps_snapshot, x.actual_reps, x.status AS set_status, x.completed_at, x.rest_seconds
              FROM workout_sessions w JOIN session_exercises e ON e.session_id = w.id
              JOIN session_sets x ON x.session_exercise_id = e.id ORDER BY x.id"""
    try:
        with db.begin() as c:
            def one(sql, *values):
                return c.exec_driver_sql(sql, values).scalar_one()

            owner = one("INSERT INTO users (display_name, preferred_weight_unit, status) VALUES ('Synthetic', 'kg', 'active') RETURNING id")
            ex = one("INSERT INTO exercises (name, source_type, category_id, body_part_id, measurement_kind) "
                     "VALUES ('Bench', 'custom', 1, 1, 'reps') RETURNING id")
            c.exec_driver_sql('INSERT INTO custom_exercises VALUES (%s, %s)', (ex, owner))
            plan = one("INSERT INTO workout_templates (owner_user_id, template_type, name) "
                       "VALUES (%s, 'personal', 'Push Day') RETURNING id", owner)
            entry = one('INSERT INTO template_exercises (template_id, exercise_id, position) VALUES (%s, %s, 1) RETURNING id',
                        plan, ex)
            planned = one('INSERT INTO template_sets (template_exercise_id, set_number, target_reps) '
                          'VALUES (%s, 1, 8) RETURNING id', entry)
            ids = {}
            for case in ('done', 'waiting', 'partial', 'active'):
                w = one("INSERT INTO workout_sessions (user_id, source_template_id, source_template_id_snapshot, "
                        "source_template_type_snapshot, source_template_version, name_snapshot, status, template_update_status) "
                        "VALUES (%s, %s, %s, 'personal', 1, 'Push Day', 'in_progress', 'pending') RETURNING id", owner, plan, plan)
                e = one("INSERT INTO session_exercises (session_id, exercise_id, exercise_id_snapshot, "
                        "exercise_source_type_snapshot, source_template_exercise_id, source_template_exercise_id_snapshot, "
                        "name_snapshot, category_snapshot, body_part_snapshot, measurement_kind_snapshot, position) "
                        "VALUES (%s, %s, %s, 'custom', %s, %s, 'Bench', 'Barbell', 'None', 'reps', 1) RETURNING id",
                        w, ex, ex, entry, entry)
                x = one("INSERT INTO session_sets (session_exercise_id, source_template_set_id, source_template_set_id_snapshot, "
                        "set_number, target_reps_snapshot, status, was_in_starting_plan) "
                        "VALUES (%s, %s, %s, 1, 8, 'pending', true) RETURNING id", e, planned, planned)
                c.exec_driver_sql('UPDATE workout_sessions w SET starting_plan_snapshot = usc_snapshot(to_jsonb(w)) '
                                  'WHERE id = %s', (w,))
                ids[case] = w
                if case == 'active':
                    continue
                c.exec_driver_sql("UPDATE session_sets SET status = 'completed', actual_reps = 7, completed_at = t.at, "
                                  'rest_started_at = t.at FROM (SELECT clock_timestamp() AS at) t WHERE id = %s', (x,))
                if case == 'partial':
                    c.exec_driver_sql("UPDATE workout_sessions SET status = 'cancelled', finished_at = clock_timestamp() "
                                      'WHERE id = %s', (w,))
                    continue
                c.exec_driver_sql("UPDATE workout_sessions SET status = 'completed', finished_at = clock_timestamp(), "
                                  'template_update_requested = %s, template_update_status = %s WHERE id = %s',
                                  (case == 'waiting', 'pending' if case == 'waiting' else 'declined', w))
                if case == 'waiting':
                    c.exec_driver_sql('INSERT INTO workout_template_update_candidates (session_id, expected_source_version, '
                                      "target_plan, request_fingerprint) VALUES (%s, 1, '{}', %s)", (w, b'0' * 32))
        with db.connect() as c:
            before = c.exec_driver_sql(seen).all()
            templates = c.exec_driver_sql('SELECT id, name, version, updated_at FROM workout_templates').all()
        assert len(before) == 4
        command.upgrade(cfg, 'head')
        command.check(cfg)
        with db.connect() as c:
            assert c.exec_driver_sql(seen).all() == before
            assert c.exec_driver_sql('SELECT id, name, version, updated_at FROM workout_templates').all() == templates
            status = dict(c.exec_driver_sql('SELECT id, template_update_status FROM workout_sessions').all())
            assert {case: status[w] for case, w in ids.items()} == {
                'done': 'declined', 'waiting': 'conflict', 'partial': 'not_applicable', 'active': 'not_applicable'}
            left = set(c.exec_driver_sql("SELECT proname FROM pg_proc WHERE pronamespace = 'public'::regnamespace "
                                         "AND proname LIKE 'usc_%%'").scalars())
            assert left == {'usc_lock_classifications', 'usc_auth_identity_guard', 'usc_auth_transaction_guard',
                            'usc_apple_onboarding_guard'}
    finally:
        db.dispose()


@pytest.mark.parametrize('value', ['NaN', '-1'])
def test_cancelled_sets_and_odd_numbers_are_refused_by_basic_rules(engine, value):
    """Simple column rules still stop bad values, whatever writes them."""
    with engine.begin() as c:
        owner, _, _, set_id = session(c)
    for change in ({'status': 'cancelled', 'actual_reps': 3}, {'actual_weight': value, 'weight_unit': 'kg'}):
        with pytest.raises(sa.exc.IntegrityError):
            with engine.begin() as c:
                c.execute(s.session_sets.update().where(s.session_sets.c.id == set_id).values(**change))


def test_history_shows_what_was_done_and_starts_it_again(engine, exercise_api):
    """Best set, total weight, and a new workout with the same sets."""
    browser, other, headers, _ = exercise_api
    squat, plank, gone = (_exercise(browser, headers), _exercise(browser, headers, 8, 'duration'), _exercise(browser, headers))
    workout = browser.post(SESSIONS, headers=headers, json={'name': 'Morning'}).json()['id']

    def add(exercise_id, position, results, extra=0):
        """Add an exercise and log these results. Extra sets stay undone."""
        added = browser.post(f'{SESSIONS}/{workout}/exercises', headers=headers, json={
            'exercise_id': exercise_id, 'position': position, 'set_count': len(results) + extra}).json()
        for row, result in zip(added['sets'], results):
            saved = browser.post(f'{SESSIONS}/{workout}/sets/{row["id"]}/complete', headers=headers, json=result)
            assert saved.status_code == 200, saved.text

    def reps(count, weight=None, unit=None):
        return {'actual_reps': count, 'actual_weight': weight, 'weight_unit': unit}

    add(gone, 1, [reps(20), reps(25)])
    # 20 kg is heavier than 40 lb.
    add(squat, 2, [reps(12, '40', 'lb'), reps(5, '20', 'kg'), reps(8, '20', 'kg')], extra=1)
    add(plank, 3, [{'actual_duration_seconds': 45}, {'actual_duration_seconds': 90}])
    add(squat, 4, [], extra=1)
    # A workout in progress can't be repeated.
    assert browser.post(SESSIONS, headers=headers, json={'past_workout_id': workout}).status_code == 409
    assert browser.post(f'{SESSIONS}/{workout}/cancel', headers=headers, json={'action': 'save'}).status_code == 200

    item = browser.get('/api/v1/workout-history').json()['items'][0]
    best = [one['best_set'] for one in item['exercises']]
    assert [one['set_count'] for one in item['exercises']] == [2, 3, 2]
    assert best[0]['actual_reps'] == 25
    assert (float(best[1]['actual_weight']), best[1]['weight_unit'], best[1]['actual_reps']) == (20, 'kg', 8)
    assert best[2]['actual_duration_seconds'] == 90
    total = [(one['unit'], float(one['weight'])) for one in item['total_weight']]
    assert total == [('lb', 480), ('kg', 260)]
    detail = browser.get(f'/api/v1/workout-history/{workout}').json()
    assert detail['total_weight'] == item['total_weight']

    for wrong in ({'past_workout_id': workout, 'name': 'Two'}, {'past_workout_id': 'x'}, {}):
        assert browser.post(SESSIONS, headers=headers, json=wrong).status_code == 422
    assert browser.post(SESSIONS, headers=headers, json={'past_workout_id': str(uuid4())}).status_code == 404
    assert other.post(SESSIONS, headers=_other_headers(headers, other),
                      json={'past_workout_id': workout}).status_code == 404

    # An exercise that is gone is left out. One that now counts something else starts without numbers.
    with engine.begin() as c:
        c.execute(s.exercises.update().where(s.exercises.c.id == UUID(gone)).values(is_active=False))
        c.execute(s.exercises.update().where(s.exercises.c.id == UUID(plank)).values(measurement_kind='reps'))
    assert browser.post(SESSIONS, headers=headers, json={'past_workout_id': workout}).status_code == 201
    again = browser.get(f'{SESSIONS}/active').json()
    assert (again['name_snapshot'], again['source_template_id']) == ('Morning', None)
    first, second = again['exercises']
    assert [(one['position'], one['exercise_id']) for one in (first, second)] == [(1, squat), (2, plank)]
    assert [(one['set_number'], one['status'], one['target_reps_snapshot'], float(one['suggested_weight_snapshot']),
             one['suggested_weight_unit_snapshot']) for one in first['sets']] == [
        (1, 'pending', 12, 40, 'lb'), (2, 'pending', 5, 20, 'kg'), (3, 'pending', 8, 20, 'kg')]
    assert [(one['target_reps_snapshot'], one['target_duration_seconds_snapshot']) for one in second['sets']] == [(None, None)] * 2

    # Nothing left to repeat.
    browser.post(f'{SESSIONS}/{again["id"]}/cancel', headers=headers,
                 json={'action': 'discard', 'confirm_discard_completed_work': True})
    with engine.begin() as c:
        c.execute(s.exercises.update().where(s.exercises.c.id.in_([UUID(squat), UUID(plank)])).values(is_active=False))
    assert browser.post(SESSIONS, headers=headers, json={'past_workout_id': workout}).status_code == 404
    assert browser.get(f'{SESSIONS}/active').status_code == 404
