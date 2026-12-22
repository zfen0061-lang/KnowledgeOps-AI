"""Extend the ETF charts with dated history without filling gaps with zeros."""

import json
import re
from datetime import datetime, date
import httpx
from .desk import CN_TIME, number
from .radar import get


# Dated corporate actions are annotations, never adjustments to reported units.
ACTIONS = {
    "2024-09-20": (
        "510310.SH",
        "易方达沪深300ETF 份额合并，份额下降不能直接解读为赎回。",
        "https://static.cninfo.com.cn/finalpage/2024-09-23/1221270195.PDF",
    ),
}


def full_nav(code, include_events=False):
    response = httpx.get(
        "https://fund.eastmoney.com/pingzhongdata/" + code[:6] + ".js", timeout=15
    )
    response.raise_for_status()
    # Only parse a JSON array. Never execute provider JavaScript.
    raw = re.search(r"Data_netWorthTrend\s*=\s*(\[.*?\]);", response.content.decode())
    if not raw:
        raise ValueError("未找到历史净值")
    values = {}
    for row in json.loads(raw.group(1)):
        day = datetime.fromtimestamp(row["x"] / 1000, CN_TIME).date().isoformat()
        v = number(row["y"])
        if v and v > 0 and (include_events or not row.get("unitMoney")):
            values[day] = v
    if not values:
        raise ValueError("历史净值为空")
    return values


def series(code, year):
    values = {}
    for key, x in get("series/" + code[:6] + "/" + str(year))["shares"]:
        day = date.fromisoformat(key)
        v = number(x)
        if day.year != year or key in values:
            raise ValueError("份额日期异常")
        if v and v > 0:
            values[key] = round(v) / 10000
    if not values:
        raise ValueError("历史份额为空")
    return values


def extend(desk, info, funds, dates, scale, prices, refresh):
    def read(key):
        f = desk.root / (key + ".json")
        return json.loads(f.read_text(encoding="utf8")) if f.exists() else {}

    years = [y for y in info.get("years", []) if y >= 2016]
    if refresh:
        desk.many(
            list(funds),
            lambda c: desk.cached("pulse-long-" + c, 86400, lambda: full_nav(c)),
        )

        def fetch_year(key):
            code, y = key.split("-")
            return desk.cached(
                "pulse-series-" + key,
                86400 if y == dates[-1][:4] else 2592000,
                lambda: series(code, int(y)),
            )

        listed = {r["code"] for r in info.get("items", [])}
        tasks = []
        for c in listed.intersection(funds):
            first = min(read("pulse-long-" + c), default="2016-01-01")
            tasks.extend(c + "-" + str(y) for y in years if y >= int(first[:4]))
        desk.many(tasks, fetch_year)
        desk.cached("pulse-index-nav", 86400, lambda: full_nav("510050.SH", True))
        desk.many(
            [str(y) for y in years],
            lambda y: desk.cached(
                "pulse-calendar-" + y, 86400, lambda: get("trends/" + y)["dates"]
            ),
        )
    nav_days = read("pulse-index-nav")
    calendar = set(dates)
    covered = set()
    for year in years:
        days = read("pulse-calendar-" + str(year))
        if not days:
            trend = read("radar-trend-" + str(year))
            days = trend[0] if trend else []
        if any(date.fromisoformat(day).year != year for day in days):
            raise ValueError("交易日历错年")
        if days:
            covered.add(str(year))
        calendar.update(day for day in days if day <= dates[-1])
    # NAV providers also publish some non-trading quarter ends.
    calendar.update(
        day
        for day in nav_days
        if "2012-01-01" <= day <= dates[-1]
        and day[:4] not in covered
        and date.fromisoformat(day).weekday() < 5
    )
    # Historical third-party series can fill old dates only. Exchange data wins.
    if refresh:
        backfill_sh(desk, funds, sorted(calendar))
    history = {}
    for c in funds:
        old = read("pulse-long-" + c)
        recent = prices.get(c, {})
        cutoff = min(recent) if recent else dates[-7:][0]
        prices[c] = {k: v for k, v in old.items() if k < cutoff} | recent
        history[c] = {
            day: v
            for y in years
            for day, v in read("pulse-series-" + c + "-" + str(y)).items()
        }
        if c.endswith(".SZ"):
            # A rolling 121-day dashboard must not drop a previously fetched day.
            direct = read("pulse-direct-" + c) | read("sz-history-" + c)
            for day, v in direct.items():
                if day in calendar:
                    scale.setdefault(day, {}).setdefault(c, [c, v])
    fallback = {}
    archive = read("pulse-sh-archive")
    snapshots = {p.stem[4:] for p in desk.root.glob("sse-????-??-??.json")}
    individual = {p.stem[9:] for p in desk.root.glob("pulse-sh-????-??-??.json")}
    sh = {c for c in funds if c.endswith(".SH")}
    for day in sorted(calendar):
        rows = scale.setdefault(day, {})
        # The archive can be partial. Merge by security instead of treating it
        # as a replacement for every daily exchange file.
        if day in snapshots and not sh.issubset(rows):
            for c, row in read("sse-" + day).items():
                if c in sh:
                    rows.setdefault(c, row)
        for c, row in archive.get(day, {}).items():
            rows.setdefault(c, row)
        if day in individual and not sh.issubset(rows):
            for c, row in read("pulse-sh-" + day).items():
                if c in sh:
                    rows.setdefault(c, row)
        if day >= dates[-7:][0]:
            continue
        for c in funds:
            if c not in rows and day in history[c]:
                rows[c] = [c, history[c][day]]
                fallback.setdefault(day, []).append(c)
    return sorted(calendar), fallback


