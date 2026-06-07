"""Run the shipped example questions and print the assistant's behaviour.

    python scripts/demo.py

Shows answered questions, temporal handling, and abstentions, then prints the
overall abstention metrics.
"""
from __future__ import annotations

import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from src.assistant import Assistant
from src.database.connection import get_reference_now

EXAMPLES_PATH = os.path.join(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
    "examples", "example_questions.json",
)


def main() -> None:
    if get_reference_now() is None:
        print("No database found. Run:  python scripts/setup_db.py")
        sys.exit(1)

    with open(EXAMPLES_PATH, encoding="utf-8") as fh:
        examples = json.load(fh)

    assistant = Assistant()
    for ex in examples:
        q = ex["question"]
        resp = assistant.ask(q)
        print("=" * 72)
        print(f"Q: {q}")
        tr = resp.translation
        if tr.temporal_phrases:
            print(f"   [time terms detected: {', '.join(tr.temporal_phrases)}]")
        if resp.decision.abstain:
            print(f"   ABSTAINED ({resp.decision.reason.value}): "
                  f"{resp.decision.message}")
        else:
            print(f"   SQL: {tr.sql}")
            df = resp.rows
            preview = df.head(5).to_string(index=False) if not df.empty else "<no rows>"
            print("   Result:")
            for line in preview.splitlines():
                print("     " + line)

    print("=" * 72)
    print("\nABSTENTION METRICS\n" + assistant.metrics.summary())


if __name__ == "__main__":
    main()
