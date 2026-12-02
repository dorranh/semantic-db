# Mystic v1 execution benchmarks

One live run per configuration using OpenAI `gpt-4.1-mini`, JSON mode, provider-default temperature and a 2,048-token output limit. DataFusion 55 executed candidate SQL against the vendored fixtures. Each case used the effective question, descriptor and dataset clock. The Formula 1 benchmark excludes BIRD question evidence.

## Formula 1

Version 1.0.3. All 66 reference queries matched the frozen answers across 13 fixture tables. The input budget was 32,768 estimated tokens. Accuracy includes every scheduled case. Token totals include retries.

| Mode | Descriptor | Correct / 66 | Accuracy | Unsupported | Input tokens | Output tokens |
|---|---|---:|---:|---:|---:|---:|
| direct | DDL | 19 | 28.8% | 0 | 124,252 | 5,168 |
| direct | Ossie | 21 | 31.8% | 0 | 299,797 | 5,359 |
| extraction | DDL | 8 | 12.1% | 9 | 404,864 | 9,041 |
| extraction | Ossie | 7 | 10.6% | 9 | 447,684 | 9,266 |

Both direct configurations returned wrong rows on 42 questions. In extraction with DDL, 13 plans failed compilation, nine were unsupported and two failed validation. Observed failures included selecting a relationship in the wrong direction, sorting by an unprojected field and emitting a `HAVING` clause outside the v1 grammar.

### Paired descriptor changes

Each ID below is a Formula 1 case whose correctness changed when switching from DDL to enriched Ossie in this run. On a separate direct/DDL run with identical prompts, four of the 66 cases changed correctness. Small differences in the totals warrant repeated runs.

| Mode | Became correct | Became incorrect |
|---|---|---|
| direct | 857, 915, 931, 963, 964, 989 | 1003, 862, 978, 981 |
| extraction | 859, 892, 901 | 895, 937, 945, 989 |

## Formula 1 input budgets

Direct mode with DDL. Coverage counts the cases whose prepared input fit. The selector ranks whole relations by overlap with the question. Actual token totals come from provider responses.

| Policy | Estimated token budget | Fits / 66 | Correct / 66 | Input tokens | Output tokens |
|---|---:|---:|---:|---:|---:|
| Full descriptor | 512 | 0 | 0 | 0 | 0 |
| Full descriptor | 32,768 | 66 | 19 | 124,252 | 5,163 |
| Ranked relations | 512 | 66 | 14 | 33,059 | 5,309 |
| Ranked relations | 32,768 | 66 | 18 | 103,792 | 5,163 |

The selected descriptor changed on 66 of 66 questions between the two ranked budgets. The full-descriptor run at 512 tokens made zero provider calls.

## Commerce

Version 1.0.5. All 100 reference queries passed preflight. Direct mode with DDL returned correct results on 67 of 100 cases, 30 wrong results and three execution errors. The 15 companion cases were accounted for separately by ID and expected outcome. The model used 101,526 input tokens and 6,709 output tokens.

## Reproduction

Run the [Formula 1 matrix](../../baseline.toml), [input-budget sweep](../../eval/budgets.toml) and [Commerce experiment](../../eval/commerce.toml) using the [evaluation guide](evaluation.md). Each local run records the descriptor, SQL, outcome and token usage per case. The budget and Commerce runs used direct/DDL inputs. All 364 of their assembled prompt hashes were reproduced after the physical metadata correction to the Formula 1 comparison.

| Local run | Fingerprint |
|---|---|
| `runs/formula1-release` | `09916d8904067748efa3f37879e219be6c4b53b32d4e9f6576d455fc7be5230c` |
| `runs/formula1-budgets` | `28b4a614a5b81e1e52575267aff7f7a5e88dabe56d00e3641dadb55300c803e2` |
| `runs/commerce` | `67f6b5f99360761ce6e9e005f32292c39f6c5426eb2c78a00634d328b1cf8995` |
