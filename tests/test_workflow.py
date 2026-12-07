import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import Mock, patch

from kotaemon.base import Document
from ktem.research.financials import Fact
from ktem.research.workflow import ResearchWorkflow, distinct_passages

from test_research import ACC, CIK, COMPANY, FILING


class WorkflowTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        data = Path(temp.name)
        config = patch(
            "ktem.research.workflow.settings",
            SimpleNamespace(KH_USER_DATA_DIR=data, KH_APP_DATA_DIR=data),
        )
        config.start()
        self.addCleanup(config.stop)
        self.index = Mock(id=1)
        self.index.name = "Financial Research Demo"
        self.app = SimpleNamespace(
            index_manager=SimpleNamespace(indices=[self.index]),
            default_settings=SimpleNamespace(flatten=lambda: {}),
        )
        self.workflow = ResearchWorkflow(self.app)

    def test_filing_download_and_index_run_once_per_accession(self):
        pipeline = self.index.get_indexing_pipeline.return_value
        calls = []

        def stream(path, reindex, source_metadata):
            calls.append(source_metadata)
            self.assertEqual(path.read_text(), "<html>filing</html>")
            yield object()
            return ["file-A"], [None], []

        pipeline.stream.side_effect = stream
        with patch(
            "ktem.research.workflow.sec.request",
            return_value=SimpleNamespace(text="<html>filing</html>"),
        ) as fetch:
            self.workflow.import_filing("alice", FILING)
            self.workflow.import_filing("alice", FILING)
            fetch.assert_called_once_with(FILING.url)
        self.assertEqual(len(calls), 1)
        self.assertEqual(calls[0]["sec_accession"], ACC)
        self.assertEqual(calls[0]["source_url"], FILING.url)
        self.assertEqual(
            self.workflow.store.imports("alice", 1, CIK)[0]["file_id"], "file-A"
        )

    def test_report_collects_distinct_excerpts_and_reopens_with_original_links(self):
        self.workflow.store.claim_import("alice", 1, FILING)
        self.workflow.store.finish_import("alice", 1, ACC, file_id="file-A")
        self.workflow.store.save_facts(
            [
                Fact(
                    CIK,
                    "Revenue",
                    "Revenues",
                    96_221_000_000,
                    "USD",
                    2027,
                    "Q2",
                    "2026-04-27",
                    "2026-07-26",
                    "2026-08-26",
                    ACC,
                    "10-Q",
                )
            ]
        )

        def doc(text):
            return Document(text=text, metadata={"file_id": "file-A"})

        outlook = doc(
            "Management expects continued demand for accelerated computing workloads."
        )
        capital = doc(
            "Capital allocation includes additional operational spending in the next fiscal period."
        )
        risks = doc(
            "Regulatory changes could restrict the products available in export markets."
        )
        supply = doc(
            "Supply concentration can delay delivery of networking components."
        )
        business = doc(
            "Accelerator shipments drove revenue increases across global data centers."
        )

        def retrieve(query):
            if "risk" in query:
                return [risks, risks, supply]
            if "management" in query:
                return [outlook, outlook, capital]
            if "business drivers" in query:
                return [business, outlook]
            return [business]

        self.index.get_retriever_pipelines.return_value = [retrieve]
        llm = Mock()
        llm.invoke.return_value = Document(text="中文摘录")

        def stream(*args, **kwargs):
            yield object()
            return Document(text="模型认为需求仍值得关注。【1】")

        qa = SimpleNamespace(
            answering_pipeline=SimpleNamespace(
                llm=llm, system_prompt="", stream=stream
            ),
            evidence_pipeline=lambda docs: Document(content=(0, "evidence", [])),
        )
        with patch(
            "ktem.research.workflow.FullQAPipeline.get_pipeline", return_value=qa
        ):
            report = self.workflow.generate_report(
                "alice", COMPANY, "Explain business drivers."
            )
            with self.assertRaises(ValueError):
                self.workflow.generate_report(
                    "bob", COMPANY, "Explain business drivers."
                )
        self.assertEqual(report.count("Management expects continued demand"), 1)
        self.assertIn(capital.text, report)
        self.assertIn(supply.text, report)
        self.assertIn("96,221,000,000", report)
        self.assertIn("SEC 申报值", report)
        self.assertIn(FILING.url, report)
        self.assertIn("## 历史变化 · Python 计算", report)
        self.assertIn("## 研究问题与模型解读", report)
        report_id = self.workflow.store.reports("alice", CIK)[0][1]
        self.assertEqual(self.workflow.store.report("alice", report_id), report)
        self.assertEqual(self.workflow.store.report("bob", report_id), "")
        self.assertEqual(
            distinct_passages([outlook, capital], 2, exclude=[outlook]), [capital]
        )
