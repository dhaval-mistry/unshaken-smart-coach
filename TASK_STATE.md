# Task state

## Frontend API Gap Closure

- Product Owner and Solution Architect reviewed the seven UI concepts against
  the implemented APIs. The scoped backlog covers template list (#68) and
  detail (#65), stored exercise browse (#69) and filters (#67), and editing
  the signed-in user's display name and weight unit (#66).
- The owner approved the API backlog, including personal-template deletion,
  stored source filtering and planned rest from 0 to 600 seconds (default 120).
  The API index links the contracts and the seven permanent UI concepts.
- Delivery order is template reads, stored exercise browse and filters, profile
  preferences, planned rest and template deletion, then integration checks.
  Each batch requires Developer, Code Reviewer and Tester verification.
  Frontend implementation and observability are outside this milestone.
- Batch 1 (#68, #65) adds visible template summaries with name/ID pagination
  and a single-statement versioned detail read. Swagger and the Postman collection
  include both routes. The disposable PostgreSQL 17 template checks passed
  (37 tests, migration 0008, no schema drift). No migration is needed for these reads.
- PR #74 review caught a template cursor length mismatch for names with JSON
  escapes. A shared bound and API round-trip test cover the largest name.
  The focused disposable PostgreSQL suite passed 38 tests with no schema drift.
- Code Reviewer cleared #75 at `438eef1`; Tester independently confirmed the
  long cursor fix on disposable PostgreSQL 17 at 0008 with no schema drift.
- Batch 2 (#69, #67, #73) adds an authenticated stored exercise library with
  optional search, classification and source filters, and a cursor tied to
  all criteria. Existing search and provider previews retain their contracts.
  Twenty focused PostgreSQL 17 tests passed, with migration 0008 and no drift.
  OpenAPI, Postman and the manual guide include both browse examples.
- For PR #76 (`b727a7c`), independent review passed. An initial legacy
  search 422 did not recur in isolation or in the 13-case disposable PostgreSQL
  17 rerun, which finished at 0008 with no schema drift.
- Batch 3 (#66) adds session-bound editing of display name and weight unit.
  Authentication and CSRF checks, caller isolation, identity and history
  preservation, and OpenAPI passed in six focused tests on disposable
  PostgreSQL 17 at 0008 with no schema drift. Postman includes a unit update.
- At `244459f`, PR #77 passed independent review and eight targeted Tester
  checks on disposable PostgreSQL 17 at 0008 with no drift. PRs #74, #76 and
  #77 were merged into main on 2026-12-26.
- Batch 4 was merged in PR #78: planned rest (#71) and template delete (#72). Delete now
  only hides the template (owner decision, 2026-12-26). No migration is needed.
- #79 simplifies saving: migration `0009_simple_workouts` removes the heavy
  database rules, duplicate plan copy, update table, background job and Discard
  login. Merged in PR #81. It is not applied to any existing database; that
  needs a backup and owner approval.
- #80 adds `DELETE` routes to remove undone exercises and sets from today's
  workout. No database change. Next: manual API testing, then the UI design.
  See `docs/design/workout-and-templates.md`.

## Documentation and onboarding (#57–#59)

- Owner approved local rollout. The 0008 migration was applied to
  `unshaken_development` after the new backup was restored successfully to
  disposable PostgreSQL 17. The runtime lock grant and classification UPDATE
  revocations were verified; Discard permission was retained. Backend readiness
  and an authenticated synthetic custom-exercise request passed. Caddy uses the
  existing trusted certificate volumes through a private local override.
- PR #62 was merged and #61 closed. The owner approved merging PR #60 and
  closing #57–#59; documentation feedback will be handled in follow-up work.
  The review guide is
  `docs/REVIEW.md`; the completed target-specific 0008 rollout record is
  `docs/setup/migration-0008-rollout.md`.
- An isolated Compose verification after 0008 passed HTTPS, synthetic Google
  sign-in start, forwarded-header protection and rate limiting, and cleaned up.
  Native Linux, real Google onboarding and Postman UI are not verified as part
  of a complete fresh-machine run. That isolated check changed no existing data.
- Link targets, heading anchors, code fences and agent sync were checked. Mermaid
  diagrams were inspected as text; automated rendering was unavailable.
- The approved classification-lock correction is in PR #62 at `d2fe9e9`.
  Independent Code Reviewer found no actionable defects; Tester passed 337
  tests on disposable PostgreSQL 17 with 0008 and no schema drift. That testing
  changed no existing database; the later approved local rollout is noted above.
- Owner approved the documentation structure, three stories and an optional
  non-destructive startup helper. Stories #57, #58 and #59 are in Project 5.
- On `docs/developer-onboarding`, commit `bf23cdd` establishes the concise
  architecture/navigation and contributor walkthroughs. The fresh-machine
  guide and index are drafted; relative link targets were checked.
- Before the 0008 correction, disposable runtime-role checks passed template
  creation/edit, completed history snapshots and partial-save tests; those
  earlier tests used a temporary classification UPDATE grant.
- Isolated Compose verification passed a fresh PostgreSQL 17 migration, FastAPI,
  Caddy HTTPS and synthetic Google sign-in start; its project was removed.
  Real Google onboarding, Postman and native Linux remain unverified.
- Real Google onboarding, Postman and native Linux fresh-machine setup remain
  unverified; those limitations are recorded in the documentation.
- Preserve canonical designs, existing PostgreSQL data and private credentials.
  Do not claim native Linux or live-provider testing without evidence.

## Proxy verifier image-cleanup regression (#52)

- Added a mocked nonzero image-removal regression on
  `test/52-proxy-image-cleanup`. It verifies cleanup ordering, failure status,
  project-scoped instructions and redaction without creating Docker resources.
- PR #63 was independently reviewed, passed four mocked tests and was merged;
  issue #52 was closed. The 0008 rollout was completed afterward as noted above.
- The owner approved merging documentation PR #60 and closing #57–#59. Issue
  #51 remains in Todo, deferred until production ingress.

## Classification lock correction (#61)

- Implemented successor migration 0008 and an owner-held helper that takes the
  category/body locks without classification UPDATE access. PUBLIC execution
  is revoked; an administrator must grant EXECUTE to the verified runtime role
  and separately remove unnecessary direct/inherited UPDATE grants at rollout.
- A disposable PostgreSQL 17 full suite passed 336 tests before the final
  owner-check enhancement; the final code passed 4 focused tests, upgraded from
  base and 0007, and showed no Alembic drift. Existing databases were untouched.
- Independent Code Reviewer found no actionable defects; Tester passed 337
  tests on the final commit. PR #62 was merged and issue #61 closed. The owner
  later authorized and completed rollout to the specific local target above.

## Local rollout final verification

- Migration 0007 was applied to the approved local database after a
  restore-verified backup. Discard and all 20 collection request definitions
  passed through HTTPS with a synthetic authenticated session; CSRF rejection
  was verified. Swagger loads. The Postman and authenticated Swagger interfaces
  were not independently exercised. Earlier entries describe historical stages.
- Independent testing passed 333 tests on disposable PostgreSQL 17. The final
  repaired-legacy terminal-history and temporary-schema checks passed (5 tests),
  and Code Reviewer found no actionable defects in the final test changes.

## Local workout manual-testing preparation

- Owner confirmed on-demand ExerciseDB search and minimal ID/name selection
  where permitted. Synthetic adapter selection remains available for tests.
  Actual subscription-specific retention permission is unverified; the
  ExerciseDB adapter remains read-only.
- Prepared docs/setup/workout-manual-testing.md and a placeholder-only
  Postman lifecycle collection. The local Caddy configuration forwards API
  and Swagger paths on the existing loopback HTTPS origin.
- The initial preparation did not modify an existing database. The later
  owner-authorized local rollout is recorded below.

## Local unshaken_development rollout

- Owner approved the specific local database rollout. A custom-format backup
  was restored successfully into disposable PostgreSQL 17 before upgrade.
- The local target was upgraded from 0003 through 0006. Separate non-superuser
  application and execute-only Discard roles were created. Their credentials
  are in the user's private runtime file and are not repository contents.
- Local backend readiness, HTTPS Swagger/OpenAPI and Google login start passed.
  Browser sign-in, CSRF and full Postman lifecycle require the owner to trust
  the new local CA and complete interactive sign-in.

## Local manual verification blocker

- On the owner-approved local target, migrations 0004–0006 completed after a
  backup was restored successfully to disposable PostgreSQL. Separate runtime
  and Discard logins were provisioned without superuser access.
- Through local HTTPS, a synthetic account passed 19 of 20 collection
  requests, including CSRF rejection, template create/edit, full and partial
  workout flows, history and performance. Discard returned HTTP 500.
- PostgreSQL logged a type-resolution error while compiling usc_write_guard.
  The existing database reported 0003 but its installed guard has no function
  search-path setting and uses unqualified row types, unlike frozen 0003 source.
  Treat this as a material security/schema drift and stop database changes
  pending a reviewed correction. Existing user session was not used.
- Caddy Swagger CSP ordering was corrected and the UI visibly loads. The
  collection and code changes must not be merged until the Discard blocker and
  full end-to-end verification are resolved.

## Guard drift correction proposal

- Read-only comparison found two drifted guard definitions at local revision
  0006. Twelve other usc functions, 44 triggers and 171 constraints matched
  a fresh PostgreSQL 17 reference. No existing rows were inspected or changed.
- Draft 0007 restores only the canonical guard definitions after fingerprint,
  ownership, privilege and read-only integrity preflight. Disposable tests
  reproduce the legacy failure and verify successful restricted Discard.
- Await independent review and Tester verification, then present the exact
  target plan for owner approval. Do not apply 0007 to the existing database.
- At implementation commit 7fc5ee5, independent Tester passed 333 tests on
  disposable PostgreSQL 17 with 0007 and no drift. Reviewer found no new
  actionable defects; dedicated terminal and temporary-shadow checks after
  legacy repair remain unverified. Existing local target remains at 0006.
- Owner approved rollout. Additional repaired-legacy terminal and temporary
  shadow checks passed on disposable PostgreSQL. A fresh local backup restored
  successfully before 0007 was applied to unshaken_development. The original
  synthetic failed Discard then returned 200, and all 20 collection requests
  succeeded through local HTTPS with a separate synthetic session. Missing
  CSRF correctly returned 403. These were programmatic collection replays,
  not Postman UI execution; no Google session token was accessed.

## PR #54 review correction checkpoint

- Documented success responses for workout session operations and updated the
  workout API implementation status. Added correlated, bounded workout
  operation and database spans and counters with SDK parentage checks.
- Unavailable target-plan exercises now return the same 404 for foreign and
  unknown IDs before committing history. Targeted tests verify both paths.
- Frozen partial-save semantics retain pending status with a null update
  choice on cancelled template-backed sessions; recovery only applies to
  completed sessions. Regression coverage verifies no candidate is created.
- Windows disposable PostgreSQL 17 verification passed 326 tests through 0006
  with no Alembic drift; the isolated test server was removed. Three upstream
  deprecation warnings remain. Independent review and testing are pending.

## Latest completed milestone

- Implemented issue #46 on feature/46-auth-storage. Revision 0004 adds
  authentication sessions, single-use transactions, and bounded Apple
  credential ciphertext and key-version storage.
- Existing migrations 0001–0003 remain frozen. The upgrade does not rewrite
  legacy identities or workout data.
- Verification uses the repository's disposable PostgreSQL 17 runner.
- PR #49 review follow-up checks transaction expiry at consumption time and
  covers already expired transactions separately from concurrent consumption.

## Next handoff

- Review the #46 pull request before any merge or database rollout.
- Issue #48 owns FastAPI authentication and encryption before persistence.
- Issue #47 is the owner-managed provider and local HTTPS setup.

## Issue #48 in progress

- PR #49 merged into main at 54f02ae and closed #46.
- Feature branch: feature/48-provider-authentication.
- Added the Apple credential encryption primitive and verified its round trip
  and failure handling with synthetic keys. Persistence and the FastAPI
  authentication flows are still pending.
- Real provider browser verification depends on the owner-managed #47 setup.

## Issue #48 implementation milestone

- Added the approved revision 0005, pending Apple encryption, promotion,
  revocation state and bounded cleanup.
- Wired local FastAPI sign-in, session, onboarding, logout, linking and
  notification routes using private runtime settings.
- Signed synthetic Google and Apple fixtures exercise local provider exchanges
  on the disposable PostgreSQL 17 runner. Live browser and provider setup
  remains tracked in #47.

## PR #50 review follow-up

- Signed Apple revocation serializes with pending onboarding and identity writes,
  clears pending credentials and invalidates affected established sessions.
- Login and linking admission enforce short per-source windows. Startup and
  periodic cleanup remove stale rows in bounded batches, with a small additional
  batch during transaction admission.

## Google-only rollout

- PR #50 serves Google sign-in and rejects Apple and linking routes before
  touching auth state or contacting a provider. The active session and
  onboarding boundaries accept only Google.
- The private runtime JSON needs only the origin, Google client ID and Google
  client secret. PR #50 retains Apple code, credential storage, migration 0005,
  source admission and bounded transaction cleanup for the approved rollout.
- Live Google browser verification remains dependent on local setup in #47.

## PR #50 Google rollout review follow-up

- Same-browser session replacement revokes the previous token and issues the
  successor atomically. Sessions in other browsers remain available.
- Expected Google callback failures return to the fixed same-origin
  `/auth/error` page without a query string or provider details.

## Local HTTPS handoff

- `compose.auth.yaml` opts into a loopback Caddy origin on port 8443. It mounts
  the private runtime file only into FastAPI and serves a small static Google
  sign-in verification page.
- The setup guide records Windows and Linux certificate trust steps. Owner
  trust and live Google sign-in remain manual. Use disposable PostgreSQL for
  first verification and leave the existing database and observability stack
  in place.

## PR #50 Tester coverage follow-up

- Added disposable API checks for two-user session and logout isolation,
  idle and absolute expiry, disabled users and concurrent first onboarding.
- The signed Google flow exercises login and logout with a failing telemetry
  span exporter, and checks that both operations attempted export.
- The optional Caddy verifier provisions only its own synthetic PostgreSQL
  database and checks the throttled HTTP response through local HTTPS.

## PR #50 verifier review follow-up

- Verify the published HTTPS source against a measured Docker TCP peer and
  check that caller forwarding input does not change the limit window.
- The disposable verifier reports its project and exits nonzero if cleanup
  fails. It never prints raw Compose output or verification cookie data.

## PR #50 release handoff

- Product Owner approved Windows with Docker Desktop (Linux containers) as the
  current supported development environment. Native Linux host/browser
  verification is deferred and is not a release acceptance requirement.
- The Code Reviewer and Tester reports were accepted and recorded on PR #50.
  Windows and Linux-container disposable PostgreSQL suites each passed 263
  tests; root regression tests passed 22. The live Google browser result remains
  owner-reported and distinct from synthetic checks.
- Setup and authentication architecture docs now describe the supported
  environment and deferred native Linux verification.
- PR #50 is authorized for merge after its applicable release gates. After
  merge, close #47 and #48 and verify #46 remains closed.
- Non-blocking follow-ups are #51 (production-ingress source attribution) and
  #52 (image-removal failure regression). Keep both in Project 5 Backlog.
- The #22 creation scope is independent of provider/search decisions from #21,
  and #3/#4/#14 plus the authentication dependency will be complete after #48.
  Keep #22 not Ready for now: [the canonical exercise API proposal](docs/api/exercises.md)
  still says its #22 path, transport fields and error contract need owner review.
  Do not begin implementation until that contract is approved.
- Project 5 updates remain pending because the authenticated GitHub CLI does
  not have the required `read:project` scope; do not expose credentials.

## Exercise API implementation (#21/#22)

- Approved design published on main at 29ed51c. Combined implementation branch
  feature/21-22-exercise-apis.
- Added private custom creation and ownership-scoped stored search with optional
  bounded read-only ExerciseDB previews. No provider persistence/selection or
  later workout API behavior is included.
- Extended the existing bounded cancellable database executor with private
  transactions, preserving lookup read-only defaults and propagating trace context.
- Added route/operation telemetry, safe native transport filtering, SDK
  counter/histogram/correlation/privacy evidence, and exporter-failure checks.
- Final disposable PostgreSQL 17 suite passed 288 tests through migration 0005
  with no Alembic drift. Root regression suite passed 22 tests; agent-definition
  and whitespace checks passed. Three upstream deprecation warnings remain.
- That milestone excluded the pending workout proposal; the later owner approval
  below now authorizes publishing its reconciled documentation.
- Live vendor/Grafana evidence and native Linux host verification are not claimed.

## Owner-approved API delivery reconciliation

- Owner approved #21-#29 on 2026-11-28. Canonical record:
  docs/architecture/api-delivery-decisions.md. Exercise and workout contracts
  reconcile the attached approval, superseding older proposed exclusions.
- #21/#22 start independently with synthetic provider data and existing Google
  sessions. Minimal real provider ID/name retention remains subject to actual
  rights; it does not block synthetic/local exercise and workout delivery.
- #28/#29 can start against fixtures; integrate with the completed lifecycle.
  #23 follows #22, then #24, then #25/#27, then #26.
- #24 ad-hoc capture/additions fit existing guards only without post-start
  target snapshots. Narrow durable optional-update candidate
  storage requires reviewed successor design/implementation, never frozen edits.
- #26 partial Finish reuses cancelled/Save Partial state; no partial template
  update. Full Finish defaults to no update, personal-source Yes takes explicit
  complete targets and version. Discard remains a privileged backend capability.
- Architecture reconciliation is documentation only; Developer/Reviewer/Tester
  and database rollout follow their separately authorized scope.

## PR #53 approved provider-reference extension

- Retained the #22 implementation and extended #21 with a server-owned replaceable
  provider search/resolve adapter and POST /api/v1/provider-exercises.
- Synthetic providers exercise atomic ID/name-only selection, concurrent UUID
  reuse, classification conflicts, rollback, offline stored access, and session
  revocation during lookup. All optional provider payload columns remain NULL.
- Real ExerciseDB retention remains denied before any detail lookup. No client
  parameter or environment flag grants retention rights.
- Existing schema supports the contract; migrations 0001-0005 remain unchanged.
- Published reconciliation now includes the owner's approved #21-#29 documents;
  runtime implementation in this PR remains limited to #21/#22.
- Windows disposable PostgreSQL 17 verification passed all 295 tests through
  0005 with no drift; the runner removed its container. Root 22 tests, agent
  definitions and whitespace checks passed. Three upstream warnings remain.

## PR #53 search body admission fix

- GET search rejects declared nonzero bodies before reading and stops at the
  first forbidden byte for unknown-length input. It never buffers a full body.
- A 250 ms receive deadline keeps stalled uploads outside DB/provider work.
  Empty-body framing and the shared 422/401 correlation responses are preserved.
- Six focused ASGI tests passed. The complete Windows disposable PostgreSQL 17
  suite passed 301 tests through 0005 with no Alembic drift; its container was
  removed. Agent definition and whitespace checks passed. Three upstream
  deprecation warnings remain.
- Existing services, private settings, migrations and schema were unchanged.

## Issues #23–#27 lifecycle WIP checkpoint

- The interrupted implementation was preserved on
  `feature/23-27-workout-lifecycle` in checkpoint `cb1aa56`, pushed to GitHub,
  and opened as Draft PR #54. No issue was closed and the PR was not merged.
- Migration 0006 remains unreleased. The dedicated Discard executor remains
  execute-only, with no table-read permission. No existing application
  database, browser environment or observability service was touched.
- The merged #22 implementation in PR #53 satisfies the #23 dependency. The
  live issues and the published architecture/contract documents were reviewed.
- Follow-up work now distinguishes `set_already_completed` and
  `workout_already_finished`, documents the session-route safe errors in
  OpenAPI, preserves a committed Finish result as `pending` if optional
  template recovery is unavailable, and does not misreport unexpected
  Discard failures as ordinary conflicts.
- The latest isolated Windows/Docker Desktop run used a fresh disposable
  PostgreSQL 17 container and passed 324 backend tests through migration 0006;
  Alembic reported no drift and removed only that test container. Root
  regression tests passed 22. Three existing Starlette/OpenTelemetry
  deprecation warnings remain. One earlier full run had a single failure in
  `test_template_keeps_repeated_exercise_entries_distinct_and_ordered`; the
  subsequent full run passed.
- Shared API session/CSRF/ownership behavior, lifecycle transaction and
  rollback paths, retry behavior, route telemetry correlation/privacy and
  exporter-failure behavior have synthetic disposable-database coverage.
- **Rate-limit interpretation resolved:** the Product Owner confirmed the
  existing bounded OAuth source-window admission satisfies the shared
  acceptance criterion; no workout-specific limiter or new quota is required.
  The existing five-minute window allows at most 10 attempts per source for
  authentication start/link. No code change was made for this decision.

## Issue #23 API-07 personal template save/edit

- Implemented authenticated complete-plan `POST /api/v1/workout-templates`
  and version-checked `PUT /api/v1/workout-templates/{template_id}` using the
  already merged #22 exercise-creation dependency and existing database guards.
- Saves validate accessible active exercises, complete kind-specific targets,
  order, optional weight/unit pairs and owner scope atomically. New sets use
  the database's 120-second default; clients cannot override rest intervals.
- API coverage verifies reps/duration/cardio, missing versus zero weight,
  incomplete/malformed input, safe ownership, rollback, concurrent stale edits,
  and unchanged snapshots/performance.
- This implementation is part of Draft PR #54 and was verified with the
  complete lifecycle suite recorded above.

## Issues #24–#27 workout lifecycle completion

- #24 template-backed/ad-hoc start, independent snapshots, owner-scoped active
  additions, one-active-workout enforcement, retry/concurrency behavior and
  terminal-state guards are implemented and covered by the disposable suite.
- #25 kind-specific actual validation, atomic/idempotent set completion,
  completion/rest event handling and retry recovery are implemented and covered.
- #27 Save Partial and confirmed Discard preserve the approved history,
  ownership, transaction and least-privilege boundaries; rollback and terminal
  serialization paths are covered.
- #26 full/partial Finish, explicit target-plan template updates, stale-version
  handling and optional-update recovery are implemented. A recovery outage does
  not roll back completed workout history.
- Shared session, CSRF/Origin, safe-error, telemetry privacy/correlation,
  exporter-failure, rollback and OpenAPI behavior are covered by the latest
  disposable PostgreSQL 17 run: 324 backend tests passed with no Alembic drift;
  root regression suite passed 22.
- With the Product Owner's rate-limit interpretation recorded above, Developer
  acceptance is complete. PR #54 is ready for independent Code Reviewer and
  Tester verification; it remains unmerged and no issues were closed.

## Approved #26/#27 architecture handoff

- Owner approved the durable optional-template candidate/recovery successor and
  dedicated least-privilege Discard login on 2026-11-28.
- Replaced on 2026-12-26 by #79. The old design is in Git history, linked from workout
  API and database contracts. Developer may implement this approved scope.
- Preserve migrations 0001-0005, existing PostgreSQL data and running services.
  Administrator grants/migrations on existing targets require separate rollout
  authorization; use disposable PostgreSQL 17 for implementation verification.

## PR #54 independent review and test handoff

- Implementation commit 8b0c3be addresses OpenAPI success and active recovery
  schemas, workout operation/database spans, foreign-exercise safe errors and
  the documented cancelled partial-save status. No migration was added.
- Code Reviewer cleared the corrected implementation at 8b0c3be and posted
  an independent conclusion on PR #54.
- Tester independently passed 326 backend tests on disposable PostgreSQL 17,
  migration 0006 with no Alembic drift, and 22 root regression tests. The
  disposable database was removed. Native Linux host verification is deferred.
- PR #54 awaits owner merge approval. Issues #23-#27 remain open.

## Issues #28/#29 history read milestone

- Added owner-scoped terminal history list/detail and previous performance reads.
  Keyset cursors use terminal/completion timestamps and stable UUID tie-breaks.
- Synthetic completed and saved-partial workouts are produced through the real
  lifecycle API, then verified for ownership, pagination and preserved lb/zero.
- Disposable PostgreSQL 17 suite passed 327 tests through 0006 without drift.
  Existing databases and services were not used.

## History review coverage follow-up

- Added equal-timestamp cursor tie checks, source rename and FK detachment
  against real retained history, and history-route SDK correlation/privacy tests
  with a failing trace exporter.
- Fresh disposable PostgreSQL 17 passed 328 tests, no drift. The runner removed
  only its own disposable server.

## UI: open the app and sign in (#83)

- UI issues #83 to #88 are in Project 5, in build order. Guide: `docs/frontend/README.md`.
- React app added in `frontend/`. Caddy now serves it in place of the old sign-in test page.
- #84: the app sends traces and logs through Caddy to Alloy; Alloy makes the metrics. Grafana Cloud needs settings only (`docs/setup/grafana-cloud.md`), not tried with a real account.
- #85: make, edit and delete templates, pick exercises, and add your own exercise. Start buttons come with #86.
- Next: #86 (do a workout).
- Decided 2026-12-27: the free Open Exercises Dataset for #87, not the ExerciseDB pack. One converter per vendor.
- #86 adds the workout screens: start, log sets, rest, add or remove, finish, discard. Exercises and sets can now
  also be added to a workout started from a template. No database change.
- 2026-12-27: `unshaken_development` was backed up and moved to 0009 with owner approval. The runtime login may
  delete undone sets, exercises and workouts. Host scripts must use 127.0.0.1, because `localhost` hangs.
- #87 adds the exercise library: migration `0010_exercise_equipment` (equipment tables, Neck, five types), a converter,
  an import, `GET /exercises/{id}`, pictures served by Caddy, and the Exercises and How-to screens. The design is
  `docs/design/exercise-library.md`. Not yet done on `unshaken_development`: backup, 0010, grants, import.
- Still open from #87: the old live ExerciseDB endpoints, key and settings are unused and can be removed.
- 2026-12-27: 0010, the import and the pictures are on `unshaken_development` (PRs #93 and #95).
- #96: ten types, ten body parts, seconds for Duration, Profile editing and three basic templates. Migration
  `0011_simple_types` and the second import are done on `unshaken_development` (PR #97, owner approved).
- #88: the History list and past workout screens. No API or database change. This is the last planned screen.
- #99: History by month with best sets and totals, and "Do it again". Small API additions, no database change.
- #101: Light and dark look with waves, centered sign-in. The choice stays on the device. No API or database change.
- #103: History cards take turns between two shades. Styles only.
- #105: Architecture docs rewritten, short and with diagrams.
- #107: Alloy now sends to the owner's Grafana Cloud account (2026-12-28).
- #108: The logging code moved to `libs/` (`telemetry-python`, `telemetry-web`), with no app names in it. The app's names are in
  `backend/app/telemetry.py` and `frontend/src/telemetry.ts`. Docker builds need the `telemetry` folder set in the Compose files.
- #109: Three dashboards: App health, API health, Workout activity (`docs/setup/grafana-dashboards.md`). Added to Grafana Cloud on 2026-12-28; logs, metrics, traces and the log-to-trace button were seen working there.
- #114: One setup guide (`docs/setup/README.md`) and one Windows script (`scripts/setup.ps1`) for a new computer. The app login's
  rights are in `scripts/app-login.sql`. Local Grafana is out of the project; the owner's old containers and data stay until they
  say so. Old setup, decision and review documents and design pictures were deleted; they are in Git history before this change.
  Tested in a separate copy on Windows. Not tested: a real Google sign-in there, the certificate step, and Mac or Linux.
- Still to decide by the owner: a license, before sharing the project.
- #116: Narrow pages (Exercises, how-to, add exercise, finish, profile) are centered on a wide screen. Styles only.
- Hosting design approved 2026-12-29: `docs/design/hosting.md`. UNShaken and WayHall share one Lightsail server. Stories: #118 to #123
  here, and #1 to #3 in AIFrameworkHub. UNShaken is live since 2026-12-29, WayHall since 2026-12-30.
- #118: A list of allowed emails in the private settings file. Sign-in stays off on a real web address without it. No database change.
- #119: The front door and live settings are in `deploy/`, tested with `scripts/verify_front_door.py`. The shared part of the web server's
  settings moved to `local/auth/app.caddy`. #51 was checked on the live server on 2026-12-30: the sign-in limit counts each visitor's own address, and forged addresses don't help.
- #120: GitHub runs all tests on each pull request. After a merge to main it builds two images, marked with the commit
  (`.github/workflows/build.yml`). The server will download them.
- #121: A small `backup` part on the live server copies the database to private storage every night, keeps 14 days and restores with one
  command (`deploy/backup/`). Tested with pretend storage. On the live server a real backup, a full restore and bringing back a deleted test file worked.
- #122: On the live server Alloy also sends the numbers and errors of the server and the database (`observability/alloy/server.alloy`).
  A fourth dashboard and six email alerts are in `observability/`. The dashboard is in Grafana Cloud. The owner chose to add the alerts later.
- Changed by the owner on 2026-12-29: UNShaken goes live first, WayHall later, and WayHall's logs stay out of Grafana.
- #123: `deploy/setup.sh` sets up or updates the server, and `deploy/go-live.md` has the steps. Tested on a temporary Ubuntu 24.04 with a
  restart. The server and the backup storage exist since
  2026-12-29, in Ohio (us-east-2). UNShaken is live there for the owner only. Checked on the real server: sign-in, a refused Google
  account, backup and restore, a restart, closed ports, and the dashboard.
- WayHall runs on the same server since 2026-12-30. A full Stock Lens run used 54% of the server's
  memory at most. The old WayHall server was deleted on 2026-12-30.
- #133: Two firewall rules keep the apps away from the server's own SSH and AWS sign-in (`deploy/firewall/`). Tested on a temporary Ubuntu
  24.04 with restarts. On the live server since 2026-12-30: `deploy/firewall/check.sh` said `OK` for every network.
- #136: `deploy/sign-in.sh open` lets every Google account in, and `closed` goes back to the owner's list. A public Privacy page (`/privacy`)
  says what we keep. Open on the live server since 2026-12-30, tested with a second Google account.
- Bot limits and a license are on hold by the owner.
- WayHall has a door to UNShaken since 2026-12-30.
- #138: The app keeps the email Google proved. The owner, the first email on the list, sees who has registered in Profile > People.
  Live since 2026-12-30.
- #140, #141, #142: The Progress tab: body numbers by day, a chart, units in lb or kg and inches or cm. Design approved by the owner.
  `0013_body_progress` adds one table and three fields. A fifth dashboard, `progress.json`. Live since 2026-12-30.
  At first the API's request log, count and trace step were missing for addresses with a date. The telemetry library now accepts dates too.
- #146: A user can ask to delete their account in Profile. It is disabled, and signing in again brings it back. `0014_deletion_request`
  adds one field. Live since 2026-12-31, together with #147.
- #147: In People the owner searches, sees who asked, opens a person and deletes them for good. `scripts/app-login.sql` gives the app
  the right to delete people. Still to decide by the owner: how long old versions stay in the backup storage. Live since 2026-12-31.
  The owner tried both parts there with a second Google account.
- #150: A button in GitHub updates the live app after the owner approves (`.github/workflows/update-live.yml`, `deploy/update-button.md`).
  Set up in AWS and GitHub, and first used on the live server on 2026-12-31. That run had no database change, so that part is
  tested only with a pretend server. The owner checked the open ports and WayHall afterwards. Overview: `docs/architecture/deployment.md`.
- #154, #155, #156, #157: Designs approved together by the owner on 2027-01-01. Exercise details in "Add exercises"; my own template
  order (`0015_template_order` adds one field); the next workout card, worked out from history; a summary after Finish with Copy text, also
  in History. Not live yet: the owner starts the update. Left for later: Skip, and an "Include in next workout" switch. #158 is backlog only.
- #163: Rest timer sound, vibration and closing by itself, approved by the owner on 2027-01-01. Web app only. Limits are in the web app README.
- Next: UNShaken's "How it works" page in WayHall. Later: email alerts. The AI coach waits for the owner.
