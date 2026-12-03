# Luna structured extraction on BIRD Formula 1

## Follow-up experiment

We reused the 55 reviewed questions after inspecting the first experiment's failures. The first candidate added typed duration predicates, blank and list predicates, combined text outputs and ordinal ranking. It scored 36/55 alongside 36/55 for fresh direct SQL. It recovered eight of the previous 25 misses and lost two previous successes.

The next candidate added comparisons between bound fields, predicates inside joins, key membership in a nested plan, and deduplication after ranking. We froze it before running two repetitions per mode. All questions used the same curated descriptor, DataFusion 55.0.0 and the same 55 verified PostgreSQL 16.15 references. Both modes used `gpt-6-luna` with a 2,048-token output limit and one allowed retry. The experiment includes every scheduled question, including unsupported plans and generations that hit the token limit.

### Paired results

| Repetition | Extraction | Direct SQL | Extraction alone correct | Direct alone correct |
|---|---:|---:|---:|---:|
| 1 | 42/55 | 39/55 | 9 | 6 |
| 2 | 41/55 | 40/55 | 8 | 7 |

Extraction scored 83/110 (75.5%) across repeated answers, and direct SQL scored 79/110 (71.8%). The net gain was four correct answers, or 3.6 percentage points. Both repetitions used the same 55 previously inspected questions. All per-question prompt hashes matched across repetitions within each mode, and the direct prompts also matched the previous experiment. The direct and extraction modes use different prompts and renderings of the same descriptor.

Relative to the prior extractor's 30/55, the new extractor recovered 13 misses in each repetition and lost one and two prior successes respectively. Twelve recoveries appeared in both repetitions. Six questions (240, 241, 244, 250, 264 and 294) were correct only with extraction in both repetitions. Four (259, 272, 276 and 279) were correct only with direct SQL in both.

Across cases reporting usage, extraction averaged 6,919 input and 587 output tokens per scheduled answer (107 reporting). Direct averaged 6,568 input and 738 output tokens (109 reporting). Three extraction generations and one direct generation exhausted the output cap and supplied no usage totals.

### Which plans improved

- Question 244 uses a second occurrence of the results table to identify each race's winner. A filtered count compares lap counts across the two occurrences while the denominator counts all eligible entries.
- Question 261 uses `dense_rank` to return everyone tied at the second-smallest distinct qualifying time. Question 262 compares converted durations to a threshold in seconds, excluding empty times.
- Question 265 uses a grouped subquery to identify shared forenames. The outer query counts qualifying records once each and applies the time threshold. Both repetitions answered questions 244, 261, 262 and 265 correctly.
- Question 263 regressed in both repetitions. Luna ranked pit stops by milliseconds and also projected milliseconds. The reference returns the recorded duration string. Questions 266 and 276 still lost groups with zero qualifying facts. For example, the pit-stop count omitted the nine qualifying seasons from 2002 through 2010 with no recorded stops. In question 272 the requested career total needs a final snapshot per season before summing across seasons.

For an exact rerun, use the paired configuration with top-level `repetitions = 2`. The complete per-case SQL, plans, prompt hashes and verdicts are in the local run directories `runs/luna-round2/paired-1` and `runs/luna-round2/confirmation`. [Paired configuration](../../eval/luna-extraction.toml)

## First experiment

GPT-6 Luna improved from 6 to 30 correct answers on the 55-question reviewed Formula 1 split. Direct SQL answered 35 correctly. We used questions 240–259 to diagnose the extractor and reserved 260–294 for evaluation. The reserved questions come from the same database and include related qualifying-time questions.

| Luna mode | Development (20) | Reserved (35) | All (55) | BIRD EX |
|---|---:|---:|---:|---:|
| Original extraction | 1 | 5 | 6 | 10.9% |
| Extraction with analytical operations and explicit join sources | 2 | 0 | 2 | 3.6% |
| Final extraction | 12 | 18 | 30 | 54.5% |
| Direct SQL | 11 | 24 | 35 | 63.6% |

