"""On-demand HiThink research views. None is never interpreted as zero."""

import re
from datetime import date, datetime, timedelta
from .desk import CN_TIME
from .desk import number, CACHE_ERRORS
from .markets import check
from .hithink import cached, request, stamp, value

TASKS = {
    "industry",
    "concept",
    "members",
    "limits",
    "ladder",
    "billboard",
    "calendar",
    "statements",
}
SPECIAL = "a-share/special-data/"
INDEX = "a-share-index/"
FORMS = {
    "income-statements": (
        "利润表",
        [
            "operating_income",
            "operating_profit",
            "net_profit",
            "parent_holder_net_profit",
        ],
    ),
    "balance-sheets": (
        "资产负债表",
        ["assets_total", "total_debt", "holder_equity_total", "cash"],
    ),
    "cash-flow-statements": (
        "现金流量表",
        [
            "act_cash_flow_net",
            "invest_cash_flow_net",
            "financing_cash_flow_net",
            "cash_equivalents_net_addition",
        ],
    ),
}


def day(ms):
    return stamp(ms).date().isoformat()


def company(row):
    code = row["thscode"]
    check(code)
    return [code, row["name"]]


def statements(key, code):
    out = {}
    for path, (title, fields) in FORMS.items():
        data = request(
            key,
            "a-share/financials/" + path,
            dict(thscode=code, period="quarterly", limit=8),
        )
        rows = {}
        for item in data["item"]:
            end = day(item["period_end_ms"])
            disclosed = (
                day(item["report_date_ms"]) if item.get("report_date_ms") else None
            )
            if (
                item["thscode"] != code
                or item["currency"] != "CNY"
                or item["period"] != "quarterly"
                or end in rows
                or (disclosed and disclosed < end)
            ):
                raise ValueError("period mismatch")
            rows[end] = [end, disclosed, *[number(item.get(k)) for k in fields]]
        out[title] = [rows[k] for k in sorted(rows, reverse=True)]
    if not any(out.values()):
        raise ValueError("empty statements")
    return dict(forms=out)


def catalog(key, kind):
    def load():
        data = request(
            key,
            INDEX + "catalog/ths-index-list",
            dict(tag="industry" if kind == "industry" else "cn_concept"),
        )
        return {
            i["thscode"]: i["name"]
            for i in data["item"]
            if re.fullmatch(r"[0-9]{6}\.TI", i["thscode"])
        }

    return cached(("catalog", kind), 21600, load)


def boards(key, kind):
    names = catalog(key, kind)
    codes = list(names)
    rows = {}
    times = []
    for start in range(0, len(codes), 80):
        chunk = codes[start : start + 80]
        data = request(key, INDEX + "prices/snapshot", dict(thscodes=",".join(chunk)))
        times.append(stamp(data["timestamp"]))
        for item in data["item"]:
            c = item["thscode"]
            change = number(item.get("price_change_ratio_pct"))
            if c not in chunk or c in rows:
                raise ValueError("index mismatch")
            if change is not None:
                rows[c] = [c, names[c], change, number(item.get("turnover"))]
    if not rows or min(times).date() != max(times).date():
        raise ValueError("missing quotes")
    return dict(
        asof=min(times).strftime("%Y-%m-%d %H:%M"),
        total=len(names),
        rows=sorted(rows.values(), key=lambda r: -r[2]),
    )


def members(key, kind, code):
    names = catalog(key, kind)
    if code not in names:
        raise ValueError("unknown board")
    data = request(key, INDEX + "constituents/ths-stock-list", dict(thscode=code))
    return dict(
        kind=kind,
        title=names[code],
        code=code,
        asof=day(data["timestamp"]),
        rows=[company(i) for i in data["item"] if i.get("thscode")],
    )


def limits(key):
    rows = {}
    for page in range(1, 61):
        data = request(key, SPECIAL + "limit-up-pool", dict(page=page, size=100))
        meta = data["pagination"]
        if page == 1:
            total = meta["total"]
            asof = day(data["timestamp"])
        if (
            meta["page"] != page
            or meta["total"] != total
            or day(data["timestamp"]) != asof
        ):
            raise ValueError("pool changed")
        for i in data["item"]:
            c, name = company(i)
            rows[c] = [
                c,
                name,
                number(i.get("continue_day_cnt")),
                i.get("limit_up_time"),
                number(i.get("open_times")),
                number(i.get("seal_money")),
                i.get("limit_up_reason"),
            ]
        if page >= meta["pages"]:
            break
    if len(rows) != total:
        raise ValueError("pool incomplete")
    return dict(
        asof=asof,
        rows=sorted(rows.values(), key=lambda r: (-(r[2] or 0), r[3] or "99", r[0])),
    )


