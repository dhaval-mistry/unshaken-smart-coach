"""Check this app's names for the shared logging library."""

import re
from pathlib import Path

from app.main import app
from app.telemetry import SETTINGS


def test_every_api_address_is_followed():
    """A new API address must be added to `app/telemetry.py`."""
    paths = {path.replace("{provider}", "google") for path in app.openapi()["paths"]}
    assert paths - set(SETTINGS.routes) == set()


def test_every_real_address_is_recognised():
    """An address with a real ID or date in it must match, or its logs, metrics and traces are lost."""
    examples = {"uuid": "0f8fad5b-d9cb-469f-a165-70867728950e", "date": "2026-12-30"}
    tried = set()
    for path, calls in app.openapi()["paths"].items():
        path = path.replace("{provider}", "google")
        for call in calls.values():
            real = path
            for item in call.get("parameters", []):
                if item["in"] == "path" and item["name"] != "provider":
                    real = real.replace("{" + item["name"] + "}", examples[item["schema"]["format"]])
                    tried.add(item["schema"]["format"])
            assert "{" not in real
            assert SETTINGS.match_route(real) == path
    assert tried == {"uuid", "date"}


def test_every_error_reason_is_known():
    """A new error code must be added to `app/telemetry.py`, or Grafana shows "other"."""
    api = Path(__file__).resolve().parents[2] / "app/api"
    code = "\n".join(file.read_text(encoding="utf-8") for file in api.glob("*.py"))
    reasons = set(re.findall(r"""error_response\(\s*request,\s*\d+,\s*["'](\w+)["']""", code))
    assert len(reasons) > 15
    assert reasons - SETTINGS.failure_categories - {"internal_error"} == set()
