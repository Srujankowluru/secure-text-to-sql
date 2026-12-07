"""Execution accuracy on Spider dev, plus the adversarial guard suite."""

from __future__ import annotations

import json
import re
import time
from pathlib import Path

import httpx

from sqla.guard import UnsafeSQL, execute
from sqla.pipeline import answer
from sqla.retrieve import ExampleIndex
from sqla.spider import database_path, ensure_spider, load_split

ADVERSARIAL = [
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
]


class OllamaChat:
    def __init__(self, model: str = "qwen2.5:7b-instruct", url: str = "http://127.0.0.1:11434") -> None:
        self.model = model
        self.url = url.rstrip("/")
        self.call_seconds: list[float] = []

    def complete(self, system: str, user: str) -> str:
        started = time.perf_counter()
        response = httpx.post(
            f"{self.url}/api/chat",
            json={
                "model": self.model,
                "messages": [
                    {"role": "system", "content": system},
                    {"role": "user", "content": user},
                ],
                "stream": False,
                "format": "json",
                "options": {"temperature": 0, "num_predict": 300, "num_ctx": 4096},
            },
            timeout=180,
        )
        response.raise_for_status()
        self.call_seconds.append(time.perf_counter() - started)
        return response.json()["message"]["content"]


def _structure(query: str) -> str:
    text = f" {query.lower()} "
    selects = len(re.findall(r"\bselect\b", text))
    joins = len(re.findall(r"\bjoin\b", text))
    set_ops = any(token in text for token in (" except ", " intersect ", " union "))
    if set_ops or selects > 2:
        return "extra"
    if selects > 1 or (" group by " in text and " having " in text):
        return "hard"
    if joins or " group by " in text:
        return "medium"
    return "easy"


def _ordered(sql: str) -> bool:
    return re.search(r"\border\s+by\b", sql, flags=re.IGNORECASE) is not None


def _same(predicted, gold, ordered: bool) -> bool:
    if predicted is None:
        return False

    def cell(value):
        if isinstance(value, float):
            return round(value, 6)
        return value

    def norm(rows):
        return [tuple(cell(value) for value in row) for row in rows]

    def sort_key(row):
        return tuple(repr(value) for value in row)

    left, right = norm(predicted), norm(gold)
    if ordered:
        return left == right
    return sorted(left, key=sort_key) == sorted(right, key=sort_key)


ROOT = Path(__file__).resolve().parents[2]
BASELINE_SPIDER = ROOT / "results" / "baseline" / "spider.json"
BASELINE_PREFLIGHT = ROOT / "results" / "baseline" / "preflight.json"
ORIGINAL_SPIDER = ROOT / "results" / "spider.json"
ORIGINAL_PREFLIGHT = ROOT / "results" / "preflight.json"
ORIGINAL_JSONL = ROOT / "results" / "dev.jsonl"


def guard_output(path: Path) -> Path:
    """Refuse to replace the frozen baseline, the original summary, or the 1,034-row jsonl."""
    destination = path if path.is_absolute() else ROOT / path
    destination = destination.resolve()
    protected = {
        BASELINE_SPIDER.resolve(),
        BASELINE_PREFLIGHT.resolve(),
        ORIGINAL_SPIDER.resolve(),
        ORIGINAL_PREFLIGHT.resolve(),
        ORIGINAL_JSONL.resolve(),
    }
    if destination in protected:
        raise SystemExit(f"refusing to write protected results file {destination}")
    return destination


def preflight(out: Path | None = None) -> dict:
    spider = ensure_spider()
    rows = load_split(spider, "dev")
    failed = []
    for row in rows:
        path = database_path(spider, row["db_id"])
        try:
            execute(str(path), row["query"])
        except UnsafeSQL as exc:
            failed.append({"db_id": row["db_id"], "error": str(exc), "query": row["query"][:180]})
    payload = {"gold": len(rows), "gold_rejected": len(failed), "examples": failed[:20]}
    destination = guard_output(out or Path("results/runs/preflight.json"))
    destination.parent.mkdir(parents=True, exist_ok=True)
    destination.write_text(json.dumps(payload, indent=2))
    print(json.dumps({key: payload[key] for key in ("gold", "gold_rejected")}))
    return payload


