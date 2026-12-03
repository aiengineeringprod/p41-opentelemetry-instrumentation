"""Redaction for everything that reaches a span attribute, a stored row or an API response.

Prompt text is never recorded at all (only its hash and length). Tool arguments and results,
task previews and answers pass through this module. Known secrets (configured API keys) are
matched literally, and common credential shapes are matched by pattern.
"""

import json
import re
from collections.abc import Iterable, Mapping
from typing import Any

REDACTED = "[redacted]"
MAX_ATTRIBUTE_CHARS = 300

SECRET_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"sk-[A-Za-z0-9_-]{8,}"),
    re.compile(r"AKIA[0-9A-Z]{16}"),
    re.compile(r"(?i)bearer\s+[A-Za-z0-9._~+/=-]{8,}"),
    re.compile(r"(?i)\b(api[_-]?key|secret|password|passwd|token)\s*[=:]\s*\S+"),
    re.compile(r"[\w.+-]+@[\w-]+\.[\w.-]+"),
)
SENSITIVE_KEY = re.compile(r"(?i)(api[_-]?key|secret|password|passwd|token|authorization|credential)")


class Redactor:
    def __init__(self, known_secrets: Iterable[str] = ()):
        self._literals = sorted({s for s in known_secrets if len(s) >= 8}, key=len, reverse=True)

    def text(self, value: str) -> str:
        cleaned = value
        for literal in self._literals:
            cleaned = cleaned.replace(literal, REDACTED)
        for pattern in SECRET_PATTERNS:
            cleaned = pattern.sub(REDACTED, cleaned)
        return cleaned

    def value(self, key: str, value: Any) -> Any:
        if SENSITIVE_KEY.search(key) and not isinstance(value, bool | int | float):
            # Counts such as gen_ai.usage.input_tokens are numbers and stay visible; text under these keys does not.
            return REDACTED
        if isinstance(value, str):
            return self.text(value)
        if isinstance(value, Mapping):
            return {str(k): self.value(str(k), v) for k, v in value.items()}
        if isinstance(value, list | tuple):
            return [self.value(key, item) for item in value]
        return value

    def attribute(self, key: str, value: Any) -> str | bool | int | float:
        """Coerce to a primitive OpenTelemetry attribute value, redacted and truncated."""
        cleaned = self.value(key, value)
        if isinstance(cleaned, bool | int | float):
            return cleaned
        if not isinstance(cleaned, str):
            cleaned = json.dumps(cleaned, sort_keys=True, default=str)
        return cleaned[:MAX_ATTRIBUTE_CHARS]


_redactor = Redactor()


def configure_redactor(known_secrets: Iterable[str]) -> None:
    global _redactor
    _redactor = Redactor(known_secrets)


def get_redactor() -> Redactor:
    return _redactor
