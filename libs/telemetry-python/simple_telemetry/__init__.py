"""Safe logs, metrics and traces for any Python program.

Call `configure` once with your own names, then `initialize` when the program starts.
"""

from .settings import Settings, configure
from .setup import initialize, shutdown
from .logging import log_event, log_http_request, log_readiness_transition
from .metrics import record_http_request, record_operation
from .requests import track_request
from .tracing import database_read_span, http_request_span, mark_error, operation_span

__all__ = [
    "Settings",
    "configure",
    "initialize",
    "shutdown",
    "log_event",
    "log_http_request",
    "log_readiness_transition",
    "record_operation",
    "record_http_request",
    "track_request",
    "operation_span",
    "http_request_span",
    "database_read_span",
    "mark_error",
]
