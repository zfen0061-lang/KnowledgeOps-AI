"""Deterministic replay diagnostics. Never use these ex-post metrics for orders."""

import math
from statistics import mean, median, stdev
from collections import Counter


def entry_windows(bars, entries, fee, tax, index_proxy=False):
    """Post-replay only. Compare identical open-to-open holding windows."""

    def tradable(bar):
        return (
            bar["volume"] > 0
            and bar["open"] > 0
            and (index_proxy or bar["high"] != bar["low"])
        )

    results = []
    for horizon in (5, 10, 20):

        def net(i):
            return 100 * (
                bars[i + horizon]["open"]
                / bars[i]["open"]
                * (1 - fee - tax)
                / (1 + fee)
                - 1
            )

        baseline = [
            net(i)
            for i in range(len(bars) - horizon)
            if tradable(bars[i]) and tradable(bars[i + horizon])
        ]
        samples = []
        until = -1
        short = blocked = overlap = 0
        for i, day in entries:
            end = i + horizon
            if end >= len(bars):
                short += 1
            elif i < until:
                overlap += 1
            elif not tradable(bars[i]) or not tradable(bars[end]):
                blocked += 1
            else:
                samples.append((day, net(i)))
                until = end
        values = [x for _, x in samples]
        results.append(
            dict(
                days=horizon,
                count=len(values),
                short=short,
                blocked=blocked,
                overlap=overlap,
                win=100 * sum(x > 0 for x in values) / len(values) if values else None,
                average=mean(values) if values else None,
                median=median(values) if values else None,
                worst=min(samples, key=lambda x: x[1]) if values else None,
                baseline=mean(baseline) if baseline else None,
                baselineCount=len(baseline),
            )
        )
    return results


def metrics(curve, states, ledger):
    nav = [1] + [r[1] for r in curve]
    returns = [b / a - 1 for a, b in zip(nav, nav[1:])]
    sigma = stdev(returns) if len(returns) > 1 else 0
    done = [t for t in ledger if t.get("sell")]
    wins = [t["profit"] for t in done if t["profit"] > 0]
    losses = [-t["profit"] for t in done if t["profit"] < 0]
    streak = worst = 0
    for t in done:
        streak = streak + 1 if t["profit"] < 0 else 0
        worst = max(worst, streak)
    downside = math.sqrt(mean(min(0, x) ** 2 for x in returns))
    index = {r[0]: i for i, r in enumerate(curve)}
    for t in ledger:
        a = index[t["buy"]]
        b = index[t["sell"]] if t.get("sell") else len(curve)
        daily = [100 * (s[5] * t["quantity"] / t["amount"] - 1) for s in states[a:b]]
        t.update(best=max([0] + daily), bottom=min([0] + daily))
    periods = {}
    for i, (date, equity, _) in enumerate(curve):
        for prefix in (date[:4], date[:7]):
            row = periods.setdefault(prefix, dict(first=i))
            row.update(last=i, gain=100 * (equity / nav[row["first"]] - 1))
    return dict(
        sortino=mean(returns) * math.sqrt(252) / downside if downside > 1e-12 else None,
        periods=periods,
        win=100 * len(wins) / len(done) if done else None,
        payoff=mean(wins) / mean(losses) if wins and losses else None,
        streak=worst,
        fees=sum(t["buyCost"] + t.get("sellCost", 0) for t in ledger),
        exposure=mean(s[0] for s in states),
        duration=mean(t["days"] for t in done) if done else None,
        exits=dict(Counter(t["sellReason"] for t in done)),
        sharpe=mean(returns) * math.sqrt(252) / sigma if sigma > 1e-12 else None,
        worst=min(done, key=lambda t: t["profit"])["buy"] if losses else None,
        concentration=max(wins) / sum(wins) * 100 if wins else None,
    )
