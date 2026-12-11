"""MySQL InnoDB document storage and collection-scoped FULLTEXT retrieval."""

import json
import re

from sqlalchemy import JSON, Column, MetaData, String, Table, delete, func, select, text
from sqlalchemy.dialects.mysql import LONGTEXT, insert

from kotaemon.base import Document

from .base import BaseDocumentStore


fulltext_metadata = MetaData()
chunks = Table(
    "document_chunks",
    fulltext_metadata,
    Column("collection", String(90, collation="utf8mb4_bin"), primary_key=True),
    Column("doc_id", String(128, collation="utf8mb4_bin"), primary_key=True),
    Column("body", LONGTEXT, nullable=False),
    Column("cjk_body", LONGTEXT, nullable=False),
    Column("metadata", JSON, nullable=False),
    mysql_engine="InnoDB",
    mysql_charset="utf8mb4",
)
CJK = re.compile(r"[\u3040-\u30ff\u3400-\u9fff\uac00-\ud7af]")
ENGLISH_FILLER = frozenset(
    "a an and as at by did do does during for from give how in is it of on or the "
    "to was were what when which who with would s".split()
)
FINANCIAL_PHRASE = re.compile(
    r"\b(?:total net sales|net sales|total revenue|net income|operating income|"
    r"gross profit|gross margin|operating activities|research and development|"
    r"data cent(?:er|re)|full[- ]time employees|cash and cash equivalents|"
    r"total liabilities|total assets)\b",
    re.IGNORECASE,
)
POSSESSIVE = re.compile(r"\b([A-Za-z][A-Za-z0-9]+)['’]s\b", re.IGNORECASE)


def mysql_query_terms(query, profile):
    base = " ".join(re.findall(r"[^\W_]+", query))
    if CJK.search(query) or profile == "baseline":
        return base
    # Remove the requested display scale from query suffixes. In the source,
    # the scale is often printed above a table instead of beside each metric.
    focused = re.sub(r"\bin (?:millions?|billions?)(?: of (?:us )?dollars)?[\s?.!]*$", "", query, flags=re.I)
    terms = [term for term in re.findall(r"[^\W_]+", focused) if term.casefold() not in ENGLISH_FILLER]
    return " ".join(dict.fromkeys(terms)) or base


def prefer_metric_and_title(docs, query):
    phrases = {match.group().lower().replace("-", " ") for match in FINANCIAL_PHRASE.finditer(query)}
    names = {name.casefold() for name in POSSESSIVE.findall(query)} - {"company", "filing", "report", "management"}
    if not phrases and not names:
        return docs

    def score(item):
        rank, doc = item
        source = f"{doc.metadata.get('file_name', '')} {doc.metadata.get('sec_company', '')}".casefold()
        title_terms = set(re.findall(r"[a-z0-9]+", source))
        body = " ".join(doc.text.casefold().replace("-", " ").split())
        phrase_hit = any(phrase in body for phrase in phrases)
        return (1 + 0.30 * phrase_hit + 0.22 * bool(names & title_terms)) / (15 + rank)

    return [doc for _, doc in sorted(enumerate(docs, 1), key=score, reverse=True)]


