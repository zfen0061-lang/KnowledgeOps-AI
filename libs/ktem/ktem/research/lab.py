"""A-share strategy experiments. No model credentials, brokers or order execution."""

import json
import math
import re
from datetime import datetime
from threading import RLock
from bisect import bisect_left, bisect_right

from .desk import (
    CN_TIME,
    STATE,
    CACHE_ERRORS,
    default_end,
    fetch,
    report,
    INDEX,
    FUNDS,
    number,
)
from .markets import check, save

_lock = RLock()
# weights correspond to the three displayed measurements. No learned coefficients.
RECIPES = {
    "value": (
        "估值与盈利",
        "市盈率上限",
        "加权 ROE %",
        "每股经营现金流 / 元",
        [50, 30, 20],
        [25, 5, 0],
        "仅我的关注。正市盈率越低得分越高，ROE 和经营现金流越高得分越高。",
    ),
    "quality": (
        "盈利质量",
        "总营收同比 %",
        "归母同比 %",
        "加权 ROE %",
        [30, 30, 40],
        [0, 0, 8],
        "年初至报告期末，归母盈利且每股经营现金流为正。",
    ),
    "leader": (
        "连板观察",
        "连板数",
        "封单 / 成交额 %",
        "炸板次数上限",
        [40, 35, 25],
        [1, 0, 3],
        "连续封板的天数越多、封单相对成交额越大、炸板越少，排名越靠前。晋级率是上期封板样本本期连板的比例。榜单不代表次日可买入。",
    ),
    "holder": (
        "机构持仓",
        "占总股本 %",
        "股数增减 / 万股",
        "持股 / 万股",
        [100, 0, 0],
        [1, None, None],
        "单一机构定期披露，比例分母为总股本，无法识别每日净买卖。持股比例与股数可能因股本变化不同步。",
    ),
    "etf": (
        "沪市 ETF 份额",
        "份额变动 %",
        "份额增量 / 万份",
        "总份额 / 万份",
        [60, 30, 10],
        [0, 0, 0],
        "上交所相邻两次有效快照。净申赎与持有人交易不同。",
    ),
    "ma": (
        "双均线",
        "快慢线差距 %",
        "20 日涨幅 %",
        "成交量 / 近 5 日均量",
        [50, 25, 25],
        [0, None, None],
        "自选股快线不低于慢线，可回放上下穿信号。",
    ),
    "macd": (
        "MACD 交叉",
        "DIF − DEA",
        "20 日涨幅 %",
        "成交量 / 近 5 日均量",
        [50, 25, 25],
        [0, None, None],
        "自选股 DIF 不低于 DEA。信号周期默认 9，回放按交叉触发。",
    ),
}


def validate(req):
    kind = req.get("kind")
    if kind not in RECIPES:
        raise ValueError("选择策略模板")

    def val(key, lo, hi, default, integer=False):
        s = req.get(key, "" if default is None else str(default))
        if s == "" and default is None:
            return None
        try:
            x = float(s)
        except (TypeError, ValueError):
            raise ValueError("请输入有效数字")
        if not math.isfinite(x) or not lo <= x <= hi or integer and x != int(x):
            raise ValueError(f"参数范围 {lo} 到 {hi}")
        return int(x) if integer else x

    name = req.get("name", "").strip()
    if not 1 <= len(name) <= 30:
        raise ValueError("策略名称应为 1–30 个字")
    cfg = dict(
        kind=kind,
        name=name,
        scope=req.get("scope", "all"),
        top=val("top", 1, 30, 5, True),
        step=val("step", 1, 60, 5, True),
        track=req.get("track") == "on",
        org=val("org", 0, 2, 0, True),
        fast=val("fast", 2, 60, 5 if kind == "ma" else 12, True),
        slow=val("slow", 3, 120, 20 if kind == "ma" else 26, True),
        cost=val("cost", 0, 300, 10),
        capital=val("capital", 100, 1e10, 100000),
        position=val("position", 1, 100, 100),
        slip=val("slip", 0, 300, 0),
        tax=val("tax", 0, 300, 0),
        signal=val("signal", 2, 60, 9, True),
        exit=val("exit", 0, 100, 0.5),
        days=val("days", 20, 300, 180, True),
        sector=req.get("sector", "").strip()[:16],
    )
    if cfg["scope"] not in ("all", "watch"):
        raise ValueError("股票范围无效")
    if cfg["fast"] >= cfg["slow"]:
        raise ValueError("短周期必须小于长周期")
    for i in range(3):
        cfg[f"w{i}"] = val(f"w{i}", 0, 100, RECIPES[kind][4][i])
        cfg[f"m{i}"] = val(f"m{i}", -1e12, 1e12, RECIPES[kind][5][i])
    if not sum(cfg[f"w{i}"] for i in range(3)):
        raise ValueError("请至少保留一个正权重")
    if kind == "leader" and (
        cfg["m0"] < 1
        or cfg["m0"] % 1
        or cfg["m1"] < 0
        or cfg["m2"] < 0
        or cfg["m2"] % 1
    ):
        raise ValueError("连板天数须为正整数，炸板次数须为非负整数，封单占比不能为负。")
    if kind == "holder" and not cfg["exit"] < cfg["m0"] <= 100:
        raise ValueError("进入比例须高于退出比例且不超过 100%")
    if kind in ("ma", "macd"):
        for key, maximum in (("holdDays", 250), ("lossPct", 100), ("profitPct", 1000)):
            value = val(key, 0, maximum, 0, key == "holdDays")
            if value:
                cfg[key] = value
    if kind in ("ma", "macd", "holder"):
        from .history import options

        opts = options(req)
        if opts["begin"] or opts["market"] != "000300.SH":
            cfg.update(opts)
        if req.get("instrument"):
            if kind == "holder" or req["instrument"] not in INDEX:
                raise ValueError("无效的指数标的")
            cfg["instrument"] = req["instrument"]
    if req.get("code"):
        cfg["code"] = req["code"].strip()[:10]
    return cfg


