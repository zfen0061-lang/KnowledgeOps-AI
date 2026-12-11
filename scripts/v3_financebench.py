"""Validate the upstream FinanceBench fixture and its issuer-disjoint split."""

import hashlib
import json
from pathlib import Path


MANIFEST = Path(__file__).resolve().parents[1] / "demo/v3-financebench-freeze.json"


def read_suite(path, split):
    freeze = json.loads(MANIFEST.read_text(encoding="utf-8"))
    raw = path.read_bytes()
    digest = hashlib.sha1(f"blob {len(raw)}\0".encode() + raw).hexdigest()
    if digest != freeze["git_blob_sha"]:
        raise ValueError("The input must match the frozen upstream Git blob.")
    entries = [json.loads(line) for line in raw.splitlines() if line]
    lookup = {row["financebench_id"]: row for row in entries}
    ids = [key for part in freeze["splits"].values() for key in part]
    if len(ids) != len(lookup) or set(ids) != set(lookup):
        raise ValueError(
            "The manifest must assign each upstream question exactly once."
        )
    companies, documents = set(), set()
    for part in freeze["splits"].values():
        issuers = {lookup[key]["company"] for key in part}
        sources = {
            entry["doc_name"] for key in part for entry in lookup[key]["evidence"]
        }
        if companies & issuers:
            raise ValueError("An issuer occurs in more than one split.")
        if documents & sources:
            raise ValueError("An evidence document occurs in more than one split.")
        companies |= issuers
        documents |= sources
    return [lookup[key] for key in freeze["splits"][split]]


def evidence_pages(row):
    return {
        (entry["doc_name"].casefold(), entry["evidence_page_num"] + 1)
        for entry in row["evidence"]
        if isinstance(entry.get("evidence_page_num"), int)
        and entry["evidence_page_num"] >= 0
    }


def pdf_page_is_relevant(doc, expected):
    """Use the physical page index, even when a filing's printed labels differ."""
    return pdf_page(doc) in expected


def pdf_page(doc):
    name = Path(doc.metadata.get("file_name") or "").stem.casefold()
    return name, doc.metadata.get("physical_page")
