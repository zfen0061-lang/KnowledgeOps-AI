"""Comparable US-GAAP periods and deterministic financial calculations."""

from collections import defaultdict
from dataclasses import dataclass
from datetime import date, timedelta

from .sec import filing_index

METRIC_LABELS_ZH = {
    "Revenue": "营业收入",
    "Gross profit": "毛利润",
    "Operating income": "营业利润",
    "Net income": "净利润",
    "Operating cash flow": "经营活动现金流",
    "Assets": "总资产",
    "Liabilities": "总负债",
    "Cash and equivalents": "现金及现金等价物",
}

CONCEPTS = {
    "Revenue": (
        "RevenueFromContractWithCustomerExcludingAssessedTax",
        "Revenues",
        "SalesRevenueNet",
    ),
    "Gross profit": ("GrossProfit",),
    "Operating income": ("OperatingIncomeLoss",),
    "Net income": ("NetIncomeLoss", "ProfitLoss"),
    "Operating cash flow": ("NetCashProvidedByUsedInOperatingActivities",),
    "Assets": ("Assets",),
    "Liabilities": ("Liabilities",),
    "Cash and equivalents": ("CashAndCashEquivalentsAtCarryingValue",),
}
POINT_IN_TIME = {"Assets", "Liabilities", "Cash and equivalents"}
QUARTER_DAYS = (75, 105)
FISCAL_YEAR_DAYS = (350, 380)


@dataclass(frozen=True)
class Fact:
    cik: int
    metric: str
    concept: str
    value: int
    unit: str
    fy: int | None
    fp: str | None
    start: str
    end: str
    filed: str
    accession: str
    form: str | None = None
    frame: str | None = None

    @property
    def source(self) -> str:
        return filing_index(self.cik, self.accession)


@dataclass(frozen=True)
class Period:
    start: str
    end: str
    value: int
    inputs: tuple[Fact, ...]

    @property
    def origin(self) -> str:
        return "reported" if len(self.inputs) == 1 else "derived"


def extract(cik: int, payload: dict) -> list[Fact]:
    gaap = payload.get("facts", {}).get("us-gaap", {})
    return [
        Fact(
            cik,
            metric,
            concept,
            fact["val"],
            "USD",
            fact.get("fy"),
            fact.get("fp"),
            fact.get("start", ""),
            fact["end"],
            fact["filed"],
            fact["accn"],
            fact.get("form"),
            fact.get("frame"),
        )
        for metric, concepts in CONCEPTS.items()
        for concept in concepts
        for fact in gaap.get(concept, {}).get("units", {}).get("USD", [])
        if fact.get("form") in {"10-K", "10-Q", "10-K/A", "10-Q/A"}
        and fact.get("filed")
        and fact.get("accn")
        and fact.get("end")
        and type(fact.get("val")) is int
    ]


def days(start: str, end: str) -> int:
    return (date.fromisoformat(end) - date.fromisoformat(start)).days


def _valid_fact(fact, metric):
    if (
        fact.metric != metric or fact.concept not in CONCEPTS[metric]
        or fact.unit != "USD" or bool(fact.start) == (metric in POINT_IN_TIME)
    ):
        return False
    try:
        return days(fact.end, fact.filed) >= 0 and (
            not fact.start or days(fact.start, fact.end) >= 0
        )
    except (ValueError, TypeError):
        return False


def _observations(rows):
    """Select one value per filing and period. Discard ambiguous filings."""
    groups = defaultdict(set)
    for fact in rows:
        groups[fact.start, fact.end, fact.filed, fact.accession].add(fact)
    for observations in groups.values():
        if len({fact.value for fact in observations}) == 1:
            yield max(observations, key=lambda f: (f.form or "", f.frame or "", f.fy or 0, f.fp or ""))


def _latest(rows):
    latest = {}
    for fact in sorted(rows, key=lambda f: (f.filed, f.accession)):
        latest[fact.start, fact.end] = fact
    return latest


def _cumulative_slot(fact):
    length = days(fact.start, fact.end)
    for slot, (low, high) in enumerate((QUARTER_DAYS, (150, 215), (235, 310), FISCAL_YEAR_DAYS), 1):
        if low <= length <= high:
            return slot
    return None


