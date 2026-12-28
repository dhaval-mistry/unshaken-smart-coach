# Code map

```mermaid
flowchart LR
    R[frontend] -->|HTTPS| A[backend/app/api]
    A --> D[backend/app/db] --> P[(PostgreSQL)]
    A --> S[backend/app/auth]
    A --> T[backend/app/telemetry] --> L[observability]
```

## Folder responsibilities

| Folder | What goes there |
|---|---|
| `frontend/` | React screens and their tests |
| `backend/app/api/` | API addresses. Checks who you are and what you sent |
| `backend/app/db/` | Tables, and reading and saving exercises, templates and workouts |
| `backend/app/auth/` | Google sign-in and sessions, with their database work |
| `backend/app/telemetry/` | Logs, metrics and traces from Python |
| `backend/app/exercise_import.py` | Loads the free exercise set, run by hand |
| `backend/migrations/` | Database changes, in order |
| `backend/tests/` | Backend tests |
| `observability/` | Settings for Alloy, Grafana and its stores |
| `local/auth/` | Caddy settings for local HTTPS |
| `scripts/`, `tests/` | Project helpers and their tests |
| `docs/` | These pages |

## Rules

- The app never talks to the database directly. Only the API does.
- Never put a secret in `frontend/`. Anyone can read it there.
- Telemetry must never change or stop what the user is doing.
- When a rule or a screen changes, update its page and diagram in the same pull request.
