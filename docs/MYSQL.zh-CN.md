# MySQL 8 安装与迁移

正式运行使用 MySQL 8。用户、聊天记录、设置、文档索引和 SEC 研究记录由 SQLAlchemy 与 SQLModel 管理。检索片段使用 MySQL FULLTEXT，Chroma 继续保存向量。上传原件仍保存在文件存储目录。

```mermaid
flowchart LR
    U[浏览器] --> G[Gradio 与访问模式]
    G --> S[SQLAlchemy 与 SQLModel]
    A[Alembic] --> M[(MySQL 8)]
    S --> M
    G --> R[Kotaemon RAG]
    R --> T[MySQL FULLTEXT]
    T --> M
    R --> C[(Chroma 向量)]
    R --> F[本地文件与缓存]
    G --> E[SEC 研究与同步]
    E --> S
```

## Windows 从空库启动

1. 打开 Docker Desktop，确认 `docker version` 返回 Server 版本。安装 Python 3.10 与 uv。
2. 在仓库根目录执行以下命令。已有 `.env` 时直接编辑。

```powershell
if (-not (Test-Path .env)) { Copy-Item .env.example .env }
notepad .env
```

在 `.env` 填入独立的应用密码和 root 密码。MySQL 账号默认叫 `knowledgeops`。把应用密码做 URL 编码后填入 `DATABASE_URL`。例如密码中的 `@` 写成 `%40`。在 `.env` 选择 `KH_ACCESS_MODE=local` 或 `KH_ACCESS_MODE=multiuser`。多用户首次从空库启动时，填写 `KH_FEATURE_USER_MANAGEMENT_PASSWORD`。按需填写模型和 SEC 配置。

```dotenv
KH_DATABASE_BACKEND=mysql
DATABASE_URL=mysql+pymysql://knowledgeops:URL_ENCODED_PASSWORD@127.0.0.1:3306/knowledgeops?charset=utf8mb4
MYSQL_FULLTEXT_PARSER=ngram
```

```powershell
docker compose up -d --wait mysql
uv sync --locked --python 3.10 --no-install-package llama-cpp-python
$env:PYTHONPATH = "$PWD;$PWD\libs\ktem;$PWD\libs\kotaemon"
.\.venv\Scripts\python.exe -m alembic upgrade head
.\.venv\Scripts\python.exe -m alembic current
.\scripts\run.ps1
```

