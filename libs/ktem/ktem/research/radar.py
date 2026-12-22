"""Read-only adapter to H-Jett/etf-radar. No upstream scripts are executed."""

import re
import time
from datetime import date
import httpx
from .desk import FUNDS, fallback_bars, number
from .lab import bar_day

SOURCE = "https://h-jett.github.io/etf-radar/data/"


def get(path):
    for attempt in range(3):
        try:
            return read_json(path)
        except httpx.HTTPStatusError as exc:
            if exc.response.status_code not in (502, 503, 504) or attempt == 2:
                raise
        except httpx.TransportError:
            if attempt == 2:
                raise
        time.sleep(0.5 * (attempt + 1))


def read_json(path):
    with httpx.stream("GET", SOURCE + path + ".json", timeout=8) as response:
        response.raise_for_status()
        body = bytearray()
        for chunk in response.iter_bytes():
            body.extend(chunk)
            if len(body) > 5_000_000:
                raise ValueError("数据过大")
    import json

    return json.loads(body)


def clean_series(raw, key, fields):
    days = [date.fromisoformat(x).isoformat() for x in raw[key]]
    if not days or days != sorted(set(days)):
        raise ValueError("日期不完整")
    rows = {}
    for name, record in raw["industries"].items():
        arrays = [[number(x) for x in record[f]] for f in fields]
        if any(len(a) != len(days) for a in arrays):
            raise ValueError("日期未对齐")
        rows[name] = arrays
    return days, rows


def snapshot(desk):
    def load():
        meta = get("meta")
        report = date.fromisoformat(meta["report_date"]).isoformat()
        trade = date.fromisoformat(meta["trade_date"]).isoformat()
        funds = get("etfs")
        if not funds or len(funds) != meta["num_nt_etfs"]:
            raise ValueError("ETF 数量不一致")
        items = []
        for row in funds:
            code = row["code"] + "." + row["exchange"].upper()
            if not re.fullmatch(r"(5[0-9]{5}\.SH|1[0-9]{5}\.SZ)", code):
                raise ValueError("ETF 代码异常")
            holders = [
                [h["name"], number(h["amount"]), number(h["ratio"])]
                for h in row["nt_holders"]
            ]
            items.append(
                dict(
                    code=code,
                    name=row["name"],
                    industry=row["industry"],
                    holders=holders,
                    report=date.fromisoformat(row["report_date"]).isoformat(),
                    amount=number(row["nt_amount"]),
                    previous=number(row["nt_amount_prev"]),
                    ratio=number(row["nt_ratio"]),
                    previousDate=row["prev_report_date"],
                )
            )
        if len(set(i["code"] for i in items)) != len(items):
            raise ValueError("重复基金")
        days, groups = clean_series(
            get("holders/periods"), "periods", ["nt_amount", "nt_ratio"]
        )
        years = sorted(
            {int(y) for y in meta["series_years"] if 2010 <= int(y) <= int(trade[:4])}
        )
        if report not in days or not years:
            raise ValueError("报告期不一致")
        return dict(
            report=report,
            trade=trade,
            items=items,
            years=years,
            dates=days,
            groups=groups,
        )

    return desk.cached("radar-snapshot", 10800, load)


def radar(desk):
    info = snapshot(desk)

    def year(y):
        def load():
            days, groups = clean_series(
                get("trends/" + str(y)), "dates", ["total_share"]
            )
            if any(int(x[:4]) != y for x in days):
                raise ValueError("错年")
            return days, groups

        return desk.cached(
            "radar-trend-" + str(y), 10800 if y == info["years"][-1] else 2592000, load
        )

    chunks = desk.many([str(y) for y in info["years"]], lambda y: year(int(y)))
    if not chunks:
        raise ValueError("缺少趋势数据")
    days = []
    totals = {item["industry"]: [] for item in info["items"]}
    for dates, groups in chunks:
        if days and int(dates[0][:4]) != int(days[-1][:4]) + 1:
            days.append(str(int(days[-1][:4]) + 1) + "-01-01")
            for series in totals.values():
                series.append(None)
        days.extend(dates)
        for name, values in totals.items():
            values.extend(groups.get(name, [[None] * len(dates)])[0])
    from .etf_check import reconcile

    audit = reconcile(desk, info, days, totals)
    return dict(**info, days=days, totals=totals, audit=audit)


def candles(desk, code):
    from .fund_directory import load

    if (
        code not in FUNDS
        and code not in load(desk.root).get("funds", {})
        and code not in {f["code"] for f in snapshot(desk)["items"]}
    ):
        raise ValueError("无效 ETF")

    def load():
        data = fallback_bars(code, "101", "0")
        if not data or not any(b["low"] > 0 for b in data):
            raise ValueError("暂无日线")
        return [
            [bar_day(b), b["open"], b["close"], b["high"], b["low"], b["volume"]]
            for b in data
            if b["low"] > 0
        ]

    result = dict(code=code, bars=desk.cached("etf-k-" + code, 300, load))
    if desk.hithink_key:
        from .hithink import cached, snapshot as fund_quote
        from .desk import CACHE_ERRORS

        try:
            result["quote"] = cached(
                ("fund", code),
                60,
                lambda: fund_quote(desk.hithink_key, code, code, True),
            )
        except CACHE_ERRORS:
            desk.notes.append("同花顺快照不可用，仍显示腾讯日线。")
    return result
