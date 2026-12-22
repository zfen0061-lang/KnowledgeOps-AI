"""Resumable local A-share history. One job = a two-year block or a quarterly universe."""

import argparse
import json
import time
from datetime import datetime
from ktem.research.desk import (
    Desk,
    CACHE_ERRORS,
    CN_TIME,
    default_end,
    universe,
    symbol,
)
from ktem.research.history import block
from ktem.research.markets import save


def jobs(codes, start, end, quarters):
    if quarters:
        cutoff = default_end()
        for y in range(end, start - 1, -1):
            for md in ("12-31", "09-30", "06-30", "03-31"):
                period = f"{y}-{md}"
                if period <= cutoff:
                    yield "pool-" + period, lambda p=period: universe(p)
    for year in reversed(range(start - start % 2, end + 1, 2)):
        for code in codes:
            yield f"long-{code}-{year}", lambda c=code, y=year: block(c, y)


def run(desk, queue, limit):
    path = desk.root / "library-status.json"
    status = json.loads(path.read_text(encoding="utf8")) if path.exists() else {}
    now = time.time()
    recent = datetime.now(CN_TIME).year

    def priority(job):
        return status.get(job[0], {}).get("attempt", 0)

    attempts = errors = 0
    cutoff = default_end()
    for key, load in sorted(queue, key=priority):
        if limit and attempts >= limit:
            break
        file = desk.root / (key + ".json")
        active = (
            int(key[-4:]) + 1 >= recent
            if key.startswith("long-")
            else key[5:] == cutoff
        )
        ttl = 21600 if active else 30 * 86400
        entry = status.get(key, {})
        if (
            file.exists()
            and file.stat().st_mtime > now - ttl
            and file.stat().st_size > 2
        ):
            continue
        if attempts:
            time.sleep(0.5)
        attempts += 1
        entry["attempt"] = time.time()
        try:
            rows = load()
            if not rows:
                raise ValueError("empty history")
            save(file, rows)
            entry.update(count=len(rows), success=entry["attempt"], error=None)
        except CACHE_ERRORS as e:
            errors += 1
            entry["error"] = type(e).__name__ + (
                " (empty)" if str(e) == "empty history" else ""
            )
        status[key] = entry
        if attempts % 100 == 0:
            save(path, status)
        print(key, entry["error"] or entry["count"], flush=True)
    if attempts % 100:
        save(path, status)
    print(f"attempted={attempts} failed={errors}")
    return int(errors > 0)


def main(argv=None):
    today = datetime.now(CN_TIME).year
    p = argparse.ArgumentParser()
    p.add_argument("--since", type=int, required=True)
    p.add_argument("--through", type=int, default=today)
    p.add_argument("--quarters", action="store_true")
    p.add_argument(
        "--limit", type=int, default=10, help="Maximum remote jobs, 0 for unlimited"
    )
    group = p.add_mutually_exclusive_group()
    group.add_argument("--all", action="store_true")
    group.add_argument("--codes", nargs="+")
    a = p.parse_args(argv)
    if (
        not 1991 <= a.since <= a.through <= today
        or a.limit < 0
        or not (a.all or a.codes or a.quarters)
    ):
        p.error("Invalid range or missing dataset")
    from theflow.settings import settings

    desk = Desk(settings.KH_USER_DATA_DIR / "market-cache")
    codes = sorted(set(desk.feed.stocks() if a.all else a.codes or []))
    for code in codes:
        symbol(code)
    if desk.feed.notes:
        print("Using cached directory")
    return run(desk, jobs(codes, a.since, a.through, a.quarters), a.limit)


if __name__ == "__main__":
    raise SystemExit(main())
