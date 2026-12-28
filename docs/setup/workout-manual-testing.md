# Try the API

First [set up the project](README.md), open `https://localhost:8443` and sign in.

## Swagger: quick look

Open `https://localhost:8443/docs` in the same browser. Calls that only read work right away, because your browser is signed in.
Calls that change something also need a CSRF token, so use Postman or the app for those.

## Postman: everything

```mermaid
flowchart LR
    A[Import the collection] --> B[Add your cookie] --> C[Get session and CSRF] --> D[Run the calls in order]
```

1. Import [the collection](workout-lifecycle.postman_collection.json).
2. Trust the certificate: add `.unshaken\local-certificate.crt` from your user folder in **Settings > Certificates**.
3. In your browser, copy the value of the `__Host-unshaken_session` cookie. Add it for `localhost` in Postman's cookie manager.
4. Run **Get session and CSRF**. The collection keeps the token and sends it for you.
5. Run the calls from top to bottom. The collection remembers the new IDs for you.

| Try this | What you should see |
|---|---|
| Make a template with `"rest_seconds": 90`, then read it | The rest is saved |
| Start a workout twice | The second gives `409 active_workout_exists` |
| Log the same set twice | The same answer, and the rest timer does not restart |
| Finish with a set not done | `409 unfinished_sets` |
| Cancel with **save** | Your done sets are in the history |
| Delete the template | Reading it gives `404`. Your history stays |

## Keep it safe

- Your cookie works like a password. Never share it, or export a collection that has it.
- **Update preferred weight unit** changes your real account.
- Use made-up names and values.
