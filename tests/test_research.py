import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import Mock, patch

import httpx

from ktem.research import sec
from ktem.research.store import ResearchStore
from ktem.research.sync import synchronize


CIK = 1045810
ACC = "0001045810-26-000075"
COMPANY = sec.Company(CIK, "NVDA", "NVIDIA CORP")
FILING = sec.Filing(
    CIK,
    COMPANY.name,
    "10-Q",
    "2026-08-26",
    "2026-07-26",
    ACC,
    sec.filing_index(CIK, ACC),
)


class SECUnitTests(unittest.TestCase):
    def test_ticker_and_name_search(self):
        self.addCleanup(sec._companies.cache_clear)
        response = Mock()
        response.json.return_value = {
            "0": {"cik_str": CIK, "ticker": "NVDA", "title": COMPANY.name},
            "1": {"cik_str": 99, "ticker": "XN", "title": "NVIDIA Fund"},
        }
        with patch.object(sec, "request", return_value=response) as request:
            self.assertEqual(sec.search(" nvda "), [COMPANY])
            self.assertEqual(sec.search("Nvidia", limit=1), [COMPANY])
            request.assert_called_once_with(
                "https://www.sec.gov/files/company_tickers.json"
            )

    def test_discovery_deduplicates_accessions_and_ignores_unsafe_paths(self):
        response = Mock()
        response.json.return_value = {
            "name": "NVIDIA CORP",
            "filings": {
                "recent": {
                    "form": ["10-Q", "10-Q", "8-K", "S-8", "10-K"],
                    "accessionNumber": [
                        ACC,
                        ACC,
                        "0001045810-26-000078",
                        "0001045810-26-000080",
                        "0001045810-26-000021",
                    ],
                    "primaryDocument": [
                        "nvda.htm",
                        "duplicate.htm",
                        "../invalid.htm",
                        "s8.htm",
                        "annual.htm",
                    ],
                    "filingDate": ["2026-08-26"] * 5,
                    "reportDate": ["2026-07-26"] * 5,
                }
            },
        }
        with patch.object(sec, "request", return_value=response) as request:
            _, filings = sec.discover(CIK)
        request.assert_called_once_with(
            "https://data.sec.gov/submissions/CIK0001045810.json"
        )
        self.assertEqual([row.form for row in filings], ["10-Q", "10-K"])
        self.assertEqual(filings[0].accession, ACC)
        self.assertTrue(filings[0].url.endswith("/000104581026000075/nvda.htm"))

    def test_request_sets_user_agent_and_handles_http_error(self):
        url = "https://data.sec.gov/test"
        result = httpx.Response(429, request=httpx.Request("GET", url))
        with (
            patch.object(sec, "config", return_value="Example contact@example.org"),
            patch.object(sec.httpx, "get", return_value=result) as get,
        ):
            with self.assertRaisesRegex(RuntimeError, "429"):
                sec.request(url)
            get.assert_called_once_with(
                url, headers={"User-Agent": "Example contact@example.org"}, timeout=45
            )
        with self.assertRaises(ValueError):
            sec.request("http://data.sec.gov/test")


class ResearchStoreTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.path = Path(temp.name) / "research.sqlite3"
        self.store = ResearchStore(self.path)

    def test_watchlist_import_and_report_owner_boundaries(self):
        self.store.watch("alice", COMPANY)
        self.assertEqual(self.store.companies("alice"), [COMPANY])
        self.assertFalse(self.store.companies("bob"))
        self.assertTrue(self.store.claim_import("alice", 1, FILING))
        self.assertFalse(self.store.claim_import("alice", 1, FILING))
        self.store.finish_import("alice", 1, ACC, error="timeout")
        self.assertTrue(self.store.claim_import("alice", 1, FILING))
        self.store.finish_import("alice", 1, ACC, file_id="doc-1")
        self.assertFalse(self.store.claim_import("alice", 1, FILING))
        self.assertFalse(self.store.imports("bob", 1, CIK))
        self.assertTrue(self.store.claim_import("alice", 2, FILING))
        self.assertTrue(self.store.claim_import("bob", 1, FILING))
        report = self.store.save_report("alice", CIK, "report", f"[SEC]({FILING.url})")
        reopened = ResearchStore(self.path)
        self.assertEqual(reopened.report("alice", report), f"[SEC]({FILING.url})")
        self.assertEqual(reopened.report("bob", report), "")
        self.assertFalse(reopened.reports("bob", CIK))

    def test_sync_partial_failure_backoff_and_retry(self):
        self.store.watch("alice", COMPANY)
        workflow = SimpleNamespace(
            store=self.store,
            index=SimpleNamespace(id=1),
            refresh_metrics=Mock(return_value=[{}]),
        )
        second = sec.Filing(
            CIK,
            COMPANY.name,
            "10-K",
            "2026-02-25",
            "2026-01-25",
            "0001045810-26-000021",
            sec.filing_index(CIK, "0001045810-26-000021"),
        )

        def imported(owner, filing):
            if filing == FILING and workflow.import_filing.call_count == 2:
                raise RuntimeError("temporary")
            self.assertTrue(self.store.claim_import(owner, 1, filing))
            self.store.finish_import(
                owner, 1, filing.accession, file_id=filing.accession
            )

        workflow.import_filing = Mock(side_effect=imported)
        with (
            patch.object(sec, "discover", return_value=({}, [FILING, second])),
            patch("ktem.research.sync.time.time", return_value=100),
        ):
            self.assertTrue(
                list(synchronize(workflow, "alice", ["10-K", "10-Q"], 8, True))[0][2]
            )
            self.assertIn(
                "deferred",
                list(synchronize(workflow, "alice", ["10-K", "10-Q"], 8, True))[0][1],
            )
            self.assertEqual(workflow.import_filing.call_count, 2)
            state = self.store.sync_status("alice", CIK)
            self.assertEqual(state["retry_after"], 3700)
            self.assertIsNone(state["last_success"])

        with (
            patch.object(sec, "discover", return_value=({}, [FILING, second])),
            patch("ktem.research.sync.time.time", return_value=3701),
        ):
            self.assertFalse(
                list(synchronize(workflow, "alice", ["10-K", "10-Q"], 8, True))[0][2]
            )
            self.assertFalse(
                list(synchronize(workflow, "alice", ["10-K", "10-Q"], 8, True))[0][2]
            )
        self.assertEqual(workflow.import_filing.call_count, 3)
        state = self.store.sync_status("alice", CIK)
        self.assertEqual(
            (state["last_success"], state["failures"], state["retry_after"]),
            (3701, 0, None),
        )
        self.assertFalse(self.store.sync_status("bob", CIK))
