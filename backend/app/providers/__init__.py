"""Planner providers behind one protocol. `build_planner` picks the fixture planner unless Azure is configured."""

from ..config import Settings
from .base import Planner, PlanRequest, PlanResult
from .fixture import FixturePlanner


def build_planner(settings: Settings) -> Planner:
    if settings.provider == "azure":
        from .azure_openai import AzureOpenAIPlanner

        return AzureOpenAIPlanner(settings)
    return FixturePlanner()


__all__ = ["PlanRequest", "PlanResult", "Planner", "FixturePlanner", "build_planner"]
