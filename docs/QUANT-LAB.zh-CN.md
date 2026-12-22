# 独立量化研究项目交接单

## 可以直接发给新 Codex 的任务

请在 KnowledgeOps-AI 同级新建独立目录 Quant-Lab，若目录存在先检查，不覆盖现有内容。以 A 股日频回测验证为第一目标。只读参考 KnowledgeOps-AI 的 scripts/review_nav.py、scripts/verify_nav_backtrader.py、libs/ktem/ktem/research/risk.py、lab.py、history.py 和 portfolio.py。独立虚拟环境，先接文件，不部署服务，不读取主项目 .env，不上传私有数据，不实盘下单。先跑通以下验收，再研究新模型。

1. 从策略实验室导出一份 knowledgeops.nav.v1 JSON。用独立程序读取，检查日期严格递增、三条曲线等长、数值正且有限、初始本金归一为 1。格式错误明确拒绝，不填零。复现期末净值、最大回撤、最长低于前高、最差连续五条记录及恢复日。用 Backtrader 交叉核对前两项。给出输入文件摘要、引擎版本与差异表。
2. 独立复算交易。设计 version 2 独立实验清单，记录标的、复权、时间范围、数据版本、交易日历、预热窗口、策略参数、费用与滑点、调仓规则、基准和成交清单。行情通过授权本地数据文件传入。先做双均线，再做 MACD。收盘确认，下一可成交日开盘执行。信号、委托、成交分别记录。设置兼容现有模拟器和 A 股约束两个模式，明确停牌、涨跌停、整手、T+1 与费用规则，数据缺失时报告无法核验。逐笔比对，定位第一笔偏差。禁止用当前成分股回填历史。
3. 研究市场状态与风险控制。先固定无风控基线、期初固定现金比例基线。之后单独试验基于过去波动率和历史高点回撤的仓位上限，明确降仓与恢复规则，用当天收盘后已知的信息生成次日指令。不能直接缩放已产生的收益模拟动态交易。加入交易成本、延迟成交和极端跳空压力测试。按时间拆开发、验证和最终留出区间，保留全部实验，报告回撤、收益、换手和持仓变化。不得用已看过的 2007–2025 样例宣称独立验证。
4. 输出只读结果包，包含版本、输入摘要、指标、逐笔差异、风险说明和原始数据时间。由主项目另行实现导入及展示。暂不共享数据库、用户、模型密钥和下载任务。未经授权不向 GitHub 推送。

## 主项目中已经能用的部分

策略实验室 → 单标的或组合回测 → 查看风险及导出净值。仅在期初把资金分为策略与零收益现金两部分，不再平衡。策略资金比例为 w 时，组合净值等于 1 + w × (策略净值 − 1)。最大回撤按历史最高净值计算，含初始本金。最长低于前高与最大回撤可能发生在不同期间。交易日数以有效收盘记录为准。最差五日以窗口前一条收盘为基准，第一组以期初本金为基准。没有恢复的回撤明确显示未恢复。

导出字段为 schema、dates、strategy、hold、benchmark。三条序列是净值，不是涨跌幅。导出始终使用完整回测的原策略，界面缩放和现金比例选择不会改写文件。文件仍会暴露收益轨迹，仅在本机保留。v1 不包含原始行情、参数、交易和公司信息，不能重建信号。

在 KnowledgeOps-AI 根目录执行，文件路径替换为实际导出路径。

```powershell
$nav = "C:\path\experiment.json"
.\.venv\Scripts\python.exe scripts\review_nav.py $nav
py -3.10 -m venv ..\quant-check-env
..\quant-check-env\Scripts\python.exe -m pip install backtrader==1.9.78.123
..\quant-check-env\Scripts\python.exe scripts\verify_nav_backtrader.py $nav
```

验证脚本构造期初为 1 的虚拟净值标的，使用 Backtrader 自带回撤分析器，仅复核净值统计。主项目不导入 Backtrader，也没有把第三方策略源码打包进应用。

## 参考项目

- [Backtrader](https://github.com/mementum/backtrader) 已在独立验证环境试用。下阶段用于事件驱动对照。
- [RQAlpha](https://github.com/ricequant/rqalpha) 用于比较 A 股市场规则，接入前查阅其 [授权范围](https://github.com/ricequant/rqalpha/blob/master/LICENSE)。
- [VeighNa CTA](https://github.com/vnpy/vnpy_ctastrategy) 供研究事件、委托和回测的分层。当前不需要经纪商连接。
- [VectorBT](https://github.com/polakowo/vectorbt) 用于后续批量参数实验，保留多重试验记录，事先冻结评估集。
- [Qlib](https://github.com/microsoft/qlib) 用于研究因子、训练与验证。优先补齐公告可见时间、历史股票池和退市记录。
- [LEAN](https://github.com/QuantConnect/Lean) 作为未来跨市场引擎候选。先避免多个执行引擎并行维护。

## 视频观点的可验证转化

[频道公开目录](https://youtube.observe.tw/channels/3624/videos)能确认视频主题。截图没有显示全部系数，也不能证明图表是频道作者的原始模型。把结构、拥挤、回撤、仓位分开做可证伪的实验。优先收集逐日市场上涨家数占比、成交额集中度、连板分布、波动率和交易成本。每个观测记录所属日、可见时间、覆盖率和来源。没有当时可见的数据时不提供历史评分。暂不启用凯利仓位或把宏观叙事转成自动买卖信号。
