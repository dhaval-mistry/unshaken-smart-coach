# Finish recovery and Discard invocation

**Owner-approved architecture for #26/#27 (2026-11-28).** The product rules in
[the approved delivery record](../architecture/api-delivery-decisions.md) stand.
The owner approved the successor candidate schema and dedicated Discard connection below. This document authorizes no existing-database
migration or privilege change.

## Durable optional target candidate for #26

Use one successor after 0005, with a single table
`workout_template_update_candidates`. Alternatives are in-memory recovery,
which loses the submitted plan on restart, or storing a second mutable copy on
the session, which mixes recovery material into retained workout history.

| Field | Contract |
|---|---|
| session_id | UUID primary key, foreign key to workout_sessions, ON DELETE RESTRICT |
| expected_source_version | Positive integer, equal to the captured personal source version |
| target_plan | Non-null JSON object using the complete #23 target-plan shape |
| request_fingerprint | 32-byte SHA-256 of canonical validated source/version/target candidate |
| created_at | Non-null server timestamptz |

The plan is limited to 256 KiB encoded JSON and the existing bounded #23 shape.
Store decimal measurements canonically, not as binary floats. The fingerprint
compares retry intent; it is neither authentication nor a public identifier.
Owner/source IDs are obtained through the session and not duplicated as mutable
authority on the candidate. The durable outcome remains the existing session's
template_update_status and applied-target fields; add no parallel job-state enum.

Candidate inserts are allowed only for a completed, owned, personal-source
session with template_update_requested=true. Make payload/version/fingerprint/
creation immutable. A deferred consistency guard requires one candidate whenever
a new Yes completion is pending/applied/conflict, and forbids a candidate for No,
ad-hoc, sample or cancelled sessions. Validate the complete plan in trusted service
code and structural/bounds/parent constraints in PostgreSQL. Preserve historical
outcome after a source template or exercise disappears. Keep the candidate with
retained history for deterministic replay; erasure/retention remains its own scope.

### Transactions and recovery

1. Derive the Google user, check Origin/CSRF and validate mode/target_plan. Acquire
   the existing global operation lock before the owned parent lock and any
   template/child locks. Recheck active state, actuals and all-completed condition.
2. No defaults false and records declined for template sources or not_applicable
   for source-free sessions. A personal-source Yes inserts the immutable candidate
   and records completed history plus pending/true in the same commit. Syntax or
   incompatible candidate fields reject before that commit. Actuals never become
   targets implicitly. On rollback neither history transition nor candidate exists.
3. In a separate transaction, acquire the same operation/parent lock order,
   load the stored candidate, then lock the source template. Revalidate ownership,
   captured version, accessible exercises, full plan and D2 compatibility. Apply
   the entire replacement, advance version once and record applied in one commit.
   A stale/deleted/inaccessible source or newly invalid reference records conflict
   without altering completed history or the source. No sample copy is created.
4. Database timeout, cancellation or process failure leaves pending after rollback.
   A repeated Finish by the same owner may invoke the same bounded recovery service. Read-only history/active GETs only report status and never perform recovery writes. Add a
   startup and five-minute bounded recovery pass (maximum 50 pending candidates,
   per-attempt bounded DB timeout) so disconnected clients need no resubmission.
   Recovery uses the main application writer connection, never the Discard one.
   Concurrent workers serialize and skip already-final outcomes. No new queue or
   provider service is required. A failed pass retries on the next cadence.
5. Repeated Finish with unchanged No or the same canonical Yes candidate returns
   the stored result. Conflicting mode/answer/candidate returns 409 finish_conflict.
   Recovery always uses durable data and never replaces it with retry input.

Do not hold locks across external provider requests. Record only bounded pending/
applied/conflict/error outcomes and safe request/trace correlation. Target plans,
fingerprints, identity/session IDs and raw exceptions are excluded from telemetry.

### Migration and validation

Freeze 0001–0005. Upgrade transactionally with bounded locks, creating only the
candidate relation and new guards. Preflight refuses completed Yes sessions with
no durable candidate and reports category counts only, instead of inventing or
backfilling a target plan. Existing normal No/partial history stays unchanged.
Downgrade is disposable-only and refuses populated candidates or dependent state.
Use representative synthetic history for preflight, upgrade, rollback and drift.

Test failure before first commit, between commits, during replacement, after
replacement before response, and on restart. Verify exactly-once version advance,
unchanged actuals/snapshots, stale/deleted source conflict, missing references,
same/different retries, races with edit/Finish/Cancel and failed telemetry export.

## Dedicated trusted Discard caller for #27

