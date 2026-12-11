"""Compare retrieval on a fixed disposable KnowledgeOps benchmark collection."""

import argparse
import json
from dataclasses import asdict
from math import ceil, log2
from pathlib import Path
from statistics import mean, median
from time import perf_counter

from evaluate import ROOT, describe, finish, relevant
from v3_financebench import evidence_pages, pdf_page, pdf_page_is_relevant, read_suite


TRIALS = (
    ("dense", "vector", False, False, 40),
    ("fulltext", "text", False, False, 40),
    ("hybrid", "hybrid", False, False, 40),
    ("hybrid-rerank-20", "hybrid", True, False, 20),
    ("hybrid-rerank", "hybrid", True, False, 40),
    ("hybrid-parent-rerank", "hybrid", True, True, 40),
)


def summarize(runs):
    positive = [row for row in runs if row["answerable"]]
    ranks = [row["rank"] for row in positive]
    elapsed = sorted(row["timings_ms"]["total_ms"] for row in runs)
    reranking_times = [
        row["timings_ms"]["reranker_ms"]
        for row in runs
        if "reranker_ms" in row["timings_ms"]
    ]
    return {
        "answerable": len(positive),
        "hit_at_5": mean(bool(rank and rank <= 5) for rank in ranks),
        "hit_at_10": mean(bool(rank) for rank in ranks),
        "mrr_at_5": mean(1 / rank if rank and rank <= 5 else 0 for rank in ranks),
        "ndcg_at_5_one_required_hit": mean(
            1 / log2(rank + 1) if rank and rank <= 5 else 0 for rank in ranks
        ),
        "candidate_hit_rate": mean(row["candidate_hit"] for row in positive),
        "shortlist_hit_rate": mean(row["shortlist_hit"] for row in positive),
        "retrieval_p50_ms": median(elapsed),
        "retrieval_p95_ms": elapsed[ceil(len(elapsed) * 0.95) - 1],
        "reranker_p50_ms": median(reranking_times) if reranking_times else None,
        **{
            field: mean(row[field] for row in positive)
            for field in ("page_recall_at_5", "page_recall_at_10", "page_ndcg_at_5")
            if field in positive[0]
        },
    }


def append_table_rows(index, config, sources):
    """Add experimental rows to the migrated copy, retaining legacy search text."""
    from sqlalchemy import select
    from sqlmodel import Session

    from ktem.db.models import engine
    from ktem.index.file.filing_tables import extract_filing_tables

    Source, Index = (index._resources[key] for key in ("Source", "Index"))
    with Session(engine) as session:
        if session.execute(
            select(Index.id).where(Index.relation_type == "parent").limit(1)
        ).first():
            raise RuntimeError(
                "Use a fresh benchmark copy before appending table rows."
            )
        records = session.execute(
            select(Source.id, Source.name).where(Source.user == "default")
        ).all()
        samples = {}
        for source_id, name in records:
            samples[name] = (
                source_id,
                session.scalars(
                    select(Index.target_id)
                    .where(
                        Index.source_id == source_id,
                        Index.relation_type == "document",
                    )
                    .limit(1)
                ).one(),
            )
    pipeline = index.get_indexing_pipeline(config, "default")
    measured = {}
    for name, (source_id, document_id) in samples.items():
        path = sources / name
        original = index._docstore.get([document_id])[0]
        meta = {
            key: value
            for key, value in original.metadata.items()
            if key in {"file_id", "file_name", "source_url", "collection_name"}
            or key.startswith("sec_")
        }
        start = perf_counter()
        parents, children = extract_filing_tables(path, meta)
        parse_ms = round((perf_counter() - start) * 1000, 2)
        if children:
            route = pipeline.route(path)
            route.handle_chunks_docstore(parents, source_id, relation_type="parent")
            route.handle_chunks_docstore(children, source_id)
            for start in range(0, len(children), 100):
                route.handle_chunks_vectorstore(
                    children[start : start + 100], source_id
                )
        measured[name] = {
            "parents": len(parents),
            "children": len(children),
            "parse_ms": parse_ms,
        }
        print(name, measured[name], flush=True)
    return measured


