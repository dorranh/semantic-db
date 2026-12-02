# Reviewed BIRD Mini-Dev Formula 1

GPT-6.1 Sol scored 51/55 (92.7%) with BIRD’s released PostgreSQL prompts and 46/55 (83.6%) with each Mystic direct PostgreSQL descriptor. BIRD publishes 445/500 (89.0%) across all 11 PostgreSQL databases. Its published overall score of 87.27% averages three dialects. Each local configuration used one generation run on the same 55 Formula 1 questions. [BIRD leaderboard](https://huggingface.co/datasets/birdsql/bird_mini_dev#baseline-results) · [Evaluation commands](evaluation.md#quick-start)

| Candidate engine | Mode | Input | Correct | BIRD EX |
|---|---|---|---:|---:|
| PostgreSQL | Direct | BIRD fixed prompt | 51/55 | 92.7% |
| PostgreSQL | Direct | Plain DDL | 46/55 | 83.6% |
| PostgreSQL | Direct | BIRD annotated DDL | 46/55 | 83.6% |
| PostgreSQL | Direct | Matched Ossie | 46/55 | 83.6% |
| PostgreSQL | Direct | Curated Ossie | 46/55 | 83.6% |
| DataFusion | Direct | Plain DDL | 40/55 | 72.7% |
| DataFusion | Direct | Curated Ossie | 39/55 | 70.9% |
| DataFusion | Extraction | Plain DDL | 5/55 | 9.1% |
| DataFusion | Extraction | Curated Ossie | 7/55 | 12.7% |

Extraction marked 44/55 DDL cases and 48/55 Ossie cases unsupported. The reviewed subset contains 54 questions labeled challenging and one moderate. The extraction figures measure coverage of Mystic’s current semantic IR as well as model accuracy.

## Paired results

All four Mystic direct PostgreSQL inputs missed the same nine questions. The matched Ossie and annotated DDL runs produced different SQL text on 53 of 55 questions. BIRD’s fixed prompt recovered questions 249, 263, 267, 269 and 278 and lost none. Four of those five carried evidence. Question 249 had none. It asks for full names. Mystic projected first and last names separately, while the fixed prompt produced the single full-name column expected by the reference. The experiments changed prompt instructions, response format and access to evidence together.

## Inputs and scoring

The reviewed 2026 PostgreSQL split contributes every Formula 1 question (IDs 240–294), including 41 with evidence. The corpus includes the original questions, evidence and SQL with pinned source hashes. The fixed-prompt control reconstructs and verifies all 55 published prompt hashes before making requests. It sends a single user message to the configured model. Mystic’s regular generator sees the question and descriptor, uses its normal instructions and JSON response format, and omits question-specific evidence. The local output cap was 2,048 tokens. BIRD’s public table does not specify all decoding settings. [Release provenance](../../eval/datasets/bird-minidev-formula1-2026/source/provenance.json) · [Baseline guide](https://huggingface.co/datasets/birdsql/bird_mini_dev/blob/main/baseline_inference/README.md)

The matched Ossie profile preserves BIRD’s field descriptions and typed samples from its DDL comments. The curated profile adds table-level semantics, synonyms and field definitions. Both declare 173 published samples across 92 of 94 fields. The other two fields have empty sample lists upstream. [Matched Ossie](../../eval/profiles/bird-minidev-formula1-2026/bird.ossie.json) · [Curated Ossie](../../eval/profiles/bird-minidev-formula1-2026/model.ossie.json)

All 55 original reference queries produced nonempty results on the local PostgreSQL 16.15 fixture. All candidates were scored against those native results using BIRD’s equality of sets of positional rows. An independent replay of the 275 PostgreSQL candidates compared raw database rows and reproduced every verdict. DataFusion 55.0.0 ran the DataFusion candidates. Both engines loaded the existing vendored Formula 1 data using the published PostgreSQL column types. The older 66-case suite used a different scorer, model and question set. [BIRD EX implementation](https://github.com/bird-bench/mini_dev/blob/main/evaluation/evaluation_ex.py) · [Fixture manifest](../../eval/datasets/bird-minidev-formula1-2026/manifest.json)

## DataFusion DDL budget sweep

| Selector | Estimated input budget | Correct | BIRD EX |
|---|---:|---:|---:|
| Full | 512 | 0/55 | 0.0% |
| Full | 32,768 | 41/55 | 74.5% |
| Overlap | 512 | 9/55 | 16.4% |
| Overlap | 32,768 | 39/55 | 70.9% |

The full descriptor exceeded the 512-token budget for all 55 cases. The remaining release and sweep scores include all scheduled cases. Requests interrupted by the provider credit limit were retried before publication. Local manifests, summaries and candidate SQL are in `runs/formula1-2026-gpt-6.1-sol/`.
