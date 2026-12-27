# Workout API design

**Status: #23–#29, template reads (#68 and #65), planned rest (#71) and personal template deletion (#72) are implemented.**
The [approved delivery record](../architecture/api-delivery-decisions.md) records
the owner's 2026-11-28 decisions and supersedes old proposal/exclusion language.
Google authentication and migrations 0001–0005 are implemented. Preserve
existing snapshots, D1/D2 guards, ownership and historical data.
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

Both changes are implemented. The database boundary for deletion is a proposal
that the owner approves by merging its pull request. Existing databases need a
[separately approved rollout](../setup/migration-0009-rollout.md).

### Delete a personal template

[#72](https://github.com/dhaval-mistry/unshaken-smart-coach/issues/72) adds
`DELETE /api/v1/workout-templates/{template_id}`. It requires the verified
session, Origin and CSRF checks.

- `204` with no body: the caller's personal template was deleted.
- `404 not_found`: the template is missing, archived, shared or another user's.
  Repeating a successful delete also returns `404`.
- `503 database_unavailable`: the deletion login, its grant, its URL or the
  database function is missing. The plan is unchanged and other routes work.

The API takes the owner from the session, never from the request. It then uses
a separate one-connection pool, `DATABASE_TEMPLATE_DELETE_URL`, whose login
`usc_template_delete_executor` can only execute
`usc_delete_personal_template(template_id, owner_id)`. That function takes the
shared write lock, matches template and owner, and deletes in one transaction.
The normal application login can neither call it nor delete templates, and
there is no fallback to a stronger login. The function trusts the owner ID it
receives, so protect this URL like the Discard URL.

The [approved deletion rules](../database/design.md#permanent-deletion-while-preserving-history)
apply to live links and snapshots. Active workouts continue from their
snapshot, and completed and saved-partial history keeps its original IDs and
results. Finishing a workout whose template was deleted still saves the
workout; a requested template update reports `conflict`.

### Planned rest

[#71](https://github.com/dhaval-mistry/unshaken-smart-coach/issues/71) adds
optional `rest_seconds` to each set in create and full-replacement edit. For
example, `{"set_number":1,"target_reps":8,"rest_seconds":90}`.

- Accept whole seconds from 0 (no delay) to 600. Other values return `422` and
  change nothing. An omitted value is stored as 120, on replacement too, so the
  editor must send saved rest values when replacing a plan.
- Template detail returns the stored value. New workouts copy it into their
  starting plan. Later edits do not change active or historical snapshots.
- The Finish `target_plan` accepts the same field. Omitted rest stays out of
  the saved candidate and its fingerprint, so candidates and retries from
  before this change still match. Omitted rest and an explicit 120 therefore
  have different fingerprints: retry Finish with the identical body. A changed
  body returns `409`.

Record only bounded operation outcomes and latency using existing workout
telemetry. Keep template IDs and plan values out of telemetry.

## Approved workflow

A saved template has at least one exercise and **at least one valid set per
included exercise**, on creation and updates. Required targets depend on
effective kind: reps, duration, or duration plus distance. Weight is optional;
a supplied weight requires kg/lb and zero remains distinct from missing.
Each set may include [planned rest](#planned-rest) from 0 to 600 seconds; the
default is 120.

Starting captures a complete immutable plan, using an allowed personal or sample
source. At most one workout per user may be active. Completing a pending set
records actuals and starts rest once. Targets are never assumed actuals.

At normal Finish save history without updating the template by default. An explicit Yes requires a complete validated target candidate and version check. Optional update failure never loses completed history.

Cancel offers confirmed Discard (including completed draft work) or Save
(retain completed work and cancel pending sets). Retained terminal history
cannot later be discarded or rewritten. Partial Save never updates a template.

```mermaid
flowchart LR
    Exercise["Allowed exercise and effective kind"] --> Template["Save complete template"]
    Template --> Active["Start one owned active workout"]
    Active --> Set["Record actuals and start rest once"]
    Set --> Active
    Active --> Finish["Finish and persist Yes/No choice"]
    Finish --> History["Durable completed history"]
    Finish --> Optional["Separate optional template update"]
    Active --> Cancel["Cancel: Save or confirmed Discard"]
    Cancel -->|Save| Partial["Retained partial history"]
    Cancel -->|Discard| Gone["Active draft removed"]
```

## Approved route map

| Issue/action | Method and path | Success |
|---|---|---|
| #23 create template | `POST /api/v1/workout-templates` | `201` identity/version |
| #23 replace personal plan | `PUT /api/v1/workout-templates/{template_id}` | `200` next version |
| #24 template or ad-hoc start | `POST /api/v1/workout-sessions` | `201` active session identity |
| #24 recover active progress | `GET /api/v1/workout-sessions/active` | `200` own active snapshot/progress |
| #24 append ad-hoc exercise | `POST /api/v1/workout-sessions/{session_id}/exercises` | `201` captured exercise and pending sets |
| #24 append ad-hoc sets | `POST /api/v1/workout-sessions/{session_id}/exercises/{session_exercise_id}/sets` | `201` pending sets |
| #25 complete pending set | `POST /api/v1/workout-sessions/{session_id}/sets/{set_id}/complete` | `200` stored actuals/events |
| #26 Finish and choose | `POST /api/v1/workout-sessions/{session_id}/finish` | `200` durable completion/update outcome |
| #27 cancel | `POST /api/v1/workout-sessions/{session_id}/cancel` | `200` partial history or JSON discard acknowledgement |
| #28 list retained history | `GET /api/v1/workout-history` | `200` own retained session summaries |
| #28 inspect retained workout | `GET /api/v1/workout-history/{session_id}` | `200` captured plan/actual history |
| #29 prior exercise performance | `GET /api/v1/exercises/{original_exercise_id}/performances` | `200` own original-identity occurrences, subject to D6 |

Use a JSON discard acknowledgement (200). A repeated request after deletion uses safe 404. The server-generated request ID is correlation metadata, not a mutation
idempotency key. Unknown fields/methods use the shared envelope.

## Save a complete template

#23 timed-set request:

```json
{
  "name": "Core practice",
  "exercises": [
    {
      "exercise_id": "11111111-1111-4111-8111-111111111111",
      "position": 1,
      "sets": [{"set_number": 1, "target_duration_seconds": 45}]
    }
  ]
}
```

`201` response:

```json
{"id":"22222222-2222-4222-8222-222222222222","version":1,"exercise_count":1}
```

Create/edit only the caller's personal template. Shared-sample administration
is excluded. Validate the entire candidate before publishing: name, at least one
exercise, at least one valid set each, accessible exercise definitions,
explicit unique positive exercise positions/set numbers, kind-compatible
positive targets, and optional weight/unit pairs. Preserve repeated exercises
as distinct ordered entries; do not de-duplicate by name or catalog ID.

The edit uses the same full candidate plus `expected_version`.
Lock/check ownership and version inside the write transaction, then replace
children and advance version once. A stale candidate returns
`409 version_conflict` without overwriting the current plan. Temporary missing
children within one transaction are permitted, but its final committed state
must be complete; a deferred database guard protects direct writers too.
Any failure restores the full previous plan/version. Do not silently save a
partially valid subset.

Incomplete client edits remain unsaved client state, not implemented
stored drafts. A future server-draft feature would need an explicitly reviewed
draft/published model. No such state/table is approved here.

Kind rules: reps requires `target_reps > 0`; duration requires positive
`target_duration_seconds`; Cardio requires positive duration and
`target_distance_meters`. Unused fields are absent/NULL, not dummy values.
If `suggested_weight` is supplied, require `weight_unit`; a unit alone is
invalid. Decimal values use exact decimal serialization, not float arithmetic.
Existing rest fields/defaults do not authorize new timer controls.

Use `422 incomplete_template` for missing required plan/target data and
`422 invalid_request` for malformed/incompatible values. Return the same safe
`404 not_found` for inaccessible and unknown private exercise/template IDs.
Template edits never change snapshots or actuals of existing sessions.
#30 owns new completeness/effective-kind guards; #23 does not duplicate them.
OpenAPI describes the successful response and shared safe error envelope.

## Start a workout

#24 request:

```json
{"template_id":"22222222-2222-4222-8222-222222222222"}
```

`201` response:

```json
{"id":"33333333-3333-4333-8333-333333333333","status":"in_progress"}
```

In one transaction, derive the caller from verified identity, lock/read an
authorized complete template/version, validate ownership of all custom entries,
create the parent and ordered children, capture source identities/kinds/targets,
and seal the immutable starting-plan JSON. Snapshot and relational initial rows
must match before commit. Include actual effective exercise kind, not mutable
category labels; later catalog changes cannot reinterpret the capture.

Start from a shared sample uses that sample directly; no personal copy is made
at Start. Unknown/private template IDs use identical `404`; incomplete plans
return `422 incomplete_template`. The database's unique active-session index
arbitrates concurrent starts: one succeeds, the other returns
`409 active_workout_exists`, without partial children. Other users proceed
independently. The response must not reveal the other workout's details.

For Start, an existing active session returns 409 active_workout_exists; include
only the caller's active-session ID for reconciliation. Never auto-retry after
uncertain commit. Add GET /api/v1/workout-sessions/active for the caller's active
snapshot/current progress (200 or safe 404) so refresh/reconnect recovers committed
work without starting again.

Without a template, accept {"name":"Personal workout"} instead of template_id.
Require exactly one start mode and a trimmed 1–150 character name in ad-hoc mode.
Create an active session with all source fields null, update status not_applicable,
and a sealed empty starting-plan snapshot. Enforce the same active-session lock.
The empty draft can be continued or discarded; Finish requires completed work.

Append exercises only to owned active ad-hoc sessions through
POST /api/v1/workout-sessions/{session_id}/exercises with exercise_id, positive
position and set_count (1–100). Capture the accessible exercise kind/classification
and create pending unperformed sets with 120-second rest. Append additional sets
with POST /api/v1/workout-sessions/{session_id}/exercises/{session_exercise_id}/sets
and set_count (1–100). The server allocates monotonically increasing positions
and set numbers while locking the parent; reject a supplied stale position with 409.
Return 201 with the resulting entry/set IDs and order; no targets or actuals
are supplied on append. Later completion supplies actual values through #25.
Retry after uncertain append reconciles through GET active; a duplicate intended
position fails rather than silently adding another exercise. For extra-set
batches require client_operation_id UUID scoped to session/entry, and return
existing batch when retried with the identical count; changed count is 409.

The current schema supports source-free sessions and post-start additions.
All appended sets have was_in_starting_plan=false and no source or target fields,
as required by ck_session_sets_16. Do not rewrite the sealed empty starting
snapshot. History combines that original capture with retained additions.
Derive appended set UUIDs deterministically from the owned session entry, client_operation_id and ordinal. Replayed IDs recover the same batch; a count mismatch conflicts. This avoids a new replay table.
No template-backed additions, removals, reorder, correction or save-as-template
is added by this scope.
## Complete a set once

#25 reps request:

```json
{"actual_reps":10,"actual_weight":"0.000","weight_unit":"kg"}
```

Use positive actual reps for reps kind, duration for duration kind, and both
duration/distance for Cardio. Validate against the captured immutable kind.
Weight is optional; actual zero with unit is not the same as missing.
Do not copy any target into an omitted actual field or silently convert units.

Inside one transaction verify that the addressed set belongs to the addressed
session and that the verified user owns that active session. Lock consistently
with Finish/Cancel/Discard, then transition pending → completed exactly once,
recording actuals, `completed_at` and `rest_started_at` using one server event
time. Capture/use the set's existing rest interval; no timer reset or new
user-wide default is added.

The response returns stored set ID/status, actual measurement fields
(including explicit NULL for absent optional values), event timestamps and rest
seconds. A same-result duplicate can return the stored result without writing;
a conflicting resubmission returns `409 set_already_completed`, also without
rewriting actuals or restarting rest. The first committed performance and event are preserved.
Unknown/foreign IDs return safe `404`; inactive/terminal sessions return
`409 workout_already_finished` after ownership is established.

No correction/undo, skip, pause, rest alarm or set-reordering behavior is
introduced. The existing completion primitive is a starting point, not an API
authentication implementation.

## Finish and optional template update

#26 request:

```json
{"update_template":false}
```

Missing update_template means false. Reject a target candidate unless update_template=true. Partial Finish uses mode=save_partial and update_template=false. A personal-template Yes carries expected_version and a complete target_plan using #23 shape. Verify ownership and active status, serialize with set
completion/cancellation, then commit terminal status, server finish time,
recorded choice and completed history **before** attempting any optional
template write. Preserve starting plan, source identity/version and actuals.

No leaves source data and version unchanged. Yes is available only for a personal-template source and targets that same owned template. Sample-backed and ad-hoc Finish use no update in this phase. A deleted/stale/inaccessible source produces
a safe update conflict, not a recreated source or loss of workout history.

The response exposes `status: "completed"` and the recorded
`template_update` outcome (`declined`, `pending`, `applied` or `conflict`),
not an error claiming the workout failed when only its optional update failed.
The optional transaction validates captured source version/ownership and the
complete resulting plan before any template change. Return the already recorded
result for a repeated Finish; never create duplicate history, change the saved answer, or reinterpret late actuals.

D3 is approved: only the explicit complete target_plan changes future targets.
Actual performance is never copied implicitly. Preserve missing/zero weights and
units. Reject stale source updates while retaining finished history. Resolve the
validated candidate once with the recorded answer; retries cannot change it.
If the process fails between finished-history commit and optional update, expose
pending outcome and reconcile using the same candidate. Durable candidate/replay
storage needs a narrow reviewed successor migration; do not add runtime guesses.

Normal mode=complete requires at least one set and every current set completed,
otherwise 409 unfinished_sets. mode=save_partial requires at least one completed
set, retains completed/skipped work and cancels pending sets through the exact
#27 transaction. Its stored status is cancelled and response outcome saved_partial;
for a template-backed partial the frozen database records `template_update_status`
as `pending` with no update request. This records that no Finish choice was made;
it is not recoverable update work and never triggers template application.
it is not a second history state or new schema enum. Source updates are false.
## Cancel with Save or Discard

#27 must communicate: **Discard deletes this active workout, including sets
already completed. Save keeps completed work and cancels pending sets.**
The backend requires explicit confirmation, not just a UI warning.

Save request:

```json
{"action":"save"}
```

`200` result:

```json
{
  "id":"33333333-3333-4333-8333-333333333333",
  "status":"cancelled",
  "completed_sets":1,
  "cancelled_sets":1,
  "finished_at":"2026-11-10T12:00:00Z"
}
```

In one transaction lock the verified owner's active parent using the shared
operation lock order, retain its initial JSON/completed actuals/event times,
change pending sets to `cancelled` with no actual/unit/completion/rest fields,
retain skipped sets, and set parent `cancelled` plus server terminal time.
Dirty pending performance is a conflict, not permission to erase it.
Derive a cancelled-exercise display from its sets; do not add competing status.

Discard request:

```json
{"action":"discard","confirm_discard_completed_work":true}
```

`200` acknowledgement:

```json
{"id":"33333333-3333-4333-8333-333333333333","status":"discarded"}
```

This acknowledgement is not a retained workout record or a promised retry
tombstone. The narrow operation rechecks verified ownership/active status and
confirmation while locked, then deletes sets, exercises and parent atomically.
It releases the active slot, never deletes terminal/saved-partial history, and
a later transaction failure restores all draft rows.

Follow the [approved database privileged-discard boundary](../database/design.md#approved-privileged-discard-boundary).
A supplied owner UUID or caller-set flag does not prove permission. Keep the
privileged function unavailable to PUBLIC/ordinary writers; grant only to the
approved trusted backend invoker. API auth derives the owner independently.

`422 confirmation_required` rejects missing/false confirmation, `404` hides
unknown/foreign sessions, and `409 workout_already_finished` rejects an owned
terminal session. Repeated Save cannot reopen or change retained values.
A repeat Discard uses safe 404 after successful deletion. Save needs at least one
completed set, otherwise 409 no_completed_sets. Repeated Save returns the already
saved partial outcome without rewriting it. Partial Save never updates a template.
## Read saved history

The list returns `{"items": [...], "next_cursor": "..." | null}`.
Pass `limit` (1–100, default 20) and the opaque `cursor` returned by the
previous page. `GET /api/v1/workout-history/{session_id}` returns captured
plan, source snapshots and ordered exercises/sets. Only retained owned sessions
are visible. Unknown and foreign IDs both return the shared safe 404.


#28 reads only the verified user's retained completed/cancelled sessions.
Do not include in-progress drafts or discarded drafts. A foreign/unknown session
has the same safe `404`. Source catalog/template disappearance never makes
an owned retained session disappear.

Summary fields: session ID, captured name, terminal status, start/finish
times and captured source kind/original ID. Detail additionally returns the
starting-plan snapshot and ordered captured exercises/sets with their captured
kind, starting targets, recorded actuals/units and event times. Distinguish the
initial plan from later execution additions/removals; NULL live source links
do not erase original identity. In partial history completed work remains visible,
pending sets are cancelled, and skipped sets stay skipped.

Never recalculate historical fields from current names, template targets or
provider data. Preserve decimal values and kg/lb exactly; no inferred actuals,
unit conversion or mutable previous-weight copy. Reads do not touch timestamps,
repair data, or trigger template updates.

Order by (finished_at,id) descending with validated opaque cursor, default 20,
maximum 100. Include completed and saved-partial statuses explicitly.
## Read previous performance

`GET /api/v1/exercises/{original_exercise_id}/performances` returns
`{"items": [...], "next_cursor": "..." | null}` with the same limit rules.
An occurrence carries its session, captured exercise identity/kind, set order,
actual values and original unit. Unknown or inaccessible exercise IDs yield an
empty page without revealing another user's records.


#29 uses `original_exercise_id` to search the user's retained snapshots across
**all** templates/workouts, including sources since deleted. Matching only a
current live FK, exercise name or current template is incorrect. Similarly
named exercises with different original IDs remain distinct.

Result occurrences contain original exercise/session identity, captured
effective kind, terminal session status, set identity/order, actual measurements,
optional recorded weight/unit and event times. A missing performance can return
`200 {"items":[]}` without revealing another user's records. Do not require a
current catalog row to exist merely to read owned retained history.

Return completed set occurrences only from completed or saved-partial sessions,
ordered by (completed_at,set_id) descending with cursor/default 20/max 100.
Match the captured original internal exercise UUID even after its live FK is
removed. Include original set order and session/date for client grouping.
No matching suggestions, target adjustment, conversion or AI is introduced.
## Transaction, error and validation obligations

Use one backend database access boundary and consistent operation locking.
Acquire the coarse foundation operation lock before parent/child row locks
within trusted operations; bound pool, lock and statement waits and preserve
rollback on cancellation. Direct SQL writers must still satisfy commit-time
guards; migration maintenance must quiesce writes to avoid conflicting lock
orders. Do not use the global foundation lock as a throughput claim.

Own the transaction at the service boundary. Validate/authorize under the same
transaction as mutation, emit response only after a known commit, rollback and
release in all exit paths. Treat a lost commit acknowledgement as uncertain;
do not replay non-idempotent Start/Save/optional-copy operations automatically.
Finish history and its optional template write are intentionally separate commits.

All routes reuse safe JSON errors/UUID/no-store. Common private errors include
`401 authentication_required`, indistinguishable unknown/foreign `404 not_found`,
`422 invalid_request`, route-specific safe `409` conflicts, expected dependency
`503 database_unavailable`, and unexpected `500 internal_error`.
Never return SQL, raw exception text, submitted values or another user's state.
No endpoint trusts a user ID from the request or exposes health/performance in logs.

For every story verify authorized/foreign/unknown IDs, forged user IDs, valid and
invalid measurements, no partial writes, rollback, concurrency, retry behavior,
history/source detachment, safe logs and matching OpenAPI/examples. On disposable
PostgreSQL, #30 additionally needs fresh and representative-data upgrades,
preflight conflicts, exact seed/timestamp/snapshot preservation and compatible/
incompatible rollback. Distinguish mocks from actual database/provider/store
delivery. These checks are requirements, not tests run by this design revision.

## Owner decisions and approval checklist

The [owner decision record](../architecture/api-delivery-decisions.md) approves
D3–D7/D9 for the stated scope. D1/D2 remain intact. Provider licenses constrain
real retained fields, never synthetic or local workout development.

Use the shared telemetry, request correlation and useful commenting standards
in the exercise contract for every route here. Test positive/negative fields,
ownership, concurrent edits/starts/completion, retries, rollback, saved partial
Finish and Cancel equivalence, history independence from providers, and full
lifecycle integration with disposable PostgreSQL 17.

The existing discard function remains privileged. Define a least-privilege
backend invoker with only the required function grant. Disposable-role tests
can verify it; any grant on an existing database needs separate owner rollout
authorization. Ordinary writers and PUBLIC receive no Discard grant.

## Approved #26/#27 technical boundary

The [Finish recovery and Discard design](../database/workout-api-recovery.md)
specifies the narrow successor candidate table, atomic history/candidate commit,
separate target application and bounded recovery, plus the dedicated trusted
Discard login and connection. Product decisions above remain approved. The owner approved the physical successor storage and dedicated credential/capability setup on 2026-11-28. Existing database rollout still requires separate authorization.
