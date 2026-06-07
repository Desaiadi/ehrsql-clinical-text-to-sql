"""The end-to-end assistant: question in, answer (or abstention) out.

Pipeline:
  question -> translate -> abstention check -> execute SQL -> result
If anything trips the abstention logic (unanswerable, low confidence, or the
SQL fails to run), we decline rather than return a possibly-wrong answer.
"""
from __future__ import annotations

from dataclasses import dataclass

import pandas as pd

from src.extraction.query_runner import QueryRunner, QueryResult
from src.text_to_sql import abstention
from src.text_to_sql.translator import Translation, translate


@dataclass
class AssistantResponse:
    question: str
    translation: Translation
    decision: abstention.AbstentionDecision
    result: QueryResult | None  # None when we abstained before executing

    @property
    def answered(self) -> bool:
        return not self.decision.abstain and self.result is not None \
            and self.result.success

    @property
    def rows(self) -> pd.DataFrame:
        return self.result.rows if self.result else pd.DataFrame()


class Assistant:
    def __init__(self, runner: QueryRunner | None = None):
        self.runner = runner or QueryRunner()
        self.metrics = abstention.AbstentionMetrics()

    def ask(self, question: str) -> AssistantResponse:
        tr = translate(question)

        decision = abstention.decide(tr.answerable, tr.sql, tr.confidence)
        if decision.abstain:
            self.metrics.record(decision)
            return AssistantResponse(question, tr, decision, None)

        # Confident enough to try: execute and verify it actually runs.
        result = self.runner.run(tr.sql)
        if not result.success:
            decision = abstention.AbstentionDecision(
                True, abstention.AbstainReason.EXECUTION_FAILED,
                "The generated query failed to run, so I won't guess.",
            )
            self.metrics.record(decision)
            return AssistantResponse(question, tr, decision, result)

        self.metrics.record(decision)
        return AssistantResponse(question, tr, decision, result)
