# Formula 1 Ossie enrichment

Sol answered one or two fewer questions per configuration after enriching the descriptor. Each run covered the same 66 questions as its baseline in the README at commit `7f4bbaa`. These are single runs with fresh generations. Differences of this size do not establish a regression.

| Engine | Mode | Committed | Enriched | Gained case IDs | Lost case IDs |
|---|---|---:|---:|---|---|
| PostgreSQL | Direct | 34/66 (51.5%) | 32/66 (48.5%) | 894, 897, 944 | 898, 931, 940, 964, 981 |
| DataFusion | Direct | 34/66 (51.5%) | 33/66 (50.0%) | 897, 930 | 940, 944, 981 |
| DataFusion | Extraction | 29/66 (43.9%) | 27/66 (40.9%) | 981 | 862, 869, 897 |

The profile describes the row grain of 13 tables and the meaning, units or stored formats of 54 fields. The machine-readable changes to the Ossie descriptor are confined to descriptions. The generator builds these from dataset-level notes maintained alongside the profile. [Curated metadata](../../eval/profiles/bird-minidev-formula1-v1/semantics.json) · [Provenance](../../eval/profiles/bird-minidev-formula1-v1/provenance.json)

## Paired outcomes

- **Maximum points (897).** Both direct runs switched from the maximum points on a single race result to the maximum cumulative driver standings score. Both then matched the expected result.
- **Finishing drivers (940).** Both direct runs previously counted 14 drivers with the status `Finished`. Both enriched runs also counted drivers classified a lap or more behind and returned 17. The reference expects 14.
- **Fastest lap speed (931).** The enriched PostgreSQL query returned the correct magnitude as a decimal. The expected scalar is text. This accounts for one of the five lost PostgreSQL cases.
- **Extraction coverage.** The enriched run returned 19 unsupported plans, up from 17. The number of executed plans with a wrong result stayed at 20.

## Run conditions

The three configurations matched their archived settings, including `gpt-6-sol`, full descriptor selection, 32,768 input tokens, 2,048 output tokens and the request clock. The median provider-reported input increased by 834 tokens in each configuration. Both engines passed all 66 reference checks. The scorer, generation instructions, questions and fixture rows were unchanged.

Local run artifacts include model inputs, generated SQL, plans and case verdicts. [PostgreSQL baseline](../../runs/formula1-postgres-gpt-6-sol/summary.json) · [PostgreSQL rerun](../../runs/formula1-ossie-enrichment-sol/postgres/summary.json) · [DataFusion baseline](../../runs/formula1-release-gpt-6-sol-projection/summary.json) · [DataFusion rerun](../../runs/formula1-ossie-enrichment-sol/datafusion/summary.json)