打开 [本地 KnowledgeOps AI](http://127.0.0.1:7860)。如果 3306 已占用，在 `.env` 改 `MYSQL_HOST_PORT`，并同步改本机 `DATABASE_URL` 的端口。MySQL Docker 数据卷会保留数据库记录。镜像初始化变量只在新卷第一次初始化时创建账号。

也可用现成的 MySQL Community Server 8.0 或 8.4。创建 `utf8mb4` 数据库和专用账号，给该账号当前 schema 所需 DDL 与数据操作权限，填写对应的 `DATABASE_URL` 后从 Alembic 命令开始运行。

可选的容器应用由 `docker compose --profile app up -d --build` 启动。配置 `COMPOSE_DATABASE_URL`，把连接主机改成 `mysql`。容器入口在 MySQL 健康后运行 Alembic。Windows 本机个人模式优先使用前面的宿主机命令，因为该模式仅监听进程所在机器的 loopback。

## 保留 SQLite 历史数据

1. 停止应用、导入任务和 SEC 同步，关闭会写入 Chroma 的进程。在开始前备份整个旧数据目录，包含 `user_data/sql.db`、`research.sqlite3`、`docstore`、`vectorstore` 和 `files`。如目录存在 SQLite 的 WAL 或 SHM 文件，一并保留。用新 MySQL schema 做切换验证。
2. 在仓库根目录运行以下 PowerShell 命令。示例用已有盘上的数据路径，旧数据路径以你启动应用时的 `KH_APP_DATA_DIR` 为准。

```powershell
$sourceData = (Resolve-Path .\ktem_app_data\platform).Path
$backup = Join-Path (Split-Path $sourceData -Parent) ("sqlite-backup-" + (Get-Date -Format yyyyMMdd-HHmmss))
Copy-Item -LiteralPath $sourceData -Destination $backup -Recurse
$env:PYTHONPATH = "$PWD;$PWD\libs\ktem;$PWD\libs\kotaemon"
.\.venv\Scripts\python.exe -m alembic upgrade head
.\.venv\Scripts\python.exe scripts\migrate_sqlite_to_mysql.py --source-data $backup --report migration-report.json
```

脚本以只读方式打开 SQLite，把主库、研究表和 SQLite FTS 片段迁移到 MySQL。它核对逐行回读结果，并检查文件索引中的片段 ID。未变更的数据可用同一命令重复迁移，冲突会终止并回滚数据写入。MySQL 建表属于独立的 DDL 操作。

让应用继续使用原来的 `KH_APP_DATA_DIR`，或将备份中的 `user_data/files` 和 `user_data/vectorstore` 复制到新数据目录中同名位置。保留原 collection ID、文档 ID 和 Chroma 文件即可复用向量。迁移脚本无需下载财报。首次切换后请在两个独立账号中检查文档、会话及报告。

旧免登录工作区归属 `default`。继续使用 `local` 模式可以直接查看这些资料。如果要切换到多用户模式，请在空的 MySQL 目标库执行 Alembic 后，先用以下命令创建接收账号，再在**第一次**迁移时添加 `--assign-default-to researcher`。其他旧账号的所有权会保留。

```powershell
.\.venv\Scripts\python.exe -c "from getpass import getpass; from ktem.pages.resources.user import create_user; create_user('researcher', getpass('Researcher password: '), is_admin=False)"
.\.venv\Scripts\python.exe scripts\migrate_sqlite_to_mysql.py --source-data $backup --assign-default-to researcher --report migration-report.json
```

## 访问模式

| `KH_ACCESS_MODE` | 行为 |
| --- | --- |
| `local` | 仅监听 127.0.0.1，免登录。现有单用户数据使用 `default` 身份。 |
| `public_demo` | 使用独立 `DEMO_DATABASE_URL` 和 `KH_DEMO_DATA_DIR`。仅查询预置的 Financial Research Demo 和明确指定的演示所有者。没有用户上传控件，使用限长全文检索与队列限制，模型与后台设置均不开放。 |
| `multiuser` | 每个账号单独登录。请求在服务端绑定已登录身份，文档、聊天、设置、研究数据按所有者收窄，模型与用户管理操作需要管理员权限。共享部署关闭全局文件缓存导出。 |

预置公开演示时，在独立库和目录中导入允许公开的数据，关闭该写入实例，再以 `public_demo` 启动。演示从 `default` 所有者读取，或显式配置 `KH_PUBLIC_DEMO_OWNER`。保留旧的一键预览时可以明确使用 `KH_DATABASE_BACKEND=sqlite`，该选项用于原数据兼容与本地开发。

## 全文检索

英文查询使用 MySQL InnoDB 标准 FULLTEXT。启用 `MYSQL_FULLTEXT_PARSER=ngram` 后，含中日韩字符的查询选择 ngram 索引，两套索引保留。中文索引检索含中文的片段。中文问题查找英文财报仍依赖原来的查询翻译和向量检索。全文排序受 MySQL 索引统计、停用词和服务器设置影响。 [MySQL ngram 文档](https://dev.mysql.com/doc/refman/8.0/en/fulltext-search-ngram.html)

## 集成测试

使用一个专门创建的空 MySQL schema，填入该测试库的连接信息。

```powershell
$env:KNOWLEDGEOPS_MYSQL_INTEGRATION = '1'
.\.venv\Scripts\python.exe -m unittest discover -s tests -p test_mysql.py -v
```

正式启动前执行 `alembic current` 核对版本。测试库连接凭据、数据库卷和文件存储备份应留在本机。

[实际 MySQL 测试与 57 题检索结果](MYSQL-INTEGRATION.md)
