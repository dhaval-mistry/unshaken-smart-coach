# Observability

It tells us if the app is healthy, what broke, and why.

```mermaid
flowchart LR
    R[React app] -->|through Caddy| L[Alloy: clean and sort]
    A[FastAPI] --> L
    L -->|logs, metrics, traces| Q[Grafana Cloud]
```

| Signal | Answers | Example |
|---|---|---|
| Logs | What happened? | Saving a set failed |
| Metrics | How many, how fast? | 95% of requests are under 100 ms |
| Traces | Where was the time spent? | App → API → database |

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

## Where it goes

We use Grafana Cloud since 2026-12-28. It is optional and off until you turn it on. Only Alloy runs on your computer.
To send the data somewhere else later, change one file: `observability/alloy/export.alloy`. The app stays the same.

To set it up and find logs, see [Grafana Cloud setup](../setup/grafana-cloud.md).
To see if all is well, use the [three dashboards](../setup/grafana-dashboards.md).

## Rules the owner approved

- Never send names, emails, workout values, tokens or database text.
- Alloy keeps only known values from the React app. From the API it removes only a few secret fields, so the API code must never send private data.
- If Alloy or Grafana is off, the app still works. Those records may be lost.
- Only our own app and API send logs. We do not collect Docker or PostgreSQL logs.
- The Grafana Cloud token stays in the private `.env` file. Only Alloy uses it.

Alerts and Docker or PostgreSQL logs need a new decision.

## Reusable logging library

The code that sends the data is in `libs/`, apart from the app. Another project can use it.

```mermaid
flowchart LR
    B[FastAPI] --> BN[backend/app/telemetry.py: our names] --> P[libs/telemetry-python] --> L[Alloy]
    R[React app] --> RN[frontend/src/telemetry.ts: our names] --> W[libs/telemetry-web] --> L
```

- A new API address or action: add its name in `backend/app/telemetry.py`. A test reminds you about addresses.
- A new error reason: add it there too, or it shows as "other". A test reminds you.
- A new app screen or address: add it to the lists in `observability/alloy/config.alloy`.
- How it works, and how to reuse it: [library guide](../../libs/README.md).

Approved by the owner on 2026-11-02.
