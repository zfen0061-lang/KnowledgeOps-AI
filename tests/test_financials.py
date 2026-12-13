import random
import sqlite3
import unittest
from contextlib import closing
from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory

from ktem.research.financials import Fact, annuals, comparisons, quarters
from ktem.research.overview import overview_html
from ktem.research.store import ResearchStore


def fact(start, end, value, filed=None, accession="0000000001-25-000001"):
    return Fact(
        1,
        "Revenue",
        "Revenues",
        value,
        "USD",
        2025,
        "FY",
        start,
        end,
        filed or max(end, "2025-02-01"),
        accession,
        "10-K",
        "CY2024",
    )


class FinancialTests(unittest.TestCase):
    def setUp(self):
        self.totals = [
            fact("2023-07-01", "2023-09-30", 100),
            fact("2023-07-01", "2023-12-31", 240),
            fact("2023-07-01", "2024-03-31", 430),
            fact("2023-07-01", "2024-06-30", 660),
        ]

    def test_non_december_q1_through_q4_and_annual(self):
        periods = quarters(self.totals, "Revenue")
        self.assertEqual([period.value for period in periods], [230, 190, 140, 100])
        self.assertEqual(
            [period.start for period in periods],
            ["2024-04-01", "2024-01-01", "2023-10-01", "2023-07-01"],
        )
        self.assertEqual(
            [period.origin for period in periods], ["derived"] * 3 + ["reported"]
        )
        self.assertEqual(periods[0].inputs, (self.totals[3], self.totals[2]))
        self.assertEqual(annuals(self.totals, "Revenue")[0].inputs, (self.totals[3],))

    def test_direct_quarter_precedes_derivation(self):
        direct = fact("2024-04-01", "2024-06-30", 231)
        self.assertEqual(
            quarters([*self.totals, direct], "Revenue")[0].inputs, (direct,)
        )

    def test_overview_separates_annual_and_quarterly_comparisons(self):
        prior = fact("2022-07-01", "2023-06-30", 500)
        facts = [prior, *self.totals]
        annual = overview_html(comparisons(facts, annual=True), annual=True)
        self.assertIn("同比 +32.00%", annual)
        self.assertNotIn("环比", annual)
        quarter = overview_html(comparisons(facts))
        self.assertIn("环比 +21.05%", quarter)
        self.assertIn("差额推算", quarter)
        self.assertIn(self.totals[-1].source, quarter)
        self.assertIn("230 美元", quarter)

    def test_overview_matches_dates_and_handles_losses(self):
        def profit(start, end, value):
            return replace(fact(start, end, value), metric="Net income", concept="NetIncomeLoss")

        facts = [
            fact("2024-04-01", "2024-06-30", 0),
            fact("2024-07-01", "2024-09-30", 125_000_000),
            profit("2024-04-01", "2024-06-30", -100),
            profit("2024-07-01", "2024-09-30", 123),
            replace(fact("2024-07-03", "2024-09-30", 987), metric="Operating cash flow",
                    concept="NetCashProvidedByUsedInOperatingActivities"),
        ]
        result = overview_html(comparisons(facts))
        self.assertIn("1.25 亿美元", result)
        self.assertIn("环比 基期为零", result)
        self.assertIn("环比 扭亏为盈", result)
        self.assertIn("本期暂无数据", result)
        self.assertNotIn("987", result)
        self.assertIn("暂无单季业绩", overview_html([]))

    def test_no_derivation_across_missing_or_different_start(self):
        rows = [
            self.totals[0],
            self.totals[2],
            replace(self.totals[3], start="2023-06-27"),
        ]
        self.assertEqual([p.value for p in quarters(rows, "Revenue")], [100])

    def test_yoy_and_qoq(self):
        rows = [*self.totals, fact("2024-07-01", "2024-09-30", 250)]
        current = comparisons(rows)[0]
        self.assertAlmostEqual(current["qoq"], (250 - 230) / 230 * 100)
        self.assertEqual(current["yoy"], 150)
        self.assertEqual(current["prior_year"].end, "2023-09-30")

    def test_incompatible_or_missing_periods_are_not_compared(self):
        rows = [
            fact("2024-07-01", "2024-09-30", 100),
            fact("2024-04-10", "2024-06-30", 90),
            fact("2023-07-16", "2023-09-30", 80),
        ]
        # The contiguous prior interval has a different duration and the prior-year
        # interval is both shorter and shifted on its start date.
        current = comparisons(rows)[0]
        self.assertIsNone(current["qoq"])
        self.assertIsNone(current["yoy"])
        self.assertIsNone(comparisons(rows[:1])[0]["prior_year"])

    def test_nonpositive_denominators(self):
        for value in (0, -10):
            with self.subTest(value=value):
                current = comparisons(
                    [
                        fact("2024-07-01", "2024-09-30", 12),
                        fact("2024-04-01", "2024-06-30", value),
                        fact("2023-07-01", "2023-09-30", value),
                    ]
                )[0]
                self.assertIsNotNone(current["previous"])
                self.assertIsNotNone(current["prior_year"])
                self.assertIsNone(current["qoq"])
                self.assertIsNone(current["yoy"])

    def test_annual_yoy_requires_consecutive_fiscal_years(self):
        older = fact("2022-07-01", "2023-06-30", 500)
        current = comparisons([older, self.totals[-1]], annual=True)[0]
        self.assertEqual(current["yoy"], 32)
        self.assertIsNone(current["qoq"])
        gap = replace(older, end="2023-06-28")
        self.assertIsNone(comparisons([gap, self.totals[-1]], annual=True)[0]["yoy"])

    def test_restatement_and_duplicates_deterministic(self):
        original = self.totals[0]
        restated = replace(
            original,
            value=123,
            filed="2025-04-03",
            accession="0000000001-25-000009",
            form="10-K/A",
        )
        conflict = replace(
            restated, value=999, filed="2025-04-04", accession="0000000001-25-000010"
        )
        rows = [original, restated, restated, conflict, replace(conflict, value=888)]
        random.Random(5).shuffle(rows)
        self.assertEqual(quarters(rows, "Revenue")[0].inputs, (restated,))

    def test_derivation_preserves_previous_as_filed_at_total(self):
        amendment = replace(
            self.totals[0],
            value=110,
            filed="2025-04-01",
            accession="0000000001-25-000003",
        )
        periods = quarters([*self.totals[:2], amendment], "Revenue")
        self.assertEqual([period.value for period in periods], [140, 110])
        self.assertEqual(periods[0].inputs[1], self.totals[0])

    def test_upgrades_old_database_and_keeps_historical_facts(self):
        with TemporaryDirectory() as directory:
            path = Path(directory) / "research.sqlite3"
            f = self.totals[0]
            with closing(sqlite3.connect(path)) as db:
                db.executescript("""
                    CREATE TABLE facts (
                        cik INTEGER, metric TEXT, concept TEXT, value INTEGER,
                        unit TEXT, fy INTEGER, fp TEXT, start TEXT, end TEXT,
                        filed TEXT, accession TEXT,
                        PRIMARY KEY (cik, concept, unit, start, end, accession, value)
                    );
                    INSERT INTO facts VALUES (
                        1, 'Revenue', 'Revenues', 100, 'USD', 2025, 'FY',
                        '2023-07-01', '2023-09-30', '2025-02-01', '0000000001-25-000001'
                    );
                """)
            store = ResearchStore(path)
            amendment = replace(f, value=222, accession="0000000001-25-000002")
            store.save_facts([f, f, amendment, replace(f, cik=2)])
            self.assertEqual(store.facts(1), [f, amendment])
            self.assertTrue(amendment.source.endswith("0000000001-25-000002-index.htm"))
            self.assertEqual(len(store.facts(2)), 1)


if __name__ == "__main__":
    unittest.main()