def rank(rows, cfg):
    weights = [cfg[f"w{i}"] for i in range(3)]
    valid = []
    for row in rows:
        for i, v in enumerate(row[2]):
            low = cfg[f"m{i}"]
            if v is None and (weights[i] or low is not None):
                break
            if low is not None and (
                v > low
                if (cfg["kind"], i) in {("leader", 2), ("value", 0)}
                else v < low
            ):
                break
        else:
            valid.append(row)
    series = [sorted(r[2][i] for r in valid) if weights[i] else [] for i in range(3)]
    results = []
    for c, n, values, reason in valid:
        parts = []
        for i, (v, w, a) in enumerate(zip(values, weights, series)):
            p = (
                (bisect_left(a, v) + bisect_right(a, v) - 1) / (2 * (len(a) - 1))
                if len(a) > 1
                else 0.5
            )
            if (cfg["kind"], i) in {("leader", 2), ("value", 0)}:
                p = 1 - p
            parts.append(round(100 * p * w / sum(weights), 2))
        results.append(
            dict(
                code=c,
                name=n,
                values=values,
                reason=reason,
                parts=parts,
                score=round(sum(parts), 2),
            )
        )
    return sorted(results, key=lambda r: (-r["score"], r["code"]))


def zt(day):
    source = fetch(
        "https://push2ex.eastmoney.com/getTopicZTPool",
        dict(
            ut="7eea3edcaed734bea9cbfc24409ed989",
            dpt="wz.ztzt",
            Pageindex=0,
            pagesize=500,
            sort="fbt:asc",
            date=day,
        ),
    )
    d = source["data"]
    if not d or str(d["qdate"]) != day or not d["pool"] or len(d["pool"]) != d["tc"]:
        raise ValueError("缺完整涨停池")
    return d["pool"]


def ladder(desk):
    # Locate the previous exchange session using index bars, not calendar subtraction.
    dates = [
        bar_day(r).replace("-", "") for r in desk.bars("000001.SH") if r["volume"] > 0
    ]

    def read(day):
        return desk.cached("zt-" + day, 300, lambda: zt(day))

    latest = dates[-1]
    rows = read(latest)
    summary = "截至 " + latest + " · 东方财富涨停池，盘中可能变化"
    try:
        prev = read(dates[-2])
        now = {r["c"]: r["lbc"] for r in rows}

        def rate(sample):
            if not sample:
                return "无样本"
            count = sum(now.get(r["c"], 0) == r["lbc"] + 1 for r in sample)
            return f"{count}/{len(sample)}（{count / len(sample):.1%}）"

        summary += " · 上一交易日封板样本晋级 " + rate(prev)
        for label, prefix in (("创业板", ("300", "301")), ("科创板", ("688", "689"))):
            summary += f" · {label} " + rate(
                [r for r in prev if r["c"].startswith(prefix)]
            )
    except CACHE_ERRORS:
        summary += " · 前一交易日缺数据，晋级率未知"
    result = []
    for r in rows:
        code = r["c"] + (
            ".SH"
            if r["m"] == 1
            else ".BJ"
            if r["c"].startswith(("4", "8", "9"))
            else ".SZ"
        )
        if not r.get("amount"):
            continue
        result.append(
            (
                code,
                r["n"],
                [r["lbc"], 100 * r["fund"] / r["amount"], r["zbc"]],
                f"{r['hybk']} · 首封 {str(r['fbt']).zfill(6)[:2]}:{str(r['fbt']).zfill(6)[2:4]} · 封板资金 {r['fund'] / 1e8:.2f} 亿",
            )
        )
    return summary, result


