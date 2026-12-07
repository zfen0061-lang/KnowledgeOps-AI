"""Read-only public browsing of one explicitly seeded knowledge collection."""

import gradio as gr
from sqlalchemy import select
from theflow.settings import settings

from ktem.components import get_docstore
from ktem.db.engine import engine
from ktem.index.file.schema import file_models
from ktem.index.models import Index
from ktem.research.schema import reports
from ktem.research.store import ResearchStore


def demo_search(query):
    if not query or len(query) > 240:
        return "请输入不超过 240 字的检索词。"
    with engine.connect() as conn:
        index_id = conn.scalar(
            select(Index.id).where(Index.name == "Financial Research Demo")
        )
        if index_id is None:
            return "演示资料尚未导入。"
        source, relations, _ = file_models(index_id, True)
        ids = conn.scalars(
            select(relations.target_id)
            .join(source, relations.source_id == source.id)
            .where(
                relations.relation_type == "document",
                source.user == settings.KH_PUBLIC_DEMO_OWNER,
            )
        ).all()
    docs = get_docstore(f"index_{index_id}").query(query, top_k=5, doc_ids=ids)
    return (
        "\n\n".join(
            f"{doc.metadata.get('file_name', '来源文件')}\n{doc.text[:900]}"
            for doc in docs
        )
        or "演示资料中没有匹配片段。"
    )


def make_public_demo():
    with gr.Blocks(title="KnowledgeOps AI 公开演示", analytics_enabled=False) as demo:
        gr.Markdown("# KnowledgeOps AI · 公开演示\n\n检索预置财报，查看相关原文。")
        query = gr.Textbox(label="检索词", max_lines=2)
        result = gr.Textbox(label="原文片段", lines=12, interactive=False)
        query.submit(demo_search, query, result, concurrency_limit=2, api_name=False)
        store = ResearchStore()
        owner = settings.KH_PUBLIC_DEMO_OWNER
        with engine.connect() as conn:
            catalog = list(
                conn.execute(
                    select(reports.c.title, reports.c.id)
                    .where(
                        reports.c.owner == owner,
                    )
                    .order_by(reports.c.id.desc())
                    .limit(20)
                )
            )
        if catalog:
            picker = gr.Dropdown(
                choices=[(row.title, row.id) for row in catalog], label="已发布报告"
            )
            content = gr.Markdown()
            picker.change(
                lambda selected: store.report(owner, selected),
                picker,
                content,
                api_name=False,
            )
    return demo
