# The live server

One server runs UNShaken and WayHall. See the [hosting design](../docs/design/hosting.md) for the whole plan.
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
| [front-door/compose.yaml](front-door/compose.yaml) | Opens ports 80 and 443, and makes one network for each app |
| [front-door/Caddyfile](front-door/Caddyfile) | Sends each web address to its app, and gets the HTTPS certificates |
| [compose.live.yaml](compose.live.yaml) | Changes UNShaken for the server: no open ports, less memory, small logs |
| [web.Caddyfile](web.Caddyfile) | UNShaken's own web server, behind the front door |

## Good to know

- The web addresses are in a private `.env` file on the server. An app without an address stays closed.
- WayHall can't reach UNShaken or its database, because they share no network.
- Each part has a memory limit, so one app can't take everything.
- The sign-in limit counts the visitor's real address. The front door replaces any address a visitor claims.
- In GoDaddy, add only an **A** record. With an AAAA record, Docker may hide visitors' real addresses.

## Test it on your computer

```powershell
uv run --no-project python scripts/verify_front_door.py
```

It takes about a minute. It starts a separate copy with made-up data, checks who can reach what, and removes it.
It can't test real HTTPS certificates. That happens on the server.