def disclosures(desk, org, code="", end=""):
    if code:
        check(code)
    else:
        datetime.strptime(end, "%Y-%m-%d")

    def load():
        where = ('(HOLDER_NAME in ("' + '","'.join(STATE) + '"))') + (
            f'(SECUCODE="{code}")' if code else f"(END_DATE='{end}')"
        )
        rows = report("RPT_DMSK_HOLDERS", where, "END_DATE", size=50, all_pages=True)
        latest = {}
        for r in rows:
            c = r["SECUCODE"]
            day = r["END_DATE"][:10]
            if (
                (code and c != code)
                or (end and day != end)
                or r["HOLDER_NAME"] != STATE[org]
                or r["REPORT_TYPE"] != "定期报告"
            ):
                continue
            if not re.fullmatch(r"\d{6}\.(SH|SZ|BJ)", c) or not r.get("NOTICE_DATE"):
                continue
            date = r["NOTICE_DATE"][:10]
            if date < day or date > datetime.now(CN_TIME).date().isoformat():
                continue
            ratio = number(r["HOLD_RATIO"])
            if ratio is None or not 0 <= ratio <= 100:
                continue
            change = number(r["HOLD_NUM_CHANGE"])
            key = (c, day)
            item = [
                c,
                r["SECURITY_NAME_ABBR"],
                [ratio, None if change is None else change / 1e4, r["HOLD_NUM"] / 1e4],
                date,
                day,
            ]
            if key not in latest or date > latest[key][3]:
                latest[key] = item
            elif latest[key][3] == date and latest[key] != item:
                raise ValueError("同日披露冲突")
        return sorted(latest.values(), key=lambda r: r[3])

    return desk.cached(f"ownership-{org}-{code or end}", 21600, load)


def bar_day(bar):
    return datetime.fromtimestamp(bar["timestamp"] / 1000, CN_TIME).date().isoformat()


def indicators(bars, cfg):
    import pandas as pd

    close = pd.Series([b["close"] for b in bars], dtype=float)
    if cfg["kind"] == "macd":
        dif = (
            close.ewm(span=cfg["fast"], adjust=False).mean()
            - close.ewm(span=cfg["slow"], adjust=False).mean()
        )
        dea = dif.ewm(span=cfg.get("signal", 9), adjust=False).mean()
        return dif, dea, dif - dea
    a, b = close.rolling(cfg["fast"]).mean(), close.rolling(cfg["slow"]).mean()
    return a, b, (a / b - 1) * 100


def factors(bars, cfg):
    return indicators(bars, cfg)[2].tolist()


def trend(desk, c, cfg):
    data = desk.bars(c, "101", "1")
    if len(data) < max(21, cfg["slow"] + 10):
        raise ValueError("预热不足")
    diff = factors(data, cfg)
    volume = sum(b["volume"] for b in data[-6:-1]) / 5
    if volume <= 0:
        raise ValueError("无成交量")
    return (
        c,
        desk.feed.stocks()[c][0],
        [
            diff[-1],
            100 * (data[-1]["close"] / data[-21]["close"] - 1),
            data[-1]["volume"] / volume,
        ],
        bar_day(data[-1])
        + (" · 当日上穿" if diff[-2] <= 0 < diff[-1] else " · 非当日上穿"),
    )


