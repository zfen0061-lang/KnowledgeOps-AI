# Quickstart

For the earnings overview, private company conversations and local A-share pilot, see the [Chinese company research guide](COMPANY-RESEARCH.zh-CN.md).

## V3 experimental options

Set the switches below in a separate evaluation workspace before importing filings. Configure `DATABASE_URL` for a dedicated MySQL database and `KH_APP_DATA_DIR` for a new local state directory. Defaults are false. Older collections continue to work with their current vectors.

```powershell
$env:KNOWLEDGEOPS_TABLE_CHUNKS = 'true'
$env:KNOWLEDGEOPS_PARENT_CONTEXT = 'true'
$env:KNOWLEDGEOPS_TEXT_PARENTS = 'true'
$env:KNOWLEDGEOPS_QUERY_EXPANSION = 'true'
$env:KNOWLEDGEOPS_STRUCTURED_ANSWERS = 'true'
.\scripts\run.ps1
```

For historical retrieval metrics in an already prepared MySQL evaluation workspace, run `python scripts/evaluate_v3.py --output path-to-results.json`. The optional `--source-directory` appends table rows to a disposable copy of the historical index. Use [the V3 evaluation instructions](EVALUATION.md#v3-experimental-retrieval) for model and independent-corpus experiments.

To roll back, select the previous index and turn the experimental switches off. Use the original workspace path and database connection when switching the entire deployment back.

For the default MySQL setup and Windows commands, follow [the Chinese installation and migration guide](MYSQL.zh-CN.md). The commands below still describe optional model, evaluation and SEC workflows. Set `KH_DATABASE_BACKEND=sqlite` explicitly when reopening an unmigrated SQLite workspace.

## Existing Windows workspace

Python 3.10 and the application dependencies are already installed in this checkout. Choose one mode from a PowerShell terminal in the project directory.

```powershell
# Local Qwen demo with the model downloaded alongside this checkout
$env:SEC_USER_AGENT = 'Your Name you@example.com'
.\scripts\run.ps1 -LocalModel -Demo
```

```powershell
# DeepSeek or OpenAI with sign-in enabled
if (-not (Test-Path .env)) { Copy-Item .env.example .env }
# Edit .env to configure chat, SEC_USER_AGENT, and your initial admin password.
.\scripts\run.ps1
```

Visit http://127.0.0.1:7860. The app binds to loopback and uses account sign-in by default. Set the administrator password before the first authenticated launch. The fixture and evaluation commands use the local demo account named `default`. Signed-in accounts have separate watchlists, reports and private files.

The development checkout has a verified NVDA research workspace. To reopen the saved report and two indexed filings in that checkout, set `$env:KH_APP_DATA_DIR = "$PWD\ktem_app_data\research-acceptance"` before the local demo launch. A fresh source archive can recreate the workspace from EDGAR using the steps below.

## Fresh installation

Install Git, uv and Python 3.10. From the root of the source checkout:

```powershell
uv sync --locked --python 3.10 --no-install-package llama-cpp-python
if (-not (Test-Path .env)) { Copy-Item .env.example .env }
# Edit .env to choose a chat provider and set the initial admin password.
.\scripts\run.ps1
```

The omitted package is Kotaemon's optional in-process llama.cpp provider, which requires a native Windows build when a matching wheel is unavailable. The application uses remote OpenAI-compatible chat or an external llama.cpp server.

For a fresh local-only install, start your own OpenAI-compatible server, set `LOCAL_CHAT_BASE_URL` to its `/v1` URL and set `LOCAL_CHAT_MODEL` to its served model name. Launch with `scripts/run.ps1`. The `-LocalModel` switch and `scripts/windows_preview.py` require the original local model files. The preloaded preview also needs the original research database.

In a restricted Windows workspace where editable wheel builds fail, install the locked dependencies in source mode. The launcher sets the two library directories on the Python import path.

```powershell
uv sync --locked --python 3.10 --no-install-workspace --no-install-package llama-cpp-python
.\scripts\run.ps1
```

On Linux/macOS, run `uv sync --locked --python 3.10` and `uv run --no-sync python app.py`. For a source-mode install, set `PYTHONPATH="$PWD/libs/kotaemon:$PWD/libs/ktem"` and run `.venv/bin/python app.py`.

## Models and SEC access

| Setting | Purpose |
|---|---|
| `DEEPSEEK_API_KEY` | Runtime chat credential. Enter it in your local environment or ignored .env file. |
| `DEEPSEEK_BASE_URL`, `DEEPSEEK_MODEL` | Defaults to `https://api.deepseek.com` and `deepseek-flash`. |
| `OPENAI_API_KEY`, `OPENAI_API_BASE`, `OPENAI_CHAT_MODEL` | Optional OpenAI provider through Kotaemon. The base URL defaults to `https://api.openai.com/v1` and the chat model to `gpt-4o-mini`. DeepSeek takes default chat precedence if configured. |
| `LOCAL_CHAT_BASE_URL`, `LOCAL_CHAT_MODEL` | Optional external OpenAI-compatible chat endpoint. For a local llama.cpp server set the URL to its `/v1` endpoint. |
| `FASTEMBED_MODEL`, `RERANKER_MODEL` | Independent local models. First use downloads their weights. |
| `SEC_USER_AGENT` | Your name or organization plus contact email. Public SEC data requires no API key. |

If you change the embedding model, configure a separate collection and reindex with the new model before searching. For OpenAI embeddings on a newly initialized data directory, set `KNOWLEDGEOPS_EMBEDDING_PROVIDER=openai` and `OPENAI_API_KEY`. For an existing collection, change the embedding selection in its configuration and rebuild that collection's vectors.

## NVDA research scenario

1. Open **Company Research**, search **NVDA**, add it to the watchlist and discover filings.
2. Select one 10-K and one 10-Q, then import. Full filings can take several minutes to index on a CPU. Repeat discovery to see new filings.
3. Refresh Company Facts under **Quarterly performance**. Start/end dates, USD, sources and derivations are shown with the figures.
4. Generate a report under **Research reports**, then reopen it from **Saved reports**. For filing Q&A in **AI Chat**, select the imported files under **Financial Research Demo**. Reload the page if a newly imported file does not appear in the selector.
5. For a non-financial use case, create a file collection in **Knowledge Base & Models → Knowledge Base**, restart to render it, and upload files in **Document Management**.

## Optional historical evaluation corpus

```powershell
.\.venv\Scripts\python.exe scripts\download_demo.py
$env:PYTHONPATH = "$PWD;$PWD\libs\kotaemon;$PWD\libs\ktem"
$env:KH_ACCESS_MODE = 'local'
.\.venv\Scripts\python.exe scripts\evaluate.py --output evaluation.json
```

Start a compatible model first or supply the DeepSeek key. Use `--index-only` to load the demo filings without generating answers. For an isolated trial set `KH_APP_DATA_DIR` to a fresh directory.

## Watchlist refresh job

Put `SEC_USER_AGENT` in the project’s local `.env` so a scheduled process reads it independently of the terminal. Add companies to the watchlist in the application first. Use the same application data directory and owner ID as the running workspace. The local demo owner is `default`. For a signed-in workspace, use the internal account ID.

```powershell
# Run once, refresh facts and import recent 10-K and 10-Q filings
.\scripts\run_sec_sync.ps1 -Owner default

# Optional on-demand retry and status
.\scripts\run_sec_sync.ps1 -Owner default -Force
.\scripts\run_sec_sync.ps1 -Owner default -Status

# Register an hourly task under the currently signed-in Windows account
.\scripts\register_sec_sync.ps1 -Owner default -EveryHours 1 -WhatIf
.\scripts\register_sec_sync.ps1 -Owner default -EveryHours 1
Get-ScheduledTaskInfo -TaskName 'KnowledgeOps AI SEC Sync'
```

Pass `-Include8K` to include 8-K or `-PerForm 16` to expand the default recent-filings window of eight per form. For the preloaded preview, add `-DataDir (Join-Path $PWD 'ktem_app_data\research-acceptance')` to both registration and manual commands. The interactive task runs when its Windows account is signed in. It skips overlapping scheduled instances and stores each company's last attempt, last success, failure count and next retry time in the configured database. A retry reuses completed import records. The application creates no schedule automatically.

[Windows ScheduledTasks trigger reference](https://learn.microsoft.com/en-us/powershell/module/scheduledtasks/new-scheduledtasktrigger?view=win10-ps)

## Phase 2 tests and evaluation

```powershell
$env:PYTHONPATH = "$PWD;$PWD\libs\kotaemon;$PWD\libs\ktem"
$env:KH_APP_DATA_DIR = "$PWD\ktem_app_data\phase2-tests"
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
```

To opt in to real SEC and DeepSeek HTTP tests, set `KNOWLEDGEOPS_LIVE_SEC=1` and/or `KNOWLEDGEOPS_LIVE_DEEPSEEK=1` and configure the corresponding local credentials. The DeepSeek checks send a small test passage and an intentional invalid-model request. The other tests use mocked responses.

For the 57-question evaluation, prepare the original three demo files with `scripts/download_demo.py`, choose a separate empty data directory, use the demo account, and configure the chat endpoint and SEC User-Agent.

```powershell
$env:KH_APP_DATA_DIR = "$PWD\ktem_app_data\phase2-benchmark"
$env:KH_ACCESS_MODE = 'local'
.\.venv\Scripts\python.exe scripts\evaluate.py --phase2 --output phase2-results.json
```

For an offline replay, pass `--sec-cache` pointing to a directory containing the two official HTML filings named in [the manifest](../demo/phase2-filings.json) and a captured NVIDIA Company Facts response named `nvda-facts.json`. Use `--split tuning` or `--split heldout` to run only one split. The evaluation file includes per-query ranks, timings, answer path, citations and provider errors.
