# P41 | OpenTelemetry instrumentation for a bounded agent runtime

## Run with Docker Compose (primary path)

```bash
cp .env.example .env          # then replace every value in .env (it is git-ignored)
docker compose up --build -d
curl -s http://127.0.0.1:5241/health/ready  # UI port proxies to the API; the API itself is internal to Compose
open http://127.0.0.1:5241    # paste the P41_OPERATOR_KEY value from .env into "Connect"
```

Compose starts PostgreSQL 16, the API (FastAPI, `MODEL_PROVIDER=fixture`), an OpenTelemetry Collector that receives
OTLP/HTTP on port 4318 and logs the spans, and the UI behind nginx on `127.0.0.1:5241`.
Run the tests in containers with `docker compose --profile test run --rm tests` and `docker compose --profile test run --rm ui-tests`.

> **Verification status:** Docker Compose was **not run** in the build that produced this README. The Docker engine did not
> respond during the build. The compose and collector files were parsed as YAML and reviewed, and the same services were run
> natively (see `docs/verification.md`). Treat `docker compose up` as unverified until you run it.

## What it shows

Every run produces one trace. A run is a bounded planner loop, and each stage is a span:

- **ingress**: the `POST /v1/runs` request (the root span, with tenant, caller and role)
- **agent loop**: `invoke_agent p41-bounded-triage-agent`
- **model**: one `chat <model>` span per planner decision, with GenAI attributes (`gen_ai.operation.name`, `gen_ai.request.model`, `gen_ai.usage.input_tokens`, `gen_ai.usage.output_tokens`). The prompt text is never recorded, only its SHA-256 and length.
- **validate**, **policy** (deny-by-default authorization), **tool** (one `execute_tool` span per attempt, so retries are visible), **verify** (untrusted-content screening, answer grounding)
- **persist**: one span per SQL statement

Attributes are redacted when a span is created, so secrets and personal data never reach an exporter. Spans are exported
to an in-memory exporter in tests and to OTLP/HTTP when `OTEL_EXPORTER_OTLP_ENDPOINT` is set. The UI reads the same spans
from PostgreSQL and draws them as an animated waterfall with redacted attribute values.

Screenshots (captured from the native run, see `docs/verification.md`):

| Run Lab with the budgets and audit trail | Trace waterfall for one run |
| --- | --- |
| ![Run Lab](docs/screenshots/run-lab.png) | ![Trace waterfall](docs/screenshots/trace-waterfall.png) |

| Failure run (deadline and retries) | Operations |
| --- | --- |
| ![Failure trace](docs/screenshots/failure-trace.png) | ![Operations](docs/screenshots/operations.png) |

| About this Project | Code Explained |
| --- | --- |
| ![About](docs/screenshots/knowledge-about.png) | ![Code Explained](docs/screenshots/code-explained.png) |

| API Explorer | Check My Understanding |
| --- | --- |
| ![API Explorer](docs/screenshots/api-explorer.png) | ![Check My Understanding](docs/screenshots/understanding.png) |

Phone width: ![Mobile](docs/screenshots/mobile.png)

## Local run without Docker (what was verified)

Requirements: Python 3.11+, Node 22, PostgreSQL 16 or 17.

```bash
# API on 127.0.0.1:8241 (PostgreSQL on 127.0.0.1:55465 in the verification run)
cd backend && python -m venv .venv && . .venv/bin/activate && pip install '.[test]'
export DATABASE_URL=postgresql+asyncpg://USER:PASS@127.0.0.1:55465/p41
export AUTH_KEYS='{"<steward key>":{"tenant_id":"learning-lab","caller_id":"local-steward","role":"steward"}, "<operator key>":{"tenant_id":"learning-lab","caller_id":"local-operator","role":"operator"}}'
uvicorn app.main:app --host 127.0.0.1 --port 8241

# UI on 127.0.0.1:5241 (proxies /v1, /health, /openapi.json, /docs to the API)
cd ../frontend && npm ci && npm run build && npm run preview -- --port 5241 --strictPort
```

Keys must be random and at least 32 characters. Never commit them.

## Tests

```bash
cd backend && TEST_DATABASE_URL=postgresql+asyncpg://USER:PASS@127.0.0.1:55465/p41_test pytest -q
cd frontend && npm run build && npm test   # tsc --noEmit, Vite build, Vitest
```

Backend tests cover contracts and boundaries, redaction rules, tool behaviour, the span tree (names, parent links, GenAI
attributes), retries and unknown outcomes, tenant isolation, idempotency and the adversarial "no secret in any exported span"
checks. The Playwright suite (`frontend/e2e`, run with `node node_modules/@playwright/test/cli.js test` and
`P41_E2E_KEY` set to the operator key) captures the screenshots above.

## Security

