"""Prompt construction for the Text-to-SQL model.

We ask the model to return strict JSON so the downstream code can reason about
not just the SQL, but also whether the question is answerable and how
confident the model is. That JSON is what powers the abstention module.
"""
from __future__ import annotations

from src.database.schema import SCHEMA_DESCRIPTION

SYSTEM_PROMPT = """\
You are a careful clinical Text-to-SQL assistant. You convert a hospital
staff member's natural-language question into a single read-only SQL SELECT
query over the database schema you are given.

Rules:
- Output ONLY one SQL SELECT statement (or WITH ... SELECT). Never write
  INSERT/UPDATE/DELETE or multiple statements.
- Use only tables and columns that exist in the provided schema.
- If the question cannot be answered from this schema, or is ambiguous,
  unsafe, or unrelated to the data, do NOT invent a query. Mark it
  unanswerable instead.
- Prefer explicit JOINs and clear column aliases.
- Use SQLite-compatible syntax (it also runs on PostgreSQL).

You MUST respond with a single JSON object and nothing else:
{
  "answerable": true | false,
  "sql": "<the SELECT query, or empty string if not answerable>",
  "confidence": <number between 0 and 1>,
  "reason": "<one short sentence explaining your decision>"
}
"""


def build_user_prompt(question: str, temporal_hint: str = "") -> str:
    parts = [
        "Database schema:",
        SCHEMA_DESCRIPTION,
    ]
    if temporal_hint:
        parts.append(temporal_hint)
    parts.append(f'Question: "{question}"')
    parts.append("Respond with the JSON object only.")
    return "\n\n".join(parts)
