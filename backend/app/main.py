"""FastAPI entry point: authentication, roles, tenant scope, instrumented bounded runs, traces and OpenAPI metadata."""

import hashlib
import hmac
import logging
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Annotated, Any
from uuid import UUID, uuid4

from fastapi import Depends, FastAPI, Header, Query, Request, Response
from fastapi import Path as PathParam
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from fastapi.security import APIKeyHeader
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from starlette.exceptions import HTTPException as StarletteHTTPException

from . import telemetry
from .agent import AgentRuntime, RunRequest, RunResult, Stop, stop_error_code
from .config import Settings
from .contracts import (
    API_VERSION,
    POLICY_VERSION,
    AuditEvent,
    BudgetLimits,
    BudgetUsage,
    ErrorResponse,
    EvidenceRef,
    OpsSummary,
    Principal,
    RunCreate,
    RunView,
    ScenarioInfo,
    SessionView,
    SpanView,
    ToolInfo,
    TraceView,
    role_at_least,
)
from .db import create_engine_for, database_ready, initialize_schema
from .errors import DomainError
from .fixtures import load_scenarios
from .instrumentation.ingress import ingress_span
from .instrumentation.persistence import trace_rows
from .providers import build_planner
from .redaction import configure_redactor, get_redactor
from .store import RunStore
from .tools.registry import catalogue

logger = logging.getLogger("p41")
api_key = APIKeyHeader(name="X-API-Key", auto_error=False)
APP_ROOT = Path(__file__).resolve().parent
# Allowlist for the Code Explained page. Nothing outside this map is readable.
CODE_MODULES: dict[str, str] = {
    "api": "main.py",
    "agent": "agent.py",
    "telemetry": "telemetry.py",
    "redaction": "redaction.py",
    "ingress": "instrumentation/ingress.py",
    "model": "instrumentation/model.py",
    "tools": "instrumentation/tools.py",
    "policy": "instrumentation/policy.py",
    "verify": "instrumentation/verify.py",
    "persistence": "instrumentation/persistence.py",
    "registry": "tools/registry.py",
    "store": "store.py",
    "contracts": "contracts.py",
}


async def authenticate(request: Request, key: Annotated[str | None, Depends(api_key)]) -> Principal:
    if key:
        for configured, principal in request.app.state.settings.auth_keys.items():
            if hmac.compare_digest(key, configured):
                return principal
    raise DomainError(401, "AUTHENTICATION_REQUIRED", "Provide a valid X-API-Key")


Identity = Annotated[Principal, Depends(authenticate)]
IdempotencyKey = Annotated[
    str | None,
    Header(alias="Idempotency-Key", min_length=1, max_length=128, pattern=r"^[\w.-]+$",
           description="Repeating a create with the same key and body returns the same run (200). A different body is 409."),
]
RunId = Annotated[UUID, PathParam(description="Run identifier (UUID).")]


def require(principal: Principal, minimum: str) -> None:
    if not role_at_least(principal.role, minimum):
        raise DomainError(403, "ROLE_REQUIRED", f"This action requires the {minimum} role")


def same_identity(body_tenant: str, body_caller: str, principal: Principal) -> None:
    if body_tenant != principal.tenant_id or body_caller != principal.caller_id:
        raise DomainError(403, "IDENTITY_MISMATCH", "Tenant and caller must match the credential")


def percentile(values: list[float], pct: float) -> float:
    if not values:
        return 0.0
    ordered = sorted(values)
    rank = max(1, round(pct / 100 * len(ordered)))
    return round(ordered[rank - 1], 1)


def estimate_cost(tokens: int, settings: Settings) -> float:
    return round(tokens / 1000 * settings.cost_per_1k_tokens_usd, 6)


