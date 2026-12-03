"""Tenant-scoped persistence. Every query filters by tenant, and every statement runs in a persistence span."""

import json
from datetime import UTC, datetime
from typing import Any
from uuid import UUID

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine

from .instrumentation.persistence import db_span
from .tools.base import SideEffectStore


def _now() -> datetime:
    return datetime.now(UTC)


class RunStore:
    def __init__(self, engine: AsyncEngine):
        self._engine = engine

    async def insert_run(self, row: dict[str, Any]) -> None:
        values = dict(row, created_at=_now(), evidence=json.dumps([]), usage=json.dumps({}),
                      limits=json.dumps(row["limits"]))
        with db_span("INSERT", "runs_v1", **{"p41.tenant.id": row["tenant_id"], "p41.run.id": str(row["id"])}):
            async with self._engine.begin() as connection:
                await connection.execute(text("""
                    INSERT INTO runs_v1 (id, tenant_id, caller_id, role, purpose, scenario, task_preview, task_sha256,
                      status, limits, evidence, usage, idempotency_key, fingerprint, correlation_id, trace_id, created_at)
                    VALUES (:id, :tenant_id, :caller_id, :role, :purpose, :scenario, :task_preview, :task_sha256,
                      'running', CAST(:limits AS jsonb), CAST(:evidence AS jsonb), CAST(:usage AS jsonb),
                      :idempotency_key, :fingerprint, :correlation_id, :trace_id, :created_at)
                """), values)

    async def find_by_idempotency(self, tenant_id: str, key: str) -> dict[str, Any] | None:
        with db_span("SELECT", "runs_v1", **{"p41.tenant.id": tenant_id}):
            async with self._engine.connect() as connection:
                result = await connection.execute(
                    text("SELECT * FROM runs_v1 WHERE tenant_id = :tenant AND idempotency_key = :key"),
                    {"tenant": tenant_id, "key": key},
                )
                row = result.mappings().first()
                return dict(row) if row else None

    async def get_run(self, tenant_id: str, run_id: UUID) -> dict[str, Any] | None:
        with db_span("SELECT", "runs_v1", **{"p41.tenant.id": tenant_id, "p41.run.id": str(run_id)}):
            async with self._engine.connect() as connection:
                result = await connection.execute(
                    text("SELECT * FROM runs_v1 WHERE tenant_id = :tenant AND id = :id"),
                    {"tenant": tenant_id, "id": run_id},
                )
                row = result.mappings().first()
                return dict(row) if row else None

    async def list_runs(self, tenant_id: str, limit: int) -> list[dict[str, Any]]:
        with db_span("SELECT", "runs_v1", **{"p41.tenant.id": tenant_id}):
            async with self._engine.connect() as connection:
                result = await connection.execute(
                    text("SELECT * FROM runs_v1 WHERE tenant_id = :tenant ORDER BY created_at DESC LIMIT :limit"),
                    {"tenant": tenant_id, "limit": limit},
                )
                return [dict(row) for row in result.mappings().all()]

    async def finish_run(self, tenant_id: str, run_id: UUID, values: dict[str, Any]) -> None:
        payload = dict(values, tenant=tenant_id, id=run_id, finished_at=_now(),
                       evidence=json.dumps(values["evidence"]), usage=json.dumps(values["usage"]),
                       limits=json.dumps(values["limits"]))
        with db_span("UPDATE", "runs_v1", **{"p41.tenant.id": tenant_id, "p41.run.id": str(run_id)}):
            async with self._engine.begin() as connection:
                await connection.execute(text("""
                    UPDATE runs_v1 SET status = :status, termination_reason = :reason, error_code = :error_code,
                      error_message = :error_message, answer = :answer, evidence = CAST(:evidence AS jsonb),
                      usage = CAST(:usage AS jsonb), limits = CAST(:limits AS jsonb),
                      estimated_cost_usd = :cost, finished_at = :finished_at
                    WHERE tenant_id = :tenant AND id = :id
                """), payload)

    async def insert_audit(self, tenant_id: str, run_id: UUID, events: list[dict[str, Any]]) -> None:
        if not events:
            return
        rows = [dict(event, run_id=run_id) for event in events]
        with db_span("INSERT", "run_audit_v1", **{"p41.tenant.id": tenant_id, "p41.run.id": str(run_id)}):
            async with self._engine.begin() as connection:
                await connection.execute(text("""
                    INSERT INTO run_audit_v1 (run_id, seq, action, actor, resource, policy_version, outcome, created_at)
                    VALUES (:run_id, :seq, :action, :actor, :resource, :policy_version, :outcome, :created_at)
                """), rows)

    async def list_audit(self, tenant_id: str, run_id: UUID) -> list[dict[str, Any]]:
        with db_span("SELECT", "run_audit_v1", **{"p41.tenant.id": tenant_id, "p41.run.id": str(run_id)}):
            async with self._engine.connect() as connection:
                result = await connection.execute(text("""
                    SELECT a.seq, a.action, a.actor, a.resource, a.policy_version, a.outcome, a.created_at
                    FROM run_audit_v1 a JOIN runs_v1 r ON r.id = a.run_id
                    WHERE r.tenant_id = :tenant AND a.run_id = :run_id ORDER BY a.seq
                """), {"tenant": tenant_id, "run_id": run_id})
                return [dict(row) for row in result.mappings().all()]

    async def replace_spans(self, tenant_id: str, run_id: UUID, spans: list[dict[str, Any]]) -> None:
        rows = [dict(span, run_id=run_id, attributes=json.dumps(span["attributes"])) for span in spans]
        with db_span("INSERT", "run_spans_v1", **{"p41.tenant.id": tenant_id, "p41.run.id": str(run_id),
                                                  "p41.span.count": len(rows)}):
            async with self._engine.begin() as connection:
                await connection.execute(text("""
                    INSERT INTO run_spans_v1 (run_id, span_id, parent_span_id, seq, name, component, outcome, depth,
                      offset_ms, duration_ms, attributes)
                    SELECT :run_id, :span_id, :parent_span_id, :seq, :name, :component, :outcome, :depth,
                      :offset_ms, :duration_ms, CAST(:attributes AS jsonb)
                    WHERE EXISTS (SELECT 1 FROM runs_v1 WHERE id = :run_id AND tenant_id = :tenant)
                    ON CONFLICT (run_id, span_id) DO NOTHING
                """), [dict(row, tenant=tenant_id) for row in rows])

    async def list_spans(self, tenant_id: str, run_id: UUID) -> list[dict[str, Any]]:
        with db_span("SELECT", "run_spans_v1", **{"p41.tenant.id": tenant_id, "p41.run.id": str(run_id)}):
            async with self._engine.connect() as connection:
                result = await connection.execute(text("""
                    SELECT s.* FROM run_spans_v1 s JOIN runs_v1 r ON r.id = s.run_id
                    WHERE r.tenant_id = :tenant AND s.run_id = :run_id ORDER BY s.seq
                """), {"tenant": tenant_id, "run_id": run_id})
                return [dict(row) for row in result.mappings().all()]

    async def span_counts(self, tenant_id: str) -> dict[str, int]:
        with db_span("SELECT", "run_spans_v1", **{"p41.tenant.id": tenant_id}):
            async with self._engine.connect() as connection:
                result = await connection.execute(text("""
                    SELECT s.component, count(*) AS n FROM run_spans_v1 s JOIN runs_v1 r ON r.id = s.run_id
                    WHERE r.tenant_id = :tenant GROUP BY s.component
                """), {"tenant": tenant_id})
                return {row["component"]: int(row["n"]) for row in result.mappings().all()}

    def side_effects_for(self, tenant_id: str, idempotency_key: str) -> SideEffectStore:
        return _SideEffects(self._engine, tenant_id, idempotency_key)


