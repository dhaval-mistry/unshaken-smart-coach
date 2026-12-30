# Change the code and run the tests

First [set up the project](README.md). Commands are for PowerShell, from the project folder.

## See your change

```powershell
docker compose up -d --build --wait
```

This rebuilds what you changed in `backend/`, `frontend/` or `libs/`, and restarts it.

## Run the tests

Tests never use your real database. They make a temporary one and remove it.

| I changed | Needs | Command |
|---|---|---|
| Backend | [uv](https://docs.astral.sh/uv/getting-started/installation/) | `cd backend`, then `uv run python scripts/verify_database.py` |
| Backend, no database needed | uv | `cd backend`, then `uv run pytest tests/api tests/telemetry ../libs/telemetry-python/tests -q` |
| Web app | Docker only | The command below |
| Docker files, dashboards or scripts | uv | `uv run --no-project python -m unittest discover -s tests` |
| `local/auth/` | uv and Docker | `uv run --no-project python scripts/verify_auth_proxy.py`, and the next one |
| `deploy/` | uv and Docker | `uv run --no-project python scripts/verify_front_door.py`, then the same with `verify_firewall.py` |

```powershell
docker run --rm -v "${PWD}/frontend:/app" -v "${PWD}/libs:/libs:ro" -v unshaken-web-modules:/app/node_modules -w /app node:24-alpine sh -c "npm ci && npm run check && npm test"
```

## Change the database

```mermaid
flowchart LR
    A[Change schema.py] --> B[Add a migration] --> C[Run the tests] --> D[Run setup.ps1] --> E[It shows the update and asks you]
```

- Tables are described in `backend/app/db/schema.py` and in the [database design](../database/design.md).
- Migrations are in `backend/migrations/versions/`. Never edit one that is already in `main`. Add a new one.
- A new table the app writes to also needs a line in `scripts/app-login.sql`.
- The app never changes tables by itself when it starts.

**Back up first,** if you care about the data:

```powershell
docker compose exec postgres sh -c 'pg_dump -U $POSTGRES_USER -Fc $POSTGRES_DB > /tmp/backup.dump'
docker compose cp postgres:/tmp/backup.dump "$env:USERPROFILE\.unshaken\backup.dump"
```

**Test the backup** before you trust it. This puts it in a second, temporary database, and then removes that one:

```powershell
docker compose exec postgres sh -c 'createdb -U $POSTGRES_USER restore_test && pg_restore -U $POSTGRES_USER -d restore_test --exit-on-error /tmp/backup.dump && echo The backup is good; dropdb -U $POSTGRES_USER restore_test'
```

Then remove the copy inside the container. It holds real data:

```powershell
docker compose exec postgres rm /tmp/backup.dump
```

To go back to a backup, use the same `pg_restore` with a new, empty database, and put its name in `.env`.

**Look inside** the database:

```powershell
docker compose exec postgres sh -c 'psql -U $POSTGRES_USER -d $POSTGRES_DB'
```

Try `\dt` for the tables, `SELECT name FROM body_parts;` and `\q` to leave. You can also use pgAdmin with
`127.0.0.1`, port `5432`, and the values in your `.env`.

## Send your change

1. Read the issue and the [project rules](../../AGENTS.md).
2. Work on a branch, and keep the change small.
3. Update the page and diagram that describe what you changed.
4. Open a pull request. Say what you tested.

Never commit `.env`, passwords, tokens or real people's data.
