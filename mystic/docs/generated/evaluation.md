# Mystic evaluation

## Quick start

Run from the Mystic checkout. Start Docker for PostgreSQL. Mystic starts a disposable PostgreSQL 16 container on localhost, loads the typed CSVs and removes the container when the run ends. DataFusion runs in a local worker. Install both evaluation engines with the `all` extra, or choose `postgres` or `datafusion` for a single-engine run. The base install supports `mystic ask`.

```sh
uv sync --extra all
uv run --extra all mystic eval check eval/datasets/bird-minidev-formula1-2026
uv run --extra all mystic eval check eval/datasets/bird-minidev-formula1-2026 --engine datafusion
uv run --extra all mystic eval check eval/datasets/commerce-v1
```

The current Formula 1 suite uses all 55 PostgreSQL questions in the reviewed BIRD release. Both engines use PostgreSQL reference results and require Docker. The manifest points to typed CSVs shared with the older 66-question snapshot within Mystic. The archived suite remains available at `eval/datasets/bird-minidev-formula1-v1`.

Run `uv run --extra all python eval/build_profiles.py` to rebuild the descriptors, manifests and reviewed cases offline. The curated Ossie file includes table descriptions and field-level `ai_context.sample_values`. The matched Ossie file carries the exact field annotations from BIRD's commented DDL. [Vendored annotations and provenance](../../eval/datasets/bird-minidev-formula1-2026/source/provenance.json) · [Curated descriptions](../../eval/profiles/bird-minidev-formula1-v1/semantics.json)

For live model calls, export the OpenAI-compatible provider settings in your shell. In the semantic-db workspace, `set -a`, `. ../.env` and `set +a` load them. Run the four direct/extraction and DDL/Ossie configurations on Formula 1. Use the budget experiment to measure full-descriptor coverage and the effect of selecting smaller relation sets.

```sh
uv run --extra postgres mystic eval run eval/datasets/bird-minidev-formula1-2026 --experiment eval/bird-direct.toml
uv run --extra all mystic eval run eval/datasets/bird-minidev-formula1-2026 --experiment baseline.toml
uv run --extra all mystic eval run eval/datasets/bird-minidev-formula1-2026 --experiment eval/bird-direct-datafusion.toml
uv run --extra all mystic eval run eval/datasets/bird-minidev-formula1-2026 --experiment eval/budgets.toml
uv run --extra all mystic eval run eval/datasets/commerce-v1 --experiment eval/commerce.toml
```

For the published-model comparison, export `OPENAI_MODEL=gpt-6.1-sol` after sourcing the provider settings. The annotated DDL and matched Ossie runs use Mystic’s question-only input. The fixed-prompt run includes upstream evidence and verifies each input against its original hash.

```sh
uv run --extra postgres mystic eval run eval/datasets/bird-minidev-formula1-2026 --experiment eval/bird-annotated.toml
uv run --extra postgres mystic eval run eval/datasets/bird-minidev-formula1-2026/matched-manifest.json --experiment eval/bird-matched.toml
uv run --extra postgres python eval/run_bird_control.py --output runs/bird-fixed-sol
```

## Add a dataset

Copy the [working example](../../eval/examples/catalog/manifest.json). In `manifest.json`, set a stable ID, version, reference timestamp with UTC offset, and IANA timezone. Set `engine` to `postgres` or `datafusion` (default for new manifests). Declare typed CSV tables and their model-visible descriptors. CSV headers must match the declared column order. The default null marker is the literal `\N`. Empty strings are valid text values. Specify `null_marker` per table to change it. Optional `views` map relation names to trusted fixture SELECT statements in dependency order. All manifest file paths are relative to the manifest.

Assign a unique ID, question and optional difficulty group (`primary_group`) to each case. Provide a frozen `expected` object or a relative path to one. Use an ordered array of column definitions and an array of positional rows, including duplicates. A column can declare `tolerance` with `relative` and `absolute` values. Use `comparison.ordered`, `assert_names` and `assert_physical_types` when these properties matter to the task.

A case may supply a native reference query in `sql`. An optional manifest `reference_engine` pins gold execution to one database for every configuration. The reviewed Formula 1 cases set `comparison.bird_ex` to compare the sets of positional result rows using BIRD’s EX rule. An explicit `reference_dialect` must match the manifest engine. Set `datafusion_sql` when an additional DataFusion run requires a different reference query. With frozen rows, preflight executes the query and verifies the result. With a query alone, its executed Arrow result supplies the oracle. Keep reference SQL, adjudications and expected rows private to the evaluator. The live request contains the question, selected descriptor, target dialect, clock and generation instructions.

```sh
uv run --extra all mystic eval check eval/examples/catalog
uv run --extra all mystic eval run eval/examples/catalog --experiment eval/commerce.toml
```

## Configure an experiment

An experiment TOML contains `[[configurations]]` entries. Give each a unique `name` and a `descriptor` key from the manifest. Put shared generation settings under `[defaults]`. Direct mode defaults to the dataset engine. Extraction compiles and executes on DataFusion. Set `dialect = "datafusion"` for an explicit direct comparison. Each selected engine must pass reference validation before model calls begin. Configuration entries override the defaults. Set top-level `workers` for concurrent provider calls, `query_timeout` in seconds for SQL execution and `repetitions` for independent generations. [Baseline](../../baseline.toml) · [Budget sweep](../../eval/budgets.toml)

## Read a run

The default directory is `runs/<dataset-id>/<fingerprint>/`. Pass `--output PATH` for a specific destination. Repeating the command resumes matching completed case/configuration pairs. To repeat a completed experiment independently, choose a new output directory or raise `repetitions` and use the resulting new run.

- `manifest.json` identifies dataset contents, implementation, dependencies and effective settings.
- `cases.jsonl` records SQL, semantic plan, model-visible descriptor, selection, timing, usage and score per case. Case IDs support comparison across runs.
- `summary.json` records the actual engine versions and contains preflight results, completeness, accuracy, budget coverage, difficulty breakdowns and pairwise changes. A terminal interruption leaves completed rows available for resume.

Accuracy counts correct executions over all scheduled SQL-result cases. Budget overflow, unsupported plans and generation/execution errors count as misses. An incomplete run has no final accuracy. Commerce schedules 100 result cases and lists 15 companion cases separately. The DDL/Ossie comparison measures semantic enrichment, including documented labels and field descriptions. For budget experiments, inspect `changed_context` before attributing a score difference to selected context. Token totals include the number of cases with provider-reported usage.
