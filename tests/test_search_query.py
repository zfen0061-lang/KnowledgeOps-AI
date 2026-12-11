import unittest
from types import SimpleNamespace
from unittest.mock import Mock

from ktem.reasoning.language import search_query


class SearchQueryTests(unittest.TestCase):
    question = "NVIDIA 截至 2026-07-26 的单季度营业收入是多少百万美元？"

    def test_english_date_format_preserves_the_query_date(self):
        translation = "What was NVIDIA's quarterly revenue as of July 26, 2026, in millions of dollars?"
        llm = Mock()
        llm.invoke.return_value = SimpleNamespace(text=translation)
        self.assertEqual(search_query(self.question, llm), translation)

    def test_added_amount_or_changed_period_keeps_the_original_query(self):
        llm = Mock()
        for translation in (
            "NVIDIA's quarterly revenue as of July 26, 2026, is 100 million USD.",
            "What was NVIDIA's quarterly revenue as of July 25, 2026?",
        ):
            llm.invoke.return_value = SimpleNamespace(text=translation)
            self.assertEqual(search_query(self.question, llm), self.question)

    def test_invalid_date_cannot_silently_disappear(self):
        question = "NVIDIA 截至 2026-07-99 的单季度营收是多少？"
        llm = Mock()
        llm.invoke.return_value = SimpleNamespace(text="What was NVIDIA's quarterly revenue?")
        self.assertEqual(search_query(question, llm), question)
