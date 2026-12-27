# Local workout API manual testing

This plan is prepared for the existing Windows Docker Desktop setup. It does
not apply migrations or create credentials. Back up the local database and
review the exact migration plan before approving a change to an existing target.
Do not use `docker compose down -v`.

## Migration

From the repository root, start the existing PostgreSQL service and inspect
the nonsecret database target:

```powershell
docker compose up -d --wait postgres
docker compose run --rm --no-deps backend unshaken-db plan
```

Confirm the reported database and revisions with the owner. After explicit
approval for that exact target, run:

```powershell
docker compose run --rm --no-deps backend unshaken-db upgrade --approve-target TOKEN_FROM_PLAN
```

Run the plan again and confirm it reports `0009_template_delete`
and no pending revisions. The database CLI does not create the Discard or
template-delete login.

## Discard role preparation

Have the database administrator inspect the target's existing roles and PUBLIC
privileges first. On the approved target, after migration, provision the role
in an interactive administrator `psql` session. Substitute the actual
database identifier in the CONNECT grant. Do not place the password in a SQL
file, shell history, image or repository.

```sql
CREATE ROLE usc_discard_executor LOGIN NOINHERIT NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS;
GRANT CONNECT ON DATABASE your_database TO usc_discard_executor;
GRANT USAGE ON SCHEMA public TO usc_discard_executor;
GRANT EXECUTE ON FUNCTION public.usc_discard_active_session(uuid,uuid,boolean) TO usc_discard_executor;
\password usc_discard_executor
```

If the role already exists, inspect its attributes, membership and grants;
do not recreate or alter it blindly. Audit inherited PUBLIC privileges and
callable definer functions. Confirm the normal writer cannot execute Discard
or assume this role and the executor has no table privileges. Apply any
privilege changes only after reviewing their impact on other applications.
The exact checks and security boundary are in
[the approved recovery design](../database/workout-api-recovery.md).

Provide `DATABASE_DISCARD_URL` privately to FastAPI using the same host, port
and database as its main connection, the `usc_discard_executor` login, and a
URL-encoded password. The base Compose configuration does not currently pass
this variable to the container. An owner-managed local Compose override can
pass it at runtime:

```yaml
services:
  backend:
    environment:
      DATABASE_DISCARD_URL: ${DATABASE_DISCARD_URL}
```

Keep the populated URL in the process environment or a private runtime secret,
outside the repository and build context. Recreate only the backend with this
override after provisioning and explicit approval. If absent or invalid,
Discard returns `503 discard_unavailable`; other actions remain available.

## Template-delete role preparation

Deleting a personal template uses its own execute-only login, separate from
Discard and from the normal application login. This boundary is a proposal that
the owner approves by merging its pull request. Provisioning an existing
database needs separate approval; see the
[proposed 0009 rollout](migration-0009-rollout.md).

After migration `0009_template_delete` on the approved target, follow the same
precautions as for Discard and run in an interactive administrator session:

```sql
CREATE ROLE usc_template_delete_executor LOGIN NOINHERIT NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS;
GRANT CONNECT ON DATABASE your_database TO usc_template_delete_executor;
GRANT USAGE ON SCHEMA public TO usc_template_delete_executor;
GRANT EXECUTE ON FUNCTION public.usc_delete_personal_template(uuid,uuid) TO usc_template_delete_executor;
\password usc_template_delete_executor
```

If the role already exists, inspect it instead of recreating it. Confirm that
PUBLIC and the normal application login cannot execute the function, that the
application login has no DELETE on `workout_templates`, and that the executor
has no table privileges or role memberships.

Provide `DATABASE_TEMPLATE_DELETE_URL` privately with the same host, port and
database as the main connection, the `usc_template_delete_executor` login and
a URL-encoded password. `compose.auth.yaml` passes this variable and
`DATABASE_DISCARD_URL` to the backend. Without that overlay, add it to the
private override:

```yaml
services:
  backend:
    environment:
      DATABASE_TEMPLATE_DELETE_URL: ${DATABASE_TEMPLATE_DELETE_URL}
```

Recreate only the backend after setting it. If the URL, login, grant or
function is missing, deleting a template returns `503 database_unavailable`
and leaves the plan in place. Other actions remain available. The backend never
falls back to a stronger login.

## HTTPS, Swagger, and Postman

Follow [local browser authentication](backend.md#local-browser-authentication)
to run Caddy and sign in via `https://localhost:8443`. Caddy forwards
`/api/v1/*`, `/docs` and `/openapi.json` to FastAPI. Open Swagger at
`https://localhost:8443/docs`. For mutations supply the session CSRF token
and same-origin header. Postman supplies these after **Get session**.

Import [the Postman collection](workout-lifecycle.postman_collection.json).
After browser sign-in, use Postman's cookie manager to supply the session
cookie for `localhost` privately; never export a populated collection or
share the cookie. Trust the local Caddy CA in Postman. Run **Get session** to
populate the session-bound CSRF token. The collection sends the exact Origin
and CSRF header on mutations. **Update preferred weight unit** changes the
signed-in account, so use a test account or skip it. **Get session and CSRF**
then shows the new preference. Saved workout units stay as recorded.
Set IDs from responses in collection variables;
choose active category and body-part IDs from the lookup requests. Create an
independently authored reps exercise, create a template, start, inspect the
active set ID, complete it, finish, and read history and previous performance.
Use **Browse stored exercises** for an unfiltered page and **Filter stored
exercises** for a category, body part and source combination. Run the filter
again after creating the sample custom exercise to see that exercise in results.
Use a second workout to exercise partial Save or confirmed Discard. Requests
use synthetic names and values; the collection contains no credentials.
After creating a template, run **List saved templates** and **Read saved
template** to see its summary and ordered plan. The included template update
uses expected version 1 for the newly created template. Use the version from
the detail response for subsequent edits.

### Planned rest

**Create template** sends `rest_seconds: 90` and **Update template** sends 60.
Run **Read saved template** after each to see the stored value. Then try:

1. Omit `rest_seconds`: the detail response shows 120.
2. Send 0 and then 600: both are accepted.
3. Send -1, 601, 30.5 or `"30"`: each returns `422` and the plan is unchanged.
4. Start a workout, then edit the template's rest. **Get active and first set**
   still shows the rest captured at the start.

### Delete a template

Run **Delete template** after the history requests. It returns `204` with no
body, and **Read deleted template** then returns `404`. Repeating the delete
also returns `404`, as do shared samples and other users' templates. Removing
the CSRF header returns `403`. Run **History detail** again before starting
another workout: the finished workout keeps its plan snapshot and results. A
`503` means the template-delete login above is not ready.

Real ExerciseDB preview is on-demand. Selection currently returns
`409 provider_retention_not_permitted` unless a provider adapter has verified
retention rights. Synthetic adapter selection is covered by automated tests.
