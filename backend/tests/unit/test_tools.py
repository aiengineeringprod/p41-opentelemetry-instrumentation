"""Tool behaviour and the deny-by-default registry."""

import asyncio

import pytest

from app.tools import calculator, flaky_service, policy_lookup
from app.tools.base import ToolContext, ToolError, UnknownRemoteOutcome
from app.tools.registry import decide

CTX = ToolContext(attempt=1, idempotency_key=None, side_effects=None)


async def test_calculator_evaluates_arithmetic():
    assert (await calculator.run({"expression": "(12+30)*2"}, CTX))["value"] == 84.0


@pytest.mark.parametrize("expression", ["__import__('os')", "2 ** 8", "", "1 +"])
async def test_calculator_rejects_names_calls_powers_and_syntax(expression):
    with pytest.raises(ToolError) as info:
        await calculator.run({"expression": expression}, CTX)
    assert info.value.code == "INVALID_ARGUMENT"


async def test_policy_lookup_unknown_document_is_not_found():
    with pytest.raises(ToolError) as info:
        await policy_lookup.run({"doc_id": "POL-999"}, CTX)
    assert info.value.code == "NOT_FOUND"


async def test_flaky_service_fails_transiently_then_recovers():
    first = ToolContext(attempt=1, idempotency_key=None, side_effects=None)
    third = ToolContext(attempt=3, idempotency_key=None, side_effects=None)
    with pytest.raises(ToolError) as info:
        await flaky_service.run({"mode": "transient", "fail_times": 2}, first)
    assert info.value.transient is True
    assert (await flaky_service.run({"mode": "transient", "fail_times": 2}, third))["status"] == "recovered"


async def test_slow_mode_is_bounded_by_the_caller_timeout():
    with pytest.raises(TimeoutError):
        await asyncio.wait_for(flaky_service.run({"mode": "slow", "delay_seconds": 5}, CTX), timeout=0.05)


async def test_notify_without_idempotency_key_is_refused():
    from app.tools import notify

    with pytest.raises(ToolError) as info:
        await notify.run({"message": "hi"}, CTX)
    assert info.value.code == "IDEMPOTENCY_KEY_REQUIRED"


def test_registry_denies_unknown_tools_and_insufficient_roles():
    assert decide("admin_export", "steward") == (False, "tool_not_registered")
    assert decide("notify", "operator") == (False, "role_insufficient")
    assert decide("notify", "steward") == (True, "role_allowed")
    assert decide("calculator", "reader") == (True, "role_allowed")


def test_unknown_outcome_is_not_retryable_by_type():
    assert UnknownRemoteOutcome.p41_outcome == "unknown"
    assert ToolError.p41_outcome == "error"
