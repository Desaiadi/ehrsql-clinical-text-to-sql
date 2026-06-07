"""Tests for the pluggable translation backends.

These run fully offline: we test backend *selection* and the shared JSON
parsing, plus a fake backend, without making any real network call.
"""
from __future__ import annotations

import config
from src.text_to_sql import backends, temporal
from src.text_to_sql.backends import LLMBackend


def test_parse_json_plain():
    data = backends.parse_json('{"answerable": true, "sql": "SELECT 1", '
                               '"confidence": 0.9, "reason": "ok"}')
    assert data["answerable"] is True
    assert data["sql"] == "SELECT 1"


def test_parse_json_with_code_fence():
    raw = "```json\n{\"answerable\": false, \"sql\": \"\", " \
          "\"confidence\": 0.0, \"reason\": \"no\"}\n```"
    data = backends.parse_json(raw)
    assert data["answerable"] is False


def test_parse_json_garbage_is_safe():
    data = backends.parse_json("I cannot help with that.")
    assert data["answerable"] is False
    assert data["confidence"] == 0.0


def test_auto_selection_prefers_keys(monkeypatch):
    monkeypatch.setattr(config, "BACKEND", "auto")
    monkeypatch.setattr(config, "ANTHROPIC_API_KEY", "")
    monkeypatch.setattr(config, "OPENAI_API_KEY", "")
    assert backends.select_backend_name() == "rules"

    monkeypatch.setattr(config, "OPENAI_API_KEY", "sk-test")
    assert backends.select_backend_name() == "openai"

    monkeypatch.setattr(config, "ANTHROPIC_API_KEY", "sk-test")
    assert backends.select_backend_name() == "anthropic"


def test_explicit_backend_is_respected(monkeypatch):
    monkeypatch.setattr(config, "BACKEND", "local")
    assert backends.select_backend_name() == "local"


def test_base_class_pipeline_with_fake_model():
    """A fake backend proves prompt -> _complete -> parse -> Translation."""

    class FakeBackend(LLMBackend):
        name = "fake"

        def _complete(self, system_prompt: str, user_prompt: str) -> str:
            assert "schema" in user_prompt.lower()
            return '{"answerable": true, "sql": "SELECT COUNT(*) FROM patients", ' \
                   '"confidence": 0.88, "reason": "count"}'

    tinfo = temporal.analyze("how many patients?")
    tr = FakeBackend().translate("how many patients?", tinfo)
    assert tr.answerable
    assert tr.backend == "fake"
    assert tr.confidence == 0.88
    assert "patients" in tr.sql
