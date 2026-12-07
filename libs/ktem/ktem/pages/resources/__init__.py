import gradio as gr
from ktem.app import BasePage
from ktem.db.models import User, engine
from ktem.embeddings.ui import EmbeddingManagement
from ktem.index.ui import IndexManagement
from ktem.llms.manager import llms
from ktem.llms.ui import LLMManagement
from ktem.pages.help import model_api_guide
from ktem.rerankings.ui import RerankingManagement
from sqlmodel import Session, select
from theflow.settings import settings

from .user import UserManagement


class ResourcesTab(BasePage):
    admin_only = True

    def __init__(self, app):
        self._app = app
        self.on_building_ui()

    def on_building_ui(self):
        with gr.Tab("知识库") as self.index_management_tab:
            self.index_management = IndexManagement(self._app)

        with gr.Tab("模型设置") as self.llm_management_tab:
            env_models = getattr(settings, "KH_ENV_LLMS", {})
            gr.Markdown(f"**当前默认模型：** `{llms.get_default_name()}`")
            for provider, label in (("deepseek", "DeepSeek"), ("openai", "OpenAI")):
                entry = env_models.get(provider)
                status = f"已读取配置 · `{entry['spec']['model']}`" if entry else "未配置"
                gr.Markdown(f"**{label}** · {status}")
            with gr.Accordion("模型 API 接入", open=not any(name in env_models for name in ("deepseek", "openai"))):
                gr.Markdown(model_api_guide())
            self.llm_management = LLMManagement(self._app)

        with gr.Tab("向量模型") as self.emb_management_tab:
            self.emb_management = EmbeddingManagement(self._app)

        with gr.Tab("重排模型") as self.rerank_management_tab:
            self.rerank_management = RerankingManagement(self._app)

        if self._app.f_user_management:
            with gr.Tab("用户", visible=False) as self.user_management_tab:
                self.user_management = UserManagement(self._app)

    def on_subscribe_public_events(self):
        if self._app.f_user_management:
            self._app.subscribe_event(
                name="onSignIn",
                definition={
                    "fn": self.toggle_user_management,
                    "inputs": [self._app.user_id],
                    "outputs": [self.user_management_tab],
                    "show_progress": "hidden",
                },
            )

            self._app.subscribe_event(
                name="onSignOut",
                definition={
                    "fn": self.toggle_user_management,
                    "inputs": [self._app.user_id],
                    "outputs": [self.user_management_tab],
                    "show_progress": "hidden",
                },
            )

    def toggle_user_management(self, user_id):
        """Show/hide the user management, depending on the user's role"""
        with Session(engine) as session:
            user = session.exec(select(User).where(User.id == user_id)).first()
            if user and user.admin:
                return gr.update(visible=True)

            return gr.update(visible=False)
