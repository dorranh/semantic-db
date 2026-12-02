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

Execution accuracy is the percentage of questions whose generated SQL returned the expected result on DataFusion. The latest full-descriptor runs cover 66 Formula 1 questions and 100 Commerce questions.

| Model          | Dataset                 | Mode       | Descriptor | Execution accuracy |
| -------------- | ----------------------- | ---------- | ---------- | -----------------: |
| `gpt-6-sol`    | Commerce                | Direct     | DDL        |              83.0% |
| `gpt-4.1-mini` | Commerce                | Direct     | DDL        |              67.0% |
| `gpt-6-sol`    | BIRD Mini-Dev Formula 1 | Direct     | DDL        |              51.5% |
| `gpt-6-sol`    | BIRD Mini-Dev Formula 1 | Direct     | Ossie      |              51.5% |
| `gpt-6-sol`    | BIRD Mini-Dev Formula 1 | Extraction | Ossie      |              43.9% |
| `gpt-6-sol`    | BIRD Mini-Dev Formula 1 | Extraction | DDL        |              42.4% |
| `gpt-4.1-mini` | BIRD Mini-Dev Formula 1 | Direct     | Ossie      |              31.8% |
| `gpt-4.1-mini` | BIRD Mini-Dev Formula 1 | Direct     | DDL        |              28.8% |
| `gpt-4.1-mini` | BIRD Mini-Dev Formula 1 | Extraction | DDL        |              12.1% |
| `gpt-4.1-mini` | BIRD Mini-Dev Formula 1 | Extraction | Ossie      |              10.6% |

GPT Sol used the revised prompt and extraction compiler. GPT-4.1 Mini used the earlier baseline. [Sol results](docs/generated/sol-performance.md) · [Mini results](docs/generated/benchmarks.md)

[How to add an evaluation dataset](docs/generated/evaluation.md#add-a-dataset)
