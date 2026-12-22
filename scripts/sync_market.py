"""Refresh local A-share desk caches. No keys required."""

import argparse
import json
from datetime import datetime
from theflow.settings import settings
from ktem.research.desk import Desk, default_end, CN_TIME, CACHE_ERRORS, INDEX, FUNDS
from ktem.research.markets import save


def main(argv=None):
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--tasks",
        nargs="+",
        choices=[
            "home",
            "national",
            "screen",
            "etf",
            "industry",
            "concept",
            "billboard",
            "pulse",
            "pulse-history",
            "tracking",
            "radar",
            "etfk",
        ],
        default=[
            "home",
            "national",
            "screen",
            "etf",
            "industry",
            "concept",
            "billboard",
            "pulse",
            "tracking",
            "radar",
            "etfk",
        ],
    )
    import sys

    if argv is None:
        argv = sys.argv[1:]
    opts = parser.parse_args(argv)
    root = settings.KH_USER_DATA_DIR / "market-cache"
    path = root / "desk" / "sync-status.json"
    status = json.loads(path.read_text(encoding="utf8")) if path.exists() else {}
    failed = False

    def refresh(name, fn):
        nonlocal failed
        desk = Desk(root)
        entry = status.setdefault(name, {})
        entry["attempt"] = datetime.now(CN_TIME).isoformat()
        try:
            fn(desk)
            if desk.notes or desk.feed.notes:
                raise ValueError("incomplete")
            entry.update(success=entry["attempt"], error=None)
        except CACHE_ERRORS as e:
            failed = True
            entry["error"] = type(e).__name__
        save(path, status)
        print(name, entry["error"] or "OK", flush=True)

    from ktem.research.pulse import archive
    from ktem.research.tracking import refresh as track

    for task in opts.tasks:
        if task == "pulse-history":
            from ktem.research.pulse import pulse

            refresh(task, lambda d: pulse(d, backfill=True))
            continue
        if task == "etfk":
            from ktem.research.radar import candles

            for code in FUNDS:
                refresh("etfk-" + code, lambda d, c=code: candles(d, c))
            continue
        if task == "tracking":
            refresh(task, track)
            continue
        refresh(
            task, lambda d: d.route("scheduler", dict(task=task, end=default_end()))
        )
    if argv and "--tasks" in argv:
        return int(failed)
    codes = set()
    for watch in (root / "private").glob("*/desk.json"):
        codes.update(json.loads(watch.read_text(encoding="utf8")))

    def company(d):
        d.overview(code)
        if code not in INDEX and code not in FUNDS:
            d.feed.company(code)
            d.events(code)

    for i, code in enumerate(sorted(codes)):
        refresh("watch-" + str(i), company)
    refresh("archive", archive)
    return int(failed)


def start_market_updates():
    """One serial background worker per application process."""
    import logging
    import threading
    import time

    def worker():
        time.sleep(30)
        while True:
            try:
                failed = main([])
                from decouple import config

                since = config("KO_HISTORY_SINCE", default="")
                if (
                    since
                    and since.isdecimal()
                    and 1991 <= int(since) <= datetime.now(CN_TIME).year
                ):
                    from scripts.backfill_market import main as backfill

                    backfill(["--all", "--quarters", "--since", since, "--limit", "10"])
            except Exception as exc:
                logging.warning("Market refresh failed: %s", type(exc).__name__)
                failed = True
            time.sleep(900 if failed else 3600)

    threading.Thread(target=worker, name="market-updates", daemon=True).start()


if __name__ == "__main__":
    raise SystemExit(main())
