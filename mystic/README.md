# Mystic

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

Execution accuracy is the percentage of scored questions whose generated SQL returns the expected rows on the listed engine. Formula 1 direct mode defaults to PostgreSQL, the native dialect of this 66-question BIRD Mini-Dev snapshot. Extraction uses DataFusion. All 66 reference queries reproduced the expected rows on both engines. Commerce has 100 scored questions and uses DataFusion.

| Model          | Dataset                 | Engine     | Mode       | Descriptor | Execution accuracy |
| -------------- | ----------------------- | ---------- | ---------- | ---------- | -----------------: |
| `gpt-6-sol`    | Commerce                | DataFusion | Direct     | DDL        |              83.0% |
| `gpt-4.1-mini` | Commerce                | DataFusion | Direct     | DDL        |              67.0% |
| `gpt-6-sol`    | BIRD Mini-Dev Formula 1 | DataFusion | Direct     | DDL        |              51.5% |
| `gpt-6-sol`    | BIRD Mini-Dev Formula 1 | DataFusion | Direct     | Ossie      |              51.5% |
| `gpt-6-sol`    | BIRD Mini-Dev Formula 1 | PostgreSQL | Direct     | DDL        |              51.5% |
| `gpt-6-sol`    | BIRD Mini-Dev Formula 1 | PostgreSQL | Direct     | Ossie      |              51.5% |
| `gpt-6-sol`    | BIRD Mini-Dev Formula 1 | DataFusion | Extraction | Ossie      |              43.9% |
| `gpt-6-sol`    | BIRD Mini-Dev Formula 1 | DataFusion | Extraction | DDL        |              42.4% |
| `gpt-4.1-mini` | BIRD Mini-Dev Formula 1 | DataFusion | Direct     | Ossie      |              31.8% |
| `gpt-4.1-mini` | BIRD Mini-Dev Formula 1 | PostgreSQL | Direct     | Ossie      |              31.8% |
| `gpt-4.1-mini` | BIRD Mini-Dev Formula 1 | DataFusion | Direct     | DDL        |              28.8% |
| `gpt-4.1-mini` | BIRD Mini-Dev Formula 1 | PostgreSQL | Direct     | DDL        |              28.8% |
| `gpt-4.1-mini` | BIRD Mini-Dev Formula 1 | DataFusion | Extraction | DDL        |              12.1% |
| `gpt-4.1-mini` | BIRD Mini-Dev Formula 1 | DataFusion | Extraction | Ossie      |              10.6% |

The PostgreSQL runs used identical prompts for Sol and Mini. The historical DataFusion runs used the revised prompt and extraction compiler for Sol and the earlier baseline for Mini. [Formula 1 accuracy audit](docs/generated/formula1-accuracy-audit.md) · [DataFusion Sol results](docs/generated/sol-performance.md) · [DataFusion Mini results](docs/generated/benchmarks.md)

[How to add an evaluation dataset](docs/generated/evaluation.md#add-a-dataset)
