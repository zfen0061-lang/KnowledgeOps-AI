"""Small, separately dated home cards. Failures do not hide the other cards."""

from datetime import datetime
from .desk import CN_TIME, FUNDS, fund_scale
from .lab import bar_day, ladder
from .pulse import nav, estimate


def digest(desk, user):
    def card(key):
        if key == "industry":
            result = desk.route(user, dict(task=key))
            if isinstance(result, dict):
                return key, [result["asof"], [r[:3] for r in result["rows"][:4]]]
            return key, [result[0][-1], [["", r[0], r[1]] for r in result[:4]]]
        if key == "limits":
            if desk.hithink_key:
                result = desk.route(user, dict(task=key))
                return key, [result["asof"], [r[:3] for r in result["rows"][:4]]]
            summary, rows = ladder(desk)
            return key, [
                summary.split(" · ")[0],
                [
                    [c, n, v[0]]
                    for c, n, v, _ in sorted(rows, key=lambda r: -r[2][0])[:4]
                ],
            ]
        today = datetime.now(CN_TIME).date().isoformat()
        days = [
            bar_day(b)
            for b in desk.bars("000001.SH")
            if b["volume"] > 0 and bar_day(b) < today
        ][-3:]

        def shares(day):
            return day, desk.cached("sse-" + day, 43200, lambda: fund_scale(day))

        def price(code):
            return code, desk.cached("nav-" + code, 7200, lambda: nav(code))

        scale = dict(desk.many(days, shares))
        prices = dict(desk.many(list(FUNDS), price))
        for before, day in reversed(list(zip(days, days[1:]))):
            result = estimate(scale.get(before, {}), scale.get(day, {}), prices, day)
            rows = [[c, n, x] for c, n, _, _, x in result["items"] if x is not None]
            if rows:
                return key, [day, sorted(rows, key=lambda r: -abs(r[2]))[:4]]
        raise ValueError("暂无可用净申赎")

    result = dict(desk.many(["industry", "limits", "pulse"], card))
    if hasattr(desk, "watch"):
        from .desk import INDEX

        def latest(c):
            rows = desk.events(c)
            if not rows:
                return None
            from .financial_review import classify

            a = rows[0]
            flag = next((e for e in rows if classify(e[2])), None)
            return [c, a, flag]

        result["bulletin"] = desk.many(
            [c for c in desk.watch(user) if c not in INDEX and c not in FUNDS][:5],
            latest,
        )
    return result