- Every request needs `X-API-Key`. Tenant and caller come from the credential; a body that names another tenant gets 403.
- Roles: `reader` reads, `operator` starts runs, `steward` may call the side-effecting `notify` tool.
- Tools are deny-by-default (`app/tools/registry.py`). Unknown tools are refused and the refusal is a span attribute and an audit event.
- Model output is untrusted: proposals are validated with `extra="forbid"`, so a proposal cannot carry a tenant or role.
- Tool output is screened for instruction-like text. Matches are flagged and audited, never executed.
- Redaction (`app/redaction.py`) runs when an attribute is set. Configured API keys are matched literally. Exception messages are never recorded on spans.
- The Code Explained page reads only an allowlisted set of modules. Settings and `.env` are not readable.
- See `security/threat-model.md` and `docs/ADR/`.

## Troubleshooting

- **401 AUTHENTICATION_REQUIRED**: the key is missing, too short, or not in `AUTH_KEYS`.
- **403 ROLE_REQUIRED**: you used a reader key to start a run. Use an operator key.
- **403 IDENTITY_MISMATCH**: `tenant_id` or `caller_id` in the body does not match the key.
- **409 IDEMPOTENCY_CONFLICT**: the same `Idempotency-Key` was sent with a different body.
- **503 DEPENDENCY_UNAVAILABLE**: PostgreSQL is not reachable. `GET /health/ready` shows the database state.
- **Empty waterfall**: spans are stored after the run completes. Refresh the run from the Recent runs list.
- **Vitest fails inside a path with a colon**: jsdom and some Vite tooling break on `:` in paths. Run the frontend tests from a path without a colon.
- **OTLP export does nothing**: set `OTEL_EXPORTER_OTLP_ENDPOINT` to the collector base URL (no `/v1/traces`); the exporter adds it.

## Known limitations and deferred controls

- Azure OpenAI is implemented behind the planner protocol but **not verified live**. Azure was unreachable from the build environment. The fixture planner is the only path exercised.
- LangGraph is not used. The bounded loop is an explicit state machine in `app/agent.py`, which keeps every budget check visible.
- Runs execute synchronously inside the request. There is no queue, no background worker and no cancellation endpoint. The deadline bounds each run.
- A run interrupted by a process crash stays `running`; there is no startup reconciliation yet.
- The Bicep file in `deploy/azure/` was not compiled or deployed (see `deploy/azure/README.md`).
- The collector exports to the debug log only. A production backend (Jaeger, Tempo, a vendor) is deferred.
- No load test, benchmark or p50/p95/p99 claim beyond the in-app ops summary over local smoke runs.
- No authentication beyond static API keys (no OIDC, no key rotation).

## Layout

```text
backend/app/
  agent.py                  bounded planner loop (budgets, deadline, retries, outcomes)
  telemetry.py              TracerProvider, trace collector, in-memory exporter, component_span
  redaction.py              redaction at attribute creation
  instrumentation/          one file per component: ingress, model, tools, policy, verify, persistence
  tools/                    one file per tool + registry (deny by default)
  providers/                fixture planner (default) and Azure OpenAI adapter
  store.py  db.py  main.py  contracts.py  config.py
backend/tests/              unit, integration (PostgreSQL), adversarial
frontend/src/              React UI: Run Lab, Operations, Knowledge Base, Check My Understanding
observability/             OpenTelemetry Collector config for Compose
deploy/                    init.sql and the Azure Bicep sketch
docs/                      architecture, verification, screenshots, ADRs
api/openapi.json           exported from the running API
```

## Bind mounts replaced by build-time copies

Docker Desktop cannot bind-mount from a path containing a colon, so these mounts were replaced by copying the content into the image at build time. Runtime paths are unchanged.

- `otel-collector`: `observability/otel-collector.yaml` is baked into `deploy/Dockerfile.otel-collector` at `/etc/otelcol-contrib/config.yaml`.

After editing these files, rebuild with `docker compose build <service>`.

<!-- COMPOSE_CI:START -->
## Portable Compose CI

The [Compose CI workflow](.github/workflows/compose-ci.yml) runs on pull requests,
pushes to `main`/`master`, and manual dispatch. It builds images, executes backend
and frontend tests, starts a fresh fixture stack, and checks readiness, OpenAPI
and Swagger through the UI proxy.
Browser scenarios are not part of this project's baseline CI gate.

Run the same checks from this project directory:

```bash
python3 .github/scripts/compose_ci.py --project-id p41
```

CI generates temporary credentials from `.env.example`; it does not read or
overwrite your `.env`. It removes only its own temporary Compose stack and volumes.
Safe summaries, redacted logs and available browser screenshots are written to
`ci-artifacts/` (git-ignored). No Azure credentials or paid model calls are required.

Workflow presence/configuration validation is not a hosted CI success claim,
live Azure verification or production certification.
<!-- COMPOSE_CI:END -->
