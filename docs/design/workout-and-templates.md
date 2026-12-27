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
| Delete the template | It is hidden. Past workouts stay and keep their link |
| Look up "last time" | Found by you + the exercise, not by the template |

## Coming next

```mermaid
flowchart LR
    A["#79: save checks only what changed"] --> B["#80: remove work you won't do today"]
```

- **[#79](https://github.com/dhaval-mistry/unshaken-smart-coach/issues/79):** keep one link, workout → template. Today each exercise and set also has its own link, which makes saving slow.
- **[#80](https://github.com/dhaval-mistry/unshaken-smart-coach/issues/80):** remove exercises or sets you haven't done, then complete the workout. History never shows "Skipped".

Approved by the owner on 2026-12-26.
