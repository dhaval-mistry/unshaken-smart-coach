"""Download the Open Exercises Dataset in our own format. The only file that knows this vendor.

Source: https://github.com/laurentwu/open-exercises-dataset (CC BY 4.0).
`scripts/setup.ps1` runs it. By hand: docs/setup/README.md
"""

import argparse
import http.client
import io
import json
import re
import sys
import time
import urllib.request
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from functools import partial
from pathlib import Path

VENDOR = 'open-exercises'
SITE = 'https://laurentwu.github.io/open-exercises-dataset'
# We have no way to log these yet.
LEFT_OUT = (['weight', 'distance'], ['weight', 'duration'])
# We log running and other cardio in seconds only.
KINDS = {('weight', 'reps'): 'reps', ('reps',): 'reps', ('duration',): 'duration',
         ('distance', 'duration'): 'duration'}
# The dataset times these, but you move in circles or repeats, so we count reps.
COUNT_REPS = {'band-shoulder-pass-through', 'kettlebell-halo', 'plate-halo'}
# The first match gives the exercise its type.
TYPES = (('kettlebell', 'Kettlebell'), ('resistance-band', 'Resistance Band'), ('barbell', 'Barbell'),
         ('ez-bar', 'Barbell'), ('trap-bar', 'Barbell'), ('dumbbell', 'Dumbbell'), ('cable-machine', 'Cable'),
         ('smith-machine', 'Machine'), ('machine', 'Machine'))
SMALL = {'ab-wheel', 'battle-rope', 'bosu-ball', 'foam-roller', 'jump-rope', 'medicine-ball', 'sandbag', 'sledgehammer',
         'stability-ball', 'suspension-trainer', 'tire', 'weight-plate'}
LABELS = (('tips', 'tips'), ('goal', 'category'), ('movement', 'pattern'), ('joints', 'mechanic'),
          ('sides', 'laterality'))
# Something to stand, sit or hang on. The body is the weight.
SUPPORTS = {'adjustable-bench', 'bench', 'box', 'dip-station', 'gymnastic-rings', 'hyperextension-bench',
            'preacher-bench', 'pull-up-bar'}
NAMES = {'ez-bar': 'EZ Bar', 'bosu-ball': 'BOSU Ball', 'ab-wheel': 'Ab Wheel', 'pull-up-bar': 'Pull-Up Bar',
         'ski-erg': 'Ski Erg'}
# The dataset only says "machine". The exercise name tells which one; the first match wins.
MACHINES = (
    ('assisted', 'Assisted Pull-Up and Dip Machine'), ('belt squat', 'Belt Squat Machine'),
    ('hack squat', 'Hack Squat Machine'), ('pendulum squat', 'Pendulum Squat Machine'),
    ('leg press', 'Leg Press Machine'), ('single-leg press', 'Leg Press Machine'),
    ('leg curl', 'Leg Curl Machine'), ('leg extension', 'Leg Extension Machine'),
    ('calf', 'Calf Raise Machine'), ('hip abduction', 'Hip Abduction Machine'),
    ('hip adduction', 'Hip Adduction Machine'), ('hip thrust', 'Hip Thrust Machine'),
    ('glute kickback', 'Glute Kickback Machine'), ('reverse hyperextension', 'Reverse Hyperextension Machine'),
    ('good morning', 'Good Morning Machine'), ('deadlift', 'Deadlift Machine'),
    ('back extension', 'Back Extension Machine'), ('torso rotation', 'Torso Rotation Machine'),
    ('crunch', 'Ab Crunch Machine'), ('chest press', 'Chest Press Machine'), ('pec deck', 'Pec Deck Machine'),
    ('shoulder press', 'Shoulder Press Machine'), ('lateral raise', 'Lateral Raise Machine'),
    ('lat pulldown', 'Lat Pulldown Machine'), ('pullover', 'Pullover Machine'), ('t-bar row', 'T-Bar Row Machine'),
    ('high row', 'High Row Machine'), ('row', 'Seated Row Machine'), ('shrug', 'Shrug Machine'),
    ('triceps dip', 'Triceps Dip Machine'), ('triceps extension', 'Triceps Extension Machine'),
    ('curl', 'Biceps Curl Machine'), ('grip', 'Grip Machine'),
)


def gear_name(gear, exercise_name):
    """Give each thing a name a person would tick in a list."""
    if gear == 'machine':
        for words, machine in MACHINES:
            if words in exercise_name.lower():
                return machine
        raise ValueError(f'Which machine is used for "{exercise_name}"? Add it to MACHINES.')
    return NAMES.get(gear) or gear.replace('-', ' ').title()


