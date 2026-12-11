"""Official SEC EDGAR endpoints used by the research workspace."""

import re
import threading
import time
from dataclasses import dataclass
from functools import lru_cache
from urllib.parse import quote, urlsplit

import httpx
from decouple import config

FORMS = {"10-K", "10-Q", "8-K"}
DATA = "https://data.sec.gov"
ARCHIVE = "https://www.sec.gov/Archives/edgar/data"
_rate_lock = threading.Lock()
_last_request = 0.0


@dataclass(frozen=True)
class Company:
    cik: int
    ticker: str
    name: str


@dataclass(frozen=True)
class Filing:
    cik: int
    company: str
    form: str
    filed: str
    period: str
    accession: str
    url: str
    ticker: str | None = None


def filing_index(cik: int, accession: str) -> str:
    return f"{ARCHIVE}/{cik}/{accession.replace('-', '')}/{accession}-index.htm"


def request(url: str) -> httpx.Response:
    global _last_request
    parsed = urlsplit(url)
    if parsed.scheme != "https" or parsed.netloc not in {"www.sec.gov", "data.sec.gov"}:
        raise ValueError("An SEC URL is required.")
    agent = config("SEC_USER_AGENT", default="").strip()
    if not agent:
        raise ValueError(
            "Set SEC_USER_AGENT to your name or organization and contact email."
        )
    with _rate_lock:
        time.sleep(max(0.0, 0.25 - (time.monotonic() - _last_request)))
        _last_request = time.monotonic()
    try:
        response = httpx.get(url, headers={"User-Agent": agent}, timeout=45)
        response.raise_for_status()
    except httpx.HTTPError as exc:
        raise RuntimeError(f"SEC request failed for {url}: {exc}") from exc
    return response


@lru_cache(maxsize=2)
def _companies(day: str) -> tuple[Company, ...]:
    data = request("https://www.sec.gov/files/company_tickers.json").json()
    return tuple(
        Company(int(row["cik_str"]), row["ticker"], row["title"])
        for row in data.values()
    )


def search(query: str, limit: int = 15) -> list[Company]:
    query = query.strip().casefold()
    if not query:
        return []
    companies = _companies(time.strftime("%Y-%m-%d", time.gmtime()))
    matches = [
        c
        for c in companies
        if query in c.ticker.casefold() or query in c.name.casefold()
    ]
    matches.sort(
        key=lambda c: (
            c.ticker.casefold() != query,
            not c.name.casefold().startswith(query),
            c.ticker,
        )
    )
    return matches[:limit]


def discover(cik: int, per_form: int = 8) -> tuple[dict, list[Filing]]:
    data = request(f"{DATA}/submissions/CIK{cik:010}.json").json()
    recent = data["filings"]["recent"]
    counts = dict.fromkeys(FORMS, 0)
    filings = []
    seen = set()
    tickers = data.get("tickers") or []
    ticker = tickers[0] if len(tickers) == 1 else None
    for i, form in enumerate(recent["form"]):
        if form not in FORMS or counts[form] >= per_form:
            continue
        accession = recent["accessionNumber"][i]
        document = recent["primaryDocument"][i]
        if (
            not re.fullmatch(r"\d{10}-\d{2}-\d{6}", accession)
            or not document
            or "/" in document
            or "\\" in document
            or document in {".", ".."}
            or accession in seen
        ):
            continue
        url = f"{ARCHIVE}/{cik}/{accession.replace('-', '')}/{quote(document, safe='')}"
        filings.append(
            Filing(
                cik,
                data["name"],
                form,
                recent["filingDate"][i],
                recent["reportDate"][i],
                accession,
                url,
                ticker,
            )
        )
        seen.add(accession)
        counts[form] += 1
    return data, filings


def company_facts(cik: int) -> dict:
    return request(f"{DATA}/api/xbrl/companyfacts/CIK{cik:010}.json").json()