def to_run_view(row: dict[str, Any], settings: Settings) -> RunView:
    usage = BudgetUsage(**row["usage"])
    return RunView(
        id=str(row["id"]),
        tenant_id=row["tenant_id"],
        caller_id=row["caller_id"],
        purpose=row["purpose"],
        scenario=row["scenario"],
        task_preview=row["task_preview"],
        status=row["status"],
        termination_reason=row["termination_reason"],
        error_code=row["error_code"],
        error_message=row["error_message"],
        answer=row["answer"],
        evidence=[EvidenceRef(**item) for item in row["evidence"]],
        limits=BudgetLimits(**row["limits"]),
        usage=usage,
        estimated_cost_usd=estimate_cost(usage.tokens_in + usage.tokens_out, settings),
        idempotency_key=row["idempotency_key"],
        correlation_id=row["correlation_id"],
        trace_id=row["trace_id"],
        created_at=row["created_at"],
        finished_at=row["finished_at"],
        policy_version=POLICY_VERSION,
    )


async def persist_trace(store: RunStore, tenant_id: str, run_id: UUID, trace_id: str) -> None:
    """Called after the ingress span has ended, so the root span is part of the stored trace."""
    spans = telemetry.collector().take(int(trace_id, 16))
    await store.replace_spans(tenant_id, run_id, trace_rows(spans))


