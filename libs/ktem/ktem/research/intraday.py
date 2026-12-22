"""Day-matched minute prices for the desk. Do not interpolate missing sessions."""

import json
import re
from datetime import datetime

import httpx
from .desk import CACHE_ERRORS, number, symbol as stock_symbol
from .hithink import cached
from .markets import check


def parse(body, symbol, expected=""):
    # Data is JSONP. Never execute scripts.
    row = json.loads(body[body.index("{") : body.rindex("}") + 1])[symbol]
    return validated(row, expected, "同花顺")


def validated(row, expected, source):
    day = datetime.strptime(row["date"], "%Y%m%d").date().isoformat()
    if expected and day != expected:
        raise ValueError("交易日期不符")
    prev = number(row["pre"])
    if not prev or prev <= 0 or row.get("stop") in (1, "1"):
        raise ValueError("无有效昨收")
    points = []
    for item in row["data"].split(";"):
        if not item:
            continue
        time, price, *_ = item.split(",")
        if not re.fullmatch(r"[012]\d[0-5]\d", time) or not (
            "0930" <= time <= "1130" or "1300" <= time <= "1500"
        ):
            continue
        val = number(price)
        if val and val > 0 and (not points or time > points[-1][0]):
            points.append([time, val])
    if not points:
        raise ValueError("暂无分时")
    return dict(
        source=source,
        day=day,
        prev=prev,
        points=points,
        change=(points[-1][1] / prev - 1) * 100,
    )


def minute(code, expected=""):
    if code.endswith(".TI"):
        if not re.fullmatch(r"88\d{4}\.TI", code):
            raise ValueError("无效板块")
        prefix = "bk"
    else:
        check(code)
        prefix = "hs"
    symbol = prefix + "_" + code[:6]

    def load():
        for attempt in range(2 if prefix == "bk" else 1):
            try:
                r = httpx.get(
                    "https://d.10jqka.com.cn/v6/time/" + symbol + "/last.js",
                    headers={
                        "Referer": "https://stockpage.10jqka.com.cn/",
                        "User-Agent": "Mozilla/5.0",
                    },
                    timeout=5,
                )
                r.raise_for_status()
                return parse(r.content.decode("gb18030"), symbol, expected)
            except CACHE_ERRORS:
                if prefix == "bk" and attempt:
                    raise
        sym = stock_symbol(code)
        response = httpx.get(
            "https://web.ifzq.gtimg.cn/appstock/app/day/query",
            params={"code": sym},
            timeout=5,
        )
        response.raise_for_status()
        days = response.json()["data"][sym]["data"]
        session = (
            next((d for d in days if d["date"] == expected.replace("-", "")), None)
            if expected
            else max(days, key=lambda d: d["date"])
        )
        if not session:
            raise ValueError("该交易日没有分时")
        row = dict(
            date=session["date"],
            pre=session["prec"],
            data=";".join(",".join(item.split()[:2]) for item in session["data"]),
        )
        return validated(row, expected, "腾讯财经")

    return cached(("minute", code, expected), 90, load)


def batch(desk, request):
    codes = list(dict.fromkeys(request.get("codes", "").split(",")))
    if not 1 <= len(codes) <= 11:
        raise ValueError("单次最多 11 只")
    when = request.get("day", "")
    if when:
        datetime.strptime(when, "%Y-%m-%d")

    def one(c):
        try:
            return c, minute(c, when)
        except CACHE_ERRORS:
            return c, None

    return dict(desk.many(codes, one))
