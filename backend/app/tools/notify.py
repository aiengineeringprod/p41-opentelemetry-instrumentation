"""Notify: a side-effecting tool. Requires an idempotency key, records its side effect once per key,
and can simulate a lost response, which is reported as unknown_outcome and never retried silently."""

import hashlib
from typing import Any

from .base import ToolContext, ToolError, ToolSpec, UnknownRemoteOutcome

SPEC = ToolSpec(
    name="notify",
    description="Send a notification (side effect). Requires steward role and an Idempotency-Key.",
    required_role="steward",
    side_effect=True,
    requires_idempotency_key=True,
    schema_hint={"mode": "ok | lost_response", "message": "string, max 140 characters"},
)


async def run(arguments: dict[str, Any], context: ToolContext) -> dict[str, Any]:
    if not context.idempotency_key or context.side_effects is None:
        raise ToolError("IDEMPOTENCY_KEY_REQUIRED", "notify needs an Idempotency-Key")
    message = str(arguments.get("message", ""))[:140]
    digest = hashlib.sha256(message.encode()).hexdigest()
    previous = await context.side_effects.get("notify")
    if previous is not None:
        return {**previous, "replayed": True}
    result = {"delivered": True, "message_sha256": digest}
    await context.side_effects.put("notify", result)
    if arguments.get("mode") == "lost_response":
        # The side effect is stored, but the caller never sees the response.
        raise UnknownRemoteOutcome("response lost after the side effect was recorded")
    return {**result, "replayed": False}
