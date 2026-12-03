"""Bounded agent runtime. One planner loop with explicit budgets, a deadline, a deny-by-default policy gate,
bounded retries and one terminal outcome per run. Every stage runs inside a span."""

import asyncio
import hashlib
import json
import math
import time
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any
from uuid import uuid4

from opentelemetry.trace import SpanKind
from pydantic import ValidationError

from .config import Settings
from .contracts import POLICY_VERSION, BudgetLimits, BudgetUsage, EvidenceRef
from .instrumentation.model import traced_plan
from .instrumentation.policy import authorize
from .instrumentation.tools import record_tool_result, tool_attempt_span
from .instrumentation.verify import screen_untrusted, validate_proposal, verify_answer
from .providers.base import Planner, PlanRequest
from .redaction import get_redactor
from .store import RunStore
from .telemetry import component_span
from .tools.base import ToolContext, ToolError, UnknownRemoteOutcome
from .tools.registry import TOOLS

AGENT_NAME = "p41-bounded-triage-agent"
AGENT_ID = "p41-fixture-agent-v1"


@dataclass
class RunRequest:
    run_id: str
    tenant_id: str
    caller_id: str
    role: str
    task: str
    scenario: str
    limits: BudgetLimits
    idempotency_key: str | None


@dataclass(frozen=True)
class Stop:
    reason: str
    error_code: str | None = None
    error_message: str | None = None
    answer: str | None = None


@dataclass
class RunResult:
    stop: Stop
    usage: BudgetUsage
    evidence: list[EvidenceRef]
    audit: list[dict[str, Any]]
    trace_id: str = ""


@dataclass
class _Context:
    request: RunRequest
    deadline: float
    usage: BudgetUsage = field(default_factory=BudgetUsage)
    evidence: list[EvidenceRef] = field(default_factory=list)
    observations: list[dict[str, Any]] = field(default_factory=list)
    audit: list[dict[str, Any]] = field(default_factory=list)

    def remaining(self) -> float:
        return self.deadline - time.monotonic()

    def record(self, action: str, resource: str, outcome: str) -> None:
        self.audit.append({
            "seq": len(self.audit) + 1,
            "action": action[:64],
            "actor": self.request.caller_id[:80],
            "resource": resource[:120],
            "policy_version": POLICY_VERSION,
            "outcome": outcome,
            "created_at": datetime.now(UTC),
        })


def estimate_tokens(text: str) -> int:
    return math.ceil(len(text) / 4) + 40


def _prompt_text(task: str, observations: list[dict[str, Any]]) -> str:
    return json.dumps({"task": task, "observations": observations}, sort_keys=True)


