# Shared API rules

Every call follows these rules.

```mermaid
flowchart LR
    R[Request] --> A{Signed in?} -- no --> X1[401]
    A -- yes --> B{A change? Safe origin and token?} -- no --> X2[403]
    B -- yes --> C{Valid input?} -- no --> X3[422]
    C -- yes --> D{Yours?} -- no --> X4[404]
    D -- yes --> E[Answer]
```

- App addresses start with `/api/v1`. Health checks, and the lists for forms, need no sign-in.
- **You are your session cookie.** The API never takes a user ID from the request.
- **Changes need two more things:** the exact `Origin`, and the CSRF token from `GET /api/v1/auth/session`.
- Someone else's data gives the same `404` as data that does not exist.
- Unknown fields are refused, so typing mistakes are not ignored.
- Lists come in pages. Send `next_cursor` back as `cursor` to get the next page.
- Every answer has an `X-Request-ID`. Use it to find the request in the logs. It is not a password.

## Errors

Every error looks the same. It never shows your input, SQL or passwords.

```json
{"error": {"code": "not_found", "message": "The requested resource was not found.", "request_id": "64a96af7-f5cc-49a9-918e-d5cdedcdd65b"}}
```

| Status | Code | Meaning |
|---|---|---|
| `401` | `authentication_required` | Sign in first |
| `403` | `forbidden` | Wrong origin or CSRF token |
| `404` | `not_found` | It does not exist, or it is not yours |
| `405` | `method_not_allowed` | This address does not support that action |
| `409` | Depends on the call | It does not fit what is saved now, such as `active_workout_exists` |
| `422` | `invalid_request`, or a more exact code | The input is wrong or incomplete |
| `429` | `rate_limited` | Too many sign-in tries. Wait a little |
| `500` | `internal_error` | Our mistake. Look in the logs |
| `503` | `database_unavailable` | The database can't be reached |
| `503` | `reference_data_unavailable` | The types or body parts are missing |

Use `code` in the app, and `message` for people.

## Health checks

| Call | Answers | Asks the database? |
|---|---|---|
| `GET /health/live` | `{"status": "alive"}`: the API runs | No, so a slow database never restarts the API |
| `GET /health/ready` | `{"status": "ready"}`: it can read the types and body parts | Yes, for at most 3 seconds |

They answer only inside Docker, not at `https://localhost:8443`:

```powershell
docker compose exec backend python -c "import urllib.request as r; print(r.urlopen('http://127.0.0.1:8000/health/ready').read())"
```

Neither one changes anything, or proves that the newest database update is in.

## Lists for forms

`GET /api/v1/exercise-categories` (types) and `GET /api/v1/body-parts` look the same:

```json
{"items": [{"id": 1, "name": "Barbell", "sort_order": 1}]}
```

- They come from the database, in order. Hidden ones are left out.
- Save the `id`, not the name.
- If one list fails to load, show an error with a retry button. Never make up choices.
- The current choices are in the [exercise library](../design/exercise-library.md#what-you-log).

## In the code

- Address and input checks: `backend/app/api/`. Reading and saving: `backend/app/db/`.
- Database work has a time limit, and always gives its connection back.
- Add a new address to `backend/app/telemetry.py`. Never log input, names, IDs or error text. See [observability](../architecture/observability.md).
