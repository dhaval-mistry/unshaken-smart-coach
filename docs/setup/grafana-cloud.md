# Send logs, metrics and traces to Grafana Cloud

OpenTelemetry **creates** the data, Alloy **delivers** it, Grafana Cloud **stores and shows** it.

```mermaid
flowchart LR
    subgraph D[Your computer: Docker]
        R[Caddy + React app] --> L[Alloy: holds the token]
        A[FastAPI] --> L
        A --- P[(PostgreSQL)]
    end
    subgraph Q[Grafana Cloud]
        S[Logs, metrics, traces] --> B[Dashboards]
    end
    L -->|encrypted| S
```

## Set it up

Make a free account at [grafana.com](https://grafana.com/auth/sign-up/create-user) first.

1. In Grafana Cloud, open your stack and choose **OpenTelemetry > Configure**. Create a token there.
2. Put three values in your private `.env` file. Never commit them.

   ```dotenv
   GRAFANA_CLOUD_OTLP_ENDPOINT=https://otlp-gateway-<your-region>.grafana.net/otlp
   GRAFANA_CLOUD_INSTANCE_ID=<number>
   GRAFANA_CLOUD_TOKEN=<token>
   ```

3. In the same file, turn it on:

   ```dotenv
   COMPOSE_PROFILES=observability
   BACKEND_CONTAINER_OTEL_SDK_DISABLED=false
   ```

4. Start it:

   ```powershell
   docker compose up -d
   ```

5. Add the [three dashboards](grafana-dashboards.md).

To turn it off, undo step 3 and run `docker compose --profile observability stop alloy`, then `docker compose up -d`.

## Find your data

In Grafana Cloud, open **Explore** and choose a source at the top.

| I want | Source name ends with | Type this |
|---|---|---|
| Web app logs | `-logs` | `{service_name="unshaken-app"}` |
| API logs | `-logs` | `{service_name="unshaken-backend"}` |
| Only API problems | `-logs` | The search below |
| Traces | `-traces` | `{resource.service.name="unshaken-backend"}` |

This leaves out normal answers, such as "not signed in":

```logql
{service_name="unshaken-backend"} | outcome="error" | http_response_status_code != "401" | (http_route != "/api/v1/workout-sessions/active" or http_response_status_code != "404") | failure_category != "active_workout_exists"
```

To find the cause:

```mermaid
flowchart LR
    E[Open an error log] --> T[Press the button that ends with -traces] --> W[See which step failed or was slow]
```

## Good to know

- A free account is enough for this project. Look at your usage in Grafana Cloud now and then.
- If the internet is down, the app still works. Alloy retries for 2 minutes, then drops the data.
- Alloy keeps restarting? One of the three values is empty or wrong. Look with `docker compose logs alloy`.
- If nothing arrives, look for errors with `docker compose logs alloy`. A `401` means a wrong ID or token.
- Checked on 2026-12-28 with a real account: Grafana Cloud accepted logs, metrics and traces from the app and the API.
