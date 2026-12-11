"""Measure Kotaemon retrieval and citation grounding on the SEC demo corpus."""

import argparse
import hashlib
import json
import re
from decimal import Decimal
from pathlib import Path
from statistics import mean, median
from time import perf_counter
from unittest.mock import patch


ROOT = Path(__file__).resolve().parents[1]
MODES = ("vector", "text", "hybrid", "hybrid+rerank")


def finish(generator):
    while True:
        try:
            next(generator)
        except StopIteration as result:
            return result.value


def has_value(text, expected):
    if re.fullmatch(r"[\d,]+(?:\.\d+)?", expected):
        from kotaemon.indices.qa.grounding import numbers

        return Decimal(expected.replace(",", "")) in numbers(text)
    return bool(re.search(rf"\b{re.escape(expected)}\b", text, re.I))


def relevant(doc, item):
    _, _, _, company, expected, terms = item
    text = " ".join(doc.text.casefold().split())
    return (
        doc.metadata.get("file_name", "").startswith(company)
        and all(has_value(text, value) for value in expected)
        and all(term in text for term in terms)
    )


def add_sec_fixtures(workflow, user_id, cache):
    from ktem.research import sec
    from ktem.research.financials import extract

    filings = [
        sec.Filing(**item)
        for item in json.loads(
            (ROOT / "demo/phase2-filings.json").read_text(encoding="utf-8")
        )
    ]
    for filing in filings:
        if cache:
            from types import SimpleNamespace

            document = cache / filing.url.rsplit("/", 1)[-1]
            with patch.object(
                sec,
                "request",
                return_value=SimpleNamespace(text=document.read_text(encoding="utf-8")),
            ):
                workflow.import_filing(user_id, filing)
        else:
            workflow.import_filing(user_id, filing)
    for cik in sorted({filing.cik for filing in filings}):
        if cache:
            filename = cache / "nvda-facts.json"
            workflow.store.save_facts(
                extract(cik, json.loads(filename.read_text(encoding="utf-8")))
            )
        else:
            workflow.refresh_metrics(cik)


def summarize(rows):
    positive = [row for row in rows if row["company"]]
    negative = [row for row in rows if not row["company"]]
    summary = {}
    for mode in rows[0]["retrieval"]:
        ranks = [row["retrieval"][mode]["rank"] for row in positive]
        summary[mode] = {
            "recall_at_5": mean(bool(rank) for rank in ranks),
            "mrr_at_5": mean(1 / rank if rank else 0 for rank in ranks),
            "median_latency_ms": median(
                row["retrieval"][mode]["latency_ms"] for row in rows
            ),
        }
    if not any("answer_path" in row for row in rows):
        return summary
    summary["answers"] = {
        "answerable_count": len(positive),
        "unanswerable_count": len(negative),
        "citation_coverage": mean(bool(row["citations"]) for row in positive),
        "relevant_citation_rate": mean(row["relevant_citation"] for row in positive),
        "expected_value_rate": mean(row["answer_matches"] for row in positive),
        "negative_refusal_rate": mean(row["refused"] for row in negative),
        "provider_errors": sum(row["provider_error"] for row in rows),
        "structured_answers": sum(row["answer_path"] == "sec_facts" for row in rows),
    }
    return summary


