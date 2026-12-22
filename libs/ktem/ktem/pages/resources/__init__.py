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
        gr.Markdown("**资料与 AI 分开设置**　知识库管理可检索的文档集合。模型设置决定谁来回答和起草策略。向量模型负责找相似段落，重排模型把更相关的证据排在前面。初次使用只需设置问答模型。")
        with gr.Tab("知识库") as self.index_management_tab:
            self.index_management = IndexManagement(self._app)

        with gr.Tab("模型设置") as self.llm_management_tab:
            env_models = getattr(settings, "KH_ENV_LLMS", {})
            gr.Markdown(f"**启动时默认模型**　`{llms.get_default_name() or '未配置'}`")
            if settings.KH_ACCESS_MODE == "local":
                self.local_setup()
            for provider, label in (("deepseek", "DeepSeek"), ("openai", "OpenAI")):
                entry = env_models.get(provider)
                status = (
                    f"已读取配置 · `{entry['spec']['model']}`" if entry else "未配置"
                )
                gr.Markdown(f"**{label} 环境变量** · {status}")
            with gr.Accordion(
                "模型 API 接入",
                open=False,
            ):
                gr.Markdown(model_api_guide())
            with gr.Accordion("高级配置 · 管理持久化模型", open=False):
                self.llm_management = LLMManagement(self._app)

        with gr.Tab("向量模型") as self.emb_management_tab:
            self.emb_management = EmbeddingManagement(self._app)

        with gr.Tab("重排模型") as self.rerank_management_tab:
            self.rerank_management = RerankingManagement(self._app)

        if self._app.f_user_management:
            with gr.Tab("用户", visible=False) as self.user_management_tab:
                self.user_management = UserManagement(self._app)

    def local_setup(self):
        from ktem.llms.local_setup import PROVIDERS, connect

        gr.Markdown(
            "**快速接入**　财报快读和本地回测不需要密钥。服务商提供的是 API，模型名可按账号权限修改。自由问答可选下方模型。测试会向所选官方服务发一条简短请求，可能产生少量费用。密钥仅在本次运行中使用。"
        )
        with gr.Row():
            provider = gr.Dropdown(
                list(PROVIDERS), value="DeepSeek", label="服务商", interactive=True
            )
            model = gr.Textbox(value=PROVIDERS["DeepSeek"][1], label="模型名称")
        key = gr.Textbox(
            label="API 密钥",
            type="password",
            placeholder="粘贴对应服务商的密钥",
            elem_id="ko-local-key",
        )
        submit = gr.Button("测试连接并用于问答", variant="primary")
        result = gr.Markdown()
        provider.input(
            lambda name: (PROVIDERS[name][1], "", ""),
            provider,
            [model, key, result],
            api_name=False,
        )

        def test(name, model_name, secret):
            alias, message = connect(
                settings.KH_ACCESS_MODE, name, model_name, secret, llms
            )
            change = (
                gr.update(choices=list(llms.options()), value=alias)
                if alias
                else gr.skip()
            )
            return "", message, change

        submit.click(
            test,
            [provider, model, key],
            [key, result, self._app.chat_page.model_type],
            api_name=False,
            concurrency_limit=1,
        )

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
