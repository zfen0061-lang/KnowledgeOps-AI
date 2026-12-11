"""Replay the previously inspected SEC questions to diagnose scoped retrieval."""

import argparse
import json
from pathlib import Path
from statistics import mean, median
from time import perf_counter

from evaluate import ROOT, relevant
from retrieval_acceptance import items


def rank_query(retriever, query, item, scoped, collection, evidence=False):
    trace = {}
    start = perf_counter()
    docs = retriever(query, filing_scope=scoped, candidate_trace=trace, financial_evidence=evidence)
    elapsed_ms = (perf_counter() - start) * 1000
    candidates = collection.get(trace.get("candidates", []))
    reranked_candidates = collection.get(trace.get("reranked", []))
    return {
        "ms": round(elapsed_ms, 2),
        "top5": [doc.doc_id for doc in docs[:5]],
        "hit": any(relevant(doc, item) for doc in docs[:5]) if item[3] else False,
        "candidate_count": len(candidates),
        "candidate_hit": any(relevant(doc, item) for doc in candidates) if item[3] else False,
        "reranked_candidate_hit": (
            any(relevant(doc, item) for doc in reranked_candidates) if item[3] else False
        ),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--evidence", choices=("tuning", "replay", "new-questions"))
    args = parser.parse_args()

    from ktem.main import App

    app = App()
    app.make()
    index = next(i for i in app.index_manager.indices if i.name == "Financial Research Demo")
    if index._docstore.count() != 3818:
        raise RuntimeError("Use the frozen Phase 2 replay corpus containing 3,818 chunks.")
    config = app.default_settings.flatten()
    prefix = f"index.options.{index.id}."
    pipelines = {}
    for label, mode, rerank in (("fulltext", "text", False), ("hybrid_rerank", "hybrid", True)):
        settings = {
            **config, prefix + "retrieval_mode": mode,
            prefix + "use_reranking": rerank, prefix + "num_retrieval": 5,
        }
        [pipelines[label]] = index.get_retriever_pipelines(settings, "default", ("all", None, "default"))
    previous = {
        row["id"]: row["retrieval_query"]
        for row in json.loads((ROOT / "docs/evaluation-mysql-results.json").read_text(encoding="utf-8"))["rows"]
    }
    variants = {
        f"{name}_{mode}": (pipeline, scope, False)
        for name, pipeline in pipelines.items()
        for mode, scope in (("baseline", False), ("filing_scope", True))
    }
    if args.evidence:
        pipeline = pipelines["hybrid_rerank"]
        variants = {
            "hybrid_rerank_filing_scope": (pipeline, True, False),
            "hybrid_rerank_financial_evidence": (pipeline, True, True),
        }
    split = "tuning" if args.evidence == "tuning" else "heldout"
    rows = []
    question_rows = (
        json.loads((ROOT / "demo/questions-evidence-check.json").read_text(encoding="utf-8"))
        if args.evidence == "new-questions" else items(split)
    )
    for position, item in enumerate(question_rows):
        qid, _, question, filename, *_ = item
        query = previous.get(qid, question)
        variants_order = list(variants)
        offset = position % len(variants_order)
        runs = {
            key: rank_query(variants[key][0], query, item, variants[key][1],
                            index._docstore, variants[key][2])
            for key in variants_order[offset:] + variants_order[:offset]
        }
        rows.append({"id": qid, "question": question, "answerable": bool(filename), "runs": runs})
        print(f"Replayed {qid}", flush=True)
    summary = {}
    for key in variants:
        positive = [row["runs"][key] for row in rows if row["answerable"]]
        summary[key] = {
            "recall_at_5": mean(r["hit"] for r in positive),
            "candidate_recall": mean(r["candidate_hit"] for r in positive),
            "reranked_candidate_recall": (
                mean(r["reranked_candidate_hit"] for r in positive)
                if "rerank" in key else None
            ),
            "median_ms": median(row["runs"][key]["ms"] for row in rows),
        }
    args.output.write_text(json.dumps({
        "split": {
            "tuning": "tuning", "new-questions": "new-questions-fixed-corpus",
        }.get(args.evidence, "previously-inspected-diagnostic-replay"),
        "summary": summary, "rows": rows,
    }, indent=2, ensure_ascii=False), encoding="utf-8")


if __name__ == "__main__":
    main()
