# Evaluation

For the 57-question run and its separate tuning and held-out results, see [Phase 2 evaluation](EVALUATION-PHASE2.md).

## V3 experimental retrieval

Windows, MySQL 8.4.13, Chroma, CPU FastEmbed BGE-base-en-v1.5 (768 dimensions), and MiniLM L6. The same 42 stored queries and five original filings were used for both indexes. Of 42 questions, 36 have target evidence and contribute to hit and rank metrics. Latency includes all 42 questions and ends at retrieval. V3 adds 950 table rows and 157 parent records to a copy of the 3,818 original chunks. Source names, numbers, and historical relevance rules are unchanged.

| Corpus and route | Hit@5 | Hit@10 | MRR@5 | nDCG@5¹ | Candidate / shortlist hit | P50 / P95 ms |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Original · dense | 38.9% | 47.2% | .255 | .288 | 86.1% / 86.1% | 147 / 205 |
| Original · MySQL FULLTEXT | 38.9% | 63.9% | .294 | .317 | 77.8% / 77.8% | 123 / 255 |
| Original · hybrid RRF | 44.4% | 63.9% | .354 | .377 | 97.2% / 97.2% | 192 / 317 |
| Original · hybrid + rerank 20 | 83.3% | 88.9% | .653 | .699 | 97.2% / 88.9% | 599 / 964 |
| Original · hybrid + rerank 40 | 88.9% | 94.4% | .661 | .719 | 97.2% / 94.4% | 1,081 / 1,794 |
| With table rows · hybrid RRF | 63.9% | 83.3% | .499 | .534 | 100% / 100% | 213 / 347 |
| With table rows · hybrid + rerank | 94.4% | 100% | .778 | .821 | 100% / 100% | 1,214 / 1,994 |
| With table rows · hybrid + rerank + parent context | 94.4% | 100% | .778 | .821 | 100% / 100% | 1,093 / 1,783 |

¹ The first matching chunk receives discounted gain because the historical labels specify one required hit rather than a complete set of relevant chunks. For routes without a reranker, the shortlist column repeats candidate hit. Median cross-encoder time on the original index was 414 ms with 20 candidates and 910 ms with 40. The smaller shortlist lost two top-five hits. The parent-context run used the same ranks, and latency differences across sequential runs do not establish a speedup from expansion.

In the 40-candidate hybrid route, median dense query time changed from 30.3 to 41.9 ms, FULLTEXT from 43.7 to 83.4 ms, fusion from 4.5 to 5.1 ms, and reranking from 910.4 to 921.4 ms after adding tables. The lanes run concurrently. MySQL EXPLAIN on 3,818 scoped IDs selected `ft_document_body`. The scoped join used JSON_TABLE and the query used filesort. Warm pool checkout P50 was 0.051 ms with pre-ping enabled.

The Chinese answer run exposed a separate cold-start delay in the PDF preview path. The preview used to download a 125 MB language detector. It now uses the bundled detector and prefers the physical PDF page for the link. The preview change is covered by a focused regression test.

The 10-Q parser independently recovered three-month revenue of 96,221 million and six-month revenue of 177,837 million for the same end date. PDF table detection was uneven. Only one compatible table row was recovered from the NVIDIA FY2025 annual PDF. The body text remains available through the original reader. The default candidate budget and released indexing behaviour remain in use while the external evaluation is pending.

### Independent set

