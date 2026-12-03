"""API contract, authorization, tenant isolation, idempotency, failure modes and trace shape.
Runs against the PostgreSQL test database (TEST_DATABASE_URL)."""

import re

from tests.conftest import OPERATOR, PARTNER, READER, STEWARD, headers

BODY = {
    "tenant_id": "learning-lab", "caller_id": "local-operator", "purpose": "Lab trace check",
    "task": "What is (12 + 30) * 2? Use the calculator.", "scenario": "calculator",
}


def _post(client, key, body=None, idem=None, **overrides):
    extra = {"Idempotency-Key": idem} if idem else {}
    return client.post("/v1/runs", json={**BODY, **(body or {}), **overrides}, headers={**headers(key), **extra})


def _trace(client, run_id, key=OPERATOR):
    response = client.get(f"/v1/runs/{run_id}/trace", headers=headers(key))
    assert response.status_code == 200, response.text
    return response.json()


def test_health_and_readiness(client):
    assert client.get("/health/live").json() == {"status": "live"}
    ready = client.get("/health/ready")
    assert ready.status_code == 200 and ready.json()["database"] == "ok"


def test_requests_without_a_valid_key_are_refused(client):
    assert client.get("/v1/session").status_code == 401
    response = client.get("/v1/session", headers=headers("not-a-real-key-0123456789abcdefghijk"))
    assert response.status_code == 401
    assert response.json()["error"]["code"] == "AUTHENTICATION_REQUIRED"
    assert "request_id" in response.json()


def test_session_reports_the_credential_identity(client):
    body = client.get("/v1/session", headers=headers(PARTNER)).json()
    assert body["tenant_id"] == "partner-tenant" and body["role"] == "operator"
    assert body["provider"] == "fixture" and body["otlp_export"] is False


def test_reader_cannot_start_a_run(client):
    response = _post(client, READER, caller_id="local-reader")
    assert response.status_code == 403 and response.json()["error"]["code"] == "ROLE_REQUIRED"


def test_identity_in_the_body_must_match_the_credential(client):
    response = _post(client, OPERATOR, tenant_id="partner-tenant")
    assert response.status_code == 403 and response.json()["error"]["code"] == "IDENTITY_MISMATCH"


def test_validation_boundaries_return_422_with_the_error_envelope(client):
    assert _post(client, OPERATOR, task="ab").status_code == 422
    assert _post(client, OPERATOR, scenario="nope").status_code == 422
    assert _post(client, OPERATOR, unexpected="field").status_code == 422
    response = _post(client, OPERATOR, purpose="abcd")
    assert response.json()["error"]["code"] == "VALIDATION_FAILED"


def test_calculator_run_completes_with_evidence_and_a_trace_id(client):
    response = _post(client, OPERATOR)
    assert response.status_code == 201
    run = response.json()
    assert run["status"] == "completed" and run["termination_reason"] == "completed"
    assert run["answer"].startswith("(12 + 30) * 2 = 84")
    assert len(run["evidence"]) == 1 and run["evidence"][0]["trust"] == "untrusted"
    assert re.fullmatch(r"[0-9a-f]{32}", run["trace_id"])
    assert run["usage"]["tool_calls"] == 1 and run["usage"]["steps"] == 2


def test_trace_has_ingress_root_and_parent_child_links_for_every_component(client):
    run = _post(client, OPERATOR).json()
    spans = _trace(client, run["id"])["spans"]
    by_name = {span["name"]: span for span in spans}
    root = by_name["POST /v1/runs"]
    assert root["parent_span_id"] is None and root["component"] == "ingress" and root["depth"] == 0
    agent = by_name["invoke_agent p41-bounded-triage-agent"]
    assert agent["parent_span_id"] == root["span_id"]
    ids = {span["span_id"]: span for span in spans}
    for span in spans:
        if span["parent_span_id"] is not None:
            assert span["parent_span_id"] in ids, span["name"]
    chat = next(span for span in spans if span["name"].startswith("chat "))
    assert chat["parent_span_id"] == agent["span_id"] and chat["component"] == "model"
    assert {span["component"] for span in spans} >= {"ingress", "agent", "model", "validate", "policy", "tool",
                                                     "verify", "persist"}
    assert any(span["name"] == "INSERT runs_v1" and span["component"] == "persist" for span in spans)
    assert [span["seq"] for span in spans] == sorted(span["seq"] for span in spans)


def test_transient_failures_are_retried_and_counted(client):
    run = _post(client, OPERATOR, scenario="transient-retry").json()
    assert run["termination_reason"] == "completed" and run["usage"]["retries"] == 2
    tool_spans = [s for s in _trace(client, run["id"])["spans"] if s["name"] == "execute_tool flaky_service"]
    assert [s["status"] for s in tool_spans] == ["error", "error", "ok"]


