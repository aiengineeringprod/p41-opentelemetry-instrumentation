"""Scripted planner used by the adversarial and budget tests. It returns exactly the proposals it is given."""

from app.providers.base import PlanRequest, PlanResult


class ScriptedPlanner:
    provider = "scripted"
    model = "scripted-planner"

    def __init__(self, proposals: list[dict], repeat_last: bool = False):
        self._proposals = proposals
        self._repeat = repeat_last

    async def propose(self, request: PlanRequest) -> PlanResult:
        index = min(request.step_index, len(self._proposals) - 1) if self._repeat else request.step_index
        proposal = self._proposals[index] if index < len(self._proposals) else {"action": "final", "answer": "done"}
        return PlanResult(proposal=proposal, response_model=self.model, tokens_in=10, tokens_out=5,
                          finish_reason="stop")
