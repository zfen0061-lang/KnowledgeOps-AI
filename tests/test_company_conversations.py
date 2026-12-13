import unittest
from types import SimpleNamespace

from ktem.index.file.schema import file_models
from ktem.research.conversations import (
    company_chat_id,
    is_company_chat,
    pilot_files,
    pilot_reports,
)
from sqlalchemy import create_engine
from sqlmodel import Session


class CompanyConversationTests(unittest.TestCase):
    def test_market_collection_and_account_are_independent(self):
        ids = [
            company_chat_id("alice", 1, "SSE.600519"),
            company_chat_id("alice", 1, "SEC.600519"),
            company_chat_id("bob", 1, "SSE.600519"),
            company_chat_id("alice", 2, "SSE.600519"),
        ]
        self.assertEqual(len(set(ids)), 4)
        self.assertTrue(all(is_company_chat(key) for key in ids))
        self.assertEqual(ids[0], company_chat_id("alice", 1, "SSE.600519"))
        self.assertFalse(is_company_chat(None))
        self.assertFalse(is_company_chat("ordinary"))

    def test_chinese_pilot_matches_contents_and_owner_not_filename(self):
        reports = pilot_reports()
        first = reports["SSE.600519"]
        other = reports["SZSE.002594"]
        engine = create_engine("sqlite://")
        self.addCleanup(engine.dispose)
        source, _, _ = file_models(1, True)
        source.__table__.create(engine)
        index = SimpleNamespace(_resources={"Source": source})
        with Session(engine) as session:
            session.add_all([
                source(id="1", user="a", name="renamed.pdf", path=first["sha256"]),
                source(id="2", user="b", name="600519.pdf", path=first["sha256"]),
                source(id="3", user="a", name="600519.pdf", path=other["sha256"]),
            ])
            session.commit()
        self.assertEqual(pilot_files(engine, "a", index, first), ["1"])
        self.assertEqual(pilot_files(engine, "a", index, other), ["3"])
        self.assertEqual(pilot_files(engine, "b", index, other), [])
