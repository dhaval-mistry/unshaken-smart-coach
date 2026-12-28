"""The free exercise set: converter, import and what the app can read."""

import importlib.util
import json
from pathlib import Path
from uuid import uuid4

import pytest
import sqlalchemy as sa

from app.basic_templates import BASIC
from app.db import schema as s
from app.exercise_import import ExerciseFile, ImportRefused, import_exercises
from test_database import auth_test_app, engine, exercise_api, template  # noqa: F401

SCRIPT = Path(__file__).resolve().parents[1] / 'scripts' / 'convert_open_exercises.py'
_spec = importlib.util.spec_from_file_location('convert_open_exercises', SCRIPT)
converter = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(converter)


def source(name='Leg Press', **changes):
    """One exercise as the dataset writes it."""
    return {'id': name.lower().replace(' ', '-'), 'name': name, 'aliases': [], 'category': 'strength',
            'mechanic': 'compound', 'laterality': 'bilateral', 'equipment': ['machine'],
            'muscles': {'primary': ['quads'], 'secondary': ['lower-back']}, 'metrics': ['weight', 'reps'],
            'regions': ['legs'], 'steps': ['Sit down.', 'Push.'], 'tips': [], **changes}


@pytest.mark.parametrize('item,part,kind,gear', [
    (source(), 'Legs', 'Machine', ['Leg Press Machine']),
    (source('Neck Rotation', regions=['neck'], equipment=[], metrics=['duration']), 'Neck', 'Duration', []),
    (source('Dumbbell Bench Press', regions=['chest', 'arms'], equipment=['dumbbell', 'bench']),
     'Chest', 'Dumbbell', ['Bench', 'Dumbbell']),
    (source('Running', category='cardio', equipment=[], metrics=['distance', 'duration']), 'Cardio', 'Duration', []),
    (source('Burpee', category='cardio', equipment=[], metrics=['reps']), 'Cardio', 'Bodyweight', []),
    (source('Pull-Up', regions=['back'], equipment=['pull-up-bar'], metrics=['reps']),
     'Back', 'Bodyweight', ['Pull-Up Bar']),
    (source('Assisted Pull-Up', regions=['back']), 'Back', 'Machine', ['Assisted Pull-Up and Dip Machine']),
    (source('Slam', regions=['core'], equipment=['medicine-ball']), 'Core', 'Reps Only', ['Medicine Ball']),
    (source('Ball Plank', regions=['core'], equipment=['stability-ball'], metrics=['duration']),
     'Core', 'Duration', ['Stability Ball']),
    (source('Plate Halo', regions=['shoulders'], equipment=['weight-plate'], metrics=['duration']),
     'Shoulders', 'Reps Only', ['Weight Plate']),
])
def test_converter_uses_our_words(item, part, kind, gear):
    """Body part, type and the full equipment list come out in our own names."""
    ours = converter.convert(item)
    assert (ours['body_part'], ours['type'], ours['equipment']) == (part, kind, gear)
    assert ours['kind'] == ('duration' if kind == 'Duration' else 'reps')
    assert ours['helper_muscles'] == ['Lower back']
    assert ours['picture']['small'] == f'open-exercises/small/{item["id"]}.webp'
    ExerciseFile(vendor='open-exercises', exercises=[ours])


def test_converter_stops_instead_of_guessing():
    """A new machine or thing needs a person to name it."""
    with pytest.raises(ValueError, match='Which machine'):
        converter.convert(source('Mystery Move'))
    with pytest.raises(ValueError, match='No type for'):
        converter.convert(source(equipment=['trampoline']))


def ours(vendor, *names, **changes):
    """A small file in our own format."""
    return ExerciseFile(vendor=vendor, exercises=[{
        'id': name.lower().replace(' ', '-'), 'name': name, 'body_part': 'Neck', 'type': 'Kettlebell', 'kind': 'reps',
        'equipment': ['Kettlebell', 'Bench'], 'muscles': ['Neck'], 'steps': ['Lie down.'],
        'picture': {'small': 'a/small/x.webp', 'moving': 'a/moving/x.webp'}, **changes} for name in names])


def vendor_name():
    """A vendor no other test uses."""
    return 'v' + uuid4().hex[:12]


