"""Bound same-file context while keeping each retrieved child citable."""

import json
import re
from itertools import groupby
from uuid import NAMESPACE_URL, uuid5

import tiktoken

from kotaemon.base import Document, RetrievedDocument


def text_parent_documents(chunks, file_id):
    """Store groups of up to three chunks from the same parsed section or page."""

    def source_id(chunk):
        source = chunk.source_node
        return source.node_id if source else None

    parents = []
    for source, group in groupby(chunks, key=source_id):
        if source is None:
            continue
        pieces = list(group)
        for offset in range(0, len(pieces) - 1, 3):
            members = pieces[offset : offset + 3]
            parent_id = str(uuid5(NAMESPACE_URL, f"{file_id}:text:{source}:{offset}"))
            spans, position = [], 0
            for member in members:
                spans.append((position, position + len(member.text)))
                position = spans[-1][1] + 2
                member.metadata.update(
                    {"parent_id": parent_id, "parent_position": len(spans) - 1}
                )
            parents.append(
                Document(
                    text="\n\n".join(member.text for member in members),
                    id_=parent_id,
                    metadata={
                        **members[0].metadata,
                        "file_id": file_id,
                        "chunk_type": "text_parent",
                        "member_spans": json.dumps(spans),
                    },
                )
            )
    return parents


def _neighbor_snippet(doc, parent, query):
    words = set(re.findall(r"[a-z]{4,}", query.casefold())) - {
        "what",
        "when",
        "where",
        "that",
        "were",
        "report",
        "filing",
        "from",
        "with",
        "which",
    }
    spans = json.loads(parent.metadata["member_spans"])
    member = doc.metadata["parent_position"]
    previous = parent.text[slice(*spans[member - 1])].split("\n")[-1] if member else ""
    following = (
        parent.text[slice(*spans[member + 1])].split("\n")[0]
        if member + 1 < len(spans)
        else ""
    )
    original = set(re.findall(r"[a-z]{4,}", doc.text.casefold()))
    return "\n".join(
        segment
        for segment in (previous, following)
        if segment
        and segment not in doc.text
        and len(words & set(re.findall(r"[a-z]{4,}", segment.casefold())) & original)
        >= 2
    )


def attach_parent_context(docs, parents, files, token_budget=320, query=""):
    encoder = tiktoken.get_encoding("cl100k_base")
    expanded = set()
    output = []
    for doc in docs:
        parent_id = doc.metadata.get("parent_id")
        parent = parents.get(parent_id)
        source_id = doc.metadata.get("file_id")
        if (
            parent is None
            or parent_id in expanded
            or not source_id
            or files.get(parent_id) != source_id
            or parent.metadata.get("file_id") != source_id
        ):
            output.append(doc)
            continue
        if parent.metadata.get("chunk_type") == "text_parent":
            snippet = _neighbor_snippet(doc, parent, query)
            heading = "Adjacent source context"
        else:
            rows = parent.text.splitlines()
            limit = parent.metadata.get("header_lines", 0)
            position = (
                doc.metadata.get("table_row", 1)
                - 1
                + parent.metadata.get("has_title", False)
            )
            snippet = "\n".join(rows[:limit] + rows[position : position + 1])
            heading = "Source table row"
        addition = f"\n\n{heading}\n{snippet}"
        cost = len(encoder.encode(addition, disallowed_special=()))
        if snippet and cost <= token_budget:
            data = doc.to_dict()
            data["text"] = data["content"] = doc.text + addition
            data["metadata"] = {**doc.metadata, "parent_context": True}
            doc = RetrievedDocument(**data)
            expanded.add(parent_id)
            token_budget -= cost
        output.append(doc)
    return output