def kind_of(item):
    """Is it counted in reps or in seconds?"""
    return 'reps' if item['id'] in COUNT_REPS else KINDS[tuple(item['metrics'])]


def type_of(item):
    """Choose one type for browsing. The full list of equipment is kept beside it."""
    if kind_of(item) == 'duration':
        return 'Duration'
    gear = set(item['equipment'])
    for name, kind in TYPES:
        if name in gear:
            return kind
    if gear & SMALL:
        return 'Reps Only'
    if gear - SUPPORTS:
        raise ValueError(f'No type for "{item["name"]}": {", ".join(sorted(gear - SUPPORTS))}')
    return 'Bodyweight'


def words(label):
    """front-delts becomes Front delts."""
    return label.replace('-', ' ').capitalize()


def convert(item):
    """One exercise in our own format."""
    muscles = item['muscles']
    return {
        'id': item['id'], 'name': item['name'], 'other_names': item['aliases'],
        'body_part': 'Cardio' if item['category'] == 'cardio' else item['regions'][0].title(),
        'type': type_of(item), 'kind': kind_of(item),
        'equipment': sorted({gear_name(gear, item['name']) for gear in item['equipment']}),
        'muscles': [words(name) for name in muscles['primary']],
        'helper_muscles': [words(name) for name in muscles['secondary']],
        'steps': item['steps'],
        'picture': {size: f'{VENDOR}/{size}/{item["id"]}.webp' for size in ('small', 'moving')},
        # Kept for the AI coach.
        'labels': {ours: item[theirs] for ours, theirs in LABELS if item.get(theirs)},
    }


def download(path):
    """Read one file from the dataset's website, with a few tries."""
    for pause in (1, 3, None):
        try:
            with urllib.request.urlopen(f'{SITE}/{path}', timeout=30) as answer:
                return answer.read()
        except (OSError, http.client.HTTPException):
            if pause is None:
                raise
            time.sleep(pause)


def save_picture(folder, refresh, name):
    """Save one moving picture, and its first frame as a small still one."""
    small, moving = (folder / size / f'{name}.webp' for size in ('small', 'moving'))
    # The still one is saved last, so a stopped download continues here.
    if small.exists() and not refresh:
        return
    from PIL import Image

    data = download(f'media/{name}.webp')
    with Image.open(io.BytesIO(data), formats=['WEBP']) as picture:
        still = picture.convert('RGB')
    still.thumbnail((384, 384))
    moving.write_bytes(data)
    unfinished = small.with_suffix('.part')
    still.save(unfinished, 'WEBP', quality=80)
    unfinished.replace(small)


def save_pictures(names, folder, refresh=False):
    """Fetch eight at a time, because there are more than a thousand."""
    for size in ('small', 'moving'):
        (folder / size).mkdir(parents=True, exist_ok=True)
    with ThreadPoolExecutor(8) as pool:
        for number, _ in enumerate(pool.map(partial(save_picture, folder, refresh), names), 1):
            if number % 200 == 0 or number == len(names):
                print(f'  {number} of {len(names)} pictures', flush=True)


def main():
    """Write the exercise file, and the pictures beside it."""
    parser = argparse.ArgumentParser(description='Download the Open Exercises Dataset in our own format.')
    parser.add_argument('folder', type=Path, help='Our pictures folder, outside the project')
    parser.add_argument('--no-pictures', action='store_true', help='Only the names, steps and equipment')
    parser.add_argument('--refresh', action='store_true', help='Download again the pictures you already have')
    args = parser.parse_args()
    items = json.loads(download('data/en.json'))['exercises']
    # The names become file names.
    if not all(re.fullmatch('[a-z0-9-]+', item['id']) for item in items):
        raise ValueError('The dataset has an ID we do not expect.')
    done = [convert(item) for item in items if item['metrics'] not in LEFT_OUT]
    if not args.no_pictures:
        save_pictures([item['id'] for item in done], args.folder / VENDOR, args.refresh)
    args.folder.mkdir(parents=True, exist_ok=True)
    target = args.folder / f'{VENDOR}.json'
    target.write_text(json.dumps({'vendor': VENDOR, 'exercises': done}, ensure_ascii=False, indent=1), encoding='utf-8')
    print(f'{len(done)} exercises written to {target}, {len(items) - len(done)} left out.')
    for title, counts in (('Body parts', Counter(item['body_part'] for item in done)),
                          ('Types', Counter(item['type'] for item in done)),
                          ('Equipment', Counter(name for item in done for name in item['equipment']))):
        print(f'\n{title}\n' + '\n'.join(f'  {name}: {number}' for name, number in counts.most_common()))
    return 0


if __name__ == '__main__':
    sys.exit(main())
