# Exercise API

The app uses our own stored exercises. See [how the exercise library works](../design/exercise-library.md)
and the [shared rules](foundation.md).

```mermaid
flowchart LR
    L[Search or browse] --> D[How to do it] --> P[Last times]
    N[Make your own] --> D
```

## List and search

`GET /api/v1/exercises?q=barbell squat&body_part_id=8&limit=20`

You see the shared exercises and your own, never someone else's. Everything here is optional:

| Field | Meaning |
|---|---|
| `q` | Every word must be in the name, or in another name of the exercise |
| `category_id`, `body_part_id` | Only this type or body part |
| `source_type` | `custom` for your own, `provider` for shared ones |
| `limit`, `cursor` | 1 to 50 for each page, normally 20 |

No match is an empty list, not an error.

## How to do one

`GET /api/v1/exercises/{id}`

```json
{
  "id": "11111111-1111-4111-8111-111111111111",
  "name": "Barbell Bench Press",
  "type": "Barbell",
  "body_part": "Chest",
  "measurement_kind": "reps",
  "source_type": "provider",
  "picture": "/pictures/open-exercises/small/barbell-bench-press.webp",
  "moving_picture": "/pictures/open-exercises/moving/barbell-bench-press.webp",
  "steps": ["Lie on the bench.", "Lower the bar.", "Push it up."],
  "muscles": ["Chest"],
  "helper_muscles": ["Triceps"],
  "equipment": ["Barbell", "Bench"],
  "credit": {"name": "Open Exercises Dataset", "author": "Laurent Wu", "url": "https://github.com/laurentwu/open-exercises-dataset", "license": "CC BY 4.0", "license_url": "https://creativecommons.org/licenses/by/4.0/"}
}
```

- Your own exercise has no picture, steps, equipment or credit yet.
- Lists, templates and the active workout also carry `picture`. It is `null` when there is none.

## Make your own

`POST /api/v1/exercises` answers `201`.

```json
{"name": "Garage Plank", "category_id": 8, "body_part_id": 6}
```

- Take the two IDs from the [lists for forms](foundation.md#lists-for-forms).
- The type decides what you log: **Duration** needs seconds, every other type needs reps.
- Only you can see it. Two exercises may have the same name.
- You can't change or delete it yet.

## Last times

`GET /api/v1/exercises/{id}/performances` gives your done sets, newest first, from all your workouts.

## Old, not used by the app

`GET /api/v1/exercises/search` (with `live=true` it asks ExerciseDB) and `POST /api/v1/provider-exercises`.
They still work. ExerciseDB exercises can't be saved, because its license does not allow it (`409 provider_retention_not_permitted`).
