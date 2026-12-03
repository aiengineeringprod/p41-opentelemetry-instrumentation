# Architecture

```text
 client (X-API-Key)
   |
   v
[ingress]  POST /v1/runs  ----------------------------------------- root span (SERVER)
   |  persist: INSERT runs_v1 (INSERT span)
   v
[agent]  invoke_agent p41-bounded-triage-agent
   |   loop, until a final answer or a stop:
   |   [model]     chat <model>          (CLIENT, GenAI attributes, no prompt text)
   |   [validate]  validate.proposal     (ModelProposal, extra="forbid")
   |   [policy]    policy.authorize      (deny by default, role gate)
   |   [tool]      execute_tool <name>   (one span per attempt; retries are siblings)
   |   [verify]    verify.screen_content (untrusted text; flags, never executes)
   |   [verify]    verify.answer         (grounded in evidence; redacted)
   v
[persist] UPDATE runs_v1, INSERT run_audit_v1  (one span per statement)
   |
   v   after the ingress span ends: collected spans -> run_spans_v1
[UI / API]  GET /v1/runs/{id}/trace  -> waterfall
   
 telemetry out:  in-memory exporter (tests)  |  OTLP/HTTP -> otel-collector:4318 (Compose)
```

## Components and files

| Component | File | Spans |
| --- | --- | --- |
| Ingress | `app/instrumentation/ingress.py` | root server span per run request |
| Model | `app/instrumentation/model.py` | `chat <model>` (CLIENT) |
| Tools | `app/instrumentation/tools.py` | `execute_tool <name>` per attempt |
| Policy | `app/instrumentation/policy.py` | `policy.authorize` |
| Validate and verify | `app/instrumentation/verify.py` | `validate.proposal`, `verify.screen_content`, `verify.answer` |
| Persistence | `app/instrumentation/persistence.py` | `<SQL verb> <collection>` (CLIENT); also the span-to-row conversion |
| Agent loop | `app/agent.py` | `invoke_agent p41-bounded-triage-agent` |
| Telemetry core | `app/telemetry.py` | provider, trace collector, in-memory exporter, `component_span` |
| Redaction | `app/redaction.py` | applied in `component_span` and when rows are stored |

## Run lifecycle and outcomes

1. Authenticate (`X-API-Key`), check identity match and role (operator or steward).
2. Idempotency: the same key and body return the stored run (200). A different body is 409.
3. Insert the run as `running`, then loop: each planner decision uses one step; each tool call uses one tool-call budget; each attempt waits at most `min(attempt timeout, remaining deadline)`.
4. Stop with exactly one reason: `completed`, `budget_exhausted`, `timed_out`, `policy_denied`, `dependency_failed`, `unknown_outcome`, `validation_failed` or `internal_failure`.
5. Store the run, its audit events, and its spans. Return the run with `trace_id`.

## Data

Tables: `runs_v1`, `run_spans_v1` (one row per span: parent, component, outcome, depth, offsets, redacted attributes),
`run_audit_v1`, `side_effects_v1` (one record per tenant, idempotency key and tool). Every query filters by tenant.

## Design choices

- FastAPI's native telemetry is off so that all exported spans pass the redactor (ADR 0002).
- Redaction happens at attribute creation (ADR 0001).
- The loop is explicit code instead of a LangGraph graph (ADR 0003).