def separate_embedding_index(index, model, directory):
    from kotaemon.embeddings import FastEmbedEmbeddings
    from kotaemon.indices.vectorindex import VectorIndexing
    from kotaemon.storages.vectorstores.chroma import ChromaVectorStore

    if directory.exists() and any(directory.iterdir()):
        raise ValueError(
            "Use an empty isolated directory for an alternative embedding model."
        )
    started = perf_counter()
    embeddings = FastEmbedEmbeddings(model_name=model, threads=4)
    probe = embeddings("financial report embedding compatibility")[0]
    vector_store = ChromaVectorStore(
        path=str(directory), collection_name="v3-alternative"
    )
    writer = VectorIndexing(embedding=embeddings, vector_store=vector_store)
    docs = [
        doc
        for doc in index._docstore.get_all()
        if doc.metadata.get("chunk_type") != "table_parent"
    ]
    for offset in range(0, len(docs), 100):
        writer.add_to_vectorstore(docs[offset : offset + 100])
    return (
        embeddings,
        vector_store,
        {
            "model": model,
            "dimensions": len(probe.embedding),
            "chunks": len(docs),
            "index_build_ms": round((perf_counter() - started) * 1000, 2),
        },
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument(
        "--questions", type=Path, default=ROOT / "demo/questions-heldout.json"
    )
    parser.add_argument(
        "--source-directory",
        type=Path,
        help="Append table rows to a disposable copy only.",
    )
    parser.add_argument("--trials", nargs="+", choices=[trial[0] for trial in TRIALS])
    parser.add_argument("--expand-queries", action="store_true")
    parser.add_argument(
        "--financebench", type=Path, help="Original pinned FinanceBench JSONL."
    )
    parser.add_argument("--split", choices=("tuning", "validation", "final-held-out"))
    parser.add_argument(
        "--financebench-pilot",
        action="store_true",
        help="Run the frozen five-issuer pilot.",
    )
    parser.add_argument(
        "--import-pdfs",
        type=Path,
        help="Import the required PDFs into an empty benchmark collection.",
    )
    parser.add_argument(
        "--reranker-model", help="Use an alternative FastEmbed model for this run."
    )
    parser.add_argument("--reranker-cuda", action="store_true")
    parser.add_argument("--embedding-model")
    parser.add_argument("--embedding-index-dir", type=Path)
    args = parser.parse_args()
    if bool(args.embedding_model) != bool(args.embedding_index_dir):
        parser.error("Supply both --embedding-model and --embedding-index-dir.")

    from ktem.main import App
    from ktem.research.query import expand_research_query, parse_research_query

    previous = {
        row["id"]: row
        for row in json.loads(
            (ROOT / "docs/evaluation-mysql-results.json").read_text(encoding="utf-8")
        )["rows"]
    }
    external = {}
    if args.financebench:
        if not args.split:
            parser.error(
                "External evaluation requires --split and a separately indexed corpus."
            )
        external = {
            row["financebench_id"]: row
            for row in read_suite(args.financebench, args.split)
        }
        if args.financebench_pilot:
            pilot = json.loads(
                (ROOT / "demo/v3-financebench-pilot.json").read_text(encoding="utf-8")
            )
            ids = {key for filing in pilot["filings"] for key in filing["ids"]}
            if args.split != "final-held-out" or not ids <= external.keys():
                parser.error("The pilot uses only the frozen final-held-out partition.")
            external = {key: row for key, row in external.items() if key in ids}
        questions = [
            [key, row["question_type"], row["question"], row["doc_name"], [], []]
            for key, row in external.items()
        ]
    else:
        questions = json.loads(args.questions.read_text(encoding="utf-8"))
    app = App()
    app.make()
    index = next(
        i for i in app.index_manager.indices if i.name == "Financial Research Demo"
    )
    config = app.default_settings.flatten()
    prefix = f"index.options.{index.id}."
    before = index._docstore.count()
    if args.import_pdfs:
        import fitz

        if not external or before:
            parser.error(
                "PDF import requires an external benchmark and an empty collection."
            )
        names = {
            entry["doc_name"] for row in external.values() for entry in row["evidence"]
        }
        paths = [
            args.import_pdfs / (Path(name).stem + ".pdf") for name in sorted(names)
        ]
        if not all(path.is_file() for path in paths):
            raise FileNotFoundError("Required external benchmark PDF is missing.")
        for path in paths:
            with fitz.open(path) as pdf:
                if pdf.is_repaired or not pdf.page_count:
                    raise ValueError(f"PDF is incomplete or invalid: {path.name}")
        ingest = index.get_indexing_pipeline(config, "default")
        ids, errors, _ = finish(ingest.stream(paths))
        if len(ids) != len(paths) or any(errors) or not all(ids):
            raise RuntimeError(f"External corpus import failed: {errors}")
        before = index._docstore.count()
    if external:
        available = {pdf_page(doc) for doc in index._docstore.get_all()}
        missing = {
            page for row in external.values() for page in evidence_pages(row)
        } - available
        if missing or any(not evidence_pages(row) for row in external.values()):
            raise RuntimeError(
                f"The external corpus is missing {len(missing)} annotated page(s) or page labels."
            )
    if args.source_directory and not external and before != 3818:
        parser.error(
            "Appending table rows requires a migrated copy with the 3,818 original chunks."
        )
    indexed = (
        append_table_rows(index, config, args.source_directory)
        if args.source_directory
        else {}
    )
    alternate = (
        separate_embedding_index(index, args.embedding_model, args.embedding_index_dir)
        if args.embedding_model
        else None
    )
    selected = [trial for trial in TRIALS if not args.trials or trial[0] in args.trials]
    rows = {trial[0]: [] for trial in selected}
    for label, mode, rerank, expand, rerank_k in selected:
        settings = {
            **config,
            prefix + "retrieval_mode": mode,
            prefix + "num_retrieval": 10,
            prefix + "use_reranking": rerank,
        }
        [retrieve] = index.get_retriever_pipelines(
            settings, "default", ("all", None, "default")
        )
        if alternate:
            retrieve.embedding, retrieve.VS = alternate[:2]
        if rerank and (args.reranker_model or args.reranker_cuda):
            from kotaemon.rerankings.fastembed import FastEmbedReranking

            options = {"model_name": args.reranker_model} if args.reranker_model else {}
            retrieve.rerankers = [
                FastEmbedReranking(cuda=args.reranker_cuda, **options)
            ]
        for item in questions:
            key, _, original, source, *_ = item
            expected_pages = evidence_pages(external[key]) if external else None

            def matches(doc):
                return (
                    pdf_page_is_relevant(doc, expected_pages)
                    if external
                    else relevant(doc, item)
                )

            cached = previous.get(key)
            if cached and cached["question"] != original:
                raise ValueError(f"Cached query does not match {key}")
            query = cached["retrieval_query"] if cached else original
            parsed = parse_research_query(original)
            if args.expand_queries:
                query = expand_research_query(parsed, query)
            trace, timings = {}, {}
            start = perf_counter()
            docs = retrieve(
                query,
                dense_k=50,
                lexical_k=50,
                rerank_k=rerank_k,
                candidate_trace=trace,
                timings=timings,
                expand_parents=expand,
            )
            timings["total_ms"] = round((perf_counter() - start) * 1000, 2)
            rank = next(
                (i for i, doc in enumerate(docs[:10], 1) if source and matches(doc)),
                None,
            )
            checks = {}
            if expected_pages:
                retrieved = [pdf_page(doc) for doc in docs[:10]]
                for k in (5, 10):
                    checks[f"page_recall_at_{k}"] = len(
                        expected_pages & set(retrieved[:k])
                    ) / len(expected_pages)
                seen, dcg = set(), 0.0
                for position, page in enumerate(retrieved[:5], 1):
                    if page in expected_pages and page not in seen:
                        dcg += 1 / log2(position + 1)
                        seen.add(page)
                ideal = sum(
                    1 / log2(position + 1)
                    for position in range(1, min(5, len(expected_pages)) + 1)
                )
                checks["page_ndcg_at_5"] = dcg / ideal
            for stage, field in (
                ("candidates", "candidate_hit"),
                ("reranked", "shortlist_hit"),
            ):
                ids = trace.get(stage, trace.get("candidates", []))
                checks[field] = bool(
                    source and any(matches(doc) for doc in index._docstore.get(ids))
                )
            rows[label].append(
                {
                    "id": key,
                    "original": original,
                    "query": query,
                    "parsed": asdict(parsed),
                    "answerable": bool(source),
                    "rank": rank,
                    "documents": [describe(doc) for doc in docs[:10]],
                    "trace": trace,
                    "timings_ms": timings,
                    **checks,
                }
            )
            print(f"{label} {key}", flush=True)
        report = {
            "questions": args.financebench.name if external else args.questions.name,
            "split": ("final-held-out-pilot" if args.financebench_pilot else args.split)
            if external
            else "historical-replay",
            "original_chunks": before,
            "table_index": indexed,
            "reranker_model_override": args.reranker_model,
            "reranker_cuda": args.reranker_cuda,
            "embedding_override": alternate[2] if alternate else None,
            "summary": {name: summarize(runs) for name, runs in rows.items() if runs},
            "rows": rows,
        }
        args.output.write_text(
            json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8"
        )


if __name__ == "__main__":
    main()