def create_app(settings: Settings | None = None, planner: Any | None = None) -> FastAPI:
    @asynccontextmanager
    async def lifespan(app: FastAPI):
        configured = settings or Settings.from_env()
        configure_redactor(configured.secret_values)
        telemetry.configure_tracing(configured.otlp_endpoint)
        engine = create_engine_for(configured.database_url)
        store = RunStore(engine)
        active_planner = planner or build_planner(configured)
        app.state.settings = configured
        app.state.engine = engine
        app.state.store = store
        app.state.runtime = AgentRuntime(configured, store, active_planner)
        try:
            await initialize_schema(engine)
            yield
        finally:
            await engine.dispose()

    app = FastAPI(
        title="P41 | OpenTelemetry Instrumentation",
        version="1.0.0",
        description=(
            "Run one bounded agent task and inspect its OpenTelemetry trace. Every run has an ingress span, a planner "
            "span per model call (GenAI semantic conventions, no prompt text), an authorization span, validation, "
            "one execute_tool span per tool attempt, verification and a persistence span per SQL statement. "
            "Attributes are redacted before they leave the process. Every request requires X-API-Key; tenant and "
            "caller come from the credential, never from model output. Side-effecting tools require an Idempotency-Key."
        ),
        lifespan=lifespan,
        # FastAPI native spans and logs can carry exception text or raw paths. Disabled so that every exported
        # span passes through the redactor; the ingress span is the only server span.
        telemetry={"tracing": False, "metrics": False, "logs": False, "operation_spans": False},
        openapi_tags=[
            {"name": "session", "description": "Who am I and how is the service configured."},
            {"name": "runs", "description": "Start a bounded run and read its result, trace and audit trail."},
            {"name": "catalogue", "description": "Tools and fixture scenarios available to the planner."},
            {"name": "operations", "description": "Health, readiness and aggregated telemetry."},
            {"name": "learning", "description": "Allowlisted source for the Code Explained page."},
        ],
        responses={code: {"model": ErrorResponse} for code in (400, 401, 403, 404, 409, 422, 503)},
        swagger_ui_parameters={"persistAuthorization": False},
    )

    @app.middleware("http")
    async def correlation(request: Request, call_next):
        request.state.request_id = str(uuid4())
        response = await call_next(request)
        response.headers["X-Request-ID"] = request.state.request_id
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Cache-Control"] = "no-store"
        return response

    def error_body(request: Request, code: str, message: str) -> dict[str, Any]:
        return {"error": {"code": code, "message": message}, "request_id": getattr(request.state, "request_id", None)}

    @app.exception_handler(DomainError)
    async def domain_error(request: Request, exc: DomainError):
        return JSONResponse(status_code=exc.status, content=error_body(request, exc.code, exc.message))

    @app.exception_handler(RequestValidationError)
    async def validation_error(request: Request, exc: RequestValidationError):
        return JSONResponse(status_code=422, content=error_body(request, "VALIDATION_FAILED", "Request validation failed"))

    @app.exception_handler(StarletteHTTPException)
    async def http_error(request: Request, exc: StarletteHTTPException):
        code = {401: "AUTHENTICATION_REQUIRED", 404: "NOT_FOUND", 405: "METHOD_NOT_ALLOWED"}.get(exc.status_code, "HTTP_ERROR")
        return JSONResponse(status_code=exc.status_code, content=error_body(request, code, str(exc.detail)))

    @app.exception_handler(SQLAlchemyError)
    async def database_failure(request: Request, exc: SQLAlchemyError):
        logger.error("database_error type=%s", type(exc).__name__)
        return JSONResponse(status_code=503, content=error_body(request, "DEPENDENCY_UNAVAILABLE", "Database unavailable"))

    @app.get("/health/live", tags=["operations"], summary="Liveness")
    async def live() -> dict[str, str]:
        return {"status": "live"}

    @app.get("/health/ready", tags=["operations"], summary="Readiness (database reachable)",
             responses={503: {"description": "Database not reachable"}})
    async def ready(request: Request, response: Response) -> dict[str, str]:
        if await database_ready(request.app.state.engine):
            return {"status": "ready", "database": "ok"}
        response.status_code = 503
        return {"status": "not_ready", "database": "unreachable"}

    @app.get("/v1/session", tags=["session"], response_model=SessionView, summary="Identity behind the API key")
    async def session(request: Request, principal: Identity) -> SessionView:
        settings: Settings = request.app.state.settings
        return SessionView(
            tenant_id=principal.tenant_id, caller_id=principal.caller_id, role=principal.role,
            provider=settings.provider, policy_version=POLICY_VERSION, api_version=API_VERSION,
            otlp_export=bool(settings.otlp_endpoint),
        )

    @app.get("/v1/tools", tags=["catalogue"], response_model=list[ToolInfo], summary="Registered tools")
    async def tools(principal: Identity) -> list[ToolInfo]:
        return [ToolInfo(**item) for item in catalogue()]

    @app.get("/v1/scenarios", tags=["catalogue"], response_model=list[ScenarioInfo], summary="Fixture scenarios")
    async def scenarios(principal: Identity) -> list[ScenarioInfo]:
        return [
            ScenarioInfo(name=name, description=item["description"], expected_reason=item["expected_reason"])
            for name, item in load_scenarios().items()
        ]

    @app.post(
        "/v1/runs",
        tags=["runs"],
        status_code=201,
        response_model=RunView,
        summary="Start a bounded run and return its outcome",
        description=(
            "Executes one run synchronously under its budgets and deadline. The response includes the termination "
            "reason and trace_id; GET /v1/runs/{id}/trace returns the spans. Requires the operator role."
        ),
    )
    async def create_run(
        body: RunCreate, request: Request, response: Response, principal: Identity, idempotency_key: IdempotencyKey = None,
    ) -> RunView:
        settings: Settings = request.app.state.settings
        store: RunStore = request.app.state.store
        runtime: AgentRuntime = request.app.state.runtime
        same_identity(body.tenant_id, body.caller_id, principal)
        require(principal, "operator")
        fingerprint = hashlib.sha256(body.model_dump_json(exclude={"correlation_id"}).encode()).hexdigest()
        correlation = body.correlation_id or request.state.request_id
        with ingress_span("POST", "/v1/runs", principal, correlation) as root:
            root.set_attribute("p41.scenario", body.scenario)
            if idempotency_key:
                existing = await store.find_by_idempotency(principal.tenant_id, idempotency_key)
                if existing is not None:
                    if existing["fingerprint"] != fingerprint:
                        raise DomainError(409, "IDEMPOTENCY_CONFLICT", "This Idempotency-Key was used with a different body")
                    response.status_code = 200
                    root.set_attribute("p41.idempotent.replay", True)
                    return to_run_view(existing, settings)
            run_id = uuid4()
            trace_id = format(root.get_span_context().trace_id, "032x")
            root.set_attribute("p41.run.id", str(run_id))
            await _insert_or_conflict(store, principal, body, run_id, trace_id, fingerprint, correlation, idempotency_key)
            try:
                result = await runtime.execute(RunRequest(
                    run_id=str(run_id), tenant_id=principal.tenant_id, caller_id=principal.caller_id,
                    role=principal.role, task=body.task, scenario=body.scenario, limits=body.limits,
                    idempotency_key=idempotency_key,
                ))
            except Exception as exc:  # the run must still record an outcome
                logger.error("run_internal_failure type=%s", type(exc).__name__)
                result = RunResult(
                    stop=Stop("internal_failure", "INTERNAL_ERROR", "The run stopped on an internal error"),
                    usage=BudgetUsage(), evidence=[], audit=[],
                )
            row = await _finish(store, principal, run_id, body, result, settings)
            root.set_attribute("p41.termination_reason", result.stop.reason)
        await persist_trace(store, principal.tenant_id, run_id, trace_id)
        return to_run_view(row, settings)

    @app.get("/v1/runs", tags=["runs"], response_model=list[RunView], summary="List this tenant's recent runs")
    async def list_runs(request: Request, principal: Identity,
                        limit: Annotated[int, Query(ge=1, le=100)] = 20) -> list[RunView]:
        rows = await request.app.state.store.list_runs(principal.tenant_id, limit)
        return [to_run_view(row, request.app.state.settings) for row in rows]

    @app.get("/v1/runs/{run_id}", tags=["runs"], response_model=RunView, summary="Read one run",
             responses={404: {"description": "No such run for this tenant"}})
    async def get_run(run_id: RunId, request: Request, principal: Identity) -> RunView:
        row = await request.app.state.store.get_run(principal.tenant_id, run_id)
        if row is None:
            raise DomainError(404, "RUN_NOT_FOUND", "No run with that id for this tenant")
        return to_run_view(row, request.app.state.settings)

    @app.get("/v1/runs/{run_id}/trace", tags=["runs"], response_model=TraceView, summary="Spans of one run",
             description="Parent links, durations, outcomes and redacted attributes for the run's trace.")
    async def run_trace(run_id: RunId, request: Request, principal: Identity) -> TraceView:
        store: RunStore = request.app.state.store
        run = await store.get_run(principal.tenant_id, run_id)
        if run is None:
            raise DomainError(404, "RUN_NOT_FOUND", "No run with that id for this tenant")
        rows = await store.list_spans(principal.tenant_id, run_id)
        spans = [SpanView(
            span_id=row["span_id"], parent_span_id=row["parent_span_id"], seq=row["seq"], name=row["name"],
            component=row["component"], status=row["outcome"], depth=row["depth"], offset_ms=row["offset_ms"],
            duration_ms=row["duration_ms"], attributes=row["attributes"],
        ) for row in rows]
        return TraceView(run_id=str(run_id), trace_id=run["trace_id"], span_count=len(spans), spans=spans)

    @app.get("/v1/runs/{run_id}/audit", tags=["runs"], response_model=list[AuditEvent], summary="Audit trail of one run")
    async def run_audit(run_id: RunId, request: Request, principal: Identity) -> list[AuditEvent]:
        rows = await request.app.state.store.list_audit(principal.tenant_id, run_id)
        return [AuditEvent(**row) for row in rows]

    @app.get("/v1/ops/summary", tags=["operations"], response_model=OpsSummary,
             summary="Aggregated outcomes, latency percentiles, tokens, cost and span counts")
    async def ops_summary(request: Request, principal: Identity) -> OpsSummary:
        store: RunStore = request.app.state.store
        settings: Settings = request.app.state.settings
        rows = await store.list_runs(principal.tenant_id, 500)
        by_reason: dict[str, int] = {}
        latencies: list[float] = []
        totals = {"tool_calls": 0, "retries": 0, "denials": 0, "flags": 0, "tokens": 0}
        for row in rows:
            reason = row["termination_reason"] or "in_progress"
            by_reason[reason] = by_reason.get(reason, 0) + 1
            if row["finished_at"] and row["created_at"]:
                latencies.append((row["finished_at"] - row["created_at"]).total_seconds() * 1000)
            usage = row["usage"] or {}
            totals["tool_calls"] += int(usage.get("tool_calls", 0))
            totals["retries"] += int(usage.get("retries", 0))
            totals["flags"] += int(usage.get("injection_flags", 0))
            totals["tokens"] += int(usage.get("tokens_in", 0)) + int(usage.get("tokens_out", 0))
            totals["denials"] += 1 if row["termination_reason"] == "policy_denied" else 0
        counts = await store.span_counts(principal.tenant_id)
        return OpsSummary(
            window_runs=len(rows), by_reason=by_reason,
            latency_ms={"p50": percentile(latencies, 50), "p95": percentile(latencies, 95),
                        "p99": percentile(latencies, 99)},
            tool_calls=totals["tool_calls"], tool_retries=totals["retries"], policy_denials=totals["denials"],
            injection_flags=totals["flags"], tokens_total=totals["tokens"],
            estimated_cost_usd=estimate_cost(totals["tokens"], settings),
            spans_recorded=sum(counts.values()), spans_by_component=counts,
        )

    @app.get("/v1/code/{module}", tags=["learning"], summary="Allowlisted source of one module",
             responses={404: {"description": "Module is not on the allowlist"}})
    async def code(module: str, principal: Identity) -> dict[str, str]:
        relative = CODE_MODULES.get(module)
        if relative is None:
            raise DomainError(404, "MODULE_NOT_ALLOWED", "This module is not on the Code Explained allowlist")
        source = (APP_ROOT / relative).read_text(encoding="utf-8")
        return {"module": module, "path": f"backend/app/{relative}", "source": source[:20000]}

    return app


