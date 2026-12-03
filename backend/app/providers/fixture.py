"""Deterministic planner. Each scenario is a fixed script, so every trace in the lab is reproducible offline."""

import json
import math
from typing import Any

from ..fixtures import load_scenarios
from .base import PlanRequest, PlanResult


class FixturePlanner:
    provider = "fixture"
    model = "fixture-planner-v1"

    async def propose(self, request: PlanRequest) -> PlanResult:
        scenario = load_scenarios()[request.scenario]
        steps: list[dict[str, Any]] = scenario["steps"]
        index = request.step_index
        if index < len(steps):
            proposal = steps[index]
        elif scenario.get("repeat_last"):
            proposal = steps[-1]
        else:
            proposal = {"action": "final", "answer": scenario["final_answer"]}
        prompt_chars = len(request.task) + sum(len(json.dumps(item)) for item in request.observations)
        return PlanResult(
            proposal=proposal,
            response_model=self.model,
            tokens_in=math.ceil(prompt_chars / 4) + 40,
            tokens_out=math.ceil(len(json.dumps(proposal)) / 4),
            finish_reason="tool_calls" if proposal.get("action") == "tool" else "stop",
        )
