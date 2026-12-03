"""Azure OpenAI chat planner. Uses the chat-completions REST API with a JSON response format.
Not verified against a live endpoint in this build; see docs/verification.md."""

import json
from typing import Any

import httpx

from ..config import Settings
from .base import PlanRequest, PlanResult

SYSTEM = (
    'Return one JSON object: {"action": "tool" or "final", "tool": str, "arguments": object, "answer": str}. '
    "Do not include tenant, caller or role fields."
)


class AzureOpenAIPlanner:
    provider = "azure.ai.openai"

    def __init__(self, settings: Settings):
        self.model = settings.azure_chat_deployment
        self._url = (
            f"{settings.azure_endpoint.rstrip('/')}/openai/deployments/{settings.azure_chat_deployment}"
            f"/chat/completions?api-version={settings.azure_api_version}"
        )
        self._key = settings.azure_api_key

    async def propose(self, request: PlanRequest) -> PlanResult:
        messages: list[dict[str, str]] = [
            {"role": "system", "content": SYSTEM},
            {"role": "user", "content": json.dumps({"task": request.task, "observations": list(request.observations)})},
        ]
        async with httpx.AsyncClient(timeout=20) as client:
            response = await client.post(
                self._url,
                headers={"api-key": self._key},
                json={"messages": messages, "response_format": {"type": "json_object"}, "temperature": 0},
            )
        response.raise_for_status()
        body: dict[str, Any] = response.json()
        choice = body["choices"][0]
        usage = body.get("usage", {})
        return PlanResult(
            proposal=json.loads(choice["message"]["content"]),
            response_model=str(body.get("model", self.model)),
            tokens_in=int(usage.get("prompt_tokens", 0)),
            tokens_out=int(usage.get("completion_tokens", 0)),
            finish_reason=str(choice.get("finish_reason", "stop")),
        )
