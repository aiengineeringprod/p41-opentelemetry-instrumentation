"""Tool component: one execute_tool span per attempt, so retries are visible as sibling spans."""

import json
from collections.abc import Iterator
from contextlib import contextmanager
from typing import Any

from opentelemetry.sdk.trace import Span
from opentelemetry.trace import SpanKind

from ..telemetry import component_span, set_safe
from ..tools.base import ToolSpec


@contextmanager
def tool_attempt_span(spec: ToolSpec, arguments: dict[str, Any], call_id: str, attempt: int) -> Iterator[Span]:
    attributes: dict[str, Any] = {
        "gen_ai.operation.name": "execute_tool",
        "gen_ai.tool.name": spec.name,
        "gen_ai.tool.type": "function",
        "gen_ai.tool.call.id": call_id,
        "gen_ai.tool.call.arguments": json.dumps(arguments, sort_keys=True, default=str),
        "p41.tool.side_effect": spec.side_effect,
        "p41.tool.required_role": spec.required_role,
        "p41.tool.attempt": attempt,
    }
    with component_span(f"execute_tool {spec.name}", "tool", SpanKind.INTERNAL, attributes) as span:
        yield span


def record_tool_result(span: Span, result: dict[str, Any]) -> None:
    # Results can contain untrusted text; they are redacted and truncated like every attribute.
    set_safe(span, "gen_ai.tool.call.result", result)
