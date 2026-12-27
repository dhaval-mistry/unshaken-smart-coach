# Send logs, metrics and traces to Grafana Cloud

Only settings change. The app and the API keep sending to Alloy.

```mermaid
flowchart LR
    R[React app] --> L[Alloy]
    A[FastAPI] --> L
    L -->|export.local.alloy| G[Local Grafana]
    L -->|export.cloud.alloy| Q[Grafana Cloud]
```

## Steps

1. In Grafana Cloud, open your stack and choose **OpenTelemetry > Configure**. Create a token there.
2. Put the three values in your private `.env` file. Never commit them.

   ```dotenv
   GRAFANA_CLOUD_OTLP_ENDPOINT=https://otlp-gateway-<your-region>.grafana.net/otlp
   GRAFANA_CLOUD_INSTANCE_ID=<number>
   GRAFANA_CLOUD_TOKEN=<token>
   ```

3. Start Alloy with the cloud file:

   ```powershell
   docker compose -f compose.yaml -f compose.cloud.yaml --profile observability up -d --no-deps alloy
   ```

4. In Grafana Cloud, choose **Dashboards > Import** and pick `observability/grafana/provisioning/dashboards/app.json`. Choose your own metrics and logs sources at the top.

To go back to local Grafana, start all of it again:

```powershell
docker compose --profile observability up -d
```

## Good to know

- Signals go to one place at a time: local or cloud.
- The local Mimir, Loki, Tempo and Grafana are not needed while you use the cloud.
- Tested with a fake cloud address, not yet with a real Grafana Cloud account.
