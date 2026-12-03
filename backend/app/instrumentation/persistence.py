"""Persistence component: every SQL statement the runtime issues runs inside a CLIENT span."""

from collections.abc import Iterator, Sequence
from contextlib import contextmanager
from typing import Any

from opentelemetry.sdk.trace import ReadableSpan, Span
from opentelemetry.trace import SpanKind

from ..telemetry import component_span


@contextmanager
def db_span(operation: str, collection: str, **attributes: Any) -> Iterator[Span]:
    values: dict[str, Any] = {
        "db.system.name": "postgresql",
        "db.operation.name": operation,
        "db.collection.name": collection,
    }
    values.update({key.replace("__", "."): value for key, value in attributes.items()})
    with component_span(f"{operation} {collection}", "persist", SpanKind.CLIENT, values) as span:
        yield span


def trace_rows(spans: Sequence[ReadableSpan]) -> list[dict[str, Any]]:
    """Convert ended OpenTelemetry spans of one trace into rows for run_spans_v1 (depth from parent links)."""
    if not spans:
        return []
    by_id = {span.context.span_id: span for span in spans}
    origin = min(span.start_time or 0 for span in spans)

    def depth(span: ReadableSpan) -> int:
        level, parent = 0, span.parent
        while parent is not None and parent.span_id in by_id:
            level += 1
            parent = by_id[parent.span_id].parent
        return level

    rows: list[dict[str, Any]] = []
    for seq, span in enumerate(sorted(spans, key=lambda item: item.start_time or 0), start=1):
        attributes = {key: list(value) if isinstance(value, tuple) else value for key, value in (span.attributes or {}).items()}
        start, end = span.start_time or origin, span.end_time or span.start_time or origin
        rows.append({
            "span_id": format(span.context.span_id, "016x"),
            "parent_span_id": format(span.parent.span_id, "016x") if span.parent is not None else None,
            "seq": seq,
            "name": span.name[:120],
            "component": str(attributes.get("p41.component", "agent"))[:16],
            "outcome": str(attributes.get("p41.outcome", "ok"))[:16],
            "depth": depth(span),
            "offset_ms": (start - origin) / 1e6,
            "duration_ms": max(0.0, (end - start) / 1e6),
            "attributes": attributes,
        })
    return rows
