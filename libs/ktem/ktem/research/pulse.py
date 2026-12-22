"""Dated public market observations, never a trade attribution feed."""

import json
from datetime import datetime
from .desk import CACHE_ERRORS, CN_TIME, FUNDS, fetch, number, fund_scale
from .lab import bar_day
from .markets import save


def nav(code, page=1):
    raw = fetch(
        "https://api.fund.eastmoney.com/f10/lsjz",
        dict(fundCode=code[:6], pageIndex=page, pageSize=20),
        headers={"Referer": "https://fund.eastmoney.com/"},
    )
    values = {}
    for r in raw["Data"]["LSJZList"]:
        value = number(r["DWJZ"])
        if value and value > 0 and not r.get("FHFCZ"):
            values[r["FSRQ"]] = value
    if not values:
        raise ValueError("缺少单位净值")
    return values


def estimate(previous, current, prices, day, funds=FUNDS):
    items = []
    for code, name in funds.items():
        before = previous.get(code, [None, None])[1]
        after = current.get(code, [None, None])[1]
        price = prices.get(code, {}).get(day)
        change = after - before if before and after else None
        amount = change * price / 10000 if change is not None and price else None
        items.append([code, name, change, price, amount])
    valid = [r[4] for r in items if r[4] is not None]
    return dict(
        day=day,
        items=items,
        count=len(valid),
        total=sum(valid) if len(valid) == len(funds) else None,
    )


def scenario(previous, current, prices, base, day, ratios):
    """Reprice a fixed ownership ratio. Never attribute daily transactions."""
    if not ratios:
        return None
    value = price_effect = share_effect = 0
    for code, ratio in ratios.items():
        before = previous.get(code, [None, None])[1]
        after = current.get(code, [None, None])[1]
        old = prices.get(code, {}).get(base)
        new = prices.get(code, {}).get(day)
        if (
            not all(v is not None and v > 0 for v in (before, after, old, new))
            or ratio is None
            or not 0 <= ratio <= 100
        ):
            return None
        weight = ratio / 1000000
        value += after * new * weight
        price_effect += before * (new - old) * weight
        share_effect += (after - before) * new * weight
    return dict(
        value=value,
        price=price_effect,
        shares=share_effect,
        delta=price_effect + share_effect,
    )


CORE = {
    "创业板": ("159915.SZ", "159952.SZ", "159977.SZ"),
    "科创板": ("588080.SH", "588050.SH", "588000.SH"),
    "沪深300": ("510300.SH", "510310.SH", "510330.SH", "159919.SZ"),
    "中证500": ("510500.SH", "512500.SH", "159922.SZ"),
    "中证1000": ("512100.SH", "159845.SZ", "560010.SH", "159629.SZ"),
    "上证50": ("510050.SH",),
}


