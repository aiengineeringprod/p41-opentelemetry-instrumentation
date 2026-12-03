"""Policy component: the authorization gate. Deny by default; the decision is recorded as a span attribute."""

from opentelemetry.trace import SpanKind

from ..contracts import POLICY_VERSION
from ..telemetry import component_span
from ..tools.registry import decide


def authorize(tool_name: str, role: str) -> tuple[bool, str]:
    with component_span(
        "policy.authorize",
        "policy",
        SpanKind.INTERNAL,
        {"p41.policy.version": POLICY_VERSION, "p41.tool.name": tool_name, "p41.caller.role": role},
    ) as span:
        allowed, reason = decide(tool_name, role)
        span.set_attribute("p41.policy.decision", "allowed" if allowed else "denied")
        span.set_attribute("p41.policy.reason", reason)
        if not allowed:
            span.set_attribute("p41.outcome", "denied")
        return allowed, reason
