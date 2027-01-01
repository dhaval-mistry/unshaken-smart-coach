# Documentation

```mermaid
flowchart LR
    A[Set it up] --> B[Learn how it works] --> C[Change something]
```

| I want to | Read |
|---|---|
| Set up the project on my computer | [Setup guide](setup/README.md) |
| Learn how it works, step by step | [Learning guide](learning/README.md) |
| See the whole app on one page | [How the app is built](architecture/README.md) |
| Change the code and run the tests | [Developer guide](setup/develop.md) |
| Work on the screens | [Frontend guide](frontend/README.md) |
| Use the API | [API list](api/README.md), and [try it](setup/workout-manual-testing.md) |
| Understand the database | [Database design](database/design.md) |
| Understand templates and workouts | [One-page picture](design/workout-and-templates.md) |
| See where the app runs on the internet | [Hosting](design/hosting.md), and the [server files](../deploy/README.md) |
| See how a change goes live | [From pull request to live app](architecture/deployment.md) |
| Know where the exercises come from | [Exercise library](design/exercise-library.md) |
| See logs, metrics and traces | [Grafana Cloud](setup/grafana-cloud.md), its [dashboards](setup/grafana-dashboards.md) and [email alerts](setup/grafana-alerts.md) |

Keep each rule in one place, and link to it. When you change a rule, change its page and diagram in the same pull request.
