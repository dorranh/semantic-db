# Formula 1 execution accuracy audit

GPT Sol answered 34/66 Formula 1 questions correctly (51.5%) in both direct DataFusion runs. All 132 queries executed. DDL and Ossie missed the same 30 questions and each solved two that the other missed. With DDL, Sol passed 15/28 simple, 17/26 moderate and 2/12 challenging questions. The input was the question and schema descriptor. BIRD's per-question evidence was withheld. [Run manifest](../../runs/formula1-release-gpt-6-sol-projection/manifest.json) · [Case results and rendered descriptors](../../runs/formula1-release-gpt-6-sol-projection/cases.jsonl)

## Where the 32 direct DDL answers diverged

Each case below has one primary discrepancy. Some also differ in other ways. The classification compares generated SQL, reference SQL and observed rows. Case numbers are BIRD question IDs. [Questions and reference SQL](../../eval/datasets/bird-minidev-formula1-v1/cases.json) · [Expected rows](../../eval/datasets/bird-minidev-formula1-v1/expected)

| Primary discrepancy | Cases | Question IDs |
| --- | ---: | --- |
| Aggregation, grouping, choice of fact table, or duplicate rows | 12/32 | 850, 880, 881, 892, 897, 906, 950, 954, 955, 959, 962, 981 |
| Domain term, field meaning, or stored value interpreted differently | 10/32 | 846, 861, 862, 872, 896, 902, 930, 944, 972, 977 |
| Same underlying answer on this fixture, different output fields, units, or layout | 10/32 | 854, 868, 898, 928, 967, 988, 1001, 1002, 1011, 1014 |

- **Relational errors.** Case 850 returned 76 race occurrences for three distinct names. In 892, summing career race points produced Lewis Hamilton with 2,382. The reference selects the single largest standings total, Sebastian Vettel with 397.
- **Missing value context.** In 872, Sol compared a text field to `'0:01:33'`. The matching stored value is `'1:33.833'`, and the reference uses `LIKE '1:33%'`. Ossie describes this field as “time in qualifying 3 qualifying 3.” In 930, Sol used `MIN(rank)`. Hamilton has three results with rank zero and 37 with rank one. The reference selects the latter. In 862, the reference defines a non-finisher through a missing finish time (12 drivers), while Sol used status and excluded lapped finishers (7).
- **Reasonable alternative readings.** Four examples across the first two rows deserve human review. Case 906 asks for Hamilton’s points in his first race event. Both queries identify the Malaysian Grand Prix, then return eight event points or 14 cumulative standings points. The adjudication explicitly acknowledges that the evidence leaves the metric unspecified. Case 950 has the same event-versus-standings distinction for zero-point constructors. Case 962 asks for a “percentage of drivers.” Sol counts unique people (100%), while the reference weights race entries (64.88%). Case 972 asks who “has the fastest lap time.” Sol selects fastest-lap winners, while the original hint defines this as anyone with a recorded fastest-lap time. [Adjudications](../../eval/datasets/bird-minidev-formula1-v1/source/adjudications.json) · [Original questions and hints](../../eval/datasets/bird-minidev-formula1-v1/source/selected_original.json)
- **Result representation.** Three outputs match after dropping extra columns (854, 868, 988). Four match after joining the expected name fields (898, 1001, 1002, and all 20 names in 1011). In 928 Sol returns the requested driver reference and omits the driver’s names. In 967 it returns the same three codes and Dutch count across three rows, with race numbers added. In 1014 both circuit names and times agree after converting milliseconds, and Sol omits circuit IDs. Accepting all ten case-specific alternatives would yield 44/66 (66.7%) on this run. That sensitivity estimate includes incomplete projections under the published contract. The independent replay agreed with the strict scorer. [Scorer audit](sol-performance.md#scorer-audit)

## Extraction

Extraction with DDL passed 28/66, returned a wrong result on 21 and marked 17 unsupported. Direct DDL passed seven of those 17. The diagnostics cite percentage arithmetic (909), averaging speed stored as text (960), and combining ranked rows with a second aggregation (967). Ossie extraction passed 29/66 with 17 unsupported. These are observed abstentions. Adding an IR operation would still leave the model to choose the right measure and grain. [Per-case diagnostics](../../runs/formula1-release-gpt-6-sol-projection/cases.jsonl)

## Native PostgreSQL

Sol direct DDL scored **34/66 (51.5%)** on PostgreSQL. All 66 candidates executed. Matched by question ID, 33 passed on both engines and 31 missed on both. The dataset and descriptor hashes match, and the generation settings differ only in the requested dialect. Sol generated fresh SQL, so the comparison includes generation variability. [PostgreSQL run manifest](../../runs/formula1-postgres-gpt-6-sol/manifest.json) · [PostgreSQL case results](../../runs/formula1-postgres-gpt-6-sol/cases.jsonl)

- **Gained 898.** Both answers identify 40-year-old Kamui Kobayashi. The PostgreSQL query returned the first name and surname as two columns, matching the expected layout.
- **Lost 866.** The question gives a lap time of `0:01:27`. The DataFusion query found nine drivers using the interval from 87,000 milliseconds inclusive to 88,000 exclusive. The PostgreSQL query requested exactly 87,000 milliseconds and found none.

For the next accuracy experiment, retain the evidence-free baseline and test dataset-level metadata for result versus standings grain, missing finish times, and qualifying-time formats. Compare case IDs gained and lost. Review underspecified questions such as 906 and 967 separately before changing an oracle or relaxing a comparison rule.
