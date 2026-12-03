"""Tool contract shared by every tool module."""

from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from typing import Any, Protocol

from ..contracts import Role


class ToolError(Exception):
    """A tool failed. `transient` errors may be retried; others are reported to the caller as they are."""

    p41_outcome = "error"

    def __init__(self, code: str, message: str, transient: bool = False):
        super().__init__(message)
        self.code = code
        self.transient = transient


class UnknownRemoteOutcome(Exception):
    """A side effect may have happened but the response was lost. Never retried without the same key."""

    p41_outcome = "unknown"


class SideEffectStore(Protocol):
    async def get(self, tool: str) -> dict[str, Any] | None: ...
    async def put(self, tool: str, result: dict[str, Any]) -> None: ...


@dataclass(frozen=True)
class ToolContext:
    attempt: int
    idempotency_key: str | None
    side_effects: SideEffectStore | None


@dataclass(frozen=True)
class ToolSpec:
    name: str
    description: str
    required_role: Role
    side_effect: bool = False
    requires_idempotency_key: bool = False
    schema_hint: dict[str, Any] = field(default_factory=dict)


ToolRun = Callable[[dict[str, Any], ToolContext], Awaitable[dict[str, Any]]]
