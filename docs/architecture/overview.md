# Code map

```mermaid
flowchart LR
    R[frontend] -->|HTTPS| A[backend/app/api]
    A --> D[backend/app/db] --> P[(PostgreSQL)]
    A --> S[backend/app/auth]
    A -->|logs, metrics, traces| T[libs/telemetry-python] --> L[observability]
    R -->|logs, traces| W[libs/telemetry-web] --> L
```

## Folder responsibilities

| Folder | What goes there |
|---|---|
| `frontend/` | React screens and their tests |
| `backend/app/api/` | API addresses. Checks who you are and what you sent |
| `backend/app/db/` | Tables, and reading and saving exercises, templates and workouts |
| `backend/app/auth/` | Google sign-in and sessions, with their database work |
| `backend/app/telemetry.py` | The names this API may send in logs, metrics and traces |
| `backend/app/exercise_import.py` | Loads the free exercise set, run by hand |
| `backend/migrations/` | Database changes, in order |
| `backend/tests/` | Backend tests |
| `libs/` | Our reusable libraries. Today: logs, metrics and traces for [Python and web](../../libs/README.md) |
| `observability/` | Settings for Alloy, and the Grafana dashboards |
| `local/auth/` | Caddy settings for local HTTPS |
| `scripts/` | The setup script and project helpers |
| `tests/` | Tests for Docker settings, dashboards and helpers |
| `docs/` | These pages |

## Rules

- The app never talks to the database directly. Only the API does.
- Never put a secret in `frontend/`. Anyone can read it there.
- Code in `libs/` never uses the app. The app gives it names as settings.
- Telemetry must never change or stop what the user is doing.
- When a rule or a screen changes, update its page and diagram in the same pull request.