def pulse(desk, backfill=False, request=None):
    from .fund_directory import load, holdings, TARGETS

    request = request or {}
    catalogue = load(desk.root)
    profiles = catalogue.get("funds", {})
    direct = holdings(desk.root)
    region = request.get("region", "")
    scope = request.get("scope", "core")
    dynamic = request.get("dynamic") == "1"
    if region not in TARGETS:
        region = ""

    dates = [
        bar_day(r)
        for r in desk.bars("000001.SH")
        if r["volume"] > 0 and bar_day(r) < datetime.now(CN_TIME).date().isoformat()
    ][-121:]
    if len(dates) < 2:
        raise ValueError("交易日历不足")

    def one(day):
        file = desk.root / ("sse-" + day + ".json")
        if day not in dates[-7:] and file.exists():
            return day, json.loads(file.read_text(encoding="utf8"))
        return day, desk.cached("sse-" + day, 43200, lambda: fund_scale(day))

    def history(code):
        file = desk.root / ("pulse-nav-" + code + ".json")
        vals = json.loads(file.read_text(encoding="utf8")) if file.exists() else {}
        recent = desk.cached("nav-" + code, 7200, lambda: nav(code))
        if backfill:
            for page in range(2, 8):
                vals.update(nav(code, page))
        # Replace refreshed range, even if a distribution invalidated a day.
        vals = {k: v for k, v in vals.items() if k < min(recent)}
        vals.update(recent)
        save(file, vals)
        return code, vals

    cached = {f.stem[4:] for f in desk.root.glob("sse-????-??-??.json")}
    if not backfill:
        start = next(
            (i for i, d in enumerate(dates[:-7]) if d in cached), max(0, len(dates) - 7)
        )
        dates = dates[start:]
    scale = dict(
        desk.many([d for d in dates if backfill or d in dates[-7:] or d in cached], one)
    )

    from .radar import snapshot

    try:
        data = snapshot(desk)
        report = data["report"]
        ratios = {
            r["code"]: r["ratio"]
            for r in data["items"]
            if r["code"] in FUNDS and r["report"] == report and r["ratio"] is not None
        }
    except CACHE_ERRORS:
        report, ratios, data = None, {}, {"items": []}
    from .etf_check import supplement

    wide = {r["code"]: r["name"] for r in data["items"] if r["industry"] == "宽基"}
    lookup = {row["code"]: row for row in data["items"]}
    verified = {c: r for c, r in profiles.items() if region and r["group"] == region}
    selected = {}
    if region:
        if scope == "core":
            selected = {
                c: profiles.get(c, {}).get("name", wide.get(c, FUNDS.get(c, c)))
                for c in CORE.get(region, ())
                if c not in profiles or c in verified
            }
        elif scope == "market":
            selected = {c: v["name"] for c, v in verified.items()}
        elif scope == "disclosed":
            selected = {
                c: v["name"]
                for c, v in verified.items()
                if (direct.get(c, {}).get("ratio") or lookup.get(c, {}).get("ratio"))
            }
    original_wide = wide.copy()
    wide.update(selected)
    members = [dict(code=c) for c in wide]
    supplement(desk, data["items"] if backfill else members, dates, scale, backfill)
    prices = dict(desk.many(list(FUNDS | wide), history))
    from .pulse_history import all_members, extend, single_series

    dates, fallback = extend(desk, data, FUNDS | wide, dates, scale, prices, backfill)
    result = build_points(
        all_members(dates, scale, FUNDS),
        scale,
        prices,
        FUNDS,
        report,
        ratios,
        desk,
        fallback,
    )
    if "510050.SH" in prices:
        result["single"] = single_series(desk, dates, scale, prices, fallback)
    wide = original_wide
    if wide:
        weights = {
            r["code"]: r["ratio"]
            for r in data["items"]
            if r["code"] in wide
            if r["report"] == report and r["ratio"] is not None
        }
        result["wide"] = build_points(
            all_members(dates, scale, wide),
            scale,
            prices,
            wide,
            report,
            weights,
            fallback=fallback,
        )
        result["wide"]["disclosures"] = [
            [day, v / 1e8]
            for day, v in zip(
                data.get("dates", []), data.get("groups", {}).get("宽基", [[]])[0]
            )
            if v is not None and day.endswith(("06-30", "12-31")) and day <= report
        ]
        # Fixed samples within the same ETF universe. Do not carry the full
        # basket's disclosures or ownership ratios into a different index.
        result["segments"] = {}
        for label, codes in CORE.items():
            base = {c: (wide | FUNDS)[c] for c in codes if c in (wide | FUNDS)}
            if not base:
                continue
            sessions = all_members(dates, scale, base)
            if len(sessions) >= 2:
                result["segments"][label] = build_points(
                    sessions,
                    scale,
                    prices,
                    base,
                    report,
                    {c: weights[c] for c in base if c in weights},
                    fallback=fallback,
                )
    result.update(
        profiles=profiles,
        asof=catalogue.get("asof"),
        groups=list(TARGETS),
        holders=lookup,
        extra=direct,
        selected="",
        scope="core",
        dynamic=False,
    )
    if region:
        if not selected:
            result["warning"] = (
                region + " 该口径暂无核实样本。请更新基金目录或切换样本。"
            )
        else:
            records = {c: direct.get(c, lookup.get(c, {})) for c in selected}
            asof = max(
                (r["report"] for r in records.values() if r.get("ratio")), default=None
            )
            weights = {
                c: r["ratio"]
                for c, r in records.items()
                if asof and r.get("report") == asof and r.get("ratio")
            }
            if scope == "disclosed":
                selected = {c: selected[c] for c in weights}
            starts = (
                {c: profiles[c]["listed"] for c in selected if c in profiles}
                if dynamic
                else {}
            )
            sessions = all_members(dates, scale, selected)
            if starts and len(starts) == len(selected):
                sessions = [d for d in dates if d >= min(starts.values())]
            if len(sessions) >= 2 and selected:
                result.setdefault("segments", {})[region] = build_points(
                    sessions,
                    scale,
                    prices,
                    selected,
                    asof,
                    weights,
                    fallback=fallback,
                    starts=starts,
                )
                result.update(selected=region, scope=scope, dynamic=bool(starts))
            else:
                result["warning"] = "历史记录不足"
    return result