def test_import_twice_keeps_our_ids_and_makes_no_doubles(engine):  # noqa: F811
    """A second import refreshes names and details. Templates keep pointing at the same exercise."""
    vendor = vendor_name()
    with engine.begin() as c:
        first = import_exercises(c, ours(vendor, 'Neck Curl', 'Neck Press'))
        assert (first['added'], first['refreshed']) == (2, 0)
        query = sa.select(s.provider_exercises.c.provider_exercise_id, s.exercises.c.id, s.exercises.c.name).join(
            s.exercises).where(s.provider_exercises.c.provider_name == vendor)
        before = {row[0]: row[1] for row in c.execute(query)}
        plan = template(c, exercise_id=before['neck-curl'])[0]
        again = import_exercises(c, ours(vendor, 'Neck Curl', kind='duration', name='Lying Neck Curl', id='neck-curl',
                                         equipment=['Bench']))
        assert (again['added'], again['refreshed'], again['no longer in the file, left as they are']) == (0, 1, 1)
        assert again['counted differently now, but in a template, so the old way is kept'] == ['Lying Neck Curl'] and again['new equipment'] == []
        after = {row[0]: (row[1], row[2]) for row in c.execute(query)}
        assert after == {'neck-curl': (before['neck-curl'], 'Lying Neck Curl'),
                         'neck-press': (before['neck-press'], 'Neck Press')}
        assert c.execute(sa.select(s.exercises.c.measurement_kind).where(
            s.exercises.c.id == before['neck-curl'])).scalar_one() == 'reps'
        assert c.execute(sa.select(s.template_exercises.c.exercise_id).where(
            s.template_exercises.c.template_id == plan)).scalar_one() == before['neck-curl']
        assert c.execute(sa.select(s.equipment.c.name).join(s.exercise_equipment).where(
            s.exercise_equipment.c.exercise_id == before['neck-curl'])).scalars().all() == ['Bench']


def test_import_changes_how_an_unused_exercise_is_counted(engine):  # noqa: F811
    """Running was time and distance. Now it is time only. A deleted template does not stop that."""
    vendor = vendor_name()
    with engine.begin() as c:
        import_exercises(c, ours(vendor, 'Neck Run', kind='duration_distance'))
        old = template(c, exercise_id=c.execute(sa.select(s.provider_exercises.c.exercise_id).where(
            s.provider_exercises.c.provider_name == vendor)).scalar_one())[0]
        c.execute(s.workout_templates.update().where(s.workout_templates.c.id == old).values(
            archived_at=sa.func.clock_timestamp(), updated_at=sa.func.clock_timestamp()))
        again = import_exercises(c, ours(vendor, 'Neck Run', kind='duration', type='Duration'))
        assert again['counted differently now, but in a template, so the old way is kept'] == []
        assert c.execute(sa.select(s.exercises.c.measurement_kind).join(s.provider_exercises).where(
            s.provider_exercises.c.provider_name == vendor)).scalar_one() == 'duration'


def test_everyone_gets_the_basic_templates_once(engine, exercise_api):  # noqa: F811
    """The import adds them, a second import adds no doubles, and nobody can change them."""
    browser, other, headers, _ = exercise_api
    timed = {'kind': 'duration', 'type': 'Duration'}
    names = {name for chosen in BASIC.values() for name in chosen}
    vendor, path = vendor_name(), '/api/v1/workout-templates'
    with engine.begin() as c:
        first = import_exercises(c, ours(vendor, *sorted(names - {'Plank', 'Push-Up'})))
        # Two of them need exercises this library doesn't have yet.
        assert first['basic templates added'] == ['Upper Body']
        more = [ours(vendor, 'Push-Up').exercises[0], ours(vendor, 'Plank', **timed).exercises[0]]
        assert import_exercises(c, ExerciseFile(vendor=vendor, exercises=more))['basic templates added'] == [
            'Full Body', 'At Home, No Equipment']
        assert import_exercises(c, ExerciseFile(vendor=vendor, exercises=more))['basic templates added'] == []
    for person in (browser, other):
        shared = {item['name']: item for item in person.get(path).json()['items'] if item['template_type'] == 'sample'}
        assert {name: item['exercise_count'] for name, item in shared.items() if name in BASIC} == dict.fromkeys(BASIC, 5)
    home = shared['At Home, No Equipment']
    detail = browser.get(f"{path}/{home['id']}").json()
    assert [entry['name'] for entry in detail['exercises']] == list(BASIC['At Home, No Equipment'])
    assert [entry['target_reps'] for entry in detail['exercises'][0]['sets']] == [10, 10, 10]
    assert detail['exercises'][-1]['sets'][0]['target_duration_seconds'] == 30
    plan = {'name': 'Mine', 'exercises': [{'exercise_id': detail['exercises'][0]['exercise_id'], 'position': 1,
                                           'sets': [{'set_number': 1, 'target_reps': 5}]}]}
    assert browser.put(f"{path}/{home['id']}", headers=headers, json={**plan, 'expected_version': 1}).status_code == 404
    assert browser.delete(f"{path}/{home['id']}", headers=headers).status_code == 404
    started = browser.post('/api/v1/workout-sessions', headers=headers, json={'template_id': home['id']})
    assert started.status_code == 201, started.text
    assert len(browser.get('/api/v1/workout-sessions/active').json()['exercises']) == 5


