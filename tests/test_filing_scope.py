import unittest

from ktem.index.file.filing_scope import scoped_filings, source_from


class FilingScopeTests(unittest.TestCase):
    def setUp(self):
        self.sources = {
            "apple": source_from("Apple-FY2024-10-K.pdf"),
            "annual": source_from("SEC-10-K-exchange.html", {
                "sec_cik": "123", "sec_company": "NVIDIA Corp.", "sec_period": "2026-01-25",
            }),
            "quarter": source_from("SEC-10-Q-exchange.html", {
                "sec_cik": "123", "sec_company": "NVIDIA Corp.", "sec_period": "2026-07-26",
                "sec_ticker": "NVDA",
            }),
            "slides": source_from("Industry slides.pdf"),
        }

    def test_known_issuer_and_explicit_date_keep_only_matching_filing_and_unclassified(self):
        for query in (
            "NVIDIA net income on 2026-01-25",
            "What was NVIDIA's revenue for January 25, 2026?",
            "NVIDIA 截至 2026年1月25日的营收",
        ):
            self.assertEqual(scoped_filings(query, self.sources), ["annual", "slides"])

    def test_unknown_or_multiple_issuers_cannot_narrow_scope(self):
        for query in ("What is net income?", "Compare Apple and NVIDIA income"):
            self.assertEqual(scoped_filings(query, self.sources), list(self.sources))

    def test_authorized_filing_ticker_resolves_the_same_issuer(self):
        self.assertEqual(
            scoped_filings("NVDA 2026-07-26 net income", self.sources),
            ["quarter", "slides"],
        )

    def test_comparison_and_missing_date_keep_same_issuer_filings(self):
        for query in (
            "Compare NVIDIA revenue on 2026-01-25 and 2026-07-26",
            "NVIDIA revenue on 2025-01-15",
            "NVIDIA revenue on 2026-02-30",
        ):
            self.assertEqual(scoped_filings(query, self.sources), ["annual", "quarter", "slides"])

    def test_period_must_match_filing_provenance(self):
        sources = {
            "fy2023": source_from("Apple-FY2023-10-K.pdf"),
            "fy2024": source_from("Apple-FY2024-10-K.pdf"),
            "misc": source_from("Ideas for Apple.pptx"),
        }
        self.assertEqual(scoped_filings("Apple FY2024 net income", sources), ["fy2024", "misc"])
        self.assertEqual(scoped_filings("Compare Apple FY2024 net income", sources), list(sources))

    def test_a_share_names_and_explicit_codes_scope_native_queries(self):
        sources = {
            "moutai2024": source_from("CN-SSE-600519.pdf", {
                "company_name": "贵州茅台", "market": "CN-A", "stock_code": "600519",
                "period_end": "2024-12-31", "report_type": "annual_report_summary",
            }),
            "moutai2025": source_from("CN-SSE-600519.pdf", {
                "company_name": "贵州茅台", "market": "CN-A", "stock_code": "600519",
                "period_end": "2025-12-31", "report_type": "annual_report_summary",
            }),
            "byd": source_from("CN-SZSE-002594.pdf", {
                "company_name": "比亚迪", "market": "CN-A", "stock_code": "002594",
                "period_end": "2025-12-31", "report_type": "annual_report_summary",
            }),
        }
        self.assertEqual(scoped_filings("贵州茅台 2025 年度营业收入", sources), ["moutai2025"])
        self.assertEqual(scoped_filings("002594 2025 财年的营收", sources), ["byd"])
        self.assertEqual(scoped_filings("查询 002594.SZ 营业收入", sources), ["byd"])
        self.assertEqual(scoped_filings("营收超过600519万元的公司", sources), list(sources))
        self.assertEqual(scoped_filings("对比贵州茅台和比亚迪营业收入", sources), list(sources))
