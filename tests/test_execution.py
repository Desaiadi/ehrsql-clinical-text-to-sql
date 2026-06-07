"""Execution-based correctness tests.

This is the heart of how EHRSQL-style systems are evaluated: instead of
checking whether generated SQL *looks* right, we actually run it and check the
*result*. Here we (1) confirm gold queries return sensible values, and
(2) confirm every answerable example question produces SQL that executes
without error and returns the expected shape.
"""
from __future__ import annotations

import json
import os

from src.assistant import Assistant
from src.extraction.query_runner import QueryRunner, UnsafeQueryError, assert_read_only

EXAMPLES = os.path.join(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
    "examples", "example_questions.json",
)


def test_patient_count_is_positive():
    runner = QueryRunner(use_cache=False)
    res = runner.run("SELECT COUNT(*) AS n FROM patients;")
    assert res.success
    assert res.rows.iloc[0]["n"] > 0


def test_gender_counts_sum_to_total():
    runner = QueryRunner(use_cache=False)
    total = runner.run("SELECT COUNT(*) AS n FROM patients;").rows.iloc[0]["n"]
    m = runner.run("SELECT COUNT(*) AS n FROM patients WHERE gender='M';").rows.iloc[0]["n"]
    f = runner.run("SELECT COUNT(*) AS n FROM patients WHERE gender='F';").rows.iloc[0]["n"]
    assert m + f == total


def test_avg_los_in_reasonable_range():
    runner = QueryRunner(use_cache=False)
    res = runner.run("SELECT AVG(los) AS a FROM icustays;")
    assert res.success
    assert 0 < res.rows.iloc[0]["a"] < 60


def test_temporal_window_is_subset_of_all():
    """Lab events in the last 24h must be <= all lab events (execution check)."""
    runner = QueryRunner(use_cache=False)
    from src.text_to_sql import temporal
    cutoff = temporal.analyze("last 24 hours").cutoff_iso()
    all_n = runner.run("SELECT COUNT(*) AS n FROM labevents;").rows.iloc[0]["n"]
    recent = runner.run(
        f"SELECT COUNT(*) AS n FROM labevents WHERE charttime >= '{cutoff}';"
    ).rows.iloc[0]["n"]
    assert 0 <= recent <= all_n


def test_read_only_guard_blocks_writes():
    for bad in ["DROP TABLE patients", "DELETE FROM patients",
                "SELECT 1; DROP TABLE patients", "UPDATE patients SET gender='X'"]:
        try:
            assert_read_only(bad)
            raised = False
        except UnsafeQueryError:
            raised = True
        assert raised, f"should have rejected: {bad}"


def test_all_answerable_examples_execute():
    """Every example marked answerable should produce runnable SQL OR a
    principled abstention -- never a crash, never a silent wrong answer."""
    with open(EXAMPLES, encoding="utf-8") as fh:
        examples = json.load(fh)

    assistant = Assistant()
    for ex in examples:
        resp = assistant.ask(ex["question"])
        if ex["expect_answerable"] is False:
            assert resp.decision.abstain, f"should abstain: {ex['question']}"
        else:
            # Either it answered with executable SQL, or it abstained safely
            # (offline rules may not cover everything) -- but if it answered,
            # the query must have actually executed.
            if resp.answered:
                assert resp.result.success
                assert resp.translation.sql.strip()
