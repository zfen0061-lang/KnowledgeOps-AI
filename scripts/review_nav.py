"""Recompute an exported experiment offline. Only reads the supplied JSON."""

import argparse
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "libs/ktem/ktem/research"))
from risk import review  # noqa: E402


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("experiment", type=Path)
    args = parser.parse_args()
    print(
        json.dumps(
            review(json.loads(args.experiment.read_text(encoding="utf8"))),
            ensure_ascii=False,
            indent=2,
            allow_nan=False,
        )
    )
