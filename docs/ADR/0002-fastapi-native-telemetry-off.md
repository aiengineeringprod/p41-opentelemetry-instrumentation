# ADR 0002: Turn off FastAPI native telemetry

Status: accepted.

Context: FastAPI 0.165 emits its own spans (`fastapi.endpoint`, `fastapi.dependencies`, `fastapi.serialization`) and logs
that can include exception messages and raw request details. Those would bypass the redactor and add a second server span.

Decision: create the app with `telemetry={"tracing": False, "metrics": False, "logs": False, "operation_spans": False}`.
The ingress span in `app/instrumentation/ingress.py` is the only server span. FastAPI is pinned to `>=0.165`, the first
version that accepts this option.

Consequences: no framework-level HTTP metrics. The ops summary is computed from stored runs and spans instead.
