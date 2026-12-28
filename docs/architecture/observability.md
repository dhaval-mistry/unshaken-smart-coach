# Observability

It tells us if the app is healthy, what broke, and why.

```mermaid
flowchart LR
    R[React app] -->|through Caddy| L[Alloy: clean and sort]
    A[FastAPI] --> L
    L -->|logs, metrics, traces| Q[Grafana Cloud]
    L -.->|or| G[Local Grafana]
```

| Signal | Answers | Example | Kept in local Grafana |
|---|---|---|---|
| Logs | What happened? | Saving a set failed | 3 days |
| Metrics | How many, how fast? | 95% of requests are under 100 ms | 3 days |
| Traces | Where was the time spent? | App → API → database | 1 day |

One request has one trace ID. It joins the app, the API and the database, so you can go from an error to its cause:

```mermaid
sequenceDiagram
    participant R as React app
    participant A as FastAPI
    participant D as PostgreSQL
    R->>A: Log a set (trace ID)
    A->>D: Save (same trace ID)
    D-->>A: Done
    A-->>R: Saved
```

## Cloud or local

We use Grafana Cloud since 2026-12-28. Alloy sends to one place at a time. Only a settings file changes, never the app.

| | Local Grafana | Grafana Cloud |
|---|---|---|
| Settings file | `export.local.alloy` | `export.cloud.alloy` |
| Containers we need | Alloy, Loki, Mimir, Tempo, Grafana | Only Alloy |
| State | Works, kept as a spare | In use |

To set it up, find logs, or switch back, see [Grafana Cloud setup](../setup/grafana-cloud.md).

## Rules the owner approved

- Never send names, emails, workout values, tokens or database text.
- Alloy keeps only known values from the React app. From the API it removes only a few secret fields, so the API code must never send private data.
- If Alloy or Grafana is off, the app still works. Those records may be lost.
- Only our own app and API send logs. We do not collect Docker or PostgreSQL logs.
- The Grafana Cloud token stays in the private `.env` file. Only Alloy reads it.
- The local stores have no backup. They are for development only.

Alerts and Docker or PostgreSQL logs need a new decision.

## Shared Python package

`backend/app/telemetry/` is used by the API, and is ready for scripts. It starts once, and has helpers for logs, metrics and traces.
For the React side, see the [frontend guide](../frontend/README.md#logs-metrics-and-traces).

To run and check it, see [observability setup](../setup/observability.md). Approved by the owner on 2026-11-02.
