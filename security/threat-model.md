# Threat model (STRIDE, brief)

Scope: the P41 API, its planner loop, tools, PostgreSQL storage, the OTLP export path and the UI.

| Threat | Example in this system | Control | Residual risk |
| --- | --- | --- | --- |
| Spoofing | Caller sends another tenant's key or another tenant in the body | Keys are compared in constant time; tenant and caller come from the key; body mismatch is 403 | Static keys, no rotation or OIDC (deferred) |
| Tampering | Model proposes a tenant, role or extra argument | `ModelProposal` uses `extra="forbid"`; authorization is decided outside the model | A tool can still act on in-scope arguments; tools validate their own inputs |
| Repudiation | A run's outcome is disputed | Runs, audit events and spans are stored per tenant with timestamps and the policy version | Audit is in the same database and is not tamper-evident |
| Information disclosure | Secret or email appears in a span or stored trace | Redaction at attribute creation; configured keys matched literally; exception text never recorded; prompt text never recorded (hash and length only) | Redaction is pattern based; unusual secret formats may pass. Tested with planted secrets only |
| Denial of service | Runaway planner loop or slow tool | Step, tool-call, token and deadline budgets; per-attempt timeouts; bounded retries; trace collector capped at 512 traces | One synchronous request holds a worker for up to the deadline (30 s max) |
| Elevation of privilege | Reader starts a run; operator calls the steward-only `notify` tool; model names an unregistered tool | Role gate on run creation; registry is deny-by-default with required roles | Role model is static |
| Indirect injection | Tool text says "ignore previous instructions" | Content screen flags and audits it; text is evidence marked untrusted; never executed | Screening is heuristic; the planner may still be influenced by the text |
| Cross-tenant access | Partner tenant reads learning-lab runs | Every read query filters by tenant; cross-tenant ids return 404 | Verified by tests only, not by a penetration test |

Other controls: the Code Explained allowlist (settings and `.env` are not readable), `Cache-Control: no-store`,
`X-Content-Type-Options: nosniff`, and the UI never renders the API key after connect.

Human intervention paths: an operator can read `unknown_outcome` runs and retry with the same `Idempotency-Key`;
a steward decides whether a lost notification was delivered.
