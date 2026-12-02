# Mystic

![mystic-logo](./docs/mystic-logo.png)

An agentic harness for generating SQL from natural language queries.

## Overview

LLMs are quite capable at generating SQL queries. I would wager that you could point them at most databases and get a
reasonable-looking answer.

But how do you know whether that answer is accurate? How much can you trust it, and how often can you expect it to be wrong?

Will switching from Sol to Opus change the answer you get? How about changing your context length?

How can you be sure that the model knows that the `customer` table has been deprecated for 5 years and it is actually the `client` table that contains the latest data?

Mystic provides a harness that addresses the above, allowing you to confidently build text to SQL features

## Usage

TODO: Flesh this out after implementation

```

For starters this is just a CLI with an "ask" command. Ask outputs the SQL but does not connect to the target DB or evaulate it beyond basic validation where requested:

> mystic ask "how much sales volume did we produce last year"

   SELECT ...


Modes: Extraction | Direct

Extraction is a function of the input DB description and your query. It outputs an IR which then can be lowered into one of the supported dialects (e.g. semantic-db did something similar targeting Datafusion SQL)

Direct asks the LLM to directly write SQl in the dialect of interest, Optionally with a linting step to catch invalid SQL.

DB Descriptors:

These can either be a semantic descriptor such as Ossie (same as semantic-db) or a "raw" descriptor with the DDL (we will compute benchmarks for both to measure the impact of the semantic
formats on mystic's accuracy).

Model providers:

Any OpenAI-compatible API

Context length, etc. should be tunable. One thing we will do is run benchmarks with different LLM settings so we can produce accuracy curves. That way users can say given model M, what context lenght gives me the
accuracy I require while optimizing for token usage.

```

## Supported Dialects

For starters the direct mode can support Postgres, ClickHouse, DuckDB, and Datafusion SQL (semantic-db)

The extraction mode sticks to Datafusion SQL as a first step since we already have some reference work in semantic-db.

## Benchmarks

| Model          | Dataset                          | Engine     | Mode              | Descriptor    | Execution accuracy |
| -------------- | -------------------------------- | ---------- | ----------------- | ------------- | -----------------: |
| `gpt-6.1-sol`  | BIRD Mini-Dev Formula 1 (2026)   | PostgreSQL | Direct            | Annotated DDL |              83.6% |
| `gpt-6.1-sol`  | BIRD Mini-Dev Formula 1 (2026)   | PostgreSQL | Direct            | DDL           |              83.6% |
| `gpt-6.1-sol`  | BIRD Mini-Dev Formula 1 (2026)   | PostgreSQL | Direct            | Matched Ossie |              83.6% |
| `gpt-6.1-sol`  | BIRD Mini-Dev Formula 1 (2026)   | PostgreSQL | Direct            | Ossie         |              83.6% |
| `gpt-6-sol`    | Commerce                         | DataFusion | Direct            | DDL           |              83.0% |
| `gpt-6.1-sol`  | BIRD Mini-Dev Formula 1 (2026)   | DataFusion | Direct            | DDL           |              72.7% |
| `gpt-6.1-sol`  | BIRD Mini-Dev Formula 1 (2026)   | DataFusion | Direct            | Ossie         |              70.9% |
| `gpt-4.1-mini` | Commerce                         | DataFusion | Direct            | DDL           |              67.0% |
| `gpt-6.1-sol`  | BIRD Mini-Dev Formula 1 (2026)   | DataFusion | Extraction        | Ossie         |              12.7% |
| `gpt-6.1-sol`  | BIRD Mini-Dev Formula 1 (2026)   | DataFusion | Extraction        | DDL           |               9.1% |
