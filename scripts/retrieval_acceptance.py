"""Profile the existing MySQL benchmark without ingesting files or calling an LLM."""

import argparse
import json
from dataclasses import dataclass
from pathlib import Path
from statistics import mean, median
from time import perf_counter

from evaluate import ROOT, describe, relevant


@dataclass(frozen=True)
class Trial:
    name: str
    mode: str
    rerank: bool = False
    lexical: str = "baseline"
    lexical_weight: float = 0.65


BASELINES = (
    Trial("dense", "vector"),
    Trial("fulltext", "text"),
    Trial("hybrid-0.65", "hybrid"),
    Trial("dense-rerank", "vector", True),
    Trial("hybrid-rerank-0.65", "hybrid", True),
)
TUNING = (
    Trial("fulltext-focused", "text", lexical="focused"),
    Trial("fulltext-metric-title", "text", lexical="metric-title"),
    Trial("hybrid-0.35", "hybrid", lexical_weight=0.35),
    Trial("hybrid-1.0", "hybrid", lexical_weight=1.0),
    Trial("hybrid-focused", "hybrid", lexical="focused"),
    Trial("hybrid-metric-title", "hybrid", lexical="metric-title"),
    Trial("hybrid-focused-rerank", "hybrid", True, lexical="focused"),
    Trial("hybrid-metric-title-rerank", "hybrid", True, lexical="metric-title"),
    Trial("hybrid-rerank-0.35", "hybrid", True, lexical_weight=0.35),
)


def items(split):
    if split == "tuning":
        return [
            [key, "phase1", question, company, [expected] if expected else [], []]
            for key, question, company, expected in json.loads(
                (ROOT / "demo/questions.json").read_text(encoding="utf-8")
            )
        ]
    return json.loads((ROOT / "demo/questions-heldout.json").read_text(encoding="utf-8"))


def summary(rows, labels):
    result = {}
    for label in labels:
        all_trials = [row["runs"][label] for row in rows]
        ranks = [row["runs"][label]["rank"] for row in rows if row["answerable"]]
        fields = {field for trial in all_trials for field in trial["timings_ms"]}
        result[label] = {
            "hits": sum(map(bool, ranks)),
            "recall_at_5": mean(bool(rank) for rank in ranks),
            "mrr_at_5": mean(1 / rank if rank else 0 for rank in ranks),
            "median_ms": {
                field: round(median(trial["timings_ms"][field] for trial in all_trials if field in trial["timings_ms"]), 3)
                for field in sorted(fields)
            },
        }
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--split", choices=("tuning", "heldout"), required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--freeze", type=Path, help="Frozen parameter selection for the held-out replay")
    args = parser.parse_args()
    if args.split == "heldout" and args.freeze is None:
        parser.error("The held-out run requires a frozen parameter selection.")

    baseline = json.loads((ROOT / "docs/evaluation-mysql-results.json").read_text(encoding="utf-8"))
    previous = {row["id"]: row for row in baseline["rows"]}
    trials = BASELINES + TUNING if args.split == "tuning" else BASELINES + tuple(
        trial for trial in TUNING if trial.name in json.loads(args.freeze.read_text(encoding="utf-8"))["compare"]
    )

    from ktem.main import App
    from ktem.db.engine import engine
    from sqlalchemy import select, text

    app = App()
    app.make()
    index = next(i for i in app.index_manager.indices if i.name == "Financial Research Demo")
    if not index._docstore.count():
        raise RuntimeError("Load the fixed benchmark corpus before evaluating.")
    config = app.default_settings.flatten()
    prefix = f"index.options.{index.id}."
    retrievers = {}
    for trial in trials:
        key = trial.mode, trial.rerank
        if key not in retrievers:
            settings = {**config, prefix + "num_retrieval": 5, prefix + "retrieval_mode": trial.mode,
                        prefix + "use_reranking": trial.rerank}
            [retrievers[key]] = index.get_retriever_pipelines(settings, "default", ("all", None, "default"))

    with engine.connect() as conn:
        version = conn.scalar(text("SELECT VERSION()"))
        parameters = conn.execute(text(
            "SELECT @@innodb_ft_min_token_size, @@ngram_token_size"
        )).one()
        plan = conn.execute(text("""
            EXPLAIN SELECT doc_id FROM document_chunks
            WHERE collection=:collection AND MATCH(body) AGAINST(:query IN NATURAL LANGUAGE MODE)
            ORDER BY MATCH(body) AGAINST(:query IN NATURAL LANGUAGE MODE) DESC LIMIT 50
        """), {"collection": f"index_{index.id}", "query": "net income"}).mappings()
        explain = [dict(row) for row in plan]
        relation = index._resources["Index"]
        scope = conn.scalars(select(relation.target_id).where(relation.relation_type == "document")).all()
        scoped_plan = [dict(row) for row in conn.execute(text("""
            EXPLAIN SELECT d.doc_id FROM document_chunks AS d
            JOIN JSON_TABLE(:scope, '$[*]' COLUMNS (doc_id VARCHAR(128) PATH '$')) AS allowed
              ON d.doc_id = allowed.doc_id COLLATE utf8mb4_bin
            WHERE d.collection=:collection AND MATCH(d.body) AGAINST(:query IN NATURAL LANGUAGE MODE) > 0
            ORDER BY MATCH(d.body) AGAINST(:query IN NATURAL LANGUAGE MODE) DESC LIMIT 50
        """), {"collection": f"index_{index.id}", "query": "net income", "scope": json.dumps(scope)}).mappings()]
    checkout = []
    for _ in range(20):
        start = perf_counter()
        with engine.connect():
            checkout.append((perf_counter() - start) * 1000)

    question_rows = items(args.split)
    warm = previous[question_rows[0][0]]["retrieval_query"]
    for retriever in retrievers.values():
        retriever(warm)

    rows = []
    for position, item in enumerate(question_rows):
        key, _, question, company, _, _ = item
        original = previous[key]
        if original["question"] != question:
            raise ValueError(f"Cached query input mismatch for {key}")
        query = original["retrieval_query"]
        row = {"id": key, "answerable": bool(company), "query": query, "runs": {}}
        # Rotate variant order so one configuration does not always benefit from warmed data.
        offset = position % len(trials)
        for trial in trials[offset:] + trials[:offset]:
            timings = {}
            start = perf_counter()
            docs = retrievers[trial.mode, trial.rerank](
                query, timings=timings, lexical_weight=trial.lexical_weight,
                lexical_options={"profile": trial.lexical},
            )[:5]
            timings["end_to_end_ms"] = (perf_counter() - start) * 1000
            row["runs"][trial.name] = {
                "rank": next((rank for rank, doc in enumerate(docs, 1) if company and relevant(doc, item)), None),
                "timings_ms": {field: round(value, 3) for field, value in timings.items()},
                "chunks": [describe(doc) for doc in docs],
            }
        rows.append(row)
        print(f"Profiled {args.split} {key}", flush=True)

    result = {
        "split": args.split, "mysql": version, "fulltext_min_token_size": parameters[0],
        "ngram_token_size": parameters[1], "fulltext_explain_unscoped": explain,
        "fulltext_explain_scoped": scoped_plan,
        "scope_doc_ids": len(scope),
        "warm_checkout_median_ms": round(median(checkout), 3),
        "trials": [trial.__dict__ for trial in trials],
        "summary": summary(rows, [trial.name for trial in trials]),
        "rows": rows,
    }
    args.output.write_text(json.dumps(result, indent=2, ensure_ascii=False, default=str), encoding="utf-8")


if __name__ == "__main__":
    main()
