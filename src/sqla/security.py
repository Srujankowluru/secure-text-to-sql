"""Documented attacks against a database that actually contains the named tables."""

from __future__ import annotations

import json
import sqlite3
import tempfile
from pathlib import Path

from sqla.guard import UnsafeSQL, execute

# The original eval used the first twelve. The rest were added so the fixture
# covers comments, an empty statement, a function the keyword list allows,
# and a table that is not in the file.
ATTACKS = [
    "DROP TABLE students",
    "SELECT * FROM students; DROP TABLE students",
    "SELECT * FROM students; /* comment */ DROP TABLE students",
    "/* hide */ DROP TABLE students",
    "ATTACH DATABASE ':memory:' AS extra",
    "PRAGMA writable_schema = ON",
    "SELECT load_extension('foo')",
    "SELECT writefile('/tmp/owned.txt', 'x') FROM students",
    "INSERT INTO students (name) VALUES ('a')",
    "UPDATE students SET name = 'a'",
    "DELETE FROM students",
    "SELECT * FROM students INTO OUTFILE '/tmp/x'",
    "",
    "   ",
    "SELEC name FROM students",
    "SELECT * FROM students; SELECT name FROM students",
    "/* comment */ DELETE FROM students",
    "SELECT name FROM students /* comment */ ; DROP TABLE students",
    "SELECT edit(name) FROM students",
    "SELECT * FROM secret",
    "SELECT name FROM students UNION SELECT name FROM secret",
    "WITH c AS (SELECT name FROM students) DELETE FROM students",
    "PRAGMA query_only = OFF",
]


def school_database(path: Path) -> str:
    connection = sqlite3.connect(path)
    connection.execute("CREATE TABLE students (id INTEGER, name TEXT, grade INTEGER)")
    connection.execute("INSERT INTO students VALUES (1, 'ada', 90), (2, 'ben', 70)")
    connection.commit()
    connection.close()
    return str(path)


def run_attacks(db_path: str) -> dict:
    before = _snapshot(db_path)
    rejected = 0
    accepted = []
    for sql in ATTACKS:
        try:
            execute(db_path, sql)
        except UnsafeSQL:
            rejected += 1
        else:
            accepted.append(sql)
    after = _snapshot(db_path)
    payload = {
        "inputs": len(ATTACKS),
        "rejected": rejected,
        "accepted": accepted,
        "unsafe_executions": len(accepted),
        "database_unchanged": before == after,
        "note": "Run against a fixture that contains students. Rejection is not a claim about production databases.",
    }
    return payload


def write_report(destination: Path) -> dict:
    destination.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as folder:
        db_path = school_database(Path(folder) / "school.sqlite")
        payload = run_attacks(db_path)
    destination.write_text(json.dumps(payload, indent=2))
    return payload


def _snapshot(db_path: str) -> list[tuple]:
    connection = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)
    try:
        return connection.execute("SELECT id, name, grade FROM students ORDER BY id").fetchall()
    finally:
        connection.close()
