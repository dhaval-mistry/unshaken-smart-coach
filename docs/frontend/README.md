# Frontend guide

A React app for phone and web. Simple screens, few words.

```mermaid
flowchart LR
    U[Phone or web browser] -->|https://localhost:8443| C[Caddy]
    C -->|screens| R[React app]
    C -->|/api/v1| A[FastAPI]
    A --> D[(PostgreSQL)]
```

The app and the API share one address, so the sign-in cookie works without extra setup.

## Screens

```mermaid
flowchart LR
    S[Sign in] --> W[Welcome, first time only] --> H
    S --> H[Workouts]
    H --> T[Template] --> E[Edit template]
    T --> L[Log workout] --> F[Finish]
    H --- X[Exercises] --> V[How to do it]
    H --- Y[History] --> Z[One workout]
    H --- P[Profile]
```

| Issue | What it adds | State |
|---|---|---|
| [#83](https://github.com/dhaval-mistry/unshaken-smart-coach/issues/83) | Open the app and sign in | Built |
| [#84](https://github.com/dhaval-mistry/unshaken-smart-coach/issues/84) | Logs, metrics and traces | Planned |
| [#85](https://github.com/dhaval-mistry/unshaken-smart-coach/issues/85) | Workout templates | Planned |
| [#86](https://github.com/dhaval-mistry/unshaken-smart-coach/issues/86) | Do a workout | Planned |
| [#87](https://github.com/dhaval-mistry/unshaken-smart-coach/issues/87) | Exercise pictures and demos | Planned |
| [#88](https://github.com/dhaval-mistry/unshaken-smart-coach/issues/88) | History and profile | Planned |

## Where things are

| Folder in `frontend/src` | What goes there |
|---|---|
| `api/` | All calls to our API. Screens never call `fetch` directly |
| `pages/` | One file per screen |
| `components/` | Shared parts, such as the menu |
| `styles.css` | All colors and sizes |

Tests sit beside the code they check.

## Run it

Set up the local HTTPS stack once with the [backend guide](../setup/backend.md). In each new terminal, point to your private sign-in file:

```powershell
$env:USC_LOCAL_AUTH_FILE = Join-Path $env:USERPROFILE '.unshaken\authentication.local.json'
```

After a frontend change, rebuild and open `https://localhost:8443`:

```powershell
docker compose -f compose.yaml -f compose.auth.yaml up -d --no-deps --build caddy
```

If you normally add your own `-f` file, add it here too.

Node.js is not needed on your computer. To check types, code style and tests, run this from the project folder:

```powershell
docker run --rm -v "${PWD}/frontend:/app" -v unshaken-web-modules:/app/node_modules -w /app node:24-alpine sh -c "npm ci && npm run check && npm test"
```

## Rules

- Design for a phone first, then make it fit the web.
- Buttons and links are at least 44 px tall.
- Every screen has a loading, empty and error message in plain words.
- Never put a secret or an ExerciseDB key in the frontend. Anyone can read it there.

## Logs, metrics and traces (planned, #84)

```mermaid
flowchart LR
    R[React app] -->|OpenTelemetry| C[Caddy] --> L[Alloy]
    A[FastAPI] -->|OpenTelemetry| L
    L --> G[Local Grafana]
    L -.settings only.-> Q[Grafana Cloud]
```

The app sends everything to Alloy, never straight to Grafana Cloud. The cloud token stays on the server, and moving to Grafana Cloud changes Alloy's settings, not the app.

## Exercise pictures (planned, #87)

**Decision, 2026-12-26:** the owner chose the ExerciseDB one-time pack, not the live API. The live API [does not allow saving anything](https://edb-docs.up.railway.app/docs/api-terms-of-use); the pack [does, inside an app](https://exercisedb.io/terms).

```mermaid
flowchart LR
    P[ExerciseDB pack, private folder] -->|import once| D[(Names and steps)]
    P --> G[GIF files]
    D --> A[FastAPI]
    G --> A
    A -->|signed-in users only| R[React app]
```

- The pack has 1,394 exercises, each with one moving GIF. There are no video files.
- **Never commit the pack.** This repository is public, and the license does not allow sharing the raw files.
- Lists show a small GIF. It stays still for people who turn off motion.
