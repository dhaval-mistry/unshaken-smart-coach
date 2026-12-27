# Proposed local migration 0009 rollout

**PROPOSED, NOT APPLIED.** Migration `0009_template_delete` has not been applied
to any existing database, and its role has not been created there. Merging the
pull request approves the code and the deletion boundary. It does not authorize
this rollout. The owner must separately approve it for the exact target.

## Target and expected state

These values come from the [0008 rollout record](migration-0008-rollout.md) and
were not rechecked for this plan. Verify them again before any change.

- Container `unshaken-postgres`, database `unshaken_development`, expected
  revision `0008_classification_lock`.
- Administrative login: `unshaken_developer`. The active non-superuser app
  login is `usc_app_runtime`; confirmed Discard uses `usc_discard_executor`.
- `0009` adds one function, `public.usc_delete_personal_template(uuid,uuid)`,
  and revokes PUBLIC EXECUTE. It changes no table data, tables or roles.

## Proposed rollout sequence

1. Verify the container, database, revision and role memberships. Confirm that
   `usc_app_runtime` and PUBLIC have no DELETE on `workout_templates`, and that
   `usc_template_delete_executor` does not exist. Stop if anything differs.
2. Stop only backend and Caddy. Create a private, timestamped PostgreSQL
   custom-format backup and restore it into a separate disposable PostgreSQL 17
   instance. Verify the restored database and revision before continuing.
3. Use the administrative database URL privately to run `unshaken-db plan`.
   Confirm its target and that the sole pending revision is
   `0009_template_delete`; apply that exact plan using its target token.
4. In an interactive administrator `psql` session on the same database, create
   the execute-only login:

   ```sql
   BEGIN;
   CREATE ROLE usc_template_delete_executor LOGIN NOINHERIT NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS;
   GRANT CONNECT ON DATABASE unshaken_development TO usc_template_delete_executor;
   GRANT USAGE ON SCHEMA public TO usc_template_delete_executor;
   GRANT EXECUTE ON FUNCTION public.usc_delete_personal_template(uuid,uuid)
     TO usc_template_delete_executor;
   COMMIT;
   \password usc_template_delete_executor
   ```

   Grant no table access or role membership. Do not grant the function to
   `usc_app_runtime`.
5. Verify that only the function owner and `usc_template_delete_executor` can
   execute the function, that the new login has no table privileges, and that
   the runtime and Discard privileges are unchanged.
6. Set `DATABASE_TEMPLATE_DELETE_URL` privately, using the same host, port and
   database as the app URL. Keep the app on `usc_app_runtime`. Rebuild and
   restart backend and Caddy with the authentication overlay.
7. Check readiness. With a synthetic account, create and delete a template:
   expect `204`, then `404`. Confirm that a synthetic finished workout keeps its
   history. Preserve existing sessions and services.

If backup restore, migration, privilege checks or verification fail, stop and
investigate. Do not rerun migrations blindly, reset volumes, or restore over
existing data without a separately reviewed recovery plan. No credentials
belong in the plan or test evidence.

## Rollback

- **Turn deletion off:** clear `DATABASE_TEMPLATE_DELETE_URL`, recreate the
  backend, then revoke EXECUTE from `usc_template_delete_executor`. Deletion
  returns `503`; everything else keeps working. Leave `0009` installed: its
  downgrade is only for disposable databases.
- **Return to older backend code:** first confirm that no workout has a
  `pending` template update. Older code rejects a saved update that contains
  `rest_seconds` and would leave it pending. Stop new Finish requests while you
  check:

  ```sql
  SELECT count(*) FROM public.workout_template_update_candidates AS c
  JOIN public.workout_sessions AS w ON w.id = c.session_id
  WHERE w.status = 'completed' AND w.template_update_status = 'pending';
  ```

  If the count is not zero, let the current backend finish recovery first. It
  runs at startup and every five minutes.
- Deleted templates can be recovered only from a backup.
