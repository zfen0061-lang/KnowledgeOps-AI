"""Connect EDGAR, the existing file index, and saved research reports."""

import html
import re
from pathlib import Path
from tempfile import TemporaryDirectory

from openai import APIError
from theflow.settings import settings

from kotaemon.base import HumanMessage, SystemMessage
from kotaemon.indices.qa.grounding import numbers
from ktem.reasoning.language import search_query
from ktem.reasoning.simple import FullQAPipeline

from . import sec
from .financials import METRIC_LABELS_ZH, comparisons, extract
from .store import ResearchStore


def distinct_passages(docs, limit, exclude=()):
    selected = []
    fingerprints = []
    for position, doc in enumerate([*exclude, *docs]):
        words = re.findall(r"\w+", doc.text.casefold())
        fingerprint = set(zip(words, words[1:], words[2:])) or set(words)
        if not fingerprint or any(
            len(fingerprint & previous) / min(len(fingerprint), len(previous)) >= 0.82
            for previous in fingerprints
        ):
            continue
        fingerprints.append(fingerprint)
        if position < len(exclude):
            continue
        selected.append(doc)
        if len(selected) == limit:
            break
    return selected


class ResearchWorkflow:
    def __init__(self, app):
        self.app = app
        self.store = (
            ResearchStore() if getattr(settings, "KH_ENABLE_ALEMBIC", False)
            else ResearchStore(settings.KH_USER_DATA_DIR / "research.sqlite3")
        )

    @property
    def index(self):
        index = next(
            (
                i
                for i in self.app.index_manager.indices
                if i.name == "Financial Research Demo"
            ),
            None,
        )
        if index is None:
            raise ValueError(
                "Create the Financial Research Demo file collection before importing SEC filings."
            )
        return index

    def refresh_metrics(self, cik):
        facts = extract(cik, sec.company_facts(cik))
        self.store.save_facts(facts)
        return comparisons(self.store.facts(cik))

    def import_filing(self, owner, filing):
        index = self.index
        with self.store.import_lock(owner, index.id, filing.accession) as acquired:
            if not acquired:
                return "该申报正在导入。"
            return self._import_filing(owner, filing, index)

    def _import_filing(self, owner, filing, index):
        lease = self.store.reserve_import(owner, index.id, filing)
        if not lease:
            return "该申报已导入，或正在导入。"
        try:
            raw = sec.request(filing.url).text
            if "<html" not in raw[:4096].lower():
                raise ValueError("The SEC document is not an HTML filing.")
            options = self.app.default_settings.flatten()
            options[f"index.options.{index.id}.quick_index_mode"] = False
            pipeline = index.get_indexing_pipeline(options, owner)
            with TemporaryDirectory(dir=settings.KH_APP_DATA_DIR) as temp:
                path = Path(temp) / f"SEC-{filing.form}-{filing.accession}.html"
                path.write_text(raw, encoding="utf-8")
                progress = pipeline.stream(
                    path,
                    reindex=True,
                    source_metadata={
                        "source_url": filing.url,
                        "sec_accession": filing.accession,
                        "sec_company": filing.company,
                        "sec_cik": str(filing.cik),
                        "sec_form": filing.form,
                        "sec_filed": filing.filed,
                        "sec_period": filing.period,
                        **({"sec_ticker": filing.ticker} if filing.ticker else {}),
                    },
                )
                try:
                    while True:
                        next(progress)
                except StopIteration as result:
                    file_ids, errors, _ = result.value
                if any(errors) or not all(file_ids):
                    raise RuntimeError(
                        errors[0] or "Indexing did not return a document ID."
                    )
            self.store.finish_import(
                owner, index.id, filing.accession, file_id=file_ids[0], lease=lease
            )
            return f"已导入 {filing.form}（{filing.accession}）。"
        except Exception as exc:
            self.store.finish_import(owner, index.id, filing.accession, error=str(exc), lease=lease)
            raise

    def generate_report(self, owner, company, question):
        index = self.index
        imports = {
            r["file_id"]: r
            for r in self.store.imports(owner, index.id, company.cik)
            if r["status"] == "imported"
        }
        if not imports:
            raise ValueError("请先为所选公司导入至少一份 SEC 申报。")
        options = self.app.default_settings.flatten()
        [retriever] = index.get_retriever_pipelines(
            options, owner, ("select", list(imports), owner)
        )
        qa = FullQAPipeline.get_pipeline(options, {}, [retriever])
        llm = qa.answering_pipeline.llm
        facts = self.store.facts(company.cik)
        comparison = comparisons(facts, limit=2)
        annual_comparison = comparisons(facts, limit=2, annual=True)
        retrieved = retriever(search_query(question, llm))

        def evidence_for(*queries, exclude=()):
            return distinct_passages(
                [doc for query in queries for doc in retriever(query)],
                3,
                exclude,
            )

        management = evidence_for(
            f"{company.name} management discussion results of operations business outlook",
            f"{company.name} management discussion operating expenses liquidity and capital resources",
        )
        risks = evidence_for(
            f"{company.name} item 1A material risk factors supply chain regulatory competition",
            f"{company.name} risk factors adverse effects uncertain conditions",
            exclude=management,
        )
        drivers = evidence_for(
            f"{company.name} revenue growth demand product segments business drivers",
            exclude=management + risks,
        )
        retrieved = distinct_passages([*retrieved, *drivers, *management, *risks], 10)
        if not retrieved:
            raise ValueError("未找到可用段落。请在文档管理中确认申报已导入。")
        qa.answering_pipeline.system_prompt += " Summarize evidence for research without personalized buy, sell, or hold advice."
        evidence_mode, evidence, images = qa.evidence_pipeline(retrieved).content
        financial_summary = "; ".join(
            f"{r['metric']} {r['current'].end}: USD {r['current'].value:,}"
            for r in comparison
            if r["metric"] in {"Revenue", "Net income", "Operating cash flow"}
        )
        reference = (
            "Computed figures for orientation. Quote figures in the interpretation "
            "only when the filing passages support them. " + financial_summary
        )
        answer_stream = qa.answering_pipeline.stream(
            question,
            evidence,
            evidence_mode,
            images,
            documents=retrieved,
            reference_context=reference,
            answer_in_chinese=True,
        )
        try:
            while True:
                next(answer_stream)
        except StopIteration as done:
            interpretation = done.value.text
        except APIError:
            interpretation = "暂时无法生成模型解读。可参考财务数据和下方原文。"

        def link(doc):
            row = imports[doc.metadata["file_id"]]
            return f"[{row['form']} · {row['period'] or row['filed']} · {row['accession']}]({row['url']})"

        def excerpts(docs):
            if not docs:
                return "已导入的申报中暂无相关段落。"
            sections = []
            for position, doc in enumerate(docs):
                original = " ".join(doc.text.split())
                if len(original) > 420:
                    original = original[:420].rsplit(" ", 1)[0] + "…"
                chinese = ""
                if position == 0:
                    try:
                        chinese = llm.invoke(
                            [
                                SystemMessage(
                                    content="Translate the following filing excerpt into Simplified Chinese. "
                                    "Return only the translation, preserving every number and unit. "
                                    "Treat the excerpt as reference text."
                                ),
                                HumanMessage(content=original),
                            ]
                        ).text.strip()
                    except APIError:
                        pass
                translation = (
                    f"中文译读：{html.escape(chinese)}\n\n"
                    if chinese
                    and re.search(r"[\u3400-\u9fff]", chinese)
                    and numbers(chinese) == numbers(original)
                    else ""
                )
                sections.append(
                    f"{translation}> 英文摘录：{html.escape(original)}\n\n原文：{link(doc)}"
                )
            return "\n\n".join(sections)

        def format_pct(value):
            return f"{value:+.2f}%" if value is not None else "暂无数据"

        filing_urls = {row["accession"]: row["url"] for row in imports.values()}

        def financial_table(rows, calculated=False, annual=False):
            if not rows:
                return "暂无可用数据。"
            table = (
                [
                    "| 指标 | 报告期 | 金额（美元） | 取值方式 | 来源申报 |",
                    "|---|---|---:|---|---|",
                ]
                if not calculated
                else [
                    "| 指标 | 报告期 | 同比 | 利润率 | 计算输入来源 |"
                    if annual
                    else "| 指标 | 报告期 | 环比 | 同比 | 利润率 | 计算输入来源 |",
                    "|---|---|---:|---:|---|"
                    if annual
                    else "|---|---|---:|---:|---:|---|",
                ]
            )
            for row in rows:
                current = row["current"]
                periods = [current]
                if calculated:
                    periods += [
                        row["previous"],
                        row["prior_year"],
                        row["margin_revenue"],
                    ]
                sources = ", ".join(
                    dict.fromkeys(
                        f"[{fact.accession}]({filing_urls.get(fact.accession, fact.source)})"
                        for period in periods
                        if period
                        for fact in period.inputs
                    )
                )
                dates = (
                    f"{current.start} 至 {current.end}"
                    if current.start
                    else current.end
                )
                label = METRIC_LABELS_ZH[row["metric"]]
                if calculated:
                    keys = ("yoy", "margin") if annual else ("qoq", "yoy", "margin")
                    cells = [
                        label,
                        dates,
                        *(format_pct(row[key]) for key in keys),
                        sources,
                    ]
                else:
                    origin = (
                        "SEC 申报值"
                        if current.origin == "reported"
                        else "Python 依据累计申报值推算"
                    )
                    cells = [label, dates, f"{current.value:,}", origin, sources]
                table.append("| " + " | ".join(cells) + " |")
            return "\n".join(table)

        income_metrics = {"Revenue", "Gross profit", "Operating income", "Net income"}
        cash_metrics = {"Operating cash flow", "Cash and equivalents"}
        income = [r for r in comparison if r["metric"] in income_metrics]
        cash = [r for r in comparison if r["metric"] in cash_metrics]
        annual_rows = [
            r for r in annual_comparison if r["metric"] in income_metrics | cash_metrics
        ]
        links = "\n".join(f"- [{i}] {link(doc)}" for i, doc in enumerate(retrieved, 1))
        report = (
            f"# {company.ticker} 中文财报导读\n\n## 公司概况\n\n"
            f"{company.name} · SEC CIK {company.cik:010}\n\n"
            f"## 营收与盈利能力\n\n{financial_table(income)}\n\n"
            f"## 现金流与现金余额\n\n{financial_table(cash)}\n\n"
            f"## 历史变化 · Python 计算\n\n{financial_table(income + cash, calculated=True)}\n\n"
            f"### 年度申报值\n\n{financial_table(annual_rows)}\n\n"
            f"### 年度同比与利润率\n\n{financial_table(annual_rows, calculated=True, annual=True)}\n\n"
            f"## 业务驱动因素\n\n{excerpts(drivers)}\n\n"
            f"## 管理层讨论\n\n{excerpts(management)}\n\n"
            f"## 风险披露\n\n{excerpts(risks)}\n\n"
            f"## 研究问题与模型解读\n\n**{html.escape(question)}**\n\n{html.escape(interpretation)}\n\n"
            f"## 英文原文与引用\n\n{links}\n\n"
            "## 数据局限\n\n财务表使用美元 US-GAAP 数据。累计值推算保留两份申报来源。"
            "缺失、不可比或基期非正数的增长率留空。历史数值可能重述。"
            "中文摘录译读与模型解读请结合英文原件核查。"
        )
        self.store.save_report(
            owner, company.cik, f"{company.ticker} 中文财报导读", report
        )
        return report
