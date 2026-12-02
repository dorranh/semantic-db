---
name: run-benchmarks
description: Run or resume Mystic's Formula 1 and Commerce text-to-SQL evaluations, compare model results, and refresh the execution-accuracy table in Mystic's README from completed runs.
---

# Run Mystic benchmarks

Work from the Mystic package root containing `baseline.toml`, `pyproject.toml` and `eval/`. Match the user's scope. A table-only refresh can use saved runs offline. A full live rerun covers the three suites below. The [evaluation guide](../../../docs/generated/evaluation.md) describes the manifest, scorer and report formats.

## Run

Start Docker for native PostgreSQL runs. Use `uv sync --frozen --extra all`; single-engine runs can select the `postgres` or `datafusion` extra. Check the fixtures offline with `uv run --extra all mystic eval check eval/datasets/bird-minidev-formula1-v1` and `uv run --extra all mystic eval check eval/datasets/commerce-v1`. Expect 66 and 100 passing reference queries respectively. Commerce reports 15 additional companion cases separately.

For live evaluation, use the configured OpenAI-compatible endpoint. In the semantic-db workspace, source its configuration in the shell. A standalone checkout can use already-exported variables. Apply the requested model override **after** sourcing the file.

```sh
set -a
. ../.env
set +a
export OPENAI_MODEL=gpt-6-sol  # Example; use the requested API model ID.
run_dir="runs/$(date -u +%Y%m%dT%H%M%SZ)-${OPENAI_MODEL//\//-}"
```

```sh
uv run --extra all mystic eval run eval/datasets/bird-minidev-formula1-v1 --experiment baseline.toml --output "$run_dir/formula1"
uv run --extra all mystic eval run eval/datasets/commerce-v1 --experiment eval/commerce.toml --output "$run_dir/commerce"
uv run --extra all mystic eval run eval/datasets/bird-minidev-formula1-v1 --experiment eval/budgets.toml --output "$run_dir/budgets"
```

Formula 1 direct defaults to PostgreSQL and extraction uses DataFusion. For a native direct-only run use `eval/bird-direct.toml`. Commerce and the budget sweep use DataFusion. Check an alternate engine with `mystic eval check DATASET --engine datafusion`.

Use the same output directory to resume an interrupted configuration with matching inputs. Use a fresh directory for an independent repetition or a changed configuration. Monitor `cases.jsonl` and check `summary.json` for completion and reference passes. If early results show a persistent provider or configuration error, diagnose it before spending the remainder of the run. Keep zero-coverage results in the budget report. At 512 tokens, the full Formula 1 descriptor normally overflows before a model call.

## Refresh the README

Use the latest intended **release matrix** for each model and dataset. Formula 1 contributes direct and extraction rows for both DDL and Ossie. A native direct-only Formula 1 run contributes two rows. Historical DataFusion direct rows can be displayed alongside them. Commerce contributes direct/DDL. Report the budget sweep separately. Select run directories explicitly so an older run, a partial run or the full-descriptor control in the sweep cannot silently replace a release score.

Render rows from one or more completed release directories. The helper reads saved manifests and summaries and prints Markdown to stdout.

```sh
uv run --extra all python .agents/skills/run-benchmarks/scripts/table.py "$run_dir/formula1" "$run_dir/commerce"
```

When asked to update the table, merge those rows into the `## Benchmarks` section of Mystic's `README.md`. Replace rows by (model, dataset, engine, mode, descriptor), retain other models, and sort the whole table by accuracy descending. Display one decimal place. Scores use correct results divided by all scheduled SQL-result cases, including failed or unsupported generations. Select the latest run even when an older run scored higher.

Check the adjacent provenance note and links, especially when the prompt, compiler or dataset version changed between models. Verify row counts, descending order, and the README diff. For a model comparison, also check the paired case IDs and prompt hashes before describing inputs as identical. Report any differences.
