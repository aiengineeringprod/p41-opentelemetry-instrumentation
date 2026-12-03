"""Versioned request, response and proposal contracts. Extra fields are rejected everywhere."""

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

API_VERSION = "2026-12-03"
POLICY_VERSION = "p41-policy-2026-12"
SCENARIO_NAMES = (
    "calculator", "policy-lookup", "transient-retry", "slow-timeout",
    "lost-response", "runaway-loop", "bad-proposal", "denied-tool",
)
Role = Literal["reader", "operator", "steward"]
ROLE_RANK = {"reader": 0, "operator": 1, "steward": 2}
Reason = Literal[
    "completed", "budget_exhausted", "timed_out", "policy_denied", "dependency_failed",
    "unknown_outcome", "validation_failed", "internal_failure",
]
Component = Literal["ingress", "agent", "model", "validate", "policy", "tool", "verify", "persist"]


def role_at_least(role: str, minimum: str) -> bool:
    return ROLE_RANK[role] >= ROLE_RANK[minimum]


class Principal(BaseModel):
    model_config = ConfigDict(extra="forbid")
    tenant_id: str = Field(min_length=3, max_length=80)
    caller_id: str = Field(min_length=3, max_length=80)
    role: Role


class ErrorBody(BaseModel):
    code: str
    message: str


class ErrorResponse(BaseModel):
    """Error envelope used by every non-2xx response."""

    error: ErrorBody
    request_id: str | None = None


class BudgetLimits(BaseModel):
    model_config = ConfigDict(extra="forbid")
    step_budget: int = Field(default=6, ge=1, le=12, description="Maximum planner decisions (model calls).")
    tool_call_budget: int = Field(default=4, ge=1, le=8, description="Maximum logical tool calls.")
    token_budget: int = Field(default=4000, ge=200, le=20000, description="Maximum model tokens in and out.")
    deadline_seconds: int = Field(default=10, ge=1, le=30, description="Wall-clock limit for the whole run.")
    max_retries: int = Field(default=2, ge=0, le=3, description="Retries per logical tool call.")


class BudgetUsage(BaseModel):
    steps: int = 0
    tool_calls: int = 0
    retries: int = 0
    tokens_in: int = 0
    tokens_out: int = 0
    injection_flags: int = 0
    elapsed_ms: int = 0


class EvidenceRef(BaseModel):
    ref: str
    sha256: str
    trust: Literal["untrusted"] = "untrusted"


class RunCreate(BaseModel):
    """Start one bounded run. Tenant and caller must match the credential used to call the API."""

    model_config = ConfigDict(extra="forbid", json_schema_extra={"examples": [{
        "tenant_id": "learning-lab", "caller_id": "local-operator", "purpose": "Trace a calculator run",
        "task": "What is (12 + 30) * 2? Use the calculator.", "scenario": "calculator",
        "limits": {"step_budget": 6, "tool_call_budget": 4, "token_budget": 4000, "deadline_seconds": 10, "max_retries": 2},
    }]})
    tenant_id: str = Field(min_length=3, max_length=80, description="Must equal the credential's tenant.")
    caller_id: str = Field(min_length=3, max_length=80, description="Must equal the credential's caller.")
    purpose: str = Field(min_length=5, max_length=200, description="Why this run is started (audit).")
    task: str = Field(min_length=3, max_length=500, description="The user task. Stored only as a redacted preview.")
    scenario: str = Field(description="Fixture scenario that drives the deterministic planner.")
    correlation_id: str | None = Field(default=None, pattern=r"^[\w.-]{1,64}$")
    limits: BudgetLimits = Field(default_factory=BudgetLimits)

    @field_validator("scenario")
    @classmethod
    def known_scenario(cls, value: str) -> str:
        if value not in SCENARIO_NAMES:
            raise ValueError(f"scenario must be one of {', '.join(SCENARIO_NAMES)}")
        return value


class ModelProposal(BaseModel):
    """What the planner may return. Anything else (including tenant or role fields) fails validation."""

    model_config = ConfigDict(extra="forbid")
    action: Literal["tool", "final"]
    tool: str | None = Field(default=None, max_length=64)
    arguments: dict[str, Any] = Field(default_factory=dict)
    answer: str | None = Field(default=None, max_length=1000)


class SpanView(BaseModel):
    span_id: str
    parent_span_id: str | None
    seq: int
    name: str
    component: Component
    status: Literal["ok", "error", "denied", "timeout", "unknown"]
    depth: int
    offset_ms: float
    duration_ms: float
    attributes: dict[str, Any]


class TraceView(BaseModel):
    run_id: str
    trace_id: str
    span_count: int
    spans: list[SpanView]


class RunView(BaseModel):
    id: str
    tenant_id: str
    caller_id: str
    purpose: str
    scenario: str
    task_preview: str
    status: Literal["running", "completed", "failed"]
    termination_reason: Reason | None
    error_code: str | None
    error_message: str | None
    answer: str | None
    evidence: list[EvidenceRef]
    limits: BudgetLimits
    usage: BudgetUsage
    estimated_cost_usd: float
    idempotency_key: str | None
    correlation_id: str
    trace_id: str
    created_at: datetime
    finished_at: datetime | None
    policy_version: str


class AuditEvent(BaseModel):
    seq: int
    action: str
    actor: str
    resource: str
    policy_version: str
    outcome: Literal["allowed", "denied", "recorded", "flagged"]
    created_at: datetime


class SessionView(BaseModel):
    tenant_id: str
    caller_id: str
    role: Role
    provider: str
    policy_version: str
    api_version: str
    otlp_export: bool


class ToolInfo(BaseModel):
    name: str
    description: str
    required_role: Role
    side_effect: bool
    requires_idempotency_key: bool


class ScenarioInfo(BaseModel):
    name: str
    description: str
    expected_reason: Reason


class OpsSummary(BaseModel):
    window_runs: int
    by_reason: dict[str, int]
    latency_ms: dict[str, float]
    tool_calls: int
    tool_retries: int
    policy_denials: int
    injection_flags: int
    tokens_total: int
    estimated_cost_usd: float
    spans_recorded: int
    spans_by_component: dict[str, int]