def backfill_sh(desk, funds, days):
    """Cache early SSE observations and the STAR 50 leg missing in Radar."""
    from .desk import fund_scale
    from .markets import save
    import time

    def one(day):
        path = desk.root / ("pulse-sh-" + day + ".json")
        if path.exists():
            return day, json.loads(path.read_text(encoding="utf8"))
        time.sleep(0.4)
        rows = fund_scale(day)
        if "510050.SH" not in rows:
            raise ValueError("交易所未返回记录")
        data = {code: rows[code] for code in funds if code in rows}
        save(path, data)
        return day, data

    path = desk.root / "pulse-sh-archive.json"
    archive = json.loads(path.read_text(encoding="utf8")) if path.exists() else {}
    need = [
        day
        for day in days
        if day not in archive and (day < "2016" or "2020-11-16" <= day < days[-121:][0])
    ]
    archive.update(desk.many(need, one))
    save(path, archive)


def all_members(days, scale, funds):
    """Start at first complete basket. Preserve internal gaps and the prior date."""
    for i, day in enumerate(days):
        if all(scale.get(day, {}).get(c, [None, None])[1] for c in funds):
            return days[max(i - 1, 0) :]
    return days[-121:]


def single_series(desk, dates, scale, prices, fallback):
    """Compact single-fund observations. NAV can precede exchange share data."""
    code = "510050.SH"
    path = desk.root / "pulse-index-nav.json"
    nav = json.loads(path.read_text(encoding="utf8")) if path.exists() else {}
    nav.update(prices.get(code, {}))
    first = next((day for day in dates if code in scale.get(day, {})), None)
    values = []
    previous = None
    for day in sorted(set(dates) | {k for k in nav if k < dates[0]}):
        volume = scale.get(day, {}).get(code, [None, None])[1]
        change = volume - previous if volume and previous else None
        price = prices.get(code, {}).get(day)
        flow = change * price / 10000 if change is not None and price else None
        indirect = code in fallback.get(day, []) or (
            values and code in fallback.get(values[-1][0], [])
        )
        values.append(
            [
                day,
                nav.get(day),
                round(volume * 10000) if volume else None,
                change,
                flow,
                bool(indirect),
            ]
        )
        previous = volume
    return dict(values=values, first=first)
