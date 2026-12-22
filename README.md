# KnowledgeOps AI

**A Chinese-language research workspace for cited filing Q&A, financial checks and historical strategy testing.**

Investigate an A-share or US company, check a financial figure against its filing, and test a trading rule against historical prices. The market desk runs without a chat API key. Chinese document Q&A uses an optional model and the underlying [Kotaemon](https://github.com/Cinnamon/kotaemon) retrieval stack.

[中文项目介绍与演示](docs/PORTFOLIO.zh-CN.md) · [Windows setup](#quick-start-on-windows) · [Architecture](docs/ARCHITECTURE.md) · [Retrieval evaluation](docs/EVALUATION.md) · [Validation notes](docs/V5.zh-CN.md)

![Company research with historical revenue and financial ratios](docs/images/company-dashboard.png)

### Three ways to explore the project

| Start with a question | Try it in the workspace | What to verify |
| --- | --- | --- |
| Is earnings growth backed by cash? | **公司研究** → open the financial review on an A-share issuer | Compare seven headline checks, unavailable inputs and source reports. Special industries are excluded from generic rules. |
| Why did an ETF chart change? | **资金与机构** → switch between broad-market and ChiNext funds | Daily share levels and estimated net creations have separate coverage counts. A dated institutional holding does not identify who traded today. |
| What happened after an entry? | **策略实验室** → MACD or moving averages → historical checks | Inspect signal dates, next-open fills, holding intervals, drawdown and 5/10/20-bar outcomes versus other entry dates. No brokerage connection. |

[Company comparison](docs/images/company-comparison.png) · [Mobile view](docs/images/company-mobile.png) · [Cited chat](docs/images/knowledgeops-chat.png) · [SEC discovery](docs/images/knowledgeops-research.png)

### Engineering highlights

- **Evidence retrieval.** Chroma dense retrieval and MySQL FULLTEXT feed reciprocal rank fusion and optional reranking. Experimental table-aware indexing and structured financial answers improved top-five evidence hits from 32/36 to 34/36 in historical replay. Both variants hit 11/24 on the separate five-issuer FinanceBench pilot. [Evaluation scope](docs/EVALUATION.md#v3-experimental-retrieval)
- **Data quality.** Dated exchange files take precedence over [ETF Radar](https://github.com/H-Jett/etf-radar) history. Changes in constituents, missing observations and questionable flow estimates are surfaced separately. Filing cross-checks cover selected quarterly revenue fields. [Data sources and limitations](docs/V5.zh-CN.md)
- **Reproducible research.** Python computes financial rules and simulations. The model may explain results. It cannot place orders. These checks do not establish fraud or predict returns.

### Run an existing Windows installation

```powershell
.\Start-KnowledgeOps.cmd
```

This opens a loopback-only preview using a separate SQLite profile. Follow the [MySQL guide](docs/MYSQL.zh-CN.md) for a production database. No credentials or historical data archives are included. See the [market desk guide](docs/MARKET.zh-CN.md) for public feeds, the optional HiThink adapter, on-demand archives and background updates. See the [company guide](docs/COMPANY-RESEARCH.zh-CN.md) for cited filing Q&A.

## What We Built

| Area | What KnowledgeOps AI adds |
| --- | --- |
| Company research | Search by ticker or company name, resolve SEC CIKs, maintain a watchlist and discover 10-K, 10-Q and 8-K filings. |
| A-share financials | Search the CNINFO directory and load historical CNY figures and announcements on demand from Eastmoney. Directory entries can include historical codes. Select one issuer to discover and import recent Chinese periodic reports from CNINFO into a scoped conversation. |
| Trends and comparisons | Compare up to four companies within a market using matching start and end dates. Review quarterly or annual trends and mark announcements read on demand. |
| Filing ingestion | Import selected EDGAR filings through Kotaemon, track import status and deduplicate by accession within each owner and collection. Preserve form, fiscal period, original URL and source metadata. |
| Financial comparisons | Use SEC Company Facts for reported values and calculate comparable quarterly figures, growth rates and margins in Python. Store the source accession and distinguish reported facts from derived values. |
| Chinese research | Search English filings from Chinese questions, answer in Chinese, and keep citations linked to the underlying source. Generate and reopen Chinese research reports with financial figures, management and risk excerpts, and separately labeled model interpretation. |
| Document knowledge base | Upload PDF, DOCX, Markdown and TXT, organize files into collections, and ask questions with citations and page labels where the reader provides them. |
| Retrieval and evaluation | Combine Chroma vector search and MySQL FULLTEXT with RRF and optional cross-encoder reranking. V3 experiments log candidate ranks and latency, and compare historical replay with an issuer-disjoint evaluation split. |
| Local operation and model choice | Use the Chinese help, retrieval and model settings pages. Run on loopback and use DeepSeek, OpenAI or a configured local OpenAI-compatible endpoint. Embeddings and reranking have independent settings. |

Kotaemon provides the Gradio interface and the core document loaders, indexing, retrieval, model abstractions and citation rendering. KnowledgeOps AI integrates those components and adds the SEC workflow, Chinese-language experience, local model and retrieval defaults, and project-specific tests and documentation.

## Phase 2 Quality Work

- Financial observations preserve accession, filing form and reporting frame. Quarterly and annual comparisons use compatible periods, and reports label values computed from cumulative filings.
- Hybrid retrieval fuses dense and BM25 ranks before reranking. New SEC HTML imports retain table headers across row groups. Cited Q&A checks that amounts appear in supporting passages and can answer unambiguous in-scope lookups directly from SEC Company Facts.
- Research reports include quarterly and annual comparisons, multiple deduplicated business, management and risk passages, source URLs and a separate model interpretation.
- A Windows Task Scheduler entry point refreshes watchlists and imports new filings with retry backoff. You can preview or register the schedule from the [Quickstart](docs/QUICKSTART.md).

## Quick Start on Windows

From the extracted source directory, with Python 3.10 and uv installed:

```powershell
uv sync --locked --python 3.10 --no-install-package llama-cpp-python
if (-not (Test-Path .env)) { Copy-Item .env.example .env }
notepad .env
```

Set the model environment variables below. Set `SEC_USER_AGENT` to your name or organization and contact email if you plan to use Company Research. Change `KH_FEATURE_USER_MANAGEMENT_PASSWORD` before the first authenticated launch.

```powershell
docker compose up -d --wait mysql
$env:PYTHONPATH = "$PWD;$PWD\libs\ktem;$PWD\libs\kotaemon"
.\.venv\Scripts\python.exe -m alembic upgrade head
.\scripts\run.ps1
```

Set `MYSQL_PASSWORD`, `MYSQL_ROOT_PASSWORD` and `DATABASE_URL` in the local `.env` before these commands. [Windows MySQL setup and SQLite migration (Chinese)](docs/MYSQL.zh-CN.md)

Open [KnowledgeOps AI on localhost](http://127.0.0.1:7860). A fresh checkout starts with an empty research workspace. The preloaded Windows launcher in `scripts/windows_preview.py` requires the original workstation's local model files and research database. For a fresh install, use `scripts/run.ps1` and follow the [Quickstart](docs/QUICKSTART.md) to recreate the demo.

## Configure the Model APIs

| Service | Configure in your local `.env` | Default model |
| --- | --- | --- |
| DeepSeek | `DEEPSEEK_API_KEY`, `DEEPSEEK_BASE_URL=https://api.deepseek.com`, `DEEPSEEK_MODEL` | `deepseek-flash` |
| OpenAI | `OPENAI_API_KEY`, `OPENAI_API_BASE=https://api.openai.com/v1`, `OPENAI_CHAT_MODEL` | `gpt-4o-mini` |
| Local OpenAI-compatible server | `LOCAL_CHAT_BASE_URL` with the server's `/v1` path and `LOCAL_CHAT_MODEL` | `qwen2.5-1.5b-instruct` |

The default chat model follows the configured order DeepSeek, OpenAI, then local. Restart after changing settings. Open **知识库与模型 → 模型设置** to see which settings the application loaded, or **检索设置 → 问答设置 → 语言模型** to select a different model for document Q&A.

The default embedding and reranking models run locally with FastEmbed. Configure OpenAI embeddings separately if needed. Keep real credentials in your local environment or ignored `.env` file. With a cloud chat model selected, questions and relevant document excerpts may be sent to that provider.

[API integrations, endpoints and source files](docs/API.md) · [Chinese setup guide](docs/MODEL_APIS.zh-CN.md)

## Try the Research Workflow

1. Open **Company Research** (公司研究), search for **NVDA** and add it to your watchlist.
2. Discover filings, import a 10-K and a 10-Q, and refresh the quarterly facts.
3. Generate a research report and open it again from Saved Reports.

See the [company research guide](docs/COMPANY-RESEARCH.zh-CN.md) and [A-share data notes](docs/A-SHARE.zh-CN.md) for the separate market workflows. The public web feeds can change. Verify licensing before external deployment. Persist the user data directory for cached market data, comparison lists and read markers.
4. Open **AI Chat** and ask a question in Chinese about the imported filings. Open its citation to inspect the underlying English passage.
5. For other subjects, create a collection under **Knowledge Base & Models**, restart to load it and upload your own files in **Document Management**.

The [public evaluation corpus](demo/README.md) covers Apple, Microsoft and NVIDIA. Use `scripts/download_demo.py` to fetch it separately.

## Architecture

```text
User upload or SEC filing → Kotaemon reader → chunks and source metadata
→ embeddings and Chroma + lexical index → scoped retrieval → optional reranking
→ selected chat model → answer with citations

SEC Company Facts → normalized observations in MySQL → Python calculations
→ source-linked financial tables + RAG evidence → saved research report
```

The stack uses Python 3.10, Gradio, Kotaemon, LlamaIndex, Chroma and FastEmbed. MySQL 8 stores business data and FULLTEXT chunks, SQLAlchemy and SQLModel manage the data access, and Alembic versions the schema. The SQLite backend is available as an explicit local compatibility mode. [Architecture and storage details](docs/ARCHITECTURE.md)

## Evaluation and Release Status

In the Phase 1 15-question historical benchmark with local Qwen, hybrid retrieval with the cross-encoder reached **91.7% Recall@5**, **0.753 MRR@5** and **2,399 ms median retrieval latency**. Citation coverage was **100%** across the 12 answerable questions. Expected values appeared in **58.3%** of answers and **50%** cited a chunk with the expected value from the correct filing. Phase 2 retains these prompts for tuning and adds 42 held-out questions covering two SEC HTML filings and the historical corpus.

On the Phase 2 held-out split, hybrid retrieval reached **44.4% Recall@5** and **0.319 MRR@5**. With the cross-encoder, Recall@5 was **38.9%**, MRR@5 was **0.276**, and median retrieval latency was **1,177 ms**. Expected values appeared in **44.4%** of answerable responses, evidence-relevant citations appeared in **30.6%**, and **4 of 6** unanswerable prompts were refused. [Phase 2 evaluation and raw data](docs/EVALUATION-PHASE2.md)

The NVDA acceptance run checked 10-K and 10-Q import, deduplication, Company Facts, and saving and reopening a research report. Chromium checks covered local navigation, document uploads, cited chat and the Chinese settings pages. The DeepSeek HTTP request contract was verified using a mocked response. DeepSeek and OpenAI configuration and runtime credential lookup were tested with test keys. Live paid-provider generation remains to be tested with valid credentials.

This is a local development release. The public corpus can be fetched again from the documented sources. [Full evaluation](docs/EVALUATION.md) · [Raw benchmark results](docs/evaluation-results.json) · [Chinese review guide](docs/REVIEW.zh-CN.md)

The database upgrade was tested on MySQL 8.4.13 with the same 57 retrieval questions. [MySQL integration and retrieval report](docs/MYSQL-INTEGRATION.md)

The MySQL release baseline measured **38.9% Hit@5** (14/36) for hybrid retrieval plus reranking. Subsequent filing scoping and table-evidence reranking reached **88.9% Hit@5** (32/36) on a replay of the same previously inspected questions. On 12 new questions over the same filings, both versions hit **10/12**. The local chat model returned all expected values for **21/36** of the replay questions. [Evaluation method and results](docs/EVALUATION.md#filing-evidence-reranking) · [MySQL release baseline](docs/RELEASE-ACCEPTANCE.zh-CN.md)

The V3 experiments keep the current retrieval settings as the default. The full independent split and container verification are pending. [V3 audit](docs/V3-AUDIT.zh-CN.md) · [V3 quickstart](docs/QUICKSTART.md#v3-experimental-options)

## Upstream and Licensing

Built from [Cinnamon/Kotaemon](https://github.com/Cinnamon/kotaemon) at commit `9ad3e4e49aa35b8acddd235918a5d9753c1cfdf9`. The source retains the upstream [Apache License 2.0](LICENSE.txt) and attribution notices. Demo filing attribution and original sources are listed in the [corpus manifest](demo/README.md).
