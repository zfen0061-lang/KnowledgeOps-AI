from pathlib import Path

import gradio as gr
from decouple import config
from theflow.settings import settings


def model_api_guide():
    return (Path(settings.KH_DOC_DIR) / "MODEL_APIS.zh-CN.md").read_text(encoding="utf-8")


class HelpPage:
    def __init__(self, app):
        with gr.Accordion("使用指南", open=True):
            guide = Path(settings.KH_DOC_DIR) / "USAGE.zh-CN.md"
            gr.Markdown(guide.read_text(encoding="utf-8"))

        with gr.Accordion("模型 API 接入", open=False):
            gr.Markdown(model_api_guide())

        with gr.Accordion("关于 KnowledgeOps AI", open=False):
            gr.Markdown(
                f"版本：{app.app_version}\n\n"
                "KnowledgeOps AI 将文档检索、SEC 财报数据和中文研究报告整合在同一个工作区。"
                "项目基于 [Kotaemon](https://github.com/Cinnamon/kotaemon)，保留了它的知识库和引用能力。\n\n"
                "[查看 Kotaemon 上游版本记录](https://github.com/Cinnamon/kotaemon/releases)"
            )

        if getattr(settings, "KH_DEMO_MODE", False):
            with gr.Accordion("创建自己的工作区", open=False):
                gr.Markdown("此演示提供部分功能。可在自己的工作区导入和管理文档。")
                space_url = config("HF_SPACE_URL", default="")
                if space_url:
                    gr.Button("创建工作区", link=space_url, variant="primary")
