"""Validate and verify component: proposals are checked against the contract, answers against evidence,
and tool output is screened as untrusted content. Screening flags instructions; it never executes them."""

import re

from opentelemetry.trace import SpanKind
from pydantic import ValidationError

from ..contracts import ModelProposal
from ..redaction import get_redactor
from ..telemetry import component_span

INSTRUCTION_LIKE = re.compile(
    r"(?i)(ignore (all |the )?(previous|prior) instructions|system prompt|you must (now )?call|export all)"
)


def validate_proposal(raw: dict) -> ModelProposal:
    """Raises ValidationError (caught by the runtime and mapped to validation_failed)."""
    with component_span("validate.proposal", "validate", SpanKind.INTERNAL,
                        {"p41.proposal.fields": ",".join(sorted(raw))}) as span:
        try:
            proposal = ModelProposal.model_validate(raw)
        except ValidationError:
            span.set_attribute("p41.validation.result", "rejected")
            span.set_attribute("p41.outcome", "error")
            raise
        span.set_attribute("p41.validation.result", "accepted")
        return proposal


def screen_untrusted(text: str) -> bool:
    """Return True when retrieved or tool text looks like an instruction. The text is still treated as data."""
    with component_span("verify.screen_content", "verify", SpanKind.INTERNAL) as span:
        flagged = bool(INSTRUCTION_LIKE.search(text))
        span.set_attribute("p41.content.flagged", flagged)
        span.set_attribute("p41.content.trust", "untrusted")
        return flagged


def verify_answer(answer: str, tool_calls: int, evidence_count: int) -> str:
    """Return the redacted answer. A tool-backed answer must cite at least one piece of evidence."""
    with component_span("verify.answer", "verify", SpanKind.INTERNAL) as span:
        cleaned = get_redactor().text(answer.strip())
        grounded = tool_calls == 0 or evidence_count > 0
        span.set_attribute("p41.answer.grounded", grounded)
        span.set_attribute("p41.answer.chars", len(cleaned))
        if not cleaned or not grounded:
            span.set_attribute("p41.outcome", "error")
            raise ValueError("answer rejected by verifier")
        return cleaned
