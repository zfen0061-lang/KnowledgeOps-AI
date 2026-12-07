# MySQL 8 Integration Report

The integration run used Oracle MySQL Community Server **8.4.13** on Windows, PyMySQL and the application’s non-root account. Separate disposable schemas held the integration tests and retrieval replay. The Docker Compose configuration was checked locally. The Docker daemon was unavailable, so container startup remains unverified.

## Verified database behavior

- Alembic upgraded an empty database through revisions `0001` and `0002`. The schema contains the SQLModel application tables, model registries, research tables, and MySQL FULLTEXT storage.
- Application HTTP smoke checks exercised guest rejection, invalid credentials, valid credentials, an authenticated Gradio event and logout against MySQL. Database tests checked SQLModel UTF-8 JSON, separate user identities and account-scoped reads.
- Nine tests passed against MySQL. The database suite covered watchlist create/read/delete, accession claims and expiry, stale worker exclusion, preservation of 64-bit financial figures, report visibility, SEC synchronization status, transaction rollback, batch readback, repeat migration and the DocumentStore operations.
- The five-filing Phase 2 corpus migrated twice with identical verified source counts. It retained **5 file records, 7,636 index relationships, 3,818 chunks, 1,751 SEC fact observations and 2 filing imports**. Each transferred row was read back and compared.
- A separate migration of the existing NVIDIA workspace read back **4 conversations, 5 research reports, 1 watchlist row, 2 filing imports, 1,751 fact observations and 1,985 chunks**. Its SQLite data had no login accounts or SEC sync status rows. Those table paths were exercised using integration fixtures.
- The retrieval replay used the pre-existing Chroma and file directories copied to an isolated workspace. None of the five filings needed another download or embedding run.

## Retrieval evaluation

All 57 Phase 2 prompts ran through dense, native MySQL FULLTEXT, hybrid and hybrid plus cross-encoder. The replay retained the prior translated queries, corpus, Top-K, relevance labels and embeddings. It measured retrieval only. The figures below cover the 42 held-out prompts, including 36 answerable prompts. [MySQL raw results](evaluation-mysql-results.json) · [SQLite baseline raw results](evaluation-phase2-results.json)

| Mode | SQLite Recall@5 | MySQL Recall@5 | SQLite MRR@5 | MySQL MRR@5 | SQLite median ms | MySQL median ms |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Dense | 27.8% | 27.8% | 0.194 | 0.194 | 316.0 | 274.2 |
| Lexical (SQLite BM25 or MySQL FULLTEXT) | 38.9% | 19.4% | 0.236 | 0.155 | 91.8 | 167.1 |
| Hybrid | 44.4% | 27.8% | 0.319 | 0.242 | 298.2 | 290.6 |
| Hybrid + cross-encoder | 38.9% | 38.9% | 0.276 | 0.276 | 1,177.0 | 1,395.7 |

MySQL's measured lexical baseline returned fewer qualifying top-five chunks than SQLite FTS5. Hybrid without the cross-encoder also returned fewer. The reranked results reached the same Recall@5 and MRR@5 as the SQLite baseline on both splits. Latency reflects the measured workstation and run. The raw outputs preserve the per-query ranks, chunk identifiers and durations.

The suite exercised Chinese ngram lookup with an unsegmented Chinese source and kept the English SEC benchmark on the standard index. With ngram enabled, `营业收入` matched the relevant substring. This fixture does not establish Chinese financial retrieval quality. Chinese-to-English document lookup still uses the existing query translation and embedding path.

## Scope

Answer-generation metrics were not remeasured in the retrieval replay. MySQL 8.4.13 is the tested server version. A separate seeded MySQL demo built with an isolated schema, read-only SEC search and the published report picker. Public search uses lexical retrieval only. Shared deployments restrict the original shared cache export path. Run the Docker Compose startup and public deployment checks in the destination environment before opening the service to users.

[Windows setup, architecture diagram and data migration](MYSQL.zh-CN.md)

## Source map

| Area | Main files changed |
| --- | --- |
| Connection and model schema | [`flowsettings.py`](../flowsettings.py), [`db/engine.py`](../libs/ktem/ktem/db/engine.py), [`db/base_models.py`](../libs/ktem/ktem/db/base_models.py), [`db/models.py`](../libs/ktem/ktem/db/models.py), [`db/schema.py`](../libs/ktem/ktem/db/schema.py), [`index/file/schema.py`](../libs/ktem/ktem/index/file/schema.py) and the four model/MCP registry table definitions |
| Research data and synchronization | [`research/schema.py`](../libs/ktem/ktem/research/schema.py), [`research/store.py`](../libs/ktem/ktem/research/store.py), [`db/upsert.py`](../libs/ktem/ktem/db/upsert.py), [`research/workflow.py`](../libs/ktem/ktem/research/workflow.py), [`research/qa.py`](../libs/ktem/ktem/research/qa.py), [`scripts/sync_filings.py`](../scripts/sync_filings.py) |
| Full-text and file ownership | [`mysql_fulltext.py`](../libs/kotaemon/kotaemon/storages/docstores/mysql_fulltext.py), [`components.py`](../libs/ktem/ktem/components.py), [`index/file/index.py`](../libs/ktem/ktem/index/file/index.py), [`index/file/pipelines.py`](../libs/ktem/ktem/index/file/pipelines.py), [`index/file/ui.py`](../libs/ktem/ktem/index/file/ui.py) |
| Access modes | [`app.py`](../app.py), [`ktem/app.py`](../libs/ktem/ktem/app.py), [`db/access.py`](../libs/ktem/ktem/db/access.py), [`pages/login.py`](../libs/ktem/ktem/pages/login.py), [`pages/public_demo.py`](../libs/ktem/ktem/pages/public_demo.py), [`pages/settings.py`](../libs/ktem/ktem/pages/settings.py) and the resource administration page |
| Migration and deployment | [`alembic.ini`](../alembic.ini), [migration revisions](../migrations/versions), [`migrate_sqlite_to_mysql.py`](../scripts/migrate_sqlite_to_mysql.py), [`docker-compose.yml`](../docker-compose.yml), [`.env.example`](../.env.example), [`pyproject.toml`](../pyproject.toml), [`uv.lock`](../uv.lock), and the Windows launch scripts |
| Test and evaluation | [`tests/test_mysql.py`](../tests/test_mysql.py), [`scripts/evaluate.py`](../scripts/evaluate.py), [raw MySQL results](evaluation-mysql-results.json) |
