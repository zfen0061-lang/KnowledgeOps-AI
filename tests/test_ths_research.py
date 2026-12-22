from datetime import datetime
from unittest import TestCase
from unittest.mock import patch
from tempfile import TemporaryDirectory
from ktem.research import ths_research as ths, hithink
from ktem.research.desk import Desk, CN_TIME

TS = int(datetime(2025, 12, 31, tzinfo=CN_TIME).timestamp() * 1000)
STOCK = dict(thscode="600519.SH", name="贵州茅台")
ROW = dict(
    STOCK, period="quarterly", currency="CNY", period_end_ms=TS, report_date_ms=TS
)


class Research(TestCase):
    def setUp(self):
        hithink._memory.clear()
        self.addCleanup(hithink._memory.clear)
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.desk = Desk(tmp.name)
        self.desk.hithink_key = "test"

    @patch.object(ths, "request")
    def test_statements_keep_missing_and_negative(self, get):
        get.side_effect = [
            dict(item=[dict(ROW, operating_income=8)]),
            dict(item=[]),
            dict(item=[dict(ROW, act_cash_flow_net=-5)]),
        ]
        forms = ths.statements("test", "600519.SH")["forms"]
        self.assertEqual(forms["资产负债表"], [])
        self.assertEqual(forms["利润表"][0][2:], [8, None, None, None])
        self.assertEqual(forms["现金流量表"][0][2], -5)

    @patch.object(ths, "request")
    def test_statements_reject_mismatch(self, get):
        for rows in [
            [ROW, ROW],
            [dict(ROW, currency="USD")],
            [dict(ROW, thscode="000001.SZ")],
            [dict(ROW, report_date_ms=TS - 86400000)],
        ]:
            get.return_value = dict(item=rows)
            with self.assertRaises(ValueError):
                ths.statements("test", "600519.SH")

    @patch.object(ths, "request")
    def test_sector(self, get):
        get.side_effect = [
            dict(item=[dict(thscode="881101.TI", name="种植业与林业")]),
            dict(
                timestamp=TS,
                item=[dict(thscode="881101.TI", price_change_ratio_pct=-1)],
            ),
            dict(timestamp=TS, item=[STOCK]),
        ]
        self.assertEqual(ths.view(self.desk, "industry", {})["rows"][0][2], -1)
        self.assertEqual(
            ths.view(self.desk, "members", dict(code="881101.TI"))["rows"][0][0],
            "600519.SH",
        )
        with self.assertRaises(ValueError):
            ths.members("test", "industry", "../../")
        self.assertEqual(get.call_count, 3)

    @patch.object(ths, "request")
    def test_pool_paging(self, get):
        def page(n):
            return dict(
                timestamp=TS,
                pagination=dict(total=2, page=n, pages=2),
                item=[dict(STOCK, thscode=f"00000{n}.SZ", continue_day_cnt=n)],
            )

        get.side_effect = [page(1), page(2)]
        rows = ths.limits("test")["rows"]
        self.assertEqual([r[2] for r in rows], [2, 1])
        self.assertIsNone(rows[0][4])
        get.side_effect = [page(1), page(1)]
        with self.assertRaises(ValueError):
            ths.limits("test")

    @patch.object(ths, "request")
    def test_ladder(self, get):
        get.return_value = dict(
            item=[
                dict(
                    date="2025-12-31",
                    boards=dict(
                        two_board=[dict(STOCK, board_num=2, seal_nextday=True)]
                    ),
                )
            ]
        )
        self.assertEqual(
            ths.special("test", "ladder")["series"]["2025-12-31"],
            [["600519.SH", "贵州茅台", 2]],
        )

    @patch.object(ths, "request")
    def test_calendar_and_billboard(self, get):
        get.return_value = dict(
            timestamp=TS, item=[dict(date="20251231"), dict(date="20251230")]
        )
        self.assertEqual(
            ths.special("test", "calendar")["days"], ["2025-12-30", "2025-12-31"]
        )
        get.return_value = dict(
            trade_date="2025-12-30",
            stock_items=[dict(STOCK, range_days=i, net_value=-1) for i in (1, 3)],
        )
        data = ths.special("test", "billboard")
        self.assertEqual(data["asof"], "2025-12-30")
        self.assertEqual([r[2] for r in data["rows"]], [1, 3])

    @patch.object(ths, "request", side_effect=ValueError())
    def test_fallback(self, get):
        self.assertIsNone(ths.view(self.desk, "industry", {}))
        self.assertTrue(self.desk.notes)
        self.desk.hithink_key = None
        with self.assertRaises(ValueError):
            self.desk.route("u", dict(task="ladder"))
        self.assertEqual(get.call_count, 1)

    @patch.object(ths, "request")
    def test_ladder_batch_alignment(self, get):
        def candle(t):
            return dict(
                date_ms=t,
                open_price=8,
                high_price=11,
                low_price=8,
                close_price=10,
                volume=200,
            )

        group = dict(
            thscode="600519.SH",
            item=[candle(TS + 86400000), candle(TS), candle(TS - 86400000)],
        )
        get.return_value = dict(interval="1d", adjust="none", item=[group])
        rows = ths.ladder_batch("test", "2025-12-31", ["600519.SH"])
        self.assertEqual(
            [r[0] for r in rows["600519.SH"]], ["2025-12-30", "2025-12-31"]
        )
        self.assertEqual(get.call_args.args[2]["end"], TS + 86400000 - 1)
        group["item"] = [candle(TS - 86400000)]
        self.assertEqual(ths.ladder_batch("test", "2025-12-31", ["600519.SH"]), {})
        group["item"] = [candle(TS), candle(TS)]
        self.assertEqual(ths.ladder_batch("test", "2025-12-31", ["600519.SH"]), {})
        with self.assertRaises(ValueError):
            ths.ladder_batch("test", "2025-12-31", ["000001.SZ"])

    @patch.object(ths, "ladder_batch", side_effect=ValueError())
    def test_ladder_keep_rank_on_failure(self, load):
        series = {"2025-12-31": [[f"{i:06}.SZ", "示例", 2] for i in range(11)]}
        data = ths.ladder_view(self.desk, series, None)
        self.assertEqual(len(data["rows"]), 11)
        self.assertEqual(data["quotes"], {})
        self.assertEqual(load.call_count, 2)
        with self.assertRaises(ValueError):
            ths.ladder_view(self.desk, series, "2025-12-30")