def scan(desk, user, cfg, watch=None):
    kind = cfg["kind"]
    watch = [
        c
        for c in (desk.watch(user) if watch is None else watch)
        if c not in INDEX and c not in FUNDS
    ]
    end = default_end()
    if kind == "quality":
        rows = [
            (r[0], r[1], r[4:7], r[2] + " · 披露 " + r[3])
            for r in desk.pool(end)
            if (r[8] or 0) > 0 and (r[7] or 0) > 0
        ]
        summary = f"{end} 累计财报 · 东方财富"
    elif kind == "value":
        if not watch:
            raise ValueError("请先关注 A 股公司")
        pool = {r[0]: r for r in desk.pool(end)}

        def value(c):
            r = pool.get(c)
            if not r or (r[8] or 0) <= 0:
                return
            q = desk.quote(c)
            if (q["pe"] or 0) > 0:
                return (
                    c,
                    r[1],
                    [q["pe"], r[6], r[7]],
                    q["stamp"] + " · " + r[2] + " · 披露 " + r[3],
                )

        rows = desk.many(watch, value)
        if len({r[3][:10] for r in rows}) > 1:
            raise ValueError("报价日期不一致，暂停排名")
        summary = f"我的关注 · 腾讯报价市盈率与 {end} 累计财报"
    elif kind == "etf":
        d = desk.etfs()
        rows = [
            (c, n, [100 * delta / (v - delta), delta, v], f"前期 {v - delta:,.2f} 万份")
            for c, n, v, delta in d["rows"]
            if v > delta
        ]
        summary = f"上交所 · {d['base']} 至 {d['latest']}"
    elif kind == "leader":
        summary, rows = ladder(desk)
    elif kind == "holder":
        rows = [
            (c, n, v, "公告 " + day)
            for c, n, v, day, _ in disclosures(desk, cfg["org"], end=end)
        ]
        summary = f"{STATE[cfg['org']]} · {end} · 十大股东披露样本，未上榜不等于清仓"
    else:
        if not watch:
            raise ValueError("请先在个股页关注至少一家 A 股公司。")
        rows = desk.many(watch, lambda c: trend(desk, c, cfg))
        if len({r[3][:10] for r in rows}) > 1:
            raise ValueError("自选股交易日不一致，暂停排名。")
        summary = (
            rows[0][3][:10] if rows else ""
        ) + " 我的关注 · 前复权日 K · 量比为相对此前 5 日均量"
    if cfg["scope"] == "watch" and kind != "etf":
        rows = [r for r in rows if r[0] in watch]
    if cfg["sector"] and kind in ("quality", "leader"):
        rows = [r for r in rows if cfg["sector"] in r[1] + r[3]]
    ordered = rank(rows, cfg)
    return dict(summary=summary, base=len(rows), total=len(ordered), rows=ordered[:100])


