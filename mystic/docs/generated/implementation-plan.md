# Mystic v1 implementation plan

Deliver a standalone Python CLI that turns a question and a database descriptor into SQL a user can paste into a REPL. Measure correctness by executing the generated SQL against versioned fixtures. Use the complete BIRD Mini-Dev Formula 1 variant from the first milestone.

## Milestone plan

| Milestone | Deliverable | Exit criterion |
|---|---|---|
| 1. Trust the evaluator | Offline dataset loading, fixture execution and result comparison | All 13 Formula 1 tables match their declared counts. All 66 reference queries execute through Mystic on DataFusion and match the frozen results. Targeted tests detect wrong values, multiplicities and ordering. |
| 2. Ship the direct path | A Typer CLI exposes `mystic ask` and `mystic eval run` over one generator | Paste SQL from `ask` into a DataFusion session loaded with the same tables. Complete a 66-case direct/DDL run with one recorded outcome per question. |
| 3. Compare descriptors | Raw DDL and Ossie enriched with approved column metadata | Verify field provenance and physical bindings, test captured requests for evidence leakage, and report the paired effect of semantic enrichment by case ID. |
| 4. Ship extraction with joins | Typed semantic IR, catalog resolution and deterministic DataFusion SQL generation | Execute representative join and aggregation plans. Run extraction on all 66 cases with each descriptor, counting unsupported requests. |
| 5. Make the benchmark reusable | Experiment matrices, comparable reports and dataset authoring instructions | Score the 100 Commerce result cases from a manifest and account for all 15 companions separately. Report Formula 1 budget coverage and measure execution accuracy under deterministic context selection. |

## CLI and generation boundary

Implement the `mystic` console entry point with Typer. Register `ask` on the root app and `check` and `run` on an `eval` command group. Keep argument parsing and exit codes in the CLI. Exercise these entry points with Typer's `CliRunner`.

Run the proposed commands from the Mystic package directory.

```sh
uv run mystic ask --config formula1.toml "Which drivers won more than one race?"
uv run mystic eval check eval/datasets/bird-minidev-formula1-v1
uv run mystic eval run eval/datasets/bird-minidev-formula1-v1 --experiment baseline.toml
```

`ask` emits a single SQL query on stdout. Diagnostics go to stderr. Generation or requested validation failures exit nonzero. Generation requires a descriptor and model configuration and works without target database credentials. An experiment selects generation configurations and calls the same Python entry point as `ask`.

| Boundary | Owns |
|---|---|
| Catalog | Descriptor loading, logical names, queryable relation bindings, field types, keys, relationships and measures. |
| Generation | Question, catalog or raw descriptor, target dialect, request clock and model settings. Returns SQL or a typed diagnostic, plus run metadata and any extracted plan. |
| Compiler | Semantic plan validation, identifier resolution, grain checks and SQL emission. Callable with a hand-authored plan. |
| Evaluation | Dataset discovery, fixture registration, execution, comparison and reporting. Owns all reference answers. |

Keep these boundaries inside `src/mystic`. Vendor benchmark snapshots under `eval/datasets/`. Use an explicit dataset path and resolve fixture paths from its manifest so a standalone Mystic checkout can run the same commands.

The initial snapshots come from `tests/datasets` in semantic-db revision `2f5e384afbb45229022a4d13d5679ec862917c31`. Formula 1 is the first execution benchmark. Commerce provides a second dataset with different result contracts. Preserve the source files, versions, licenses, notices and provenance when refreshing either snapshot. [Formula 1 manifest](../../eval/datasets/bird-minidev-formula1-v1/manifest.json) · [Commerce manifest](../../eval/datasets/commerce-v1/manifest.json)

## 1. Establish execution and scoring

