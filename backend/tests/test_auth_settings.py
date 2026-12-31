"""Check who may sign in, using only made-up settings."""

import asyncio
import json
import logging
from types import SimpleNamespace
from urllib.parse import parse_qs, urlsplit

import pytest

from app.auth.providers import Providers
from app.auth.runtime import authentication_runtime
from app.auth.settings import load_auth_settings


@pytest.fixture
def load(tmp_path, monkeypatch):
    """Load settings from a private file with the given values."""
    def _load(**values):
        path = tmp_path / "settings.json"
        path.write_text(json.dumps({
            "origin": "https://localhost:8443", "google_client_id": "test-client",
            "google_client_secret": "test-value", **values,
        }))
        monkeypatch.setenv("USC_AUTH_SETTINGS_FILE", str(path))
        return load_auth_settings()
    return _load


def _asked(settings, name):
    """Return one value the app sends to Google."""
    providers = Providers(settings)
    try:
        url = providers.authorization_url("google", "state", "nonce", "challenge")
    finally:
        providers.close()
    return parse_qs(urlsplit(url).query).get(name)


def test_without_a_list_everyone_may_sign_in_on_this_computer(load):
    settings = load()
    assert settings.allows(None) and settings.allows("a@example.com")
    assert _asked(settings, "scope") == ["openid email"] and _asked(settings, "prompt") is None
    assert not settings.is_owner("a@example.com") and not settings.is_owner(None)


@pytest.mark.parametrize("values", [{}, {"open_to_everyone": True}])
def test_only_the_first_email_on_the_list_is_the_owner(load, values):
    settings = load(origin="https://app.example.com",
                    allowed_emails=[" Owner@Example.com ", "kate@example.com"], **values)
    assert settings.is_owner("OWNER@example.com")
    for other in (None, "", "kate@example.com", "owner@example.com.evil.test", "\u212aate@example.com"):
        assert not settings.is_owner(other)


def test_the_settings_file_cannot_name_an_owner_beside_the_list(load):
    assert not load(owner_email="other@example.com").is_owner("other@example.com")


def test_with_a_list_only_those_emails_may_sign_in(load):
    settings = load(origin="https://app.example.com", allowed_emails=[" Owner@Example.com ", "kate@example.com"])
    assert settings.allows("owner@example.com") and settings.allows("OWNER@example.com")
    for other in (None, "", "other@example.com", "owner@example.com.evil.test",
                  "\u212aate@example.com"):
        assert not settings.allows(other)
    assert _asked(settings, "scope") == ["openid email"]
    assert _asked(settings, "prompt") == ["select_account"]
    assert "owner@example.com" not in repr(settings).lower()


@pytest.mark.parametrize("values", [{}, {"allowed_emails": ["owner@example.com"]}])
def test_open_to_everyone_lets_all_in(load, values):
    settings = load(origin="https://app.example.com", open_to_everyone=True, **values)
    assert settings.allows(None) and settings.allows("stranger@example.com")
    assert _asked(settings, "scope") == ["openid email"] and _asked(settings, "prompt") is None


def test_closing_again_follows_the_list(load):
    settings = load(origin="https://app.example.com", open_to_everyone=False,
                    allowed_emails=["owner@example.com"])
    assert settings.allows("owner@example.com") and not settings.allows("stranger@example.com")
    assert _asked(settings, "scope") == ["openid email"]


@pytest.mark.parametrize("values", [
    {"origin": "https://app.example.com"},
    {"origin": "https://app.example.com", "open_to_everyone": False},
    {"open_to_everyone": "false"}, {"open_to_everyone": 1}, {"open_to_everyone": None},
    {"open_to_everyone": True, "allowed_emails": []},
    {"allowed_emails": []}, {"allowed_emails": None}, {"allowed_emails": "a@example.com"},
    {"allowed_emails": ["not an email"]}, {"allowed_emails": [1]},
    {"allowed_emails": ["\u212aate@example.com"]},
])
def test_a_missing_or_wrong_list_keeps_sign_in_off(load, values):
    with pytest.raises(ValueError):
        load(**values)


def test_a_wrong_settings_file_is_named_in_the_log(tmp_path, monkeypatch, caplog):
    path = tmp_path / "settings.json"
    path.write_text('{"allowed_emails": ["private@example.com"]')
    app = SimpleNamespace(state=SimpleNamespace())

    async def start():
        async with authentication_runtime(app):
            assert app.state.authentication is None

    with caplog.at_level(logging.ERROR):
        monkeypatch.delenv("USC_AUTH_SETTINGS_FILE", raising=False)
        asyncio.run(start())
        assert not caplog.messages
        monkeypatch.setenv("USC_AUTH_SETTINGS_FILE", str(path))
        asyncio.run(start())
    assert caplog.messages == ["authentication_settings_unusable"]
