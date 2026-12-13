# API Integrations

KnowledgeOps AI runs as a Gradio application. This guide maps the outbound model and SEC integrations to their configuration and source files. Use [Quickstart](QUICKSTART.md) for installation and [the Chinese model setup guide](MODEL_APIS.zh-CN.md) for the UI steps.

## Chat and Embeddings

| Provider | Request | Credentials and model selection |
| --- | --- | --- |
| DeepSeek | `POST https://api.deepseek.com/chat/completions` | `DEEPSEEK_API_KEY`, `DEEPSEEK_BASE_URL`, `DEEPSEEK_MODEL` |
| OpenAI chat | `POST https://api.openai.com/v1/chat/completions` | `OPENAI_API_KEY`, `OPENAI_API_BASE`, `OPENAI_CHAT_MODEL` |
| Local OpenAI-compatible chat | `POST /v1/chat/completions` on the configured server | `LOCAL_CHAT_BASE_URL`, `LOCAL_CHAT_MODEL` |
| OpenAI embeddings, optional | `POST https://api.openai.com/v1/embeddings` | `KNOWLEDGEOPS_EMBEDDING_PROVIDER=openai` for a fresh application data directory, plus `OPENAI_API_KEY`, `OPENAI_API_BASE` and `OPENAI_EMBEDDINGS_MODEL` |
| FastEmbed embeddings and reranking | Local inference after a one-time model download | `FASTEMBED_MODEL`, `RERANKER_MODEL`, `KNOWLEDGEOPS_MODEL_THREADS` |

The sample configuration is [`.env.example`](../.env.example). Keep provider keys in a local environment variable or an ignored `.env` file. The environment-configured DeepSeek and OpenAI chat adapters read these credentials when constructing their clients. The model settings page displays the configured model and startup configuration status. A successful question confirms that the selected provider can serve the request.

Cloud chat requests can contain questions and retrieved excerpts. Choosing cloud embeddings separately can send chunks and retrieval queries to that provider. When changing embeddings for an existing collection, rebuild its vectors with the new model.

### Model Source Files

| File | Responsibility |
| --- | --- |
| [`flowsettings.py`](../flowsettings.py) | Environment variables, provider registration, chat priority and embedding defaults |
| [`llms/chats/openai.py`](../libs/kotaemon/kotaemon/llms/chats/openai.py) | OpenAI-compatible request construction, runtime credentials and the DeepSeek adapter |
| [`llms/manager.py`](../libs/ktem/ktem/llms/manager.py) | Model registry and default lookup |
| [`embeddings/openai.py`](../libs/kotaemon/kotaemon/embeddings/openai.py) | OpenAI embedding requests and environment credential fallback |
| [`pages/resources/__init__.py`](../libs/ktem/ktem/pages/resources/__init__.py) | In-app API guide and configuration status |

## SEC EDGAR

The SEC client uses public GET endpoints with a `User-Agent` set by `SEC_USER_AGENT`. Set it to your name or organization and contact email. The client spaces request starts within a process and restricts request destinations to SEC hosts.

| Endpoint | Application use |
| --- | --- |
| `https://www.sec.gov/files/company_tickers.json` | Match ticker or company name and resolve the CIK |
| `https://data.sec.gov/submissions/CIK{cik:010}.json` | Company profile and recent filings |
| `https://data.sec.gov/api/xbrl/companyfacts/CIK{cik:010}.json` | Reported XBRL financial facts |
| `https://www.sec.gov/Archives/edgar/data/{cik}/{accession_without_hyphens}/{primary_document}` | Original filing document |

The [SEC client](../libs/ktem/ktem/research/sec.py) performs the requests. The [research workflow](../libs/ktem/ktem/research/workflow.py) imports filings and assembles reports. The [financial calculations](../libs/ktem/ktem/research/financials.py) resolve reported facts and compute period comparisons. The [storage layer](../libs/ktem/ktem/research/store.py) persists the watchlist, import records, facts and reports.

For the A-share public filing pilot and the separate company directory, disclosure and structured data integrations, see the [Chinese A-share guide](A-SHARE.zh-CN.md).

## Verification

The DeepSeek request contract was tested with mocked HTTP. Provider precedence and runtime credential loading were checked with test keys. The SEC path was exercised with live public NVDA filings. See [Evaluation](EVALUATION.md) for what was measured and which checks still need live provider credentials.

## V3 internal research interfaces

- `parse_research_query(question, aliases)` extracts explicit issuers, forms, dates, fiscal years, metrics and units. Alias candidates come from authorized filing evidence.
- `DocumentRetrievalPipeline` accepts `dense_k`, `lexical_k`, `rerank_k`, `expand_parents` and opt-in `candidate_trace` and `timings` dictionaries. Trace order carries ranks and contains chunk IDs. MySQL can return raw lexical scores for diagnostics.
- `structured_research_answer(question, docs)` returns an answer with company, metric, exact period, input value and USD unit, source filename, accession, available page, chunk ID and original SEC URL. If the required facts lack authorized supporting filings, it returns a refusal for recognized exact lookups.
