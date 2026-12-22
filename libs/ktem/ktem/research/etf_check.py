"""Comparable ETF baskets. Internal units: 10,000 shares, exchange trading dates."""

import json
import time
from datetime import date
from .desk import fetch, number, CACHE_ERRORS
from .markets import save


def sz_history(code, start, end):
    result = {}
    for page in range(1, 10):
        block = fetch(
            "https://fund.szse.cn/api/report/ShowReport/data",
            dict(
                SHOWTYPE="JSON",
                CATALOGID="fund_jjgm",
                TABKEY="tab1",
                txtDm=code[:6],
                txtStart=start,
                txtEnd=end,
                PAGENO=str(page),
            ),
            headers={"Referer": "https://fund.szse.cn/"},
        )[0]
        for row in block["data"]:
            day = date.fromisoformat(row["size_date"]).isoformat()
            if row["fund_code"].strip() != code[:6] or not start <= day <= end:
                raise ValueError("深市代码或交易日不符")
            value = number(str(row["current_size"]).replace(",", ""))
            if not value or value <= 0 or (day in result and result[day] != value):
                raise ValueError("深市份额异常")
            result[day] = value
        if page >= int(block["metadata"]["pagecount"] or 1):
            break
    if not result:
        raise ValueError("深市份额未披露")
    return result


def supplement(desk, items, dates, scale, backfill=False):
    codes = [r["code"] for r in items if r.get("code", "").endswith(".SZ")]
    if not codes or not dates:
        return

    def one(code):
        path = desk.root / ("sz-history-" + code + ".json")
        vals = json.loads(path.read_text(encoding="utf8")) if path.exists() else {}
        try:
            return update(code, path, vals.copy())
        except CACHE_ERRORS:
            if not vals:
                raise
            desk.notes.append(code + " 份额更新失败，仅采用同日缓存")
            return code, vals

    def update(code, path, vals):
        if backfill:
            # Persist each page separately so a failed request can resume.
            for end in range(len(dates), 0, -20):
                window = dates[max(0, end - 20) : end]
                if end < len(dates) and all(day in vals for day in window):
                    continue
                try:
                    vals.update(sz_history(code, window[0], window[-1]))
                    save(path, vals)
                except CACHE_ERRORS:
                    desk.notes.append(f"{code} {window[0]} 至 {window[-1]} 未更新")
            if any(day not in vals for day in dates):
                desk.notes.append(code + " 历史份额未齐")
        elif not (
            dates[-1] in vals
            and dates[-2:][0] in vals
            and time.time() - path.stat().st_mtime < 10800
        ):

            def recent_days():
                import time

                try:
                    return sz_history(code, dates[-7:][0], dates[-1])
                except CACHE_ERRORS:
                    time.sleep(0.45)
                    return sz_history(code, dates[-7:][0], dates[-1])

            recent = desk.cached(
                "sz-last-" + code + "-" + dates[-1],
                10800,
                recent_days,
            )
            vals.update(recent)
            save(path, vals)
        return code, vals

    for code, values in desk.many(codes, one):
        for day in dates:
            if day in values:
                scale.setdefault(day, {})[code] = [code, values[day]]


def basket(row, codes):
    values = [row.get(c, [None, None])[1] for c in codes]
    if not values or any(not v or v <= 0 for v in values):
        return None
    return round(sum(values) * 10000)


def reconcile(desk, info, days, totals):
    """Keep raw discrepancies separate. Missing constituents never count as zero."""
    if not days or not all("code" in r for r in info["items"]):
        return {}
    from .desk import fund_scale

    dates = days[-121:]

    def one(day):
        path = desk.root / ("sse-" + day + ".json")
        if day in dates[-7:]:
            return day, desk.cached("sse-" + day, 43200, lambda: fund_scale(day))
        return day, json.loads(path.read_text(encoding="utf8"))

    scale = dict(
        desk.many(
            [
                d
                for d in dates
                if d in dates[-7:] or (desk.root / ("sse-" + d + ".json")).exists()
            ],
            one,
        )
    )
    supplement(desk, info["items"], dates, scale)
    audit = {}
    for name, series in totals.items():
        codes = [r["code"] for r in info["items"] if r["industry"] == name]
        sh = [c for c in codes if c.endswith(".SH")]
        sz = [c for c in codes if c.endswith(".SZ")]
        checks = []
        for i in range(len(days) - len(dates), len(days)):
            day = days[i]
            if (
                day not in scale
                and day not in dates[-7:]
                and not (desk.root / ("sse-" + day + ".json")).exists()
            ):
                continue
            row = scale.get(day, {})
            raw = series[i]
            full = basket(row, codes)
            east = basket(row, sh)
            south = basket(row, sz)
            missing = [c for c in codes if not row.get(c, [None, None])[1]]
            state = (
                "缺数"
                if full is None
                else "一致"
                if raw is not None and abs(raw - full) <= len(codes) * 100
                else "仅含沪市"
                if sz
                and east
                and raw is not None
                and abs(raw - east) <= len(codes) * 100
                else "与汇总不同"
            )
            checks.append(
                dict(
                    day=day,
                    raw=raw,
                    total=full,
                    sh=east,
                    sz=south,
                    state=state,
                    missing=missing,
                )
            )
            series[i] = full
        audit[name] = checks
    if len(audit) > 1:
        combined = []
        for rows in zip(*audit.values()):

            def complete(field):
                values = [r[field] for r in rows]
                return sum(values) if all(x is not None for x in values) else None

            original = [r["raw"] for r in rows if r["raw"] is not None]
            total = complete("total")
            raw = sum(original) if original else None
            sh = sum(r["sh"] or 0 for r in rows) if total else None
            sz = sum(r["sz"] or 0 for r in rows) if total else None
            state = (
                "缺数"
                if total is None
                else (
                    "仅含沪市"
                    if raw == sh and sz
                    else "一致"
                    if total == raw
                    else "与汇总不同"
                )
            )
            combined.append(
                dict(
                    day=rows[0]["day"],
                    raw=raw,
                    sh=sh,
                    sz=sz,
                    total=total,
                    state=state,
                    missing=[c for r in rows for c in r["missing"]],
                    omitted=len(rows) - len(original),
                )
            )
        audit["全部行业"] = combined
    return audit
