"""One read-only statement against the connected database."""

from __future__ import annotations

import re
import sqlite3
import time

import sqlparse
from sqlparse.sql import Identifier, IdentifierList
from sqlparse.tokens import DDL, DML, Keyword

FORBIDDEN = {
    "insert",
    "update",
    "delete",
    "drop",
    "alter",
    "create",
    "attach",
    "detach",
    "pragma",
    "vacuum",
    "reindex",
    "grant",
    "truncate",
    "into",
    "load_extension",
    "writefile",
    "readfile",
    "analyze",
}

# SQLite authorizer action codes. Only pure reads are allowed.
_ALLOW = {20, 21, 22, 31, 32, 33}  # READ SELECT TRANSACTION FUNCTION SAVEPOINT RECURSIVE
_DENY_FUNCTIONS = {"load_extension", "writefile", "readfile", "edit"}
# VM-step budget. This is not a wall-clock timeout.
DEFAULT_STEP_BUDGET = 500_000
# Separate wall-clock limit around the same guarded execution path.
DEFAULT_TIMEOUT_S = 30.0


class UnsafeSQL(ValueError):
    """The statement is not a single read against this database."""


def tables_of(db_path: str) -> set[str]:
    connection = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)
    try:
        rows = connection.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'"
        ).fetchall()
    finally:
        connection.close()
    return {row[0].lower() for row in rows}


def validate(sql: str, allowed: set[str]) -> str:
    text = sqlparse.format(sql or "", strip_comments=True).strip()
    if not text:
        raise UnsafeSQL("empty SQL")
    parts = [part for part in sqlparse.split(text) if part.strip()]
    if len(parts) != 1:
        raise UnsafeSQL("only one statement is allowed")
    statement = sqlparse.parse(parts[0])[0]
    tokens = [token for token in statement.flatten() if not token.is_whitespace]
    if not tokens:
        raise UnsafeSQL("empty SQL")
    first = tokens[0].value.lower()
    if first not in {"select", "with"}:
        raise UnsafeSQL("only SELECT is allowed")
    for token in tokens:
        if token.ttype is not None and "String" in str(token.ttype):
            continue
        word = token.value.lower()
        if word in FORBIDDEN:
            raise UnsafeSQL(f"forbidden keyword: {word}")
        if token.ttype in {DDL, DML} and word not in {"select"}:
            raise UnsafeSQL(f"forbidden statement: {word}")
    # Names a column list: WITH cnt(x) AS (...). Those names are not base tables.
    cte = {
        name.lower()
        for name in re.findall(r"\b([A-Za-z_][\w]*)\s*(?:\([^)]*\))?\s+AS\s*\(", text, flags=re.IGNORECASE)
    }
    used = _tables(statement) - cte
    if not used or not used <= allowed:
        raise UnsafeSQL(f"query must read only {sorted(allowed)}")
    return str(statement).strip().rstrip(";")


def _tables(statement) -> set[str]:
    names: set[str] = set()
    from_seen = False
    for token in statement.tokens:
        if token.is_whitespace:
            continue
        if from_seen:
            if isinstance(token, IdentifierList):
                for identifier in token.get_identifiers():
                    names.add((identifier.get_real_name() or identifier.get_name() or "").lower())
            elif isinstance(token, Identifier):
                names.add((token.get_real_name() or token.get_name() or "").lower())
            from_seen = False
        if token.ttype is Keyword and token.value.lower() in {"from", "join"}:
            from_seen = True
    raw = re.findall(r"\b(?:from|join)\s+([A-Za-z_][A-Za-z0-9_]*)", str(statement), flags=re.IGNORECASE)
    names.update(name.lower() for name in raw)
    names.discard("")
    return names


def authorizer(action, arg1, arg2, db_name, source):
    del arg2, db_name, source
    if action == 31 and str(arg1 or "").lower() in _DENY_FUNCTIONS:
        return sqlite3.SQLITE_DENY
    if action in _ALLOW:
        return sqlite3.SQLITE_OK
    return sqlite3.SQLITE_DENY


def execute(
    db_path: str,
    sql: str,
    step_budget: int = DEFAULT_STEP_BUDGET,
    timeout_s: float = DEFAULT_TIMEOUT_S,
) -> list[tuple]:
    """Validate, then run inside the read-only boundary. Repair uses this same function."""
    if timeout_s <= 0:
        raise UnsafeSQL("timeout must be positive")
    try:
        allowed = tables_of(db_path)
    except sqlite3.Error as exc:
        raise UnsafeSQL(f"database connection failed: {exc}") from exc
    cleaned = validate(sql, allowed)
    return run_readonly(db_path, cleaned, step_budget=step_budget, timeout_s=timeout_s)


def run_readonly(
    db_path: str,
    sql: str,
    step_budget: int = DEFAULT_STEP_BUDGET,
    timeout_s: float = DEFAULT_TIMEOUT_S,
) -> list[tuple]:
    """Apply the authorizer, query_only, step budget, and wall-clock limit.

    This does not parse keywords. Tests use it to show the authorizer still
    denies a write when the keyword filter is not in the path. The connection
    is always closed.
    """
    if timeout_s <= 0:
        raise UnsafeSQL("timeout must be positive")
    try:
        connection = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)
    except sqlite3.Error as exc:
        raise UnsafeSQL(f"database connection failed: {exc}") from exc
    connection.text_factory = lambda raw: raw.decode("utf-8", "replace")
    started = time.monotonic()
    used = {"n": 0}
    stop = {"reason": ""}
    try:
        # Set query_only before the authorizer. A later PRAGMA in user SQL is denied.
        connection.execute("PRAGMA query_only = ON")
        connection.set_authorizer(authorizer)

        def progress() -> int:
            used["n"] += 1
            if time.monotonic() - started >= timeout_s:
                stop["reason"] = "wall-clock limit"
                return 1
            if used["n"] > step_budget:
                stop["reason"] = "step budget"
                return 1
            return 0

        connection.set_progress_handler(progress, 1000)
        try:
            cursor = connection.execute(sql)
            return cursor.fetchall()
        except sqlite3.Error as exc:
            if stop["reason"]:
                raise UnsafeSQL(f"query stopped: {stop['reason']}") from exc
            raise UnsafeSQL(str(exc)) from exc
    finally:
        connection.close()
