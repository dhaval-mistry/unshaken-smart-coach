# Project tests

These check the Docker settings, the Grafana dashboards and the helper scripts. Run them from the project folder:

```powershell
uv run --no-project python -m unittest discover -s tests
```

Backend and web tests are with their own code. See [all test commands](../docs/setup/develop.md#run-the-tests).