def replay(bars, cfg, observations=()):
    """Fractional-unit research proxy, close signal to subsequent open. No orders."""
    holder = cfg["kind"] == "holder"
    warm = (
        0
        if holder
        else max(
            21,
            cfg["slow"]
            + max(10, cfg.get("signal", 9) + 1 if cfg["kind"] == "macd" else 10),
        )
    )
    start = max(warm, len(bars) - cfg["days"])
    if len(bars) - start < cfg["days"]:
        raise ValueError("历史日 K 或预热数据不足，请缩短回放区间")
    times = [bar_day(b) for b in bars]
    if times != sorted(set(times)):
        raise ValueError("日期冲突")
    if holder:
        # No retrospective inference from disappearances or late revisions.
        events = {}
        last = ""
        for _, _, v, notice, end in sorted(observations, key=lambda r: r[3]):
            if notice < end or end <= last:
                continue
            last = end
            if times[start] <= notice < times[-1]:
                events[bisect_right(times, notice)] = (v, notice, end)
        if not events:
            raise ValueError("区间内无带公告日的有效记录，不能模拟持仓变化。")
    else:
        diff = factors(bars, cfg)
    cash = 1.0
    shares = peak_loss = 0.0
    peak = 1.0
    crosses = []
    trades = []
    skipped = 0
    blocked = []
    curve = []
    fee = (cfg["cost"] + cfg.get("slip", 0)) / 10000
    tax = cfg.get("tax", 0) / 10000
    weight = cfg.get("position", 100) / 100
    capital = cfg.get("capital", 100000)
    states, ledger = [], []
    hold_cash, units = 1.0, 0.0
    capital_used = 0.0
    entry = entry_price = None
    pending_exit = None
    reasons = []
    timed = not holder and any(cfg.get(k) for k in ("holdDays", "lossPct", "profitPct"))
    for i in range(start, len(bars)):
        b = bars[i]
        if not holder:
            if diff[i - 1] <= 0 < diff[i]:
                crosses.append([times[i], "金叉"])
            elif diff[i - 1] >= 0 > diff[i]:
                crosses.append([times[i], "死叉"])
        action = None
        if holder and i in events:
            v, signal, _ = events[i]
            if v[0] <= cfg["exit"]:
                action = "退出"
            elif all(
                cfg[f"m{j}"] is None or v[j] is not None and v[j] >= cfg[f"m{j}"]
                for j in range(3)
            ):
                action = "进入"
        if not holder and i > start:
            signal = times[i - 1]
            if diff[i - 2] <= 0 < diff[i - 1]:
                vol = sum(r["volume"] for r in bars[i - 6 : i - 1]) / 5
                vals = [
                    diff[i - 1],
                    100 * (bars[i - 1]["close"] / bars[i - 21]["close"] - 1),
                    bars[i - 1]["volume"] / vol if vol else None,
                ]
                if all(
                    cfg[f"m{j}"] is None
                    or vals[j] is not None
                    and vals[j] >= cfg[f"m{j}"]
                    for j in range(3)
                ):
                    action = "进入"
            elif diff[i - 2] >= 0 > diff[i - 1]:
                action = "退出"
        reason = "披露条件" if holder else ("金叉" if action == "进入" else "死叉")
        if (timed or pending_exit) and shares:
            # Only yesterday's close may trigger an exit at this open.
            change = 100 * (bars[i - 1]["close"] / entry_price - 1)
            if pending_exit:
                signal, reason = pending_exit
                action = "退出"
            elif cfg.get("lossPct") and change <= -cfg["lossPct"] + 1e-9:
                action, reason = "退出", "收盘触发止损"
            elif cfg.get("profitPct") and change >= cfg["profitPct"] - 1e-9:
                action, reason = "退出", "收盘触发止盈"
            elif cfg.get("holdDays") and i - entry >= cfg["holdDays"]:
                action, reason = "退出", "持有期满"
        if b["open"] <= 0 or b["close"] <= 0:
            raise ValueError("复权价格异常")
        if action and (action == "进入") == bool(not shares):
            if b["volume"] <= 0 or (
                not cfg.get("indexProxy") and b["high"] == b["low"]
            ):
                skipped += 1
                blocked.append(
                    [times[i], signal, action, "无量" if b["volume"] <= 0 else "一字线"]
                )
                if shares:
                    pending_exit = (signal, reason)
            else:
                if shares:
                    amount = shares * b["open"]
                    charges = amount * (fee + tax)
                    proceeds = amount - charges
                    cash += proceeds
                    ledger[-1].update(
                        sell=times[i],
                        sellPrice=b["open"],
                        sellReason=reason,
                        sellSignal=signal,
                        sellCost=charges * capital,
                        days=i - entry,
                        profit=(proceeds - capital_used) * capital,
                        change=100 * (proceeds / capital_used - 1),
                    )
                    shares = 0.0
                    pending_exit = None
                else:
                    entry, entry_price = i, b["open"]
                    capital_used = cash * weight
                    shares = capital_used / (b["open"] * (1 + fee))
                    cash -= capital_used
                    ledger.append(
                        dict(
                            buy=times[i],
                            buyPrice=b["open"],
                            buyReason=reason,
                            buySignal=signal,
                            quantity=shares * capital,
                            buyCost=shares * b["open"] * fee * capital,
                            amount=capital_used * capital,
                        )
                    )
                trades.append([signal, times[i], action, b["open"]])
                reasons.append(reason)
        if (
            not units
            and b["volume"] > 0
            and (cfg.get("indexProxy") or b["high"] != b["low"])
        ):
            units = weight / b["open"] / (1 + fee)
            hold_cash = 1 - weight
        equity = cash + shares * b["close"]
        peak = max(equity, peak)
        peak_loss = min(peak_loss, equity / peak - 1)
        states.append(
            [
                100 * shares * b["close"] / equity,
                cash * capital,
                (equity / peak - 1) * 100,
                b["volume"],
                b.get("turnover"),
                b["close"],
            ]
        )
        curve.append([times[i], equity, hold_cash + units * b["close"]])
    if shares:
        ledger[-1].update(
            days=len(bars) - entry,
            profit=(shares * bars[-1]["close"] - capital_used) * capital,
            change=100 * (shares * bars[-1]["close"] / capital_used - 1),
        )
    from .replay_metrics import entry_windows, metrics

    diagnostics = metrics(curve, states, ledger)
    if not holder:
        positions = {day: i for i, day in enumerate(times[start:])}
        diagnostics["windows"] = entry_windows(
            bars[start:],
            [(positions[t["buy"]], t["buy"]) for t in ledger],
            fee,
            tax,
            cfg.get("indexProxy", False),
        )
    return dict(
        start=times[start],
        states=states,
        ledger=ledger,
        diagnostics=diagnostics,
        capital=capital,
        end=times[-1],
        curve=curve,
        trades=trades,
        reasons=reasons,
        blocked=blocked,
        pendingExit=bool(pending_exit),
        crosses=crosses,
        skipped=skipped,
        holding=bool(shares),
        gain=(equity - 1) * 100,
        drawdown=peak_loss * 100,
        benchmark=(curve[-1][2] - 1) * 100,
        signals=len(events) if holder else None,
        disclosures=[
            [end, notice, v[0], times[i]] for i, (v, notice, end) in events.items()
        ]
        if holder
        else [],
    )


