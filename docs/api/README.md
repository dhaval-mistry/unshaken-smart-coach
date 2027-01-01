# The API

The app talks to one API. Try the calls at `https://localhost:8443/docs`, or with [Postman](../setup/workout-manual-testing.md).

```mermaid
flowchart LR
    S[Sign in] --> E[Find exercises] --> T[Make a template] --> W[Do a workout] --> H[See history]
```

| I want to | Call | Details |
|---|---|---|
| Check that it runs | `GET /health/live`, `GET /health/ready` | [Shared rules](foundation.md#health-checks). Only inside Docker |
| **Sign in** | `GET /api/v1/auth/google/start` | [Authentication](../architecture/authentication.md) |
| See who I am | `GET /api/v1/auth/session` | |
| Finish my first sign-in | `GET` and `POST /api/v1/auth/onboarding` | |
| Sign out | `POST /api/v1/auth/logout` | |
| Change my name or unit | `PATCH /api/v1/profile` | |
| Ask to delete my account | `POST /api/v1/profile/delete-request` | [Deleting an account](../architecture/authentication.md#deleting-an-account) |
| See who has registered | `GET /api/v1/people` | Only the owner |
| Delete a person for good | `POST /api/v1/people/{id}/delete` | [Only the owner](../architecture/authentication.md#deleting-an-account) |
| **Fill a form** with types and body parts | `GET /api/v1/exercise-categories`, `GET /api/v1/body-parts` | [Shared rules](foundation.md#lists-for-forms) |
| **Find exercises** | `GET /api/v1/exercises` | [Exercises](exercises.md) |
| See how to do one | `GET /api/v1/exercises/{id}` | |
| See my last times | `GET /api/v1/exercises/{id}/performances` | |
| Add my own | `POST /api/v1/exercises` | |
| **List or open templates** | `GET /api/v1/workout-templates`, and `/{id}` | [Workouts](workouts.md) |
| Add, change or hide a template | `POST`, `PUT /{id}`, `DELETE /{id}` | |
| **Start a workout** | `POST /api/v1/workout-sessions` | |
| Open today's workout | `GET /api/v1/workout-sessions/active` | |
| Add or remove exercises and sets | See the [full list](workouts.md#workout-flow) | |
| Log a set | `POST /api/v1/workout-sessions/{id}/sets/{set_id}/complete` | |
| Finish or cancel | `POST /api/v1/workout-sessions/{id}/finish`, `/cancel` | |
| **See past workouts** | `GET /api/v1/workout-history`, and `/{id}` | |
| **Open my progress** | `GET /api/v1/progress` | [Progress](progress.md) |
| Save units, height and target | `PUT /api/v1/progress/my-body` | |
| Save or delete a day | `PUT` and `DELETE /api/v1/progress/entries/{date}` | |

Two older calls, `GET /api/v1/exercises/search` and `POST /api/v1/provider-exercises`, still exist but the app does not use them.
