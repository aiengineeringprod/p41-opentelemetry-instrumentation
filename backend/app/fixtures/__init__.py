"""Versioned fixture scenarios for the deterministic planner."""

import json
from functools import lru_cache
from importlib import resources
from typing import Any


@lru_cache(maxsize=1)
def load_scenarios() -> dict[str, dict[str, Any]]:
    text = resources.files(__package__).joinpath("scenarios.json").read_text(encoding="utf-8")
    return json.loads(text)["scenarios"]
