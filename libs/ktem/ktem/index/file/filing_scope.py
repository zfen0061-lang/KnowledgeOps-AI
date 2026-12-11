"""Use known public-filing provenance to scope an explicit issuer question."""

import calendar
import re
from dataclasses import dataclass
from datetime import date


NAME_PARTS = re.compile(r"[a-z0-9]+")
SUFFIXES = {"co", "corp", "corporation", "inc", "incorporated", "limited", "llc", "ltd", "plc"}
FILING_NAME = re.compile(r"^(.+?)[ _-]+FY[ _-]?(20[0-9]{2})[ _-]+(?:10-[KQ]|annual[ _-]+report)\b", re.I)
DATE_NUMERIC = re.compile(r"(?<!\d)(20\d{2})\s*[-/年]\s*(\d{1,2})\s*[-/月]\s*(\d{1,2})(?!\d)")
MONTHS = {label.lower().rstrip("."): i for labels in (calendar.month_name, calendar.month_abbr) for i, label in enumerate(labels) if i}
DATE_MONTH = re.compile(r"\b([A-Za-z]+)\.?\s+(\d{1,2})(?:st|nd|rd|th)?,?\s+(20\d{2})\b", re.I)
EXPLICIT_FY = re.compile(r"\b(?:fy\s*|fiscal(?:\s+year)?\s+)(20\d{2})\b", re.I)


@dataclass(frozen=True)
class FilingSource:
    issuer: str
    period: str | None = None
    fiscal_year: str | None = None
    ticker: str = ""

    def mentioned_in(self, normalized_query):
        return f" {self.issuer} " in normalized_query or (
            bool(self.ticker) and f" {self.ticker} " in normalized_query
        )


def words(text):
    return " ".join(NAME_PARTS.findall(text.casefold()))


def source_from(name, metadata=None):
    if metadata and metadata.get("sec_cik") and metadata.get("sec_company"):
        parts = words(metadata["sec_company"]).split()
        while len(parts) > 1 and parts[-1] in SUFFIXES:
            parts.pop()
        return FilingSource(
            " ".join(parts), period=metadata.get("sec_period"),
            ticker=words(metadata.get("sec_ticker") or ""),
        ) if parts else None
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


def scoped_filings(query, sources):
    """Return selected source IDs in input order. Keep unresolved metadata in scope."""
    language = f" {words(query)} "
    mentioned = {source.issuer for source in sources.values() if source and source.mentioned_in(language)}
    if len(mentioned) != 1:
        return list(sources)
    issuer = mentioned.pop()
    available = [key for key, source in sources.items() if source is None or source.issuer == issuer]
    if re.search(r"\b(?:compare|versus|vs|compared|and)\b|同比|环比|比较|对比", query, re.I):
        return available
    dates = mentioned_dates(query)
    years = set(EXPLICIT_FY.findall(query))
    if len(dates) == 1 and not years:
        matching = [key for key in available if sources[key] and sources[key].period in dates]
    elif len(years) == 1 and not dates:
        matching = [key for key in available if sources[key] and sources[key].fiscal_year in years]
    else:
        matching = []
    return [key for key in available if key in matching or sources[key] is None] if matching else available
