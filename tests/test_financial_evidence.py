import pickle
import unittest

from kotaemon.base import Document
from ktem.index.file.financial_evidence import financial_evidence


class FinancialEvidenceTests(unittest.TestCase):
    def test_matching_reported_table_row_outweighs_narrative(self):
        metadata = {"file_name": "Example-FY2025-10-K.pdf"}
        prior = financial_evidence("What was Example's net income in FY2025?")
        prior = pickle.loads(pickle.dumps(prior))
        narrative = Document(text="Net income increased year over year.", metadata=metadata)
        table = Document(text="Amounts in millions\nNet income\n$\n7,125", metadata=metadata)
        self.assertGreater(prior(table), prior(narrative))

    def test_matching_sec_period_and_markdown_cell(self):
        metadata = {"file_name": "SEC-10-Q-example.html", "sec_cik": "42", "sec_company": "Example Inc."}
        body = "Net income | $ | (7,125) |"
        prior = financial_evidence("Example 截至 2025-01-31 的净利润是多少？")
        selected = Document(text=body, metadata={**metadata, "sec_period": "2025-01-31"})
        other = Document(text=body, metadata={**metadata, "sec_period": "2024-01-31"})
        self.assertGreater(prior(selected), prior(other))

    def test_keeps_user_uploads_and_open_ended_questions_outside_the_prior(self):
        unrelated = Document(text="Net income | 8,612", metadata={"file_name": "personal-notes.txt"})
        another_company = Document(text="Net income | 8,612", metadata={"file_name": "Other-FY2025-10-K.pdf"})
        self.assertEqual(financial_evidence("What was net income?")(unrelated), 0.0)
        self.assertEqual(financial_evidence("What was Example's net income?")(another_company), 0.0)
        self.assertIsNone(financial_evidence("Why did net income rise?"))
        self.assertIsNone(financial_evidence("What was the risk to future gross profit?"))
