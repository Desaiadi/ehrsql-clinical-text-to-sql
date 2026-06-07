"""Translation backends.

Every LLM backend does the same three things:
  1. build the prompt (shared, from prompts.py),
  2. send it to a model and get raw text back  -> this is the only part that
     differs per provider, so it's the one method subclasses implement,
  3. parse the model's JSON reply into a Translation.

Supported backends:
  * AnthropicBackend  -> Claude API           (pip install anthropic)
  * OpenAIBackend     -> GPT API              (pip install openai)
  * OllamaBackend     -> local open-source     (no python dep; needs Ollama)

The rule-based offline backend lives in translator.py (it produces SQL without
any model call, so it doesn't fit this "call a model" shape).
"""
from __future__ import annotations

import json
import re
import urllib.request
from abc import ABC, abstractmethod

import config
from src.text_to_sql import prompts, temporal
from src.text_to_sql.types import Translation


# --------------------------------------------------------------------------
# Shared JSON parsing -> Translation
# --------------------------------------------------------------------------
def parse_json(raw: str) -> dict:
    """Pull a JSON object out of a model reply, tolerating stray code fences."""
    text = raw.strip()
    text = re.sub(r"^```(?:json)?|```$", "", text, flags=re.MULTILINE).strip()
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        # Last resort: grab the outermost {...} block.
        match = re.search(r"\{.*\}", text, re.DOTALL)
        if match:
            try:
                return json.loads(match.group(0))
            except json.JSONDecodeError:
                pass
    return {"answerable": False, "sql": "", "confidence": 0.0,
            "reason": "Model returned unparseable output."}


def build_translation(question: str, data: dict, backend: str,
                      tinfo: temporal.TemporalInfo) -> Translation:
    return Translation(
        question=question,
        answerable=bool(data.get("answerable", False)),
        sql=str(data.get("sql", "")).strip(),
        confidence=float(data.get("confidence", 0.0)),
        reason=str(data.get("reason", "")),
        backend=backend,
        temporal_phrases=tinfo.phrases,
    )


# --------------------------------------------------------------------------
# Base class
# --------------------------------------------------------------------------
class LLMBackend(ABC):
    name: str = "llm"

    @abstractmethod
    def _complete(self, system_prompt: str, user_prompt: str) -> str:
        """Send the prompt to the model and return its raw text reply."""

    def translate(self, question: str, tinfo: temporal.TemporalInfo) -> Translation:
        user_prompt = prompts.build_user_prompt(question, temporal.prompt_hint(tinfo))
        raw = self._complete(prompts.SYSTEM_PROMPT, user_prompt)
        data = parse_json(raw)
        return build_translation(question, data, self.name, tinfo)


# --------------------------------------------------------------------------
# Claude (Anthropic API)
# --------------------------------------------------------------------------
class AnthropicBackend(LLMBackend):
    name = "anthropic"

    def __init__(self) -> None:
        if not config.ANTHROPIC_API_KEY:
            raise RuntimeError("ANTHROPIC_API_KEY is not set.")
        import anthropic  # lazy import: only needed for this backend
        self.client = anthropic.Anthropic(api_key=config.ANTHROPIC_API_KEY)
        self.model = config.ANTHROPIC_MODEL

    def _complete(self, system_prompt: str, user_prompt: str) -> str:
        msg = self.client.messages.create(
            model=self.model,
            max_tokens=1024,
            system=system_prompt,
            messages=[{"role": "user", "content": user_prompt}],
        )
        return "".join(
            b.text for b in msg.content if getattr(b, "type", "") == "text"
        )


# --------------------------------------------------------------------------
# GPT (OpenAI API)
# --------------------------------------------------------------------------
class OpenAIBackend(LLMBackend):
    name = "openai"

    def __init__(self) -> None:
        if not config.OPENAI_API_KEY:
            raise RuntimeError("OPENAI_API_KEY is not set.")
        from openai import OpenAI  # lazy import
        self.client = OpenAI(api_key=config.OPENAI_API_KEY)
        self.model = config.OPENAI_MODEL

    def _complete(self, system_prompt: str, user_prompt: str) -> str:
        resp = self.client.chat.completions.create(
            model=self.model,
            temperature=0,
            response_format={"type": "json_object"},  # force valid JSON
            messages=[
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
        )
        return resp.choices[0].message.content or ""


# --------------------------------------------------------------------------
# Local open-source model (Ollama)
# --------------------------------------------------------------------------
class OllamaBackend(LLMBackend):
    """Talks to a locally running Ollama server over HTTP (stdlib only).

    Setup once:
        1. Install Ollama:  https://ollama.com
        2. Pull a model:    ollama pull qwen2.5-coder:7b
        3. It serves automatically at http://localhost:11434
    """
    name = "local"

    def __init__(self) -> None:
        self.model = config.OLLAMA_MODEL
        self.endpoint = config.OLLAMA_URL.rstrip("/") + "/api/chat"

    def _complete(self, system_prompt: str, user_prompt: str) -> str:
        payload = {
            "model": self.model,
            "stream": False,
            "format": "json",          # ask Ollama to constrain output to JSON
            "options": {"temperature": 0},
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
        }
        req = urllib.request.Request(
            self.endpoint,
            data=json.dumps(payload).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=120) as resp:
            body = json.loads(resp.read().decode("utf-8"))
        return body.get("message", {}).get("content", "")


# --------------------------------------------------------------------------
# Selection
# --------------------------------------------------------------------------
_BACKENDS = {
    "anthropic": AnthropicBackend,
    "openai": OpenAIBackend,
    "local": OllamaBackend,
}


def select_backend_name() -> str:
    """Resolve config.BACKEND into a concrete backend name."""
    choice = config.BACKEND
    if choice in _BACKENDS or choice == "rules":
        return choice
    # "auto": prefer a configured API, else fall back to offline rules.
    if config.ANTHROPIC_API_KEY:
        return "anthropic"
    if config.OPENAI_API_KEY:
        return "openai"
    return "rules"


def get_backend(name: str) -> LLMBackend:
    """Construct an LLM backend by name (may raise if unavailable)."""
    try:
        return _BACKENDS[name]()
    except KeyError as exc:
        raise ValueError(f"Unknown LLM backend: {name}") from exc
