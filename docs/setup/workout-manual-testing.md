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

Run the plan again and confirm it reports `0010_exercise_equipment`
and no pending revisions.

## After upgrading an older database

`0009` and `0010` can't be undone, so take a backup first. Stop the app before upgrading.
A template update still waiting from an old Finish is dropped; its workout is kept.
Then let the normal app login delete a discarded workout and read the equipment list:

```sql
GRANT DELETE ON public.workout_sessions, public.session_exercises, public.session_sets TO usc_runtime;
GRANT SELECT ON public.equipment, public.exercise_equipment TO usc_runtime;
```

To get the exercises and pictures, see [the exercise library](../design/exercise-library.md#set-it-up).

`DATABASE_DISCARD_URL` and the `usc_discard_executor` login are no longer used.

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

The old live ExerciseDB search is not used by the app.
