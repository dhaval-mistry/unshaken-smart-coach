# Backend

FastAPI and PostgreSQL. Python 3.12, with uv for packages.

| Folder or file | What is in it |
|---|---|
| `app/api/` | Addresses, and checks on who you are and what you sent |
| `app/db/` | Tables (`schema.py`), and reading and saving |
| `app/auth/` | Google sign-in and sessions |
| `app/telemetry.py` | The names we may send in logs, metrics and traces |
| `app/exercise_import.py` | Loads the exercises |
| `migrations/` | Database changes, in order |
| `scripts/` | Downloads the exercises, and runs the tests with a temporary database |
| `examples/` | [Small logging examples](examples/README.md) |
| `tests/` | Tests |

- To run it, see the [setup guide](../docs/setup/README.md).
- To change and test it, see the [developer guide](../docs/setup/develop.md).
- To understand it, see [how the app is built](../docs/architecture/README.md) and the [database design](../docs/database/design.md).

## Logging in a script

The API does this by itself. A script of your own does it like this:

```python
from app.telemetry import initialize, log_event, operation_span, record_operation, shutdown

initialize(service="unshaken-script")
try:
    with operation_span("script"):
        log_event("operation.completed", operation="script", outcome="success")
        record_operation("script", "success", 0.12)  # seconds
finally:
    shutdown()
```

- Use only the names in `app/telemetry.py`. Others become `other`.
- Never log names, IDs, input, SQL or error text.
- If Alloy is off, your script still works. How it works inside: [library guide](../libs/README.md).
