# Phase 3 completion

Historical note (2026-12-05): this document records the local Phase 3 checkpoint before the repository was published. The original baseline commit remains preserved in the repository history.

## Initial baseline

| file | sha256 |
| --- | --- |
| `results/baseline/spider.json` | `f414cffc10b595269927c84aa662cf5dd4aaee7ad7d5d2739d5e104edc6adf7c` |
| `results/baseline/preflight.json` | `3d9dc3442c20603bd70e70b9b13f804c8d1fc90af24652fad8d21b63dbbbb5d6` |

Both copies were checked byte-for-byte against the originals before edits. `results/dev.jsonl` was left in place (1,034 lines) and is included in the published repository as an evaluation artifact.

Recounted from that jsonl, joined to official `dev.json`: 698 correct, 676 on attempt 1, 22 after repair, 336 incorrect, 289 executed and wrong, 47 with an error and no rows, 0 gold errors, 0 compare errors. Execution accuracy 0.675.

## Changes

- Pydantic is not involved here. The execution path gained a wall-clock limit beside the existing step budget, CTE names with column lists are recognized, and a missing database raises `UnsafeSQL` without creating a file.
- `execute` remains the only generated-SQL path, including repair. `run_readonly` is the authorizer boundary and can be called without the keyword filter.
- New eval and preflight writes go to `results/runs/`. The commands refuse the frozen files and `results/dev.jsonl`.
- Error taxonomy and the 23-attack fixture were added. No new model evaluation was run.

## Security

Documented fixture, `results/runs/v2/security.json`: 23 inputs, 23 rejected, 0 accepted, 0 unsafe executions, rows unchanged.

The authorizer was also called directly, and an `INSERT` was attempted on a writable connection with only the authorizer installed. Repair that returns `DELETE` three times does not change the table.

Gold queries through the updated guard: `results/runs/preflight.json`, 1,034 queries, 0 rejected.

## Error taxonomy

`analysis/error_taxonomy.md`. Of the 47 errors, 6 are guard rejections and 41 are SQLite syntax or execution errors. Of the 289 wrong executions, 154 have more than one measured structural difference and were not given a single cause. 18 had no measured structural flag. Two of those are a wrong column inside a subquery, which the checker does not compare.

## Tests

`PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 .venv/bin/pytest -q`

17 passed, 0 failed. The suite does not call Ollama. One test reads `results/dev.jsonl` and checks the frozen counts. It skips if that file is absent.

## Benchmark reproduction

The 0.675 score was not re-run. The guard-only pass of the 1,034 gold queries was re-run and still rejects 0. Official Spider hardness was not added. The release on disk has no hardness evaluator. The existing structural labels stay labeled as structural.

## New results

No new execution-accuracy number. The new measured results are the guard rerun (0/1034 rejected) and the 23-attack fixture (23/23 rejected, 0 unsafe).

## Limits

Repair does not fix a query that returns the wrong rows. The attack set is 23 strings on one fixture. The taxonomy does not adjudicate predicates or join conditions when both queries have them.

## Commands

```bash
PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 .venv/bin/pytest -q
.venv/bin/python -m sqla taxonomy
.venv/bin/python -m sqla security
.venv/bin/python -m sqla preflight
```

`eval` is the model run. It was not used in this phase. It writes under `results/runs/` and needs Ollama `qwen2.5:7b-instruct`.
