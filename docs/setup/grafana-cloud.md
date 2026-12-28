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

1. In Grafana Cloud, open your stack and choose **OpenTelemetry > Configure**. Create a token there.
2. Put three values in your private `.env` file. Never commit them.

   ```dotenv
   GRAFANA_CLOUD_OTLP_ENDPOINT=https://otlp-gateway-<your-region>.grafana.net/otlp
   GRAFANA_CLOUD_INSTANCE_ID=<number>
   GRAFANA_CLOUD_TOKEN=<token>
   ```

3. If the API runs in Docker, set `BACKEND_CONTAINER_OTEL_SDK_DISABLED=false` in `.env` and recreate the backend. It is off by default.
4. Start Alloy with the cloud file. Nothing else restarts.

   ```powershell
   docker compose -f compose.yaml -f compose.cloud.yaml --profile observability up -d --no-deps alloy
   ```

5. For the dashboard, choose **Dashboards > Import** and pick `observability/grafana/provisioning/dashboards/app.json`. Choose your own metrics and logs sources at the top.

Use `-f compose.cloud.yaml` every time you recreate Alloy. Without it, Alloy goes back to local Grafana.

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
{service_name="unshaken-backend"} | outcome="error" | http_response_status_code != "401" | (http_route != "/api/v1/workout-sessions/active" or http_response_status_code != "404")
```

To find the cause:

```mermaid
flowchart LR
    E[Open an error log] --> T[Copy its trace ID] --> S[Search it in traces] --> W[See which step failed or was slow]
```

## Go back to local Grafana

```powershell
docker compose --profile observability up -d --no-deps alloy mimir loki tempo grafana
```

## Good to know

- Data goes to one place at a time: local or cloud. Old local data is not copied.
- Local Mimir, Loki, Tempo and Grafana are not needed while you use the cloud.
- If the internet is down, the app still works. Alloy retries for 2 minutes, then drops the data.
- If nothing arrives, look for errors with `docker compose logs alloy`. A `401` means a wrong ID or token.
- Checked on 2026-12-28 with a real account: Grafana Cloud accepted logs, metrics and traces from the app and the API.
