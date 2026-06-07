"""Interactive command-line interface for the assistant.

Usage:
    python -m src.cli
Then type questions. Type 'metrics' to see the abstention summary, or 'quit'.
"""
from __future__ import annotations

import sys

import config
from src.assistant import Assistant
from src.database.connection import get_reference_now
from src.text_to_sql import backends


def _backend_label() -> str:
    name = backends.select_backend_name()
    if name == "rules":
        return "offline rule-based"
    if name == "anthropic":
        return f"Claude API ({config.ANTHROPIC_MODEL})"
    if name == "openai":
        return f"GPT API ({config.OPENAI_MODEL})"
    if name == "local":
        return f"local Ollama ({config.OLLAMA_MODEL})"
    return name


def _print_response(resp) -> None:
    tr = resp.translation
    print(f"\n  backend:    {tr.backend}")
    if tr.temporal_phrases:
        print(f"  time terms: {', '.join(tr.temporal_phrases)}")
    print(f"  confidence: {tr.confidence:.2f}")

    if resp.decision.abstain:
        print(f"  decision:   ABSTAIN ({resp.decision.reason.value})")
        print(f"  -> {resp.decision.message}")
        if tr.sql:
            print(f"  (would-be SQL: {tr.sql})")
        return

    print(f"  SQL:        {tr.sql}")
    df = resp.rows
    print(f"\n  result ({len(df)} row(s)):")
    print(df.to_string(index=False) if not df.empty else "  <no rows>")


def main() -> None:
    if get_reference_now() is None:
        print("No database found. Run:  python scripts/setup_db.py")
        sys.exit(1)

    mode = _backend_label()
    print("EHRSQL Clinical Text-to-SQL Assistant")
    print(f"Translation backend: {mode}")
    print("Type a question, 'metrics', or 'quit'.\n")

    assistant = Assistant()
    while True:
        try:
            question = input("ask> ").strip()
        except (EOFError, KeyboardInterrupt):
            print()
            break
        if not question:
            continue
        if question.lower() in {"quit", "exit", "q"}:
            break
        if question.lower() == "metrics":
            print("\n" + assistant.metrics.summary() + "\n")
            continue
        _print_response(assistant.ask(question))
        print()

    print("\n" + assistant.metrics.summary())


if __name__ == "__main__":
    main()