def describe(doc):
    return {
        "file": doc.metadata.get("file_name"),
        "page": doc.metadata.get("page_label"),
        "url": doc.metadata.get("source_url"),
        "chunk_id": doc.doc_id,
        "chunk_sha256": hashlib.sha256(doc.text.encode()).hexdigest(),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--index-only", action="store_true")
    parser.add_argument("--phase2", action="store_true")
    parser.add_argument("--retrieval-only", action="store_true")
    parser.add_argument("--answer-only", action="store_true", help="Measure only the question-answering retrieval path.")
    parser.add_argument("--financial-evidence", choices=("off", "on"))
    parser.add_argument("--query-cache", type=Path, help="Replay stored translated queries")
    parser.add_argument(
        "--sec-cache", type=Path, help="Public SEC HTML and nvda-facts.json directory"
    )
    parser.add_argument("--split", choices=("all", "tuning", "heldout"), default="all")
    args = parser.parse_args()
    cached = (
        {row["id"]: (row["question"], row["retrieval_query"]) for row in
         json.loads(args.query_cache.read_text(encoding="utf-8"))["rows"]}
        if args.query_cache else {}
    )

    from ktem.main import App
    from ktem.reasoning.simple import FullQAPipeline
    from ktem.llms.manager import llms
    from ktem.research.qa import find_company_fact
    from ktem.research.workflow import ResearchWorkflow
    from ktem.reasoning.language import search_query

    app = App()
    app.make()
    user_id = "default"
    index = next(
        i for i in app.index_manager.indices if i.name == "Financial Research Demo"
    )
    config = app.default_settings.flatten()
    source = ROOT / "demo" / "downloads"
    filings = sorted([*source.glob("*.pdf"), *source.glob("*.docx")])
    if len(filings) != 3:
        raise ValueError("Run scripts/download_demo.py before evaluating.")

    ingest = index.get_indexing_pipeline(config, user_id)
    for path in filings:
        if not ingest.route(path).get_id_if_exists(path):
            file_ids, errors, _ = finish(ingest.stream(path))
            if any(errors) or not all(file_ids):
                raise RuntimeError(f"Could not index {path.name}: {errors}")

    if args.phase2:
        add_sec_fixtures(ResearchWorkflow(app), user_id, args.sec_cache)

    prefix = f"index.options.{index.id}."
    result = {
        "model": llms.get_default_name(),
        "files": [f.name for f in filings],
        "sec_filing_manifest": "demo/phase2-filings.json" if args.phase2 else None,
        "rows": [],
    }
    if args.index_only:
        args.output.write_text(json.dumps(result, indent=2), encoding="utf-8")
        return

    retrievers = {}
    for mode in (("hybrid+rerank",) if args.answer_only else MODES):
        settings = {
            **config,
            prefix + "retrieval_mode": mode.split("+")[0],
            prefix + "num_retrieval": 5,
            prefix + "use_reranking": mode == "hybrid+rerank",
        }
        [retrievers[mode]] = index.get_retriever_pipelines(
            settings, user_id, ("all", None, user_id)
        )

    qa = FullQAPipeline.get_pipeline(config, {}, [retrievers["hybrid+rerank"]])
    tuning = [
        [item_id, "phase1", question, company, [expected] if expected else [], []]
        for item_id, question, company, expected in json.loads(
            (ROOT / "demo/questions.json").read_text(encoding="utf-8")
        )
    ]
    heldout = (
        json.loads((ROOT / "demo/questions-heldout.json").read_text(encoding="utf-8"))
        if args.phase2
        else []
    )
    questions = [("tuning", item) for item in tuning] + [
        ("heldout", item) for item in heldout
    ]
    for split, item in questions:
        if args.split not in ("all", split):
            continue
        item_id, category, question, company, expected, _ = item
        row = {
            "id": item_id,
            "split": split,
            "category": category,
            "question": question,
            "company": company,
            "expected": expected,
        }
        if item_id in cached:
            original, query = cached[item_id]
            if original != question:
                raise ValueError(f"Cached query question mismatch: {item_id}")
        else:
            query = search_query(question, qa.answering_pipeline.llm)
        row["retrieval_query"] = query
        row["retrieval"] = {}
        for mode, retrieval in retrievers.items():
            start = perf_counter()
            options = (
                {"financial_evidence": args.financial_evidence == "on"}
                if args.financial_evidence is not None else {}
            )
            docs = retrieval(query, **options)[:5]
            elapsed = (perf_counter() - start) * 1000
            rank = next(
                (i for i, doc in enumerate(docs, 1) if company and relevant(doc, item)),
                None,
            )
            row["retrieval"][mode] = {
                "rank": rank,
                "latency_ms": round(elapsed, 2),
                "chunks": [describe(doc) for doc in docs],
            }

        if args.retrieval_only:
            result["rows"].append(row)
            print(f"Evaluated retrieval {item_id}", flush=True)
            continue
        structured = find_company_fact(question, docs)
        if structured:
            text, urls = structured
            row["answer"] = text
            row["answer_path"] = "sec_facts"
            cited_docs = [doc for doc in docs if doc.metadata.get("source_url") in urls]
            row["provider_error"] = False
        else:
            evidence_mode, evidence, images = qa.evidence_pipeline(docs).content
            answer = finish(
                qa.answering_pipeline.stream(
                    question,
                    evidence,
                    evidence_mode,
                    images,
                    documents=docs,
                )
            )
            row["answer"] = answer.text
            row["answer_path"] = "rag"
            row["provider_error"] = bool(answer.metadata.get("provider_error"))
            used = qa.answering_pipeline.match_evidence_with_context(answer, docs)
            cited_docs = [doc for doc in docs if doc.doc_id in used]
        row["answer_matches"] = bool(
            expected and all(has_value(row["answer"], value) for value in expected)
        )
        row["refused"] = bool(
            re.search(
                r"couldn.t verify|cannot verify|don.t know|not (?:provided|available|disclosed|mentioned)|无法确认",
                row["answer"],
                re.I,
            )
        )
        row["citations"] = [describe(doc) for doc in cited_docs]
        row["relevant_citation"] = bool(
            company and any(relevant(doc, item) for doc in cited_docs)
        )
        result["rows"].append(row)
        print(f"Evaluated {item_id}: {row['answer'][:150]}", flush=True)
        args.output.write_text(
            json.dumps(result, indent=2, ensure_ascii=False), encoding="utf-8"
        )

    result["summary"] = {
        split: summarize([row for row in result["rows"] if row["split"] == split])
        for split in {row["split"] for row in result["rows"]}
    }
    args.output.write_text(
        json.dumps(result, indent=2, ensure_ascii=False), encoding="utf-8"
    )


if __name__ == "__main__":
    main()
