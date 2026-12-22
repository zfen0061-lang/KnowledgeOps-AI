import json
import unittest
from unittest.mock import patch, Mock
from pathlib import Path
from tempfile import TemporaryDirectory

from ktem.research.radar import candles, clean_series, radar
from ktem.research.desk import Desk
from scripts.backfill_market import jobs, run


class RadarTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.desk = Desk(Path(tmp.name))

    def test_series(self):
        d = {
            "dates": ["2025-01-01", "2025-01-02"],
            "industries": {"宽基": {"share": [None, 0]}},
        }
        self.assertEqual(clean_series(d, "dates", ["share"])[1]["宽基"], [[None, 0]])
        d["dates"].reverse()
        with self.assertRaises(ValueError):
            clean_series(d, "dates", ["share"])
        d["dates"].pop()
        with self.assertRaises(ValueError):
            clean_series(d, "dates", ["share"])

    @patch("ktem.research.radar.snapshot")
    @patch("ktem.research.radar.get")
    def test_partial(self, get, snapshot):
        snapshot.return_value = dict(years=[2024, 2025], items=[dict(industry="宽基")])
        get.side_effect = lambda path: dict(
            dates=[path[-4:] + "-02-01"],
            industries={}
            if path.endswith("2024")
            else {"宽基": {"total_share": [100]}},
        )
        self.assertEqual(radar(self.desk)["totals"]["宽基"], [None, 100])

    @patch("ktem.research.radar.fallback_bars")
    @patch("ktem.research.radar.snapshot", return_value=dict(items=[]))
    def test_candles(self, snapshot, bars):
        with self.assertRaises(ValueError):
            candles(self.desk, "../bad")
        bars.assert_not_called()
        bars.return_value = [
            dict(timestamp=0, open=2, high=3, low=1, close=3, volume=4)
        ]
        result = candles(self.desk, "510300.SH")
        self.assertEqual(result["bars"][0][1:], [2, 3, 3, 1, 4])
        bars.assert_called_once_with("510300.SH", "101", "0")

    def test_retry(self):
        load = Mock(side_effect=[[], [1]])
        queue = [("long-600519.SH-2024", load)]
        self.assertEqual(run(self.desk, queue, 1), 1)
        self.assertEqual(run(self.desk, queue, 1), 0)
        self.assertEqual(run(self.desk, queue, 1), 0)
        self.assertEqual(load.call_count, 2)
        self.assertEqual(
            json.loads((self.desk.root / "long-600519.SH-2024.json").read_text()), [1]
        )

    def test_blocks(self):
        self.assertEqual(
            [k for k, _ in jobs(["600519.SH"], 2007, 2010, False)],
            ["long-600519.SH-2010", "long-600519.SH-2008", "long-600519.SH-2006"],
        )
