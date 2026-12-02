# Mystic benchmark comparison — gpt-6-sol and gpt-4.1-mini

Each configuration uses the same case IDs, prompt content, model settings and DataFusion scoring rules for both models. Counts include budget overflow, unsupported requests and execution failures. Each model ran once per configuration.

## Formula 1

| Configuration | Mini correct | Sol correct | Gained | Lost | Sol input tokens | Sol output tokens |
|---|---:|---:|---:|---:|---:|---:|
| direct-ddl | 19/66 | 30/66 | 13 | 2 | 124,186 | 16,769 |
| direct-ossie | 21/66 | 27/66 | 10 | 4 | 295,258 | 14,959 |
| extraction-ddl | 8/66 | 17/66 | 9 | 0 | 337,292 | 14,691 |
| extraction-ossie | 7/66 | 19/66 | 13 | 1 | 379,934 | 15,705 |

Sol run fingerprint `4f52b00a1cf787696a0099348f9995cf4de53f3b46d27757de14b29f87c8a62a`. Case-level SQL, outcomes and provider usage are in `runs/formula1-release-gpt-6-sol/cases.jsonl`.

## Commerce

| Configuration | Mini correct | Sol correct | Gained | Lost | Sol input tokens | Sol output tokens |
|---|---:|---:|---:|---:|---:|---:|
| commerce-direct-ddl | 67/100 | 77/100 | 12 | 2 | 101,426 | 21,171 |

Sol run fingerprint `a81c26c1875c884580a6d7d55a9481e8b36e42aa1aed4f0b91c80d3a9c513361`. Case-level SQL, outcomes and provider usage are in `runs/commerce-gpt-6-sol/cases.jsonl`.

## Formula 1 budget sweep

| Configuration | Mini correct | Sol correct | Gained | Lost | Sol input tokens | Sol output tokens |
|---|---:|---:|---:|---:|---:|---:|
| coverage-512 | 0/66 | 0/66 | 0 | 0 | 0 | 0 |
| coverage-32768 | 19/66 | 29/66 | 13 | 3 | 124,186 | 16,768 |
| overlap-512 | 14/66 | 20/66 | 7 | 1 | 32,993 | 17,704 |
| overlap-32768 | 18/66 | 29/66 | 14 | 3 | 103,726 | 16,856 |

Sol run fingerprint `d3adc89f1af7fd356bf0ed99a7d282679f873ceb95247ab0f87ba0a19e2d0053`. Case-level SQL, outcomes and provider usage are in `runs/formula1-budgets-gpt-6-sol/cases.jsonl`.

The Commerce score covers the 100 SQL-result cases. Its 15 companion cases are listed separately in the run summary. The full-descriptor 512-token configuration overflows before a provider call. [Experiment definitions and dataset guide](evaluation.md) · [Mini baseline](benchmarks.md)