The [FinanceBench freeze](../demo/v3-financebench-freeze.json) pins the original upstream JSONL Git blob and 150 question IDs spanning 32 issuers and 84 source PDFs. Issuers and annotated documents are split across tuning (39 questions), validation (37), and final held-out (74). The runner checks the blob and evidence-page coverage before scoring, using physical PDF pages. [FinanceBench corpus and labels](https://github.com/patronus-ai/financebench)

The [frozen pilot](../demo/v3-financebench-pilot.json) was measured on 24 questions from five issuers in the final partition, against a separately built 3,332-chunk corpus containing their five original PDFs. Route settings were fixed before scoring. Adding 971 table rows and 180 parents did not improve the pilot's top-five hit count.

| Pilot route | Hit@5 | Hit@10 | Evidence-page Recall@5 | Evidence-page Recall@10 | Page nDCG@5 |
| --- | ---: | ---: | ---: | ---: | ---: |
| Original hybrid + rerank | 11/24 | 14/24 | 41.7% | 54.2% | .276 |
| With table rows + rerank | 11/24 | 13/24 | 41.7% | 50.0% | .277 |
| With table rows + rerank + parent context | 11/24 | 13/24 | 41.7% | 50.0% | .277 |

Evidence-page recall averages the share of annotated pages recovered per question. Hit@K gives credit for any annotated page. These page-based metrics and the old set's passage-based metrics have different relevance criteria. Use the same isolated five-file corpus with `--financebench-pilot` for a pilot replay. For the complete run, ingest the original named PDFs into a fresh evaluation workspace and supply the immutable upstream JSONL.

```text
python scripts/evaluate_v3.py --financebench financebench_open_source.jsonl --split final-held-out --output final.json
```

The complete 74-question independent run and its answer accuracy, citation precision and citation recall are **PENDING**. Fifty questions in the final partition were outside the pilot. Keep them unseen while developing subsequent configurations.

The separate [Chinese and refusal supplement](../demo/v3-bilingual-evidence.json) contains six answerable and four unanswerable questions. Both local Qwen runs, with the original index and with table rows plus parent context, returned **0/6 correct numerical answers** and correctly refused **4/4 unanswerable questions**. Each run also refused four of the six answerable questions. The six requested line items used the text RAG path. Some responses cited the right filing but returned a different line item's amount. This highlights the need for verified table-cell answers for metrics outside the structured resolver. The raw runs include end-to-end latency with cold PDF preview model download. Model token usage and full answer/citation adjudication are **PENDING**.

### Model and deployment status

The runner accepts `--embedding-model` with an empty `--embedding-index-dir` for a separate Chroma rebuild, and `--reranker-model` with optional `--reranker-cuda`. Downloads for multilingual MiniLM and BGE reranker-base failed at the artifact endpoint and timed out during this run. Their comparisons and BGE-M3 are **PENDING**. The ONNX installation exposes CPU and Azure providers, so GPU performance is **PENDING**. Model cards describe the alternative model capabilities. [BGE-M3](https://huggingface.co/BAAI/bge-m3) · [BAAI reranker](https://huggingface.co/BAAI/bge-reranker-base)

The clean V2 source baseline discovered 49 tests, passed 37 and skipped 12. V3 real MySQL integration passed all 10 tests, including owner-scoped parent expansion and lexical score tracing. The Windows regression discovered 59 tests, passed 46 and skipped 13, including MySQL cases already run separately. The authenticated app smoke and cited local-model QA passed. Docker Compose startup is **PENDING** because the Linux engine pipe was unavailable. Windows task registration and execution are **PENDING** because the client could not access the Task Scheduler CIM service.

## Filing evidence reranking

This experiment uses MySQL 8.4.13 and the same 3,818 indexed filing chunks, Chroma vectors, MiniLM cross-encoder, 40-candidate rerank budget and five final results in both variants. The baseline already scopes retrieval by issuer and period. The new variant gives preference to recognized filing excerpts containing a matching metric label followed by a number, using an identifiable table, amount scale or matching period as additional evidence. It combines that preference with the existing rank before and after the cross-encoder.

| Measure | Filing scope | With filing evidence reranking |
|---|---:|---:|
| Tuning set retrieval hit@5 | 10/12 (83.3%) | 12/12 (100%) |
| Previously inspected questions, retrieval hit@5 | 19/36 (52.8%) | 32/36 (88.9%) |
| Previously inspected questions, MRR@5 | 0.351 | 0.661 |
| New questions on the same five filings, retrieval hit@5 | 10/12 (83.3%) | 10/12 (83.3%) |
| Previously inspected questions, answers containing all expected values | 20/36 (55.6%) | 21/36 (58.3%) |
| Previously inspected questions, answers citing a matching evidence chunk | 15/36 (41.7%) | 23/36 (63.9%) |
| Previously inspected unanswerable questions, refusals | 4/6 | 4/6 |

Hit@5 requires an excerpt from the expected filing containing the annotated evidence. The repository also labels this measure Recall@5. Answer tests used local Qwen2.5-1.5B-Instruct Q4 and the existing SEC Company Facts path. Expected-value matching checks whether the answer contains the annotated values. A human audit would also check their association with the metric, period and unit. The new question set validates retrieval within the existing corpus and is too small to estimate performance across issuers or for complete answers.

Run `python scripts/filing_retrieval_diagnostic.py --evidence tuning --output tuning.json` against the fixed benchmark database. Use `replay` to reproduce the previously inspected 42 questions and `new-questions` to run the [12 new questions](../demo/questions-evidence-check.json) against the same corpus. This produces per-question hits, retrieved chunk IDs and latency. The new questions use the original prompt text. The older questions replay the stored search queries.

Live Chinese search checks numeric terms and dates before accepting a model translation and falls back to the original query if they differ. The replay results above use frozen inputs, and the translation guard is covered by unit tests.

For answers, run `python scripts/evaluate.py --phase2 --split heldout --answer-only --query-cache docs/evaluation-mysql-results.json --financial-evidence on --output answers-on.json` with the same configured chat model. Use `off` for the comparison and the matching SEC fixtures for reproducibility.

The method uses the same principle as contextual retrieval, with filing metadata and table structure available at ranking time. The answer check follows the evidence-and-answer distinction used by FinanceBench. [Anthropic Contextual Retrieval](https://www.anthropic.com/research/contextual-retrieval) · [FinanceBench](https://github.com/patronus-ai/financebench) · [TAT-QA](https://aclanthology.org/2021.acl-long.254/)

## 15-question historical filing benchmark

Ran locally on Windows with Python 3.10.22, Chroma, SQLite FTS5, BAAI/bge-base-en-v1.5, the FastEmbed MiniLM cross-encoder and local Qwen2.5-1.5B-Instruct Q4 chat. The corpus contains original public filings in PDF and DOCX. Source links are in [the demo manifest](../demo/README.md).

- Apple-FY2024-10-K.pdf, 279 indexed chunks.
- Microsoft-FY2024-10-K.docx, 706 indexed chunks.
- NVIDIA-FY2025-annual-report.pdf, 886 indexed chunks.

| Retrieval mode | Recall@5 | MRR@5 | Median retrieval latency |
|---|---:|---:|---:|
| Dense | 75.0% | 0.486 | 202.2 ms |
| BM25 | 50.0% | 0.186 | 53.6 ms |
| Hybrid | 16.7% | 0.111 | 183.8 ms |
| Hybrid + cross-encoder | 91.7% | 0.753 | 2399.3 ms |

Citation coverage was **100.0%** of answerable questions. Expected values were returned for **58.3%**, and **50.0%** cited a chunk containing the expected value from the correct filing. The model refused **100.0%** of the three unanswerable questions.

The retrieval denominator is the twelve answerable prompts. A match contains the expected value and belongs to the expected filing. MRR counts the first match within five results. Latency is the median across all fifteen queries and excludes chat generation. The unreranked hybrid baseline preserves Kotaemon's candidate ordering. Citation coverage measures whether an answer points to a passage. It does not measure whether the passage supports the complete answer. The refusal gates were tuned using these same three negative examples, so they are not an independent test of out-of-domain refusal.

[Raw measurements](evaluation-results.json) and [questions and expected values](../demo/questions.json).

| ID | Expected | Returned | Correct value | Relevant citation | Refused |
|---|---|---|---|---|---|
| A01 | 391,035 | 391,035 【1】 | Yes | Yes | No |
| A02 | 93,736 | 93,736 【1】 | Yes | Yes | No |
| A03 | 96,169 | 96,169 【1】 | Yes | Yes | No |
| A04 | 31,370 | 31,370 【1】 | Yes | No | No |
| M01 | 245,122 | 109,433 【4】 | No | No | No |
| M02 | 109,433 | 37,134 【4】 | No | No | No |
| M03 | 88,136 | 88,136 【1】 | Yes | No | No |
| M04 | 228,000 | 228,000 【1】 | Yes | Yes | No |
| N01 | 130,497 | 130,497 【1】 | Yes | Yes | No |
| N02 | 72,880 | 81,453 【3】 | No | No | No |
| N03 | 115,186 | 115.2 billion 【2】 | No | No | No |
| N04 | 12,914 | 16,405 【1】 | No | Yes | No |
| U01 | Refuse | I couldn't verify an answer from the selected documents. | No | No | Yes |
| U02 | Refuse | I couldn't verify an answer from the selected documents. | No | No | Yes |
| U03 | Refuse | I couldn't verify an answer from the selected documents. | No | No | Yes |

## Live NVDA acceptance

SEC ticker search returned **NVDA**, CIK **0001045810**. The Submissions API returned 10-K, 10-Q and 8-K. The two filings below were imported through the Kotaemon HTML reader. A second import attempt preserved the same two file IDs.

- 10-K for the period ending 2026-01-25, filed 2026-02-25. [EDGAR 0001045810-26-000021](https://www.sec.gov/Archives/edgar/data/1045810/000104581026000021/nvda-20260125.htm)
- 10-Q for the period ending 2026-07-26, filed 2026-08-26. [EDGAR 0001045810-26-000075](https://www.sec.gov/Archives/edgar/data/1045810/000104581026000075/nvda-20260726.htm)

The Company Facts run persisted **1,751** USD US-GAAP observations. Revenue for the quarter ended **2026-07-26** was **USD 96,221,000,000**, **+17.90% QoQ** and **+105.85% YoY**. Calculations used the SEC observations for the current, previous and prior-year fiscal quarters. The report's model interpretation cited the imported filings and was saved and reopened from SQLite.

## Application and provider checks

- Original Kotaemon reached its Gradio startup with the Windows loopback proxy bypass. The document QA benchmark below uses the modified build.
- Chromium confirmed HTTP 200, navigation, Markdown and TXT uploads, a cited answer containing 09:30, NVDA search, watchlist add/remove, filing discovery and the 96,221,000,000 quarterly revenue cell.
- The sign-in-enabled app built successfully. The research storage check confirmed that another owner could not retrieve the saved report ID.
- The watchlist job fetched SEC metadata and facts and skipped the two already imported accessions.
- The DeepSeek contract test verified the Chat Completions route, model, JSON option and runtime-only key against a mocked HTTP response. No live DeepSeek response was measured.
- A later Chromium smoke test opened the Chinese help, retrieval, advanced Q&A and model setup panels. Test credentials verified that OpenAI becomes the default on its own and DeepSeek becomes the default when both are configured. The checks compared runtime client keys with the registered model specs. They did not call live provider endpoints.

The small local model still returned incorrect values or cited the wrong excerpts on some answerable questions. Use the deterministic Company Facts table for numerical research and verify narrative claims against the original filing. 8-K discovery was verified. The end-to-end import acceptance used 10-K and 10-Q.
