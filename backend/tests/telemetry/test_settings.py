"""Check this app's names for the shared logging library."""

from app.main import app
from app.telemetry import SETTINGS


def test_every_api_address_is_followed():
    """A new API address must be added to `app/telemetry.py`."""
    paths = {path.replace("{provider}", "google") for path in app.openapi()["paths"]}
    assert paths - set(SETTINGS.routes) == set()
