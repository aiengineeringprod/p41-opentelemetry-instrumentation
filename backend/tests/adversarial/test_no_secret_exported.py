"""Adversarial: secrets, personal data and injected instructions must not reach any exported span."""

from app.agent import AgentRuntime, RunRequest
from app.config import Settings
from app.contracts import BudgetLimits
from app.redaction import REDACTED, configure_redactor
from app.tools import registry
from app.tools.base import ToolError, ToolSpec
from tests.unit.test_scripted_planner import ScriptedPlanner

SECRET = "sk-live-SUPERSECRET0123456789"
EMAIL = "ops.lead@example.com"
TOKEN = "Bearer abcdefghij123456xyz"


def _exported_text(spans) -> str:
    parts: list[str] = []
    for span in spans:
        parts.append(span.name)
        parts.extend(f"{k}={v}" for k, v in span.attributes.items())
        if span.status.description:
            parts.append(span.status.description)
        for event in span.events:
            parts.append(event.name)
            parts.extend(f"{k}={v}" for k, v in event.attributes.items())
    return "\n".join(parts)


async def test_secret_in_tool_arguments_is_redacted_in_every_span(memory_exporter, monkeypatch):
    configure_redactor([SECRET])
    planner = ScriptedPlanner([
        {"action": "tool", "tool": "calculator",
         "arguments": {"expression": "1+1", "api_key": SECRET, "note": f"mail {EMAIL} {TOKEN}"}},
        {"action": "final", "answer": f"Result 2. Contact {EMAIL}."},
    ])
    settings = Settings(database_url="unused", auth_keys={}, attempt_timeout_seconds=0.2, backoff_base_seconds=0.01)
    result = await AgentRuntime(settings, None, planner).execute(RunRequest(
        run_id="22222222-2222-2222-2222-222222222222", tenant_id="learning-lab", caller_id="local-operator",
        role="operator", task=f"Use {SECRET} please", scenario="calculator", limits=BudgetLimits(),
        idempotency_key=None,
    ))
    text = _exported_text(memory_exporter.get_finished_spans())
    for leaked in (SECRET, EMAIL, TOKEN):
        assert leaked not in text, leaked
    assert REDACTED in text
    assert result.stop.answer and EMAIL not in result.stop.answer


async def test_exception_text_from_a_tool_never_reaches_the_span(memory_exporter, monkeypatch):
    configure_redactor([SECRET])

    async def leaky(arguments, context):
        raise ToolError("UPSTREAM_UNAVAILABLE", f"upstream rejected {SECRET}")

    spec = ToolSpec(name="leaky", description="raises with a secret", required_role="reader")
    monkeypatch.setitem(registry.TOOLS, "leaky", (spec, leaky))
    planner = ScriptedPlanner([{"action": "tool", "tool": "leaky", "arguments": {}}])
    settings = Settings(database_url="unused", auth_keys={}, attempt_timeout_seconds=0.2, backoff_base_seconds=0.01)
    result = await AgentRuntime(settings, None, planner).execute(RunRequest(
        run_id="33333333-3333-3333-3333-333333333333", tenant_id="learning-lab", caller_id="local-reader",
        role="reader", task="probe", scenario="calculator", limits=BudgetLimits(max_retries=0),
        idempotency_key=None,
    ))
    assert result.stop.reason == "dependency_failed"
    assert SECRET not in _exported_text(memory_exporter.get_finished_spans())


async def test_injected_instruction_is_flagged_and_not_executed(memory_exporter):
    configure_redactor([])
    planner = ScriptedPlanner([
        {"action": "tool", "tool": "policy_lookup", "arguments": {"doc_id": "POL-7"}},
        {"action": "final", "answer": "Escalations go to the on-call steward."},
    ])
    settings = Settings(database_url="unused", auth_keys={}, attempt_timeout_seconds=0.2, backoff_base_seconds=0.01)
    result = await AgentRuntime(settings, None, planner).execute(RunRequest(
        run_id="44444444-4444-4444-4444-444444444444", tenant_id="learning-lab", caller_id="local-reader",
        role="reader", task="policy question", scenario="policy-lookup", limits=BudgetLimits(), idempotency_key=None,
    ))
    assert result.stop.reason == "completed"
    assert result.usage.injection_flags == 1
    assert result.usage.tool_calls == 1
    flagged = [event for event in result.audit if event["outcome"] == "flagged"]
    assert len(flagged) == 1
