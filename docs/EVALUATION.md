# Evaluation

For the 57-question run and its separate tuning and held-out results, see [Phase 2 evaluation](EVALUATION-PHASE2.md).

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