def test_import_never_falls_back_to_other(engine):  # noqa: F811
    """An unknown group stops the import and nothing is saved."""
    vendor = vendor_name()
    with engine.begin() as c:
        count = sa.select(sa.func.count()).select_from(s.exercises)
        before = c.execute(count).scalar_one()
        with pytest.raises(ImportRefused, match='body part Toes, type Trampoline'):
            import_exercises(c, ours(vendor, 'Toe Curl', body_part='Toes', type='Trampoline'))
        with pytest.raises(ImportRefused, match='twice'):
            import_exercises(c, ours(vendor, 'Neck Curl', 'Neck Curl'))
        assert c.execute(count).scalar_one() == before


def test_import_command_saves_only_when_told(engine, tmp_path, monkeypatch, capsys):  # noqa: F811
    """The first run is a test. A wrong file prints no private settings."""
    from app import exercise_import

    vendor = vendor_name()
    path = tmp_path / 'set.json'
    path.write_text(ours(vendor, 'Neck Curl').model_dump_json(), encoding='utf-8')
    count = sa.select(sa.func.count()).select_from(s.provider_exercises).where(
        s.provider_exercises.c.provider_name == vendor)
    for arguments, code, saved in (([], 0, 0), (['--save'], 0, 1)):
        monkeypatch.setattr('sys.argv', ['import', str(path), *arguments])
        assert exercise_import.main() == code
        with engine.connect() as c:
            assert c.execute(count).scalar_one() == saved
    path.write_text('{"vendor": "x"}', encoding='utf-8')
    assert exercise_import.main() == 1
    printed = capsys.readouterr().out
    assert 'nothing was saved' in printed and 'Nothing saved (ValidationError)' in printed
    assert engine.url.password not in printed


