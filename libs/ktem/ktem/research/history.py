"""Historical research windows. Never pad an unavailable benchmark or invent a fill."""

from datetime import date, datetime
from .desk import INDEX, CN_TIME, symbol, fetch, parse_bars, number
from .lab import bar_day


def options(req):
    market = req.get("market", "000300.SH")
    if market not in INDEX:
        raise ValueError("请选择可用的对照指数")
    start, end = req.get("begin", ""), req.get("finish", "")
    if start or end:
        today = datetime.now(CN_TIME).date()
        if not start or not end:
            raise ValueError("请选择完整的起止日期")
        try:
            a, b = date.fromisoformat(start), date.fromisoformat(end)
        except ValueError:
            raise ValueError("日期格式无效") from None
        if (
            a.isoformat() != start
            or b.isoformat() != end
            or not date(1991, 1, 1) <= a < b <= today
        ):
            raise ValueError("开始日期须早于结束日期，结束日期不可晚于今天")
    return dict(market=market, begin=start, finish=end)


def block(code, year):
    sym = symbol(code)
    mode = "" if code in INDEX else "hfq"
    params = dict(param=f"{sym},day,{year}-01-01,{year + 1}-12-31,640,{mode}")
    data = fetch("https://web.ifzq.gtimg.cn/appstock/app/fqkline/get", params)["data"]
    if not data:
        return []
    rows = data[sym].get(mode + "day", [])
    if not rows:
        return []
    if len(rows) >= 640:
        raise ValueError("历史分页可能截断")
    if code in INDEX:
        # Vendor index extrema can be inconsistent. The proxy uses only open,
        # close and volume. Discard unused fields without changing prices.
        bars = []
        for row in rows:
            op, cl, vol = (number(row[i]) for i in (1, 2, 5))
            if None in (op, cl, vol) or min(op, cl) <= 0 or vol < 0:
                raise ValueError("指数开收盘或成交量异常")
            # The chart may show verified wicks, but they never affect index fills.
            try:
                high, low = number(row[3]), number(row[4])
                if not (0 < low <= min(op, cl) <= max(op, cl) <= high):
                    high = low = None
            except (ValueError, TypeError):
                high = low = None
            ts = datetime.fromisoformat(row[0]).replace(tzinfo=CN_TIME)
            bars.append(
                dict(
                    timestamp=int(ts.timestamp() * 1000),
                    open=op,
                    close=cl,
                    volume=vol,
                    high=high,
                    low=low,
                    extrema_checked=True,
                )
            )
    else:
        lines = [",".join(map(str, row[:6])) + ",-" for row in rows]
        bars = parse_bars(
            dict(
                code=code[:6], market="1" if code.endswith(".SH") else "0", klines=lines
            ),
            code,
        )
    if len(bars) != len(rows) or any(
        not year <= int(bar_day(r)[:4]) <= year + 1 for r in bars
    ):
        raise ValueError("历史行情重复、错期或价格异常")
    return bars


def window(desk, code, cfg):
    if not cfg.get("begin"):
        bars = desk.bars(code, "101", "0" if code in INDEX else "1")
        if len(bars) < cfg["days"]:
            raise ValueError("日线覆盖不足")
        return bars, cfg["days"]
    start, end = cfg["begin"], cfg["finish"]
    today = datetime.now(CN_TIME).date()
    year = max(1990, int(start[:4]) - 1)
    bars = []
    for y in range(year - year % 2, int(end[:4]) + 1, 2):
        ttl = 3600 if y + 1 >= today.year else 86400 * 30
        rows = desk.cached(f"long-{code}-{y}", ttl, lambda: block(code, y))
        bars.extend(r for r in rows if bar_day(r) <= end)
    days = [bar_day(b) for b in bars]
    if days != sorted(set(days)) or any(min(b["open"], b["close"]) <= 0 for b in bars):
        raise ValueError("日线日期或价格异常")
    count = sum(d >= start for d in days)
    if count < 20:
        raise ValueError(f"标的 {code} 可用交易日不足 20 个，请检查上市时间或调整日期")
    selected = days[-count:]
    if (
        (date.fromisoformat(selected[0]) - date.fromisoformat(start)).days > 12
        or (date.fromisoformat(end) - date.fromisoformat(selected[-1])).days > 12
        or any(
            (date.fromisoformat(b) - date.fromisoformat(a)).days > 18
            for a, b in zip(selected, selected[1:])
        )
    ):
        raise ValueError(f"标的 {code} 历史覆盖不完整或存在长时间停牌，请缩短区间")
    return bars, count


def compare(desk, cfg, curve, primary=None):
    code = cfg.get("market", "000300.SH")
    bars = primary if primary is not None else window(desk, code, cfg)[0]
    by_day = {bar_day(b): b for b in bars}
    dates = [row[0] for row in curve]
    if any(d not in by_day for d in dates):
        raise ValueError("对照指数无法覆盖全部回测日期，请更换指数或缩短区间")
    base = by_day[dates[0]]["open"]
    if base <= 0:
        raise ValueError("指数开盘价格异常")
    values = [by_day[d]["close"] / base for d in dates]
    return dict(
        code=code,
        name=INDEX[code],
        values=values,
        gain=100 * (values[-1] - 1),
        extra=sum(dates[0] <= d <= dates[-1] for d in by_day) - len(dates),
    )


def statistics(values):
    peak = 1.0
    dd = 0.0
    for v in values:
        peak = max(peak, v)
        dd = min(dd, v / peak - 1)
    return 100 * dd


def summary(curve, market):
    duration = (date.fromisoformat(curve[-1][0]) - date.fromisoformat(curve[0][0])).days
    tracks = [
        [x[1] for x in curve],
        [x[2] for x in curve],
        market["values"] if market else None,
    ]
    from .risk import scenarios, analyze

    dates = [r[0] for r in curve]
    cases = scenarios(dates, tracks[0])
    return [
        dict(
            **(cases[0] if v is tracks[0] else analyze(dates, v)),
            scenarios=cases if v is tracks[0] else None,
            annual=100 * (v[-1] ** (365.2425 / duration) - 1)
            if duration >= 365
            else None,
        )
        for v in tracks
        if v is not None
    ]
