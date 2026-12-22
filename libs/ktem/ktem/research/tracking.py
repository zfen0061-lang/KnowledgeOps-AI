"""Private, version-specific daily snapshots for opted-in watch rules."""

import hashlib
import json
from datetime import datetime
from .desk import CACHE_ERRORS, CN_TIME
from .markets import save
from .lab import scan, _lock


def key(cfg):
    return hashlib.sha256(
        json.dumps(cfg, sort_keys=True, ensure_ascii=False).encode()
    ).hexdigest()


def read(path):
    return json.loads(path.read_text(encoding="utf8")) if path.is_file() else {}


def history(folder, cfg):
    path = folder / "tracking" / (key(cfg) + ".json")
    with _lock:
        days = read(path)
    ordered = sorted(days, reverse=True)
    items = [days[d] for d in ordered[:30]]
    before = items[1]["picks"] if len(items) > 1 else []
    current = items[0]["picks"] if items else []
    old = {c: i for i, (c, n) in enumerate(before, 1)}
    new = {c for c, n in current}
    changes = [[c, n, i, old.get(c)] for i, (c, n) in enumerate(current, 1)]
    return dict(
        items=items, changes=changes, removed=[p for p in before if p[0] not in new]
    )


def capture(desk, folder, cfg, now=None):
    now = now or datetime.now(CN_TIME)
    watch = read(folder / "desk.json") if (folder / "desk.json").is_file() else []
    mark = len(desk.notes), len(desk.feed.notes)
    result = scan(desk, None, cfg, watch=watch)
    if mark != (len(desk.notes), len(desk.feed.notes)):
        raise ValueError("数据刷新不完整，保留上次记录")
    picks = [[r["code"], r["name"]] for r in result["rows"][: cfg["top"]]]
    path = folder / "tracking" / (key(cfg) + ".json")
    with _lock:
        saved = read(folder / "strategies-v1.json")
        if cfg != saved.get(cfg["name"]):
            raise ValueError("请先保存当前策略，再更新跟踪")
        days = read(path)
        days[now.date().isoformat()] = dict(
            time=now.isoformat(timespec="minutes"),
            summary=result["summary"],
            picks=picks,
            total=result["total"],
        )
        save(path, {k: days[k] for k in sorted(days)[-366:]})
    return history(folder, cfg)


def refresh(desk):
    failures = 0
    for path in desk.feed.root.glob("private/*/strategies-v1.json"):
        for cfg in read(path).values():
            if cfg.get("track"):
                try:
                    capture(desk, path.parent, cfg)
                except CACHE_ERRORS:
                    failures += 1
    if failures:
        raise ValueError("部分策略刷新失败")
