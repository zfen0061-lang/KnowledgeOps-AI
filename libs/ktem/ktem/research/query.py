"""Extract explicitly stated research constraints from the original question."""

import re
from dataclasses import dataclass

from ktem.index.file.filing_scope import mentioned_dates, words


METRIC_PATTERNS = {
    "Revenue": r"营业收入|总营收|营收|净销售额|\b(?:revenues?|net sales)\b",
    "Gross profit": r"毛利润|毛利额|\bgross (?:profit|margin)\b",
    "Operating income": r"营业利润|经营利润|\b(?:operating income|income from operations)\b",
    "Net income": r"净利润|净收益|\bnet (?:incomes?|earnings|profits?)\b",
    "Operating cash flow": r"经营活动现金流|经营现金流|\b(?:operating cash flow|cash flow from operations|cash.{0,35}(?:operating activities|from operations))\b",
    "Assets": r"总资产|\btotal assets\b",
    "Liabilities": r"总负债|\btotal liabilities\b",
    "Cash and equivalents": r"现金及现金等价物|现金和现金等价物|\bcash and cash equivalents\b",
}
FISCAL = re.compile(
    r"(?:\b(?:FY\s*|fiscal(?:\s+years?)?\s+)((?:20\d{2})(?:\s+(?:and|versus|vs)\s+20\d{2})*)|"
    r"((?:20\d{2})(?:\s*(?:和|与|、|及)\s*20\d{2})*)\s*财年)",
    re.I,
)
CONSOLIDATION_EXCLUDED = re.compile(
    r"分部|地区|数据中心|服务收入|指引|预测|毛利率|利润率|每股|未公开|"
    r"\b(?:segment|geographic|gaming|data cent(?:er|re)|guidance|forecast|projected|"
    r"unpublished|internal target|per share|product|services|deferred|non[- ]gaap|"
    r"adjusted|percentage of)\b",
    re.I,
)


@dataclass(frozen=True)
class ResearchQuery:
    original: str
    issuers: tuple[str, ...]
    forms: tuple[str, ...]
    years: tuple[int, ...]
    dates: tuple[str, ...]
    metrics: tuple[str, ...]
    duration: str
    unit: str
    intent: str


def parse_research_query(question, aliases=()):
    normalized = f" {words(question)} "
    issuers = set()
    for alias, issuer in aliases:
        normalized_alias = words(alias)
        if normalized_alias and f" {normalized_alias} " in normalized:
            issuers.add(issuer)
        elif alias and not normalized_alias and alias in question:
            issuers.add(issuer)
    forms = tuple(
        dict.fromkeys(
            match.upper()
            for match in re.findall(r"\b10-[KQ](?:/A)?\b|\b8-K\b", question, re.I)
        )
    )
    years = tuple(
        dict.fromkeys(
            int(year)
            for match in FISCAL.finditer(question)
            for year in re.findall(r"20\d{2}", match[1] or match[2])
        )
    )
    dates = tuple(sorted(mentioned_dates(question)))
    metrics = tuple(
        metric
        for metric, pattern in METRIC_PATTERNS.items()
        if re.search(pattern, question, re.I)
    )
    annual = bool(
        years
        or re.search(r"全年|年度|\b(?:annual|full year|years? ended)\b", question, re.I)
    )
    quarter = bool(
        re.search(r"季度|单季|\bquarter(?:s|ly)?\b|\bQ[1-4]\b", question, re.I)
    )
    duration = "quarter" if quarter else "annual" if annual else ""
    unit = (
        "billion USD"
        if re.search(r"十亿美元|\bbillions?\b", question, re.I)
        else (
            "million USD"
            if re.search(r"百万美元|\bmillions?\b", question, re.I)
            else "USD"
        )
    )
    if re.search(
        r"风险|管理层|原因|\b(?:why|risk|explain|describe|management)\b", question, re.I
    ):
        intent = "narrative"
    elif re.search(
        r"同比|环比|增长|下降|\b(?:yoy|qoq|growth rate|percent(?:age)? change|growth|decline)\b",
        question,
        re.I,
    ):
        intent = "growth"
    elif metrics and CONSOLIDATION_EXCLUDED.search(question) is None:
        intent = "multi_metric_lookup" if len(metrics) > 1 else "lookup"
    else:
        intent = "other"
    return ResearchQuery(
        question,
        tuple(sorted(issuers)),
        forms,
        years,
        dates,
        metrics,
        duration,
        unit,
        intent,
    )


def expand_research_query(parsed, translated):
    """Add exact English metric phrases only when absent from the translated query."""
    if parsed.intent not in {"lookup", "multi_metric_lookup", "growth"}:
        return translated
    additions = [
        metric
        for metric in parsed.metrics
        if metric.casefold() not in translated.casefold()
    ]
    return " ".join((translated, *additions))
