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
| [#84](https://github.com/dhaval-mistry/unshaken-smart-coach/issues/84) | Logs, metrics and traces | Built |
| [#85](https://github.com/dhaval-mistry/unshaken-smart-coach/issues/85) | Workout templates | Built |
| [#86](https://github.com/dhaval-mistry/unshaken-smart-coach/issues/86) | Do a workout | Built |
| [#87](https://github.com/dhaval-mistry/unshaken-smart-coach/issues/87) | Exercise pictures and demos | Planned |
| [#88](https://github.com/dhaval-mistry/unshaken-smart-coach/issues/88) | History and profile | Planned |

## Where things are

| Folder in `frontend/src` | What goes there |
|---|---|
| `api/` | All calls to our API. Screens never call `fetch` directly |
| `pages/` | One file per screen |
| `templates/` | Parts of the template editor. `plan.ts` turns typed text into what the API needs |
| `workout/` | Parts of the workout screen. `log.ts` holds its small rules |
| `components/` | Shared parts, such as the menu |
| `session.tsx` | Who is signed in, and the shared way to load and save |
| `telemetry/` | What we send to Grafana |
| `styles.css` | All colors and sizes |

Tests sit beside the code they check.

## Load and save

- To load a screen, use `useLoad`. It gives you the data, or a problem to show with `<Status>`.
- To save, use `send` from `useSession`. It adds the security proof, and still works after signing in again in another tab.
- A failed save never clears what the person typed.
- Weights keep the unit they were typed in. Distance is stored in meters and shown in miles or kilometers.

## Do a workout

```mermaid
flowchart LR
    S[Start] --> L[Log a set] --> R[Rest] --> L
    L --> F[Finish] --> K[Sets not done are removed] --> D[Saved]
```

- Every logged set is saved at once. Close the app, and **Resume** brings the workout back with the rest that is left.
- The boxes start with the plan. A set without a plan copies the set before it.
- "Update my template" changes only the sets done today. Everything else in the template stays.
- If the template was edited during the workout, the update is not offered.
- Changes are sent one after another. If the workout changed somewhere else, the screen loads the newest.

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
- Never put a secret or an API key in the frontend. Anyone can read it there.

## Logs, metrics and traces

```mermaid
flowchart LR
    R[React app] -->|traces and logs| C[Caddy] --> L[Alloy]
    A[FastAPI] --> L
    L -->|counts app requests| L
    L --> G[Local Grafana]
    L -.settings only.-> Q[Grafana Cloud]
```

| You want to know | Where in Grafana |
|---|---|
| Is the app healthy? | Dashboard **UNShaken app** |
| What broke? | **App problems** in the same dashboard |
| Why did it break? | Open the log line, then its trace: app, API, database |

- Every call made through `api/client.ts` is traced.
- For a new screen or API route, add its address to the lists in `observability/alloy/config.alloy`. Until then it shows as "other".
- To record an error you caught yourself, call `recordError(error)`.
- We send the kind of error and its place in the code. We never send names, emails, workout values or error messages.
- Alloy keeps only values it knows, because anyone can post to a web address.
- If Alloy is off, the app works as normal and the records are dropped.
- For the cloud, see [Grafana Cloud setup](../setup/grafana-cloud.md).

## Exercise pictures (planned, #87)

**Decision, 2026-12-27:** use the free [Open Exercises Dataset](https://github.com/laurentwu/open-exercises-dataset), not the ExerciseDB pack. We download it once and host it ourselves.

```mermaid
flowchart LR
    V1[Open Exercises Dataset] --> C1[Converter] --> F[Our own format]
    V2[Another vendor later] -.-> C2[New converter] -.-> F
    F --> I[One import] --> D[(Database and pictures)] --> A[API] --> S[Screens]
```

- **Only the converter knows the vendor.** A new vendor needs one new converter. The database, API and screens stay the same.
- Templates and workouts point to our own exercise ID.
- Screens load pictures from our app, never from the vendor.
- The app shows a credit line, because the [license](https://creativecommons.org/licenses/by/4.0/) asks for it.
- The pictures are AI-made, so we check the common exercises first.
- Two vendors can name one exercise differently. When we switch, we match those names once.
- Lists show a small picture. It stays still for people who turn off motion.