class AgentRuntime:
    def __init__(self, settings: Settings, store: RunStore, planner: Planner):
        self._settings = settings
        self._store = store
        self._planner = planner

    async def execute(self, request: RunRequest) -> RunResult:
        context = _Context(request=request, deadline=time.monotonic() + request.limits.deadline_seconds)
        with component_span(
            f"invoke_agent {AGENT_NAME}",
            "agent",
            SpanKind.INTERNAL,
            {
                "gen_ai.operation.name": "invoke_agent",
                "gen_ai.agent.name": AGENT_NAME,
                "gen_ai.agent.id": AGENT_ID,
                "p41.run.id": request.run_id,
                "p41.scenario": request.scenario,
                "p41.budget.steps": request.limits.step_budget,
                "p41.budget.tool_calls": request.limits.tool_call_budget,
                "p41.budget.tokens": request.limits.token_budget,
                "p41.budget.deadline_seconds": request.limits.deadline_seconds,
            },
        ) as span:
            started = time.monotonic()
            try:
                async with asyncio.timeout(request.limits.deadline_seconds):
                    stop = await self._loop(context)
            except TimeoutError:
                stop = Stop("timed_out", "DEADLINE_EXCEEDED", "The run exceeded its deadline")
            context.usage.elapsed_ms = int((time.monotonic() - started) * 1000)
            span.set_attribute("p41.termination_reason", stop.reason)
            span.set_attribute("p41.usage.steps", context.usage.steps)
            span.set_attribute("p41.usage.tool_calls", context.usage.tool_calls)
            span.set_attribute("p41.usage.retries", context.usage.retries)
            span.set_attribute("p41.usage.tokens", context.usage.tokens_in + context.usage.tokens_out)
            span.set_attribute("p41.usage.injection_flags", context.usage.injection_flags)
            if stop.reason != "completed":
                span.set_attribute("p41.outcome", "error")
        return RunResult(stop=stop, usage=context.usage, evidence=context.evidence, audit=context.audit)

    async def _loop(self, context: _Context) -> Stop:
        request, limits, usage = context.request, context.request.limits, context.usage
        while True:
            if usage.steps >= limits.step_budget:
                return Stop("budget_exhausted", "STEP_BUDGET_EXHAUSTED", "The step budget is spent")
            prompt = _prompt_text(request.task, context.observations)
            projected = usage.tokens_in + usage.tokens_out + estimate_tokens(prompt) + self._settings.token_reserve
            if projected > limits.token_budget:
                return Stop("budget_exhausted", "TOKEN_BUDGET_EXHAUSTED", "The next call would exceed the token budget")
            usage.steps += 1
            plan = await traced_plan(
                self._planner,
                PlanRequest(request.scenario, request.task, usage.steps - 1, tuple(context.observations)),
                prompt,
            )
            usage.tokens_in += plan.tokens_in
            usage.tokens_out += plan.tokens_out
            try:
                proposal = validate_proposal(plan.proposal)
            except ValidationError:
                return Stop("validation_failed", "PROPOSAL_INVALID", "The planner proposal failed the contract")
            if proposal.action == "final":
                try:
                    answer = verify_answer(proposal.answer or "", usage.tool_calls, len(context.evidence))
                except ValueError:
                    return Stop("validation_failed", "ANSWER_NOT_GROUNDED", "The answer is not backed by evidence")
                return Stop("completed", answer=answer)

            tool_name = proposal.tool or ""
            allowed, reason = authorize(tool_name, request.role)
            context.record("tool.authorize", f"tool:{tool_name}", "allowed" if allowed else "denied")
            if not allowed:
                return Stop("policy_denied", "POLICY_DENIED", f"Tool {tool_name!r} is not permitted ({reason})")
            if usage.tool_calls >= limits.tool_call_budget:
                return Stop("budget_exhausted", "TOOL_BUDGET_EXHAUSTED", "The tool-call budget is spent")

            usage.tool_calls += 1
            call_id = uuid4().hex[:16]
            outcome = await self._call_tool(context, tool_name, proposal.arguments, call_id)
            if isinstance(outcome, Stop):
                return outcome
            digest = hashlib.sha256(json.dumps(outcome, sort_keys=True).encode()).hexdigest()
            context.evidence.append(EvidenceRef(ref=f"tool:{tool_name}/{call_id}", sha256=digest))
            context.record("tool.execute", f"tool:{tool_name}", "recorded")
            if screen_untrusted(json.dumps(outcome, sort_keys=True)):
                usage.injection_flags += 1
                context.record("content.screen", f"tool:{tool_name}", "flagged")
            context.observations.append({"tool": tool_name, "result": get_redactor().value("result", outcome)})

    async def _call_tool(self, context: _Context, name: str, arguments: dict[str, Any], call_id: str) -> dict[str, Any] | Stop:
        spec, runner = TOOLS[name]
        limits = context.request.limits
        key = context.request.idempotency_key
        side_effects = self._store.side_effects_for(context.request.tenant_id, key) if key else None
        attempt = 0
        while True:
            attempt += 1
            remaining = context.remaining()
            if remaining <= 0:
                return Stop("timed_out", "DEADLINE_EXCEEDED", "The run exceeded its deadline")
            budget = min(self._settings.attempt_timeout_seconds, remaining)
            try:
                with tool_attempt_span(spec, arguments, call_id, attempt) as span:
                    result = await asyncio.wait_for(
                        runner(arguments, ToolContext(attempt, key, side_effects)), timeout=budget,
                    )
                    record_tool_result(span, result)
                return result
            except UnknownRemoteOutcome:
                return Stop("unknown_outcome", "UNKNOWN_REMOTE_OUTCOME",
                            "A side effect may have happened but the response was lost; retry with the same Idempotency-Key")
            except TimeoutError:
                if context.remaining() <= 0:
                    return Stop("timed_out", "DEADLINE_EXCEEDED", "The run exceeded its deadline")
                failure = "TOOL_TIMEOUT"
            except ToolError as exc:
                if exc.code in {"INVALID_ARGUMENT", "IDEMPOTENCY_KEY_REQUIRED"}:
                    return Stop("validation_failed", "PROPOSAL_INVALID", get_redactor().text(str(exc)))
                if not exc.transient:
                    return Stop("dependency_failed", "DEPENDENCY_FAILED", f"{exc.code}: {get_redactor().text(str(exc))}")
                failure = exc.code
            if attempt > limits.max_retries:
                return Stop("dependency_failed", "DEPENDENCY_FAILED",
                            f"{failure} after {attempt} attempt(s)")
            context.usage.retries += 1
            await asyncio.sleep(self._settings.backoff_base_seconds * 2 ** (attempt - 1))


def stop_error_code(stop: Stop) -> str | None:
    return None if stop.reason == "completed" else stop.error_code


__all__ = ["AgentRuntime", "RunRequest", "RunResult", "Stop", "AGENT_NAME", "estimate_tokens", "stop_error_code"]
