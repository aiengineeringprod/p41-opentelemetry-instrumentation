"""Span names, parent-child links and GenAI semantic-convention attributes, read from the in-memory exporter."""

from app.agent import AgentRuntime, RunRequest
from app.config import Settings
from app.contracts import BudgetLimits
from app.providers.fixture import FixturePlanner


def _run(scenario: str, planner=None, settings: Settings | None = None, limits: BudgetLimits | None = None):
    settings = settings or Settings(database_url="unused", auth_keys={}, attempt_timeout_seconds=0.2,
                                    backoff_base_seconds=0.01)
    runtime = AgentRuntime(settings, store=None, planner=planner or FixturePlanner())
    request = RunRequest(run_id="11111111-1111-1111-1111-111111111111", tenant_id="learning-lab",
                         caller_id="local-operator", role="steward", task="What is (12+30)*2?", scenario=scenario,
                         limits=limits or BudgetLimits(), idempotency_key=None)
    return runtime, request


def _by_name(spans, prefix):
    return [span for span in spans if span.name.startswith(prefix)]


async def test_calculator_run_emits_the_expected_span_tree(memory_exporter):
    runtime, request = _run("calculator")
    result = await runtime.execute(request)
    assert result.stop.reason == "completed"
    spans = memory_exporter.get_finished_spans()
    names = [span.name for span in spans]
    for expected in ("invoke_agent p41-bounded-triage-agent", "chat fixture-planner-v1", "validate.proposal",
                     "policy.authorize", "execute_tool calculator", "verify.screen_content", "verify.answer"):
        assert expected in names, expected

    agent = _by_name(spans, "invoke_agent")[0]
    for child_prefix in ("chat ", "validate.proposal", "policy.authorize", "execute_tool calculator", "verify.answer"):
        child = _by_name(spans, child_prefix)[0]
        assert child.parent is not None and child.parent.span_id == agent.context.span_id, child_prefix


async def test_model_span_uses_genai_attributes_and_never_records_prompt_text(memory_exporter):
    runtime, request = _run("calculator")
    await runtime.execute(request)
    chat = _by_name(memory_exporter.get_finished_spans(), "chat ")[0]
    attributes = dict(chat.attributes)
    assert attributes["gen_ai.operation.name"] == "chat"
    assert attributes["gen_ai.provider.name"] == "fixture"
    assert attributes["gen_ai.request.model"] == "fixture-planner-v1"
    assert attributes["gen_ai.usage.input_tokens"] > 0 and attributes["gen_ai.usage.output_tokens"] > 0
    assert len(attributes["p41.input.sha256"]) == 64
    assert "gen_ai.input.messages" not in attributes and "What is" not in str(attributes)


async def test_tool_span_carries_tool_identity_and_attempt(memory_exporter):
    runtime, request = _run("calculator")
    await runtime.execute(request)
    tool = _by_name(memory_exporter.get_finished_spans(), "execute_tool calculator")[0]
    assert tool.attributes["gen_ai.operation.name"] == "execute_tool"
    assert tool.attributes["gen_ai.tool.name"] == "calculator"
    assert tool.attributes["p41.tool.attempt"] == 1
    assert tool.attributes["p41.outcome"] == "ok"


async def test_retries_produce_sibling_tool_spans_with_increasing_attempts(memory_exporter):
    runtime, request = _run("transient-retry")
    result = await runtime.execute(request)
    assert result.stop.reason == "completed" and result.usage.retries == 2
    attempts = sorted(_by_name(memory_exporter.get_finished_spans(), "execute_tool flaky_service"),
                      key=lambda span: span.attributes["p41.tool.attempt"])
    assert [span.attributes["p41.tool.attempt"] for span in attempts] == [1, 2, 3]
    assert [span.attributes["p41.outcome"] for span in attempts] == ["error", "error", "ok"]
    assert len({span.parent.span_id for span in attempts}) == 1


async def test_policy_denial_is_recorded_on_the_authorize_span(memory_exporter):
    runtime, request = _run("denied-tool")
    result = await runtime.execute(request)
    assert result.stop.reason == "policy_denied"
    span = _by_name(memory_exporter.get_finished_spans(), "policy.authorize")[0]
    assert span.attributes["p41.policy.decision"] == "denied"
    assert span.attributes["p41.policy.reason"] == "tool_not_registered"
    assert span.attributes["p41.outcome"] == "denied"


async def test_deadline_stops_the_run_with_timed_out(memory_exporter):
    settings = Settings(database_url="unused", auth_keys={}, attempt_timeout_seconds=5.0, backoff_base_seconds=0.01)
    runtime, request = _run("slow-timeout", settings=settings, limits=BudgetLimits(deadline_seconds=1))
    result = await runtime.execute(request)
    assert result.stop.reason == "timed_out"
    assert result.stop.error_code == "DEADLINE_EXCEEDED"
