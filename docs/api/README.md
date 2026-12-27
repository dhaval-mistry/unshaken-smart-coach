# API design and review map

The core exercise and workout APIs are implemented. Refer to the
[owner decision record](../architecture/api-delivery-decisions.md) for their
approved scope and to the design links below for detailed contracts.

## Epic 1 screen coverage

The [seven UI concepts](../design/ui) are the screen references for these APIs.

The implemented API already supports Google sign-in and onboarding. Home
can reuse the session, active workout and recent workout history. Active
Workout can reuse start, resume, extra exercises and sets, completion,
previous performance, finish, partial save and confirmed Discard. History
and Performance can reuse retained history and exercise performance in their
original units.

| Screen | Essential API work for review |
|---|---|
| Exercise Library | [Browse stored exercises and filter by classification and source](exercises.md#epic-1-stored-library-proposal). Reuse browse fields for the current detail needs. |
| Workout Templates | [List and open templates](workouts.md#epic-1-template-reads-proposal), [delete an owned template or set planned rest](workouts.md#epic-1-template-changes-proposal). Duplicate using detail and create. |
| Profile and Settings | [Edit display name and preferred unit](../architecture/authentication.md#epic-1-profile-edit-proposal). Reuse the current session for reading them. |

The approved backlog reuses existing tables. Planned rest and template deletion
are implemented. Deletion uses a separate execute-only database login; that
boundary is proposed and awaits owner approval when its pull request is merged.
Defer advanced dashboard statistics,
calories, streaks, notifications and advanced performance calculations. Rep ranges, persistent
timer controls, history filters, exercise management or media, and additional
profile settings remain outside this backlog. Real provider persistence remains subject to the
[approved retention rules](../architecture/api-delivery-decisions.md#local-provider-direction).

## Canonical design homes

| Document | Owns |
|---|---|
| [Foundation](foundation.md) | Common HTTP/access rules, readiness, lookup reads, deadline/connection ownership and safe telemetry |
| [Authentication](../architecture/authentication.md) | Approved Google login, browser sessions and private-route identity prerequisite (D8) |
| [Exercises](exercises.md) | Stored/live search, provider selection and retention gates, private custom creation |
| [Workouts](workouts.md) | Template Save, start, completion, Finish choice, cancellation, history and previous performance |
| [Database design](../database/design.md) | Physical representation, invariants, migration/rollback, privileged discard boundary and compatibility |
| [Observability](../architecture/observability.md) | Approved SDK → Alloy → Loki/Mimir/Tempo route, privacy, retention and delivery evidence |

Designs describe user actions, not a CRUD endpoint for every table. Database
reads/writes do not by themselves justify new tables or migrations.

## Issue-to-design coverage

The open-issue review covered all 13 issues: #13–15 and #21–30. GitHub remains
the work/approval record; this map is a contract/dependency index, not a copy of
issue status. All acceptance criteria must be verified in the implementation PR.

| Issue | Design section | Database effect and gate |
|---|---|---|
| [#13](https://github.com/dhaval-mistry/unshaken-smart-coach/issues/13) readiness | [Check the running backend](foundation.md#check-the-running-backend), [deadline and cleanup](foundation.md#database-deadlines-and-connection-ownership) | Existing lookup reads; no #30 dependency |
| [#14](https://github.com/dhaval-mistry/unshaken-smart-coach/issues/14) form choices | [Load choices](foundation.md#load-choices-for-the-new-exercise-form) | Existing ordered active lookup reads; after #13; total deadline remains owner-gated |
| [#15](https://github.com/dhaval-mistry/unshaken-smart-coach/issues/15) real API signals | [Logs, metrics and traces](foundation.md#logs-metrics-and-traces) | Instrument real reads; no application-table writes/new stack |
| [#21](https://github.com/dhaval-mistry/unshaken-smart-coach/issues/21) search/select provider exercise | [Search and provider selection](exercises.md#search-and-provider-selection) | Reads, plus conditional provider-catalog writes; auth and provider terms gate |
| [#22](https://github.com/dhaval-mistry/unshaken-smart-coach/issues/22) custom exercise | [Create a private custom exercise](exercises.md#create-a-private-custom-exercise) | Existing exercise/custom rows using #30 effective-kind field; auth gate |
| [#23](https://github.com/dhaval-mistry/unshaken-smart-coach/issues/23) template Save/edit | [Save a complete template](workouts.md#save-a-complete-template) | Existing template rows; #30 completeness guard and auth |
| [#24](https://github.com/dhaval-mistry/unshaken-smart-coach/issues/24) template start | [Start a workout](workouts.md#start-a-workout) | Existing session/snapshot children; #30 and auth |
| [#25](https://github.com/dhaval-mistry/unshaken-smart-coach/issues/25) complete set/rest | [Complete a set once](workouts.md#complete-a-set-once) | Existing actual/event fields; #30 kind guards and auth |
| [#26](https://github.com/dhaval-mistry/unshaken-smart-coach/issues/26) Finish/optional update | [Finish and optional template update](workouts.md#finish-and-optional-template-update) | Existing finish, choice and template update fields |
| [#27](https://github.com/dhaval-mistry/unshaken-smart-coach/issues/27) Save/Discard cancel | [Cancel with Save or Discard](workouts.md#cancel-with-save-or-discard) | Existing rows with #30 cancelled-set/scoped-discard changes; decisions D4/D5 |
| [#28](https://github.com/dhaval-mistry/unshaken-smart-coach/issues/28) retained history | [Read saved history](workouts.md#read-saved-history) | Read-only stored snapshots/actuals; history-producing flows first |
| [#29](https://github.com/dhaval-mistry/unshaken-smart-coach/issues/29) prior performance | [Read previous performance](workouts.md#read-previous-performance) | Read-only cross-workout original identity; result semantics D6 |
| [#30](https://github.com/dhaval-mistry/unshaken-smart-coach/issues/30) schema follow-up | [Migration contract](../database/design.md#issue-30-migration-contract-for-review) | Sole owner of the new schema/guard migration; not API/auth/UI implementation |

## Approved decisions retained

- The [authentication design](../architecture/authentication.md) uses Google sign-in, eight-hour/30-minute-idle cookie sessions, and explicit name/unit onboarding.
- #13 retains synchronous SQLAlchemy Core/Psycopg behind one shared, explicitly
  bounded pool and executor owned by FastAPI lifespan. It uses supported
  cross-platform cancellation rather than raw socket-descriptor manipulation,
  enforces one three-second total deadline with cleanup/response headroom, and
  requires safe invalidation/release, bounded shutdown and allowlisted logging.
- #13 maps invalid URL, authentication/connectivity, missing read permission,
  pool wait and query timeout to `503 database_unavailable`; missing lookup
  tables or active rows to `503 reference_data_unavailable`; and incompatible
  schema, SQL/programming or unexpected failures to `500 internal_error`.
- Each saved template has at least one exercise; **each included exercise has
  at least one valid set**, both on creation and later updates. The owner
  explicitly resolved the zero-set question in the owner-decision section of
  [PR #33](https://github.com/dhaval-mistry/unshaken-smart-coach/pull/33).
  Issues #23, #24, #25 and #30 now record that approved rule; do not reopen it
  during implementation.
- Required targets follow effective kind: positive reps, positive duration, or
  positive duration plus distance. Timed Bodyweight needs no dummy reps.
- Weight stays optional; zero with kg/lb is explicit, not missing. New sets use
  the existing 120-second rest default; completion starts rest only once.
- Only one workout per user is active. Snapshot and completed performance survive
  subsequent source edits/deletion; no completed-history correction feature is added.
- At normal Finish, No leaves the source unchanged. Yes can update the user's
  personal source using an explicit candidate and version check. Completed
  history survives optional-update failure. Ad-hoc and shared-sample Finish
  use No in the current release.
- Confirmed active-draft Discard removes even completed draft work; Cancel → Save
  retains completed work and cancels pending sets. No automatic template update
  is added to partial Save.
- D1: Discard uses one narrowly scoped trusted database capability. PUBLIC and
  ordinary writers cannot invoke or spoof it; it deletes only an explicitly
  confirmed, owner-matched `in_progress` draft and never retained history.
- D2: changing an exercise's effective kind is rejected while any saved live
  template references it. References must first be explicitly removed/replaced;
  no targets or historical workout measurements are converted or rewritten.

## Epic 1 review and implementation order

Deliver and verify each batch before starting the next:

1. List and read templates (#68, #65).
2. Browse stored exercises and add classification and source filters (#69, #67, #73).
3. Edit profile preferences (#66).
4. Configure planned rest and delete personal templates (#71, #72). Review any migration
   or permission changes before applying them to an existing database.
5. Verify integration and regressions. Keep Swagger and the Postman collection
   current as each batch ships.
