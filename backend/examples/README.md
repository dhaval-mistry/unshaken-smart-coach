# Logging examples

Two tiny programs that send made-up logs, metrics and traces. They use no database.

First turn on [Grafana Cloud](../../docs/setup/grafana-cloud.md). Then, from `backend/`:

```powershell
uv run python -m examples.telemetry_script
uv run python -m examples.telemetry_script --fail
```

The second one fails on purpose. For a small API, run this and open `http://127.0.0.1:18080/demo/operation`:

```powershell
uv run uvicorn examples.telemetry_api:app --host 127.0.0.1 --port 18080
```

Add `?fail=true` to see a failure. Stop it with Ctrl+C.

In Grafana Cloud, open **Explore**, choose the source that ends with `-logs`, and search:

```logql
{service_name=~"unshaken-script|unshaken-demo"}
```
