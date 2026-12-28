# How the app is built

One page with the whole picture. Each part links to its details.

```mermaid
flowchart LR
    U[Phone or web browser] -->|HTTPS| C[Caddy]
    C -->|screens| R[React app]
    C -->|pictures| P[Pictures folder]
    C -->|/api/v1| A[FastAPI]
    A --> D[(PostgreSQL)]
    A -->|sign-in| G[Google]
    A -.-> L[Alloy]
    C -.->|app logs and traces| L
    L -.->|internet| F[Grafana Cloud]
```

Everything except Grafana Cloud runs in Docker on one computer. The dotted lines are logs, metrics and traces.
The app works without them.

## Screens

```mermaid
flowchart LR
    S[Sign in] --> H[Workouts]
    H --> T[Template] --> W[Do a workout] --> F[Finish]
    H --- E[Exercises]
    H --- Y[History]
    Y -->|Do it again| W
    H --- P[Profile]
```

Light and dark look. Made for a phone first. Details: [frontend guide](../frontend/README.md).

## API

Every address the app uses starts with `/api/v1`. You only see your own data and the shared exercises and templates.

| Part | What you can do | Address |
|---|---|---|
| Sign in | Sign in with Google, first-time welcome, sign out | `/auth/...` |
| Profile | Change your name or pounds/kilograms | `/profile` |
| Exercises | List, search, see how to do one, add your own | `/exercises` |
| Lists | Types and body parts for the forms | `/exercise-categories`, `/body-parts` |
| Templates | List, open, add, change, hide | `/workout-templates` |
| Workout | Start, start again from a past one, log a set, add or remove, finish, cancel | `/workout-sessions` |
| History | Past workouts, and your last times for one exercise | `/workout-history`, `/exercises/{id}/performances` |

Details: [exercises](../api/exercises.md), [workouts](../api/workouts.md),
[shared rules](../api/foundation.md). Try them at `https://localhost:8443/docs`.

## Database

```mermaid
flowchart LR
    U[User] --> T[Template] --> TE[Its exercises] --> TS[Planned sets]
    U --> W[Workout] --> WE[Its exercises] --> WS[Sets you did]
    T -.->|copied at start| W
    X[Exercise] --> TE
    X --> WE
    X --- Q[Type, body part, equipment]
```

- Starting a workout copies the template. Later changes never touch past workouts.
- Deleting a template only hides it.
- The app checks the rules. The database keeps basic ones.

Details: [database design](../database/design.md),
[templates and workouts](../design/workout-and-templates.md),
[exercise library](../design/exercise-library.md).

## More

| I want to know | Read |
|---|---|
| How sign-in stays safe | [Authentication](authentication.md) |
| How logs, metrics and traces work | [Observability](observability.md) |
| How to reuse our logging code | [Library guide](../../libs/README.md) |
| How the API runs in Docker | [Backend container](backend-container.md) |
| Where the code is | [Code map](overview.md) |
| What was approved for the first APIs | [Older decisions](api-delivery-decisions.md) |

**Not built yet:** the AI coach, nutrition, and hosting.