def test_api_shows_pictures_steps_and_equipment(engine, exercise_api, monkeypatch):  # noqa: F811
    """List, search, detail, template and workout all carry the picture from our own address."""
    browser, other, headers, _ = exercise_api
    vendor, tag = vendor_name(), 'Zq' + uuid4().hex[:8]
    with engine.begin() as c:
        import_exercises(c, ours(vendor, f'{tag} Barbell Back Squat', other_names=[f'{tag} Knee Bend']))
    path = '/api/v1/exercises'
    for text in (f'{tag} barbell squat', f'{tag} knee', f'squat, {tag}'):
        found = browser.get(path, params={'q': text}).json()['items']
        assert [item['picture'] for item in found] == ['/pictures/a/small/x.webp'], text
    # Only names are searched, not the marks around them in the database.
    for text in (f'{tag} plank', f'{tag} "', f'{tag} []'):
        assert browser.get(path, params={'q': text}).json()['items'] == [], text
    assert browser.get(path, params={'q': ','}).json()['items'] == []
    exercise_id = found[0]['id']

    logged = []
    monkeypatch.setattr('simple_telemetry.requests.log_http_request', lambda *values, **named: logged.append((values, named)))
    detail = browser.get(f'{path}/{exercise_id}')
    assert len(logged) == 1 and '/api/v1/exercises/{exercise_id}' in str(logged[0]) and exercise_id not in str(logged[0])
    assert detail.status_code == 200 and detail.headers['cache-control'] == 'no-store'
    assert detail.json() == {
        'id': exercise_id, 'name': f'{tag} Barbell Back Squat', 'type': 'Kettlebell', 'body_part': 'Neck',
        'measurement_kind': 'reps', 'source_type': 'provider', 'picture': '/pictures/a/small/x.webp',
        'moving_picture': '/pictures/a/moving/x.webp', 'steps': ['Lie down.'], 'muscles': ['Neck'],
        'helper_muscles': [], 'equipment': ['Bench', 'Kettlebell'], 'credit': None}

    plan = browser.post('/api/v1/workout-templates', headers=headers, json={
        'name': 'Pictures', 'exercises': [{'exercise_id': exercise_id, 'position': 1, 'sets': [
            {'set_number': 1, 'target_reps': 8, 'rest_seconds': 60}]}]})
    assert plan.status_code == 201, plan.text
    template_id = plan.json()['id']
    assert browser.get(f'/api/v1/workout-templates/{template_id}').json()['exercises'][0]['picture'] == '/pictures/a/small/x.webp'
    assert browser.post('/api/v1/workout-sessions', headers=headers, json={'template_id': template_id}).status_code == 201
    active = browser.get('/api/v1/workout-sessions/active').json()
    assert active['exercises'][0]['picture'] == '/pictures/a/small/x.webp'
    home = f"/api/v1/workout-sessions/{active['id']}"
    done = browser.post(f"{home}/sets/{active['exercises'][0]['sets'][0]['id']}/complete", headers=headers, json={'actual_reps': 8})
    assert done.status_code == 200, done.text
    assert browser.post(f'{home}/finish', headers=headers, json={'update_template': False}).status_code == 200
    past = browser.get(f"/api/v1/workout-history/{active['id']}").json()
    assert past['exercises'][0]['picture'] == '/pictures/a/small/x.webp'


def test_exercise_detail_is_private_and_strict(engine, exercise_api):  # noqa: F811
    """Only the maker can open a custom exercise."""
    browser, other, headers, _ = exercise_api
    path = '/api/v1/exercises'
    made = browser.post(path, headers=headers, json={'name': 'Mine', 'category_id': 9, 'body_part_id': 12}).json()
    mine = browser.get(f'{path}/{made["id"]}').json()
    assert (mine['name'], mine['type'], mine['body_part'], mine['picture'], mine['steps'], mine['credit']) == (
        'Mine', 'Kettlebell', 'Neck', None, [], None)
    assert other.get(f'{path}/{made["id"]}').status_code == 404
    assert browser.get(f'{path}/{uuid4()}').status_code == 404
    assert browser.get(f'{path}/not-an-id').status_code == 422
    assert browser.get(f'{path}/{made["id"]}?x=1').status_code == 422
    with engine.begin() as c:
        c.execute(s.exercises.update().where(s.exercises.c.id == made['id']).values(is_active=False))
    assert browser.get(f'{path}/{made["id"]}').status_code == 404
    browser.cookies.clear()
    assert browser.get(f'{path}/{made["id"]}').status_code == 401


def test_the_free_set_has_a_credit_line():
    """The license asks for the author and both links."""
    from app.db.exercises import CREDITS

    credit = CREDITS[converter.VENDOR]
    assert credit['author'] and credit['url'].startswith('https://') and credit['license_url'].startswith('https://')
    assert json.dumps(CREDITS)


def test_a_stopped_download_continues(tmp_path, monkeypatch):
    """Pictures we already have are not downloaded twice, unless we ask for new ones."""
    asked = []

    def download(path):
        asked.append(path)
        raise ConnectionError

    monkeypatch.setattr(converter, 'download', download)
    (tmp_path / 'small').mkdir()
    (tmp_path / 'small' / 'plank.webp').write_bytes(b'saved')
    converter.save_picture(tmp_path, False, 'plank')
    assert asked == []


def test_a_broken_answer_is_tried_again(monkeypatch):
    """A cut-off download gets another try."""
    tries = []

    class Answer:
        def __enter__(self):
            return self

        def __exit__(self, *_):
            return False

        def read(self):
            tries.append(1)
            if len(tries) < 3:
                raise converter.http.client.IncompleteRead(b'')
            return b'done'

    monkeypatch.setattr(converter.urllib.request, 'urlopen', lambda *_, **__: Answer())
    monkeypatch.setattr(converter.time, 'sleep', lambda _: None)
    assert converter.download('data/en.json') == b'done'
