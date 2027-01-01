# Frontend guide

A React app for phone and web. Simple screens, few words.

```mermaid
flowchart LR
    U[Phone or web browser] -->|https://localhost:8443| C[Caddy]
    C -->|screens| R[React app]
    C -->|/pictures| P[Pictures folder]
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
    T --> L[Log workout] --> F[Finish] --> M[Summary]
    L --> V
    T --> V
    H --- X[Exercises] --> V[How to do it]
    H --- G[Progress] --> N[Add numbers]
    G --> B[My body]
    H --- Y[History] --> Z[One workout]
    H --- P[Profile]
```

| Issue | What it adds | State |
|---|---|---|
| [#83](https://github.com/dhaval-mistry/unshaken-smart-coach/issues/83) | Open the app and sign in | Built |
| [#84](https://github.com/dhaval-mistry/unshaken-smart-coach/issues/84) | Logs, metrics and traces | Built |
| [#85](https://github.com/dhaval-mistry/unshaken-smart-coach/issues/85) | Workout templates | Built |
| [#86](https://github.com/dhaval-mistry/unshaken-smart-coach/issues/86) | Do a workout | Built |
| [#87](https://github.com/dhaval-mistry/unshaken-smart-coach/issues/87) | Exercise list, pictures and how to do it | Built |
| [#88](https://github.com/dhaval-mistry/unshaken-smart-coach/issues/88) | History and profile | Built |
| [#99](https://github.com/dhaval-mistry/unshaken-smart-coach/issues/99) | History at a glance, do it again | Built |
| [#101](https://github.com/dhaval-mistry/unshaken-smart-coach/issues/101) | Light and dark look | Built |
| [#103](https://github.com/dhaval-mistry/unshaken-smart-coach/issues/103) | Tell past workouts apart | Built |
| [#142](https://github.com/dhaval-mistry/unshaken-smart-coach/issues/142) | Progress: body numbers and a chart | Built |
| [#154](https://github.com/dhaval-mistry/unshaken-smart-coach/issues/154) | Check an exercise before adding it | Built |
| [#157](https://github.com/dhaval-mistry/unshaken-smart-coach/issues/157) | See a workout summary and copy it as text | Built |
| [#155](https://github.com/dhaval-mistry/unshaken-smart-coach/issues/155) | Put my templates in my own order | Built |
| [#156](https://github.com/dhaval-mistry/unshaken-smart-coach/issues/156) | Show my next workout | Built |
| [#163](https://github.com/dhaval-mistry/unshaken-smart-coach/issues/163) | Hear and feel when my rest is over | Built |

## Where things are

| Folder in `frontend/src` | What goes there |
|---|---|
| `api/` | All calls to our API. Screens never call `fetch` directly |
| `pages/` | One file per screen |
| `templates/` | Parts of the template editor, and the exercise search. `plan.ts` turns typed text into what the API needs |
| `workout/` | Parts of the workout screen. `log.ts` holds its small rules |
| `components/` | Shared parts, such as the menu |
| `session.tsx` | Who is signed in, and the shared way to load and save |
| `telemetry.ts` | Our names for the [logging library](../../libs/README.md), which sends to Grafana |
| `styles.css` | All colors and sizes. Each color has a light and a dark value |
| `look.ts` | Light, dark, or same as the device. This device remembers it |

Tests sit beside the code they check.

## Load and save

- To load a screen, use `useLoad`. It gives you the data, or a problem to show with `<Status>`.
- To save, use `send` from `useSession`. It adds the security proof, and still works after signing in again in another tab.
- A failed save never clears what the person typed.
- Weights keep the unit they were typed in. Distance is stored in meters and shown in miles or kilometers.

## My templates in my order

- **Change order** shows dots to drag and arrows. Each move is saved at once.
- If a save fails, the last saved order comes back. If the list changed on another device, the newest list loads.

## Do a workout

```mermaid
flowchart LR
    S[Start] --> L[Log a set] --> R[Rest] --> L
    L --> F[Finish] --> K[Sets not done are removed] --> D[Saved] --> M[Summary]
```

- Every logged set is saved at once. Close the app, and **Resume** brings the workout back with the rest that is left.
- The rest timer beeps at 4, 3, 2 and 1, then plays a longer sound and vibrates. "Rest done" goes away after 5 seconds. Skip makes no sound.
- The speaker button turns the sound off on this device. Phones that can vibrate still do.
- Limits: no vibration on an iPhone, and silent mode may mute the beeps. With the phone locked or another app open, there may be no sound. After opening the app again, sound needs one tap first.
- The boxes start with the plan. A set without a plan copies the set before it.
- "Update my template" changes only the sets done today. Everything else in the template stays.
- If the template was edited during the workout, the update is not offered.
- Changes are sent one after another. If the workout changed somewhere else, the screen loads the newest.

## History

- Newest first, by month. A month shows its number once all of it is loaded.
- Cards take turns between two shades. The shade has no other meaning.
- It shows only the sets you did, and never says "Skipped".
- Best set: the heaviest weight, then the most reps. Without weight: the most reps or the longest time.
- Total: weight × reps for every set. Pounds and kilograms are added up apart.
- **Copy text** copies a workout as plain text, here and on the summary after Finish. The app sends it nowhere.
- "Do it again" starts a new workout with the sets you did. Exercises that are gone are left out. It is not linked to a template.
- Each weight keeps the unit you logged it in.
- Tap an exercise to see how to do it and your last times.

## Run it

[Set up the project](../setup/README.md) once. After a frontend change, rebuild and open `https://localhost:8443`:

```powershell
docker compose up -d --build caddy
```

Node.js is not needed on your computer. To check types, code style and tests, run this from the project folder:

```powershell
docker run --rm -v "${PWD}/frontend:/app" -v "${PWD}/libs:/libs:ro" -v unshaken-web-modules:/app/node_modules -w /app node:24-alpine sh -c "npm ci && npm run check && npm test"
```

## Rules

- Design for a phone first, then make it fit the web.
- Buttons and links are at least 44 px tall.
- Use the named colors in `styles.css`, and try each screen in light and dark.
- Every screen has a loading, empty and error message in plain words.
- Never put a secret or an API key in the frontend. Anyone can read it there.

## Logs, metrics and traces

```mermaid
flowchart LR
    R[React app] -->|traces and logs| C[Caddy] --> L[Alloy]
    A[FastAPI] --> L
    L -->|counts app requests| L
    L --> Q[Grafana Cloud]
```

| You want to know | Where in Grafana |
|---|---|
| Is the app healthy? | Dashboard **App health**. See [all dashboards](../setup/grafana-dashboards.md) |
| What broke? | **App problems** in the same dashboard |
| Why did it break? | Open the log line, then its trace: app, API, database |

- Every call made through `api/client.ts` is traced.
- For a new screen or API route, add its address to the lists in `observability/alloy/config.alloy`. Until then it shows as "other".
- To record an error you caught yourself, call `recordError(error)`.
- We send the kind of error and its place in the code. We never send names, emails, workout values or error messages.
- Alloy keeps only values it knows, because anyone can post to a web address.
- If Alloy is off, the app works as normal and the records are dropped.
- For the cloud, see [Grafana Cloud setup](../setup/grafana-cloud.md).

## Exercise pictures

See [how the exercise library works](../design/exercise-library.md) for where they come from.

- Use `<Tile name picture />` before an exercise name. It shows the first letter when there is no picture.
- Lists show a small still picture. The moving one plays only after a tap on Play.
- Tap an exercise in a template or workout to see how to do it. Back keeps your typed numbers.
- In "Add exercises", the picture or name opens the details, and the plus selects. Back keeps the search, the place in the list and what you selected.
- The "how to do it" page shows a credit line, because the license asks for it.
