"""Optional, server-side HiThink REST quotes for interactive views only."""

import math
from datetime import datetime, timedelta
from time import monotonic
from threading import Lock, RLock

import httpx

from .desk import CN_TIME, FUNDS, INDEX, CACHE_ERRORS
from .markets import check

BASE = "https://fuyao.aicubes.cn/api/"
ADJUST = {"0": "none", "1": "forward", "2": "backward"}
_lock = RLock()
_load_locks = [Lock() for _ in range(32)]
_pause_until = 0.0
_memory = {}


def request(key, path, params):
    global _pause_until
    if monotonic() < _pause_until:
        raise ValueError("HiThink cooldown")
    try:
        r = httpx.get(
            BASE + path,
            params=params,
            headers={"X-api-key": key},
            timeout=5,
            follow_redirects=False,
        )
        if r.status_code != 200:
            raise ValueError("HTTP failure")
        body = r.json()
        if (
            type(body["code"]) is not int
            or body["code"] != 0
            or not isinstance(body["data"], dict)
        ):
            raise ValueError("service error")
        return body["data"]
    except CACHE_ERRORS:
        _pause_until = monotonic() + 60
        raise ValueError("HiThink unavailable") from None


def value(row, field):
    x = row[field]
    if type(x) not in (int, float) or not math.isfinite(x) or x < 0:
        raise ValueError("invalid price or volume")
    return x


def stamp(ms):
    if (
        type(ms) is not int
        or not 631123200000
        <= ms
        <= int(datetime.now(CN_TIME).timestamp() * 1000) + 60000
    ):
        raise ValueError("invalid timestamp")
    return datetime.fromtimestamp(ms / 1000, CN_TIME)


def snapshot(key, code, name, fund=False):
    check(code)
    path, param = (
        ("fund/market/snapshot", "thscode")
        if fund
        else ("a-share/prices/snapshot", "thscodes")
    )
    data = request(key, path, {param: code})
    (row,) = data["item"]
    if not isinstance(row, dict) or row["thscode"] != code:
        raise ValueError("symbol mismatch")
    dt = stamp(data["timestamp"])
    price = value(row, "last_price")
    prev = value(row, "prev_price")
    if min(price, prev) <= 0:
        raise ValueError("no price")

    def optional(k):
        return None if row.get(k) is None else value(row, k)

    amount = optional("turnover")
    vol = optional("volume")
    return dict(
        code=code,
        name=name,
        source="同花顺",
        stamp=dt.strftime("%Y-%m-%d %H:%M:%S"),
        price=price,
        previous=prev,
        change=100 * (price / prev - 1),
        open=optional("open_price"),
        high=optional("high_price"),
        low=optional("low_price"),
        volume=None if vol is None else vol / 100,
        amount=None if amount is None else amount / 10000,
        turn=optional("turnover_ratio_pct"),
        pe=None,
    )


def daily(key, code, adjust):
    check(code)
    now = datetime.now(CN_TIME)
    begin = now - timedelta(days=600)
    data = request(
        key,
        "a-share/prices/historical",
        dict(
            thscode=code,
            interval="1d",
            adjust=ADJUST[adjust],
            start=int(begin.timestamp() * 1000),
            end=int(now.timestamp() * 1000),
        ),
    )
    if data.get("thscode", code) != code:
        raise ValueError("symbol mismatch")
    bars = []
    for row in data["item"]:
        day = stamp(row["date_ms"]).replace(hour=0, minute=0, second=0, microsecond=0)
        if day.date() < begin.date():
            raise ValueError("out of range")
        o, h, low, c = [
            value(row, k + "_price") for k in ("open", "high", "low", "close")
        ]
        if not 0 < low <= min(o, c) <= max(o, c) <= h:
            raise ValueError("invalid bar")
        bars.append(
            dict(
                timestamp=int(day.timestamp() * 1000),
                open=o,
                high=h,
                low=low,
                close=c,
                volume=value(row, "volume") / 100,
                turnover=None
                if row.get("turnover") is None
                else value(row, "turnover"),
            )
        )
    bars.sort(key=lambda b: b["timestamp"])
    if not bars or len({b["timestamp"] for b in bars}) != len(bars):
        raise ValueError("missing or duplicate bars")
    return bars[-360:]


def cached(tag, ttl, load):
    # Never serialize unrelated quote traffic behind large sector downloads.
    # Catalog lookups may be nested inside sector requests.
    guard = _load_locks[hash(tag) % len(_load_locks)] if tag[0] != "catalog" else None
    if guard is not None:
        guard.acquire()
    try:
        with _lock:
            until, data = _memory.get(tag, (0, None))
            if until > monotonic():
                return data
        data = load()
        with _lock:
            if len(_memory) >= 128:
                _memory.pop(next(iter(_memory)))
            _memory[tag] = (monotonic() + ttl, data)
        return data
    finally:
        if guard is not None:
            guard.release()


def chart(desk, key, code, period, adjust):
    if code in INDEX or adjust not in ADJUST:
        return None
    fund = code in FUNDS
    name = FUNDS[code] if fund else desk.feed.stocks()[code][0]
    try:
        q = cached(("quote", code), 60, lambda: snapshot(key, code, name, fund))
    except CACHE_ERRORS:
        desk.notes.append("同花顺快照不可用，已请求腾讯报价。")
        q = desk.quote(code)
    bars = None
    if not fund and period == "101":
        try:
            bars = cached(("day", code, adjust), 300, lambda: daily(key, code, adjust))
        except CACHE_ERRORS:
            desk.notes.append("同花顺日线不可用，已请求原行情源。")
    return dict(
        quote=q,
        bars=bars or desk.bars(code, period, adjust),
        barSource="同花顺" if bars else "东方财富 / 腾讯",
        stock=not fund,
    )
