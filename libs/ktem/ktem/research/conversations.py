"""One private research conversation per user, issuer and file collection."""

import json
from pathlib import Path
from uuid import NAMESPACE_URL, uuid5

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlmodel import Session


def is_company_chat(conversation_id):
    return (conversation_id or "").startswith("issuer-")


def company_chat_id(owner, index_id, issuer):
    key = uuid5(NAMESPACE_URL, f"knowledgeops/{index_id}/{issuer}/{owner}")
    return f"issuer-{issuer}-{key.hex}"


def pilot_reports():
    manifest = Path(__file__).resolve().parents[4] / "demo" / "a-share-filings.json"
    if not manifest.is_file():
        return {}
    return {
        f"{row['exchange']}.{row['stock_code']}": row
        for row in json.loads(manifest.read_text(encoding="utf-8"))
    }


def pilot_files(engine, owner, index, report):
    # Kotaemon stores the actual file SHA-256 as Source.path. A name alone
    # does not establish that the document is one of the pinned filings.
    source = index._resources["Source"]
    with Session(engine) as session:
        return list(session.execute(
            select(source.id).where(
                source.user == owner, source.path == report["sha256"]
            ).order_by(source.id)
        ).scalars())


def open_company_chat(engine, owner, index_id, issuer, label, file_ids):
    from ktem.db.models import Conversation

    conversation_id = company_chat_id(owner, index_id, issuer)
    with Session(engine) as session:
        record = session.get(Conversation, conversation_id)
        if record is None:
            record = Conversation(
                id=conversation_id,
                name=f"{label} · 财报问答",
                user=owner,
                data_source={"selected": {str(index_id): ["select", file_ids, owner]}},
            )
            session.add(record)
            try:
                session.commit()
            except IntegrityError:
                # Simultaneous first opens share a single primary key.
                session.rollback()
                record = session.get(Conversation, conversation_id)
                if record is None:
                    raise
        if record.user != owner:
            raise PermissionError("无法打开其他用户的公司对话。")
    return conversation_id
