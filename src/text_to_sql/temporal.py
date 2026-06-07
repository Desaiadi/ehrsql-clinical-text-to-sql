"""Temporal reasoning for clinical questions.

Clinical questions are full of time expressions: "in the last 24 hours",
"since admission", "this week". A database cannot reason about "last 24 hours"
directly; it needs concrete timestamps. Because EHR timestamps are shifted and
there is no true "today", we anchor everything to a dataset reference "now"
stored in the meta table.

This module does two things:
  1. detects relative time phrases in a question (so we can tell the model,
     and the tests, that temporal handling was triggered);
  2. produces the anchor and ready-made SQL fragments the model can use.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import datetime, timedelta

from src.database.connection import get_reference_now

# phrase -> a timedelta window measured back from "now"
RELATIVE_WINDOWS: dict[str, timedelta] = {
    "last 24 hours": timedelta(hours=24),
    "past 24 hours": timedelta(hours=24),
    "last 48 hours": timedelta(hours=48),
    "last hour": timedelta(hours=1),
    "today": timedelta(hours=24),
    "last week": timedelta(days=7),
    "this week": timedelta(days=7),
    "past week": timedelta(days=7),
    "last month": timedelta(days=30),
    "past month": timedelta(days=30),
    "last year": timedelta(days=365),
}

# Phrases that depend on a per-row event, not a global window.
EVENT_RELATIVE = ["since admission", "during the icu stay", "during admission"]


@dataclass
class TemporalInfo:
    detected: bool
    phrases: list[str]
    reference_now: datetime | None
    window: timedelta | None  # for global windows like "last 24 hours"

    def cutoff_iso(self) -> str | None:
        """The earliest timestamp included by a global relative window."""
        if self.reference_now and self.window:
            return (self.reference_now - self.window).isoformat(sep=" ")
        return None

    def now_iso(self) -> str | None:
        return self.reference_now.isoformat(sep=" ") if self.reference_now else None


def _load_reference_now() -> datetime | None:
    iso = get_reference_now()
    if not iso:
        return None
    try:
        return datetime.fromisoformat(iso)
    except ValueError:
        return None


def analyze(question: str) -> TemporalInfo:
    """Detect time expressions in `question` and resolve the anchor."""
    q = question.lower()
    phrases: list[str] = []
    window: timedelta | None = None

    for phrase, delta in RELATIVE_WINDOWS.items():
        if phrase in q:
            phrases.append(phrase)
            # Use the smallest matching window (most specific).
            if window is None or delta < window:
                window = delta

    for phrase in EVENT_RELATIVE:
        if phrase in q:
            phrases.append(phrase)

    # Absolute years like "in 2025".
    for m in re.findall(r"\b(19|20)\d{2}\b", question):
        phrases.append(f"year {m}")

    return TemporalInfo(
        detected=bool(phrases),
        phrases=phrases,
        reference_now=_load_reference_now(),
        window=window,
    )


def prompt_hint(info: TemporalInfo) -> str:
    """A short instruction block appended to the model prompt when time
    expressions are present, telling it the concrete anchor to use."""
    if not info.detected or not info.reference_now:
        return ""
    lines = [
        "Time handling:",
        f"- Treat the current time as '{info.now_iso()}'.",
    ]
    cutoff = info.cutoff_iso()
    if cutoff:
        lines.append(
            f"- A relative window resolves to charttime >= '{cutoff}'."
        )
    if any(p in info.phrases for p in EVENT_RELATIVE):
        lines.append(
            "- 'since admission' means compared to that row's "
            "admissions.admittime, not a global cutoff."
        )
    return "\n".join(lines)
