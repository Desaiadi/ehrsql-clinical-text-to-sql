"""Tests for the abstention / reliability module."""
from __future__ import annotations

from src.assistant import Assistant
from src.text_to_sql import abstention


def test_abstains_when_unanswerable():
    d = abstention.decide(answerable=False, sql="", confidence=0.9)
    assert d.abstain
    assert d.reason == abstention.AbstainReason.UNANSWERABLE


def test_abstains_on_low_confidence():
    d = abstention.decide(answerable=True, sql="SELECT 1", confidence=0.1,
                          threshold=0.6)
    assert d.abstain
    assert d.reason == abstention.AbstainReason.LOW_CONFIDENCE


def test_answers_when_confident():
    d = abstention.decide(answerable=True, sql="SELECT 1", confidence=0.9,
                          threshold=0.6)
    assert not d.abstain


def test_out_of_scope_question_abstains_end_to_end():
    a = Assistant()
    resp = a.ask("What is the patient's home address?")
    assert resp.decision.abstain
    assert not resp.answered


def test_metrics_track_abstention_rate():
    a = Assistant()
    a.ask("How many patients are in the database?")   # answered
    a.ask("What will the weather be tomorrow?")        # abstain
    assert a.metrics.total == 2
    assert a.metrics.abstained == 1
    assert 0.0 < a.metrics.abstention_rate < 1.0
