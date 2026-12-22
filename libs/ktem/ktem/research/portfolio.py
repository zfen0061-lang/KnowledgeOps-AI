"""Replay a fixed watchlist using only lagged signals, without brokerage access."""

from .lab import bar_day, factors, rank
from .desk import INDEX, FUNDS


def prepare(series, cfg):
    if len(series) < 2:
        raise ValueError("请先关注至少两只 A 股个股")
    times = None
    for bars in series.values():
        days = [bar_day(b) for b in bars]
        if days != sorted(set(days)) or any(
            min(b["open"], b["close"]) <= 0 for b in bars
        ):
            raise ValueError("日线价格或日期异常")
        if times is not None and days != times:
            raise ValueError("交易日不一致，无法安全对齐，请检查停牌和缺失行情")
        times = days
    start = len(times) - cfg["days"]
    if start < max(22, cfg["slow"] + 11):
        raise ValueError("预热期不足，请缩短回放区间")
    values = {c: factors(b, cfg) for c, b in series.items()}
    plan = {}
    for i in range(start, len(times), cfg["step"]):
        candidates = []
        for c, b in series.items():
            v = sum(row["volume"] for row in b[i - 6 : i - 1]) / 5
            if b[i - 1]["volume"] <= 0:
                continue
            candidates.append(
                (
                    c,
                    c,
                    [
                        values[c][i - 1],
                        100 * (b[i - 1]["close"] / b[i - 21]["close"] - 1),
                        b[i - 1]["volume"] / v if v else None,
                    ],
                    "",
                )
            )
        plan[i] = [r["code"] for r in rank(candidates, cfg)][: cfg["top"]]
    return times, start, plan


def simulate(series, prepared, cost):
    times, start, plan = prepared
    fee = cost / 10000
    cash = peak = 1.0
    units = {c: 0.0 for c in series}
    dd = 0.0
    curve = []
    ledger = []
    allocation = {c: [] for c in series}
    skips = 0
    expenses = 0.0
    baseline = {c: 0.0 for c in series}
    reserve = 1.0
    for i in range(start, len(times)):
        if i in plan:
            target = plan[i]
            opening = {c: b[i]["open"] for c, b in series.items()}
            nav = cash + sum(units[c] * opening[c] for c in series)
            change = {
                c: (nav / len(target) if c in target else 0) - units[c] * opening[c]
                for c in series
            }
            buys = []
            sells = []
            deals = 0
            for c, x in list(change.items()):
                b = series[c][i]
                if abs(x) < 1e-10 or b["volume"] <= 0 or b["high"] == b["low"]:
                    skips += int(abs(x) >= 1e-10)
                    change[c] = 0.0
                elif x < 0:
                    sells.append(c)
                    cash += (-x) * (1 - fee)
                    expenses += (-x) * fee
                    units[c] = max(0.0, units[c] + x / opening[c])
                    deals += 1
            need = sum(max(x, 0) for x in change.values()) * (1 + fee)
            scale = min(1.0, max(0.0, cash) / need) if need else 0.0
            for c, x in change.items():
                if x * scale > 1e-10:
                    buys.append(c)
                    cash -= x * scale * (1 + fee)
                    units[c] += x * scale / opening[c]
                    expenses += x * scale * fee
                    deals += 1
            ledger.append(
                [
                    times[i - 1],
                    times[i],
                    target,
                    [c for c, v in units.items() if v > 1e-10],
                    deals,
                    buys,
                    sells,
                ]
            )
        nav = cash + sum(units[c] * b[i]["close"] for c, b in series.items())
        for c, b in series.items():
            allocation[c].append(100 * units[c] * b[i]["close"] / nav)
            if not baseline[c] and b[i]["volume"] > 0 and b[i]["high"] != b[i]["low"]:
                baseline[c] = 1 / len(series) / b[i]["open"] / (1 + fee)
                reserve -= 1 / len(series)
        base = reserve + sum(baseline[c] * b[i]["close"] for c, b in series.items())
        peak = max(nav, peak)
        dd = min(dd, nav / peak - 1)
        curve.append([times[i], nav, base])
    periods = []
    for j in range(3):
        left = j * len(curve) // 3
        right = (j + 1) * len(curve) // 3 - 1
        periods.append(
            [
                curve[left][0],
                curve[right][0],
                *[
                    100 * (curve[right][k] / (curve[left - 1][k] if left else 1) - 1)
                    for k in [1, 2]
                ],
            ]
        )
    return dict(
        gain=100 * (nav - 1),
        benchmark=100 * (base - 1),
        drawdown=100 * dd,
        expenses=expenses * 100,
        curve=curve,
        ledger=ledger,
        allocation=allocation,
        periods=periods,
        skips=skips,
    )


def portfolio(desk, user, cfg):
    if cfg["kind"] not in ("ma", "macd"):
        raise ValueError("暂支持双均线及 MACD 组合")
    codes = [c for c in desk.watch(user) if c not in INDEX and c not in FUNDS]
    if len(codes) < 2:
        raise ValueError("请到个股页关注至少两家公司后重试")
    from .history import window, compare, summary

    def load(c):
        try:
            return c, window(desk, c, cfg)
        except ValueError as exc:
            return c, str(exc)

    loaded = dict(desk.many(codes, load))
    for c, result in loaded.items():
        if isinstance(result, str):
            raise ValueError(
                "数据覆盖不足 " + c + "，请检查上市日期和停牌情况或缩短区间"
            )
    series = {c: result[0] for c, result in loaded.items()}
    counts = {result[1] for result in loaded.values()}
    if len(counts) > 1:
        raise ValueError("个股交易日数量不同，可能存在停牌，请缩短区间")
    if counts:
        cfg = {**cfg, "days": counts.pop()}
    if len(series) != len(codes) or desk.notes:
        raise ValueError("部分日线未成功刷新，已暂停组合回测")
    length = min(cfg["days"] + 160, min(map(len, series.values())))
    series = {c: b[-length:] for c, b in series.items()}
    results = []
    for kind in [cfg["kind"], "macd" if cfg["kind"] == "ma" else "ma"]:
        settings = (
            cfg
            if kind == cfg["kind"]
            else {
                **cfg,
                "kind": kind,
                "fast": 12 if kind == "macd" else 5,
                "slow": 26 if kind == "macd" else 20,
                "m0": 0,
                "m1": None,
                "m2": None,
                "w0": 50,
                "w1": 25,
                "w2": 25,
            }
        )
        plan = prepare(series, settings)
        result = simulate(series, plan, cfg["cost"])
        result.update(kind=kind, stress=simulate(series, plan, cfg["cost"] * 2)["gain"])
        results.append(result)
    market = compare(desk, cfg, results[0]["curve"])
    return dict(
        codes=codes,
        capital=cfg.get("capital", 100000),
        assets={
            c: [
                [row[k] for k in ("open", "close", "high", "low")]
                for row in b[-cfg["days"] :]
            ]
            for c, b in series.items()
        },
        results=results,
        market=market,
        stats=summary(results[0]["curve"], market),
        other=summary(results[1]["curve"], market)[0],
    )
