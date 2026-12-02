# GPT Sol prompt and compiler comparison

On the development cases, `gpt-6-sol` often returned extra columns used for ordering or ranking. The updated prompt specifies the requested projection, row grain and units. Extraction can now sort by a bound field without projecting it. Aggregated queries can sort by unprojected grouping keys.

Both runs use the same fixtures, reference answers, scorer, model, provider settings, budget, retries and cases. The prompt and extraction compiler changed together. One generation run per configuration means individual gains and losses include model variation.

We reserved cases before inspecting individual failures for this pass. A case was reserved when the first byte of SHA-256 of its UTF-8 ID was divisible by three. The reserved split contains 22 of 66 Formula 1 cases and 32 of 100 Commerce cases. These cases were previously benchmarked and were excluded from tuning decisions in this pass.

## Formula 1

| Configuration | All cases, before → after | Reserved cases, before → after | Gained | Lost |
|---|---:|---:|---:|---:|
| direct-ddl | 30 → 34 / 66 | 10 → 11 / 22 | 6 | 2 |
| direct-ossie | 27 → 34 / 66 | 7 → 10 / 22 | 8 | 1 |
| extraction-ddl | 17 → 28 / 66 | 3 → 8 / 22 | 11 | 0 |
| extraction-ossie | 19 → 29 / 66 | 5 → 8 / 22 | 10 | 0 |

The comparison uses the baseline in `runs/formula1-release-gpt-6-sol` and the updated run in `runs/formula1-release-gpt-6-sol-projection`. Updated run fingerprint `bc2a5bf18052e477f7891931defb120072f4b19801033caed7ceb45e1f1c510a`.

## Commerce

| Configuration | All cases, before → after | Reserved cases, before → after | Gained | Lost |
|---|---:|---:|---:|---:|
| commerce-direct-ddl | 77 → 83 / 100 | 24 → 25 / 32 | 7 | 1 |

The comparison uses the baseline in `runs/commerce-gpt-6-sol` and the updated run in `runs/commerce-gpt-6-sol-projection`. Updated run fingerprint `5b5443b6ba06782e54c2112ee6d53cb210d091f1577e3628f7813cb7a0c36bb9`.

## Formula 1 direct-mode budget sweep

| Configuration | All cases, before → after | Reserved cases, before → after | Gained | Lost |
|---|---:|---:|---:|---:|
| coverage-512 | 0 → 0 / 66 | 0 → 0 / 22 | 0 | 0 |
| coverage-32768 | 29 → 34 / 66 | 8 → 10 / 22 | 7 | 2 |
| overlap-512 | 20 → 18 / 66 | 5 → 4 / 22 | 3 | 5 |
| overlap-32768 | 29 → 33 / 66 | 10 → 10 / 22 | 5 | 1 |

The comparison uses the baseline in `runs/formula1-budgets-gpt-6-sol` and the updated run in `runs/formula1-budgets-gpt-6-sol-projection`. Updated run fingerprint `abcebc9baec423898aa4397a821c234e42dde1b27dd87c38702a5890031a1ae1`.

At 512 tokens the longer instructions left room for a mean of 4.64 relations per question, down from 5.05. The two lost correct answers are a measured tradeoff in this run.

## Scorer audit

We executed archived candidate SQL and adjudicated reference SQL through the same DataFusion fixture engine. A separate positional matcher compared the two outputs under the declared name and type checks, tolerances, ordering and duplicate multiplicity. We checked those verdicts against the saved scores. Agreement measures fidelity to the frozen result contract. Some questions admit other reasonable answers.

The baseline produced SQL in 521 of 628 scheduled records spanning all 166 scored questions. All 248 passes, 270 result mismatches and three execution errors agreed on replay. Of the 270 mismatches, 56 matched after dropping extra columns, two after reordering columns, and four from the same question after converting between text and numeric scalar values. Those transformations were diagnostic only.

The same independent check agreed on all 528 updated outputs containing SQL. Matches requiring only removal of extra columns fell from 56 to 23 across the scheduled runs. The audit records are stored locally in `runs/sol-scorer-audit.json` and `runs/sol-scorer-audit-projection.json`.

Formula 1 case 931 illustrates an answer a person could reasonably accept. The query returned the numeric speed 202.484. The frozen answer stores the same speed as text. Case 895 returned the mean lap time in explicitly labeled seconds, while the reference uses milliseconds. Treating arbitrary strings as numbers or ignoring units would alter the scoring contract for unrelated cases.

The full 512-token descriptor exceeded budget in both runs. The Commerce score covers 100 SQL-result cases with 15 companion cases accounted for separately. [Original Sol results](benchmarks-gpt-6-sol.md) · [Dataset and experiment contract](evaluation.md)
