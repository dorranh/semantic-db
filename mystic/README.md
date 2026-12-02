# Mystic

<img src="./docs/mystic-logo.png" alt="Mystic logo" width="96">

An agentic harness for generating SQL from natural language queries.

## Overview

LLMs are quite capable at generating SQL queries - you can point them at most databases and get a
reasonable-looking answer.

But how do you know whether that answer is accurate? How much can you trust it, and how often can you expect it to be wrong?

Will switching from Sol to Opus change the answer you get? How about changing your context length?

Mystic provides a harness that addresses the above, allowing you to confidently build text to SQL features and understand their limits.

## Installation

This is a Python package. Install with your package manager of choice, e.g with `uv`:

```bash
uv add "git+https://github.com/dorranh/semantic-db.git#subdirectory=mystic"
```

## Usage

### Generate queries

To generate queries, use the `ask` CLI command

```bash

uv run mystic ask "Which driver won the most races in 2016?" --config formula1.toml

```

There are several configurations to use when generating queries.

`--mode direct` asks the model for SQL in the selected `--dialect`. `--mode extraction` asks for a structured plan that Mystic compiles to DataFusion SQL. Set `--model`, `--input-budget`, and `--output-limit` to control the model and token limits.

### Evaluating performance

Use `mystic eval run` to score generated SQL against a reference dataset.

Evaluating the accuaracy of your dataset is an extremely important step if your application depends on correctness. For example, even models like Sol can have limited accuracy when the DDL or semantic definitions are inadequately annotated.

Save the following as `experiment.toml`. For a multi-configuration example, see [baseline.toml](baseline.toml).

```toml
[defaults]
input_budget = 32768  # Input tokens available to each configuration

[[configurations]]
name = "direct-ddl"
mode = "direct"     # Generate SQL directly
descriptor = "ddl"  # Show the model the table definitions
```

With Docker running and your model credentials exported, evaluate the Formula 1 dataset on PostgreSQL.

```bash
uv run --extra postgres mystic eval run eval/datasets/bird-minidev-formula1-2026 --experiment experiment.toml
```

## Supported Dialects

### Direct SQL generation

PostgreSQL (`postgres` or `postgresql`), ClickHouse (`clickhouse`), DuckDB (`duckdb`), and DataFusion (`datafusion`).

### Structured extraction

Currently this only supports generating DataFusion SQL, though other dialects are on the roadmap.

## Benchmarks

| Model          | Dataset                        | Engine     | Mode       | Descriptor    | Execution accuracy |
| -------------- | ------------------------------ | ---------- | ---------- | ------------- | -----------------: |
| `gpt-6.1-sol`  | BIRD Mini-Dev Formula 1 (2026) | PostgreSQL | Direct     | Annotated DDL |              83.6% |
| `gpt-6.1-sol`  | BIRD Mini-Dev Formula 1 (2026) | PostgreSQL | Direct     | DDL           |              83.6% |
| `gpt-6.1-sol`  | BIRD Mini-Dev Formula 1 (2026) | PostgreSQL | Direct     | Matched Ossie |              83.6% |
| `gpt-6.1-sol`  | BIRD Mini-Dev Formula 1 (2026) | PostgreSQL | Direct     | Ossie         |              83.6% |
| `gpt-6-sol`    | Commerce                       | DataFusion | Direct     | DDL           |              83.0% |
| `gpt-6.1-sol`  | BIRD Mini-Dev Formula 1 (2026) | DataFusion | Direct     | DDL           |              72.7% |
| `gpt-6.1-sol`  | BIRD Mini-Dev Formula 1 (2026) | DataFusion | Direct     | Ossie         |              70.9% |
| `gpt-4.1-mini` | Commerce                       | DataFusion | Direct     | DDL           |              67.0% |
| `gpt-6.1-sol`  | BIRD Mini-Dev Formula 1 (2026) | DataFusion | Extraction | Ossie         |              12.7% |
| `gpt-6.1-sol`  | BIRD Mini-Dev Formula 1 (2026) | DataFusion | Extraction | DDL           |               9.1% |
