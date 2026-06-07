"""Tests for temporal reasoning."""
from __future__ import annotations

from src.text_to_sql import temporal


def test_detects_relative_window():
    info = temporal.analyze("How many labs in the last 24 hours?")
    assert info.detected
    assert "last 24 hours" in info.phrases
    assert info.window is not None


def test_no_false_positive():
    info = temporal.analyze("How many patients are male?")
    assert not info.detected
    assert info.phrases == []


def test_event_relative_phrase():
    info = temporal.analyze("Glucose values since admission")
    assert info.detected
    assert "since admission" in info.phrases


def test_cutoff_is_before_now():
    info = temporal.analyze("labs in the last week")
    # The dataset reference 'now' should be loaded and the cutoff earlier.
    assert info.now_iso() is not None
    assert info.cutoff_iso() is not None
    assert info.cutoff_iso() < info.now_iso()


def test_smallest_window_wins():
    info = temporal.analyze("labs in the last 24 hours and last week")
    # 24h is more specific than a week, so it should be chosen.
    assert info.window.total_seconds() == 24 * 3600
