"""OpenTelemetry setup: one TracerProvider, an OTLP/HTTP exporter when configured, and an in-process
collector that keeps the ended spans of each run so the UI and the database can show the trace.

Every span is created through `component_span`, which tags it with a component name and passes every
attribute through the redactor. Exceptions are recorded as a type name only, never as a message,
because exception text can echo a secret.
"""

import threading
from collections import OrderedDict
from collections.abc import Iterator, Mapping
from contextlib import contextmanager
from typing import Any

from opentelemetry import trace
from opentelemetry.sdk.resources import Resource
from opentelemetry.sdk.trace import ReadableSpan, Span, SpanProcessor, TracerProvider
from opentelemetry.sdk.trace.export import BatchSpanProcessor, SimpleSpanProcessor
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter
from opentelemetry.trace import SpanKind, Status, StatusCode

from .redaction import get_redactor

SERVICE_NAME = "p41-otel-agent-runtime"
INSTRUMENTATION_SCOPE = "p41.agent.instrumentation"
INSTRUMENTATION_VERSION = "1.0.0"

_lock = threading.Lock()
_provider: TracerProvider | None = None
_memory: InMemorySpanExporter | None = None


class TraceCollector(SpanProcessor):
    """Keeps ended spans per trace until the API takes them for persistence. Bounded to 512 traces."""

    MAX_TRACES = 512

    def __init__(self) -> None:
        self._guard = threading.Lock()
        self._by_trace: OrderedDict[int, list[ReadableSpan]] = OrderedDict()

    def on_start(self, span: Span, parent_context=None) -> None:
        return None

    def on_end(self, span: ReadableSpan) -> None:
        with self._guard:
            bucket = self._by_trace.setdefault(span.context.trace_id, [])
            bucket.append(span)
            while len(self._by_trace) > self.MAX_TRACES:
                self._by_trace.popitem(last=False)

    def take(self, trace_id: int) -> list[ReadableSpan]:
        with self._guard:
            return self._by_trace.pop(trace_id, [])

    def shutdown(self) -> None:
        return None

    def force_flush(self, timeout_millis: int = 30000) -> bool:
        return True


_collector = TraceCollector()


_otlp_attached = False


def configure_tracing(otlp_endpoint: str = "") -> TracerProvider:
    """Install the global provider once per process. The OTLP exporter is attached on the first call that
    supplies an endpoint, even if the provider was already created by an earlier endpoint-less call."""
    global _provider, _otlp_attached
    with _lock:
        if _provider is None:
            provider = TracerProvider(resource=Resource.create({"service.name": SERVICE_NAME}))
            provider.add_span_processor(_collector)
            trace.set_tracer_provider(provider)
            _provider = provider
        if otlp_endpoint and not _otlp_attached:
            from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter

            exporter = OTLPSpanExporter(endpoint=f"{otlp_endpoint.rstrip('/')}/v1/traces")
            _provider.add_span_processor(BatchSpanProcessor(exporter))
            _otlp_attached = True
        return _provider


def attach_memory_exporter() -> InMemorySpanExporter:
    """Test seam: an in-memory exporter that receives every ended span. Call `.clear()` between tests."""
    global _memory
    configure_tracing()
    with _lock:
        if _memory is None:
            _memory = InMemorySpanExporter()
            assert _provider is not None
            _provider.add_span_processor(SimpleSpanProcessor(_memory))
        return _memory


def get_tracer() -> trace.Tracer:
    return trace.get_tracer(INSTRUMENTATION_SCOPE, INSTRUMENTATION_VERSION)


def collector() -> TraceCollector:
    return _collector


def outcome_for(exc: BaseException) -> str:
    """Map an exception to the p41.outcome vocabulary without reading its message."""
    if isinstance(exc, TimeoutError):
        return "timeout"
    return str(getattr(exc, "p41_outcome", "error"))


@contextmanager
def component_span(
    name: str,
    component: str,
    kind: SpanKind = SpanKind.INTERNAL,
    attributes: Mapping[str, Any] | None = None,
) -> Iterator[Span]:
    """Start a span tagged with its component. Attributes are redacted; exception messages are not recorded."""
    redactor = get_redactor()
    initial: dict[str, Any] = {"p41.component": component}
    for key, value in (attributes or {}).items():
        if value is not None:
            initial[key] = redactor.attribute(key, value)
    with get_tracer().start_as_current_span(
        name, kind=kind, attributes=initial, record_exception=False, set_status_on_exception=False,
    ) as span:
        try:
            yield span
        except BaseException as exc:
            span.set_attribute("p41.outcome", outcome_for(exc))
            if not isinstance(exc, (KeyboardInterrupt, SystemExit)):
                span.set_status(Status(StatusCode.ERROR, type(exc).__name__))
            raise
        else:
            existing = getattr(span, "attributes", None) or {}
            span.set_attribute("p41.outcome", str(existing.get("p41.outcome", "ok")))


def set_safe(span: Span, key: str, value: Any) -> None:
    """Set one redacted attribute on an open span."""
    span.set_attribute(key, get_redactor().attribute(key, value))
