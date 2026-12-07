"""Answer exact, single-period fact lookups from verified SEC observations."""

import re
from datetime import date
from decimal import Decimal
from pathlib import Path

from theflow.settings import settings

from .financials import METRIC_LABELS_ZH, POINT_IN_TIME, annuals, quarters
from .store import ResearchStore

METRIC_PATTERNS = {
    "Revenue": r"营业收入|总营收|营收|\b(?:revenue|net sales)\b",
    "Gross profit": r"毛利润|毛利额|\bgross (?:profit|margin)\b",
    "Operating income": r"营业利润|经营利润|\b(?:operating income|income from operations)\b",
    "Net income": r"净利润|净收益|\bnet (?:income|earnings|profit)\b",
    "Operating cash flow": r"经营活动现金流|经营现金流|\b(?:operating cash flow|cash flow from operations|cash.*from operating activities)\b",
    "Assets": r"总资产|\btotal assets\b",
    "Liabilities": r"总负债|\btotal liabilities\b",
    "Cash and equivalents": r"现金及现金等价物|现金和现金等价物|\bcash and cash equivalents\b",
}


def find_company_fact(question, docs):
    if not re.search(r"多少|什么数值|什么金额|\b(?:what|how much)\b", question, re.I):
        return None
    if re.search(
        r"递延|分部|数据中心|指引|预测|预计|增长|同比|环比|利润率|变化|差额|"
        r"\b(?:deferred|segment|data cent(?:er|re)|forecast|guidance|expected|growth|"
        r"change|compared|versus|percent|margin|services|gaming|product|geographic)\b|%",
        question,
        re.I,
    ):
        return None
    metrics = [
        metric
        for metric, pattern in METRIC_PATTERNS.items()
        if re.search(pattern, question, re.I)
    ]
    dates = re.findall(
        r"(20\d{2})\s*[年/-]\s*(\d{1,2})\s*[月/-]\s*(\d{1,2})\s*日?", question
    )
    sec_docs = [doc for doc in docs if doc.metadata.get("sec_cik")]
    companies = {doc.metadata["sec_cik"] for doc in sec_docs}
    if len(metrics) != 1 or len(dates) != 1 or len(companies) != 1:
        return None
    names = {
        re.split(r"[\s,]+", doc.metadata.get("sec_company", "").strip().casefold())[0]
        for doc in sec_docs
    } - {""}
    if not any(
        re.search(rf"(?<![a-z]){re.escape(name)}(?![a-z])", question, re.I)
        for name in names
    ):
        return None
    try:
        cik = int(companies.pop())
        period_end = date(*map(int, dates[0])).isoformat()
    except ValueError:
        return None
    database = Path(settings.KH_USER_DATA_DIR) / "research.sqlite3"
    mysql = getattr(settings, "KH_ENABLE_ALEMBIC", False)
    if not mysql and not database.is_file():
        return None
    metric = metrics[0]
    annual = bool(
        re.search(r"全年|年度|\b(?:full year|annual|year ended)\b", question, re.I)
    )
    quarter = bool(re.search(r"季度|单季|\bquarter(?:ly)?\b", question, re.I))
    if metric not in POINT_IN_TIME and (annual == quarter):
        return None
    urls = {
        doc.metadata["sec_accession"]: doc.metadata["source_url"]
        for doc in sec_docs
        if doc.metadata.get("sec_accession")
        and doc.metadata.get("source_url", "").startswith(
            "https://www.sec.gov/Archives/edgar/data/"
        )
    }
    facts = ResearchStore(None if mysql else database).facts(cik)
    values = (annuals if annual and metric not in POINT_IN_TIME else quarters)(
        facts, metric
    )
    for period in values:
        if period.end != period_end or not all(
            f.accession in urls for f in period.inputs
        ):
            continue
        chinese = bool(re.search(r"[\u3400-\u9fff]", question))
        if re.search(r"十亿美元|\bbillions?\b", question, re.I):
            scale, unit = 10**9, "十亿美元" if chinese else "billion USD"
        elif re.search(r"百万美元|\bmillions?\b", question, re.I):
            scale, unit = 10**6, "百万美元" if chinese else "million USD"
        else:
            scale, unit = 1, "美元" if chinese else "USD"
        value = format(Decimal(period.value) / scale, ",f")
        labels = {
            "reported": ("SEC 申报值", "SEC reported"),
            "derived": (
                "申报累计值差额推算",
                "derived from reported cumulative totals",
            ),
        }[period.origin]
        label = labels[0 if chinese else 1]
        text = (
            f"截至 {period_end}，{METRIC_LABELS_ZH[metric]}为 **{value} {unit}**（{label}）。"
            if chinese
            else f"{metric} for the period ending {period_end} was **{value} {unit}** ({label})."
        )
        return text, tuple(dict.fromkeys(urls[f.accession] for f in period.inputs))
    return None
