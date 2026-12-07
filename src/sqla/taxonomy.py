"""Classify the frozen Spider misses. No model calls."""

from __future__ import annotations

import json
import re
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
JSONL = ROOT / "results" / "dev.jsonl"
DEV = ROOT / "data" / "spider" / "spider_data" / "dev.json"
REPORT = ROOT / "analysis" / "error_taxonomy.md"


def features(sql: str) -> dict:
    text = f" {(sql or '').lower()} "
    tables = set(re.findall(r"\b(?:from|join)\s+([a-z_][a-z0-9_]*)", text))
    return {
        "tables": frozenset(tables),
        "joins": len(re.findall(r"\bjoin\b", text)),
        "selects": len(re.findall(r"\bselect\b", text)),
        "aggs": frozenset(re.findall(r"\b(count|sum|avg|min|max)\s*\(", text)),
        "group": " group by " in text,
        "having": " having " in text,
        "where": " where " in text,
        "order": " order by " in text,
        "desc": bool(re.search(r"\bdesc\b", text)),
        "distinct": " distinct " in text,
        "limit": " limit " in text,
        "union": " union " in text,
        "intersect": " intersect " in text,
        "except": " except " in text,
    }


def structural_flags(gold: str, predicted: str) -> list[str]:
    """Mechanical differences only. A query can carry more than one."""
    left, right = features(gold), features(predicted)
    found = []
    if (left["union"], left["intersect"], left["except"]) != (right["union"], right["intersect"], right["except"]):
        found.append("set operation")
    if left["selects"] != right["selects"]:
        found.append("nested query")
    if left["tables"] != right["tables"]:
        found.append("table set")
    if left["joins"] != right["joins"]:
        found.append("join count")
    if left["aggs"] != right["aggs"]:
        found.append("aggregation")
    if left["group"] != right["group"]:
        found.append("grouping")
    if left["having"] != right["having"]:
        found.append("having")
    if left["where"] != right["where"]:
        found.append("where")
    if left["order"] != right["order"] or (left["order"] and right["order"] and left["desc"] != right["desc"]):
        found.append("ordering")
    if left["distinct"] != right["distinct"]:
        found.append("distinct")
    if left["limit"] != right["limit"]:
        found.append("limit")
    return found


def select_list(sql: str) -> str:
    match = re.search(r"select\s+(.*?)\s+from\s", sql or "", flags=re.IGNORECASE | re.DOTALL)
    if not match:
        return ""
    return re.sub(r"[`\s]+", "", match.group(1).lower())


def rejection_kind(error: str) -> str:
    text = (error or "").strip().split("\n")[-1].lower()
    if any(piece in text for piece in ("forbidden", "only select", "only one statement", "empty sql", "query must read only")):
        return "guard rejection"
    if "syntax" in text or text.startswith("near "):
        return "sqlite syntax error"
    if "no such column" in text:
        return "sqlite execution: no such column"
    return "sqlite execution: other"


def primary_label(gold: str, predicted: str) -> str:
    found = structural_flags(gold, predicted)
    if len(found) == 1:
        return found[0]
    if len(found) > 1:
        return "multiple structural differences"
    if select_list(gold) != select_list(predicted):
        return "select list differs"
    return "no mechanical difference detected"


def load_records() -> list[dict]:
    records = [json.loads(line) for line in JSONL.read_text().splitlines() if line.strip()]
    gold_rows = json.loads(DEV.read_text())
    gold = {f"{row['db_id']}::{row['question']}": row for row in gold_rows}
    for record in records:
        record["gold"] = gold[record["key"]]["query"]
    return records


def summarize(records: list[dict]) -> dict:
    wrong = [row for row in records if not row["correct"]]
    rejected = Counter(rejection_kind(row.get("error") or "") for row in wrong if row.get("error"))
    executed = [row for row in wrong if not row.get("error")]
    primary = Counter(primary_label(row["gold"], row.get("sql") or "") for row in executed)
    flags = Counter()
    for row in executed:
        for name in structural_flags(row["gold"], row.get("sql") or ""):
            flags[name] += 1
    return {
        "tasks": len(records),
        "correct": sum(row["correct"] for row in records),
        "correct_attempt_1": sum(row["correct"] and row["attempts"] == 1 for row in records),
        "correct_after_repair": sum(row["correct"] and row["attempts"] > 1 for row in records),
        "incorrect": len(wrong),
        "executed_wrong": len(executed),
        "rejected": sum(rejected.values()),
        "gold_error": sum(bool(row.get("gold_error")) for row in records),
        "compare_error": sum(bool(row.get("compare_error")) for row in records),
        "rejection": rejected,
        "primary": primary,
        "flags": flags,
    }