def build_points(
    dates, scale, prices, funds, report, ratios, desk=None, fallback=None, starts=None
):
    from .etf_check import basket
    from .pulse_history import ACTIONS

    points = []
    full, all_ratios = funds, ratios
    for base, day in zip(dates, dates[1:]):
        funds = {c: v for c, v in full.items() if (starts or {}).get(c, "") <= day}
        if not funds:
            continue
        ratios = {c: v for c, v in all_ratios.items() if c in funds}
        before, after = scale.get(base, {}), scale.get(day, {})
        point = estimate(before, after, prices, day, funds)
        action = ACTIONS.get(day)
        if action and action[0] in funds:
            point["event"] = action
            for row in point["items"]:
                if row[0] == action[0]:
                    row[4] = None
            point["count"] = sum(row[4] is not None for row in point["items"])
            point["total"] = None
        changed = any(base < (starts or {}).get(c, "") <= day for c in funds)
        suspect = []
        for row in point["items"]:
            c = row[0]
            old = before.get(c, [None, None])[1]
            prev = prices.get(c, {}).get(base)
            if (old and row[2] is not None and abs(row[2] / old) > 0.25) or (
                prev and row[3] and abs(row[3] / prev - 1) > 0.23
            ):
                suspect.append(
                    c
                    + (
                        f" 份额 {row[2] / old:+.1%}"
                        if old and row[2] is not None
                        else ""
                    )
                    + (f" 净值 {row[3] / prev - 1:+.1%}" if prev and row[3] else "")
                )
                row[4] = None
        if suspect or changed:
            point["count"] = sum(row[4] is not None for row in point["items"])
            point["total"] = None
            point["quality"] = (
                "样本变更" if changed else "份额或净值跳变待核实 " + ", ".join(suspect)
            )
        point["units"] = basket(after, funds)
        point["shares"] = {c: after.get(c, [None, None])[1] for c in funds}
        point["sh"] = basket(after, [c for c in funds if c.endswith(".SH")])
        point["sz"] = basket(after, [c for c in funds if c.endswith(".SZ")])
        point["missing"] = [c for c in funds if not after.get(c, [None, None])[1]]
        point["held"] = (
            sum(after[c][1] * w / 100 for c, w in ratios.items()) / 10000
            if ratios
            and report
            and day >= report
            and basket(after, ratios)
            and all(0 <= w <= 100 for w in ratios.values())
            else None
        )
        point["base"] = base
        point["indirect"] = sorted(
            set(funds).intersection(
                (fallback or {}).get(day, []) + (fallback or {}).get(base, [])
            )
        )
        point["scale"] = (
            sum(after[c][1] * p / 10000 for c, _, _, p, _ in point["items"])
            if all(
                p and after.get(c, [None, None])[1] for c, _, _, p, _ in point["items"]
            )
            else None
        )
        point["scenario"] = None
        if (
            day == dates[-1]
            and report
            and base >= report
            and not point.get("quality")
            and not point.get("event")
        ):
            point["scenario"] = scenario(before, after, prices, base, day, ratios)
        if desk is not None and point["total"] is not None and day in dates[-7:]:
            save(
                desk.root / "pulse" / (day + ".json"),
                {k: v for k, v in point.items() if k != "scenario"},
            )
        points.append(point)
    return dict(points=points[::-1], report=report, ratios=all_ratios)


def archive(desk):
    """Keep historical versions separately from mutable feed caches."""
    day = datetime.now(CN_TIME).date().isoformat()
    target = desk.root / "history" / day
    for pattern in (
        "pool-*",
        "ownership-*",
        "hold-*",
        "sse-*",
        "zt-*",
        "bars-*-101-1",
        "nav-*",
    ):
        for src in desk.root.glob(pattern + ".json"):
            stamp = datetime.fromtimestamp(src.stat().st_mtime, CN_TIME)
            if stamp.date().isoformat() != day:
                continue
            dest = target / src.name
            if dest.exists() and dest.stat().st_mtime >= src.stat().st_mtime:
                continue
            save(
                dest,
                dict(
                    observed=stamp.isoformat(),
                    data=json.loads(src.read_text(encoding="utf8")),
                ),
            )
