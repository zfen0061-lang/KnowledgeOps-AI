"""Pure NAV diagnostics, shared by the desk and the offline research process."""

from datetime import date
from math import isfinite


def analyze(dates, nav):
    if not dates or len(nav) != len(dates) or dates != sorted(set(dates)):
        raise ValueError("净值与交易日不匹配")
    if any(date.fromisoformat(s).isoformat() != s for s in dates) or any(
        type(x) not in (float, int) or not isfinite(x) or x <= 0 for x in nav
    ):
        raise ValueError("无效日期或净值")
    peak = 1.0
    top = -1
    low = 0.0
    start = bottom = None
    longest = 0
    week = None
    # Index -1 represents the starting capital, before first-day costs.
    for i, x in enumerate(nav):
        if x >= peak:
            peak, top = x, i
        else:
            longest = max(longest, i - top)
            dd = x / peak - 1
            if dd < low:
                low, start, bottom = dd, top, i
        if i >= 4:
            change = x / (nav[i - 5] if i >= 5 else 1.0) - 1
            if week is None or change * 100 < week["gain"]:
                week = dict(start=dates[i - 4], end=dates[i], gain=change * 100)
    result = dict(
        gain=(nav[-1] - 1) * 100,
        drawdown=low * 100,
        longest=longest,
        worst5=week,
        episode=None,
    )
    if bottom is not None:
        base = 1.0 if start == -1 else nav[start]
        recovery = next(
            (j for j in range(bottom + 1, len(nav)) if nav[j] >= base), None
        )
        result["episode"] = dict(
            peak="期初" if start == -1 else dates[start],
            bottom=dates[bottom],
            recovered=dates[recovery] if recovery is not None else None,
            sessions=recovery - bottom if recovery is not None else None,
        )
    return result


def scenarios(dates, nav):
    return [
        dict(
            allocation=a,
            **analyze(dates, nav if a == 100 else [1 + (x - 1) * a / 100 for x in nav]),
        )
        for a in (100, 75, 50, 25)
    ]


def review(bundle):
    if bundle.get("schema") != "knowledgeops.nav.v1":
        raise ValueError("不支持的记录格式")
    dates = bundle["dates"]
    return dict(
        strategy=scenarios(dates, bundle["strategy"]),
        hold=analyze(dates, bundle["hold"]),
        benchmark=analyze(dates, bundle["benchmark"]),
    )