class MySQLFullTextDocumentStore(BaseDocumentStore):
    def __init__(self, engine, collection_name: str, parser: str = "standard"):
        if engine.dialect.name != "mysql":
            raise ValueError("MySQLFullTextDocumentStore requires MySQL.")
        if not re.fullmatch(r"[A-Za-z0-9_-]{1,90}", collection_name):
            raise ValueError("Invalid collection name")
        if parser not in {"standard", "ngram"}:
            raise ValueError("MYSQL_FULLTEXT_PARSER must be standard or ngram.")
        self.engine = engine
        self.collection = collection_name
        self.parser = parser

    def _scope(self, stmt):
        return stmt.where(chunks.c.collection == self.collection)

    @staticmethod
    def _docs(rows):
        return [
            Document(
                id_=key,
                text=body,
                metadata=json.loads(data) if isinstance(data, str) else data,
            )
            for key, body, data, *_ in rows
        ]

    def add(self, docs, ids=None, **kwargs):
        docs = [docs] if isinstance(docs, Document) else docs
        ids = [ids] if isinstance(ids, str) else ids
        ids = ids if ids is not None else [doc.doc_id for doc in docs]
        rows = [
            dict(
                collection=self.collection,
                doc_id=key,
                body=doc.text,
                cjk_body=doc.text if CJK.search(doc.text) else "",
                metadata=doc.metadata,
            )
            for key, doc in zip(ids, docs, strict=True)
        ]
        if not rows:
            return
        stmt = insert(chunks)
        stmt = stmt.on_duplicate_key_update(
            body=stmt.inserted.body,
            cjk_body=stmt.inserted.cjk_body,
            metadata=stmt.inserted.metadata,
        )
        with self.engine.begin() as conn:
            conn.execute(stmt, rows)

    def get(self, ids):
        ids = [ids] if isinstance(ids, str) else list(ids)
        if not ids:
            return []
        found = {}
        with self.engine.connect() as conn:
            for offset in range(0, len(ids), 1000):
                stmt = self._scope(
                    select(chunks.c.doc_id, chunks.c.body, chunks.c.metadata)
                )
                rows = conn.execute(
                    stmt.where(chunks.c.doc_id.in_(ids[offset : offset + 1000]))
                )
                found.update((doc.doc_id, doc) for doc in self._docs(rows))
        return [found[key] for key in ids if key in found]

    def get_all(self):
        with self.engine.connect() as conn:
            return self._docs(
                conn.execute(
                    self._scope(
                        select(
                            chunks.c.doc_id, chunks.c.body, chunks.c.metadata
                        ).order_by(chunks.c.doc_id)
                    )
                )
            )

    def count(self):
        with self.engine.connect() as conn:
            return conn.scalar(self._scope(select(func.count()).select_from(chunks)))

    def query(self, query, top_k=10, doc_ids=None, *, profile="baseline", include_score=False):
        original = query
        query = mysql_query_terms(query, profile)
        if not query or doc_ids == [] or top_k <= 0:
            return []
        column = "cjk_body" if self.parser == "ngram" and CJK.search(query) else "body"
        score = f"MATCH(d.{column}) AGAINST (:query IN NATURAL LANGUAGE MODE)"
        scoped_join = (
            ""
            if doc_ids is None
            else """
            JOIN JSON_TABLE(:scope, '$[*]' COLUMNS (doc_id VARCHAR(128) PATH '$')) AS allowed
              ON d.doc_id = allowed.doc_id COLLATE utf8mb4_bin
        """
        )
        score_column = f", {score} AS lexical_score" if include_score else ""
        sql = text(f"""
            SELECT d.doc_id, d.body, d.metadata {score_column}
            FROM document_chunks AS d {scoped_join}
            WHERE d.collection = :collection AND {score} > 0
            ORDER BY {score} DESC, d.doc_id ASC
            LIMIT :limit
        """)
        use_prior = profile == "metric-title" and not CJK.search(original)
        params = dict(query=query, collection=self.collection, limit=int(top_k * (2 if use_prior else 1)))
        if doc_ids is not None:
            params["scope"] = json.dumps(list(dict.fromkeys(doc_ids)))
        with self.engine.connect() as conn:
            rows = conn.execute(sql, params).all()
            docs = self._docs(rows)
        if include_score:
            for row, doc in zip(rows, docs, strict=True):
                doc.metadata["lexical_score"] = float(row.lexical_score)
        return prefer_metric_and_title(docs, original)[:top_k] if use_prior else docs

    def delete(self, ids, **kwargs):
        ids = [ids] if isinstance(ids, str) else list(ids)
        with self.engine.begin() as conn:
            for offset in range(0, len(ids), 1000):
                conn.execute(
                    self._scope(delete(chunks)).where(
                        chunks.c.doc_id.in_(ids[offset : offset + 1000])
                    )
                )

    def drop(self):
        with self.engine.begin() as conn:
            conn.execute(self._scope(delete(chunks)))
