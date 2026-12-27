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

Run the plan again and confirm it reports `0008_classification_lock`
and no pending revisions. The database CLI does not create the Discard login.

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

To try rest and delete: create a template with `"rest_seconds":90`, read it
back, then run **Delete template**. **Read deleted template** returns `404`,
and your workout history stays the same.

Real ExerciseDB preview is on-demand. Selection currently returns
`409 provider_retention_not_permitted` unless a provider adapter has verified
retention rights. Synthetic adapter selection is covered by automated tests.
