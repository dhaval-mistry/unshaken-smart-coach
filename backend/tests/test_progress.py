"""Body numbers by day, on disposable PostgreSQL 17."""

from datetime import date, datetime, timedelta, timezone
from uuid import uuid4

import pytest
import sqlalchemy as sa

from app.db import schema as s
from test_database import _session_owner, auth_test_app, engine, exercise_api, rejects, user  # noqa: F401

PROGRESS = '/api/v1/progress'
DAY = f'{PROGRESS}/entries/2026-12-30'
MY_BODY = {'preferred_weight_unit': 'lb', 'length_unit': 'cm', 'height_cm': 177.8, 'target_weight_kg': 79.379}


def _other_headers(headers, other):
    from app.auth.sessions import csrf_token
    return {**headers, 'X-CSRF-Token': csrf_token(other.cookies.get('__Host-unshaken_session'))}


@pytest.mark.parametrize('numbers', [
    {}, {'weight_kg': 0}, {'weight_kg': -1}, {'weight_kg': 'NaN'}, {'body_fat_percent': 101}, {'muscle_percent': -1},
    {'waist_cm': 301}, {'weight_kg': 80, 'neck_cm': 0}, {'waist_cm': 'NaN'},
])
def test_the_database_refuses_impossible_numbers(engine, numbers):
    """Hold the basic limits even if the app has a mistake."""
    rejects(engine, lambda c: c.execute(
        s.body_entries.insert().values(user_id=user(c), measured_on=date(2026, 12, 30), **numbers)))


@pytest.mark.parametrize('values', [{'length_unit': 'ft'}, {'height_cm': 0}, {'height_cm': 301}, {'target_weight_kg': -5}])
def test_the_database_refuses_an_impossible_body(engine, values):
    rejects(engine, lambda c: c.execute(s.users.update().where(s.users.c.id == user(c)).values(**values)))


@pytest.mark.parametrize('saved', ['a day', 'a target'])
def test_going_back_keeps_saved_numbers(engine, monkeypatch, saved):
    """The step undoes itself only while there is nothing to lose."""
    from alembic import command
    from app.db.cli import alembic_config
    from app.db.config import database_engine
    from test_database import new_disposable_database

    url = new_disposable_database(engine, 'progress_back')
    monkeypatch.setenv('DATABASE_URL', url.render_as_string(hide_password=False))
    config = alembic_config()
    config.attributes['disposable_test'] = True
    command.upgrade(config, 'head')
    command.downgrade(config, '0012_onboarding_email')
    command.upgrade(config, 'head')
    db = database_engine(url)
    try:
        with db.begin() as c:
            owner = user(c)
            if saved == 'a day':
                c.execute(s.body_entries.insert().values(user_id=owner, measured_on=date(2026, 12, 30), weight_kg=80))
            else:
                c.execute(s.users.update().where(s.users.c.id == owner).values(target_weight_kg=80))
        with pytest.raises(RuntimeError, match='cannot be undone'):
            command.downgrade(config, '0012_onboarding_email')
        with db.connect() as c:
            assert sa.inspect(c).has_table('body_entries')
            assert c.execute(sa.select(s.users.c.target_weight_kg)).scalar_one() == (None if saved == 'a day' else 80)
    finally:
        db.dispose()


def test_people_who_joined_earlier_start_with_inches_and_nothing_else(exercise_api):
    browser, _, _, _ = exercise_api
    opened = browser.get(PROGRESS)
    assert opened.status_code == 200, opened.text
    assert opened.json() == {'my_body': {'preferred_weight_unit': 'kg', 'length_unit': 'in', 'height_cm': None,
                                         'target_weight_kg': None}, 'entries': []}


def test_units_height_and_target_are_saved_together(engine, exercise_api):
    """The weight unit is the same one the profile shows. Null clears a number."""
    browser, other, headers, _ = exercise_api
    saved = browser.put(f'{PROGRESS}/my-body', headers=headers, json=MY_BODY)
    assert saved.status_code == 200, saved.text
    assert saved.json() == MY_BODY == browser.get(PROGRESS).json()['my_body']
    assert browser.get('/api/v1/auth/session').json()['preferred_weight_unit'] == 'lb'
    assert other.get(PROGRESS).json()['my_body']['height_cm'] is None

    cleared = {**MY_BODY, 'height_cm': None, 'target_weight_kg': None}
    assert browser.put(f'{PROGRESS}/my-body', headers=headers, json=cleared).json() == cleared
    for bad in ({}, {**MY_BODY, 'length_unit': 'ft'}, {**MY_BODY, 'height_cm': 0}, {**MY_BODY, 'target_weight_kg': 5000},
                {**MY_BODY, 'extra': 1}, {key: MY_BODY[key] for key in ('preferred_weight_unit', 'length_unit')}):
        assert browser.put(f'{PROGRESS}/my-body', headers=headers, json=bad).status_code == 422, bad


def test_a_day_is_saved_replaced_and_deleted(exercise_api):
    browser, _, headers, _ = exercise_api
    first = browser.put(DAY, headers=headers, json={'weight_kg': 82.554, 'waist_cm': 91.44})
    assert first.status_code == 200, first.text
    assert (first.json()['measured_on'], first.json()['weight_kg'], first.json()['waist_cm']) == ('2026-12-30', 82.554, 91.44)
    assert browser.put(f'{PROGRESS}/entries/2026-12-01', headers=headers, json={'muscle_percent': 38}).status_code == 200

    # The new numbers replace the whole day, so the waist is gone.
    again = browser.put(DAY, headers=headers, json={'weight_kg': 82, 'neck_cm': 39.5})
    assert again.json()['waist_cm'] is None
    entries = browser.get(PROGRESS).json()['entries']
    assert [entry['measured_on'] for entry in entries] == ['2026-12-01', '2026-12-30']
    assert entries[1] == again.json() and set(entries[0]) == {'measured_on', *s.BODY_NUMBERS}

    assert browser.delete(DAY, headers=headers).status_code == 204
    assert browser.delete(DAY, headers=headers).status_code == 404
    assert [entry['measured_on'] for entry in browser.get(PROGRESS).json()['entries']] == ['2026-12-01']


