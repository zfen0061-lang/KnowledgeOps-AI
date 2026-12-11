# KnowledgeOps AI 最终检索与发布验收

V3 实验验收另见 [V3 对照评测](EVALUATION.md#v3-experimental-retrieval) 和 [技术审计](V3-AUDIT.zh-CN.md)。下文保留原 MySQL 发布基线。

这轮保留 MySQL、Chroma、现有 Embedding 和 MiniLM 重排器，验证已有检索路径。语料沿用迁移后的五份公开 SEC 财报，包含 3,818 个原有检索片段。沿用 MySQL 基线记录中的英文查询和中文翻译结果。

## 调优集与失败诊断

只用原来的 15 道调优题选择方案，其中 12 道有可判定的目标证据。先查看已有基线失误，再对比英文查询过滤、指标短语和文件名加权、三档 Dense 与 Fulltext 融合权重，以及有无重排的组合。

| 调优题 | 基线问题 | 调优试验结果 |
| --- | --- | --- |
| A02 · Apple 净利润 | 已命中 Apple 文件，前五片段里缺少参考净利润值 | 给正文中的指标短语加权后，符合评分条件的片段排到第 5。 |
| A04 · Apple 研发费用 | 全文前两条都是 Microsoft，重复的研发术语压过了被问公司 | 轻量文件名加权和指标短语将目标片段带到第 5。 |
| M01 · Microsoft 营收 | Dense 命中第 3，原 Hybrid 的前五丢掉该片段 | 降低 Fulltext 权重后，Hybrid 在第 5 命中。 |
| N01 · NVIDIA FY2025 营收 | 全文前排混有另一份年度申报，未重排的 Hybrid 仍漏掉指定文件的数值 | Dense + 重排和原 Hybrid + 重排均在第 2 命中。 |
| M02 / N03 · 营业利润 / 数据中心收入 | 基线漏掉需同时满足文件和目标值的片段 | 已试组合均未进入前五。保留现有表格切片、金额和年度字段，按现有证据规则记录失败。 |

英文候选仍来自 MySQL FULLTEXT。新加权只在候选池内根据正文中可识别的指标短语和文件名中的公司线索调整顺序。提问末尾的显示单位可从英文关键词查询中排除，原文、元数据和引用保留原单位。数字和年份仍交给 MySQL 分词，评测也仍要求片段包含金标数字。中文 ngram 查询保持原路径。

### 冻结决定

| 路径 | 原方案调优命中 | 冻结方案调优命中 | 决定 |
| --- | ---: | ---: | --- |
| 纯全文 | 4/12 | 6/12 | 使用指标短语与文件名加权。单独清理查询词仅 2/12。 |
| Hybrid | 8/12 | 9/12 | Dense 权重 1.0，Fulltext 从 0.65 改为 0.35。Fulltext 权重 1.0 时为 7/12。 |
| Hybrid + 重排 | 9/12 | 9/12 | 保留原查询和 0.65 权重。并列试验中原方案延迟更低。 |
| Dense + 重排 | — | 9/12 | 固定对照，Dense 候选 50 条。Hybrid 重排候选上限保持 40 条。 |

先写入 [冻结配置](../demo/retrieval-release-freeze.json)，随后运行 42 道留出题。完整参数、排名和逐阶段耗时见 [15 道调优题原始结果](evaluation-retrieval-final-tuning.json)。

## 42 道留出题

36 道有目标证据的题参与 Recall@5 和 MRR@5，全体 42 题参与延迟统计。以下各行属于同一次 MySQL 8.4.13 复测。最终生产参数仍按调优集冻结结果使用。

| 方案 | 命中 | Recall@5 | MRR@5 | 检索端到端中位数 |
| --- | ---: | ---: | ---: | ---: |
| Dense | 10/36 | 27.8% | 0.194 | 261.7 ms |
| MySQL 全文原方案 | 7/36 | 19.4% | 0.141 | 161.5 ms |
| **全文 + 指标短语和文件名加权** | **11/36** | **30.6%** | **0.206** | 230.7 ms |
| Hybrid，Fulltext 0.65 | 11/36 | 30.6% | 0.247 | 280.8 ms |
| **Hybrid，Fulltext 0.35** | **11/36** | **30.6%** | **0.252** | 275.3 ms |
| Hybrid，Fulltext 1.00 | 11/36 | 30.6% | 0.247 | 278.3 ms |
| Hybrid，全文候选加权 | 10/36 | 27.8% | 0.242 | 320.1 ms |
| Dense + 重排 | 14/36 | 38.9% | 0.276 | 1,425.8 ms |
| **Hybrid + 重排，Fulltext 0.65** | **14/36** | **38.9%** | **0.276** | 1,220.2 ms |
| Hybrid + 重排，Fulltext 0.35 | 14/36 | 38.9% | 0.276 | 1,199.9 ms |

纯全文新增四个命中，分别是 H18、H20、H27 与 H28，涉及 NVIDIA 的年度净利润和营业利润，以及季度营业利润和净利润。未重排 Hybrid 的收益体现在名次，命中数与同次运行的原方案相同。旧报告中的 Hybrid 是 10/36，重跑原参数这次是 11/36，因此旧报告到本次的命中变化不能归因于权重调整。重排方案的 Recall@5 和 MRR@5 持平。 [42 道留出题原始结果](evaluation-retrieval-final-heldout.json) · [旧 MySQL 基线](evaluation-mysql-results.json)

## 性能与查询计划

| 路径 | Dense 查询 | 全文查询与取回 | RRF 融合 | 重排 | 检索端到端 |
| --- | ---: | ---: | ---: | ---: | ---: |
| Dense | 112.5 ms | — | — | — | 261.7 ms |
| 全文原方案 | — | 90.9 ms | — | — | 161.5 ms |
| 全文加权 | — | 159.9 ms | — | — | 230.7 ms |
| Hybrid 0.35 | 123.4 ms | 99.6 ms | 5.0 ms | — | 275.3 ms |
| Dense + 重排 | 110.1 ms | — | — | 1,137.9 ms | 1,425.8 ms |
| Hybrid 0.65 + 重排 | 124.5 ms | 100.3 ms | 5.0 ms | 931.4 ms | 1,220.2 ms |

每列是独立的中位数。Dense 与全文阶段可重叠，端到端另外包含范围查询、Embedding、片段取回和编排。当前留出回放的文档范围查询约 33 ms，Dense 片段取回约 3.2 ms，预热连接池 checkout 中位数为 0.056 ms。对实际 3,818 个候选 ID 的查询计划使用 `ft_document_body` FULLTEXT 索引，并由 `JSON_TABLE` 限定文档范围。未修改连接池参数、MySQL 分词长度、停用词或索引配置。

实测 MySQL 标准全文最短词长为 3，ngram 词长为 2。中文 substring 搜索由 MySQL 集成用例覆盖，留出题的中文问句复用原英文译文，本轮结果不量化中文原文语料质量。

### 复现检索数据

先把同一套 Phase 2 语料迁入测试 MySQL 库并复用 Chroma。执行时使用对应的 `KH_APP_DATA_DIR` 和 `DATABASE_URL`。脚本只读检索语料，测量期间不重新导入财报。

```powershell
$env:PYTHONPATH = "$PWD;$PWD\libs\ktem;$PWD\libs\kotaemon"
$env:KH_ACCESS_MODE = 'local'
.\.venv\Scripts\python.exe scripts\retrieval_acceptance.py --split tuning --output tuning.json
.\.venv\Scripts\python.exe scripts\retrieval_acceptance.py --split heldout --freeze demo\retrieval-release-freeze.json --output heldout.json
```

## 回归验收

- MySQL 8.4.13 集成测试 9 项通过。SQLite 兼容与应用测试 27 项通过。后者跳过了 9 个专用 MySQL 用例及 3 个外部实时用例。
- 用缓存的 SEC 官方响应验证 NVDA 公司搜索、申报发现、Company Facts 更新与 accession 重复导入。2026-07-26 季度收入为 96,221 百万美元，计算结果为环比 +17.90% 和同比 +105.85%。
- 本地 Qwen 通过 MySQL 和 Chroma 对新导入的测试文档回答 `09:30 UTC 【1】`，并显示对应文档引用。单次端到端问答耗时约 3.05 秒。结构化 SEC 问答返回原始 EDGAR 申报链接，单次端到端耗时约 3.34 秒。这两条只用于回归，未加入调优或留出集。
- 实际 HTTP 测试验证 MySQL 多用户登录、游客拒绝、鉴权事件及退出。数据测试覆盖按用户读取。历史工作区的 5 份研究报告从 SQLite 迁入并通过回读核对。
- 历史 SEC HTML 片段的本地预览仍会遇到旧临时路径告警。上述回归核对了片段和 SEC 原文 URL。实时 SEC 调用和付费模型调用未作为本轮验收条件。

## Docker 与发布审查

| 检查 | 结果 |
| --- | --- |
| Docker Compose | `docker compose config --quiet` 通过。当前 Docker Desktop Linux 守护进程无法连接，容器启动、容器健康检查和容器内应用连接未验证。 |
| 密钥和本地数据 | 扫描 478 个发布候选文件，未发现符合常见格式的明文 API 密钥、数据库文件或 Polaris 私有内容。核对了 `.env` 和本地应用数据目录的忽略规则。 |
| Git 远程 | `origin` 仍指向 `Cinnamon/kotaemon`，自有仓库地址尚未配置。上游自动发布工作流仍在仓库中。未执行推送。 |
| 许可证与文档 | `LICENSE.txt` 与当前上游基线一致。README 保留 Kotaemon 来源和许可证说明，并链接实际评测。[中文 MySQL 安装、备份与迁移](MYSQL.zh-CN.md) |
