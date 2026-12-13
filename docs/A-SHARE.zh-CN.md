# A 股财报接入入门

## 当前接入

见[公司研究使用说明](COMPANY-RESEARCH.zh-CN.md)。搜索读取巨潮资讯的 szse_stock.json 目录，按 A 股类别和交易所代码过滤。目录可能包含旧代码、退市代码，不能用来统计当前上市数。结构化报表通过东方财富网页数据接口 RPT_F10_FINANCE_MAINFINADATA 按证券查询最近 40 期，取人民币累计营业收入 OPERATE_INCOME_PK、归母净利润 PARENTNETPROFIT 和经营活动现金流量净额 NETCASH_OPERATE_PK。财务卡链接指向数据提供方的分析页。公告列表使用东方财富公告接口，按公告编号去重。网页接口不保证稳定，正式部署前应核实数据使用和分发授权。

工作区 user_data/market-cache 中保存公开数据缓存，目录有效期一天，报表六小时。手动刷新和公告检查会重新请求，失败且存在缓存时标出缓存时间。跟踪列表与已读标记在 private 目录按用户分别保存，部署时需持久化该目录并限制文件访问。缓存只保存最近一次返回，不适用于时点回测。下文的 Tushare 示例为后续可选方案。

## 三类数据

| 数据 | 用途 | 来源 |
| --- | --- | --- |
| 公司目录 | 根据简称、代码和交易所找到公司，保存上市与退市状态 | 交易所名单，或有权限的 Tushare `stock_basic` |
| 财报与公告原文 | 供 RAG 检索表格、管理层讨论和风险，并保留引用 | 巨潮资讯、上市公司和交易所披露，批量查询可评估深证信数据服务 |
| 结构化财务数据 | 按公司、期间、报表口径取数和计算同比 | 获得授权的结构化数据服务，例如 Tushare 的利润表和现金流量表，再与官方文件核对 |

用交易所加证券代码标识证券。跨市场比较时，另存公司身份。代码字段保存为字符串，保留 `002594` 的前导零。公告记录至少包括报告期、类型、披露日期、公告 ID、原始链接、版本或文件哈希。财务观测额外保存合并或母公司口径、币种、单位与出处。单季和累计值分开保存。

[巨潮资讯](https://www.cninfo.com.cn/new/index) · [深证信数据服务](https://webapi.cninfo.com.cn/) · [Tushare 股票列表](https://tushare.pro/document/2?doc_id=25) · [利润表](https://tushare.pro/document/2?doc_id=33) · [现金流量表](https://tushare.pro/document/2?doc_id=44)

取得相应接口权限后，Tushare 可以先取一次当前上市股票目录，再按股票和报告期读取财务报表。以下是接口调用示例，凭据从部署环境的 `TUSHARE_TOKEN` 读取。

```python
import os
import tushare as ts

pro = ts.pro_api(os.environ["TUSHARE_TOKEN"])
directory = pro.stock_basic(
    list_status="L", fields="ts_code,symbol,name,exchange,list_date",
)
income = pro.income(
    ts_code="600519.SH", period="20251231",
    fields="ts_code,ann_date,f_ann_date,end_date,report_type,revenue,n_income_attr_p",
)
```

先核对报表版本、合并口径和字段定义，再保存金额。全市场按报告期获取时，利润表和现金流量表另有批量权限。试点从原始 PDF 验证证据链，以上调用示例尚未使用账户 Token 跑通。

## 数据怎样进知识库

目前的美股流程从 SEC 取公司目录、申报元数据和原始文件，再把内容送入 Kotaemon。A 股可以复用同一个索引流程。PDF 原件留在应用存储，文档切块进入 MySQL FULLTEXT 与 Chroma。用户提问时，先按公司和报告期挑选文件，再检索相关原文。精确金额和同比由结构化数据与 Python 计算，解释和引用由问答流程组织。

全市场可以先同步公司目录。第二步按公告日期补齐定期报告清单。首次导入可以从关注名单与最近完整财年开始，按需下载其他公司的报告。增量更新按上次成功的同步时间加一个重叠窗口查询，用公告 ID 和文件哈希去重，更正公告保留原版本。保存未入库、解析失败和索引完成等状态，便于补录。公开演示前核对数据服务的显示和分发权限。 [SEC API](https://www.sec.gov/search-filings/edgar-application-programming-interfaces) · [Tushare 数据服务协议](https://tushare.pro/document/1?doc_id=409)

以 5,500 家公司、每家每年四份定期报告估算，三年约 66,000 份原始报告。目录和公告清单可以先覆盖全市场，正文分批索引。这样用户能搜到公司，并清楚知道该份财报是否已经可问答。

## 按公司导入

通过「财报原文与问答」按需读取巨潮资讯定期报告，支持公司级检索。索引前校验证券代码、机构标识、公告编号、来源域名和 PDF 文件头。文件哈希标识本次下载版本，不能替代发行人签名。导入后在文件索引的 Source.note 保存发行人和来源元数据。没有批量复制全市场 PDF。以下两个固定样本是保留的离线复现入口。

## 本地试点

在已安装 KnowledgeOps AI 的仓库根目录，下载试点所用的两份 2025 年年报摘要。脚本校验 PDF 和固定的 SHA-256，文件位于已忽略的 `demo/downloads/a-share/`。

```powershell
.\.venv\Scripts\python.exe scripts/import_a_share_demo.py --download-only
```

应用里可直接把 PDF 上传到一个单独的 A 股知识库。需要保留公告 ID 和原件链接时，先在隔离的本地工作区创建名为「A股研究」的文件知识库，再用带元数据的导入方式。

```powershell
$env:KH_ACCESS_MODE = 'local'
.\.venv\Scripts\python.exe scripts/import_a_share_demo.py --collection "A股研究"
```

导入使用该工作区当前配置的数据库和应用数据目录。重复执行会复用同一报告的文件 ID。这个试点处理清单里的两份报告。全市场公告发现、结构化财务数据 API 和定时同步是后续接入项。

本地个人模式下，打开「公司研究 → A 股 → 原文问答 · 本地试点」，选择公司与知识库，点「问这家公司 · 继续财报对话」。入口按当前用户和 PDF 的 SHA-256 匹配已导入样本。同一家公司在不同知识库中分别保存对话。移除原文件后仍可从聊天历史查看记录，重新导入后才能继续提问。普通聊天与公司对话相互独立。

在 MySQL 8.4.13 隔离实例中复测，两轮导入后仍为两份文件。本次索引有 286 个片段。对两份文件一起做中文全文检索时，贵州茅台的营收证据排第 2，位于 PDF 第 4 页。比亚迪的证据排第 4，位于 PDF 第 2 页。早期一次运行有 302 个片段，排名分别为第 2 和第 1。两次索引不同，不能据此推断质量变化。

单家公司对话另行验证了前五条结果的公司范围、营收证据以及切换市场后历史和原文链接的恢复。保存的是测试回答，未验证大模型生成质量。两个问题只作功能检查。

如果要发到 GitHub，发布导入代码、样本清单和说明文档。原始 PDF 缓存、数据库、向量索引和 API 密钥保存在部署环境。由使用者在本地按链接获取公开原件。

[样本清单](../demo/a-share-filings.json) · [导入脚本](../scripts/import_a_share_demo.py) · [贵州茅台公告](https://static.cninfo.com.cn/finalpage/2026-04-17/1225114731.PDF) · [比亚迪公告](https://static.cninfo.com.cn/finalpage/2026-03-28/1225045350.PDF)
