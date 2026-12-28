# Backend container

The API runs in one small, locked-down Docker container.

```mermaid
flowchart LR
    B[Browser] -->|localhost:8443| C[Caddy]
    subgraph one shared network
        C --> A[FastAPI]
    end
    A --> P[(postgres:5432)]
    A -.-> L[alloy:4318]
```

| Rule | Why |
|---|---|
| Runs as a normal user, with read-only files | A break-in can do less |
| Reachable only from this computer | Nothing is open to the network |
| Limits: 1 CPU, 512 MB memory | It can't slow down the computer |
| Fixed Python and package versions | Every build is the same |
| Refuses to start without a real database address | No silent mistakes |
| Health check asks only "are you alive?" | A slow database does not restart the API |
| Telemetry is off unless turned on in `.env` | The app never depends on it |

## Database changes are never automatic

```mermaid
flowchart LR
    A[Show the plan] --> B[Owner approves] --> C[Run the change]
```

Starting the API never changes the database. Someone runs the change by hand, with the approval code from the plan:

```powershell
docker compose run --rm --no-deps backend unshaken-db plan
docker compose run --rm --no-deps backend unshaken-db upgrade --approve-target <code from the plan>
```

Never run `docker compose down -v`. It deletes your data.

To run it, see [run the API in Docker](../setup/backend.md#run-the-api-in-docker). For a new computer, see [fresh-machine setup](../setup/fresh-machine.md). Approved by the owner on 2026-11-13.
