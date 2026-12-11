"""Resolve exact Company Facts with a citation available to the current user."""

import re
from dataclasses import dataclass
from decimal import Decimal
from pathlib import Path

from theflow.settings import settings

from ktem.index.file.filing_scope import source_from

from .financials import METRIC_LABELS_ZH, POINT_IN_TIME, annuals, comparisons, quarters
from .query import CONSOLIDATION_EXCLUDED, parse_research_query
from .store import ResearchStore


@dataclass(frozen=True)
class FactEvidence:
    source_file: str
    accession: str
    company: str
    fiscal_period: str
    metric: str
    amount: int
    unit: str
    page: str | None
    chunk_id: str
    source_url: str


@dataclass(frozen=True)
class ResearchAnswer:
    text: str
    evidence: tuple[FactEvidence, ...] = ()


def read_facts(cik):
    database = Path(settings.KH_USER_DATA_DIR) / "research.sqlite3"
    mysql = getattr(settings, "KH_ENABLE_ALEMBIC", False)
    if not mysql and not database.is_file():
        return []
    return ResearchStore(None if mysql else database).facts(cik)


def structured_research_answer(question, docs, facts_for=read_facts):
    documented, aliases = {}, []
    for doc in docs:
        meta = doc.metadata
        cik = str(meta.get("sec_cik", ""))
        accession = meta.get("sec_accession")
        url = meta.get("source_url", "")
        filing = source_from(meta.get("file_name") or "", meta)
        if (
            not cik.isdecimal()
            or not accession
            or not filing
            or not url.startswith(
                f"https://www.sec.gov/Archives/edgar/data/{int(cik)}/{accession.replace('-', '')}/"
            )
        ):
            continue
        documented.setdefault(cik, {}).setdefault(accession, doc)
        aliases.extend(
            (alias, cik)
            for alias in (filing.issuer, meta.get("sec_ticker", ""))
            if alias
        )
    parsed = parse_research_query(question, aliases)
    ambiguous_margin = re.search(r"\bgross margin\b", question, re.I) and not re.search(
        r"金额|\b(?:usd|dollars?|millions?|billions?)\b", question, re.I
    )
    if (
        parsed.intent not in {"lookup", "multi_metric_lookup", "growth"}
        or CONSOLIDATION_EXCLUDED.search(question)
        or ambiguous_margin
        or len(parsed.issuers) != 1
        or not parsed.metrics
        or not (parsed.dates or parsed.years)
        or parsed.dates
        and parsed.years
        or parsed.years
        and parsed.duration != "annual"
        or not parsed.duration
        and not all(metric in POINT_IN_TIME for metric in parsed.metrics)
        or re.search(r"\b(?:six|nine) months? ended\b|半年|累计|百分比", question, re.I)
        or parsed.intent != "growth"
        and ("%" in question or re.search(r"\bpercent\b", question, re.I))
    ):
        return None
    cik = parsed.issuers[0]
    sources = {
        accession: doc
        for accession, doc in documented[cik].items()
        if not parsed.forms or doc.metadata.get("sec_form") in parsed.forms
    }
    facts = [
        fact
        for fact in facts_for(int(cik))
        if fact.cik == int(cik) and fact.accession in sources
    ]
    chinese = bool(re.search(r"[\u3400-\u9fff]", question))
    refusal = ResearchAnswer(
        "所选财报暂未提供足够证据，无法确认完整答案。"
        if chinese
        else "I could not verify the complete answer from the selected filings."
    )
    if not facts or re.search(
        r"人民币|欧元|日元|英镑|\b(?:EUR|CNY|JPY|GBP|CAD|AUD)\b", question, re.I
    ):
        return refusal
    scale = {"USD": 1, "million USD": 10**6, "billion USD": 10**9}[parsed.unit]
    display_unit = (
        {"USD": "美元", "million USD": "百万美元", "billion USD": "十亿美元"}[
            parsed.unit
        ]
        if chinese
        else parsed.unit
    )
    lines, records = [], []
    annual = parsed.duration == "annual"
    for metric in parsed.metrics:
        metrics_label = METRIC_LABELS_ZH[metric] if chinese else metric
        series = (annuals if annual and metric not in POINT_IN_TIME else quarters)(
            facts, metric
        )
        selected = []
        for key in parsed.dates or parsed.years:
            if isinstance(key, str):
                matching = [period for period in series if period.end == key]
            else:
                matching = [
                    period
                    for period in series
                    if any(
                        fact.fy == key
                        and sources[fact.accession].metadata.get("sec_period")
                        == period.end
                        for fact in period.inputs
                    )
                ]
            if len(matching) != 1:
                return refusal
            selected.append(matching[0])
        if parsed.intent == "growth":
            basis = (
                "previous"
                if re.search(r"环比|\bqoq\b", question, re.I)
                else "prior_year"
            )
            current = max(selected, key=lambda period: period.end)
            pair = next(
                (
                    row
                    for row in comparisons(facts, limit=len(series), annual=annual)
                    if row["metric"] == metric and row["current"] == current
                ),
                None,
            )
            if (
                not pair
                or not pair[basis]
                or len(selected) > 2
                or (len(selected) == 2 and pair[basis] not in selected)
            ):
                return refusal
            previous = pair[basis]
            rate = pair["qoq" if basis == "previous" else "yoy"]
            if rate is None:
                return refusal
            if parsed.unit != "USD" and not re.search(
                r"%|百分|percent", question, re.I
            ):
                change = Decimal(current.value - previous.value) / scale
                result = f"{change:+,f} {display_unit}"
            else:
                result = f"{rate:+.2f}%"
            lines.append(
                f"{metrics_label} {previous.end} → {current.end}: **{result}**"
            )
            selected = [previous, current]
        for period in selected:
            label = (
                ("申报值" if period.origin == "reported" else "由累计值推算")
                if chinese
                else (
                    "reported"
                    if period.origin == "reported"
                    else "derived from cumulative figures"
                )
            )
            lines.append(
                f"{metrics_label} · {period.end} · **{Decimal(period.value) / scale:,f} {display_unit}** ({label})"
            )
            for fact in period.inputs:
                doc = sources[fact.accession]
                records.append(
                    FactEvidence(
                        doc.metadata.get("file_name", ""),
                        fact.accession,
                        doc.metadata["sec_company"],
                        fact.end,
                        metric,
                        fact.value,
                        fact.unit,
                        doc.metadata.get("page_label"),
                        doc.doc_id,
                        doc.metadata["source_url"],
                    )
                )
    return ResearchAnswer("\n\n".join(lines), tuple(dict.fromkeys(records)))
