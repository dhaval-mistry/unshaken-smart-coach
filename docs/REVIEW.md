# Documentation review guide

Use this guide to review the documentation before approving PR #60. Reading
times are estimates; follow the deeper links only when you need more detail.

## Recommended reading order

| Read | Time | What you will learn |
|---|---:|---|
| [Project README](../README.md) | 3 min | What works today, what is planned and how the parts connect. |
| [Architecture overview](architecture/README.md) | 5 min | How the browser, FastAPI, PostgreSQL, Google, Caddy and telemetry interact. |
| [Documentation home](README.md) | 2 min | Where to find setup, learning material and the approved contracts. |
| [Fresh-machine setup](setup/fresh-machine.md) | 15–20 min | How to configure and start a local development environment safely. |
| [Contributor walkthroughs](learning/README.md) | 15–20 min | Follow real code for authentication, migrations, workouts and telemetry. |
| [Manual workout testing](setup/workout-manual-testing.md) | 8–10 min | Sign in, use CSRF, create and update templates, and test workout flows. |

For deeper questions, see the [authentication design](architecture/authentication.md),
[exercise API](api/exercises.md), [workout API](api/workouts.md),
[database design](database/design.md), and [observability design](architecture/observability.md).
These documents contain approved technical details and historical decisions;
they are reference material, not required first reading.

## Classmate setup checklist

Use [fresh-machine setup](setup/fresh-machine.md) for full commands and exact
role grants. These steps are for a new local database, not an existing volume.

| Step | Requirement and action | Expected result |
|---|---|---|
| 1. Tools | Install Git and Docker Desktop on Windows, or Docker Engine and Compose on Linux. Optional: uv/Python 3.12 for host development and Postman for its collection. | `git --version`, `docker version` and `docker compose version` work; Docker's server is running. |
| 2. Source | Clone the repository and enter its folder. Check ports 5432 and 8443 are available and that `unshaken-postgres` is not an unrelated container. | The repository and its Compose files are present; no existing container is removed. |
| 3. Private settings | Create `.env` from `.env.example` only if absent. Set the new database name, administrator and password, and the container database URL. Keep secrets private. | `docker compose config --quiet` succeeds without displaying settings. |
| 4. Database | Start PostgreSQL, build the backend and inspect the migration plan. For the intended new database, apply the plan using its displayed token. | PostgreSQL is healthy; the plan reports `0009_template_delete` and no pending migrations. |
| 5. Roles | Create separate runtime, restricted Discard and restricted template-delete logins, grant the documented privileges, and set the three private connection URLs. | Runtime has helper EXECUTE but no classification UPDATE; Discard and template deletion each use a separate login. Administration remains separate. |
| 6. Google | Create a Google OAuth Web client, register `https://localhost:8443/api/v1/auth/google/callback`, add a test user if needed, and populate the private authentication JSON. | The client ID and secret stay outside Git; the file path is set in the shell. |
| 7. HTTPS and app | Start backend and Caddy with the authentication overlay. Export and inspect the public Caddy root certificate, then trust it using the platform instructions. | `https://localhost:8443` opens without a certificate warning; Google sign-in and onboarding can be completed. |
| 8. API testing | Open [Swagger](https://localhost:8443/docs), or import the [Postman collection](setup/workout-lifecycle.postman_collection.json). Follow the [manual guide](setup/workout-manual-testing.md) for the session cookie and CSRF token. | Authenticated requests work; a missing CSRF token is rejected. Template and workout requests can be run with custom exercise data. |
| 9. Optional telemetry | Set private Grafana credentials and start the optional observability profile. Enable backend export if desired. | Grafana opens at `http://127.0.0.1:3000`; the API also works with telemetry disabled. |

Do not delete database volumes to resolve a setup problem. Existing databases
require a backup, reviewed target and separate owner approval before migration.

## Configuration at a glance

The [full settings table](setup/fresh-machine.md#2-configure-private-values)
explains the values and URL encoding. Never share populated files, cookies,
tokens, connection strings or screenshots containing them.

- **Required for the new local database:** `POSTGRES_DB`, `POSTGRES_USER`,
  `POSTGRES_PASSWORD`, and `BACKEND_CONTAINER_DATABASE_URL` in private `.env`.
  The administrator URL is used for migration; switch to the runtime URL for
  normal application use.
- **Required for Google sign-in:** `USC_LOCAL_AUTH_FILE` in the shell, pointing
  to private JSON containing `origin`, `google_client_id` and
  `google_client_secret`. Linux may also set `USC_AUTH_BACKEND_USER` as shown
  in the guide. A Google OAuth Web client and permitted test account are needed.
- **Required for confirmed Discard:** `DATABASE_DISCARD_URL` with the separate
  restricted login. `DATABASE_URL` is needed only for host-run Python commands.
- **Required for personal template deletion:** `DATABASE_TEMPLATE_DELETE_URL`
  with its own restricted login. Without it, only template deletion returns `503`.
- **Optional:** `EXERCISE_DB_API_KEY` for live preview;
  `GRAFANA_ADMIN_USER` and `GRAFANA_ADMIN_PASSWORD` for Grafana;
  `BACKEND_CONTAINER_OTEL_SDK_DISABLED=false` to export backend telemetry;
  port overrides when the defaults conflict. ExerciseDB reference storage
  remains disabled until the applicable subscription permits it.

## Verification and limitations

- **Verified:** isolated PostgreSQL 17 migration through `0008` and 337 backend
  tests, including protected classification locks; local links and headings;
  an isolated Compose/Caddy HTTPS test after `0008`, including synthetic Google
  sign-in start, forwarded-header protection and rate limiting.
- **Previously verified on the owner's local environment:** Google sign-in
  and programmatic replay of 20 workout collection requests after migration
  `0007`. This was not Postman's user interface.
- **Not yet verified end to end:** every step of the written fresh-machine
  procedure, native Linux host/browser setup, real Google
  onboarding on a new machine, and running the collection in Postman's UI.
- Mermaid diagrams were reviewed as text, but no Mermaid renderer was available
  for an automated rendering check. Please check their appearance in GitHub.
- The owner-approved migration `0008` was applied to the owner's local database
  after a restore-verified backup. See the
  [rollout record](setup/migration-0008-rollout.md). Other existing databases
  still require their own target-specific approval before migration.
- Migration `0009` for template deletion has not been applied to any existing
  database. Its [rollout plan](setup/migration-0009-rollout.md) is a proposal.
- The optional startup helper has been evaluated but not implemented; the
  documented manual commands are the current approach. Frontend work is paused.
