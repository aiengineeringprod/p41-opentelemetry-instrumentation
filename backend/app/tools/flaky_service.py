"""Flaky upstream: a deterministic fault injector used to test retries (transient) and deadlines (slow)."""

import asyncio
from typing import Any

from .base import ToolContext, ToolError, ToolSpec

SPEC = ToolSpec(
    name="flaky_service",
    description="Simulated upstream with scripted transient failures or slow responses (test fault injector).",
    required_role="operator",
    schema_hint={"mode": "ok | transient | slow", "fail_times": "0 to 3", "delay_seconds": "0 to 5"},
)


async def run(arguments: dict[str, Any], context: ToolContext) -> dict[str, Any]:
    mode = arguments.get("mode", "ok")
    if mode == "transient":
        fail_times = int(arguments.get("fail_times", 1))
        if context.attempt <= min(max(fail_times, 0), 3):
            raise ToolError("UPSTREAM_UNAVAILABLE", "Upstream returned a transient error", transient=True)
        return {"status": "recovered", "attempt": context.attempt}
    if mode == "slow":
        await asyncio.sleep(min(float(arguments.get("delay_seconds", 1)), 5.0))
        return {"status": "late", "attempt": context.attempt}
    if mode == "ok":
        return {"status": "ok", "attempt": context.attempt}
    raise ToolError("INVALID_ARGUMENT", "mode must be ok, transient or slow")
