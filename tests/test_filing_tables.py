import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from llama_index.core.schema import NodeRelationship, RelatedNodeInfo

from kotaemon.base import Document, RetrievedDocument
from ktem.index.file.filing_tables import (
    SourceTable,
    extract_filing_tables,
    table_documents,
)
from ktem.index.file.parent_context import attach_parent_context, text_parent_documents


META = {
    "file_id": "filing",
    "file_name": "example.htm",
    "sec_accession": "test-accession",
}


class FilingTableTests(unittest.TestCase):
    def test_cninfo_link_in_both_evidence_panels(self):
        from ktem.utils.render import Render

        url = "https://static.cninfo.com.cn/finalpage/2026-04-17/fixture.PDF"
        doc = RetrievedDocument(text="营业收入", score=0.5, metadata={"source_url": url})
        for render in (Render.collapsible_with_header, Render.collapsible_with_header_score):
            self.assertIn(f'href="{url}"', render(doc))

    def test_preview_uses_physical_page_and_the_bundled_language_model(self):
        from ktem.utils.render import Render

        doc = RetrievedDocument(
            text='He said "cloud"\nCompetition', score=0.4,
            metadata={
                "file_path": "fixture.pdf", "file_type": "application/pdf",
                "page_label": "iii", "physical_page": 4,
            },
        )
        with patch("ktem.utils.render.os.path.isfile", return_value=True), patch(
            "ktem.utils.render.detect", return_value=[{"lang": "en"}],
        ) as detect:
            html = Render.preview("content", doc)
        self.assertIn('data-page="4"', html)
        self.assertIn('data-search="He said &quot;cloud&quot;"', html)
        detect.assert_called_once_with('He said "cloud" Competition', model="lite", k=1)

    def test_html_keeps_merged_duration_headers_and_missing_cells(self):
        html = """<table><caption>Income statement (in millions)</caption>
        <tr><th></th><th colspan=2>Three Months Ended</th><th colspan=2>Six Months Ended</th></tr>
        <tr><th></th><th>Jul 26, 2026</th><th>Jul 27, 2025</th><th>Jul 26, 2026</th><th>Jul 27, 2025</th></tr>
        <tr><td>Revenue</td><td>96,221</td><td></td><td>177,837</td><td>90,805</td></tr>
        <tr><td>Net income</td><td>59,688</td><td>26,422</td><td>70,000</td><td>40,000</td></tr>
        </table>"""
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder, "test.htm")
            path.write_text(html, encoding="utf-8")
            parents, children = extract_filing_tables(path, META)
            _, repeated = extract_filing_tables(path, META)
        self.assertEqual(
            [doc.doc_id for doc in children], [doc.doc_id for doc in repeated]
        )
        self.assertEqual(len(parents), 1)
        self.assertEqual(len(children), 2)
        self.assertEqual(children[0].metadata["unit"], "millions")
        self.assertEqual(
            json.loads(children[0].metadata["cells_json"]),
            [
                ["2026-07-26", "Three Months Ended", "96,221"],
                ["2026-07-26", "Six Months Ended", "177,837"],
                ["2025-07-27", "Six Months Ended", "90,805"],
            ],
        )
        docs = [RetrievedDocument(**doc.to_dict(), score=0.1) for doc in children]
        parent = parents[0]
        self.assertEqual(
            attach_parent_context(
                docs, {parent.doc_id: parent}, {parent.doc_id: "other"}
            ),
            docs,
        )
        expanded = attach_parent_context(
            docs, {parent.doc_id: parent}, {parent.doc_id: "filing"}
        )
        self.assertEqual([doc.doc_id for doc in expanded], [doc.doc_id for doc in docs])
        self.assertIn("Source table row", expanded[0].text)
        self.assertNotIn("Net income", expanded[0].text)
        self.assertEqual(expanded[1].text, docs[1].text)
        self.assertEqual(
            attach_parent_context(
                docs, {parent.doc_id: parent}, {parent.doc_id: "filing"}, 1
            ),
            docs,
        )

    def test_continued_table_inherits_only_on_next_page(self):
        sources = [
            SourceTable(
                [["", "2025", "2024"], ["Revenue", "20", "17"]],
                "p1",
                "1",
                "USD in millions",
            ),
            SourceTable(
                [["Net income", "7", "4"]], "p2", "2", "Income statement continued"
            ),
            SourceTable(
                [["Income", "9", "2"]], "p5", "5", "Income statement continued"
            ),
        ]
        _, children = table_documents(sources, META)
        self.assertEqual([doc.metadata["page_label"] for doc in children], ["1", "2"])
        self.assertIn("Net income | 2025 | 7", children[-1].text)
        self.assertEqual(children[-1].metadata["unit"], "millions")

    def test_plain_context_requires_a_related_neighbor_from_the_same_section(self):
        source = {NodeRelationship.SOURCE: RelatedNodeInfo(node_id="section")}
        chunks = [
            Document(text=text, metadata={"file_id": "filing"}, relationships=source)
            for text in (
                "Cloud competition requires investment.",
                "The company identifies cloud competition under risk factors.",
                "The stock dividend was declared in March.",
            )
        ]
        [parent] = text_parent_documents(chunks, "filing")
        child = RetrievedDocument(**chunks[1].to_dict(), score=0.7)
        expanded = attach_parent_context(
            [child],
            {parent.doc_id: parent},
            {parent.doc_id: "filing"},
            query="What drives cloud competition?",
        )[0]
        self.assertIn(chunks[0].text, expanded.text)
        self.assertNotIn(chunks[2].text, expanded.text)
        self.assertEqual(expanded.doc_id, child.doc_id)

    @unittest.skipUnless(
        os.environ.get("KNOWLEDGEOPS_FILING_FIXTURES"), "opt-in original filings"
    )
    def test_original_sec_html_and_docx(self):
        root = Path(os.environ["KNOWLEDGEOPS_FILING_FIXTURES"])
        _, html_rows = extract_filing_tables(root / "nvda-20260726.htm", META)
        values = {
            tuple(cell)
            for row in html_rows
            if row.metadata["metric"] == "Revenue"
            for cell in json.loads(row.metadata["cells_json"])
        }
        self.assertIn(("2026-07-26", "Three Months Ended", "96,221"), values)
        self.assertIn(("2026-07-26", "Six Months Ended", "177,837"), values)
        _, docx_rows = extract_filing_tables(root / "Microsoft-FY2024-10-K.docx", META)
        self.assertTrue(
            any(
                ["2024", "", "245,122"] in json.loads(row.metadata["cells_json"])
                for row in docx_rows
                if row.metadata["metric"] == "Revenue"
            )
        )
