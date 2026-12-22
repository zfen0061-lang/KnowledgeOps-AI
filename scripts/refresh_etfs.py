"""Refresh the public ETF research directory on demand. No background schedule."""

import sys
from pathlib import Path
from collections import Counter

root = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(root), str(root / "libs/ktem"), str(root / "libs/kotaemon")]
from ktem.research.fund_directory import refresh, refresh_holders  # noqa: E402


def main():
    import argparse

    parser = argparse.ArgumentParser()
    parser.add_argument("--holders", action="store_true")
    parser.add_argument("--preview", action="store_true", help="使用本地预览目录")
    parser.add_argument("--cache", type=Path)
    parser.add_argument("--history", help="补取指定指数近120个交易日，例如 创业板")
    args = parser.parse_args()
    path = args.cache
    if args.preview and not path:
        preview = root.parent / "work" / "experience"
        if not preview.is_dir():
            preview = root / "ktem_app_data" / "local-preview"
        path = preview / "user_data" / "market-cache" / "desk"
    if not path:
        from theflow.settings import settings

        path = settings.KH_USER_DATA_DIR / "market-cache" / "desk"
    data = refresh(path)
    print(
        "候选",
        data["candidates"],
        "缺资料",
        len(data["failed"]),
        "已分类",
        len(data["funds"]),
    )
    print(Counter(r["group"] for r in data["funds"].values()))
    if args.holders:
        records, missing = refresh_holders(path, data)
        print("含历史记录", len(records), "本轮无匹配或未取到", len(missing))
    if args.history:
        from ktem.research.fund_directory import backfill

        print(backfill(path, args.history))


if __name__ == "__main__":
    main()
