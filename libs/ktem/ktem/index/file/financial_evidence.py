"""Rank filing excerpts using the shape of a reported financial metric."""

import re
from dataclasses import dataclass

from .filing_scope import EXPLICIT_FY, mentioned_dates, source_from, words


METRICS = (
    (r"research and development|研发费用", r"research and development"),
    (r"(?:operating|operations).{0,20}cash flow|cash.{0,50}operating activities|cash from operations|经营.{0,5}现金流",
     r"net cash (?:(?:provided by|generated (?:by|from)|from|used in) operating activities|from operations)"),
    (r"gross (?:margin|profit)|毛利润|毛利额", r"gross (?:margin|profit)"),
    (r"operating income|income from operations|营业利润|经营利润", r"operating income|income from operations"),
    (r"net (?:income|earnings|profit)s?|净利润|净收益", r"net (?:income|earnings|profit)(?: \(loss\))?"),
    (r"(?:data cent(?:er|re)).{0,25}(?:revenue|sales)|数据中心.{0,5}收入", r"data cent(?:er|re)"),
    (r"services.{0,12}(?:net sales|revenue)|服务.{0,5}收入", r"services(?: net sales)?"),
    (r"revenues?|net sales|营业收入|营收", r"(?:total )?(?:net sales|revenues?)"),
    (r"total assets|总资产", r"total assets"),
    (r"total liabilities|总负债", r"total liabilities"),
    (r"cash and cash equivalents|现金及现金等价物", r"cash and cash equivalents"),
    (r"full[- ]time employees|全职员工", r"full[- ]time employees"),
)
AMOUNT = r"[\s|$€£]*[(-]?\d[\d,.]*(?![\w,])"
TABLE_UNIT = re.compile(r"\b(?:in (?:thousands|millions|billions)|amounts in|consolidated statements of)\b")
EXCLUDED = re.compile(
    r"why|explain|describe|what caused|risk|guidance|forecast|per share|"
    r"how (?:much|fast) did.{0,40}(?:grow|change)|原因|风险|预测|每股", re.I,
)


@dataclass(frozen=True)
class FinancialEvidencePrior:
    row: re.Pattern
    phrase: re.Pattern
    dates: set[str]
    years: set[str]
    query_words: str

    def __call__(self, doc):
        source = source_from(doc.metadata.get("file_name") or "", doc.metadata)
        if not source or f" {source.issuer} " not in self.query_words:
            return 0.0
        body = doc.text.casefold()
        if not self.phrase.search(" ".join(body.split())):
            return 0.0
        evidence = 0.20
        if self.row.search(body):
            evidence += 0.60
        if TABLE_UNIT.search(body) or doc.metadata.get("type") == "table":
            evidence += 0.15
        if source.period in self.dates or source.fiscal_year in self.years:
            evidence += 0.15
        return evidence


def financial_evidence(query):
    """Return the evidence prior for an amount lookup in recognized filings."""
    if EXCLUDED.search(query):
        return None
    for mention, aliases in METRICS:
        if re.search(mention, query, re.I):
            return FinancialEvidencePrior(
                row=re.compile(rf"(?:^|\n)[ \t|]*(?:{aliases})\b(?:\s*\(\d+\))?{AMOUNT}"),
                phrase=re.compile(rf"\b(?:{aliases})\b"),
                dates=mentioned_dates(query),
                years=set(EXPLICIT_FY.findall(query)),
                query_words=f" {words(query)} ",
            )
    return None
