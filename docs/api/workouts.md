# Workout API

Plan a template, do the workout, look back at it. See [how templates and workouts work](../design/workout-and-templates.md)
and the [shared rules](foundation.md).

## Templates

| Action | Call | Success |
|---|---|---|
| List yours and the basic ones | `GET /api/v1/workout-templates?limit=20` | `200` |
| Open one, with its exercises and sets | `GET /api/v1/workout-templates/{id}` | `200` |
| Add | `POST /api/v1/workout-templates` | `201` |
| Change | `PUT /api/v1/workout-templates/{id}` | `200` |
| Which of yours is next | `GET /api/v1/workout-templates/next` | `200` |
| Put yours in your own order | `PUT /api/v1/workout-templates/order` | `204` |
| Delete (it is only hidden) | `DELETE /api/v1/workout-templates/{id}` | `204` |

- Basic templates can be started, but not changed or deleted.
- The order is `{"template_ids": [...]}` with all your own templates, first to last. If one is missing or new, you get `409`: load the list again.
- Next is the one after the last one you finished, in your order. See [the rule](../design/workout-and-templates.md#which-workout-is-next).
- A new template goes last. Changing the order does not change a template's version.
- To copy one, open it and add it again under a new name.
- Deleting never changes past workouts, or today's.
- `rest_seconds` is 0 to 600 for each set. If you leave it out, it becomes 120, also when you change a template.

## Workout flow

```mermaid
flowchart LR
    T[Template] -- copy --> A[Active workout]
    N[Empty workout] --> A
    A --> S[Log each set]
    S --> F[Finish]
    F --> H[History]
    A -- Save partly done --> H
    A -- Discard --> G[Deleted]
```

| Action | Method and path | Success |
|---|---|---|
| Start | `POST /api/v1/workout-sessions` | `201` |
| Get active workout | `GET /api/v1/workout-sessions/active` | `200` |
| Add exercise (no template) | `POST /api/v1/workout-sessions/{session_id}/exercises` | `201` |
| Add sets (no template) | `POST /api/v1/workout-sessions/{session_id}/exercises/{entry_id}/sets` | `201` |
| Log a set | `POST /api/v1/workout-sessions/{session_id}/sets/{set_id}/complete` | `200` |
| Remove an undone set | `DELETE /api/v1/workout-sessions/{session_id}/sets/{set_id}` | `204` |
| Remove an undone exercise | `DELETE /api/v1/workout-sessions/{session_id}/exercises/{entry_id}` | `204` |
| Finish | `POST /api/v1/workout-sessions/{session_id}/finish` | `200` |
| Save partly done, or discard | `POST /api/v1/workout-sessions/{session_id}/cancel` | `200` |
| List history | `GET /api/v1/workout-history` | `200` |
| Open past workout | `GET /api/v1/workout-history/{session_id}` | `200` |
| Last time for an exercise | `GET /api/v1/exercises/{exercise_id}/performances` | `200` |

## Save a complete template

```json
{"name":"Core","exercises":[{"exercise_id":"11111111-1111-4111-8111-111111111111","position":1,"sets":[{"set_number":1,"target_duration_seconds":45}]}]}
```

- At least one exercise, and at least one set in each.
- Each set needs its target: seconds for Duration, reps for every other type.
- Weight is optional but needs `kg` or `lb`.
- Editing sends the whole plan plus `expected_version`. An old version returns
  `409 version_conflict` and changes nothing.
- Missing targets return `422 incomplete_template`.

## Start a workout

Send one of `{"template_id":"..."}`, `{"past_workout_id":"..."}` or `{"name":"My workout"}`.

- The template's exercises and sets are copied. Later template edits do not
  change the workout.
- A past workout gives its done sets as the new plan. Exercises that are gone
  are left out, and no template is linked. Nothing left returns `404`.
- Only one active workout: a second start returns `409 active_workout_exists`.
- Exercises and sets can be added to any active workout. The template stays as it is.
  Send `client_operation_id` when adding sets so a retry adds them once.

## Complete a set once

```json
{"actual_reps":10,"actual_weight":"0.000","weight_unit":"kg"}
```

- Results must fit the exercise kind. Weight is optional.
- The rest timer starts once. Sending the same result again returns the saved one.
- A different result returns `409 set_already_completed`.

## Remove what you won't do

- Works on your active workout only. The template does not change.
- Removing an exercise's last set removes the exercise.
- Logged sets stay: `409 set_already_completed`. An exercise with a logged set
  can't be removed whole; remove its undone sets instead.
- Numbers keep their gaps. Add the next exercise at the highest position + 1.
- If nothing is left, add an exercise (no template) or discard the workout.

## Finish and optional template update

`{"update_template":false}` just finishes. To update your own template too, send
`update_template: true`, `expected_version` and the full `target_plan`.

- Every set must be done, or it returns `409 unfinished_sets`.
- The workout and template are saved together, in one step.
- `template_update` says what happened: `applied`, `declined`,
  `not_applicable`, or `conflict`. With `conflict` the template had changed or
  was deleted: the workout is saved and the template is left alone.
- A wrong plan returns an error and the workout stays active.
- Finishing again returns the first result and changes nothing.
- `{"mode":"save_partial"}` is the same as Save below.

## Cancel with Save or Discard

- `{"action":"save"}` keeps completed sets and marks the rest `cancelled`. It
  needs at least one completed set. The template is never updated.
- `{"action":"discard","confirm_discard_completed_work":true}` deletes your
  active workout, including completed sets. Without the confirmation it returns
  `422 confirmation_required`.
- A finished workout can't be discarded: `409 workout_already_finished`.

## Read saved history

Shows finished and partly done workouts, newest first. Use `limit` (1 to 100,
default 20) and the returned `next_cursor`. Each set shows its target and what
was done, with the original names, weights and units.

The list also gives each exercise's number of sets and best set. Both give
`total_weight`: weight × reps, one sum per unit.

## Read previous performance

Returns your completed sets for one exercise, newest first, across all your
workouts and templates. Paging works the same way.