class _SideEffects:
    """Side-effect records keyed by (tenant, idempotency key, tool). A second write is a no-op."""

    def __init__(self, engine: AsyncEngine, tenant_id: str, key: str):
        self._engine, self._tenant, self._key = engine, tenant_id, key

    async def get(self, tool: str) -> dict[str, Any] | None:
        with db_span("SELECT", "side_effects_v1", **{"p41.tenant.id": self._tenant}):
            async with self._engine.connect() as connection:
                result = await connection.execute(
                    text("SELECT result FROM side_effects_v1 WHERE tenant_id = :t AND idempotency_key = :k AND tool = :tool"),
                    {"t": self._tenant, "k": self._key, "tool": tool},
                )
                row = result.first()
                return dict(row[0]) if row else None

    async def put(self, tool: str, result: dict[str, Any]) -> None:
        with db_span("INSERT", "side_effects_v1", **{"p41.tenant.id": self._tenant}):
            async with self._engine.begin() as connection:
                await connection.execute(text("""
                    INSERT INTO side_effects_v1 (tenant_id, idempotency_key, tool, result, created_at)
                    VALUES (:t, :k, :tool, CAST(:result AS jsonb), :created_at)
                    ON CONFLICT (tenant_id, idempotency_key, tool) DO NOTHING
                """), {"t": self._tenant, "k": self._key, "tool": tool, "result": json.dumps(result),
                       "created_at": _now()})
