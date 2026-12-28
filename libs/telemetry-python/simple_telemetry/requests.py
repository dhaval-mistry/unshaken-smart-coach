"""Follow one HTTP request in a FastAPI or Starlette middleware."""

import time
from collections.abc import Callable

from .logging import log_http_request
from .metrics import record_http_request
from .settings import current
from .tracing import http_request_span, mark_error


async def track_request(request, call_next, *, request_id: str, failure_category: Callable):
    """Run the request and record its count, time, log and trace.

    `failure_category(request, status_code)` names the reason for a failure.
    An address that is not in the settings is left alone.
    """
    route = current().match_route(request.url.path)
    if route is None:
        return await call_next(request)
    started = time.perf_counter()
    if current().routes[route] is None:
        response = await call_next(request)
        record_http_request(route, request.method, response.status_code, time.perf_counter() - started,
                            failure_category(request, response.status_code))
        return response

    def finish(status_code: int, category: str) -> None:
        duration = time.perf_counter() - started
        record_http_request(route, request.method, status_code, duration, category)
        span.set_attribute("http.response.status_code", status_code)
        span.set_attribute("failure.category", category)
        if status_code >= 500:
            mark_error(span, category)
        log_http_request(route=route, method=request.method, status_code=status_code,
                         duration_seconds=duration, failure_category=category, request_id=request_id)

    with http_request_span(route, request.method, request_id, request.headers.get("traceparent")) as span:
        try:
            response = await call_next(request)
        except Exception:
            # The program's own error handler has not run yet, so the reason is not known.
            finish(500, "internal_error")
            raise
        finish(response.status_code, failure_category(request, response.status_code))
        return response
