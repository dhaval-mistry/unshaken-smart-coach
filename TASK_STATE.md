# Task state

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

## Issues #23–#27 partial lifecycle implementation

- Feature branch `feature/23-27-workout-lifecycle` still contains incomplete,
  uncommitted template/session routes, candidate migration 0006 and tests.
  Do not treat the branch as ready for review or apply its migration to an
  existing database. Recovery, role security, contracts, telemetry and broader
  regression coverage remain incomplete.
- The #27 Discard commit-time failure is resolved in the unreleased 0006
  successor: it forces only the three named deferred session constraints
  immediate inside the protected Discard function. The restricted executor
  remains limited to function execution; it receives no table-read grant.
- Disposable PostgreSQL 17 verification passed all 305 tests through 0006,
  including the restricted-role Discard API call through commit; Alembic
  reported no drift and removed its disposable server. `git diff --check`
  passed. The existing browser, development database and observability
  services were not used.
- The Discard fix has not been committed or published, and no PR is open.

## Issue #23 API-07 personal template save/edit

- Implemented authenticated complete-plan `POST /api/v1/workout-templates`
  and version-checked `PUT /api/v1/workout-templates/{template_id}` using the
  already merged #22 exercise-creation dependency and existing database guards.
- Saves validate accessible active exercises, complete kind-specific targets,
  order, optional weight/unit pairs and owner scope atomically. New sets use
  the database's 120-second default; clients cannot override rest intervals.
- Added API coverage for reps/duration/cardio, missing versus zero weight,
  incomplete/malformed input and safe ownership, rollback after an injected
  failure, concurrent stale edits, and unchanged snapshots/performance.
- Disposable PostgreSQL 17 verification passed 317 tests through 0006 with no
  Alembic drift; the test server was removed. `git diff --check` passed.
- All work remains uncommitted on `feature/23-27-workout-lifecycle`; prior
  #27 Discard changes and other in-progress stories were preserved. No existing
  database, browser environment or observability service was used.

## Approved #26/#27 architecture handoff

- Owner approved the durable optional-template candidate/recovery successor and
  dedicated least-privilege Discard login on 2026-11-28.
- Canonical design: docs/database/workout-api-recovery.md, linked from workout
  API and database contracts. Developer may implement this approved scope.
- Preserve migrations 0001-0005, existing PostgreSQL data and running services.
  Administrator grants/migrations on existing targets require separate rollout
  authorization; use disposable PostgreSQL 17 for implementation verification.
