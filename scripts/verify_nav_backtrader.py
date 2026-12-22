"""Optional external drawdown check. Never submits broker orders."""

from datetime import date, timedelta
from io import StringIO
from math import isclose
from pathlib import Path
import argparse
import sys
import json

import backtrader as bt

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "libs/ktem/ktem/research"))
from risk import review  # noqa: E402


class HoldNav(bt.Strategy):
    def nextstart(self):
        # Simulated purchase of one NAV unit at par on the first session open.
        self.buy(size=1)


def verify(dates, values):
    start = date.fromisoformat(dates[0]) - timedelta(days=1)
    lines = [f"{start},1,1,1,1,0,0"]
    previous = 1
    for d, v in zip(dates, values):
        lines.append(f"{d},{previous},{max(v, previous)},{min(v, previous)},{v},0,0")
        previous = v
    feed = bt.feeds.GenericCSVData(
        dataname=StringIO("\n".join(lines)),
        name="nav",
        headers=False,
        dtformat="%Y-%m-%d",
    )
    engine = bt.Cerebro(stdstats=False)
    engine.broker.setcash(1)
    engine.adddata(feed, name="nav")
    engine.addstrategy(HoldNav)
    engine.addanalyzer(bt.analyzers.DrawDown, _name="risk")
    result = engine.run()[0]
    return -result.analyzers.risk.get_analysis()["max"][
        "drawdown"
    ], engine.broker.getvalue()


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("experiment", type=Path)
    data = json.loads(parser.parse_args().experiment.read_text(encoding="utf8"))
    report = review(data)
    for label, stats in [
        ("strategy", report["strategy"][0]),
        ("hold", report["hold"]),
        ("benchmark", report["benchmark"]),
    ]:
        dd, final = verify(data["dates"], data[label])
        if not isclose(stats["drawdown"], dd, abs_tol=1e-8) or not isclose(
            final, data[label][-1], abs_tol=1e-8
        ):
            raise SystemExit(f"{label}: mismatch")
        print(
            f"{label}: {len(data['dates'])} observations, final {final:.6f}, max drawdown {dd:.6f}% OK"
        )
