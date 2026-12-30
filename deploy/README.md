# The live server

One server runs UNShaken and WayHall. See the [hosting design](../docs/design/hosting.md) for the whole plan, and [go live](go-live.md) for the steps.
**Nothing is live yet.** So far this runs only as a test on your computer.

```mermaid
flowchart LR
    V[Visitor] -->|HTTPS| F[Front door]
    subgraph N1[UNShaken's network]
        U[Web] --> A[API] --> D[(Database)]
    end
    subgraph N2[WayHall's network]
        W[WayHall]
    end
    F --> U
    F --> W
```

| File | What it does |
|---|---|
| [setup.sh](setup.sh) | Sets up the server, or updates it. Safe to run again |
| [front-door/compose.yaml](front-door/compose.yaml) | Opens ports 80 and 443, and makes one network for each app |
| [front-door/Caddyfile](front-door/Caddyfile) | Sends each web address to its app, and gets the HTTPS certificates |
| [compose.live.yaml](compose.live.yaml) | Changes UNShaken for the server: no open ports, less memory, small logs |
| [web.Caddyfile](web.Caddyfile) | UNShaken's own web server, behind the front door |
| [backup/](backup/backup.sh) | Copies the database to private storage every night, and brings a copy back |

## Good to know

- [GitHub builds the app](../.github/workflows/README.md). The server only downloads it. Use only a commit whose GitHub run is green.
- An app without a web address stays closed.
- WayHall can't reach UNShaken's API or database directly, because they share no network. It can only open the public page, like any visitor.
- Each part has a memory limit, so one app can't take everything.
- The sign-in limit counts the visitor's real address. The front door replaces any address a visitor claims.
- In GoDaddy, add only an **A** record. With an AAAA record, Docker may hide visitors' real addresses.

## Private files on the server

| File | Holds |
|---|---|
| `deploy/front-door/.env` | The two web addresses: `UNSHAKEN_ADDRESS` and `WAYHALL_ADDRESS` |
| `.env` in the main folder | UNShaken's own settings and passwords, `UNSHAKEN_VERSION`: the commit to run, and the storage values: `BACKUP_BUCKET`, `BACKUP_KEY_ID`, `BACKUP_KEY_SECRET`, and `BACKUP_REGION` if it isn't `us-west-2` |
| The Google settings file | Google values and allowed emails. User `10001` must own it, or sign-in stays off |

After a change to a Caddyfile, use `docker compose up -d --force-recreate caddy`. A plain `up -d` keeps the old rules.

## Backups

```mermaid
flowchart LR
    D[(Database)] -->|every night, 09:00 UTC| S[Private storage, 14 days]
    S -->|backup restore| N[(New database)]
    S -->|age of the newest copy| G[Grafana]
```

| I want to | Command on the server |
|---|---|
| See the copies | `docker compose exec backup backup list` |
| Make a copy now | `docker compose exec backup backup now` |
| Bring back the newest copy | `docker compose exec backup backup restore` |
| Bring back another copy | `docker compose exec backup backup restore NAME` |

- **Restore never changes the database in use.** It makes a new one and tells you its name.
- **On a new server,** run `backup list` first and restore by NAME. Do it before anyone signs in.
- A database without users is never copied, so an empty one can't replace the good copies.
- A missed night is made up within 15 minutes after the server is back.
- Old copies go only after a new one is saved.
- **Never attach the storage to the server in Lightsail.** Then WayHall could open it too. Only the backup part gets the key.
- Turn on versioning for the storage. In story 123 we test that a deleted copy can really be brought back.

**Use the restored database** (here `restored_X`):

1. Give the app its rights: `docker compose exec -T postgres psql -U ADMIN -d restored_X < scripts/app-login.sql`
2. Only on a new server: set the app login's password, as the top of that file says.
3. Put `restored_X` in `.env`, in `POSTGRES_DB` and `BACKEND_CONTAINER_DATABASE_URL`.
4. Run `docker compose up -d`.

**Missing backup:** you get an email when the newest copy is older than 26 hours. See [the alerts](../docs/setup/grafana-alerts.md).

## What Grafana gets

- **Numbers** of the server and each part: processor, memory and disk. Also the database's size, its connections and the age of the newest backup.
- **Database log:** the code of an error, and the time and table of a query slower than half a second. Never the query's text or values.
- **Server log:** only errors, such as a part stopped for using too much memory. Never sign-in tries.
- Alloy gets no control of Docker, and no password of the database.
- The full database log stays on the server, in memory, for up to a day: `docker compose exec postgres ls /var/log/database`. It can hold private values. If its 16 MB are full, the database keeps working, but new errors are not logged until the next day.

## Test it on your computer

```powershell
uv run --no-project python scripts/verify_front_door.py
```

It takes about two minutes. It starts a separate copy with made-up data and pretend storage, checks who can reach what, makes and restores a backup, reads what a pretend Grafana gets, and removes it all.
It can't test real HTTPS certificates or the real storage. That happens on the server.
