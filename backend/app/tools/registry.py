"""Tool registry and authorization. Deny by default: unknown names and insufficient roles are refused."""

from types import ModuleType
from typing import Any

from ..contracts import role_at_least
from . import calculator, flaky_service, notify, policy_lookup
from .base import ToolRun, ToolSpec

_MODULES: tuple[ModuleType, ...] = (calculator, policy_lookup, flaky_service, notify)
TOOLS: dict[str, tuple[ToolSpec, ToolRun]] = {module.SPEC.name: (module.SPEC, module.run) for module in _MODULES}


def decide(name: str, role: str) -> tuple[bool, str]:
    if name not in TOOLS:
        return False, "tool_not_registered"
    spec, _ = TOOLS[name]
    if not role_at_least(role, spec.required_role):
        return False, "role_insufficient"
    return True, "role_allowed"


def catalogue() -> list[dict[str, Any]]:
    return [
        {
            "name": spec.name,
            "description": spec.description,
            "required_role": spec.required_role,
            "side_effect": spec.side_effect,
            "requires_idempotency_key": spec.requires_idempotency_key,
        }
        for spec, _ in TOOLS.values()
    ]
