"""Contract boundaries: positive, negative and boundary cases for requests and model proposals."""

import pytest
from pydantic import ValidationError

from app.contracts import BudgetLimits, ModelProposal, RunCreate, role_at_least

BASE = {"tenant_id": "learning-lab", "caller_id": "local-operator", "purpose": "Trace one run",
        "task": "What is 2 + 2?", "scenario": "calculator"}


def test_valid_run_request_uses_default_limits():
    run = RunCreate(**BASE)
    assert run.limits.step_budget == 6 and run.limits.max_retries == 2


@pytest.mark.parametrize("task, ok", [("ab", False), ("abc", True), ("x" * 500, True), ("x" * 501, False)])
def test_task_length_boundaries(task, ok):
    if ok:
        RunCreate(**{**BASE, "task": task})
    else:
        with pytest.raises(ValidationError):
            RunCreate(**{**BASE, "task": task})


@pytest.mark.parametrize("purpose, ok", [("abcd", False), ("abcde", True)])
def test_purpose_minimum_length(purpose, ok):
    if ok:
        RunCreate(**{**BASE, "purpose": purpose})
    else:
        with pytest.raises(ValidationError):
            RunCreate(**{**BASE, "purpose": purpose})


def test_unknown_scenario_and_extra_fields_are_rejected():
    with pytest.raises(ValidationError):
        RunCreate(**{**BASE, "scenario": "does-not-exist"})
    with pytest.raises(ValidationError):
        RunCreate(**BASE, role="steward")


@pytest.mark.parametrize("field, value, ok", [
    ("step_budget", 0, False), ("step_budget", 1, True), ("step_budget", 12, True), ("step_budget", 13, False),
    ("token_budget", 199, False), ("token_budget", 200, True), ("max_retries", 4, False),
    ("deadline_seconds", 31, False),
])
def test_budget_limit_boundaries(field, value, ok):
    if ok:
        BudgetLimits(**{field: value})
    else:
        with pytest.raises(ValidationError):
            BudgetLimits(**{field: value})


def test_model_proposal_cannot_carry_identity_fields():
    assert ModelProposal.model_validate({"action": "tool", "tool": "calculator", "arguments": {}}).tool == "calculator"
    with pytest.raises(ValidationError):
        ModelProposal.model_validate({"action": "tool", "tool": "calculator", "tenant_id": "other"})
    with pytest.raises(ValidationError):
        ModelProposal.model_validate({"action": "delete_everything"})


@pytest.mark.parametrize("role, minimum, expected", [
    ("reader", "reader", True), ("reader", "operator", False), ("operator", "steward", False),
    ("steward", "operator", True),
])
def test_role_ordering(role, minimum, expected):
    assert role_at_least(role, minimum) is expected
