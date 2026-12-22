from unittest import TestCase
from unittest.mock import patch, Mock
from ktem.research import batch, lab, peers


class MarketExtensions(TestCase):
    def setUp(self):
        self.desk = Mock(notes=[])
        self.desk.many = lambda codes, fn: [v for v in map(fn, codes) if v is not None]
        self.desk.cached = lambda k, ttl, fn: fn()

    @patch.object(peers, "profile")
    def test_theme_evidence_and_escaping(self, fetch):
        codes = ["300308.SZ", "300502.SZ", "300394.SZ", "002384.SZ", "688498.SH"]
        stocks = {c: (c + "<x>", "") for c in codes}
        self.desk.pool.return_value = [
            [c, c, "通信" if i < 3 else "元件", *([0] * 6), 100]
            for i, c in enumerate(codes)
        ]
        fetch.side_effect = lambda d, c: dict(
            tags=["科技", "通信", "网络"] if c in codes[:3] else [],
            title="光模块" if c != codes[-1] else "无关",
            desc="<script>bad</script>",
        )
        choices, html = peers.discover(self.desk, codes[0], stocks)
        self.assertEqual([c for _, c in choices], codes[1:4])
        self.assertIn("相关主题", choices[-1][0])
        self.assertNotIn("<script>", html)
        self.assertNotIn("<x>", html)
        fetch.side_effect = ValueError()
        choices, _ = peers.discover(self.desk, codes[0], stocks)
        self.assertEqual([c for _, c in choices], sorted(codes[1:3]))

    def test_no_unclassified_peers(self):
        self.desk.pool.return_value = [["600000.SH", "A", "未分类"]]
        self.assertEqual(
            peers.discover(self.desk, "600000.SH", {"600000.SH": ("A", "")})[0], []
        )

    @patch.object(batch, "board_daily", side_effect=ValueError("板块行情不完整"))
    @patch.object(batch, "window")
    def test_batch_independent_and_duplicate(self, window, board):
        bars = [
            dict(
                timestamp=1600000000000 + i * 86400000,
                open=10,
                close=10,
                low=9,
                high=11,
                volume=10,
            )
            for i in range(90)
        ]
        window.return_value = bars, 40
        cfg = lab.validate(dict(kind="ma", name="test", days=40))
        result = batch.run(self.desk, cfg, "588000.sh,881121.TI,588000.SH")
        self.assertEqual(len(result), 2)
        self.assertEqual(result[0]["gain"], lab.replay(bars, cfg)["gain"])
        self.assertIn("error", result[1])
        self.assertNotIn("gain", result[1])
        self.assertEqual(window.call_count, 1)

    def test_batch_limits(self):
        for raw in ["", "bad", "600000", ",".join(f"60000{i}.SH" for i in range(9))]:
            with self.assertRaises(ValueError):
                batch.run(self.desk, {"kind": "ma"}, raw)
        with self.assertRaises(ValueError):
            batch.run(self.desk, {"kind": "leader"}, "600000.SH")
