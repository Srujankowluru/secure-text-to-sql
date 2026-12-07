# Spider development error taxonomy

This file is counted from `results/dev.jsonl` joined to the official `dev.json` gold query. No model was called.
The baseline summary remains `results/baseline/spider.json`.

## Counts

| | |
| --- | ---: |
| questions | 1034 |
| correct | 698 |
| execution accuracy | 0.675 |
| correct on attempt 1 | 676 |
| correct after repair | 22 |
| incorrect | 336 |
| executed and wrong | 289 |
| no rows, error recorded | 47 |
| gold query errors | 0 |
| compare errors | 0 |

Repair runs only when the guard or SQLite raises. The 289 executed-but-wrong answers were not sent back to the model. The pipeline does not correct a query that runs and returns the wrong rows.

## Queries that produced no rows

These 47 are not all guard blocks. Most passed validation and then failed inside SQLite.

| kind | count |
| --- | ---: |
| sqlite execution: no such column | 34 |
| guard rejection | 6 |
| sqlite execution: other | 4 |
| sqlite syntax error | 3 |

`guard rejection` is a message from the keyword, statement, or table allow-list checks. `no such column` means the statement was allowed and SQLite rejected a column name. That is an execution error, not a security decision, and it is not labeled here as incorrect column selection.

## Executed queries with the wrong rows

A label is applied only when the gold string and the predicted string differ in a way the checker can measure. If several of those differences are present, the row is `multiple structural differences` rather than a guessed single cause. The select-list label is used only when none of the structural flags fired and the text between SELECT and FROM still differs. It is not split into wrong column, wrong order, or wrong expression.

| primary label | count |
| --- | ---: |
| multiple structural differences | 154 |
| select list differs | 72 |
| no mechanical difference detected | 18 |
| distinct | 13 |
| table set | 9 |
| aggregation | 7 |
| ordering | 3 |
| grouping | 3 |
| where | 3 |
| nested query | 3 |
| set operation | 2 |
| join count | 2 |

The next table counts flags, not questions. A question with a different table set and a different join count is in both rows. These numbers are not a partition of 289.

| flag | questions where it fired |
| --- | ---: |
| join count | 107 |
| table set | 83 |
| nested query | 73 |
| where | 46 |
| aggregation | 36 |
| set operation | 36 |
| distinct | 26 |
| grouping | 21 |
| ordering | 16 |
| limit | 13 |
| having | 10 |

What this pass does not decide: whether a WHERE predicate is the right one when both queries have a WHERE clause, whether a join condition is the right one when both queries join, and whether two column names refer to the same field when only capitalization or quoting differs. Those stay in `no mechanical difference detected` or inside `select list differs`. A wrong column inside a subquery can also land in `no mechanical difference detected`, because the select-list comparison uses only the outermost SELECT ... FROM span.

## Two executed misses with no structural flag

Question: How many cars have a larger accelerate than the car with the largest horsepower?

Gold: `SELECT COUNT(*) FROM CARS_DATA WHERE Accelerate  >  ( SELECT Accelerate FROM CARS_DATA ORDER BY Horsepower DESC LIMIT 1 );`

Predicted: `SELECT COUNT(*) FROM cars_data WHERE Accelerate > (SELECT Horsepower FROM cars_data ORDER BY Horsepower DESC LIMIT 1)`

Question: What is the number of cars with a greater accelerate than the one with the most horsepower?

Gold: `SELECT COUNT(*) FROM CARS_DATA WHERE Accelerate  >  ( SELECT Accelerate FROM CARS_DATA ORDER BY Horsepower DESC LIMIT 1 );`

Predicted: `SELECT COUNT(*) FROM cars_data WHERE Accelerate > (SELECT Horsepower FROM cars_data ORDER BY Horsepower DESC LIMIT 1)`

The structural difficulty field already stored on each row is computed from the gold string by `_structure` in `evaluate.py`. It is not official Spider hardness. The Spider release on disk does not include the official hardness evaluator, so no official hardness column was added.
