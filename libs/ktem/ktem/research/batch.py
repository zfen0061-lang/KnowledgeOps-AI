"""Independent replays with identical rules. No pooled capital or implied fills."""

import json
import re
from datetime import datetime
import httpx
from .desk import CACHE_ERRORS, CN_TIME, FUNDS, INDEX, number
from .history import window
from .lab import replay

ETF = {
    **FUNDS,
    "159915.SZ": "创业板ETF",
    "512480.SH": "半导体ETF",
    "512800.SH": "银行ETF",
    "512690.SH": "酒ETF",
}


def board_daily(code):
    if not re.fullmatch(r"88\d{4}\.TI", code):
        raise ValueError("板块代码无效")
    r = httpx.get(
        "https://d.10jqka.com.cn/v6/line/bk_" + code[:6] + "/01/last.js",
        headers={
            "Referer": "https://stockpage.10jqka.com.cn/",
            "User-Agent": "Mozilla/5.0",
        },
        timeout=7,
    )
    r.raise_for_status()
    raw = r.content.decode("gb18030")
    payload = json.loads(raw[raw.index("{") : raw.rindex("}") + 1])
    bars = []
    for item in payload["data"].strip(";").split(";"):
        date, *values = item.split(",")
        dt = datetime.strptime(date, "%Y%m%d").replace(tzinfo=CN_TIME)
        op, hi, lo, cl, vol = map(number, values[:5])
        if None in (op, hi, lo, cl, vol) or not (
            0 < lo <= min(op, cl) <= max(op, cl) <= hi and vol >= 0
        ):
            raise ValueError("板块行情不完整")
        bars.append(
            dict(
                timestamp=int(dt.timestamp() * 1000),
                open=op,
                close=cl,
                high=hi,
                low=lo,
                volume=vol,
            )
        )
    return payload["name"], bars


def detail(desk, c, name, bars, cfg, r):
    from .history import compare, summary
    from .lab import indicators
    import math

    n = len(r["curve"])
    proxy = c in INDEX or c.endswith(".TI")
    try:
        if not hasattr(desk, "bars"):
            raise ValueError("未提供指数行情")
        market = compare(
            desk, cfg, r["curve"], bars if c == cfg.get("market", "000300.SH") else None
        )
    except CACHE_ERRORS:
        market = None
    prices = []
    for b in bars[-n:]:
        ok = c not in INDEX or not cfg.get("begin") or b.get("extrema_checked")
        prices.append(
            [
                b["open"],
                b["close"],
                b.get("high") if ok else None,
                b.get("low") if ok else None,
            ]
        )
    ind = []
    if cfg["kind"] in ("ma", "macd"):
        a, b, diff = indicators(bars, cfg)

        def experiment(**changes):
            try:
                return replay(bars, dict(cfg, **changes))["gain"]
            except ValueError:
                return None

        r["diagnostics"]["stress"] = experiment(
            cost=2 * cfg["cost"], slip=2 * cfg.get("slip", 0), tax=2 * cfg.get("tax", 0)
        )
        r["diagnostics"]["slower"] = (
            experiment(slow=cfg["slow"] + 1) if cfg["slow"] < 120 else None
        )
        ind = [
            [float(v) if math.isfinite(v) else None for v in row]
            for row in zip(a[-n:], b[-n:], diff[-n:] * 2)
        ]
    return dict(
        code=c,
        label=name,
        index=proxy,
        market=market,
        prices=prices,
        ind=ind,
        config=cfg,
        stats=summary(r["curve"], market),
        **r,
    )


def run(desk, cfg, raw, multi=False):
    if cfg["kind"] not in ("ma", "macd"):
        raise ValueError("批量回测仅支持双均线或 MACD")
    codes = list(dict.fromkeys(re.split(r"[,，\s]+", raw.strip().upper())))
    if not 1 <= len(codes) <= 8 or any(
        not re.fullmatch(r"\d{6}\.(?:SH|SZ|BJ)|88\d{4}\.TI", c) for c in codes
    ):
        raise ValueError("请输入 1 至 8 个带市场后缀的代码，如 300308.SZ")
    known = {**INDEX, **ETF}
    if any(c not in known and not c.endswith(".TI") for c in codes):
        known.update({k: v[0] for k, v in desk.feed.stocks().items() if k not in known})

    snapshot = {}

    def one(item):
        c, rule = item
        name = known.get(c, c)
        try:
            board = c.endswith(".TI")
            if board:
                if cfg.get("begin"):
                    raise ValueError("板块仅支持最近交易日模式，请清空起止日期")
                name, bars = desk.cached(
                    "board-daily-" + c, 600, lambda: board_daily(c)
                )
                count = cfg["days"]
            elif c in known:
                if multi and c in snapshot:
                    bars, count = snapshot[c]
                else:
                    bars, count = window(desk, c, cfg)
                    if multi:
                        snapshot[c] = (bars, count)
            else:
                raise ValueError("未收录该标的")
            real = dict(rule, days=count, indexProxy=board or c in INDEX)
            r = replay(bars, real)
            info = detail(desk, c, name, bars, real, r)
            return dict(
                code=c,
                name=rule["name"] if multi else name,
                detail=info,
                win=r["diagnostics"]["win"],
                sharpe=r["diagnostics"]["sharpe"],
                extra=r["gain"] - r["benchmark"],
                start=r["start"],
                end=r["end"],
                gain=r["gain"],
                hold=r["benchmark"],
                dd=r["drawdown"],
                rounds=len(r["trades"]) // 2,
                holding=r["holding"],
                missed=r["skipped"],
            )
        except CACHE_ERRORS as exc:
            reason = (
                str(exc)
                if isinstance(exc, ValueError) and re.match("[一-龥]", str(exc))
                else "行情暂不可用"
            )
            return dict(code=c, name=name, error=reason)

    if multi:
        if len(codes) != 1:
            raise ValueError("多策略对照只支持一个标的")
        defaults = dict(
            cfg, holdDays=0, lossPct=0, profitPct=0, m0=None, m1=None, m2=None, signal=9
        )
        rules = [
            dict(cfg, name="当前规则"),
            dict(defaults, name="双均线 5/20", kind="ma", fast=5, slow=20),
            dict(defaults, name="MACD 12/26/9", kind="macd", fast=12, slow=26),
            dict(
                defaults,
                name="MACD + 止损 5%",
                kind="macd",
                fast=12,
                slow=26,
                lossPct=5,
            ),
        ]
        return [one((codes[0], rule)) for rule in rules]
    return desk.many(codes, lambda c: one((c, cfg)))
