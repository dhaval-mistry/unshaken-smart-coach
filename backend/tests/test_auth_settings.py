"""Check who may sign in, using only made-up settings."""

import json
from urllib.parse import parse_qs, urlsplit

import pytest

from app.auth.providers import Providers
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


def _scope(settings):
    """Return what the app asks Google for."""
    providers = Providers(settings)
    try:
        url = providers.authorization_url("google", "state", "nonce", "challenge")
    finally:
        providers.close()
    return parse_qs(urlsplit(url).query)["scope"]


def test_without_a_list_everyone_may_sign_in_on_this_computer(load):
    settings = load()
    assert settings.allows(None) and settings.allows("a@example.com")
    assert _scope(settings) == ["openid"]


def test_with_a_list_only_those_emails_may_sign_in(load):
    settings = load(origin="https://app.example.com", allowed_emails=[" Owner@Example.com "])
    assert settings.allows("owner@example.com") and settings.allows("OWNER@example.com")
    for other in (None, "", "other@example.com", "owner@example.com.evil.test"):
        assert not settings.allows(other)
    assert _scope(settings) == ["openid email"]
    assert "owner@example.com" not in repr(settings).lower()


@pytest.mark.parametrize("values", [
    {"origin": "https://app.example.com"},
    {"allowed_emails": []}, {"allowed_emails": None}, {"allowed_emails": "a@example.com"},
    {"allowed_emails": ["not an email"]}, {"allowed_emails": [1]},
])
def test_a_missing_or_wrong_list_keeps_sign_in_off(load, values):
    with pytest.raises(ValueError):
        load(**values)
