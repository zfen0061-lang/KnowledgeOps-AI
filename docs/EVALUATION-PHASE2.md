# Phase 2 Evaluation

The benchmark executed all **57 prompts** on Windows using local Qwen2.5-1.5B-Instruct Q4, Chroma, SQLite FTS5, FastEmbed BGE embeddings and the MiniLM cross-encoder. The corpus contains the three Phase 1 public filings and two pinned NVIDIA EDGAR HTML filings. This run loaded the public SEC documents and Company Facts from locally cached responses. [Corpus manifest](../demo/README.md) · [Raw Phase 2 results](evaluation-phase2-results.json)

The 15 original prompts form the tuning split, with 12 answerable and 3 unanswerable prompts. The held-out split contains 42 separate prompts, with 36 answerable and 6 unanswerable prompts. It covers reported amounts, annual and quarterly comparisons, risk, management commentary and two Chinese exact-value questions. Retrieval latency excludes query translation and answer generation. [Tuning questions](../demo/questions.json) · [Held-out questions and evidence criteria](../demo/questions-heldout.json)

## Retrieval

| Split and mode | Recall@5 | MRR@5 | Median retrieval latency |
| --- | ---: | ---: | ---: |
| Tuning · dense | 83.3% | 0.451 | 297.0 ms |
| Tuning · BM25 | 41.7% | 0.194 | 81.9 ms |
| Tuning · hybrid | 75.0% | 0.517 | 289.9 ms |
| Tuning · hybrid + cross-encoder | 75.0% | 0.667 | 1,166.8 ms |
| Held-out · dense | 27.8% | 0.194 | 316.0 ms |
| Held-out · BM25 | 38.9% | 0.236 | 91.8 ms |
| Held-out · hybrid | 44.4% | 0.319 | 298.2 ms |
| Held-out · hybrid + cross-encoder | 38.9% | 0.276 | 1,177.0 ms |

The Phase 1 hybrid implementation placed BM25-only candidates ahead of dense candidates before truncating to Top-K. Phase 2 combines ranks using weighted reciprocal rank fusion and limits the cross-encoder shortlist to 40 or the requested Top-K, whichever is larger. On this held-out run hybrid found a qualifying top-five chunk for 16 of 36 prompts, compared to 10 for dense. The cross-encoder reduced that to 14. The reranker still improved MRR on tuning questions.

## Answer and Citation Checks

Both splits used hybrid plus cross-encoder for generation. An exact SEC Company Facts lookup could answer directly when its observation's filing accession was present in the retrieved evidence.

| Measure | Phase 1 baseline | Phase 2 tuning | Phase 2 held-out |
| --- | ---: | ---: | ---: |
| Expected values present | 58.3% | 66.7% (8/12) | 44.4% (16/36) |
| Evidence-relevant citation | 50.0% | 66.7% (8/12) | 30.6% (11/36) |
| Answers displaying a citation | 100.0% | 83.3% (10/12) | 69.4% (25/36) |
| Correct refusal | 100.0% (3/3) | 100.0% (3/3) | 66.7% (4/6) |

Phase 1 used the smaller three-file corpus and the original checks. Phase 2 tuning repeats the same prompts against the expanded corpus. Held-out questions also require the listed topic phrases and all expected values in a single chunk for a retrieval hit or relevant-citation hit. These differences prevent a direct regression claim across phases.

Seven held-out answers used SEC Company Facts and all seven contained the expected value. A filing link identifies the source accession. The citation metric still requires a retrieved chunk from that filing to satisfy the evidence criteria. Answer matching checks expected strings and normalized numeric values. It does not validate every unit, bind each number to its year in a multi-period answer, or establish factual correctness. Citation coverage counts displayed references only.

## Failure Examples and Verification Limits

- None of the three held-out quarterly comparisons returned both expected values. Annual comparisons returned all expected values in two of ten cases.
- H39 cited an unrelated equity compensation passage when asked for a GPU serial number. H41 emitted a gross profit figure for an invalid date. Numeric presence and term matches still allow unrelated or period-mismatched assertions.
- The 57-question run recorded zero provider errors on the local model. The opt-in live DeepSeek tests skipped because no API key was configured. The opt-in live SEC test skipped because the environment had no SEC User-Agent. The application tests exercised mocked SEC responses and a mocked DeepSeek authentication failure.
- The Windows scheduled-task script passed PowerShell parsing and a `-WhatIf` dry run. `-Status` read the local NVDA watchlist. Task Scheduler's CIM service was unavailable to the execution environment, so no recurring task was installed or exercised.

The measured held-out results support a development review. They leave substantial gaps in financial Q&A and refusal accuracy. [Reproduction steps](QUICKSTART.md)
