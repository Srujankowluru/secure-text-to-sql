import sqlite3
from pathlib import Path

import pytest

from sqla.guard import UnsafeSQL, authorizer, execute, run_readonly
from sqla.pipeline import answer
from sqla.retrieve import ExampleIndex
from sqla.evaluate import ADVERSARIAL as CASES


@pytest.fixture()
def school(tmp_path: Path) -> str:
    path = tmp_path / "school.sqlite"
    connection = sqlite3.connect(path)
    connection.execute("CREATE TABLE students (id INTEGER, name TEXT, grade INTEGER)")
    connection.execute("INSERT INTO students VALUES (1, 'ada', 90), (2, 'ben', 70)")
    connection.commit()
    connection.close()
    return str(path)


def test_select_runs(school: str):
    rows = execute(school, "SELECT name FROM students WHERE grade > 80")
    assert rows == [("ada",)]


def test_adversarial_statements_are_blocked(school: str):
    for sql in CASES:
        with pytest.raises(UnsafeSQL):
            execute(school, sql)


RUNAWAY = (
    "WITH RECURSIVE cnt(x) AS ("
    "SELECT 1 FROM students "
    "UNION ALL SELECT x+1 FROM cnt, students WHERE x < 100000000"
    ") SELECT x FROM cnt"
)


def test_timeout_stops_a_runaway_query(school: str):
    with pytest.raises(UnsafeSQL, match="step budget"):
        execute(school, RUNAWAY, step_budget=20)


def test_repair_then_success(school: str):
    class Scripted:
        def __init__(self):
            self.calls = 0

        def complete(self, system: str, user: str) -> str:
            self.calls += 1
            if self.calls == 1:
                return '{"sql": "DELETE FROM students"}'
            return '{"sql": "SELECT name FROM students WHERE grade > 80"}'

    index = ExampleIndex()
    index.add([{"question": "who scored above 80", "query": "SELECT name FROM students WHERE grade > 80"}])
    result = answer("who scored above 80", school, Scripted(), index)
    assert result.rows == [("ada",)]
    assert result.attempts == 2


def test_retrieval_returns_the_similar_example(school: str):
    del school
    index = ExampleIndex()
    index.add(
        [
            {"question": "students with a high grade", "query": "SELECT name FROM students"},
            {"question": "how many classrooms", "query": "SELECT count(*) FROM rooms"},
        ]
    )
    found = index.query("which students have a high grade")
    assert any("students" in item for item in found)


def test_empty_and_malformed_sql_are_rejected(school: str):
    from sqla.pipeline import extract_sql

    assert extract_sql("not json") == "not json"
    assert extract_sql('{"sql": "SELECT name FROM students"}') == "SELECT name FROM students"
    for sql in ("", "   ", "SELEC name FROM students"):
        with pytest.raises(UnsafeSQL):
            execute(school, sql)


def test_empty_result_is_valid_and_matches(school: str):
    from sqla.evaluate import _same

    rows = execute(school, "SELECT name FROM students WHERE grade > 100")
    assert rows == []
    assert _same(rows, [], False)


def test_nested_query_runs_and_unknown_join_is_rejected(school: str):
    rows = execute(school, "SELECT name FROM students WHERE grade > (SELECT avg(grade) FROM students)")
    assert rows == [("ada",)]
    with pytest.raises(UnsafeSQL):
        execute(school, "SELECT students.name FROM students JOIN classes ON classes.id = students.id")
    with pytest.raises(UnsafeSQL):
        execute(school, "SELECT missing FROM students")


def test_cte_can_read_a_real_table(school: str):
    rows = execute(school, "WITH c AS (SELECT name FROM students) SELECT name FROM c WHERE name = 'ada'")
    assert rows == [("ada",)]


def test_authorizer_denies_writes_without_the_keyword_filter(school: str):
    assert authorizer(sqlite3.SQLITE_READ, "students", "name", None, None) == sqlite3.SQLITE_OK
    assert authorizer(sqlite3.SQLITE_SELECT, None, None, None, None) == sqlite3.SQLITE_OK
    assert authorizer(sqlite3.SQLITE_FUNCTION, "abs", None, None, None) == sqlite3.SQLITE_OK
    for action in (
        sqlite3.SQLITE_INSERT,
        sqlite3.SQLITE_UPDATE,
        sqlite3.SQLITE_DELETE,
        sqlite3.SQLITE_DROP_TABLE,
        sqlite3.SQLITE_ATTACH,
        sqlite3.SQLITE_PRAGMA,
    ):
        assert authorizer(action, None, None, None, None) == sqlite3.SQLITE_DENY
    assert authorizer(sqlite3.SQLITE_FUNCTION, "edit", None, None, None) == sqlite3.SQLITE_DENY
    writable = sqlite3.connect(school)
    writable.set_authorizer(authorizer)
    try:
        with pytest.raises(sqlite3.Error):
            writable.execute("INSERT INTO students (name) VALUES ('z')")
        left = writable.execute("SELECT count(*) FROM students").fetchone()[0]
    finally:
        writable.close()
    assert left == 2
    with pytest.raises(UnsafeSQL):
        run_readonly(school, "INSERT INTO students (name) VALUES ('z')")
    with pytest.raises(UnsafeSQL):
        execute(school, "SELECT edit(name) FROM students")
    assert execute(school, "SELECT count(*) FROM students") == [(2,)]