1. Read the Formula 1 manifest, effective questions in `cases.json`, typed schemas, comparison rules, expected files and CSV fixtures. Preserve the variant ID, version, clock and timezone. This variant has 28 simple, 26 moderate and 12 challenging cases over 493,257 rows.
2. Register all CSVs locally in DataFusion under their queryable table names. Use declared physical types and the dataset's null marker. Verify each table count and representative typed values. Use the fixed request time for relative dates in generation and execution. Test a clock-sensitive query against the frozen time.
3. Implement a typed result comparator. Read Arrow columns by position throughout result materialization and comparison. Case 901 returns two distinct values under the same label, `name`. Test that both survive and that swapping them fails. Check column count and apply name and physical-type checks when requested. Decode expected values using column metadata. Match unordered rows one-to-one, preserving duplicates and respecting per-column numeric tolerances. Preserve sequence for the two ordered Formula 1 cases.
4. Make `eval check` execute the reference SQL for every Formula 1 case through the same fixture loader, DataFusion session configuration, result reader and comparator used for candidate SQL. Reuse adjudicated SQL where it runs as written. Keep any necessary DataFusion adaptations in a Mystic-owned file keyed by case ID with the reason for each change. Compare all outputs with the vendored expected rows. Require 66 passes before publishing a model score. Report a missing reference, execution error or mismatch as a benchmark error with its case ID. Use recorded reference outputs for isolated comparator tests and deliberately wrong queries for negative end-to-end tests.
5. Give the generator a request containing the effective question and descriptor. Keep per-question BIRD evidence, gold SQL, expected rows, adjudications and scorer diagnostics on the evaluator side. Verify this boundary by inspecting captured model requests.

## 2. Deliver direct generation

Use Pydantic AI at the OpenAI-compatible provider boundary. Configuration selects endpoint, model ID, credential environment variable, temperature, input budget, output limit, timeout and retry limit. Resolve CLI overrides over the named configuration. Record effective settings, attempt count, latency and provider-reported token usage. Represent unavailable measurements explicitly.

Read provider credentials from the process environment. For live evaluations and end-to-end tests in this workspace, source the parent `.env` in the shell.

```sh
set -a
. ../.env
set +a
uv run mystic eval run eval/datasets/bird-minidev-formula1-v1 --experiment baseline.toml
```

Direct mode supplies the descriptor, question, request clock and target dialect. Accept a single query, including a query beginning with a CTE. Optional local linting should name the dialect and validator used. Target PostgreSQL, ClickHouse, DuckDB and DataFusion for direct generation. Test the prompt and output contract for each. Publish execution accuracy for dialects exercised on their corresponding engines. DataFusion is the v1 benchmark engine.

Use the complete descriptor for the first baseline. Define the input budget over the assembled model input, including instructions and structured-output overhead where applicable. Record the counting method and keep the output limit separate. For a budget sweep with this policy, report coverage as the fraction of scheduled requests that fit. Count overflow before calling the provider.

## 3. Build comparable catalogs

Build both Formula 1 descriptors from the same physical names, types, nullability, primary keys and declared foreign keys. Use `schemas.json` for the typed fixture schema and the vendored SQLite catalog for foreign keys. For benchmark Ossie, match source CSV rows by trimmed, case-normalized `original_column_name`. Import only `column_name` as a display label and `column_description` as prose. The benchmark projection excludes `value_description`, the supplied Ossie instructions and per-question evidence. Record the source path and field for imported metadata, the transformation version and the final descriptor hash.

Test the rendered descriptor and captured model requests with the five-slowest-drivers hint from `qualifying.csv` and the finisher rule from `results.csv` as negative examples. Label the paired DDL/Ossie result as the effect of semantic enrichment. A representation-only experiment would require identical information in both descriptors. Ordinary user-authored Ossie descriptors can supply glossaries, deprecations, metrics and business rules.

Resolve every logical relation and field to the identifier or approved expression visible in the target SQL session. For example, `circuits` is the queryable relation even when `csv.circuits` is its source binding. Preserve raw DDL text for the direct baseline. Extraction needs a typed catalog for both formats.

## 4. Implement the semantic IR

Version a small Pydantic query model with a root relation, named joins, projections, comparisons against typed literals, conjunctive filters, grouping, measures, ordering and a limit. Start with row count and field aggregates such as sum, minimum and maximum. Support named catalog measures with a declared home relation and grain. Expand the grammar when benchmark failures identify a recurring need.

Example plan for order IDs and shipping customer names, retaining orders whose shipping customer is missing:

```json
{
  "from": "orders",
  "joins": [
    {"from": "orders", "relationship": "shipping_customer", "as": "recipient", "kind": "left"}
  ],
  "select": ["orders.order_id", "recipient.name"]
}
```