def write_report() -> Path:
    records = load_records()
    summary = summarize(records)
    examples = []
    for row in records:
        if row["correct"] or row.get("error"):
            continue
        if primary_label(row["gold"], row.get("sql") or "") == "no mechanical difference detected":
            examples.append(row)
            if len(examples) == 2:
                break
    lines = [
        "# Spider development error taxonomy",
        "",
        "This file is counted from `results/dev.jsonl` joined to the official `dev.json` gold query. No model was called.",
        "The baseline summary remains `results/baseline/spider.json`.",
        "",
        "## Counts",
        "",
        "| | |",
        "| --- | ---: |",
        f"| questions | {summary['tasks']} |",
        f"| correct | {summary['correct']} |",
        f"| execution accuracy | {summary['correct'] / summary['tasks']:.3f} |",
        f"| correct on attempt 1 | {summary['correct_attempt_1']} |",
        f"| correct after repair | {summary['correct_after_repair']} |",
        f"| incorrect | {summary['incorrect']} |",
        f"| executed and wrong | {summary['executed_wrong']} |",
        f"| no rows, error recorded | {summary['rejected']} |",
        f"| gold query errors | {summary['gold_error']} |",
        f"| compare errors | {summary['compare_error']} |",
        "",
        "Repair runs only when the guard or SQLite raises. The 289 executed-but-wrong answers were not sent back to the model. The pipeline does not correct a query that runs and returns the wrong rows.",
        "",
        "## Queries that produced no rows",
        "",
        "These 47 are not all guard blocks. Most passed validation and then failed inside SQLite.",
        "",
        "| kind | count |",
        "| --- | ---: |",
    ]
    for name, count in summary["rejection"].most_common():
        lines.append(f"| {name} | {count} |")
    lines.extend(
        [
            "",
            "`guard rejection` is a message from the keyword, statement, or table allow-list checks. "
            "`no such column` means the statement was allowed and SQLite rejected a column name. "
            "That is an execution error, not a security decision, and it is not labeled here as incorrect column selection.",
            "",
            "## Executed queries with the wrong rows",
            "",
            "A label is applied only when the gold string and the predicted string differ in a way the checker can measure. "
            "If several of those differences are present, the row is `multiple structural differences` rather than a guessed single cause. "
            "The select-list label is used only when none of the structural flags fired and the text between SELECT and FROM still differs. "
            "It is not split into wrong column, wrong order, or wrong expression.",
            "",
            "| primary label | count |",
            "| --- | ---: |",
        ]
    )
    for name, count in summary["primary"].most_common():
        lines.append(f"| {name} | {count} |")
    lines.extend(
        [
            "",
            "The next table counts flags, not questions. A question with a different table set and a different join count is in both rows. These numbers are not a partition of 289.",
            "",
            "| flag | questions where it fired |",
            "| --- | ---: |",
        ]
    )
    for name, count in summary["flags"].most_common():
        lines.append(f"| {name} | {count} |")
    lines.extend(
        [
            "",
            "What this pass does not decide: whether a WHERE predicate is the right one when both queries have a WHERE clause, whether a join condition is the right one when both queries join, and whether two column names refer to the same field when only capitalization or quoting differs. Those stay in `no mechanical difference detected` or inside `select list differs`. A wrong column inside a subquery can also land in `no mechanical difference detected`, because the select-list comparison uses only the outermost SELECT ... FROM span.",
            "",
            "## Two executed misses with no structural flag",
            "",
        ]
    )
    for row in examples:
        lines.append(f"Question: {row['key'].split('::', 1)[1][:160]}")
        lines.append("")
        lines.append(f"Gold: `{row['gold'][:240]}`")
        lines.append("")
        lines.append(f"Predicted: `{(row.get('sql') or '')[:240]}`")
        lines.append("")
    lines.append(
        "The structural difficulty field already stored on each row is computed from the gold string by `_structure` in `evaluate.py`. It is not official Spider hardness. The Spider release on disk does not include the official hardness evaluator, so no official hardness column was added."
    )
    lines.append("")
    REPORT.parent.mkdir(parents=True, exist_ok=True)
    REPORT.write_text("\n".join(lines))
    return REPORT