def handle(desk, user, req):
    if not user:
        raise ValueError("请先登录")
    path = desk.feed.personal(user, "strategies-v1")
    task = req["task"]
    if task == "labDraft":
        from .draft import draft

        return draft(req.get("sentence", ""))
    if task in ("lab", "labSave", "labDelete"):
        with _lock:
            saved = json.loads(path.read_text(encoding="utf8")) if path.exists() else {}
            if task == "labSave":
                cfg = validate(req)
                if len(saved) >= 50 and cfg["name"] not in saved:
                    raise ValueError("最多保存 50 份")
                saved[cfg["name"]] = cfg
            if task == "labDelete":
                saved.pop(req.get("name"), None)
            if task != "lab":
                save(path, saved)
        from .batch import ETF

        return dict(
            etfs=ETF,
            templates=RECIPES,
            saved=list(saved.values()),
            orgs=STATE,
            indices=INDEX,
        )
    if task == "labLookup":
        return [
            [code, n]
            for code, (n, p) in desk.feed.stocks().items()
            if req.get("q", "").lower() in (code + n + (p or "")).lower()
        ][:18]
    cfg = validate(req)
    if task == "labBatch":
        from .batch import run

        return run(desk, cfg, req.get("codes", ""), req.get("multi") == "1")
    if task == "labPortfolio":
        from .portfolio import portfolio

        return portfolio(desk, user, cfg)
    if task in ("labHistory", "labCapture"):
        from .tracking import history, capture

        return (
            capture(desk, path.parent, cfg)
            if task == "labCapture"
            else history(path.parent, cfg)
        )
    if task == "labScan":
        return scan(desk, user, cfg)
    if task == "labReplay":
        if cfg["kind"] not in ("holder", "ma", "macd"):
            raise ValueError("暂不支持该模板历史回放")
        from .history import window
        from .batch import detail, ETF

        c = cfg.get("instrument") or req.get("code", "").upper().strip()
        if re.fullmatch(r"\d{6}", c):
            c += "." + {"0": "SZ", "3": "SZ", "6": "SH"}.get(c[0], "BJ")
        check(c)
        if (c in INDEX and cfg["kind"] == "holder") or (
            c not in INDEX
            and (c not in ETF or cfg["kind"] == "holder")
            and c not in desk.feed.stocks()
        ):
            raise ValueError("请选择 A 股个股")
        obs = disclosures(desk, cfg["org"], code=c) if cfg["kind"] == "holder" else []
        bars, count = window(desk, c, cfg)
        run = {**cfg, "days": count, "indexProxy": c in INDEX}
        result = replay(bars, run, obs)
        if any(run.get(k) for k in ("holdDays", "lossPct", "profitPct")):
            original = replay(bars, dict(run, holdDays=0, lossPct=0, profitPct=0))
            result["original"] = {k: original[k] for k in ("gain", "drawdown")}
            result["original"]["exits"] = len(original["trades"]) // 2
        name = INDEX.get(c) or ETF.get(c) or desk.feed.stocks()[c][0]
        return detail(desk, c, name, bars, run, result)
    raise ValueError("未知策略操作")
