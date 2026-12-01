# Proposed local migration 0008 rollout

**Completed for the approved local target.** The owner approved this plan for
`unshaken_development` on `unshaken-postgres`. It is a historical record, not
authorization to migrate another database or repeat its role changes.

On 2026-12-01, a new backup was restored successfully into disposable
PostgreSQL 17, then `0008` and the role changes were applied to the approved
target. Readiness and a synthetic authenticated custom-exercise request passed.
No existing user session or observability service was intentionally changed.
After restart, Caddy was reconnected to the owner's existing trusted certificate
volumes; a private local Compose override records those volume names. Two
synthetic verification accounts were created, and one synthetic exercise was
saved, without accessing the owner's Google session.

## Target and pre-rollout evidence

- Container: `unshaken-postgres`, running and healthy at inspection.
- Database: `unshaken_development`; PostgreSQL 17.11; revision
  `0007_restore_workout_guards`.
- Administrative login: `unshaken_developer`. The active non-superuser app
  login is `usc_app_runtime`; confirmed Discard uses `usc_discard_executor`.
- Read-only inspection found no role memberships for `usc_app_runtime` and no
  table-level UPDATE for that role or PUBLIC on either classification table.
  It found direct `UPDATE(id)` grants to `usc_app_runtime` on both
  `public.exercise_categories` and `public.body_parts`, with no PUBLIC column
  UPDATE grants reported. Audit these and other consumers again immediately
  before any change.

## Approved rollout sequence

1. Verify the exact container, database, current revision and role membership
   again. Identify all consumers and direct, inherited and PUBLIC privileges;
   stop if the target or privilege sources differ unexpectedly.
2. Stop only backend and Caddy. Create a private, timestamped PostgreSQL
   custom-format backup and restore it into a separate disposable PostgreSQL 17
   instance. Verify the restored database and revision before continuing.
3. Use the administrative database URL privately to run `unshaken-db plan`.
   Confirm its target and that the sole pending revision is
   `0008_classification_lock`; apply the exact current plan using its target
   token. Migration 0008 creates the owner-held helper and revokes PUBLIC
   EXECUTE transactionally; it does not modify environment-specific roles.
4. If the audit still matches, use a reviewed administrative transaction to
   apply only these role changes:

   ```sql
   BEGIN;
   GRANT EXECUTE ON FUNCTION public.usc_lock_classifications(integer, integer)
     TO usc_app_runtime;
   REVOKE UPDATE (id) ON public.exercise_categories, public.body_parts
     FROM usc_app_runtime;
   COMMIT;
   ```

   Do not change PUBLIC or another role without understanding its other
   consumers. Stop if effective privileges do not match the audit.
5. Verify effective helper EXECUTE, absence of PUBLIC EXECUTE and classification
   UPDATE, unchanged Discard capability, role membership and revision. Restart
   backend and Caddy using the runtime credentials, then check readiness and a
   synthetic custom-exercise flow. Preserve existing sessions and services.

If backup restore, migration, privilege checks or verification fail, stop and
investigate. Do not rerun migrations blindly, downgrade a non-disposable
database, reset volumes, or restore over existing data without a separately
reviewed recovery plan. No credentials belong in the plan or test evidence.
