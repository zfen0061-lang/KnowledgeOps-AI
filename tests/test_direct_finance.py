import json
import unittest
from unittest.mock import Mock, patch

import httpx

from ktem.research.brief import answer, describe, resolve
from ktem.research.intraday import batch, minute, parse


class DirectTest(unittest.TestCase):
    stocks = {
        "600000.SH": ("甲公司", "a"),
        "000002.SZ": ("乙公司", "b"),
        "832000.BJ": ("同名股份", "c"),
        "920000.BJ": ("同名股份", "c"),
    }
    data = {
        "2024-06-30": ["2024-08-10", "", ["100000000", "40000000", "30000000"]],
        "2025-03-31": ["2025-04-10", "", ["50000000", "10000000", "10000000"]],
        "2025-06-30": ["2025-08-10", "", ["130000000", "50000000", "-30000000"]],
    }

    def test_resolution(self):
        self.assertEqual(resolve("帮我看同名股份最近业绩", self.stocks), ["920000.BJ"])
        self.assertEqual(resolve("832000 同名股份的年报", self.stocks), ["832000.BJ"])
        self.assertEqual(resolve("看下 000002", self.stocks), ["000002.SZ"])
        self.assertEqual(len(resolve("甲公司和乙公司的财报", self.stocks)), 2)

    def test_scope(self):
        feed = Mock(notes=[])
        feed.stocks.return_value = self.stocks
        feed.company.return_value = self.data
        text, refs, code = answer("帮我分析甲公司最新的财报", feed)
        self.assertIn("1.30 亿元", text)
        self.assertIn("+30.00%", text)
        self.assertIn("经营现金净流出", text)
        self.assertIn("SH600000", refs)
        self.assertEqual(answer("现金流呢？", feed, code)[2], code)
        self.assertEqual(answer("那乙公司呢？", feed, code)[2], "000002.SZ")
        self.assertIsNone(answer("你好", feed, code))
        self.assertIsNone(answer("美股的财报", feed))
        self.assertIsNone(answer("甲公司与乙公司的财报", feed)[2])
        self.assertIsNone(answer("600001的财报", feed)[2])

    def test_period(self):
        lines, _ = describe("000002.SZ", "乙公司", self.data, "2025年二季度环比")
        self.assertIn("0.80 亿元", lines[1])
        self.assertIn("+60.00%", lines[1])
        self.assertIn("缺少可比", lines[1])
        self.assertFalse(describe("000002.SZ", "乙公司", self.data, "2023年报")[1])

    def test_day_and_prices(self):
        raw = (
            "foo("
            + json.dumps(
                {
                    "bk_884296": {
                        "date": "20241202",
                        "pre": "10",
                        "data": "0930,10;0931,11;1200,0;1500,9;",
                    }
                }
            )
            + ")"
        )
        got = parse(raw, "bk_884296", "2024-12-02")
        self.assertAlmostEqual(got["change"], -10)
        self.assertEqual(len(got["points"]), 3)
        with self.assertRaises(ValueError):
            parse(raw, "bk_884296", "2024-12-01")
        with self.assertRaises(KeyError):
            parse(raw, "bk_881101")
        with self.assertRaises(ValueError):
            batch(None, dict(codes=",".join(map(str, range(12)))))

    @patch("ktem.research.intraday.httpx.get")
    def test_backup_day(self, get):
        resp = Mock()
        resp.json.return_value = {
            "data": {
                "sh600000": {
                    "data": [
                        {
                            "date": "20240102",
                            "prec": "5",
                            "data": ["0930 5.1 50", "1500 5.5 70"],
                        }
                    ]
                }
            }
        }
        get.side_effect = [httpx.TimeoutException("timeout"), resp]
        out = minute("600000.SH", "2024-01-02")
        self.assertEqual(out["source"], "腾讯财经")
        self.assertAlmostEqual(out["change"], 10)

    def test_provider(self):
        from ktem.llms.local_setup import connect, _keys, PROVIDERS

        manager = Mock()
        key = "test-only-value"
        with patch.dict(_keys, {}, clear=True), patch("httpx.post") as post:
            self.assertIsNone(connect("multiuser", "DeepSeek", "demo", key, manager)[0])
            post.assert_not_called()
            post.return_value.status_code = 401
            alias, msg = connect("local", "DeepSeek", "demo", key, manager)
            self.assertIsNone(alias)
            self.assertNotIn(key, msg)
            manager.use_local.assert_not_called()
            post.return_value.status_code = 200
            post.return_value.json.return_value = {
                "choices": [{"message": {"content": "OK"}}]
            }
            for provider in PROVIDERS:
                alias, msg = connect("local", provider, "demo", key, manager)
                self.assertTrue(alias)
                adapter = manager.use_local.call_args.args[1]
                self.assertNotIn(key, str(adapter))
                self.assertEqual(adapter._get_api_key(), key)
                self.assertEqual(adapter.base_url, PROVIDERS[provider][0])
                self.assertNotIn(key, msg)