Use separate runtime login `usc_discard_executor`, supplied only through
a private `DATABASE_DISCARD_URL`. Use a separate bounded pool (one connection
per backend process, no overflow) owned and closed by FastAPI lifespan. An absent
or unusable setting makes Discard return safe 503 discard_unavailable; other
workout operations still work. Do not fall back to the main writer or owner.

An administrator provisions this role as LOGIN, NOINHERIT, NOSUPERUSER,
NOCREATEDB, NOCREATEROLE, NOREPLICATION and NOBYPASSRLS. It owns no objects and
has only database CONNECT, public schema USAGE and EXECUTE on the exact
`public.usc_discard_active_session(uuid,uuid,boolean)` signature. No table DML,
schema CREATE or membership in writer/migration/function-owner roles. The normal
application writer receives no membership or EXECUTE. Audit inherited PUBLIC
privileges and other callable SECURITY DEFINER functions for additional powers.
Use the existing definer function and ownership gate unchanged; its migration
owner is never an application login credential. Restrict schema creation by
untrusted roles and retain its safe search path and qualified dependencies.

The HTTP boundary authenticates Google, validates CSRF/explicit confirmation,
and resolves safe ownership/status with the normal writer boundary. Release that
read transaction before opening the dedicated Discard transaction to avoid
cross-connection lock inversion. The function rechecks owner, confirmation and
active state under its existing operation/parent locks. Its supplied UUIDs are
trusted backend arguments only; direct client/database-writer IDs are no proof.

Apply bounded lock/statement timeouts before the single qualified function call,
commit once, and return the approved acknowledgement only after commit. A lost
response may lead to the approved safe 404 on retry. Keep no connection-local
authorization flag and reset/rollback or invalidate on failure before pool reuse.
The existing function's transaction-local gate is restored on success/error.

The migration for candidate storage does not create cluster-wide roles, credentials
or runtime grants. Provisioning uses a separate reviewed administrator procedure
with private inputs and signature-specific grant. Existing/shared targets need
owner rollout authorization. Disposable PostgreSQL tests create synthetic roles
and verify that the invoker can only discard the matched confirmed active draft,
cannot directly mutate tables or assume owner/writer roles, and the ordinary
writer cannot invoke/forge Discard. Verify terminal protection, rollback,
simultaneous completion/Finish/Save and reuse after failure.

An alternative is granting execution to the normal writer. It reduces connection
setup but collapses the existing ordinary-writer capability boundary and is not
recommended. Extending a complete database role hierarchy is unnecessary here.

## Approved D1 commit-time validation correction

The #27 implementation exposed an additional PostgreSQL execution-context
boundary. On a fresh disposable PostgreSQL 17 database through the draft 0006,
an execute-only Discard login successfully invokes the definer function but
COMMIT fails with SQLSTATE 42501, permission denied for table exercises.
The failure is in public.usc_validate_database(), line 3, its subtype query.
The queued constraint triggers usc_deferred_session_sets,
usc_deferred_session_exercises and usc_deferred_workout_sessions are initially
deferred. After the function returns, their validation runs under the caller's
identity, which correctly has no table SELECT. The transaction rolls back and
preserves the draft. This is not a missing table grant to the login.

The owner-approved successor correction replaces the Discard function with the same
qualified deletion, confirmation/owner/status checks and gate restoration,
and forces precisely those three public-schema constraint names IMMEDIATE
after deleting the parent and before returning from the SECURITY DEFINER body.
This validates the resulting database while the function's trusted identity
is active. Do not use SET CONSTRAINTS ALL, disable triggers, skip validation,
change ordinary writers' checks or grant table access to the executor. Leave
the named constraints immediate for the rest of this one-operation transaction;
the transaction commits immediately and the setting is transaction-scoped.

In the disposable check, the scoped flush allowed call plus COMMIT to succeed.
The parent disappeared only on success, while the baseline failed commit kept
it. The executor's SELECT privilege on exercises stayed false. The correction
changes no application role or function owner and preserves PUBLIC revocation.
Existing 0001–0005 remain frozen. Place the replacement in the currently
unreleased successor only while its migration is still draft, or a new successor
if that revision has already shipped. Downgrade restores the prior function
definition transactionally under the existing disposable-only policy.

Before merge, add PostgreSQL tests for the dedicated execute-only login's actual
COMMIT with completed and pending draft sets, explicit outer rollback, failure
inside validation, independent unrelated invalid writes, wrong owner, missing
confirmation and terminal protection. Verify pool reuse and no remaining gate,
PUBLIC/writer execution denial, unchanged SELECT/DML privileges and temp-schema
shadowing resistance. Test statement success separately from transaction success.
The owner approved this narrowly scoped definer validation-timing change on 2026-11-28. The dedicated execute-only role and all product approvals remain intact.
