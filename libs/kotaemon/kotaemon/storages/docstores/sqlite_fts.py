import json
import re
import sqlite3
from contextlib import contextmanager
from pathlib import Path

from kotaemon.base import Document

from .base import BaseDocumentStore


class SQLiteFTSDocumentStore(BaseDocumentStore):
    """Local document storage with SQLite's FTS5 BM25 ranking."""

    def __init__(self, path: str, collection_name: str):
        if not re.fullmatch(r"[A-Za-z0-9_-]+", collection_name):
            raise ValueError("Invalid collection name")
        Path(path).mkdir(parents=True, exist_ok=True)
        self.path = Path(path) / f"{collection_name}.sqlite3"
        with self._connect() as db:
            db.execute(
                "CREATE VIRTUAL TABLE IF NOT EXISTS chunks USING fts5("
                "id UNINDEXED, text, metadata UNINDEXED, tokenize='porter unicode61')"
            )

    @contextmanager
    def _connect(self):
        db = sqlite3.connect(self.path, timeout=30)
        try:
            with db:
                yield db
        finally:
            db.close()

    @staticmethod
    def _docs(rows):
        return [
            Document(id_=key, text=text, metadata=json.loads(meta))
            for key, text, meta in rows
        ]

    def add(self, docs, ids=None, **kwargs):
        docs = [docs] if isinstance(docs, Document) else docs
        ids = [ids] if isinstance(ids, str) else ids
        ids = ids if ids is not None else [doc.doc_id for doc in docs]
        rows = [
            (key, doc.text, json.dumps(doc.metadata))
            for key, doc in zip(ids, docs, strict=True)
        ]
        with self._connect() as db:
            db.execute(
                "DELETE FROM chunks WHERE id IN (SELECT value FROM json_each(?))",
                (json.dumps(ids),),
            )
            db.executemany("INSERT INTO chunks VALUES (?, ?, ?)", rows)

    def get(self, ids):
        ids = [ids] if isinstance(ids, str) else ids
        with self._connect() as db:
            return self._docs(
                db.execute(
                    "SELECT chunks.id, chunks.text, chunks.metadata FROM json_each(?) AS requested "
                    "JOIN chunks ON chunks.id = requested.value ORDER BY requested.key",
                    (json.dumps(ids),),
                )
            )

    def get_all(self):
        with self._connect() as db:
            return self._docs(db.execute("SELECT id, text, metadata FROM chunks"))

    def count(self):
        with self._connect() as db:
            return db.execute("SELECT count(*) FROM chunks").fetchone()[0]

    def query(self, query, top_k=10, doc_ids=None):
        terms = re.findall(r"[^\W_]+", query)
        if not terms or doc_ids == []:
            return []
        match = " OR ".join(f'"{term}"' for term in dict.fromkeys(terms))
        statement = "SELECT id, text, metadata FROM chunks WHERE chunks MATCH ?"
        params = [match]
        if doc_ids is not None:
            statement += " AND id IN (SELECT value FROM json_each(?))"
            params.append(json.dumps(doc_ids))
        with self._connect() as db:
            return self._docs(
                db.execute(
                    statement + " ORDER BY bm25(chunks), rowid LIMIT ?",
                    (*params, top_k),
                )
            )

    def delete(self, ids, **kwargs):
        ids = [ids] if isinstance(ids, str) else ids
        with self._connect() as db:
            db.execute(
                "DELETE FROM chunks WHERE id IN (SELECT value FROM json_each(?))",
                (json.dumps(ids),),
            )

    def drop(self):
        with self._connect() as db:
            db.execute("DROP TABLE IF EXISTS chunks")
