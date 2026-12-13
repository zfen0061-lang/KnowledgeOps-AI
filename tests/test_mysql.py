"""Opt-in tests against a dedicated, empty MySQL 8 test schema."""

import hashlib
import os
import sqlite3
import unittest
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory


@unittest.skipUnless(
    os.getenv("KNOWLEDGEOPS_MYSQL_INTEGRATION") == "1", "requires an empty test schema"
)
class MySQLIntegrationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from alembic import command
        from alembic.config import Config
        from ktem.db.engine import engine
        from ktem.research.store import ResearchStore
        from sqlalchemy import inspect

        if engine.dialect.name != "mysql" or inspect(engine).get_table_names():
            raise RuntimeError("Select a dedicated, empty MySQL test schema.")
        command.upgrade(Config("alembic.ini"), "head")
        cls.engine = engine
        cls.store = ResearchStore(engine)

    def test_connection_version_schema_and_pool(self):
        from sqlalchemy import inspect, text

        with self.engine.connect() as conn:
            self.assertTrue(conn.scalar(text("select version()")).startswith("8."))
            self.assertEqual(
                conn.scalar(text("select @@character_set_connection")), "utf8mb4"
            )
            self.assertEqual(
                conn.scalar(text("select version_num from alembic_version")), "0002"
            )
        self.assertTrue(self.engine.pool._pre_ping)
        self.assertTrue(
            {"user", "conversation", "settings", "facts", "document_chunks"}
            <= set(inspect(self.engine).get_table_names())
        )

    def test_user_login_and_server_scoped_sqlmodel_records(self):
        from ktem.db.access import _actor, authenticate, identity
        from ktem.db.models import Conversation, Settings, User
        from sqlmodel import Session, select

        password = "Fixture-only-password"
        with Session(self.engine) as session:
            users = [
                User(
                    id=owner,
                    username=owner,
                    username_lower=owner,
                    password=hashlib.sha256(password.encode()).hexdigest(),
                )
                for owner in ("mysql-alice", "mysql-bob")
            ]
            for user in users:
                session.add(user)
                session.add(
                    Conversation(
                        id=user.id, user=user.id, data_source={"messages": ["中文"]}
                    )
                )
                session.add(Settings(id=user.id, user=user.id, setting={"top_k": 5}))
            session.commit()
        self.assertTrue(authenticate("MYSQL-ALICE", password))
        self.assertFalse(authenticate("mysql-alice", "wrong"))
        token = _actor.set(identity("mysql-alice"))
        try:
            with Session(self.engine) as session:
                rows = session.exec(select(Conversation)).all()
                self.assertEqual([row.user for row in rows], ["mysql-alice"])
                self.assertEqual(rows[0].data_source["messages"], ["中文"])
                self.assertIsNone(session.get(Settings, "mysql-bob"))
        finally:
            _actor.reset(token)

    def test_parent_expansion_requires_the_owner_and_is_excluded_from_lexical_scope(self):
        from types import SimpleNamespace
        from unittest.mock import patch

        from ktem.index.file.pipelines import DocumentRetrievalPipeline
        from ktem.index.file.schema import file_models
        from sqlmodel import Session

        from kotaemon.base import Document, RetrievedDocument
        from kotaemon.storages.docstores.mysql_fulltext import MySQLFullTextDocumentStore

        Source, Index, _ = file_models(401, private=True)
        Source.metadata.create_all(self.engine)
        store = MySQLFullTextDocumentStore(self.engine, "parent_test")
        parent = Document(
            text="Financial statements\nRevenue | 2025 | 27", id_="parent-b",
            metadata={"file_id": "filing-b", "header_lines": 1, "has_title": True},
        )
        child = RetrievedDocument(
            text="Revenue | 2025 | 27", id_="child-b", score=0.4,
            metadata={"file_id": "filing-b", "table_row": 1, "parent_id": "parent-b"},
        )
        store.add([parent, child])
        with Session(self.engine) as session:
            session.add(Source(id="filing-b", name="B.pdf", user="owner-b"))
            session.add(Index(source_id="filing-b", target_id="parent-b", relation_type="parent"))
            session.commit()
        with patch("ktem.index.file.pipelines.settings", SimpleNamespace(KH_FEATURE_USER_MANAGEMENT=True)):
            resources = SimpleNamespace(Index=Index, Source=Source, DS=store, user_id="owner-a")
            unrelated = DocumentRetrievalPipeline.expand_parent_context(resources, [child], ["filing-b"])
            resources.user_id = "owner-b"
            related = DocumentRetrievalPipeline.expand_parent_context(resources, [child], ["filing-b"])
        self.assertEqual(unrelated[0].text, child.text)
        self.assertIn("Financial statements", related[0].text)
        results = store.query("Revenue", doc_ids=["child-b"], include_score=True)
        self.assertEqual([doc.doc_id for doc in results], ["child-b"])
        self.assertGreater(results[0].metadata["lexical_score"], 0)

    def test_reopen_private_company_chats_with_concurrent_first_open(self):
        from ktem.db.models import Conversation
        from ktem.research.conversations import open_company_chat
        from sqlmodel import Session

        first = "SEC.8001"
        other = "SEC.8002"

        def open_first(_):
            return open_company_chat(self.engine, "chat-a", 7, first, "FIRST", ["doc-1"])

        with ThreadPoolExecutor(max_workers=4) as pool:
            sessions = list(pool.map(open_first, range(4)))
        self.assertEqual(len(set(sessions)), 1)
        with Session(self.engine) as db:
            chat = db.get(Conversation, sessions[0])
            self.assertFalse(chat.is_public)
            chat.data_source = {**chat.data_source, "messages": [["利润？", "样例"]]}
            db.add(chat)
            db.commit()
        second = open_company_chat(self.engine, "chat-a", 7, other, "OTHER", ["doc-2"])
        private = open_company_chat(self.engine, "chat-b", 7, first, "FIRST", ["doc-3"])
        other_index = open_company_chat(self.engine, "chat-a", 8, first, "FIRST", ["doc-4"])
        self.assertEqual(len({sessions[0], second, private, other_index}), 4)
        with Session(self.engine) as db:
            restored = db.get(Conversation, open_first(None))
            self.assertEqual(restored.data_source["messages"], [["利润？", "样例"]])
            self.assertNotIn("messages", db.get(Conversation, second).data_source)

    def test_watchlist_facts_reports_and_sync(self):
        from ktem.research.financials import Fact
        from ktem.research.sec import Company

        company = Company(10, "A", "中文公司")
        self.store.watch("research-a", company)
        self.store.watch("research-a", company)
        self.assertEqual(self.store.companies("research-a"), [company])
        self.assertEqual(self.store.companies("research-b"), [])
        self.store.unwatch("research-a", 10)
        self.assertFalse(self.store.companies("research-a"))
        fact = Fact(
            10,
            "Revenue",
            "Revenues",
            96221000000,
            "USD",
            2027,
            "Q2",
            "2026-04-27",
            "2026-07-26",
            "2026-08-26",
            "0000000010-26-000001",
            "10-Q",
            "CY2026Q2",
        )
        self.store.save_facts([fact, fact])
        self.assertEqual(self.store.facts(10), [fact])
        report = self.store.save_report("research-a", 10, "中文标题", "正文")
        self.assertEqual(self.store.report("research-a", report), "正文")
        self.assertFalse(self.store.report("research-b", report))
        self.store.record_sync("research-a", 10, 100)
        self.store.record_sync("research-a", 10, 120, "Timeout")
        self.store.record_sync("research-a", 10, 110)
        record = self.store.sync_status("research-a", 10)
        self.assertEqual((record["last_success"], record["retry_after"]), (100, 3720))

    def test_concurrent_accession_lease_and_stale_worker(self):
        from ktem.research.sec import Filing
        from ktem.research.schema import imports
        from sqlalchemy import update

        filing = Filing(
            11,
            "Concurrent Test",
            "10-Q",
            "2026-08-26",
            "2026-07-26",
            "0000000011-26-000001",
            "https://www.sec.gov/test",
        )
        with ThreadPoolExecutor(max_workers=6) as pool:
            claims = list(
                pool.map(
                    lambda _: self.store.reserve_import("job", 1, filing), range(12)
                )
            )
        leases = [claim for claim in claims if claim]
        self.assertEqual(len(leases), 1)
        with self.engine.begin() as conn:
            conn.execute(
                update(imports).where(imports.c.owner == "job").values(updated=0)
            )
        lease = self.store.reserve_import("job", 1, filing)
        self.assertTrue(lease)
        self.assertFalse(
            self.store.finish_import(
                "job", 1, filing.accession, file_id="stale", lease=leases[0]
            )
        )
        self.assertTrue(
            self.store.finish_import(
                "job", 1, filing.accession, file_id="new", lease=lease
            )
        )
        self.assertFalse(self.store.claim_import("job", 1, filing))
        self.assertEqual(self.store.imports("job", 1, 11)[0]["file_id"], "new")

    def test_transaction_rolls_back(self):
        from ktem.research.schema import watchlist

        with self.assertRaisesRegex(RuntimeError, "rollback"):
            with self.engine.begin() as conn:
                conn.execute(
                    watchlist.insert().values(
                        owner="rollback", cik=9, ticker="ROLL", name="Rollback"
                    )
                )
                raise RuntimeError("rollback")
        self.assertEqual(self.store.companies("rollback"), [])

    def test_active_import_lock_excludes_other_connections(self):
        def attempt():
            with self.store.import_lock("owner", 8, "file") as acquired:
                return acquired

        with self.store.import_lock("owner", 8, "file") as acquired:
            self.assertTrue(acquired)
            with ThreadPoolExecutor(max_workers=2) as pool:
                self.assertFalse(pool.submit(attempt).result())
        self.assertTrue(attempt())

    def test_fulltext_get_scope_ngram_hybrid_and_drop(self):
        from kotaemon.base import Document
        from kotaemon.indices.vectorindex import reciprocal_rank_fusion
        from kotaemon.storages.docstores.mysql_fulltext import (
            MySQLFullTextDocumentStore,
        )

        store = MySQLFullTextDocumentStore(self.engine, "fixture_one", "ngram")
        other = MySQLFullTextDocumentStore(self.engine, "fixture_two", "ngram")
        lexical = Document(
            id_="cash",
            text="Consolidated cash flows from operating activities.",
            metadata={"page": 5},
        )
        chinese = Document(id_="cjk", text="英伟达披露营业收入和现金流。")
        private = Document(id_="private", text="Confidential operating cash flows.")
        store.add([lexical, chinese])
        store.add(lexical)
        other.add(private)
        self.assertEqual(store.count(), 2)
        self.assertEqual(
            [doc.doc_id for doc in store.get(["cjk", "cash", "cash"])],
            ["cjk", "cash", "cash"],
        )
        retrieved = store.query("operating cash flows", 5, ["cash", "private"])
        self.assertEqual([doc.doc_id for doc in retrieved], ["cash"])
        self.assertEqual(retrieved[0].metadata["page"], 5)
        self.assertEqual(
            [doc.doc_id for doc in store.query("营业收入", 5, ["cjk"])], ["cjk"]
        )
        standard = MySQLFullTextDocumentStore(self.engine, "fixture_one", "standard")
        self.assertFalse(standard.query("营业收入", 5, ["cjk"]))
        self.assertEqual(
            reciprocal_rank_fusion([chinese, lexical], retrieved)[0].doc_id, "cash"
        )
        self.assertEqual(len(store.get_all()), 2)
        store.delete("cjk")
        self.assertEqual(store.count(), 1)
        store.drop()
        self.assertEqual(store.count(), 0)
        self.assertEqual(other.count(), 1)

    def test_migration_idempotency_and_file_unchanged(self):
        from scripts.migrate_sqlite_to_mysql import migrate

        with TemporaryDirectory() as directory:
            root = Path(directory)
            user_data = root / "user_data"
            user_data.mkdir()
            sql = user_data / "sql.db"
            legacy = user_data / "research.sqlite3"
            with closing(sqlite3.connect(sql)) as conn:
                conn.executescript("""
                    CREATE TABLE user (id TEXT PRIMARY KEY, username TEXT, username_lower TEXT,
                                       password TEXT, admin INTEGER);
                    INSERT INTO user VALUES ('legacy', 'legacy', 'legacy', 'legacy-digest', 0);
                """)
            with closing(sqlite3.connect(legacy)) as conn:
                conn.executescript("""
                    CREATE TABLE reports (id INTEGER PRIMARY KEY, owner TEXT, cik INTEGER,
                                          title TEXT, markdown TEXT, created TEXT);
                    INSERT INTO reports VALUES (90001, 'legacy', 76, 'title', 'body', '2025-01-02 01:02:03');
                """)
            contents = sql.read_bytes(), legacy.read_bytes()
            first = migrate(root, self.engine)
            self.assertEqual(first, {"user": 1, "reports": 1})
            self.assertEqual(migrate(root, self.engine), first)
            self.assertEqual(self.store.report("legacy", 90001), "body")
            self.assertEqual((sql.read_bytes(), legacy.read_bytes()), contents)

    def test_migration_maps_local_owner_to_an_existing_user(self):
        from ktem.db.models import User
        from scripts.migrate_sqlite_to_mysql import migrate
        from sqlmodel import Session

        with Session(self.engine) as session:
            session.add(
                User(
                    id="mapped-account",
                    username="Researcher",
                    username_lower="researcher",
                    password="fixture",
                )
            )
            session.commit()
        with TemporaryDirectory() as directory:
            root = Path(directory)
            user_data = root / "user_data"
            user_data.mkdir()
            with closing(sqlite3.connect(user_data / "sql.db")):
                pass
            with closing(sqlite3.connect(user_data / "research.sqlite3")) as conn:
                conn.executescript("""
                    CREATE TABLE reports (id INTEGER PRIMARY KEY, owner TEXT, cik INTEGER,
                                          title TEXT, markdown TEXT, created TEXT);
                    INSERT INTO reports VALUES (90002, 'default', 76, 'title', 'mapped report', '2025-01-02 01:02:03');
                """)
            report = migrate(root, self.engine, "Researcher")
            self.assertEqual(report, {"reports": 1})
            self.assertEqual(migrate(root, self.engine, "Researcher"), report)
            self.assertEqual(
                self.store.report("mapped-account", 90002), "mapped report"
            )
            self.assertFalse(self.store.report("default", 90002))
