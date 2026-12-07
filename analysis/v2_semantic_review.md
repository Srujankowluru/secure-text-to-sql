# V2 semantic review

The live pipeline is unchanged from the frozen Spider run: generate a SELECT, repair only when the guard or SQLite rejects it, at most three attempts. A review step was added, measured, and removed.

## What was measured

`results/runs/v2/spider-v2.jsonl` is the full development set. The summary is `results/runs/v2/spider-v2.json`.

The reviewer saw the question, the schema, the SQL, and the row count plus the first row. The prompt said it did not have the official answer. Gold SQL was used only after generation, to score the row. A replacement ran through `execute`, so the authorizer, the read-only connection, the step budget, and the 30-second limit still applied. An unsafe replacement kept the original SELECT.

| | frozen pipeline | review run |
| --- | ---: | ---: |
| questions | 1034 | 1034 |
| correct | 698 | 653 |
| execution accuracy | 0.675 | 0.6315 |
| predictions replaced |  | 181 |
| replaced and correct |  | 74 |
| replaced and wrong |  | 107 |
| model calls |  | 2180 |
| model seconds |  | 1286.6 |
| question p50 / p95 |  | 0.992 s / 2.878 s |

By the same structural buckets stored on the rows: easy 321/428, medium 220/376, hard 80/150, extra 32/80. The frozen run was 348/428, 230/376, 85/150, and 35/80. Every bucket was lower.

## Decision

653 is not better than 698. The review code was removed from `answer`. The result files stay. `reviewed` and `revised` on new answers default to false.

## Security checks that stayed green

- `results/runs/v2/security.json`: 23 inputs, 23 rejected, 0 unsafe executions, database unchanged.
- `results/runs/v2/preflight.json`: 1,034 gold queries, 0 rejected.
- Unit tests cover the authorizer, a writable-connection attack, a missing database, malformed SQL, the wall-clock limit, the step budget, and a repair loop that cannot run `DELETE`.
