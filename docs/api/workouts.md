# Workout API design

**Status: #23–#29, template reads (#68 and #65), planned rest (#71) and personal template deletion (#72) are implemented.**
The database keeps basic rules; the app checks the rest
([#79](https://github.com/dhaval-mistry/unshaken-smart-coach/issues/79)).
Use [shared HTTP/access/deadline rules](foundation.md), the
[exercise contracts](exercises.md) and [database design](../database/design.md).
All examples use synthetic UUIDs. Every route below requires verified
Google identity and owner checks; no request user ID grants access.
The [approved authentication design](../architecture/authentication.md) supplies
the implemented Google session boundary. Apple and linking remain disabled.

<a id="epic-1-template-reads-proposal"></a>

## Epic 1 template reads

The template API lists saved plans and loads a selected plan for editing.
Both reads use the existing template tables.

- `GET /api/v1/workout-templates?limit=20` returns summaries for active personal
  templates owned by the caller and active shared samples already eligible to
  start. Use deterministic name/UUID ordering and an opaque cursor, default
  20 and maximum 100. An empty list returns `200`; reject invalid limits or
  cursors with the shared `422`. Example item:
  `{"id":"00000000-0000-4000-8000-000000000001","name":"Push Day","template_type":"personal","version":2,"exercise_count":4}`.
  The response contains `items` and `next_cursor`.
- `GET /api/v1/workout-templates/{template_id}` returns the summary fields
  plus the ordered complete plan. Each exercise gives its ID, name, effective
  measurement kind, position and sets in set-number order. Use the existing
  Save target fields and original units. For example, a reps set may have
  `{"set_number":1,"target_reps":8,"suggested_weight":"40.000","weight_unit":"kg"}`.
  Return the version and rows from one consistent database view, so an edit
  cannot combine a new version with old targets. The editor sends that version
  as `expected_version` to the existing PUT. Missing, archived and another user's
  personal templates all return `404`; shared samples stay read-only to users.

Both reads use the verified session, bounded database work and shared safe
errors. Record bounded list/detail outcomes and latency through existing
workout telemetry. Keep IDs, names, cursor values and plan details out of
telemetry. Test empty and multiple pages, private ownership, ordered sets and
version consistency through real PostgreSQL.

To duplicate a template, read its plan and submit those allowed exercises and
targets to the existing create route with a new name. The result is a new
personal template. This flow copies values and does not claim source lineage.
Rep ranges remain outside this backlog.

<a id="epic-1-template-changes-proposal"></a>

## Epic 1 template changes

See [how templates and workouts work](../design/workout-and-templates.md) for a picture.

### Delete a personal template

[#72](https://github.com/dhaval-mistry/unshaken-smart-coach/issues/72):
`DELETE /api/v1/workout-templates/{template_id}` hides the template (soft
delete). It needs the session, Origin and CSRF checks.

- `204`: hidden. Past workouts and today's workout do not change.
- `404`: missing, already deleted, shared, or someone else's.
- A hidden template cannot be opened, edited or started. If a workout asks to
  update it at Finish, the workout is saved and the update reports `conflict`.

### Planned rest

[#71](https://github.com/dhaval-mistry/unshaken-smart-coach/issues/71) adds
optional `rest_seconds` to each set in create and full-replacement edit. For
example, `{"set_number":1,"target_reps":8,"rest_seconds":90}`.

- Accept whole seconds from 0 (no delay) to 600. Other values return `422` and
  change nothing. An omitted value is stored as 120, on replacement too, so the
  editor must send saved rest values when replacing a plan.
- Template detail returns the stored value. New workouts copy it.
  Later edits do not change existing workouts.
- The Finish `target_plan` accepts the same field.

Record only bounded operation outcomes and latency using existing workout
telemetry. Keep template IDs and plan values out of telemetry.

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
| Create template | `POST /api/v1/workout-templates` | `201` |
| Edit template | `PUT /api/v1/workout-templates/{template_id}` | `200` |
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

Every route needs sign-in. Changes also need the Origin and CSRF checks.
Someone else's data returns the same `404` as data that does not exist.

## Save a complete template

```json
{"name":"Core","exercises":[{"exercise_id":"11111111-1111-4111-8111-111111111111","position":1,"sets":[{"set_number":1,"target_duration_seconds":45}]}]}
```

- At least one exercise, and at least one set in each.
- Each set needs the target for its kind: reps, time, or time and distance.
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
