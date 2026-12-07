# Secure text-to-SQL

**Cite these numbers.** Official Spider development execution accuracy is 0.675, 698 of 1,034, with Qwen2.5 7B Instruct at temperature 0. A later review pass scored 653 of 1,034 and was removed from the live pipeline. The guard rejected 23 of 23 attacks in `results/runs/v2/security.json` and rejected 0 of 1,034 gold queries. That attack file is one fixture, not a certification.

![The review pass was worse in every bucket](docs/figures/review.png)

The miss breakdown and the guard table are in [docs/results.md](docs/results.md).

A text-to-SQL pipeline for Spider. For each question the model sees the `CREATE TABLE` text of that question's own SQLite file, including foreign keys when the DDL has them, plus three similar training examples. It returns one JSON object with a SQL string. The guard checks the string, then SQLite runs it read-only. If the guard or SQLite rejects it, the error is sent back for another try, up to three tries in total.

Repair does not run when the statement executes and the rows are wrong. On the frozen development run, 289 of the 336 misses were of that kind.

The model was not fine-tuned.

## Architecture

```mermaid
flowchart TD
  question[Question] --> schema[DDL for that database]
  schema --> examples[Three retrieved examples]
  examples --> model[JSON SQL]
  model --> guard[Parse and allow-list]
  guard --> run[Read-only execution]
  run -->|error, tries left| model
  run -->|rows| done[Compare with the gold rows]
```

`docs/architecture.md` has the execution boundary. `analysis/security_audit.md` is the security note. `analysis/error_taxonomy.md` is the breakdown of the frozen misses.

## Stack

Python 3.12, sqlparse, Chroma, httpx, Ollama. The example index uses a hashed bag of words, not a neural embedding. Tests do not call the model.

## Run

```bash
python3 -m venv .venv
.venv/bin/pip install -e . pytest
PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 .venv/bin/pytest -q
.venv/bin/python -m sqla taxonomy
.venv/bin/python -m sqla security
.venv/bin/python -m sqla preflight
```

`preflight` reads the official Spider development queries through the guard and writes `results/runs/preflight.json`. `eval` calls Ollama `qwen2.5:7b-instruct` at temperature 0 (`num_predict` 300, `num_ctx` 4096) and writes `results/runs/dev.jsonl` and `results/runs/spider.json`. Those commands refuse to write `results/spider.json`, `results/preflight.json`, `results/dev.jsonl`, or `results/baseline/`.

Spider is downloaded on first use to `data/spider/` from the official release (Drive id `1403EGqzIDoHMdQF4c9Bkyl7dZLZ5Wt6J`). The train split used for retrieval is `train_spider.json`. `data/` is gitignored.

Set `PYTEST_DISABLE_PLUGIN_AUTOLOAD=1` so a system ROS plugin does not collect the tests.

## Security boundary

One `SELECT` or `WITH`, comments stripped, one statement, a keyword list, and a table allow-list. The file is opened `mode=ro`. `PRAGMA query_only` is set before the authorizer. The authorizer denies writes and denies `load_extension`, `writefile`, `readfile`, and `edit`. A progress callback enforces two different limits: 500,000 SQLite VM-step callbacks, and 30 seconds of wall-clock time. The step budget is not a timeout.

On the documented 23-attack fixture in `results/runs/security.json`: 23 rejected, 0 accepted, 0 unsafe executions, fixture rows unchanged. That is the fixture listed in `sqla.security.ATTACKS`. It is not a claim about every database or every attack string.

## Baseline

Frozen files:

| file | sha256 |
| --- | --- |
| `results/baseline/spider.json` | `f414cffc10b595269927c84aa662cf5dd4aaee7ad7d5d2739d5e104edc6adf7c` |
| `results/baseline/preflight.json` | `3d9dc3442c20603bd70e70b9b13f804c8d1fc90af24652fad8d21b63dbbbb5d6` |

Commit `77d9251d82475e690ff682dcea0e79fab5484ac3`. Model `qwen2.5:7b-instruct`, temperature 0, official development set.

| | |
| --- | ---: |
| questions | 1034 |
| correct executions | 698 |
| execution accuracy | 0.675 |
| correct on the first attempt | 676 |
| correct after repair | 22 |
| incorrect | 336 |
| executed but wrong | 289 |
| error, no rows | 47 |
| gold queries rejected by the guard | 0 |

The 47 errors are not all guard blocks: 34 are `no such column`, 6 are guard rejections, 3 are syntax errors, and 4 are other SQLite errors. Of the 289 executed misses, 154 differ from the gold query in more than one measured way, so they are not given a single cause. The structural buckets in the baseline (easy 348/428, medium 230/376, hard 85/150, extra 35/80) are counted from the gold string. They are not official Spider hardness. The release on disk does not include that evaluator.

A later guard-only pass of the same 1,034 gold queries, after the CTE-name and wall-clock changes, is `results/runs/preflight.json`. It also rejected 0. It is not a new model score. The 0.675 figure was not re-measured.

## V2 semantic review

One bounded review was measured on all 1,034 development questions and then taken out of the pipeline. The run is `results/runs/v2/spider-v2.json`. After a SELECT executed, a second model call saw the question, schema, SQL, and a one-row execution summary. It did not see the gold SQL. A different SELECT was executed only if it passed the same guard. 181 predictions were replaced. 74 of those replacements were correct and 107 were wrong. The full run scored 653/1034 (0.6315), below 698/1034. The live pipeline is the frozen one again. The lower score is not an improvement.

Question latency on that run was p50 0.992 s and p95 2.878 s. Model time summed to 1286.6 s across 2,180 calls. A fresh guard-only pass, `results/runs/v2/preflight.json`, rejected 0 of 1,034 gold queries. The 23-attack fixture in `results/runs/v2/security.json` rejected 23/23 with 0 unsafe executions.

## Limits

The pipeline does not repair a query that returns the wrong rows. Schema linking is the full DDL, not a selected subset. Retrieval is a hash embedding. The authorizer still allows ordinary SQL functions other than the four it names. The attack result is the 23-string fixture, not a production certification. A second model opinion on an executed query made the development score worse, so it is not part of the current path.
