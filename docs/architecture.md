# Architecture

```mermaid
flowchart TD
  question[Question] --> schema[Read that database DDL]
  schema --> examples[Retrieve three training examples]
  examples --> model[Model returns JSON with one SQL string]
  model --> extract[Extract the SQL]
  extract --> guard[Parse, one statement, keywords, table allow-list]
  guard --> run[Read-only file, query_only, authorizer, step budget, wall clock]
  run -->|rows| done[Return rows]
  run -->|UnsafeSQL and attempts remain| model
  run -->|attempts used up| fail[Return the error and no rows]
```

Each Spider `db_id` is its own SQLite file. The schema is the `CREATE TABLE` text from that file, including foreign keys when the DDL contains them. There is no separate foreign-key list and no schema pruning. Example retrieval is a hashed bag of words over the training questions, not a neural embedding.

The model is `qwen2.5:7b-instruct` through Ollama, temperature 0, `num_predict` 300, `num_ctx` 4096. It was not fine-tuned.

Repair happens only after `UnsafeSQL`. A query that runs and returns the wrong rows is kept. The attempt cap is 3, counting the first try.

The structural difficulty labels in the baseline are computed from the gold string in `evaluate._structure`. They are not official Spider hardness. The downloaded Spider release does not include the official hardness evaluator.

## Execution boundary

`execute` is the only path that runs generated SQL, including repair. It validates, then `run_readonly` opens the file with `mode=ro`, sets `PRAGMA query_only` before installing the authorizer, and installs both limits.

`schema_text` and `tables_of` open the same kind of read-only URI to read `sqlite_master`. They do not run the generated statement.

The step budget counts SQLite progress callbacks, one every 1,000 VM instructions, and stops after 500,000 callbacks. The wall-clock limit is 30 seconds on the same callback. Neither limit is a substitute for the other.