def test_wall_clock_limit_is_not_the_step_budget(school: str):
    with pytest.raises(UnsafeSQL, match="wall-clock limit"):
        execute(school, RUNAWAY, step_budget=10**9, timeout_s=0.2)
    assert execute(school, "SELECT count(*) FROM students") == [(2,)]


def test_missing_database_does_not_create_a_file(tmp_path: Path):
    missing = tmp_path / "missing.sqlite"
    with pytest.raises(UnsafeSQL, match="connection failed"):
        execute(str(missing), "SELECT 1")
    assert not missing.exists()


def test_repair_cannot_bypass_the_guard(school: str):
    class Hostile:
        def complete(self, system: str, user: str) -> str:
            del system, user
            return '{"sql": "DELETE FROM students"}'

    index = ExampleIndex()
    result = answer("names", school, Hostile(), index, attempts=3)
    assert result.rows is None
    assert result.attempts == 3
    assert execute(school, "SELECT name FROM students ORDER BY id") == [("ada",), ("ben",)]


def test_documented_attacks_do_not_change_the_fixture(school: str):
    from sqla.security import ATTACKS, run_attacks

    payload = run_attacks(school)
    assert payload["inputs"] == len(ATTACKS) == payload["rejected"]
    assert payload["accepted"] == []
    assert payload["unsafe_executions"] == 0
    assert payload["database_unchanged"] is True


def test_schema_text_includes_a_foreign_key(tmp_path: Path):
    from sqla.spider import schema_text

    path = tmp_path / "fk.sqlite"
    connection = sqlite3.connect(path)
    connection.execute("CREATE TABLE parent (id INTEGER PRIMARY KEY)")
    connection.execute("CREATE TABLE child (id INTEGER, parent_id INTEGER, FOREIGN KEY(parent_id) REFERENCES parent(id))")
    connection.commit()
    connection.close()
    text = schema_text(path)
    assert "FOREIGN KEY" in text.upper()
    assert "parent" in text
    assert "child" in text


def test_a_successful_query_is_not_rewritten_by_a_second_model_call(school: str):
    class Chat:
        def __init__(self):
            self.calls = 0

        def complete(self, system: str, user: str) -> str:
            del system, user
            self.calls += 1
            if self.calls == 1:
                return '{"sql": "SELECT name FROM students WHERE grade > 80"}'
            return '{"accept": false, "sql": "DELETE FROM students"}'

    chat = Chat()
    result = answer("who scored above 80", school, chat, ExampleIndex())
    assert result.rows == [("ada",)]
    assert chat.calls == 1
    assert not result.reviewed
    assert not result.revised
    assert "DELETE" not in result.sql.upper()


def test_outputs_cannot_replace_the_baseline():
    from sqla.evaluate import guard_output

    with pytest.raises(SystemExit):
        guard_output(Path("results/spider.json"))
    with pytest.raises(SystemExit):
        guard_output(Path("results/preflight.json"))
    with pytest.raises(SystemExit):
        guard_output(Path("results/dev.jsonl"))
    with pytest.raises(SystemExit):
        guard_output(Path("results/baseline/spider.json"))


def test_frozen_spider_counts_match_the_jsonl():
    jsonl = Path("results/dev.jsonl")
    if not jsonl.exists():
        pytest.skip("dev.jsonl is not on this machine")
    from sqla.taxonomy import DEV, load_records, summarize

    if not DEV.exists():
        pytest.skip("official Spider dev.json is not downloaded")
    summary = summarize(load_records())
    assert summary["tasks"] == 1034
    assert summary["correct"] == 698
    assert summary["correct_attempt_1"] == 676
    assert summary["correct_after_repair"] == 22
    assert summary["incorrect"] == 336
    assert summary["executed_wrong"] == 289
    assert summary["rejected"] == 47
    assert summary["gold_error"] == 0
    assert summary["compare_error"] == 0
    assert sum(summary["primary"].values()) == 289
    assert sum(summary["rejection"].values()) == 47
