# Approved exercise and workout API delivery

> **Older record.** It shows what was approved for the first APIs. For how the app
> works today, see [how the app is built](README.md).

Status: owner-approved on 2026-11-28 for issues #21–#29. This records the
owner's supplied “Product Owner Approval – Exercise and Workout Management
APIs (#21–#29)” and supersedes conflicting older proposal/exclusion wording.
Implementation, review, tests and merge remain separate workflow steps.

- #21 uses local search and an interchangeable on-demand provider adapter.
  Development and routine tests use synthetic provider data. Selection stores
  provider ID and name only, plus internal UUID/provider namespace and app-owned
  classification. Reuse provider identity, with atomic duplicate-safe writes.
  No permanent descriptions, instructions, media or raw payloads. Retrieve
  permitted details on demand. Persist real ExerciseDB references only after
  applicable name/ID retention and snapshot rights are confirmed. Live terms
  cannot block synthetic/local APIs or the rest of the workout lifecycle.
- #22 creates private custom exercises atomically using session ownership,
  active classification choices. The category decides reps or seconds.
  Names are 1–200 trimmed characters and need not be unique.

## Local provider direction

**Now, since 2026-12-27:** the owner chose the free Open Exercises Dataset, not
ExerciseDB. We import it once, with steps and pictures. Its license allows this.
See [how the exercise library works](../design/exercise-library.md).

**Older decision:** the rules below are only for the live ExerciseDB API, which
the app no longer uses.

The owner confirms on-demand ExerciseDB search and selection using the existing
replaceable adapter. Synthetic or explicitly permitted data may be selected and
stored locally using only provider ID and name plus application-owned fields.
Reuse existing provider identities. Do not import the catalog or persist provider
descriptions, instructions, images, GIFs, or raw responses. Additional details
are fetched on demand where permitted. Real ExerciseDB retention stays disabled
until the actual subscription explicitly permits ID/name and snapshot retention;
the published API terms prohibit persistent metadata. A subscription-specific
exception must be verified before changing the server-side retention gate.
No provider selection or licensing step blocks custom exercises and local workouts.
- #23 saves complete ordered templates atomically, with at least one exercise
  and one valid set each, kind-compatible targets, optional weight/unit pairs,
  a 120-second new-set rest default, and stale-version rejection.
- #24 supports both template-backed snapshots and workouts without a template,
  with one active workout per user, safe retries, and appended exercises/sets.
- #25 preserves first committed actuals and rest events across duplicate or
  concurrent completion. Corrections are future scope.
- #26 normal Finish requires every current set completed. Default is no template
  update. Yes requires a complete explicit target candidate and safe version
  check. Finish and Save Partial requires at least one completed set and reuses
  #27's cancelled/saved-partial transition. Partial saves never update templates.
- #27 supports Continue, Save Partial or confirmed Discard after completed work.
  With none completed use Continue or confirmed Discard. Discarded drafts are
  absent from history. Successful Discard returns JSON 200; repeats may use 404.
- #28 returns completed and saved-partial history newest first with stable
  cursors, default 20/max 100, original ordering, dates and units.
- #29 matches stable original internal exercise UUID across all templates,
  returning completed set occurrences from completed/partial sessions newest
  first, default 20/max 100. Include session/date/set order for client grouping.
  No inferred matching, suggested targets or AI.

All routes reuse Google sessions, CSRF, bounded deadlines, safe shared errors,
ownership queries, atomicity and existing request/log/trace correlation. Extend
the existing application OpenTelemetry/Alloy path and bounded allowlists.
Names, personal identities, performance, credentials, raw payloads and SQL are
excluded from telemetry. Export failures do not change business outcomes.

Use synthetic users/provider responses and disposable PostgreSQL 17. Cover
validation, two-user isolation, retries, races, rollback and privacy. Windows
with Docker Desktop is supported for this phase; native Linux browser/host and
production ingress are deferred. Final acceptance integrates the whole lifecycle.

Delivery lanes: #21 and #22 start independently; #23 follows #22, then #24,
then #25/#27 may proceed together, followed by #26. #28/#29 may proceed with
fixtures once contracts are aligned, with writer integration before completion.
Provider licensing and future purchases are separately owner-controlled.

Canonical contracts: [exercise APIs](../api/exercises.md),
[workout APIs](../api/workouts.md), [shared foundation](../api/foundation.md)
and [database design](../database/design.md). Frozen migrations 0001–0005 stay
unchanged. Review any required successor rather than editing historical schema.

**Update, 2026-12-26 (#79):** the owner approved a simpler design. The app checks
requests, the database keeps basic rules, Finish saves the workout and template
together, and Discard uses the normal login. This replaces the older text here.
