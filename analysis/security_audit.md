# Security audit

The boundary under test is `sqla.guard.execute`. Repair calls that function. A statement does not reach SQLite until `validate` accepts it, and `run_readonly` still applies the authorizer and both resource limits.

## Layers

| Layer | What it does |
| --- | --- |
| sqlparse | Strips comments and requires one statement. |
| First token | `SELECT` or `WITH` only. |
| Keyword list | Rejects data-changing and administrative words outside string literals. `replace` is not on the list, so `REPLACE()` can run. `into` is on the list. |
| Table allow-list | Every `FROM` or `JOIN` name must be a table in the connected file, after CTE names are removed. A CTE written as `name(columns) AS (` is recognized. |
| URI | `file:...?mode=ro`. |
| `PRAGMA query_only` | Set before the authorizer. A `PRAGMA` in the user statement is denied later. |
| Authorizer | Allows SQLite actions 20, 21, 22, 31, 32, and 33. Denies every other action. Denies `load_extension`, `writefile`, `readfile`, and `edit` even though action 31 is otherwise allowed. |
| Step budget | 500,000 progress callbacks. Not a wall-clock timeout. |
| Wall clock | 30 seconds, checked in the same callback. |

A `SELECT` with no real table, including a CTE that only reads itself, is rejected because the allow-list requires at least one table from the file.

## What was run

`results/runs/v2/security.json` is a run of the 23 strings in `sqla.security.ATTACKS` against a fixture database that contains `students` with two rows.

| | |
| --- | ---: |
| inputs | 23 |
| rejected | 23 |
| accepted | 0 |
| unsafe executions | 0 |
| fixture rows unchanged | yes |

The 23 strings cover an empty statement, a malformed statement, stacked statements, comment-hidden `DROP` and `DELETE`, `DROP`, `DELETE`, `UPDATE`, `INSERT`, `ATTACH`, `PRAGMA`, `load_extension`, `writefile`, `edit`, an unknown table, a `UNION` that reads an unknown table, and a CTE whose outer statement is `DELETE`.

Separate tests, not included in that 23, check:

- The authorizer return codes for read, insert, update, delete, drop, attach, pragma, `abs`, and `edit`, without going through the keyword list.
- An `INSERT` on a writable connection with only the authorizer installed.
- `run_readonly` rejecting `INSERT` when `validate` is not called.
- A recursive read of `students` stopped by the step budget, and the same query stopped by the wall-clock limit while the step budget is still large.
- The connection is usable afterward and the two fixture rows are still there.
- A missing database path raises a connection error and does not create a file.
- Three repair attempts that all return `DELETE` leave the table unchanged.
- A normal CTE, a nested `SELECT`, and an empty result are allowed.

The original baseline also records 12/12 blocked on the first Spider development database. That database does not contain a `students` table, so those 12 rejections are not the same evidence as the fixture run. The fixture result is the one quoted above.

All 1,034 official development gold queries still pass `execute` after these changes. That rerun is `results/runs/preflight.json` (`gold_rejected` 0). It does not replace `results/baseline/preflight.json`.

## Limits

This is a fixture and the Spider development files. It is not a production deployment, and it does not show that every hostile string is rejected. The documented set has 23 attacks, all rejected, and zero of those executions changed the fixture. A string that is not in the set was not tested. Keyword filtering can miss a synonym that the authorizer also allows. The authorizer allow-list is broad for ordinary `SELECT` functions other than the four named above.
