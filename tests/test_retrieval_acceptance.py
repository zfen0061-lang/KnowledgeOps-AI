import unittest

from kotaemon.base import Document
from kotaemon.indices.vectorindex import reciprocal_rank_fusion
from kotaemon.storages.docstores.mysql_fulltext import (
    mysql_query_terms,
    prefer_metric_and_title,
)


class RetrievalAcceptanceTests(unittest.TestCase):
    def test_focused_query_keeps_the_company_metric_year_and_explicit_number(self):
        question = "What was Apple's net income in 2024, 31.2, in millions of dollars?"
        self.assertEqual(
            mysql_query_terms(question, "focused"), "Apple net income 2024 31 2"
        )

    def test_cjk_terms_are_unchanged_by_english_focusing(self):
        query = "英伟达 2025 年營收是多少？"
        self.assertEqual(
            mysql_query_terms(query, "focused"), mysql_query_terms(query, "baseline")
        )

    def test_metric_and_title_prior_use_indexed_text_and_metadata(self):
        another = Document(id_="another", text="Net income 10", metadata={"file_name": "NVIDIA-2026.pdf"})
        apple = Document(id_="apple", text="Net income 20", metadata={"file_name": "Apple-2024.pdf"})
        self.assertEqual(
            [doc.doc_id for doc in prefer_metric_and_title([another, apple], "Apple's net income?")],
            ["apple", "another"],
        )

    def test_weight_only_changes_order_of_union_within_selected_candidates(self):
        dense = Document(id_="dense", text="dense")
        fulltext = Document(id_="fulltext", text="fulltext")
        self.assertEqual(reciprocal_rank_fusion([dense], [fulltext], 0.35)[0].doc_id, "dense")
        self.assertEqual(reciprocal_rank_fusion([dense], [fulltext], 1.1)[0].doc_id, "fulltext")
