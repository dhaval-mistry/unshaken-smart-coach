# How the exercise library works

We keep our own copy of 1,142 free exercises: name, steps, pictures and what each one needs.

```mermaid
flowchart LR
    V1[Open Exercises Dataset] --> C1[Converter] --> F[Our own format]
    V2[Another vendor later] -.-> C2[New converter] -.-> F
    F --> I[Import] --> D[(Database)] --> A[Our API] --> S[Screens]
    C1 --> P[Pictures folder] --> W[Caddy] --> S
```

Only the converter knows the vendor. For a new vendor, write one new converter and add its credit line. The database, API and screens stay the same.

## What is stored

```mermaid
erDiagram
    body_parts ||--o{ exercises : "Chest, Legs, Neck"
    exercise_categories ||--o{ exercises : "Barbell, Cable, Machine"
    exercises ||--o| provider_exercises : "steps, muscles, picture"
    exercises ||--o{ exercise_equipment : needs
    equipment ||--o{ exercise_equipment : "Barbell, Bench, Leg Press Machine"
```

| Example | Body part | Type | Needs |
|---|---|---|---|
| Barbell Bench Press | Chest | Barbell | Barbell, Bench |
| Leg Press | Legs | Machine | Leg Press Machine |
| Running | Cardio | Duration | Nothing |
| Ab Wheel Rollout | Core | Reps Only | Ab Wheel |

- Every exercise has our own ID. Templates and workouts use that ID, never the vendor's.
- An exercise fits you only if you have **everything** it needs. The AI coach will use this later. The app will do this check itself, not the AI. "My equipment" is not built yet.
- The list is as good as the dataset. For example, Barbell Back Squat lists a barbell but no rack. We must fix this before the AI coach uses it.
- The dataset only says "machine". The converter names the real one from the exercise name.

## What you log

```mermaid
flowchart LR
    T{Type} -- Duration --> A[Seconds]
    T -- "Any other type" --> B["Reps, and weight if you like"]
```

Types: Barbell, Dumbbell, Kettlebell, Cable, Machine, Bodyweight, Resistance Band, Duration, Reps Only, Other.

Body parts: Arms, Back, Cardio, Chest, Core, Full Body, Legs, Other, Shoulders, Neck.

Older choices (Assisted Bodyweight, Cardio type, Small Equipment, None, Olympic) are hidden, not deleted. An exercise that already uses one keeps it.

## Basic templates

Everyone sees three: **Full Body**, **Upper Body** and **At Home, No Equipment**. The import adds them. You can start one or copy it, but not change it. They have no weights.

## Rules the owner approved

- Nothing goes under "Other" by itself. If the import finds an unknown body part or type, it stops and says which one.
- Neck exercises go under Neck.
- Small things such as sandbags, balls and rollers go under Reps Only or Duration, checked one by one.
- **A bench never counts** when the AI coach checks what you have. You can use the floor instead. The bench still shows on "how to do it".
- Importing again updates names, steps and pictures. It never changes templates, workouts or your own exercises.
- How an exercise is counted (reps or time) can change on a new import, but not while a template uses it. The import lists those.
- An exercise missing from a newer file stays. Someone may be using it.
- 15 exercises are left out, because we can't log weight with distance or time yet.

## Pictures

```text
C:\Users\you\.unshaken\exercise-pictures\
  open-exercises.json        the exercises, in our own format
  open-exercises\small\      still pictures, for lists
  open-exercises\moving\     moving pictures, for "how to do it"
```

- They are **not in GitHub** (about 155 MB). Each vendor has its own folder.
- The app shows them from our own address, such as `/pictures/open-exercises/small/plank.webp`.
- No picture? The app shows the first letter.
- The pictures are AI-made, so a few have small mistakes.
- The [license](https://creativecommons.org/licenses/by/4.0/) (CC BY 4.0) asks for a credit line. It is on every "how to do it" page.

## Set it up

These commands are for Windows PowerShell. You also need [uv](https://docs.astral.sh/uv/getting-started/installation/).

**1. Download** the [dataset](https://github.com/laurentwu/open-exercises-dataset/releases) and unzip it. You need `data/en.json` and the `media` folder.

**2. Convert.** Run this in the project folder:

```powershell
$pictures = "$env:USERPROFILE\.unshaken\exercise-pictures"
uv run --no-project --with pillow python backend/scripts/convert_open_exercises.py C:\dataset\data\en.json $pictures --media C:\dataset\media
```

**3. Update the database** to `0011_simple_types`. Take a backup first; `0010` can't be undone. See [local setup](../setup/fresh-machine.md#3-start-postgresql-and-migrate). On an older database, also let the app read the new tables:

```sql
GRANT SELECT ON public.equipment, public.exercise_equipment TO usc_runtime;
```

**4. Import,** with the same administrator address you used for step 3. Do it when nobody is using the app. The first run only tests. Add `--save` to keep it:

```powershell
docker compose run --rm --no-deps -v "${pictures}:/pictures:ro" backend python -m app.exercise_import /pictures/open-exercises.json
```

**5. Go back to the app login.** If you put the administrator address in `.env`, change it back to `usc_runtime` now.

**6. Show the pictures.** Put the folder in your private `.env`:

```text
USC_EXERCISE_PICTURES=C:/Users/you/.unshaken/exercise-pictures
```

Then rebuild the app. Add your own `-f` file if you normally use one:

```powershell
docker compose -f compose.yaml -f compose.auth.yaml up -d --build backend caddy
```
