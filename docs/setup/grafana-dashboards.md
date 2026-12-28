# Grafana dashboards

Three pages that answer three questions.

```mermaid
flowchart TB
    Q1[Does the web app work well?] --> D1[App health]
    Q2[Which API calls fail or are slow?] --> D2[API health]
    Q3[Is anyone training?] --> D3[Workout activity]
```

| Dashboard | What you see | File |
|---|---|---|
| **App health** | Requests from the web app, failures, speed, app errors | `app.json` |
| **API health** | Calls, problems and why, slowest calls | `api.json` |
| **Workout activity** | Workouts started, finished and cancelled, and sets logged | `workouts.json` |

They never show names, emails, exercises, weights or reps.

## Add them to Grafana Cloud

Do this once for each file in `observability/grafana/provisioning/dashboards/`.

1. Open your Grafana and choose **Dashboards > New > Import**.
2. Upload the file and choose **Import**.
3. At the top of the dashboard, set **Logs** to the source that ends with `-logs`.
   For **App health**, also set **Metrics** to the source that ends with `-prom`.
4. Save the dashboard.

Local Grafana adds them by itself.

## When something is red

```mermaid
flowchart LR
    A[Problems is above 0] --> B[See why calls failed] --> C[Open the log line at the bottom] --> D[Copy its trace ID] --> E[Find the slow or broken step in Explore]
```

"Not signed in", "no workout in progress" and "a workout is already in progress" are normal answers, so they are not counted as problems.

## Good to know

- Change the time at the top right. Grafana Cloud's free plan keeps about 14 days.
- **Workouts cancelled** counts both saved and thrown away workouts.
- If the connection drops and the app tries again, one workout or set can be counted twice.
- To change a dashboard for good, change its file here too, so it is not lost.
