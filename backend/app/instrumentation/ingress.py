"""Ingress component: the HTTP request that starts a run. This span is the root of every run trace."""

from collections.abc import Iterator
from contextlib import contextmanager

from opentelemetry.sdk.trace import Span
from opentelemetry.trace import SpanKind

from ..contracts import Principal
from ..telemetry import component_span


@contextmanager
def ingress_span(method: str, route: str, principal: Principal, correlation_id: str) -> Iterator[Span]:
    # The route template (not the raw URL) is recorded, so no path parameter or query string leaks.
    with component_span(
        f"{method} {route}",
        "ingress",
        SpanKind.SERVER,
        {
            "http.request.method": method,
            "http.route": route,
            "p41.tenant.id": principal.tenant_id,
            "p41.caller.id": principal.caller_id,
            "p41.caller.role": principal.role,
            "p41.correlation.id": correlation_id,
        },
    ) as span:
        yield span
