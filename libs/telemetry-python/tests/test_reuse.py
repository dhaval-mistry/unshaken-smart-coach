"""The library works for a program it knows nothing about."""

import asyncio
import logging
import re
from pathlib import Path
from types import SimpleNamespace

import pytest

import simple_telemetry
from simple_telemetry import Settings, settings, track_request

ID = "0f8fad5b-d9cb-469f-a165-70867728950e"
SHOP = Settings(
    name="shop",
    routes={"/health": None, "/orders": "orders", "/orders/new": "orders",
            "/orders/{order_id}": "orders", "/orders/{order_id}/pay": "orders", "/sales/{day}": "orders"},
    failure_categories={"not_found"},
)


@pytest.fixture(autouse=True)
def shop(monkeypatch):
    """Use the names of a made-up shop."""
    monkeypatch.setattr(settings, "_current", SHOP)


def test_library_does_not_depend_on_the_app():
    """No import from the app and none of its words, in Python or in the web part."""
    libs = Path(simple_telemetry.__file__).parents[2]
    files = [f for f in libs.rglob("*") if f.suffix in {".py", ".ts", ".toml", ".json"}
             and not {"tests", "node_modules"} & set(f.parts)]
    assert len(files) > 6
    for file in files:
        text = file.read_text(encoding="utf-8")
        assert not re.search(r"unshaken|workout|exercise|from app\b|import app\b|\.\./\.\./", text, re.I), file


@pytest.mark.parametrize(("path", "route"), [
    ("/orders", "/orders"), ("/orders/new", "/orders/new"), (f"/orders/{ID}", "/orders/{order_id}"),
    (f"/orders/{ID}/pay", "/orders/{order_id}/pay"), ("/orders/Jamie", None), (f"/orders/{ID}/x", None),
    (f"/orders/{ID}\n", None), ("/", None), ("/sales/2026-12-30", "/sales/{day}"), ("/sales/2026-12-30\n", None),
    ("/sales/2026-12", None), ("/sales/Jamie", None),
])
def test_only_known_addresses_match(path, route):
    """An unknown address, or a name in place of an ID or a date, is never sent."""
    assert SHOP.match_route(path) == route


def call(path, answer, caplog):
    """Send one made-up request and return what was logged."""
    async def next_step(_request):
        if isinstance(answer, Exception):
            raise answer
        return SimpleNamespace(status_code=answer)

    request = SimpleNamespace(url=SimpleNamespace(path=path), method="GET", headers={})
    with caplog.at_level(logging.INFO, logger="shop.telemetry"):
        try:
            asyncio.run(track_request(request, next_step, request_id=ID,
                                      failure_category=lambda _, status: "none" if status < 400 else "not_found"))
        except RuntimeError:
            pass
    return [(r.__dict__["http.route"], r.__dict__["http.response.status_code"], r.__dict__["failure.category"],
             r.operation, r.outcome) for r in caplog.records]


def test_track_request_logs_only_safe_values(caplog):
    """A followed request gives one log with its known address and result."""
    assert call(f"/orders/{ID}", 404, caplog) == [("/orders/{order_id}", 404, "not_found", "orders", "error")]


def test_track_request_logs_a_crash_without_its_text(caplog):
    """A crash is still logged and still reaches the program."""
    assert call("/orders", RuntimeError("Jamie"), caplog) == [("/orders", 500, "internal_error", "orders", "error")]
    assert "Jamie" not in caplog.text


@pytest.mark.parametrize("path", ["/health", "/private"])
def test_health_checks_and_unknown_addresses_are_not_logged(path, caplog):
    """Health checks are only counted, and unknown addresses are left alone."""
    assert call(path, 200, caplog) == []
