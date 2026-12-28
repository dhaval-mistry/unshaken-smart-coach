"""Check this app's names for the shared logging library."""

import re
from pathlib import Path

from app.main import app
from app.telemetry import SETTINGS


def test_every_api_address_is_followed():
    """A new API address must be added to `app/telemetry.py`."""
    paths = {path.replace("{provider}", "google") for path in app.openapi()["paths"]}
    assert paths - set(SETTINGS.routes) == set()


def test_every_error_reason_is_known():
    """A new error code must be added to `app/telemetry.py`, or Grafana shows "other"."""
    api = Path(__file__).resolve().parents[2] / "app/api"
    code = "\n".join(file.read_text(encoding="utf-8") for file in api.glob("*.py"))
    reasons = set(re.findall(r"""error_response\(\s*request,\s*\d+,\s*["'](\w+)["']""", code))
    assert len(reasons) > 15
    assert reasons - SETTINGS.failure_categories - {"internal_error"} == set()
