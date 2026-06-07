"""Reliability / abstention module.

In a clinical setting a confident wrong answer is worse than no answer. So the
assistant is allowed to *abstain*: decline to answer when the question is
unanswerable from the schema, or when the model's confidence is too low, or
when the generated SQL fails to execute.

This module centralises that decision and tracks metrics (how often we
abstain, and why) so the behaviour can be reported and tuned.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum

import config


class AbstainReason(str, Enum):
    NONE = "answered"
    UNANSWERABLE = "model_marked_unanswerable"
    LOW_CONFIDENCE = "confidence_below_threshold"
    EXECUTION_FAILED = "sql_failed_to_execute"
    EMPTY_SQL = "no_sql_produced"


@dataclass
class AbstentionDecision:
    abstain: bool
    reason: AbstainReason
    message: str


def decide(
    answerable: bool,
    sql: str,
    confidence: float,
    threshold: float = config.ABSTAIN_THRESHOLD,
) -> AbstentionDecision:
    """Decide whether to abstain *before* attempting execution."""
    if not answerable:
        return AbstentionDecision(
            True, AbstainReason.UNANSWERABLE,
            "I can't answer this from the available data.",
        )
    if not sql.strip():
        return AbstentionDecision(
            True, AbstainReason.EMPTY_SQL,
            "I couldn't form a reliable query for this question.",
        )
    if confidence < threshold:
        return AbstentionDecision(
            True, AbstainReason.LOW_CONFIDENCE,
            f"I'm not confident enough to answer (confidence "
            f"{confidence:.2f} < {threshold:.2f}).",
        )
    return AbstentionDecision(False, AbstainReason.NONE, "")


@dataclass
class AbstentionMetrics:
    """Running tally of decisions, for reporting an abstention rate."""

    total: int = 0
    abstained: int = 0
    by_reason: dict[str, int] = field(default_factory=dict)

    def record(self, decision: AbstentionDecision) -> None:
        self.total += 1
        if decision.abstain:
            self.abstained += 1
        self.by_reason[decision.reason.value] = (
            self.by_reason.get(decision.reason.value, 0) + 1
        )

    @property
    def abstention_rate(self) -> float:
        return self.abstained / self.total if self.total else 0.0

    def summary(self) -> str:
        lines = [
            f"Questions seen:   {self.total}",
            f"Abstained:        {self.abstained} "
            f"({self.abstention_rate:.0%})",
            "Breakdown:",
        ]
        for reason, count in sorted(self.by_reason.items()):
            lines.append(f"  - {reason}: {count}")
        return "\n".join(lines)
