# Local setup

Start with the [fresh-machine setup guide](fresh-machine.md) for the complete
local backend, Google sign-in, PostgreSQL, HTTPS and API testing. The guides
below provide more detailed reference material:

1. [Install Docker](docker.md).
2. [Start PostgreSQL in Docker](postgresql.md).
3. [Load the free exercises and pictures](../design/exercise-library.md#set-it-up). The older [ExerciseDB access](exercisedb.md) is no longer needed.
4. [Prepare the backend development environment](backend.md).
5. Optionally, [install pgAdmin and connect to PostgreSQL](pgadmin.md).

Team members using Codex or Claude Code can also configure the
[reusable development agents](development-agents.md).

The [observability setup guide](observability.md) describes the optional local
Grafana, Alloy, Mimir, Loki and Tempo stack and its verification limits.

The FastAPI backend runs either on the host or as a hardened local Compose
service. See [backend setup](backend.md#run-the-api-in-docker) for image,
startup, health, telemetry, and explicit migration commands.

Before coding, follow the [developer reading path](../README.md) and review the
relevant designs in the [architecture index](../architecture/README.md).

The backend guide documents both runtime choices and the shared database tools.
For the React app, see the [frontend guide](../frontend/README.md).
To use Grafana Cloud, see [Grafana Cloud setup](grafana-cloud.md) and the [dashboards](grafana-dashboards.md).