@pytest.mark.parametrize('numbers', [
    {}, {'weight_kg': None}, {'weight_kg': 0}, {'weight_kg': 825}, {'weight_kg': 80.1234}, {'body_fat_percent': 101},
    {'waist_cm': 'wide'}, {'waist_cm': 300.01}, {'shoe_size': 44}, [],
])
def test_wrong_numbers_are_refused_and_change_nothing(exercise_api, numbers):
    browser, _, headers, _ = exercise_api
    assert browser.put(DAY, headers=headers, json={'weight_kg': 80}).status_code == 200
    refused = browser.put(DAY, headers=headers, json=numbers)
    assert refused.status_code == 422 and refused.json()['error']['code'] == 'invalid_request'
    assert [entry['weight_kg'] for entry in browser.get(PROGRESS).json()['entries']] == [80]


def test_future_and_unreal_days_are_refused(exercise_api):
    """It can already be tomorrow where the person is, but never two days later."""
    browser, _, headers, _ = exercise_api
    today = datetime.now(timezone.utc).date()
    for day in (today + timedelta(days=2), '1899-12-31', '2026-02-30', 'today'):
        assert browser.put(f'{PROGRESS}/entries/{day}', headers=headers, json={'weight_kg': 80}).status_code == 422, day
    assert browser.put(f'{PROGRESS}/entries/{today}', headers=headers, json={'weight_kg': 80}).status_code == 200


def test_nobody_reaches_another_persons_numbers(engine, exercise_api):
    browser, other, headers, _ = exercise_api
    theirs = _other_headers(headers, other)
    assert browser.put(DAY, headers=headers, json={'weight_kg': 80}).status_code == 200
    assert other.get(PROGRESS).json()['entries'] == []
    assert other.delete(DAY, headers=theirs).status_code == 404
    assert other.put(DAY, headers=theirs, json={'weight_kg': 60}).status_code == 200
    assert browser.get(PROGRESS).json()['entries'][0]['weight_kg'] == 80
    with engine.connect() as c:
        assert c.execute(sa.select(s.body_entries.c.weight_kg).where(
            s.body_entries.c.user_id == _session_owner(c, other))).scalar_one() == 60

    calls = (('PUT', DAY, {'weight_kg': 70}), ('PUT', f'{PROGRESS}/my-body', MY_BODY), ('DELETE', DAY, None))
    for method, path, body in calls:
        assert browser.request(method, path, json=body).status_code == 403
    browser.cookies.clear()
    assert browser.get(PROGRESS).status_code == 401
    for method, path, body in calls:
        assert browser.request(method, path, headers=headers, json=body).status_code == 401


def test_every_call_is_recorded_without_the_numbers(exercise_api, monkeypatch):
    """Logs, metrics and traces say what happened, never how much someone weighs or on which day."""
    from app.api import progress
    from simple_telemetry.logging import safe_http_attributes, safe_labels

    recorded, spans = [], []
    real_span = progress.operation_span
    monkeypatch.setattr(progress, 'record_operation', lambda name, outcome, seconds: recorded.append((name, outcome)))
    monkeypatch.setattr(progress, 'operation_span', lambda name: spans.append(name) or real_span(name))
    browser, _, headers, _ = exercise_api
    browser.get(PROGRESS)
    browser.put(f'{PROGRESS}/my-body', headers=headers, json=MY_BODY)
    browser.put(DAY, headers=headers, json={'weight_kg': 80})
    browser.delete(DAY, headers=headers)
    browser.delete(DAY, headers=headers)
    assert recorded == [('progress.read', 'success'), ('progress.body.save', 'success'), ('progress.entry.save', 'success'),
                        ('progress.entry.delete', 'success'), ('progress.entry.delete', 'error')]
    assert spans.count('progress.database') == 5
    for name in {*spans}:
        assert safe_labels(name, 'success')['operation'] == name
    for route in ('', '/my-body', '/entries/{day}'):
        assert safe_http_attributes(PROGRESS + route, 'PUT', 200, 'none')['http.route'] == PROGRESS + route


def test_saving_and_deleting_a_day_leaves_a_record_without_the_date(exercise_api, monkeypatch):
    """The real address has a date in it. Grafana must get the request, but not the date."""
    from simple_telemetry import requests

    logged, counted = [], []
    monkeypatch.setattr(requests, 'log_http_request', lambda **all: logged.append((all['method'], all['route'], all['status_code'])))
    monkeypatch.setattr(requests, 'record_http_request', lambda route, method, status, *_: counted.append((method, route, status)))
    browser, _, headers, _ = exercise_api
    browser.put(DAY, headers=headers, json={'weight_kg': 80})
    browser.delete(DAY, headers=headers)
    assert logged == counted == [('PUT', PROGRESS + '/entries/{day}', 200), ('DELETE', PROGRESS + '/entries/{day}', 204)]


def test_a_database_problem_is_said_plainly(exercise_api, monkeypatch):
    browser, _, headers, _ = exercise_api

    def fail(*_):
        raise sa.exc.OperationalError('private statement', {}, Exception('private'))

    monkeypatch.setattr('app.db.progress.save_entry', fail)
    failed = browser.put(DAY, headers=headers, json={'weight_kg': 80})
    assert failed.status_code == 503 and failed.json()['error']['code'] == 'database_unavailable'
    assert 'private' not in failed.text
