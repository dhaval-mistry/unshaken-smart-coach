# Fresh-machine setup

This guide starts the current backend locally on Windows with Docker Desktop or
Linux with Docker Engine and Compose. It creates a new PostgreSQL 17 database,
uses Google sign-in and serves the API through local HTTPS. Parts of this setup
have been verified on Windows Docker Desktop; the complete fresh-machine
workflow and native Linux commands have not been verified end to end. Never use
these instructions to reset an existing database. For an existing volume,
first identify its owner and take a
restore-tested backup; review and approve its exact migration plan separately.

## 1. Install and clone

Install Git, Docker Desktop (Windows) or Docker Engine and the Compose plugin
(Linux), and optionally [uv](https://docs.astral.sh/uv/getting-started/installation/)
with Python 3.12 for backend development. Install Postman if you want to use
the collection. Start Docker and run:

```text
git clone https://github.com/dhaval-mistry/unshaken-smart-coach.git
cd unshaken-smart-coach
docker version
docker compose version
```

Use Compose 2.24.4 or newer. Choose free local ports 5432, 8443, and, for
optional Grafana, 3000 and 4318. The Compose PostgreSQL container has the
fixed name `unshaken-postgres`: inspect any container with that name before
starting; do not remove or reuse someone else's container or data.

## 2. Configure private values

Copy `.env.example` to `.env` **only if `.env` does not already exist**:

```powershell
# Windows PowerShell
if (-not (Test-Path .env)) { Copy-Item .env.example .env }
```

```bash
# Linux
test -e .env || cp .env.example .env
chmod 600 .env
```

Edit `.env` privately. Never commit it, print resolved Compose configuration,
or share connection strings. For a **new** empty volume choose your own values:

| Setting | Needed for | What to set |
|---|---|---|
| `POSTGRES_DB`, `POSTGRES_USER`, `POSTGRES_PASSWORD` | Database initialization | Database name, administrator login and private password. Defaults for name/login are in `.env.example`; password must be set. |
| `BACKEND_CONTAINER_DATABASE_URL` | Backend and migration commands | `postgresql://USER:ENCODED_PASSWORD@postgres:5432/DATABASE`. Initially use the administrator; switch to the runtime user in step 4. |
| `DATABASE_DISCARD_URL` | Confirmed Discard | Same database and host, using `usc_discard_executor`, set after step 4. The auth overlay forwards it. |
| `DATABASE_TEMPLATE_DELETE_URL` | Personal template deletion | Same database and host, using `usc_template_delete_executor`, set after step 4. The auth overlay forwards it. Without it, only template deletion returns `503`. |
| `USC_LOCAL_AUTH_FILE` | Google login | Path to the private JSON file in step 5; set in your shell. |
| `EXERCISE_DB_API_KEY` | Optional live exercise preview | Leave blank when not using ExerciseDB. Stored search and custom exercises do not require it. |
| `GRAFANA_ADMIN_USER`, `GRAFANA_ADMIN_PASSWORD` | Optional Grafana | Choose private credentials before first start. |
| `BACKEND_CONTAINER_OTEL_SDK_DISABLED` | Optional telemetry | Defaults to `true`; set `false` only when using the optional observability stack. |
| `POSTGRES_PORT`, `GRAFANA_PORT`, `ALLOY_OTLP_PORT` | Optional port overrides | Change only if needed before initial startup. |

Percent-encode special characters in URL usernames/passwords. `DATABASE_URL`
in `.env` is used for host Python commands; container commands use
`BACKEND_CONTAINER_DATABASE_URL`. For host development, set `DATABASE_URL` to
the runtime login using `127.0.0.1` and the published PostgreSQL port. Values
in `.env.example` are placeholders, not credentials. Changing `POSTGRES_*`
later does not change an already initialized database or password.

## 3. Start PostgreSQL and migrate

Confirm `BACKEND_CONTAINER_DATABASE_URL` currently identifies the new database
and administrator. From the repository root:

```text
docker compose config --quiet
docker compose up -d --wait postgres
docker compose build backend
docker compose run --rm --no-deps backend unshaken-db plan
```

Read the printed host, database and pending migrations. On a fresh database
the revision is `base`. Only for the intended new target, use the token from
that exact plan:

```text
docker compose run --rm --no-deps backend unshaken-db upgrade --approve-target TOKEN_FROM_PLAN
docker compose run --rm --no-deps backend unshaken-db plan
```

The second plan should report `0009_template_delete` with no pending
migrations. A migration is an explicit operation; startup does not migrate.
If a plan shows an unexpected target or revision, stop and investigate.

## 4. Create separate runtime, Discard and template-delete logins

These steps use the classification-lock correction merged in
[PR #62](https://github.com/dhaval-mistry/unshaken-smart-coach/pull/62) and
require migration `0008`. The template-delete login requires `0009`.

Only on the new database initialized above, open an interactive administrator
session. The quoted command uses the container's private initialization
settings without displaying them:

```text
docker compose exec postgres sh -c 'exec psql -X -v ON_ERROR_STOP=1 -U "$POSTGRES_USER" -d "$POSTGRES_DB"'
```

In `psql`, run the following. Replace `your_database` with the exact database
identifier chosen above. Do not run this blindly on an existing database or if
the roles already exist. Preserve the administrator for future migrations.
The protected classification function acquires the API's row locks without
granting the runtime login permission to update classification records.

```sql
CREATE ROLE usc_runtime LOGIN NOINHERIT NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS;
CREATE ROLE usc_discard_executor LOGIN NOINHERIT NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS;
CREATE ROLE usc_template_delete_executor LOGIN NOINHERIT NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS;
GRANT CONNECT ON DATABASE your_database
  TO usc_runtime, usc_discard_executor, usc_template_delete_executor;
GRANT USAGE ON SCHEMA public
  TO usc_runtime, usc_discard_executor, usc_template_delete_executor;
GRANT SELECT ON ALL TABLES IN SCHEMA public TO usc_runtime;
GRANT EXECUTE ON FUNCTION public.usc_lock_classifications(integer, integer)
  TO usc_runtime;
GRANT INSERT, UPDATE ON public.users, public.user_identities, public.exercises,
  public.provider_exercises, public.custom_exercises, public.workout_templates,
  public.template_exercises, public.template_sets, public.workout_sessions,
  public.workout_template_update_candidates, public.session_exercises,
  public.session_sets, public.auth_sessions, public.auth_transactions,
  public.auth_source_windows, public.apple_revocation_credentials,
  public.apple_onboarding_credentials, public.apple_revoked_proofs TO usc_runtime;
GRANT DELETE ON public.template_exercises, public.auth_transactions,
  public.auth_source_windows, public.apple_onboarding_credentials TO usc_runtime;
GRANT EXECUTE ON FUNCTION public.usc_discard_active_session(uuid,uuid,boolean)
  TO usc_discard_executor;
GRANT EXECUTE ON FUNCTION public.usc_delete_personal_template(uuid,uuid)
  TO usc_template_delete_executor;
\password usc_runtime
\password usc_discard_executor
\password usc_template_delete_executor
\q
```

Enter three different private passwords when prompted. The runtime user must
not be a member of either executor role or be able to execute their functions;
the executors must have no table privileges.
Audit inherited `PUBLIC` privileges on an existing cluster before any grant;
see [the Discard security boundary](../database/workout-api-recovery.md).
For future migrations, temporarily supply the administrator URL privately to
the migration command, then restore the runtime URL before starting the app.

In `.env`, change `BACKEND_CONTAINER_DATABASE_URL` to use `usc_runtime`, and
set `DATABASE_DISCARD_URL` to the same host, port and database with login
`usc_discard_executor`. Set `DATABASE_TEMPLATE_DELETE_URL` the same way with
login `usc_template_delete_executor`. Use the three passwords you just set,
URL-encoded. All three URLs use `postgres:5432` inside Compose. Do not use the administrator URL as
the normal app connection.

## 5. Configure Google and local HTTPS

Create a Google OAuth **Web application** client in Google Cloud. Register this
exact authorized redirect URI:

```text
https://localhost:8443/api/v1/auth/google/callback
```

Leave JavaScript origins empty. If the consent screen is in Testing, add your
Google account as a test user. Save the client ID and secret privately.

Create a private copy of [authentication.local.example.json](authentication.local.example.json)
outside the repository. Keep `origin` as `https://localhost:8443`; replace only
the Google client ID and secret. Do not enable Apple for this local setup.

```powershell
# Windows PowerShell
$privateDir = Join-Path $env:USERPROFILE '.unshaken'
New-Item -ItemType Directory -Force -Path $privateDir | Out-Null
$env:USC_LOCAL_AUTH_FILE = Join-Path $privateDir 'authentication.local.json'
if (-not (Test-Path $env:USC_LOCAL_AUTH_FILE)) { Copy-Item docs/setup/authentication.local.example.json $env:USC_LOCAL_AUTH_FILE }
```

```bash
# Linux
mkdir -p "$HOME/.unshaken"
chmod 700 "$HOME/.unshaken"
export USC_LOCAL_AUTH_FILE="$HOME/.unshaken/authentication.local.json"
test -e "$USC_LOCAL_AUTH_FILE" || cp docs/setup/authentication.local.example.json "$USC_LOCAL_AUTH_FILE"
chmod 600 "$USC_LOCAL_AUTH_FILE"
export USC_AUTH_BACKEND_USER="$(id -u):$(id -g)"
```

Edit the private JSON locally. Set the shell variables again in each new
terminal. Start only the backend and Caddy, leaving the database running:

```text
docker compose -f compose.yaml -f compose.auth.yaml up -d --no-deps --build --wait backend
docker compose -f compose.yaml -f compose.auth.yaml up -d --no-deps --force-recreate caddy
```

The auth overlay publishes HTTPS on loopback only. Export the **public** Caddy
root certificate and inspect it before deciding to trust it:

```powershell
# Windows: current-user trust store
$ca = Join-Path $env:USERPROFILE '.unshaken\unshaken-local-auth-root.crt'
docker compose -f compose.yaml -f compose.auth.yaml cp caddy:/data/caddy/pki/authorities/local/root.crt "$ca"
certutil -dump "$ca"
certutil -user -addstore Root "$ca"
```

```bash
# Debian/Ubuntu: system trust store
ca="$HOME/.unshaken/unshaken-local-auth-root.crt"
docker compose -f compose.yaml -f compose.auth.yaml cp caddy:/data/caddy/pki/authorities/local/root.crt "$ca"
openssl x509 -in "$ca" -noout -subject -fingerprint -sha256
sudo install -m 0644 "$ca" /usr/local/share/ca-certificates/unshaken-local-auth-root.crt
sudo update-ca-certificates
```

Other Linux distributions and browsers may use a separate trust store; follow
[local browser authentication](backend.md#local-browser-authentication).
Keep the CA private key and named Caddy volume private. Restart the browser if
needed. Visit [https://localhost:8443](https://localhost:8443), sign in with
Google and complete onboarding. Readiness is at
`http://127.0.0.1:8000/health/ready` for the base backend; the auth overlay
replaces that published port. For the overlay check it inside the container:

```text
docker compose -f compose.yaml -f compose.auth.yaml exec backend python -c "import urllib.request; print(urllib.request.urlopen('http://127.0.0.1:8000/health/ready').status)"
```

## 6. Try Swagger and Postman

Open [Swagger](https://localhost:8443/docs) in the signed-in browser. Use
`GET /api/v1/auth/session` to get the current session's CSRF token; mutation
requests require `X-CSRF-Token` and the exact origin `https://localhost:8443`.
Never share the token or session cookie. Browsers normally send Origin on
mutating requests; use the Postman collection if your browser does not.

Import [the workout collection](workout-lifecycle.postman_collection.json) in
Postman, trust the public Caddy CA there, and privately add the signed-in cookie
to Postman's cookie manager for localhost. Run **Get session**, then the
requests in order. The collection supplies Origin and CSRF on writes. See the
[manual workout guide](workout-manual-testing.md#https-swagger-and-postman)
for template creation, updating and deletion, finish, history, partial save and
Discard.
Use custom exercises until your ExerciseDB subscription's retention rights are
confirmed; live provider preview does not grant permission to save references.

## 7. Optional observability and normal stopping

After setting private Grafana credentials, start the optional profile:

```text
docker compose --profile observability up -d --no-deps alloy mimir loki tempo grafana
```

Open `http://127.0.0.1:3000`. To send backend telemetry, set
`BACKEND_CONTAINER_OTEL_SDK_DISABLED=false` in `.env` and recreate the backend
using the commands in step 5. See [observability](observability.md) for checks
and data sources.

To stop the app without deleting data:

```text
docker compose -f compose.yaml -f compose.auth.yaml stop caddy backend
```

Start it later with the commands in step 5. Do not use `docker compose down -v`
or delete volumes as a troubleshooting step. An optional preflight/start helper
could check prerequisites and run these same scoped commands, but should never
silently trust a certificate, migrate data, overwrite secrets or remove volumes.
The documented manual workflow is currently the supported path.

## Validation limits

The original migration plan and temporary SQL grants were exercised against a
new, uniquely named disposable PostgreSQL 17 container on Windows. PR #62's
replacement classification grant and migration were independently tested on
disposable PostgreSQL 17. A separate
isolated Compose test built FastAPI, migrated PostgreSQL through 0008, started
Caddy, and reached the synthetic Google sign-in start through HTTPS on a random
loopback port. It used a synthetic client, a separate database, and a Compose
override to avoid existing container names and ports; it did not verify real
Google sign-in. The test removed its disposable project and image. Targeted API
tests using the earlier runtime role passed template creation and updates,
completed-workout snapshot preservation, and partial-save behavior. This did
not verify the complete fresh Compose/Caddy setup, real Google login, Postman,
or native Linux. A separate history test reached a test-only administrative
delete and was refused by the restricted runtime role. Confirm these remaining
steps in an isolated fresh environment before treating this guide as fully
validated. No existing database or service was modified during these checks.
