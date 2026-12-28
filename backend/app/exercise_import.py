"""Load exercises written in our own format. It knows no vendor.

A converter turns a vendor's files into this format. See docs/design/exercise-library.md.
"""

import argparse
import json
import sys
from pathlib import Path
from typing import Literal

import sqlalchemy as sa
from pydantic import BaseModel, ConfigDict, Field

from app.basic_templates import add_basic_templates
from app.db.schema import (body_parts, equipment, exercise_categories, exercise_equipment,
                           exercises, provider_exercises, template_exercises, workout_templates)


class Picture(BaseModel):
    """Files inside the pictures folder, such as open-exercises/small/plank.webp."""

    model_config = ConfigDict(extra='forbid')
    small: str = Field(pattern=r'^[a-z0-9-]+(/[a-z0-9-]+)*\.[a-z0-9]+$')
    moving: str = Field(pattern=r'^[a-z0-9-]+(/[a-z0-9-]+)*\.[a-z0-9]+$')


class ImportedExercise(BaseModel):
    """One exercise in our own words."""

    model_config = ConfigDict(extra='forbid', str_strip_whitespace=True)
    id: str = Field(min_length=1, max_length=200, description="The vendor's own ID")
    name: str = Field(min_length=1, max_length=200)
    other_names: list[str] = []
    body_part: str
    type: str
    kind: Literal['reps', 'duration', 'duration_distance']
    equipment: list[str] = []
    muscles: list[str] = []
    helper_muscles: list[str] = []
    steps: list[str] = []
    picture: Picture | None = None
    labels: dict = {}


class ExerciseFile(BaseModel):
    """Everything from one vendor."""

    model_config = ConfigDict(extra='forbid')
    vendor: str = Field(pattern=r'^[a-z][a-z0-9_-]{0,49}$')
    exercises: list[ImportedExercise] = Field(min_length=1)


class ImportRefused(ValueError):
    """The file can't be saved as it is."""


def import_exercises(connection, file: ExerciseFile):
    """Add new exercises and refresh known ones, all or nothing in the caller's transaction."""
    if len({item.id for item in file.exercises}) != len(file.exercises):
        raise ImportRefused('The same vendor ID is in the file twice.')
    connection.execute(sa.text('SELECT pg_advisory_xact_lock(829148)'))
    parts = dict(connection.execute(sa.select(body_parts.c.name, body_parts.c.id)).all())
    types = dict(connection.execute(sa.select(exercise_categories.c.name, exercise_categories.c.id)).all())
    # Never fall back to "Other". A person decides where a new group belongs.
    unknown = sorted({f'body part {item.body_part}' for item in file.exercises if item.body_part not in parts}
                     | {f'type {item.type}' for item in file.exercises if item.type not in types})
    if unknown:
        raise ImportRefused('Not in our lists: ' + ', '.join(unknown))

    gear = dict(connection.execute(sa.select(equipment.c.name, equipment.c.id)).all())
    new_gear = sorted({name for item in file.exercises for name in item.equipment} - set(gear))
    for name in new_gear:
        gear[name] = connection.execute(equipment.insert().values(name=name).returning(equipment.c.id)).scalar_one()

    known = {row.provider_exercise_id: row for row in connection.execute(sa.select(
        provider_exercises.c.provider_exercise_id, exercises.c.id, exercises.c.measurement_kind,
    ).join(exercises).where(provider_exercises.c.provider_name == file.vendor))}
    in_templates = set(connection.execute(sa.select(template_exercises.c.exercise_id).distinct().join(
        workout_templates).where(workout_templates.c.archived_at.is_(None))).scalars())
    kept_kind = []
    for item in file.exercises:
        values = {'name': item.name, 'category_id': types[item.type], 'body_part_id': parts[item.body_part]}
        details = {
            'provider_equipment': None, 'instructions': item.steps, 'target_muscles': item.muscles,
            'secondary_muscles': item.helper_muscles,
            'media_references': [item.picture.model_dump()] if item.picture else [],
            'raw_payload': {'other_names': item.other_names, **item.labels},
            'last_synced_at': sa.func.clock_timestamp(),
        }
        old = known.get(item.id)
        if old:
            identifier = old.id
            # A template that already holds reps or times for it would no longer fit.
            if old.measurement_kind != item.kind and identifier in in_templates:
                kept_kind.append(item.name)
            else:
                values['measurement_kind'] = item.kind
            connection.execute(exercises.update().where(exercises.c.id == identifier).values(values))
            connection.execute(provider_exercises.update().where(
                provider_exercises.c.exercise_id == identifier).values(details))
            connection.execute(exercise_equipment.delete().where(exercise_equipment.c.exercise_id == identifier))
        else:
            identifier = connection.execute(exercises.insert().values(
                **values, source_type='provider', measurement_kind=item.kind).returning(exercises.c.id)).scalar_one()
            connection.execute(provider_exercises.insert().values(
                exercise_id=identifier, provider_name=file.vendor, provider_exercise_id=item.id, **details))
        if item.equipment:
            connection.execute(exercise_equipment.insert(), [
                {'exercise_id': identifier, 'equipment_id': gear[name]} for name in sorted(set(item.equipment))])
    incoming = {item.id for item in file.exercises}
    return {
        'added': len(incoming - set(known)), 'refreshed': len(incoming & set(known)),
        'no longer in the file, left as they are': len(set(known) - incoming),
        'counted differently now, but in a template, so the old way is kept': kept_kind,
        'new equipment': new_gear, 'basic templates added': add_basic_templates(connection),
    }


def main():
    """Try the import and undo it. Save only with --save."""
    from app.db.config import database_engine, database_url

    parser = argparse.ArgumentParser(description='Load exercises from a file in our own format.')
    parser.add_argument('file', type=Path)
    parser.add_argument('--save', action='store_true', help='Keep the changes. Without it, nothing is saved.')
    args = parser.parse_args()
    try:
        file = ExerciseFile.model_validate_json(args.file.read_bytes())
        url = database_url()
        print(f'Database: {url.host}:{url.port or 5432}/{url.database}')
        with database_engine(url).connect() as connection:
            result = import_exercises(connection, file)
            if args.save:
                connection.commit()
    except ImportRefused as problem:
        print(f'Nothing saved. {problem}')
        return 1
    except Exception as problem:
        # The message could hold a connection string.
        print(f'Nothing saved ({type(problem).__name__}). Check the file, the database address and its version.')
        return 1
    print(json.dumps(result, indent=2, ensure_ascii=False))
    print('Saved.' if args.save else 'This was a test, nothing was saved. Add --save to keep it.')
    return 0


if __name__ == '__main__':
    sys.exit(main())
