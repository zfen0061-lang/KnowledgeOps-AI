import unittest

from kotaemon.base import Document
from ktem.research.evidence import structured_research_answer
from ktem.research.financials import Fact
from ktem.research.query import expand_research_query, parse_research_query


class ResearchEvidenceTests(unittest.TestCase):
    def test_chinese_query_understands_fiscal_years_but_does_not_invent_issuers(self):
        parsed = parse_research_query(
            "Microsoft 2024 和 2023 财年的营业收入增长了多少？",
            [("Microsoft", "789019")],
        )
        self.assertEqual(
            (parsed.issuers, parsed.years, parsed.intent),
            (("789019",), (2024, 2023), "growth"),
        )
        query = parse_research_query("NVIDIA 2026 财年营业收入和净利润分别是多少？")
        self.assertEqual(query.years, (2026,))
        self.assertEqual(query.issuers, ())
        self.assertEqual(query.intent, "multi_metric_lookup")
        self.assertEqual(
            expand_research_query(query, "NVIDIA FY2026"),
            "NVIDIA FY2026 Revenue Net income",
        )

    def test_exact_metrics_require_all_values_and_authorized_accessions(self):
        filing = Document(
            text="filing",
            id_="chunk",
            metadata={
                "file_name": "SEC-10-K-source.html",
                "sec_company": "Example Inc.",
                "sec_cik": "10",
                "sec_period": "2025-12-31",
                "sec_form": "10-K",
                "sec_accession": "0000000010-26-000001",
                "source_url": "https://www.sec.gov/Archives/edgar/data/10/000000001026000001/fy25.htm",
            },
        )
        facts = [
            Fact(
                10,
                "Revenue",
                "Revenues",
                20_000_000,
                "USD",
                2025,
                "FY",
                "2025-01-01",
                "2025-12-31",
                "2026-03-01",
                "0000000010-26-000001",
                "10-K",
            ),
            Fact(
                10,
                "Net income",
                "NetIncomeLoss",
                7_000_000,
                "USD",
                2025,
                "FY",
                "2025-01-01",
                "2025-12-31",
                "2026-03-01",
                "0000000010-26-000001",
                "10-K",
            ),
            Fact(
                10,
                "Net income",
                "NetIncomeLoss",
                77_000_000,
                "USD",
                2025,
                "FY",
                "2025-01-01",
                "2025-12-31",
                "2026-03-02",
                "0000000010-26-000002",
                "10-K",
            ),
        ]
        question = "Example 2025 财年营业收入和净利润分别是多少百万美元？"
        answer = structured_research_answer(question, [filing], lambda _: facts)
        self.assertEqual(
            [record.amount for record in answer.evidence], [20_000_000, 7_000_000]
        )
        self.assertIn("7 百万美元", answer.text)
        self.assertEqual(
            [record.chunk_id for record in answer.evidence], ["chunk", "chunk"]
        )
        missing = structured_research_answer(question, [filing], lambda _: facts[1:])
        self.assertFalse(missing.evidence)
        self.assertIn("无法确认", missing.text)
        self.assertIsNone(
            structured_research_answer(
                question, [], lambda _: self.fail("must not query facts")
            )
        )
        self.assertIsNone(
            structured_research_answer(
                "What was Example's FY2025 gaming revenue?", [filing]
            )
        )
        self.assertIsNone(
            structured_research_answer(
                "What was Example's FY2025 gross margin?", [filing]
            )
        )
        self.assertFalse(
            structured_research_answer(
                "What was Example's FY2025 revenue in EUR?", [filing], lambda _: facts
            ).evidence
        )

    def test_yoy_uses_both_periods_and_rejects_an_unsupported_accession(self):
        filings, facts = [], []
        for year, value, sequence in (
            (2024, 100_000_000, "1"),
            (2025, 125_000_000, "2"),
        ):
            end = f"{year}-12-31"
            accession = f"0000000010-26-00000{sequence}"
            facts.append(
                Fact(
                    10,
                    "Revenue",
                    "Revenues",
                    value,
                    "USD",
                    year,
                    "FY",
                    f"{year}-01-01",
                    end,
                    f"{year + 1}-02-28",
                    accession,
                    "10-K",
                )
            )
            filings.append(
                Document(
                    text="filing",
                    id_=accession,
                    metadata={
                        "file_name": "SEC-10-K-source.html",
                        "sec_company": "Example Inc.",
                        "sec_cik": "10",
                        "sec_period": end,
                        "sec_form": "10-K",
                        "sec_accession": accession,
                        "source_url": f"https://www.sec.gov/Archives/edgar/data/10/{accession.replace('-', '')}/fy.htm",
                    },
                )
            )
        question = "Example 2025 财年营收同比增长百分之多少？"
        answer = structured_research_answer(question, filings, lambda _: facts)
        self.assertIn("+25.00%", answer.text)
        self.assertEqual(
            [record.fiscal_period for record in answer.evidence],
            ["2024-12-31", "2025-12-31"],
        )
        self.assertFalse(
            structured_research_answer(question, filings[1:], lambda _: facts).evidence
        )
