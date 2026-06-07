"""The shared result object every backend returns.

Kept in its own module so both translator.py and backends.py can import it
without a circular dependency.
"""
from __future__ import annotations

from dataclasses import dataclass


@dataclass
class Translation:
    question: str
    answerable: bool
    sql: str
    confidence: float
    reason: str
    backend: str               # "rules" | "local" | "anthropic" | "openai"
    temporal_phrases: list[str]
