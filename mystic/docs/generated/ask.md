# mystic ask

Print one SQL query on stdout. A diagnostic goes to stderr and exits with status 1. The command reads a local descriptor and calls an OpenAI-compatible Chat Completions endpoint.

```sh
uv sync
uv run mystic ask --config formula1.toml "List the names of the circuits in Germany."
uv run mystic ask --descriptor warehouse.sql --dialect postgres "Count the orders."
uv run mystic ask --descriptor model.ossie.yaml --mode extraction "List all customers."
```

Set `OPENAI_API_KEY`, `OPENAI_MODEL` and optionally `OPENAI_BASE_URL` in the shell. In the semantic-db workspace, source the parent `.env` with export enabled. Set `OPENAI_JSON_MODE=true` when the endpoint supports JSON-object responses. The opt-in live test uses these provider settings.

```sh
set -a
. ../.env
set +a
MYSTIC_LIVE_TEST=1 uv run pytest -q tests/test_live_ask.py
```

## Configuration

Supply `--config PATH` for reusable settings. Paths in TOML resolve from its directory. Paths supplied on the command line resolve from the working directory. CLI options override the file. Top-level keys are `descriptor`, `relationships`, `clock` and `timezone`. The clock defaults to the current UTC instant. The `[generation]` table accepts the following keys. [Example](../../formula1.toml)

| Keys | Meaning |
|---|---|
| `mode`, `dialect` | Direct SQL in DataFusion, PostgreSQL, ClickHouse or DuckDB. Extraction compiles a semantic plan to DataFusion SQL. |
| `model`, `endpoint`, `key_env` | Model ID, base URL and credential variable name. |
| `input_budget`, `output_limit` | Prompt budget estimated with bundled cl100k_base BPE and Chat Completions framing, and the provider's maximum output tokens. Actual token usage comes from the provider. |
| `selector` | `full` includes the entire descriptor. `overlap` selects whole relations by question-token overlap, breaking ties by relation ID. |
| `temperature`, `timeout`, `retries` | Sampling temperature, timeout in seconds per attempt and maximum additional attempts. |
| `lint`, `json_mode` | Parse direct SQL with SQLGlot and request JSON-object responses. DataFusion uses SQLGlot's generic syntax parser. The evaluator executes queries on DataFusion itself. |

## Descriptors and joins

DDL descriptors contain `CREATE TABLE` definitions with explicit keys. Use `--relationships PATH` to add named roles. The file is YAML or JSON and may declare composite keys. For example:

```yaml
relationships:
  - name: shipping_customer
    from: orders
    to: customers
    from_columns: [shipping_customer_id]
    to_columns: [customer_id]
```

A named foreign key keeps its constraint name. Unnamed keys get `<source>_<key_columns>_to_<target>`. Reverse traversal uses `reverse_<name>`. A relation name in `joins` requests an inner join along a unique declared edge from an already bound occurrence. Use a role and alias for a left join or ambiguous path. The compiler also supports self-joins and composite keys.

Define aggregates in `metrics` and refer to them by name in `select`, `having`, `rank` or `order_by`. A metric's `where` filters its input rows. A ratio compares two metrics within the same group and accepts an optional decimal rounding precision. Use `rank` to keep tied rows at a cutoff, optionally within each partition in `per`. For a single position, set `nth` and choose `dense_rank` for the Nth distinct value or `row_number` for an individual row. Supply secondary ordering terms in `tie_break_by`. Predicates, aggregates, ranking and field ordering accept `value_as` for numeric text and minutes-and-seconds durations. A converted duration predicate takes a numeric threshold in seconds. [Worked experiment](luna-extraction.md)

Use `is_blank` to match NULL or whitespace-only text, `in` for a list of literals, and `other_field` to compare two bound fields. An explicit join's `on` list applies predicates before the outer join introduces NULL rows. A `matches` entry tests whether the tuple in `fields` occurs among the bound fields selected by its inner `query`. Matching preserves outer multiplicity. Set `exclude` for the inverse. For example, this sums orders containing at least one returned item.

```json
{
  "from": "orders",
  "matches": [{
    "fields": ["orders.id"],
    "query": {
      "from": "items",
      "select": ["items.order_id"],
      "where": [{"field": "items.returned", "op": "eq", "value": true}]
    }
  }],
  "metrics": {"amount": {"aggregate": "sum", "field": "orders.amount"}},
  "select": ["amount"]
}
```

Use `{"concat":["person.given","person.family"],"as":"full_name"}` in `select` to join text fields with a space. Supply `separator` to change the delimiter. Set `distinct` to deduplicate projected rows after ranking.

An Ossie file selects one `semantic_model` with datasets, fields, relationships and optional metrics. A dataset's exposed name identifies its SQL relation by default. Use `physical_table` to override the SQL binding. Field expressions may use ANSI SQL or the configured dialect. Named measures carry a home `dataset`, a `grain` list and an aggregate expression. Mystic also reads the SEMANTIC_DB metric extension used in the vendored Commerce descriptor. Unsafe measure fanout and undeclared relationships produce diagnostics.
