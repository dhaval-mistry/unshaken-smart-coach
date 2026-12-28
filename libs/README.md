# Our reusable libraries

Code here knows nothing about workouts, so another project can use it.

```mermaid
flowchart LR
    subgraph App[This app]
        B[backend/app/telemetry.py]
        F[frontend/src/telemetry.ts]
    end
    subgraph Libs[libs]
        P[telemetry-python]
        W[telemetry-web]
    end
    B -->|our names| P --> L[Alloy] --> G[Grafana]
    F -->|our names| W --> L
```

| Folder | For | What it does |
|---|---|---|
| `telemetry-python/` | FastAPI and Python scripts | Logs, metrics and traces |
| `telemetry-web/` | React or any web app | Logs and traces. Alloy makes the metrics |

**The rule:** the app may use a library. A library never uses the app. A test checks this.

## What the app gives, and what the library does

| The app gives its names | The library does the work |
|---|---|
| Service name, such as `shop-api` | Starts and stops sending |
| Addresses, such as `/orders/{order_id}` | Times each request and joins its log and trace |
| Actions, such as `order.save` | Sends only known names. The rest becomes "other" |
| Normal answers, such as "not signed in" | Never breaks the app if Grafana is off |

## Use it in another project: Python

1. Copy `telemetry-python/` and add it: `uv add --editable ./libs/telemetry-python`.
2. Give your names once, then start it:

```python
from contextlib import asynccontextmanager
from uuid import uuid4

from fastapi import FastAPI
from simple_telemetry import Settings, configure, initialize, shutdown, track_request

configure(Settings(
    name="shop",
    services={"shop-api"},
    routes={"/health": None, "/orders/{order_id}": "orders"},  # None: count only, no log
))

@asynccontextmanager
async def lifespan(_app):
    initialize("shop-api")
    yield
    shutdown()

app = FastAPI(lifespan=lifespan)

@app.middleware("http")
async def follow(request, call_next):
    return await track_request(request, call_next, request_id=str(uuid4()),
                               failure_category=lambda _request, status: "none" if status < 400 else "other")
```

It sends to `http://127.0.0.1:4318`. Change that with `OTEL_EXPORTER_OTLP_ENDPOINT`.
To follow your own action, wrap it in `operation_span("order.save")` and add the name to `operations`.

## Use it in another project: web

1. Copy `telemetry-web/` and install the packages listed in its `package.json`.
2. Start it once, and follow each API call:

```ts
import { startRequest, startTelemetry, watchForErrors } from 'simple-telemetry-web'

startTelemetry({ service: 'shop-app', scope: 'shop.app', isNormal: (_route, status) => status === 401 })
watchForErrors()

const request = startRequest('GET', '/orders')
const response = await fetch('/api/orders', { headers: request.headers })
request.end(response.status)
```

It sends to `/telemetry` on your own address. Your web server must pass that on to Alloy.
See how this app finds the folder in `frontend/tsconfig.json` and `frontend/vite.config.ts`.

## Not part of the libraries

`observability/alloy/config.alloy` checks again what the browser sends, so it has this app's addresses in it.
A new project needs its own copy with its own addresses.

## Later

When a second project needs these, move `libs/` to its own repository. Nothing in it has to change.
