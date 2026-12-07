# Secure text-to-SQL

![Tests](https://github.com/Srujankowluru/secure-text-to-sql/actions/workflows/tests.yml/badge.svg)

<p align="center">
  <strong>Natural-language questions → guarded SQL → read-only execution</strong><br/>
  <em>Spider development benchmark · Qwen2.5 7B Instruct · SQLite</em>
</p>

![Published pipeline versus the removed review pass](docs/figures/review.png)

## Interview snapshot

| Measurement | Result |
| --- | ---: |
| Official Spider development questions | 1,034 |
| Published execution accuracy | **698/1,034 (0.675)** |
| Correct on first attempt | 676 |
| Correct after error-triggered repair | 22 |
| Executed but returned wrong rows | 289 |
| Error / no rows | 47 |
| Gold queries rejected by updated guard | **0/1,034** |
| Documented attack fixture rejected | **23/23** |
| Unsafe executions in that fixture | **0** |

The 23 attacks are a bounded fixture, **not a security certification**. The model was not fine-tuned. A later semantic-review pass scored 653/1,034 (0.632) and was removed from the live pipeline because it reduced accuracy.

## Pipeline

```mermaid
flowchart TD
  A[Natural-language question] --> B[Load that database's CREATE TABLE schema]
  B --> C[Retrieve three similar training examples]
  C --> D[Qwen2.5 7B returns JSON + SQL]
  D --> E[Parse, allow-list and validate]
  E -->|Rejected| F[Return guard error]
  E -->|Accepted| G[Read-only SQLite connection]
  G -->|SQLite error| F
  F -->|Attempts remain, max 3 total| D
  G -->|Rows returned| H[Compare rows with gold result]
  H --> I[Record execution accuracy]
```

Repair is triggered only when the guard or SQLite raises an error. A query that executes successfully but returns the wrong rows is **not** sent for semantic repair.

## Model-pass comparison

| Evaluation | Correct | Execution accuracy | Decision |
| --- | ---: | ---: | --- |
| Published pipeline | 698/1,034 | **0.675** | Kept |
| Bounded semantic-review pass | 653/1,034 | 0.632 | Removed |

The review pass replaced 181 predictions: 74 replacements were correct and 107 were wrong. It did not see the gold SQL. The detailed comparison is in [docs/results.md](docs/results.md).

## Security boundary

- One `SELECT` or `WITH` statement; comments stripped and stacked statements rejected.
- Table allow-list derived from the connected database schema.
- SQLite opened with `mode=ro`; `PRAGMA query_only` is enabled.
- An SQLite authorizer denies write and administrative actions.
- A 500,000-step progress-callback budget and a separate 30-second wall-clock limit.
- The same guarded execution path is used for generated SQL and repair attempts.

[Security audit and test evidence](analysis/security_audit.md) · [Error taxonomy](analysis/error_taxonomy.md) · [Architecture details](docs/architecture.md)

## Run locally

```bash
python3 -m venv .venv
.venv/bin/pip install -e . pytest
PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 .venv/bin/pytest -q
.venv/bin/python -m sqla taxonomy
.venv/bin/python -m sqla security
.venv/bin/python -m sqla preflight
```

For the full model evaluation, install the official Spider dataset (downloaded on first use) and run Ollama with `qwen2.5:7b-instruct`:

```bash
.venv/bin/python -m sqla eval
```

The preflight command checks the official development gold queries through the guard. The evaluation command calls the model and writes new run artifacts under `results/runs/`. Frozen baseline files are protected from overwrite.

## Reproducibility and limits

- Frozen baseline: `results/baseline/spider.json` and `results/baseline/preflight.json`.
- Published development rows: `results/dev.jsonl` (included in this public repository as an evaluation artifact).
- The structural difficulty buckets are computed from gold SQL strings; they are **not** official Spider hardness labels.
- Retrieval uses a hashed bag-of-words representation, not a neural embedding model.
- The guard fixture demonstrates the tested cases only. It does not prove that every hostile query is blocked.
- The pipeline does not fix a semantically wrong query if SQLite executes it successfully.

See [the full result tables](docs/results.md) for per-bucket comparisons, miss breakdown and guard results.
