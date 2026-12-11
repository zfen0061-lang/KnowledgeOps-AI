"""Collect answers and cited chunks for the separate Chinese evidence check."""

import argparse
import json
from dataclasses import asdict
from pathlib import Path
from time import perf_counter

from evaluate import ROOT, describe, finish


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--source-directory", type=Path, help="Append table rows on a disposable benchmark copy.")
    args = parser.parse_args()
    cases = json.loads(
        (ROOT / "demo/v3-bilingual-evidence.json").read_text(encoding="utf-8")
    )["questions"]

    from ktem.llms.manager import llms
    from ktem.main import App
    from ktem.reasoning.simple import FullQAPipeline
    from ktem.research.evidence import structured_research_answer

    app = App()
    app.make()
    index = next(
        item
        for item in app.index_manager.indices
        if item.name == "Financial Research Demo"
    )
    config = app.default_settings.flatten()
    table_index = {}
    if args.source_directory:
        from evaluate_v3 import append_table_rows

        if index._docstore.count() != 3818:
            parser.error("The augmented answer check requires a fresh copy of the 3,818 original chunks.")
        table_index = append_table_rows(index, config, args.source_directory)
    [retriever] = index.get_retriever_pipelines(
        config, "default", ("all", None, "default")
    )
    qa = FullQAPipeline.get_pipeline(config, {}, [retriever])
    report = {
        "dataset": "v3-bilingual-evidence",
        "provider": llms.get_default_name(),
        "table_index": table_index,
        "rows": [],
    }
    for case in cases:
        question = case["question"]
        start = perf_counter()
        documents, _ = qa.retrieve(question, [])
        exact = structured_research_answer(question, documents)
        if exact:
            answer, citations = exact.text, [asdict(item) for item in exact.evidence]
            route = "company_facts" if citations else "structured_refusal"
            error = False
        else:
            evidence_mode, evidence, images = qa.evidence_pipeline(documents).content
            if evidence:
                response = finish(
                    qa.answering_pipeline.stream(
                        question,
                        evidence,
                        evidence_mode,
                        images,
                        documents=documents,
                        history=[],
                    )
                )
                answer = response.text
                identifiers = qa.answering_pipeline.match_evidence_with_context(
                    response, documents
                )
                referenced = [doc for doc in documents if doc.doc_id in identifiers]
                citations = [
                    {**describe(doc), "evidence": doc.text} for doc in referenced
                ]
                error = bool(response.metadata.get("provider_error"))
                route = "rag"
            else:
                answer = "所选文档暂未提供足够证据，无法确认这个问题。"
                citations, error, route = [], False, "no_evidence"
        report["rows"].append(
            {
                "id": case["id"],
                "question": question,
                "answer": answer,
                "citations": citations,
                "route": route,
                "provider_error": error,
                "end_to_end_ms": round((perf_counter() - start) * 1000, 2),
            }
        )
        args.output.write_text(
            json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8"
        )
        print(f"Collected {case['id']} ({route})", flush=True)


if __name__ == "__main__":
    main()
