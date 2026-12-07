# Results

Official Spider development set, 1,034 questions, Qwen2.5 7B Instruct, temperature 0. The published execution accuracy is 0.675 (698/1034). A review pass scored 0.632 (653/1034) and was removed.

| | Published pipeline | Review pass, removed |
| --- | ---: | ---: |
| All questions | 698/1034 | 653/1034 |
| Easy | 348/428 | 321/428 |
| Medium | 230/376 | 220/376 |
| Hard | 85/150 | 80/150 |
| Extra | 35/80 | 32/80 |

The buckets are counted from the gold string. They are not official Spider hardness. The review replaced 181 predictions: 74 of the replacements were correct and 107 were wrong. It did not see the gold SQL.

![Review pass against the published pipeline](figures/review.png)

## Where the published misses are

Repair runs only when the guard or SQLite rejects the statement.

| Outcome | Questions |
| --- | ---: |
| Correct on the first attempt | 676 |
| Correct after repair | 22 |
| Executed and returned the wrong rows | 289 |
| No rows returned | 47 |

![Outcomes of the 1,034 questions](figures/misses.png)

## Guard

| Check | Result |
| --- | ---: |
| Documented attacks rejected | 23/23 |
| Unsafe executions | 0 |
| Gold queries rejected | 0/1034 |

The 23 attacks are one fixture. They are not a certification. The file is `results/runs/v2/security.json`.
