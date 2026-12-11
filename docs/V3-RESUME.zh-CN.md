# KnowledgeOps AI V3 简历数据摘要

**项目名称**　KnowledgeOps AI｜SEC 财报研究与证据问答平台

**角色**　项目主导，负责产品方向、SEC 研究流程、检索优化与评测。

**技术栈**　Python、Kotaemon、MySQL 8.4 FULLTEXT、SQLAlchemy、Alembic、Chroma、FastEmbed、SEC EDGAR。

**可用于简历的表述**

- 主导 SEC 财报研究平台开发，打通公司搜索、10-K／10-Q 导入、Company Facts 核对、同比环比计算和带原文引用的中文问答。
- 实现财务表格行级索引、按文件权限扩展父级证据，以及保留候选名次和耗时的检索诊断。42 道旧题回放中，V3 使有答案题的前五证据命中率从 **88.9% 提升至 94.4%**（32/36 → 34/36），MRR@5 从 **0.661 提升至 0.778**。
- 完成 SQLite 到 MySQL 8 的业务数据迁移和全文检索适配，复用 Chroma 向量索引，通过 **10 项真实 MySQL 集成测试**。冻结覆盖 32 家公司的 150 道 FinanceBench 题，按公司和证据文件划分评测集。

**面试口径**

旧题回放中表格行让两道题的证据进入了前五。五家新公司的 24 题试跑中，两版均命中 11/24，因此保留现有默认检索。把重排候选从 40 减到 20 时，旧题中位重排耗时由 910 ms 降至 414 ms，同时丢失两道前五命中。中文补充集中，两版均未给出 6 道精确金额题的正确答案，并正确拒答了 4 道无答案题。下一步优先解决 Company Facts 未覆盖的指标取值，并用尚未查看的独立题验证。

[GitHub 项目](https://github.com/zfen0061-lang/KnowledgeOps-AI) · [实验和局限](EVALUATION.md#v3-experimental-retrieval) · [技术审计](V3-AUDIT.zh-CN.md)