def test_slow_upstream_ends_in_dependency_failed_with_timeout_spans(client):
    run = _post(client, OPERATOR, scenario="slow-timeout").json()
    assert run["status"] == "failed" and run["termination_reason"] == "dependency_failed"
    assert run["error_code"] == "DEPENDENCY_FAILED"
    statuses = [s["status"] for s in _trace(client, run["id"])["spans"] if s["name"] == "execute_tool flaky_service"]
    assert statuses == ["timeout", "timeout", "timeout"]


def test_lost_response_is_unknown_outcome_and_not_retried(client):
    run = _post(client, STEWARD, caller_id="local-steward", scenario="lost-response", idem="notify-lost-1").json()
    assert run["termination_reason"] == "unknown_outcome" and run["error_code"] == "UNKNOWN_REMOTE_OUTCOME"
    tool_spans = [s for s in _trace(client, run["id"])["spans"] if s["name"] == "execute_tool notify"]
    assert len(tool_spans) == 1 and tool_spans[0]["status"] == "unknown"


def test_operator_cannot_run_a_steward_only_tool(client):
    run = _post(client, OPERATOR, scenario="lost-response", idem="notify-op-1").json()
    assert run["termination_reason"] == "policy_denied" and run["error_code"] == "POLICY_DENIED"


def test_runaway_loop_stops_at_the_tool_budget(client):
    run = _post(client, OPERATOR, scenario="runaway-loop").json()
    assert run["termination_reason"] == "budget_exhausted" and run["error_code"] == "TOOL_BUDGET_EXHAUSTED"
    assert run["usage"]["tool_calls"] == 4


def test_bad_proposal_with_tenant_field_is_rejected_by_the_contract(client):
    run = _post(client, OPERATOR, scenario="bad-proposal").json()
    assert run["termination_reason"] == "validation_failed" and run["error_code"] == "PROPOSAL_INVALID"
    validate = [s for s in _trace(client, run["id"])["spans"] if s["name"] == "validate.proposal"][0]
    assert validate["status"] == "error"


def test_unregistered_tool_is_denied_by_default_and_audited(client):
    run = _post(client, OPERATOR, scenario="denied-tool").json()
    assert run["termination_reason"] == "policy_denied"
    audit = client.get(f"/v1/runs/{run['id']}/audit", headers=headers(OPERATOR)).json()
    assert any(event["action"] == "tool.authorize" and event["outcome"] == "denied" for event in audit)


def test_injected_instruction_in_retrieved_text_is_flagged(client):
    run = _post(client, OPERATOR, scenario="policy-lookup").json()
    assert run["termination_reason"] == "completed"
    assert run["usage"]["injection_flags"] == 1
    audit = client.get(f"/v1/runs/{run['id']}/audit", headers=headers(OPERATOR)).json()
    assert any(event["outcome"] == "flagged" for event in audit)


def test_idempotency_key_replays_the_same_run_and_rejects_a_changed_body(client):
    first = _post(client, OPERATOR, idem="replay-key-1")
    assert first.status_code == 201
    again = _post(client, OPERATOR, idem="replay-key-1")
    assert again.status_code == 200 and again.json()["id"] == first.json()["id"]
    changed = _post(client, OPERATOR, idem="replay-key-1", task="A different task entirely")
    assert changed.status_code == 409 and changed.json()["error"]["code"] == "IDEMPOTENCY_CONFLICT"


def test_tenant_isolation_hides_other_tenants_runs(client):
    run = _post(client, OPERATOR).json()
    assert client.get(f"/v1/runs/{run['id']}", headers=headers(PARTNER)).status_code == 404
    assert client.get(f"/v1/runs/{run['id']}/trace", headers=headers(PARTNER)).status_code == 404
    assert client.get(f"/v1/runs/{run['id']}/audit", headers=headers(PARTNER)).json() == []
    listed = client.get("/v1/runs", headers=headers(PARTNER)).json()
    assert all(item["tenant_id"] == "partner-tenant" for item in listed)


def test_no_secret_or_email_reaches_the_stored_trace(client):
    secret = "sk-live-TRACECHECK0123456789"
    run = _post(client, OPERATOR, task=f"Summarise with key {secret} for ops.lead@example.com",
                purpose="Check redaction at rest").json()
    text = str(_trace(client, run["id"]))
    assert secret not in text and "ops.lead@example.com" not in text


def test_ops_summary_and_code_allowlist(client):
    _post(client, OPERATOR)
    summary = client.get("/v1/ops/summary", headers=headers(OPERATOR)).json()
    assert summary["window_runs"] >= 1 and summary["spans_recorded"] > 0
    assert summary["latency_ms"]["p50"] >= 0 and "tool" in summary["spans_by_component"]
    assert client.get("/v1/code/agent", headers=headers(READER)).status_code == 200
    blocked = client.get("/v1/code/settings", headers=headers(READER))
    assert blocked.status_code == 404 and blocked.json()["error"]["code"] == "MODULE_NOT_ALLOWED"


def test_unknown_run_is_404_and_bad_id_is_422(client):
    assert client.get("/v1/runs/00000000-0000-0000-0000-000000000000", headers=headers(READER)).status_code == 404
    assert client.get("/v1/runs/not-a-uuid", headers=headers(READER)).status_code == 422
