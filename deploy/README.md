# The live server

One server runs UNShaken and WayHall. See the [hosting design](../docs/design/hosting.md) for the whole plan, and [go live](go-live.md) for the steps.
**Both apps are live:** UNShaken since 2026-12-29, WayHall since 2026-12-30. UNShaken is open only to people on the owner's list.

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
| [update-button.md](update-button.md) | How to update the live app with a button in GitHub, and its one-time setup |
| [update_live.py](update_live.py), [update-server.sh](update-server.sh) | What the button runs: first in GitHub, then on the server |
| [aws/update-button.yaml](aws/update-button.yaml) | The limited AWS permission for the button |
| [sign-in.sh](sign-in.sh) | Opens sign-in to everyone, or closes it to the owner's list |
| [front-door/compose.yaml](front-door/compose.yaml) | Opens ports 80 and 443, and makes one network for each app |
| [front-door/Caddyfile](front-door/Caddyfile) | Sends each web address to its app, and gets the HTTPS certificates |
| [compose.live.yaml](compose.live.yaml) | Changes UNShaken for the server: no open ports, less memory, small logs |
| [web.Caddyfile](web.Caddyfile) | UNShaken's own web server, behind the front door |
| [firewall/](firewall/app-firewall.sh) | Stops the apps from reaching the server's own SSH and AWS sign-in |
| [backup/](backup/backup.sh) | Copies the database to private storage every night, and brings a copy back |

## Good to know

- [GitHub builds the app](../.github/workflows/README.md). The server only downloads it. Use only a commit whose GitHub run is green.
- An app without a web address stays closed.
- WayHall can't reach UNShaken's API or database directly, because they share no network. It can only open the public page, like any visitor.
- If someone breaks into an app, two firewall rules keep them away from the server's own SSH and its AWS sign-in. The rules start before the apps, also after a restart.
- Each part has a memory limit, so one app can't take everything.
- The sign-in limit counts the visitor's real address. The front door replaces any address a visitor claims. Checked on the live server on 2026-12-30.
- In GoDaddy, add only an **A** record. With an AAAA record, Docker may hide visitors' real addresses.

## Who may sign in

| I want | Command on the server |
|---|---|
| Everyone with a Google account | `bash deploy/sign-in.sh open` |
| Only the emails on my list | `bash deploy/sign-in.sh closed` |

To see who has registered, sign in with the first email on the list and open **Profile > People**. There you also see who asked to delete their account, and delete them for good.

After closing, people who joined keep their data, but can't sign in unless they are on the list.

## Private files on the server

| File | Holds |
|---|---|
| `deploy/front-door/.env` | The two web addresses: `UNSHAKEN_ADDRESS` and `WAYHALL_ADDRESS` |
| `.env` in the main folder | UNShaken's own settings and passwords, `UNSHAKEN_VERSION`: the commit to run, and the storage values: `BACKUP_BUCKET`, `BACKUP_KEY_ID`, `BACKUP_KEY_SECRET`, and `BACKUP_REGION` if it isn't `us-east-2` |
| The Google settings file | Google values, allowed emails with yours first, and whether sign-in is open to everyone. User `10001` must own it, or sign-in stays off |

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
- Turn on versioning for the storage. Then a copy deleted by mistake can be brought back.

**Bring back a deleted copy:** the first command shows the old versions. In the second, put the name you need in place of `OLD` and its normal name in place of `NAME`. Keep `.dump` at the end.

- `OLD`: `unshaken-20261230T091444Z-v2026-12-30-091500-000.dump`
- `NAME`: `unshaken-20261230T091444Z.dump`

```bash
docker compose exec backup sh -c 'rclone lsf --s3-versions "store:$BACKUP_BUCKET/database/"'
docker compose exec backup sh -c 'rclone copyto --s3-versions "store:$BACKUP_BUCKET/database/OLD" "store:$BACKUP_BUCKET/database/NAME"'
```

Then run `docker compose exec backup backup restore NAME` the same day. A copy older than 14 days is removed again after the next backup.

**Use the restored database** (here `restored_X`):

1. In `.env`, change the line to `POSTGRES_DB='restored_X'`.
2. Run `bash deploy/setup.sh`. It gives the app its rights and starts it with that database.

The old database stays, so you can go back the same way.

**Missing backup:** later, you get an email when the newest copy is older than 26 hours. Until then, look at the backup's age in Grafana. See [the alerts](../docs/setup/grafana-alerts.md).

## What Grafana gets

- **Numbers** of the server and each part: processor, memory and disk. Also the database's size, its connections and the age of the newest backup.
- **Database log:** the code of an error, and the time and table of a query slower than half a second. Never the query's text or values.
- **Server log:** only errors, such as a part stopped for using too much memory. Never sign-in tries.
- Alloy gets no control of Docker, and no password of the database.
- The full database log stays on the server, in memory, for up to a day: `docker compose exec postgres ls /var/log/database`. It can hold private values. If its 16 MB are full, the database keeps working, but new errors are not logged until the next day.

## Test it on your computer

```powershell
uv run --no-project python scripts/verify_front_door.py
uv run --no-project python scripts/verify_firewall.py
```

The second one checks the firewall rules in half a minute. The first takes about two minutes. It starts a separate copy with made-up data and pretend storage, checks who can reach what, makes and restores a backup, reads what a pretend Grafana gets, and removes it all.
It can't test real HTTPS certificates or the real storage. That happens on the server.