def _derive_quarter(total, rows):
    slot = _cumulative_slot(total)
    if slot is None or slot == 1:
        return None
    eligible = [
        f for f in rows if f.start == total.start
        and (f.filed, f.accession) <= (total.filed, total.accession)
        and QUARTER_DAYS[0] <= days(f.end, total.end) - 1 <= QUARTER_DAYS[1]
        and _cumulative_slot(f) == slot - 1
    ]
    prior_dates = {f.end for f in eligible}
    if len(prior_dates) != 1:
        return None
    prior = max(eligible, key=lambda f: (f.filed, f.accession))
    start = (date.fromisoformat(prior.end) + timedelta(days=1)).isoformat()
    return Period(start, total.end, total.value - prior.value, (total, prior))


def _periods(facts, metric, annual=False):
    valid = [fact for fact in facts if _valid_fact(fact, metric)]
    if len({fact.cik for fact in valid}) > 1:
        raise ValueError("Select observations for one SEC registrant.")
    best = []
    for concept in CONCEPTS[metric]:
        rows = list(_observations(f for f in valid if f.concept == concept))
        latest = _latest(rows)
        periods = defaultdict(list)
        for fact in latest.values():
            if not fact.start or _cumulative_slot(fact) == (4 if annual else 1):
                periods[fact.end].append(Period(fact.start, fact.end, fact.value, (fact,)))
        direct_ends = set(periods)
        if not annual and metric not in POINT_IN_TIME:
            for total in latest.values():
                if total.end not in direct_ends:
                    quarter = _derive_quarter(total, rows)
                    if quarter:
                        periods[total.end].append(quarter)
        candidate = sorted(
            (entries[0] for entries in periods.values() if len(entries) == 1),
            key=lambda period: period.end, reverse=True,
        )
        if candidate and (not best or (candidate[0].end, len(candidate)) > (best[0].end, len(best))):
            best = candidate
    return best


def quarters(facts: list[Fact], metric: str) -> list[Period]:
    return _periods(facts, metric)


def annuals(facts: list[Fact], metric: str) -> list[Period]:
    return [] if metric in POINT_IN_TIME else _periods(facts, metric, annual=True)


def growth(current: Period, reference: Period | None) -> float | None:
    if reference is None or reference.value <= 0:
        return None
    return (current.value - reference.value) / reference.value * 100


def comparisons(facts: list[Fact], limit: int = 6, *, annual: bool = False) -> list[dict]:
    get_periods = annuals if annual else quarters
    series = {metric: get_periods(facts, metric) for metric in CONCEPTS}
    revenue = {(p.start, p.end): p for p in series["Revenue"]}
    result = []
    for metric, periods in series.items():
        for current in periods[:limit]:
            def comparable(period):
                return not current.start or abs(
                    days(current.start, current.end) - days(period.start, period.end)
                ) <= 8

            def unique(matches):
                return matches[0] if len(matches) == 1 else None

            previous = None if annual else unique([
                p for p in periods
                if QUARTER_DAYS[0] <= days(p.end, current.end) <= QUARTER_DAYS[1]
                and (not current.start or days(p.end, current.start) == 1)
                and comparable(p)
            ])
            prior_year = unique([
                p for p in periods
                if FISCAL_YEAR_DAYS[0] <= days(p.end, current.end) <= FISCAL_YEAR_DAYS[1]
                and (not current.start or FISCAL_YEAR_DAYS[0] <= days(p.start, current.start) <= FISCAL_YEAR_DAYS[1])
                and comparable(p)
                and (not annual or days(p.end, current.start) == 1)
            ])
            denominator = revenue.get((current.start, current.end))
            margin = None
            if (
                metric in {"Gross profit", "Net income"}
                and denominator
                and denominator.value > 0
            ):
                margin = current.value / denominator.value * 100
            result.append(
                dict(
                    metric=metric,
                    current=current,
                    previous=previous,
                    prior_year=prior_year,
                    qoq=growth(current, previous),
                    yoy=growth(current, prior_year),
                    margin=margin,
                    margin_revenue=denominator if margin is not None else None,
                )
            )
    return result
