"""Model component: one planner decision. Records GenAI semantic-convention attributes, never prompt text."""

import hashlib
from typing import Any

from opentelemetry.trace import SpanKind

from ..providers.base import Planner, PlanRequest, PlanResult
from ..telemetry import component_span, set_safe


async def traced_plan(planner: Planner, request: PlanRequest, prompt_text: str) -> PlanResult:
    prompt_sha = hashlib.sha256(prompt_text.encode()).hexdigest()
    attributes: dict[str, Any] = {
        "gen_ai.operation.name": "chat",
        "gen_ai.provider.name": planner.provider,
        "gen_ai.request.model": planner.model,
        "p41.step.index": request.step_index,
        # Hash and size of the model input only. The input text itself is never recorded.
        "p41.input.sha256": prompt_sha,
        "p41.input.chars": len(prompt_text),
    }
    with component_span(f"chat {planner.model}", "model", SpanKind.CLIENT, attributes) as span:
        result = await planner.propose(request)
        span.set_attribute("gen_ai.response.model", result.response_model)
        span.set_attribute("gen_ai.usage.input_tokens", result.tokens_in)
        span.set_attribute("gen_ai.usage.output_tokens", result.tokens_out)
        span.set_attribute("gen_ai.response.finish_reasons", [result.finish_reason])
        set_safe(span, "p41.proposal.action", str(result.proposal.get("action", "unknown")))
        return result
