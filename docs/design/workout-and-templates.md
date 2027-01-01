# How templates and workouts work

A template is a plan you copy. A workout is what you did.

```mermaid
flowchart TD
    T["Template: Push Day"] -- "Start = copy" --> W["Workout: today"]
    W --> E["Bench Press"]
    E --> S1["Set 1: 185 lb x 8"]
    E --> S2["Set 2: 185 lb x 7"]
```

| You do this | What happens |
|---|---|
| Start from a template | Its exercises and sets are copied into today's workout |
| Change the template | Past workouts stay the same |
| Copy a basic template | You get your own to change. The basic one stays the same |
| Delete the template | It is hidden. Past workouts stay and keep their link |
| Look up "last time" | Found by you + the exercise, not by the template |

## How saving works

```mermaid
flowchart LR
    A[You tap Save] --> B[App checks it is yours and valid]
    B --> C[Database saves it]
```

- You only wait for your own saves, never for other people.
- Each set holds its target and what you did. There is no second copy.
- Finish saves the workout and, if you ask, the template together. If the template can't be updated, the workout is still saved.
- Discard deletes your own active workout.

## Which workout is next?

The one after the last workout you **finished**, in your own order. Days of the week don't matter.

| Day | What happens | Next workout |
|---|---|---|
| Monday | Finish workout 1 | Workout 2 |
| Tuesday, Wednesday | No workout | Still workout 2 |
| Thursday | It shows 2, but you finish 3 | Workout 4 |
| Friday | Open the app | Workout 4 |

- After the last one, it starts again from the first. Nothing is ever marked as missed.
- These don't change it: basic templates, a workout without a template, "Do it again", and a workout you stop.
- It is worked out from your history. Nothing extra is saved.

Approved by the owner on 2027-01-01.

Known limit, found in review: if you delete the last one you finished and then change the order, the card can skip ahead or start from the top. Finishing any of yours puts it right.

## Not doing everything today?

```mermaid
flowchart LR
    A[Today: upper + lower] --> B[Do upper]
    B --> C[Remove lower]
    C --> D[Workout completed]
```

Remove any exercise or set you haven't done, then finish. History shows only what you did, and never "Skipped".

Approved by the owner on 2026-12-26. For exercises and pictures, see [how the exercise library works](exercise-library.md).