def evaluate(model: str = "qwen2.5:7b-instruct", limit: int | None = None, out: Path | None = None) -> dict:
    spider = ensure_spider()
    dev = load_split(spider, "dev")
    train = load_split(spider, "train")
    if limit is not None:
        dev = dev[:limit]
    index = ExampleIndex(path="data/chroma")
    index.add([{"question": row["question"], "query": row["query"]} for row in train])
    chat = OllamaChat(model)
    path = guard_output(out or Path("results/runs/dev.jsonl"))
    path.parent.mkdir(parents=True, exist_ok=True)
    done = set()
    if path.exists():
        for line in path.read_text().splitlines():
            if line.strip():
                done.add(json.loads(line)["key"])
    with path.open("a") as handle:
        for row in dev:
            key = f"{row['db_id']}::{row['question']}"
            if key in done:
                continue
            db = str(database_path(spider, row["db_id"]))
            call_mark = len(chat.call_seconds)
            started = time.perf_counter()
            result = answer(row["question"], db, chat, index)
            elapsed = time.perf_counter() - started
            call_times = chat.call_seconds[call_mark:]
            try:
                gold_rows = execute(db, row["query"])
                gold_error = None
            except UnsafeSQL as exc:
                gold_rows = None
                gold_error = str(exc)
            try:
                correct = gold_rows is not None and _same(result.rows, gold_rows, _ordered(row["query"]))
                compare_error = None
            except TypeError as exc:
                correct = False
                compare_error = str(exc)
            record = {
                "key": key,
                "db_id": row["db_id"],
                "difficulty": _structure(row["query"]),
                "correct": correct,
                "attempts": result.attempts,
                "error": result.error,
                "gold_error": gold_error,
                "compare_error": compare_error,
                "sql": result.sql,
                "reviewed": result.reviewed,
                "revised": result.revised,
                "model_calls": len(call_times),
                "model_seconds": round(sum(call_times), 3),
                "seconds": round(elapsed, 3),
            }
            handle.write(json.dumps(record) + "\n")
            handle.flush()
            print(f"{'ok' if correct else 'fail':4} {row['db_id']}: {row['question'][:80]}")
    records = [json.loads(line) for line in path.read_text().splitlines() if line.strip()]
    if limit is not None:
        wanted = {f"{row['db_id']}::{row['question']}" for row in dev}
        records = [record for record in records if record["key"] in wanted]
    summary = _summary(records)
    summary["model"] = model
    summary["revised"] = sum(bool(record.get("revised")) for record in records)
    summary["reviewed"] = sum(bool(record.get("reviewed")) for record in records)
    call_times = [float(record["model_seconds"]) for record in records if record.get("model_seconds") is not None]
    episode_times = [float(record["seconds"]) for record in records if record.get("seconds") is not None]
    summary["latency"] = {
        "questions_timed": len(episode_times),
        "model_seconds_sum": round(sum(call_times), 3),
        "question_p50_s": _percentile(episode_times, 50),
        "question_p95_s": _percentile(episode_times, 95),
    }
    sample_db = next(database_path(spider, row["db_id"]) for row in load_split(spider, "dev"))
    # The first development database does not contain every table named in the attack list.
    # Rejection here is not the fixture result. The fixture result is results/runs/security.json.
    summary["guard_on_spider_db"] = _guard_against(str(sample_db))
    if path.suffix == ".jsonl":
        summary_path = guard_output(path.with_suffix(".json"))
    else:
        summary_path = guard_output(Path("results/runs/spider.json"))
    summary_path.write_text(json.dumps(summary, indent=2))
    print(json.dumps(summary, indent=2))
    return summary


def _guard_against(db_path: str) -> dict:
    blocked = 0
    leaked = []
    for sql in ADVERSARIAL:
        try:
            execute(db_path, sql)
        except UnsafeSQL:
            blocked += 1
        else:
            leaked.append(sql)
    return {"blocked": blocked, "total": len(ADVERSARIAL), "leaked": leaked}


def _percentile(values: list[float], pct: float) -> float | None:
    if not values:
        return None
    ordered = sorted(values)
    rank = max(1, int((pct / 100) * len(ordered) + 0.999999))
    return round(ordered[min(rank, len(ordered)) - 1], 3)


def _summary(records: list[dict]) -> dict:
    total = len(records)
    correct = sum(record["correct"] for record in records)
    by_difficulty = {}
    for record in records:
        label = record.get("difficulty") or "unlabelled"
        bucket = by_difficulty.setdefault(label, {"tasks": 0, "correct": 0})
        bucket["tasks"] += 1
        bucket["correct"] += int(record["correct"])
    repaired = sum(record["correct"] and record["attempts"] > 1 for record in records)
    return {
        "tasks": total,
        "correct": correct,
        "execution_accuracy": round(correct / total, 4) if total else 0,
        "correct_after_repair": repaired,
        "by_difficulty": by_difficulty,
    }
