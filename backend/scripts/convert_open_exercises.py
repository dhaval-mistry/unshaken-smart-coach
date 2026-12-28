"""Turn the Open Exercises Dataset into our own format. The only file that knows this vendor.

Source: https://github.com/laurentwu/open-exercises-dataset (CC BY 4.0).
How to run it: docs/design/exercise-library.md
"""

import argparse
import json
import shutil
import sys
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from functools import partial
from pathlib import Path

VENDOR = 'open-exercises'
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


def save_picture(media, folder, name):
    """Copy one moving picture and save its first frame as a small still one."""
    from PIL import Image

    shutil.copyfile(media / f'{name}.webp', folder / 'moving' / f'{name}.webp')
    with Image.open(media / f'{name}.webp') as picture:
        still = picture.convert('RGB')
        still.thumbnail((384, 384))
        still.save(folder / 'small' / f'{name}.webp', 'WEBP', quality=80)


def save_pictures(names, media, folder):
    """Work on four pictures at a time, because there are more than a thousand."""
    for size in ('small', 'moving'):
        (folder / size).mkdir(parents=True, exist_ok=True)
    with ProcessPoolExecutor(4) as pool:
        list(pool.map(partial(save_picture, media, folder), names, chunksize=20))


def main():
    """Write the exercise file, and the pictures when their folder is given."""
    parser = argparse.ArgumentParser(description='Convert the Open Exercises Dataset to our own format.')
    parser.add_argument('listing', type=Path, help='The en.json file of the dataset')
    parser.add_argument('folder', type=Path, help='Our pictures folder, outside the project')
    parser.add_argument('--media', type=Path, help='The media folder of the dataset')
    args = parser.parse_args()
    items = json.loads(args.listing.read_text(encoding='utf-8'))['exercises']
    done = [convert(item) for item in items if item['metrics'] not in LEFT_OUT]
    if args.media:
        save_pictures([item['id'] for item in done], args.media, args.folder / VENDOR)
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
