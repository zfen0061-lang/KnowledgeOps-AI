import unittest
from decimal import Decimal

from ktem.research.china_reports import normalize
from ktem.research.dashboard import insights
from ktem.research.markets import cn_series, financial_rows


class ChinaReportTests(unittest.TestCase):
    def test_period_and_numeric_verification(self):
        from types import SimpleNamespace
        from ktem.index.file.filing_scope import (
            chinese_metric,
            scoped_filings,
            source_from,
        )
        from ktem.research.china_reports import verified_revenue

        meta = dict(
            company_name="测试公司",
            stock_code="000001",
            market="CN-A",
            exchange="SZSE",
            announcement_id="12345678",
            period_end="2026-09-30",
            physical_page=7,
            source_url="https://static.cninfo.com.cn/finalpage/2026-10-15/12345678.PDF",
        )
        q = "测试公司2026年前三季度营业收入是多少元？"
        self.assertEqual(chinese_metric(q), "营业收入")
        sources = {"current": source_from("test", meta)}
        self.assertEqual(scoped_filings(q, sources), ["current"])
        self.assertEqual(scoped_filings("2025年报", sources), [])
        self.assertIsNone(chinese_metric("为什么营业收入下跌？"))
        feed = SimpleNamespace(
            company=lambda code: {"2026-09-30": ["", "", ["1000.56"]]}
        )
        doc = SimpleNamespace(metadata=meta, text="营业收入（元） 1,000.56")
        self.assertIn("#page=7", verified_revenue(q, [doc], feed))
        doc.text = "其中：营业收入  1,000.56  987.43"
        self.assertIn("#page=7", verified_revenue(q, [doc], feed))
        self.assertIsNone(
            verified_revenue(q.replace("前三季度", "第三季度"), [doc], feed)
        )
        doc.text = "营业收入（元） 21,000.56"
        self.assertIsNone(verified_revenue(q, [doc], feed))

    def test_issuer_date_and_pdf_validation(self):
        base = dict(
            secCode="600519",
            orgId="org1",
            announcementId="1234567890",
            secName="贵州茅台",
            announcementTitle="2025年年度报告",
            adjunctUrl="finalpage/2026-04-01/1234567890.PDF",
        )
        for k, val in [
            ("orgId", "other"),
            ("secCode", "600518"),
            ("announcementTitle", "2025年年度报告（英文版）"),
            ("announcementTitle", "关于2025年年度报告的说明"),
            ("adjunctUrl", "finalpage/2026-04-01/0000000000.PDF"),
            ("adjunctUrl", "https://example.org/1234567890.PDF"),
        ]:
            self.assertFalse(normalize([dict(base, **{k: val})], "600519.SH", "org1"))
        parsed = normalize([base, base], "600519.SH", "org1")
        self.assertEqual(len(parsed), 1)
        self.assertEqual(parsed["1234567890"]["period_end"], "2025-12-31")

    def test_cumulative_roe_and_leverage_are_not_differenced(self):
        one = dict(
            SECUCODE="000001.SZ",
            CURRENCY="CNY",
            REPORT_DATE="2025-03-31",
            NOTICE_DATE="2025-04-25",
            OPERATE_INCOME_PK=200,
            PARENTNETPROFIT=50,
            NETCASH_OPERATE_PK=50,
            MLR=100,
            ZCFZL=42,
            ROEJQ=5,
        )
        two = dict(
            one,
            REPORT_DATE="2025-06-30",
            NOTICE_DATE="2025-08-01",
            OPERATE_INCOME_PK=300,
            PARENTNETPROFIT=60,
            NETCASH_OPERATE_PK=30,
            MLR=120,
            ZCFZL=45,
            ROEJQ=9,
        )
        data = financial_rows({"result": {"data": [one, two]}}, "000001.SZ")
        series = cn_series("000001.SZ", data, False)
        self.assertEqual(series["2025-04-01", "2025-06-30", 3][0], Decimal(20))
        summary = insights(series, "2025-04-01", "2025-06-30", True, False)
        for text in (
            "20.00%",
            "10.00%",
            "45.00%",
            "9.00%",
            "年初至今",
            "经营现金流为负",
        ):
            self.assertIn(text, summary)
