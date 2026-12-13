"""Use known public-filing provenance to scope an explicit issuer question."""

import calendar
import re
from dataclasses import dataclass
from datetime import date


NAME_PARTS = re.compile(r"[a-z0-9]+")
SUFFIXES = {
    "co",
    "corp",
    "corporation",
    "inc",
    "incorporated",
    "limited",
    "llc",
    "ltd",
    "plc",
}
FILING_NAME = re.compile(
    r"^(.+?)[ _-]+FY[ _-]?(20[0-9]{2})[ _-]+(?:10-[KQ]|annual[ _-]+report)\b", re.I
)
DATE_NUMERIC = re.compile(
    r"(?<!\d)(20\d{2})\s*[-/年]\s*(\d{1,2})\s*[-/月]\s*(\d{1,2})(?!\d)"
)
MONTHS = {
    label.lower().rstrip("."): i
    for labels in (calendar.month_name, calendar.month_abbr)
    for i, label in enumerate(labels)
    if i
}
DATE_MONTH = re.compile(
    r"\b([A-Za-z]+)\.?\s+(\d{1,2})(?:st|nd|rd|th)?,?\s+(20\d{2})\b", re.I
)
EXPLICIT_FY = re.compile(r"\b(?:fy\s*|fiscal(?:\s+year)?\s+)(20\d{2})\b", re.I)
CN_FY = re.compile(r"(?<!\d)(20\d{2})\s*(?:财年|年度)")


@dataclass(frozen=True)
class FilingSource:
    issuer: str
    period: str | None = None
    fiscal_year: str | None = None
    ticker: str = ""
    market: str = ""

    def mentioned_in(self, normalized_query, original=""):
        if self.market == "CN-A":
            code = re.escape(self.ticker)
            return self.issuer in original or bool(
                self.ticker
                and re.search(
                    rf"(?:^\s*|代码[：:\s]*){code}(?![\d.])|(?<![\d.]){code}\.(?:SH|SZ|BJ)\b",
                    original,
                    re.I,
                )
            )
        return f" {self.issuer} " in normalized_query or (
            bool(self.ticker) and f" {self.ticker} " in normalized_query
        )


def words(text):
    return " ".join(NAME_PARTS.findall(text.casefold()))


def source_from(name, metadata=None):
    if metadata and metadata.get("market") == "CN-A" and metadata.get("company_name"):
        period = metadata.get("period_end", "")
        year = (
            period[:4]
            if str(metadata.get("report_type", "")).startswith("annual_report")
            else None
        )
        return FilingSource(
            metadata["company_name"],
            period,
            year,
            metadata.get("stock_code", ""),
            "CN-A",
        )
    if metadata and metadata.get("sec_cik") and metadata.get("sec_company"):
        parts = words(metadata["sec_company"]).split()
        while len(parts) > 1 and parts[-1] in SUFFIXES:
            parts.pop()
        return (
            FilingSource(
                " ".join(parts),
                period=metadata.get("sec_period"),
                ticker=words(metadata.get("sec_ticker") or ""),
            )
            if parts
            else None
        )
    match = FILING_NAME.match(name)
    if match and (issuer := words(match[1])):
        return FilingSource(issuer, fiscal_year=match[2])
    return None


def mentioned_dates(query):
    candidates = [tuple(map(int, found)) for found in DATE_NUMERIC.findall(query)]
    for month, day, year in DATE_MONTH.findall(query):
        if month.lower() in MONTHS:
            candidates.append((int(year), MONTHS[month.lower()], int(day)))
    result = set()
    for fields in candidates:
        try:
            result.add(date(*fields).isoformat())
        except ValueError:
            continue
    return result


def chinese_period(query):
    found = re.findall(
        r"(20\d{2})\s*年\s*(第三季度|三季度|前三季度|第一季度|一季度|上半年|半年度|年度|度|年报|报)",
        query,
    )
    if len(found) != 1 or len(set(re.findall(r"20\d{2}", query))) != 1:
        return None
    year, part = found[0]
    month = (
        "03-31"
        if "一季" in part
        else "09-30"
        if "三季" in part
        else "06-30"
        if "半" in part
        else "12-31"
    )
    return year + "-" + month


def chinese_metric(query):
    if re.search(
        "驱动|原因|为什么|如何|哪些|预测|风险|管理层|占比|分部|分产品|毛利|成本", query
    ):
        return None
    keys = [
        term
        for term in ("营业收入", "营业总收入", "净利润", "经营活动产生的现金流量净额")
        if term in query
    ]
    return keys[0] if len(keys) == 1 else None


def scoped_filings(query, sources):
    if (
        sources
        and all(s and s.market == "CN-A" for s in sources.values())
        and len({s.issuer for s in sources.values()}) == 1
    ):
        target = chinese_period(query)
        if target and not re.search("同比|环比|对比|比较", query):
            return [k for k, s in sources.items() if s.period == target]
    """Return selected source IDs in input order. Keep unresolved metadata in scope."""
    language = f" {words(query)} "
    mentioned = {
        source.issuer
        for source in sources.values()
        if source and source.mentioned_in(language, query)
    }
    if len(mentioned) != 1:
        return list(sources)
    issuer = mentioned.pop()
    available = [
        key
        for key, source in sources.items()
        if source is None or source.issuer == issuer
    ]
    if re.search(
        r"\b(?:compare|versus|vs|compared|and)\b|同比|环比|比较|对比", query, re.I
    ):
        return available
    dates = mentioned_dates(query)
    years = set(EXPLICIT_FY.findall(query)) | set(CN_FY.findall(query))
    if len(dates) == 1 and not years:
        matching = [
            key for key in available if sources[key] and sources[key].period in dates
        ]
    elif len(years) == 1 and not dates:
        matching = [
            key
            for key in available
            if sources[key] and sources[key].fiscal_year in years
        ]
    else:
        matching = []
    return (
        [key for key in available if key in matching or sources[key] is None]
        if matching
        else available
    )
