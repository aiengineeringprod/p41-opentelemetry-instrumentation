# Verification

## Current fixture container release (2026-12-06)

The isolated Compose runner passed configuration, image builds, service readiness,
HTTP/OpenAPI/Swagger smoke checks, **70 backend, 18 frontend and 6 browser tests**,
with no skips and successful owned-stack cleanup. Nine working README-linked
captures were refreshed. Browser scenarios check completed and failed traces,
GenAI usage attributes, operational span counts, source/API content, quiz grading,
key redaction and at most one pixel of mobile overflow.

The Knowledge Base now maps labels to icons rather than indexing a five-icon array
with six labels. A component regression covers the initial render. Connection
checks respect the retained key form and require its value to be cleared. The
initial failed report and redacted logs remain recorded.

Evidence: [`results.json`](../../../quality/ci-checks/p41-browser-release/results.json).
Repeat from the project root:

```bash
python3 .github/scripts/compose_ci.py --project-id p41 --browser
```

The collector starts as an API dependency, but end-to-end collector delivery is
not independently asserted by this gate. This is source-fingerprinted fixture
worktree evidence using temporary credentials/databases, not clean-checkout
reproduction, hosted Actions, live Azure or independent acceptance. Existing
databases were preserved.

## Historical native verification

Build date: 2026-12-03. Everything below was run on one macOS machine. The results are reported as they were observed.

## Environment and deviations

| Item | Standard or PRD | What was used |
| --- | --- | --- |
| Docker Compose | `docker compose up --build -d` | **Not run.** `docker info` did not respond, so Docker was not restarted. Compose and collector files were parsed as YAML only. |
| PostgreSQL | 16 (Compose) | Native PostgreSQL 17 on 127.0.0.1:55465 (databases `p41`, `p41_test`) |
| Python | 3.11+ | Python 3.14 venv in the scratch area (outside the project). The Docker image targets 3.11 and was not built. |
| Node | 20+ | Node 26 for install, type check, Vitest and build |
| Vitest path | colon-free path | Vitest and the build ran from a colon-free mirror copy in the scratch area; the workspace path contains a colon |
| Azure OpenAI | live calls | **Not verified.** Azure is unreachable here. Fixture mode only. |
| LangGraph | "where the project uses them" | Not used. The bounded loop is explicit code in `app/agent.py`. |

## Commands and results

| Check | Command (summary) | Result |
| --- | --- | --- |
| Backend tests | `pytest -q` against PostgreSQL 17 | **70 passed**, 0 failed (46 unit, 21 integration, 3 adversarial) |
| Backend lint | `ruff check app tests` | All checks passed |
| Frontend types | `tsc --noEmit` | Passed |
| Frontend unit | `vitest run` (colon-free mirror) | **17 passed**, 0 failed (2 files: logic and quiz) |
| Frontend build | `npm run build` (tsc + vite build) | Passed |
| OpenAPI export | `GET /openapi.json` from the running API | Saved to `api/openapi.json`: 12 operations |
| Scenario smoke | eight scenarios over HTTP | Each ended with its expected reason (see the scenario table below) |
| Browser suite | Playwright via `node node_modules/@playwright/test/cli.js test` | **6 passed**, 0 failed |
| Screenshots | written by the browser suite | **9 PNG files** in `docs/screenshots/` |
| Compose | `docker compose config --quiet`, `up --build -d`, `/health/ready` | **Not run** (see above) |

Scenario smoke results (native API, operator key, one run each):

| Scenario | Termination reason | Error code | Tool calls | Retries |
| --- | --- | --- | --- | --- |
| calculator | completed | none | 1 | 0 |
| policy-lookup | completed (injection flagged) | none | 1 | 0 |
| transient-retry | completed | none | 1 | 2 |
| slow-timeout | dependency_failed | DEPENDENCY_FAILED | 1 | 2 |
| lost-response (steward key) | unknown_outcome | UNKNOWN_REMOTE_OUTCOME | 1 | 0 |
| runaway-loop | budget_exhausted | TOOL_BUDGET_EXHAUSTED | 4 | 0 |
| bad-proposal | validation_failed | PROPOSAL_INVALID | 0 | 0 |
| denied-tool | policy_denied | POLICY_DENIED | 0 | 0 |

## PRD acceptance criteria (section 12) mapped to tests

