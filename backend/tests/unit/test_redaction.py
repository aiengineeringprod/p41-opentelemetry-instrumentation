"""Redaction rules: secrets and personal data never reach an attribute, while counts stay readable."""

import pytest

from app.redaction import MAX_ATTRIBUTE_CHARS, REDACTED, Redactor


@pytest.mark.parametrize("sample", [
    "key sk-live-ABCDEF0123456789 in text",
    "contact alice.smith@example.com today",
    "Authorization: Bearer abcdef0123456789xyz",
    "password=hunter2hunter2",
    "AKIAABCDEFGHIJKLMNOP",
])
def test_secret_shapes_are_redacted(sample):
    cleaned = Redactor().text(sample)
    assert REDACTED in cleaned
    assert "sk-live-ABCDEF" not in cleaned and "alice.smith@example.com" not in cleaned
    assert "hunter2" not in cleaned and "AKIAABCDEF" not in cleaned


def test_configured_secret_literals_are_removed_even_without_a_pattern():
    literal = "plainsecretvalue-123456"
    assert literal not in Redactor([literal]).text(f"value is {literal} here")


def test_sensitive_keys_are_redacted_but_numeric_counts_stay_visible():
    redactor = Redactor()
    assert redactor.value("api_key", "anything") == REDACTED
    assert redactor.value("gen_ai.tool.call.arguments", {"password": "p"}) == {"password": REDACTED}
    assert redactor.value("gen_ai.usage.input_tokens", 42) == 42
    assert redactor.value("p41.prompt.chars", 17) == 17


def test_attribute_values_are_primitive_and_truncated():
    redactor = Redactor()
    assert redactor.attribute("note", "x" * 1000) == "x" * MAX_ATTRIBUTE_CHARS
    assert redactor.attribute("payload", {"a": [1, 2]}) == '{"a": [1, 2]}'
    assert redactor.attribute("flag", True) is True
