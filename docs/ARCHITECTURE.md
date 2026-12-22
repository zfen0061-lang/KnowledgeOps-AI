# Architecture

The current relationship and document-text backends are MySQL 8 and MySQL FULLTEXT. See the [database diagram, migration procedure and deployment modes](MYSQL.zh-CN.md). The remaining ingestion and research flow still uses the existing Kotaemon and Chroma components.

The app extends Kotaemon's Gradio UI and file index. The **Company Research** tab delegates to a Python workflow and the existing Python RAG stack. General document upload and search are available independently of financial research.

## V3 experimental path

| Stage | V2 | V3 opt-in |
| --- | --- | --- |
| Ingest | Overlapping text and SEC HTML row groups | Source-aligned HTML, DOCX and selectable PDF table rows, with stable row-to-table IDs |
| Retrieval | Chroma and FULLTEXT with weighted RRF and bounded MiniLM | Independent lane and reranking budgets, source ranks and scores, gated parent expansion |
| Answer | Single-period SEC lookup or citation-checked RAG | Rule-parsed multi-metric and comparable-period facts with accession-level source checks |

```mermaid
flowchart LR
    file["Original filing"] --> legacy["Kotaemon text and thumbnails"]
    file --> parser["Aligned table parser"]
    parser --> child["Metric row with period and scale"]
    parser --> parent["Table parent in docstore"]
    child --> indexes["Chroma and MySQL FULLTEXT"]
    legacy --> indexes
    query["Original query and explicit constraints"] --> indexes
    indexes --> rank["Weighted RRF and cross-encoder"]
    rank --> gate["Owner-scoped parent lookup and token budget"]
    parent --> gate
    gate --> answer["SEC facts or cited RAG"]
```

Parents use a separate relation in the existing file mapping. They are excluded from app lexical and vector candidates, and deleted with their file. Expansion keeps the child's citation and uses a shared 320-token budget. Table expansion attaches the matching row and original header once per parent. Optional text parents group adjacent chunks from the same parsed section or page. They attach neighboring text only when shared query terms also occur in the child. When a PDF has no reconstructible table layout, the ordinary reader output supplies text evidence.

## Data flow

1. Company search uses the SEC company ticker list, then the Submissions API retrieves the profile and recent forms. Search results and the watchlist are resolved by CIK.
2. The import ledger reserves an accession for the owner and collection. The original filing HTML is fetched from SEC EDGAR and sent through Kotaemon's normal HTML reader, token splitter, docstore and Chroma vector index. Chunk metadata includes the file ID, company, form, reporting period, accession and original URL. PDF uploads preserve reader page labels. Plain HTML and DOCX have no reliable page labels.
3. New file collections use 384-token chunks and 64-token overlap unless overridden. SEC HTML ingestion also indexes short financial-table row groups with repeated period headers. Existing SEC files retain their indexed chunks until reindexed. Hybrid candidate ranking uses weighted reciprocal rank fusion on dense and BM25 ranks. The optional cross-encoder sees a bounded shortlist before the configured Top-K is applied.
4. Kotaemon scopes retrieval to selected documents. The numbered-answer path builds a bounded, deduplicated source list and checks citation IDs, amounts and basic topic relevance before rendering. For an unambiguous single-company, single-period lookup, the application can use SEC Company Facts directly when the supporting accessions are present in the retrieved filing evidence. Multiple metrics, segments, changes and ambiguous periods fall back to RAG. The checks cannot prove entailment or reliably distinguish every year and line item in narrative passages.
5. Company Facts ingest selected consolidated US-GAAP concepts in USD. MySQL stores the original concept, unit, start/end dates, SEC filing fiscal labels, form, frame, filing date and accession. Selection ignores filings with conflicting values for the exact same concept and period, and uses filing date and accession to choose the latest valid observation. A single concept is used per series. Q2 through Q4 can be derived from adjacent same-start cumulative periods using a prior observation available when the total was filed. Direct quarters take precedence. QoQ and YoY require compatible durations and boundaries and a positive denominator. Margins require exact matching revenue dates.
6. The report workflow retrieves multiple distinct management, business and risk passages. It labels reported and derived financial values, presents historical calculations with input sources, renders model interpretation separately and persists the report under its owner ID.
7. The SEC sync command refreshes a watchlist, imports accessions into the same file index, records status per owner and company, and uses backoff after failures. Windows Task Scheduler can invoke it without a resident worker.

The local state directory defaults to `ktem_app_data/platform`. Original files and Chroma vectors stay there. The relational file mapping, document text, watchlists, filing import status, facts and saved reports reside in the configured MySQL schema. Public filing downloads and model weights are excluded from source control.

The local demo disables sign-in only when explicitly selected and listens on loopback. An externally reachable multi-user deployment needs separately configured authentication and hosting. No hosted instance is created by the launcher.

## V5 local research paths

```mermaid
flowchart LR
  UI[Gradio desk and company views] --> D[Authenticated desk dispatch]
  D --> E[ETF samples and quality gates]
  D --> R[Financial review]
  D --> B[Replay and portfolio engines]
  DIR[Public ETF directory and holder snapshots] --> E
  DAILY[Exchange units and public NAV] --> E
  EM[Structured statements and notices] --> R
  PDF[CNInfo dated PDF] --> R
  K[Timestamped OHLCV] --> B
  E --> H[Separate holdings and flow charts]
  R --> A[Evidence and printable report]
  B --> L[Fill ledger, allocations and NAV]
  L --> V[Synchronized replay charts]
  A -. user requests explanation .-> CHAT[Existing model settings and chat]
  V -. user requests explanation .-> CHAT
```

Market snapshots live under the configured market cache. The application database and vector indexes are unchanged. Current revisions, document cross-checks and inferred ownership never enter the trading signal history. The user selects whether to send a draft to the existing assistant.