| Criterion | Evidence | Status |
| --- | --- | --- |
| Setup and execution from a clean checkout with documented commands | README native path run end to end (API, UI, browser suite). `test_health_and_readiness` covers `/health/live` and `/health/ready`. | Partly verified: native yes, Compose **no** |
| API contracts and configuration are versioned | `test_session_reports_the_credential_identity` (api_version, policy_version); `fixtures/scenarios.json` carries a `version`; `unit/test_contracts.py` pins request bounds. | Verified |
| At least 10 positive, negative and boundary cases | `unit/test_contracts.py` (task length 2/3/500/501, purpose 4/5, budget bounds, unknown scenario, extra fields, proposal identity fields, role ordering); `unit/test_tools.py` (invalid expressions, not-found, idempotency-key required); `integration/test_api.py::test_validation_boundaries_return_422_with_the_error_envelope`. | Verified (about 30 cases) |
| Authorization and tenant isolation tests pass | `test_requests_without_a_valid_key_are_refused`, `test_reader_cannot_start_a_run`, `test_identity_in_the_body_must_match_the_credential`, `test_operator_cannot_run_a_steward_only_tool`, `test_unregistered_tool_is_denied_by_default_and_audited`, `test_tenant_isolation_hides_other_tenants_runs`, `unit/test_spans.py::test_policy_denial_is_recorded_on_the_authorize_span`. | Verified |
| Timeout, retry and unknown-outcome behaviour demonstrated | `test_transient_failures_are_retried_and_counted` (two retries, spans error/error/ok); `test_slow_upstream_ends_in_dependency_failed_with_timeout_spans` (three timeout spans); `test_lost_response_is_unknown_outcome_and_not_retried` (one span, unknown); `unit/test_spans.py::test_deadline_stops_the_run_with_timed_out`; `test_idempotency_key_replays_the_same_run_and_rejects_a_changed_body`. | Verified |
| Traces and operational metrics are queryable | `test_trace_has_ingress_root_and_parent_child_links_for_every_component`; `test_ops_summary_and_code_allowlist`; `test_audit` paths via `test_injected_instruction_in_retrieved_text_is_flagged`. | Verified (in-app store; no external backend) |
| README includes architecture, local run, test, security and troubleshooting | README sections: run, what it shows, local run, tests, security, troubleshooting, limitations. | Reviewed by hand |
| Known limitations and deferred production controls documented | README "Known limitations and deferred controls"; `security/threat-model.md` residual risks. | Reviewed by hand |

## Telemetry requirements mapped to tests

| Requirement | Test |
| --- | --- |
| Span names | `unit/test_spans.py::test_calculator_run_emits_the_expected_span_tree`; integration trace test |
| Parent-child links | `unit/test_spans.py` (children of `invoke_agent` share its span id); `test_trace_has_ingress_root...` (every parent id resolves in the trace) |
| GenAI semantic-convention attributes | `unit/test_spans.py::test_model_span_uses_genai_attributes_and_never_records_prompt_text`, `test_tool_span_carries_tool_identity_and_attempt` |
| Attribute redaction | `unit/test_redaction.py` (secret shapes, literal keys, sensitive keys, numeric counts kept, truncation) |
| No secret in any exported span | `adversarial/test_no_secret_exported.py` (tool arguments, exception text, email, token; scans names, attributes, status, events of every span); `integration/test_api.py::test_no_secret_or_email_reaches_the_stored_trace` |
| Injected instructions flagged, not executed | `adversarial/test_no_secret_exported.py::test_injected_instruction_is_flagged_and_not_executed`; integration `test_injected_instruction_in_retrieved_text_is_flagged` |
| Waterfall shows spans, durations, redacted attributes | `frontend/src/logic.test.ts` (layout, depth, budgets); Playwright `run lab` test and `trace-waterfall.png` |
| Knowledge Base tracks have at least seven questions each (four tracks) | `frontend/src/logic.test.ts` ("at least four tracks with at least seven questions"); `Quiz.test.tsx` |

## Screenshots

`docs/screenshots/`: `run-lab.png`, `trace-waterfall.png`, `failure-trace.png`, `operations.png`, `knowledge-about.png`,
`code-explained.png`, `api-explorer.png`, `understanding.png`, `mobile.png`. They were captured from the native UI on
port 5241 against the native API on port 8241, with a local operator key. The key is not shown in any screenshot.

## Not verified

- Docker Compose: no `docker compose config`, no `up --build`, no `/health/ready` through the UI container, no compose-based tests. Docker did not respond.
- Docker images: the backend and frontend Dockerfiles were not built.
- Azure OpenAI: no live chat call. The adapter is implemented and not exercised.
- Azure Bicep: not compiled or deployed.
- Live OTLP export: the exporter code path is set up when the endpoint is set, but no collector was running during the build, so no span was received over HTTP. Export was checked only through the in-memory exporter.
- Performance: no load test, no latency benchmark, no cost measurement beyond the token estimate.
- Cancellation endpoint: not implemented (deferred).
