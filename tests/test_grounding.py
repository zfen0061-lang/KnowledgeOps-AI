import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import patch

from kotaemon.base import Document
from kotaemon.indices.qa.grounding import build_passages, grounded_sources
from kotaemon.indices.vectorindex import reciprocal_rank_fusion
from kotaemon.loaders.html_loader import financial_table_sections
from ktem.research.financials import Fact
from ktem.research.qa import find_company_fact
from ktem.research.store import ResearchStore


class RetrievalTests(unittest.TestCase):
    def test_hybrid_fuses_agreement_and_keeps_dense_preference(self):
        dense, lexical, both = [
            Document(text=label) for label in ("dense", "lexical", "common")
        ]
        result = reciprocal_rank_fusion([dense, both], [lexical, both])
        self.assertEqual(
            [doc.doc_id for doc in result], [both.doc_id, dense.doc_id, lexical.doc_id]
        )

    def test_citations_reject_unseen_or_unbacked_values(self):
        docs = [
            Document(text="Net income was 59,688 million."),
            Document(text="Revenue was 96,221 million."),
        ]
        evidence = build_passages(docs, 1000)
        question = "What was net income in millions?"
        self.assertEqual(
            grounded_sources(question, "It was 59,688 million.", {1, 2}, evidence), [1]
        )
        self.assertEqual(
            grounded_sources(question, "It was 96,221 million.", {2}, evidence), []
        )
        self.assertEqual(
            grounded_sources(question, "It was 59,688 million.", {3}, evidence), []
        )
        self.assertEqual(
            grounded_sources(
                question, "It was 59,688 million and 2,000.", {1}, evidence
            ),
            [],
        )
        table = build_passages(
            [Document(text="Year | 2026\nRevenue | 96,221\nNet income | 59,688")], 1000
        )
        self.assertEqual(
            grounded_sources(question, "It was 96,221 million.", {1}, table), []
        )

    def test_context_budget_keeps_visible_numbering(self):
        repeated = Document(text="net income 59,688")
        relevant = Document(text="operating income 63,734")
        evidence = build_passages([repeated, repeated, relevant], 40)
        self.assertEqual(list(evidence), [1, 3])
        self.assertEqual(
            grounded_sources("What was income?", "63,734", {2}, evidence), []
        )

    def test_financial_table_row_groups_repeat_period_header(self):
        html = (
            "<table><tr><th>USD millions</th><th>2026</th><th>2025</th></tr>"
            + (
                "<tr><td>Revenue from Item</td><td>111,222</td><td>98,765</td></tr>"
                * 33
            )
            + "</table>"
        )
        sections = list(financial_table_sections(html))
        self.assertGreater(len(sections), 1)
        self.assertTrue(
            all(
                section.startswith("USD millions | 2026 | 2025\n")
                for section in sections
            )
        )
        self.assertEqual(
            sum(
                section.count("Revenue from Item | 111,222 | 98,765")
                for section in sections
            ),
            33,
        )

    def test_structured_exact_value_uses_only_in_scope_accession(self):
        accession = "0001045810-26-000075"
        url = "https://www.sec.gov/Archives/edgar/data/1045810/000104581026000075/nvda-20260726.htm"
        observation = Fact(
            1045810,
            "Revenue",
            "Revenues",
            96_221_000_000,
            "USD",
            2027,
            "Q2",
            "2026-04-27",
            "2026-07-26",
            "2026-08-26",
            accession,
            "10-Q",
        )
        doc = Document(
            text="sales",
            metadata={
                "sec_cik": "1045810",
                "sec_company": "NVIDIA CORP",
                "sec_accession": accession,
                "source_url": url,
            },
        )
        with TemporaryDirectory() as directory:
            ResearchStore(Path(directory) / "research.sqlite3").save_facts(
                [observation]
            )
            with patch(
                "ktem.research.qa.settings", SimpleNamespace(KH_USER_DATA_DIR=directory)
            ):
                text, sources = find_company_fact(
                    "NVIDIA 截至 2026-07-26 的单季度营收是多少百万美元？",
                    [doc],
                )
                self.assertIn("96,221 百万美元", text)
                self.assertEqual(sources, (url,))
                self.assertIsNone(
                    find_company_fact("Apple quarter revenue at 2026-07-26?", [doc])
                )
                self.assertIsNone(
                    find_company_fact(
                        "What was NVIDIA's annual revenue at 2026-07-26?", [doc]
                    )
                )
                doc.metadata["sec_accession"] = "out-of-scope"
                self.assertIsNone(
                    find_company_fact(
                        "What was NVIDIA's quarterly revenue at 2026-07-26?", [doc]
                    )
                )
