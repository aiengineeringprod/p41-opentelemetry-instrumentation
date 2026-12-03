"""Planner protocol. A planner returns one proposal; the runtime treats it as untrusted until validated."""

from dataclasses import dataclass
from typing import Any, Protocol


@dataclass(frozen=True)
class PlanRequest:
    scenario: str
    task: str
    step_index: int
    observations: tuple[dict[str, Any], ...]


@dataclass(frozen=True)
class PlanResult:
    proposal: dict[str, Any]
    response_model: str
    tokens_in: int
    tokens_out: int
    finish_reason: str


class Planner(Protocol):
    provider: str
    model: str

    async def propose(self, request: PlanRequest) -> PlanResult: ...
