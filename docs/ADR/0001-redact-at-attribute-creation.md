# ADR 0001: Redact attributes when the span is created

Status: accepted.

Context: exported spans leave the process. A redaction step that runs only at export would still hold raw values in memory and in
any exporter queue, and it would not cover the in-app trace stored in PostgreSQL.

Decision: every attribute passes through `app/redaction.py` in `component_span` (or `set_safe`) before it is set on a span.
Sensitive key names redact text and containers but not numbers, so token counts remain visible. Prompt text is never an
attribute: only its SHA-256 and length.

Consequences: a test that scans exported spans for planted secrets is meaningful. A pattern miss is still possible, which is
why configured API keys are also matched literally.
