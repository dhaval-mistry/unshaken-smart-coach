# Learn the backend by following a request

These short walkthroughs use the current backend and synthetic examples. Start
with the [fresh-machine guide](../setup/fresh-machine.md), then use the
[workout testing guide](../setup/workout-manual-testing.md) to try the APIs.
Never share your session cookie, CSRF token, passwords, or private user data.

## 1. Follow an authenticated request

Imagine a signed-in user starts an ad-hoc workout named `Practice workout`.
The request is `POST /api/v1/workout-sessions` with this example body:

```json
{"name": "Practice workout"}
```

```mermaid
sequenceDiagram
    participant Browser
    participant API as FastAPI
    participant DB as PostgreSQL
    Browser->>API: Session cookie, Origin, CSRF token and workout name
    API->>API: Check cookie, Origin and CSRF
    API->>DB: Resolve session and user, then start workout
    DB-->>API: Workout ID and status
    API-->>Browser: 201 Created and X-Request-ID
```

Follow the code in this order:

1. [Application entry point](../../backend/app/main.py) registers the routes
   and request middleware. [Middleware](../../backend/app/api/middleware.py)
   creates a new `X-Request-ID` for each request. This ID helps troubleshooting;
   it is not a user identity or a credential.
2. [Authentication routes](../../backend/app/api/authentication.py) start
   Google sign-in, handle the callback and expose the session endpoint. The
   server uses a session cookie; the token for a state-changing request comes
   from the signed-in session. See the
   [authentication design](../architecture/authentication.md) for details.
3. [Workout session routes](../../backend/app/api/workout_sessions.py) check
   the cookie, Origin and CSRF token for a start, then resolve the current user
   in the database transaction. The client does not choose the owner by
   submitting a user ID.
4. [Workout database operations](../../backend/app/db/workout_sessions.py)
   check ownership and save the workout. A second active workout returns a
   conflict instead of silently replacing the first.

Try the `Start ad-hoc workout` request in the
[Postman collection](../setup/workout-lifecycle.postman_collection.json) after
signing in and running **Get session and CSRF**. The collection supplies the CSRF and
Origin headers. Do not paste the returned session details into an issue.

## 2. Understand database migrations

A migration is a versioned change to the database structure or reference data.
The [migration folder](../../backend/migrations/versions) contains the ordered
history; do not edit a migration that may already have been applied. The
[database CLI](../../backend/app/db/cli.py) previews the target and pending
revisions with `unshaken-db plan`. An upgrade requires the token from the
current plan, so it is deliberate rather than a side effect of API startup.

For practice, follow the [fresh-machine guide](../setup/fresh-machine.md) on a
new disposable database. For an existing database, back it up, review the exact
target and plan, and obtain the owner's approval before applying changes. Never
point integration tests at a personal, existing or shared database. The
[disposable verification runner](../../backend/scripts/verify_database.py)
shows how the project creates and tests an isolated PostgreSQL 17 instance.

Read the [database design](../database/design.md) for ownership, history and
guard details. The application runtime login is separate from the administrative
login; confirmed Discard uses a separate restricted capability.

## 3. Trace a workout from plan to history

```mermaid
flowchart LR
    Template[Saved template] --> Start[Start workout]
    AdHoc[Ad-hoc workout] --> Start
    Start --> Sets[Complete sets]
    Sets --> Finish[Finish: completed history]
    Sets --> Partial[Save partial: retained history]
    Start --> Discard[Confirm discard: remove active draft]
```

1. Create a custom exercise and a template, or start an ad-hoc workout. The
   [template routes](../../backend/app/api/workout_templates.py) and
   [template storage](../../backend/app/db/workout_templates.py) show plan
   validation and saving.
2. Complete a set using its returned ID. The
   [session route](../../backend/app/api/workout_sessions.py) delegates to the
   [database operations](../../backend/app/db/workout_sessions.py); repeat
   requests are handled without resetting the recorded rest event.
3. Finish the workout, or save completed work as a partial workout. Finishing
   can also request a template update; committed workout history is retained
   even if that later update needs recovery. A confirmed Discard is separate
   and applies only to an eligible active draft.
4. Read history and previous exercise performance through the
   [history routes](../../backend/app/api/workout_history.py) and
   [history queries](../../backend/app/db/workout_history.py). Snapshots preserve
   the recorded exercise details and original measurement units.

The [workout API contract](../api/workouts.md) and
[Postman collection](../setup/workout-lifecycle.postman_collection.json)
describe the exact request fields and sequence. Use only synthetic names and
values in examples and test evidence.

## 4. Find a request in telemetry

Logs describe events, metrics count or measure operations, and traces connect
timed operations. For example, a workout start creates a request ID in the
response, while the workout route records a bounded operation and database
span. Search by request ID in local logs when diagnosing an error; the ID alone
does not grant access to any account.

Read [request middleware](../../backend/app/api/middleware.py), the
[workout instrumentation](../../backend/app/api/workout_sessions.py), and the
[telemetry allowlists](../../backend/app/telemetry/logging.py). Labels use
approved route and operation names instead of user input. Do not add cookies,
CSRF tokens, query values, workout details or credentials to logs or metrics.

The [observability guide](../setup/observability.md) explains the optional local
Grafana stack. The API can still operate when telemetry export is unavailable;
an observability outage does not mean a request should fail.
