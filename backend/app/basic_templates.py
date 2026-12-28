"""The basic templates everyone sees. The exercise import adds them."""

import sqlalchemy as sa

from app.db.schema import exercises, template_exercises, template_sets, workout_templates

SETS, REPS, SECONDS, REST = 3, 10, 30, 90
BASIC = {
    'Full Body': ('Dumbbell Goblet Squat', 'Dumbbell Bench Press', 'Dumbbell Bent-Over Row',
                  'Dumbbell Shoulder Press', 'Plank'),
    'Upper Body': ('Dumbbell Bench Press', 'Dumbbell Single-Arm Row', 'Dumbbell Shoulder Press', 'Dumbbell Curl',
                   'Dumbbell Lateral Raise'),
    'At Home, No Equipment': ('Bodyweight Squat', 'Push-Up', 'Reverse Lunge', 'Glute Bridge', 'Plank'),
}


def add_basic_templates(connection):
    """Add the ones that are missing. Skip one if the library doesn't have all its exercises."""
    template = workout_templates.c
    known = set(connection.execute(sa.select(template.name).where(template.template_type == 'sample')).scalars())
    wanted = {name for names in BASIC.values() for name in names}
    found = {row.name: row for row in connection.execute(sa.select(
        exercises.c.id, exercises.c.name, exercises.c.measurement_kind).where(
        exercises.c.source_type == 'provider', exercises.c.is_active.is_(True), exercises.c.name.in_(wanted)))}
    added = []
    for title, names in BASIC.items():
        if title in known or any(name not in found for name in names):
            continue
        template_id = connection.execute(workout_templates.insert().values(
            name=title, template_type='sample').returning(template.id)).scalar_one()
        for position, name in enumerate(names, 1):
            entry = connection.execute(template_exercises.insert().values(
                template_id=template_id, exercise_id=found[name].id, position=position,
            ).returning(template_exercises.c.id)).scalar_one()
            target = ({'target_reps': REPS} if found[name].measurement_kind == 'reps'
                      else {'target_duration_seconds': SECONDS})
            connection.execute(template_sets.insert(), [
                {'template_exercise_id': entry, 'set_number': number, 'rest_seconds': REST, **target}
                for number in range(1, SETS + 1)])
        added.append(title)
    return added
