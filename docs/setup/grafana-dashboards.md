# Grafana dashboards

Five pages that answer five questions.

```mermaid
flowchart TB
    Q1[Does the web app work well?] --> D1[App health]
    Q2[Which API calls fail or are slow?] --> D2[API health]
    Q3[Is anyone training?] --> D3[Workout activity]
    Q5[Is the Progress tab used, and does it work?] --> D5[Progress tab]
    Q4[Is the live server healthy?] --> D4[Server and database]
```

| Dashboard | What you see | File |
|---|---|---|
| **App health** | Requests from the web app, failures, speed, app errors | `app.json` |
| **API health** | Calls, problems and why, slowest calls | `api.json` |
| **Workout activity** | Workouts started, finished and cancelled, and sets logged | `workouts.json` |
| **Progress tab** | How often numbers are loaded, saved and deleted, speed, problems | `progress.json` |
| **Server and database** | Processor, memory, disk, backups, database errors and slow queries. Only for the live server | `server.json` |

They never show names, emails, exercises, weights, reps or body numbers.

## Add them to Grafana Cloud

Do this once for each file in `observability/dashboards/`.

1. Open your Grafana and choose **Dashboards > New > Import**.
2. Upload the file and choose **Import**.
3. Check the top of the dashboard. **Logs** should end with `-logs`, and **Metrics** in **App health** and **Progress tab** with `-prom`.

## When something is red

```mermaid
flowchart LR
    A[Problems is above 0] --> B[See why calls failed] --> C[Open the log line at the bottom] --> D["Press the button that ends with -traces"] --> E[See the slow or broken step]
```

"Not signed in", "no workout in progress" and "a workout is already in progress" are normal answers, so they are not counted as problems.

## Good to know

- Change the time at the top right. Grafana Cloud's free plan keeps about 14 days.
- **Times numbers were loaded** also counts Add numbers and My body, and a check just before each save.
- **Workouts cancelled** counts both saved and thrown away workouts.
- If the connection drops and the app tries again, one workout or set can be counted twice.
- To change a dashboard for good, change its file here too, so it is not lost.