def special(key, task):
    if task == "calendar":
        data = request(key, "a-share/calendar/trading-days", {})
        dates = sorted(
            {
                datetime.strptime(i["date"], "%Y%m%d").date().isoformat()
                for i in data["item"]
            }
        )
        if not dates:
            raise ValueError("empty calendar")
        return dict(asof=day(data["timestamp"]), days=dates)
    if task == "ladder":
        data = request(key, SPECIAL + "limit-up-ladder", {})
        series = {}
        for item in data["item"]:
            when = date.fromisoformat(item["date"]).isoformat()
            rows = [
                [*company(r), int(r["board_num"])]
                for group in item["boards"].values()
                for r in group
            ]
            series[when] = sorted(rows, key=lambda r: (-r[2], r[0]))
        if not series:
            raise ValueError("empty ladder")
        return dict(series=series)
    data = request(key, SPECIAL + "dragon-tiger-list", {})
    rows = [
        [
            *company(r),
            r.get("range_days"),
            *[
                number(r.get(k))
                for k in ("buy_value", "sell_value", "net_value", "org_net_value")
            ],
        ]
        for r in data["stock_items"]
        if r.get("thscode")
    ]
    return dict(asof=date.fromisoformat(data["trade_date"]).isoformat(), rows=rows)


def ladder_batch(key, when, codes):
    """Return only complete histories ending on the selected session."""
    end = datetime.fromisoformat(when).replace(tzinfo=CN_TIME) + timedelta(days=1)
    start = end - timedelta(days=130)
    data = request(
        key,
        "a-share/prices/historical-batch",
        dict(
            thscodes=",".join(codes),
            interval="1d",
            adjust="none",
            start=int(start.timestamp() * 1000),
            end=int(end.timestamp() * 1000) - 1,
        ),
    )
    if data["interval"] != "1d" or data["adjust"] != "none":
        raise ValueError("unexpected adjustment")
    result = {}
    seen = set()
    for group in data["item"]:
        code = group["thscode"]
        if code not in codes or code in seen:
            raise ValueError("unexpected security")
        seen.add(code)
        bars = {}
        try:
            for row in group["item"]:
                d = day(row["date_ms"])
                if d > when or d < start.date().isoformat():
                    continue
                o, h, low, c, vol = [
                    value(row, k)
                    for k in (
                        "open_price",
                        "high_price",
                        "low_price",
                        "close_price",
                        "volume",
                    )
                ]
                if d in bars or not 0 < low <= min(o, c) <= max(o, c) <= h:
                    raise ValueError("bad candle")
                bars[d] = [d, o, c, h, low, vol]
        except CACHE_ERRORS:
            continue
        if when in bars:
            result[code] = [bars[d] for d in sorted(bars)[-70:]]
    return result


def ladder_view(desk, series, when):
    when = when or max(series)
    if when not in series:
        raise ValueError("date outside ladder")
    codes = tuple(dict.fromkeys(r[0] for r in series[when]))
    quotes = {}
    for i in range(0, len(codes), 10):
        batch = codes[i : i + 10]
        try:
            data = cached(
                ("ladder-bars", when, batch),
                120 if when == max(series) else 21600,
                lambda: ladder_batch(desk.hithink_key, when, batch),
            )
            quotes.update(data)
        except CACHE_ERRORS:
            continue
    if len(quotes) < len(codes):
        desk.notes.append("部分个股缺少当日日线，已保留榜单。")
    return dict(
        source="同花顺",
        dates=sorted(series, reverse=True),
        asof=when,
        rows=series[when],
        quotes=quotes,
    )


def view(desk, task, req):
    key = desk.hithink_key
    code = req.get("code", "")
    kind = req.get("kind", "industry")
    if task == "statements":
        check(code)
        if code not in desk.feed.stocks():
            raise ValueError("invalid symbol")
    if task == "members" and kind not in ("industry", "concept"):
        raise ValueError("invalid kind")

    def load():
        if task in ("industry", "concept"):
            return boards(key, task)
        if task == "members":
            return members(key, kind, code)
        if task == "statements":
            return statements(key, code)
        if task == "limits":
            return limits(key)
        return special(key, task)

    try:
        ttl = {
            "limits": 90,
            "ladder": 120,
            "billboard": 600,
            "statements": 3600,
            "members": 3600,
            "calendar": 1800,
        }.get(task, 300)
        result = cached(
            (
                "ths",
                task,
                code if task in ("members", "statements") else "",
                kind if task == "members" else "",
            ),
            ttl,
            load,
        )
        if task == "ladder":
            return ladder_view(desk, result["series"], req.get("day"))
        return dict(source="同花顺", **result)
    except CACHE_ERRORS:
        if task not in ("industry", "concept", "billboard"):
            raise
        desk.notes.append("同花顺数据暂不可用，已切换至原行情源。")
        return None