### What changed

Luna returned `unsupported` for 17 of the 20 original development cases. In questions 240, 241 and 246 it identified arithmetic across aggregates as a missing operation. In 253–255 and 257 it identified the need to retain all drivers tied at the fastest or slowest qualifying time.

The compiler now handles filtered and distinct aggregates, ratios of named metrics, filtering and ordering by group metrics, and ranking with ties. Ranking can operate per group and compare recorded durations numerically while returning their original text. The extraction prompt illustrates how to specify a percentage and renders each relationship under its source relation.

In the intermediate run, 12 of the 20 development plans failed compilation. Luna repeatedly used the destination table where the plan required the source occurrence. The final extractor lets Luna name the destination for an inner join. The compiler resolves it only when exactly one declared edge reaches that table from a bound occurrence. Role names, explicit sources and aliases still resolve ambiguous or repeated joins.

Compared with original extraction, the final run gained 25 questions and lost one. Of the 25 gains, 14 plans used ranking, five used ratios and 22 used at least one destination-only join. These counts describe overlapping features used in successful plans. The experiment changed both the prompt and compiler. Compared with direct SQL, final extraction answered nine questions that direct missed, and direct answered 14 that extraction missed.

### Remaining errors

The final extractor produced 38 executable queries in 55 single-attempt requests. Eight returned the wrong rows. Luna marked the other 17 questions unsupported. These examples distinguish missing operations from choices made in a valid plan.

| Cases | Observation |
|---|---|
| 262 | The one regression. Both plans compared Q2 times as text. The original excluded empty strings explicitly. The final comparison included them. Numeric duration conversion is available in ranking and aggregation, while predicates still compare the original field. |
| 258 | The final plan applied the requested group threshold but counted race entries. The reference counts distinct drivers sharing a forename. |
| 261, 281 | Luna could rank drivers by qualifying time. Both questions ask for second place, and one supplies a tie-breaker. The plan exposes only a top-rank cutoff. |
| 266, 276 | Luna identified that joining the matching rows could multiply the facts being summed or counted. Both need a way to test whether a related row exists. |
| 272 | The question needs the latest snapshot per constructor per season before summing across seasons. Aggregation currently precedes ranking. |

### Token use

| Mode | Mean reported input per question | Mean reported output per question | Questions reporting |
|---|---:|---:|---:|
| Original extraction | 7,334 | 514 | 55 |
| Final extraction | 6,469 | 550 | 55 |
| Direct SQL | 6,567 | 702 | 54 |

Means include reported usage across retries. Direct exhausted the 2,048-token output limit on question 267, which counts as an incorrect answer. That case has no reported token usage. Token counts do not establish a billed cost.

### Reproduction

Each arm ran once with `gpt-6-luna`, the full curated Ossie descriptor, JSON mode, four workers, a 32,768-token input budget and a 2,048-token output cap. All 55 case IDs and descriptor file hashes matched. The model-visible prompt hashes differed on all 55 questions between the original and final extractors and between final extraction and direct SQL. Each arm executed candidates on DataFusion 55.0.0 and scored them against all 55 verified PostgreSQL 16.15 reference results. The control used Mystic's standard direct generator. [Scoring protocol](formula1-bird-2026.md)

With Docker running and the workspace provider environment exported, run the paired configuration from the package root. To reproduce the original baseline, use the same TOML with Mystic at revision `68f6f9494709`. [Experiment configuration](../../eval/luna-extraction.toml)

```sh
uv run --extra all mystic eval run eval/datasets/bird-minidev-formula1-2026 \
  --experiment eval/luna-extraction.toml --output runs/luna-paired-repeat
```

Local manifests, candidate plans, SQL and per-case verdicts are in `runs/luna-extraction/{before,after,final}`. The `after` directory contains the intermediate run. The `before` directory includes the direct control.
