"""Load one private runtime settings file for browser authentication."""

import base64
import json
import os
from dataclasses import dataclass, field
from pathlib import Path
from urllib.parse import urlsplit


@dataclass(frozen=True)
class AuthSettings:
    """Provider settings and encryption keys read only at runtime."""

    origin: str
    google_client_id: str
    google_client_secret: str = field(repr=False)
    apple_client_id: str = ""
    apple_team_id: str = ""
    apple_key_id: str = ""
    apple_signing_key: str = field(default="", repr=False)
    active_key_version: str = ""
    encryption_keys: dict[str, bytes] = field(default_factory=dict, repr=False)
    allowed_emails: frozenset[str] | None = field(default=None, repr=False)
    # Lets every Google account in, and keeps the list for closing again.
    open_to_everyone: bool = False
    # The first email on the list. Only this person sees who has registered.
    owner_email: str | None = field(default=None, repr=False)

    def callback(self, provider: str) -> str:
        """Return the single registered callback for the selected provider."""
        if provider not in {"apple", "google"}:
            raise ValueError("Unsupported provider")
        return f"{self.origin}/api/v1/auth/{provider}/callback"

    @property
    def list_only(self) -> bool:
        """Say whether only the people on the list may sign in."""
        return self.allowed_emails is not None and not self.open_to_everyone

    def allows(self, email: str | None) -> bool:
        """Check a verified email against the list, if there is one to follow."""
        return not self.list_only or _matches(email, self.allowed_emails)

    def is_owner(self, email: str | None) -> bool:
        """Check a verified email against the owner's. Without a list, nobody is the owner."""
        return self.owner_email is not None and _matches(email, {self.owner_email})


def _plain(email: str) -> str:
    """Ignore capital letters and outer spaces when comparing emails."""
    return email.strip().casefold()


def _matches(email: str | None, emails) -> bool:
    """Some foreign letters turn into English ones when compared, so refuse them."""
    return email is not None and email.isascii() and _plain(email) in emails


def _email_list(values) -> frozenset[str]:
    """Reject an empty or misspelled list, so a mistake never opens the app."""
    if (not isinstance(values, list) or not values
            or not all(isinstance(value, str) and value.isascii() and "@" in value for value in values)):
        raise ValueError
    return frozenset(map(_plain, values))


def load_auth_settings() -> AuthSettings:
    """Fail safely when the private runtime settings are absent or unusable."""
    try:
        with Path(os.environ["USC_AUTH_SETTINGS_FILE"]).open("rb") as handle:
            payload = handle.read(65537)
        if len(payload) > 65536:
            raise ValueError
        values = json.loads(payload)
        values["encryption_keys"] = {
            version: base64.b64decode(key, validate=True)
            for version, key in values.get("encryption_keys", {}).items()
        }
        values["owner_email"] = None
        if "allowed_emails" in values:
            emails = values["allowed_emails"]
            values["allowed_emails"] = _email_list(emails)
            values["owner_email"] = _plain(emails[0])
        settings = AuthSettings(**values)
        origin = urlsplit(settings.origin)
        if (origin.scheme != "https" or not origin.hostname or origin.username
                or origin.password or origin.path or origin.query or origin.fragment
                or settings.origin != f"https://{origin.netloc}"
                or any(char.isspace() for char in settings.origin)
                or not isinstance(settings.open_to_everyone, bool)
                # On the internet, opening to everyone must be a clear choice, never a forgotten list.
                or (origin.hostname != "localhost" and settings.allowed_emails is None
                    and not settings.open_to_everyone)
                or any(len(key) != 32 for key in settings.encryption_keys.values())
                or not isinstance(settings.google_client_id, str) or not settings.google_client_id
                or not isinstance(settings.google_client_secret, str) or not settings.google_client_secret):
            raise ValueError
    except (OSError, KeyError, TypeError, AttributeError, ValueError):
        raise ValueError("Authentication settings unavailable") from None
    return settings
