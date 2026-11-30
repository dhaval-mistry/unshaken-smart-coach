# Proposed 0007 guard-definition correction

Status: Solution Architect proposal for owner approval before applying to the
existing local database. Scope is the two drifted guard definitions only.
The application and migration history remain the approved #23–#29 design.

## Read-only findings

On 2026-11-29, the local unshaken_development database reported revision
0006_workout_update_candidates. Its public-schema catalog was compared with a
fresh disposable PostgreSQL 17 database migrated using frozen 0001–0006.

- public.usc_write_guard() differs in body and has no proconfig. The expected
  function sets search_path=pg_catalog,public,pg_temp and qualifies application
  types and relations. The installed body is legacy-like but is not an exact
  whitespace-normalized copy of the current frozen 0001 body. Its provenance
  cannot be inferred from the Alembic version row.
- public.usc_validate_database() also differs in body and has no proconfig.
  The expected function is the qualified 0003 validator with the fixed path.
- The other 12 public usc_ functions matched normalized body, proconfig and
  SECURITY DEFINER status, including the 0006 Discard constraint-flush fix.
- All 44 noninternal triggers and 171 table constraints matched the fresh
  reference definitions. No missing or additional entries were found there.
- The Discard function ACL contained its owner and usc_discard_executor, with
  no PUBLIC execution grant. This does not independently audit every runtime
  role or schema grant.

Only system catalogs were read on the existing database. No user values,
credentials or function parameters were read. The reference container was
removed. This comparison is not evidence that all data, indexes, sequences,
extensions, role grants or non-usc functions are drift-free. Alembic table
metadata drift checks alone do not verify PostgreSQL function bodies.

Observed prosrc SHA-256 fingerprints (raw UTF-8 source bodies):

| Function | Installed drifted body | Canonical 0006 body |
|---|---|---|
| usc_write_guard | 3c6f792fc8058897c1b658af82d5b754e0eb70c1ca3ed8880fd236aaa7eb5ded | f2c2ded99e1bdb3f2263e33e3c5a60c32b2cd77e9a499d2d2a4e652d5f79c4bb |
| usc_validate_database | 2a339f10be0b3231553b968f3f2ed6194eb580098bc840e52c3b342858444ddc | 58b8c3f29c1e795195fefa8ad380f72f43dbf4da1e466be53d603247834592f7 |

## Narrow successor design

Add 0007 after 0006. Freeze 0001–0006. Do not rerun the 0003 upgrade, which
also changes columns and data. Restore precisely the two canonical definitions
from frozen 0003_workout_guards.sql. Keep every other definition, especially
the 0006 Discard function and candidate guards, intact. No role changes, table
grants, row updates, trigger disabling, gate bypasses or history repair belong
to this migration.

Within one transaction and bounded total migration deadline:

1. Require PostgreSQL 17 and revision 0006. Acquire migration and foundation
   operation locks in the established order with bounded lock/statement waits.
   Quiesce application mutation and background recovery before applying. Lock
   the foundation tables and candidate table against writes during inspection
   and DDL. A timeout aborts; do not wait indefinitely or retry blindly.
2. Accept canonical definitions or the exact observed drift fingerprints and
   expected properties above. Reject unknown function bodies, unexpected owner/
   SECURITY DEFINER changes, trigger drift, constraint drift or additional
   discovered security-sensitive definition changes. Report only bounded
   categories/counts and fingerprints. Canonical targets upgrade harmlessly.
3. Verify existing data against every predicate in the desired validator using
   aggregate read-only queries, including effective-kind targets, subtype and
   ownership relationships, template completeness, cancelled-set consistency,
   chronology, sealed snapshots and lineage. A trigger function cannot be
   invoked directly. Do not enqueue validation with dummy UPDATEs, which would
   change timestamps. Abort on any incompatible category; no automatic repair.
4. CREATE OR REPLACE only the two functions with their canonical search path
   and schema qualification. Preserve and verify current owners and ACLs.
   Verify canonical source/properties and unchanged trigger/constraint catalog
   signatures before commit. Do not turn either validator into SECURITY DEFINER.
5. Commit the function correction and version update together. On failure both
   remain unchanged. Normal CLI approval must identify the exact local target
   and current plan. Applying 0007 after it is already current is a no-op.

Downgrade must never reinstall the observed unsafe drift. The canonical guards
are already the intended 0006 state, so a disposable-only metadata downgrade
may retain these same canonical definitions. Document that it does not restore
unknown pre-correction database edits. Follow normal existing-target backup and
rollout authorization rather than inventing credentials or new service roles.

## Required verification before local rollout

- Fresh disposable 0001–0007 upgrade, expected canonical guard signatures,
  preservation of owners/ACLs, candidate storage and Discard flush definition.
- A disposable restore with the observed two-function drift: detect it, correct
  it and verify no application rows, timestamps, snapshots or history changed.
- Reject unknown drift and incompatible-data preflight atomically. Test bounded
  lock failure and repeated upgrade, plus the documented disposable downgrade.
- Exercise normal writer boundaries and execute-only Discard through COMMIT,
  rollback, ownership, terminal history, temporary-schema shadowing, D2 live
  references, cancelled-set rules and the complete synthetic API lifecycle.
- Independent Code Reviewer and Tester verify the resulting commit. After owner
  approves the exact existing-target plan, refresh/verify a recoverable backup,
  pause writers, apply the correction and rerun sanitized lifecycle checks.
  Existing observability services and unrelated databases remain outside scope.
