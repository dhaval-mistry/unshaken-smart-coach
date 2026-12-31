"""The names a program may send. Anything else is sent as "other"."""

import re
from collections.abc import Mapping, Set
from dataclasses import dataclass, field
from pathlib import Path

# What may stand in for a part in braces: a UUID or a date.
ID_OR_DATE = "(?:[0-9a-fA-F-]{36}|[0-9]{4}-[0-9]{2}-[0-9]{2})"


@dataclass(frozen=True)
class Settings:
    """Everything the library must know about the program that uses it."""

    # Starts every metric and trace name, for example "shop" gives "shop.operation.count".
    name: str = "app"
    # The programs that may send, for example {"shop-api"}. The first call to
    # `initialize` picks one.
    services: Set[str] = frozenset()
    # Actions worth measuring, for example {"order.save"}.
    operations: Set[str] = frozenset()
    # API addresses and their group, for example {"/orders/{order_id}": "orders"}.
    # A part in braces matches a UUID or a date. Use None to count an address without
    # writing logs and traces for it, for example a health check.
    routes: Mapping[str, str | None] = field(default_factory=dict)
    # Known reasons for a failed request, for example {"not_found"}.
    failure_categories: Set[str] = frozenset()
    # Known answers of a readiness check, for example {"ready", "database_unavailable"}.
    readiness_states: Set[str] = frozenset()
    # Database tables that may be named in a trace.
    tables: Set[str] = frozenset()
    # A private file with OTEL_... values. The process environment wins over it.
    env_file: Path | None = None

    def match_route(self, path: str) -> str | None:
        """Return the known address for a real path, or None."""
        if path in self.routes:
            return path
        for route in self.routes:
            if "{" in route:
                pattern = "".join(ID_OR_DATE if part.startswith("{") else re.escape(part)
                                  for part in re.split(r"(\{\w+\})", route))
                if re.fullmatch(pattern, path):
                    return route
        return None


_current = Settings()


def configure(settings: Settings) -> None:
    """Set the names once, before the first signal is sent."""
    global _current
    _current = settings


def current() -> Settings:
    """Return the names in use."""
    return _current
