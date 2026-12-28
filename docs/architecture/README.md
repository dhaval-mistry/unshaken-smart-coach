# Architecture overview

UNShaken Smart Coach exposes authenticated workout APIs through FastAPI. In the
local setup, Caddy provides HTTPS, PostgreSQL stores sessions and workout data,
and an optional observability stack collects application telemetry.

```mermaid
flowchart LR
    Client[Browser or Postman] -->|HTTPS on localhost| Proxy[Caddy]
    Proxy --> API[FastAPI]
    API -->|Private sessions and workouts| DB[(PostgreSQL)]
    API -->|Identity verification| Google[Google sign-in]
    Proxy -->|App screens| App[React app]
    Proxy -->|Exercise pictures| Pictures[Pictures folder]
    API -.->|Logs, metrics, traces| Obs[Alloy and Grafana stack]
```

- **Authentication:** Google sign-in creates an application session. The API
  checks ownership for private resources and protects state-changing requests
  with CSRF checks. Apple sign-in and account linking are future work.
- **Exercise and workouts:** The API supports custom exercises, templates,
  workout sessions, history and previous performance. Shared exercises come
  from our own copy of a free set. See the [exercise library](../design/exercise-library.md).
- **Data:** PostgreSQL stores application data with basic rules.
  The app checks requests. Database administration has its own login.
- **Observability:** OpenTelemetry supplies logs, metrics and traces. The local
  stack is optional; telemetry excludes sensitive user data and credentials.

The [React app](../frontend/README.md) is being built screen by screen. AI
coaching, nutrition features and cloud deployment are future work. This page is a map, not a replacement for the approved contracts below.

## Technical deep dives

- [Authentication](authentication.md): identity, sessions and access rules.
- [Exercise API](../api/exercises.md) and [workout API](../api/workouts.md):
  approved endpoint behavior and ownership rules.
- [API delivery decisions](api-delivery-decisions.md): approved scope.
- [Exercise library](../design/exercise-library.md): exercises, equipment and pictures.
- [Database design](../database/design.md): picture, rules and tables.
- [Backend container](backend-container.md): local image and runtime boundaries.
- [Observability](observability.md): signals and local collection design.
- [Other architecture notes](overview.md) and [decision records](../decisions/README.md).

Some detailed documents retain historical implementation-status notes. Use the
current code and [local setup](../setup/README.md) for what can run today, and
preserve the approved technical rules when updating those notes.
