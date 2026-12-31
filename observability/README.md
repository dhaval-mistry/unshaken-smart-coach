# Observability

| Folder | What is in it |
|---|---|
| `alloy/config.alloy` | What Alloy accepts from the app and API, and what it removes |
| `alloy/export.alloy` | Where Alloy sends it: Grafana Cloud |
| `alloy/server.alloy` | Only on the live server: numbers and logs of the server and the database |
| `dashboards/` | Five dashboards to import into Grafana |
| `alerts/` | The email alerts, and made-up numbers that test them |

Read [how it works](../docs/architecture/observability.md), [how to turn it on](../docs/setup/grafana-cloud.md),
[the dashboards](../docs/setup/grafana-dashboards.md) and [the alerts](../docs/setup/grafana-alerts.md).