- **Relationships.** A catalog edge has a stable name, source, target, key pairs and cardinality when known. Import declared foreign keys with explicit names for both traversal directions. Preserve Ossie role names. Permit users to declare missing relationships alongside DDL. An undeclared path yields an unsupported-path diagnostic.
- **Joins.** Each step starts at an existing occurrence, traverses one edge, introduces a unique alias and chooses `inner` or `left`. Multiple steps cover multi-hop paths, self-joins and repeated roles. Compile every pair of a composite key into the join condition. Apply ordinary filters after joins.
- **Validation.** Resolve fields against occurrences, check literal and aggregate types, validate grouping and track cardinality relative to each measure's grain. Reject a named measure if a traversal could multiply its contribution and the compiler cannot establish a safe aggregation. Preserve legitimate repeated rows in detail queries.
- **Lowering.** Compile validated plans to DataFusion SQL and quote identifiers and literals centrally. Evaluate SQLGlot on representative quoting, join and expression cases during implementation. Adopt it internally where it simplifies rendering or parsing. The serialized semantic plan belongs to Mystic.
- **Failure behavior.** Allow the extraction model to return an unsupported outcome. Keep unsupported requests, invalid model output and compiler failures distinct. Save the plan for diagnosis and score the resulting query by execution.

Test joins with populated fixtures that distinguish billing from shipping, inner from left, and a correct composite key from a partial one. Include a reversed traversal, a self-join and a measure that would double-count after a one-to-many join. Use a deterministic model double for request and retry tests.

## 5. Run experiments and onboard datasets

Use a versioned manifest for new datasets. It identifies the dataset and version, engine, clock and timezone, descriptor paths, typed fixture tables and case file. Each scored SQL case supplies a stable ID, question, expected rows or a reference query with a declared dialect, and comparison rules. Resolve paths relative to the manifest. A loader translates the vendored directories into this internal contract. Document a minimal complete example and verify it from a fresh checkout with `uv`.

For the Commerce portability test, select cases by the declared expected outcome before generation. Score all 100 cases with outcome `result`, including any that fail generation or execution. List the 15 unscored companion IDs in the report, grouped by expected outcome (five `needs_clarification`, four `rejected`, three `unsupported` and three `execution_error`). Verify the manifest accounts for all 115 exactly once. An unsupported model response on a scheduled result case counts as a miss.

Run `eval check` before model calls. Record dataset or fixture failures as benchmark errors. Execute candidate queries in a read-only fixture environment with a per-case timeout. Emit a run manifest and per-case JSONL containing status, SQL, extracted IR when present, timings, usage, and a bounded result difference. Fingerprint dataset contents, descriptor, prompt, settings and compiler version. Preserve completed outcomes on interruption and resume only matching runs.

Report execution accuracy as correct cases divided by all scheduled cases for a completed configuration. Show counts for wrong results, unsupported requests, budget overflow, generation errors, validation errors and execution errors. Mark interrupted runs and runs with benchmark errors incomplete. Pair configurations by case ID. Report difficulty breakdowns and record model, mode, descriptor, input budget, output limit and repetition for each comparison.

Use the four mode/descriptor combinations on Formula 1 as the release comparison. For an accuracy-versus-context experiment, hold the model, mode, descriptor, output limit and selection policy fixed across input budgets. Start with a deterministic policy that ranks whole relations by question-token overlap with their catalog names and fields, breaking ties by qualified relation name. Add relations in rank order while they fit, rendering only relationships whose endpoints are present. Use the same selected catalog for the extraction prompt and compiler. Selection may consult the question and descriptor only.

Record the selector version, ordered relation IDs, exact rendered descriptor and assembled input token count per case. Verify that repeating a selection yields identical input and that the tested budgets actually vary the supplied context. For each budget, report coverage, execution accuracy across all 66 cases, and actual input/output usage for model calls. Keep the full-descriptor coverage sweep labeled separately. Set a product accuracy threshold after measuring the baseline.

## Verification

Use Python 3.12+, uv, Ruff, Pyright and pytest. Use Hypothesis where generated examples improve coverage of join resolution, row multiplicity or typed comparison. Keep live model benchmarks explicitly invocable and exercise the CLI, compiler and scorer offline in routine tests.

For the opt-in live end-to-end test, invoke `ask` through the CLI with the configured provider, capture stdout, and execute that SQL against a vendored fixture. Use the same explicit provider configuration for a live `eval run`. Offline dataset checks and unit tests run from a standalone checkout without credentials.

Formula 1 ships with its selection criteria, reference results and original column descriptions. [Selection](../../eval/datasets/bird-minidev-formula1-v1/source/selection.json) · [Oracle review](../../eval/datasets/bird-minidev-formula1-v1/source/oracle-review.json) · [Source descriptions](../../eval/datasets/bird-minidev-formula1-v1/source/database_description)