async def _insert_or_conflict(store: RunStore, principal: Principal, body: RunCreate, run_id: UUID, trace_id: str,
                              fingerprint: str, correlation: str, idempotency_key: str | None) -> None:
    row = {
        "id": run_id, "tenant_id": principal.tenant_id, "caller_id": principal.caller_id, "role": principal.role,
        "purpose": body.purpose, "scenario": body.scenario,
        "task_preview": get_redactor().text(body.task)[:120], "task_sha256": hashlib.sha256(body.task.encode()).hexdigest(),
        "limits": body.limits.model_dump(), "idempotency_key": idempotency_key, "fingerprint": fingerprint,
        "correlation_id": correlation[:64], "trace_id": trace_id,
    }
    try:
        await store.insert_run(row)
    except IntegrityError as exc:
        raise DomainError(409, "IDEMPOTENCY_CONFLICT", "This Idempotency-Key is already in use") from exc


async def _finish(store: RunStore, principal: Principal, run_id: UUID, body: RunCreate, result: RunResult,
                  settings: Settings) -> dict[str, Any]:
    stop = result.stop
    values = {
        "status": "completed" if stop.reason == "completed" else "failed",
        "reason": stop.reason,
        "error_code": stop_error_code(stop),
        "error_message": get_redactor().text(stop.error_message) if stop.error_message else None,
        "answer": stop.answer,
        "evidence": [item.model_dump() for item in result.evidence],
        "usage": result.usage.model_dump(),
        "limits": body.limits.model_dump(),
        "cost": estimate_cost(result.usage.tokens_in + result.usage.tokens_out, settings),
    }
    await store.finish_run(principal.tenant_id, run_id, values)
    await store.insert_audit(principal.tenant_id, run_id, result.audit)
    row = await store.get_run(principal.tenant_id, run_id)
    assert row is not None
    return row


# Module-level app for `uvicorn app.main:app`. Settings are read at startup, not at import.
app = create_app()
