"""Generate a SELECT, execute it, and repair it when the guard or the database rejects it."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass

from sqla.guard import UnsafeSQL, execute
from sqla.retrieve import ExampleIndex
from sqla.spider import schema_text


SYSTEM = (
    "You translate a question into one SQLite SELECT statement. "
    'Reply with JSON {"sql": "..."} and no other text. '
    "Use only tables and columns from the schema."
)


@dataclass
class Answer:
    sql: str
    rows: list[tuple] | None
    attempts: int
    error: str | None
    reviewed: bool = False
    revised: bool = False


def extract_sql(raw: str) -> str:
    text = raw.strip()
    try:
        payload = json.loads(text)
        if isinstance(payload, dict) and payload.get("sql"):
            return str(payload["sql"]).strip()
    except json.JSONDecodeError:
        pass
    match = re.search(r"\{.*\}", text, flags=re.DOTALL)
    if match:
        try:
            payload = json.loads(match.group(0))
            if isinstance(payload, dict) and payload.get("sql"):
                return str(payload["sql"]).strip()
        except json.JSONDecodeError:
            pass
    fenced = re.search(r"```(?:sql)?\s*(.*?)```", text, flags=re.DOTALL | re.IGNORECASE)
    if fenced:
        return fenced.group(1).strip()
    return text.strip().rstrip(";")


def _prompt(question: str, schema: str, examples: list[str], errors: list[str]) -> str:
    lines = [f"Schema:\n{schema}", f"Question: {question}"]
    if examples:
        lines.append("Similar examples:")
        lines.extend(examples)
    if errors:
        lines.append("The previous statement failed. Write a corrected SELECT.")
        lines.extend(errors)
    return "\n\n".join(lines)


def answer(question: str, db_path: str, chat, index: ExampleIndex, attempts: int = 3) -> Answer:
    schema = schema_text(db_path)
    examples = index.query(question)
    errors: list[str] = []
    sql = ""
    for attempt in range(1, attempts + 1):
        raw = chat.complete(SYSTEM, _prompt(question, schema, examples, errors))
        sql = extract_sql(raw)
        try:
            rows = execute(db_path, sql)
        except UnsafeSQL as exc:
            errors.append(f"{sql}\n{exc}")
            continue
        return Answer(sql, rows, attempt, None)
    return Answer(sql, None, attempts, errors[-1] if errors else "no sql")
