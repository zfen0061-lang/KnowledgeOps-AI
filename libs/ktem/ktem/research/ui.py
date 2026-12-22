"""Gradio controls for the company research workspace."""

import gradio as gr
from ktem.app import BasePage
from theflow.settings import settings

from . import sec
from .conversations import (
    company_chat_id,
    open_company_chat,
    pilot_files,
    pilot_reports,
)
from .dashboard import panel
from .financials import METRIC_LABELS_ZH, comparisons
from .overview import overview_html
from .workflow import ResearchWorkflow


class ResearchTab(BasePage):
    def __init__(self, app):
        self._app = app
        self.workflow = ResearchWorkflow(app)
        self.store = self.workflow.store
        company_hits = gr.State([])
        filing_hits = gr.State([])
        self.pilot = pilot_reports() if settings.KH_ACCESS_MODE == "local" else {}
        with gr.Row(elem_classes=["ko-titlebar"]):
            with gr.Column(scale=3, min_width=115):
                gr.HTML(
                    '<div class="ko-heading"><strong>公司研究</strong><span>财务表现与披露原文</span></div>'
                )
            market = gr.Radio(
                choices=["A 股", "美股"],
                value="A 股",
                container=False,
                label="研究市场",
                elem_classes=["ko-markets"],
                scale=0,
                min_width=162,
            )
        with gr.Row(visible=False, elem_classes=["ko-space"]) as us_panel:
            with gr.Column(scale=1, min_width=245, elem_classes=["ko-side"]):
                query = gr.Textbox(label="公司名称或股票代码", placeholder="NVDA")
                search = gr.Button("搜索 SEC")
                company_result = gr.Dropdown(label="搜索结果", choices=[])
                add = gr.Button("添加关注")
                watchlist = self.watchlist_control = gr.Dropdown(
                    label="关注列表", choices=[]
                )
                remove = gr.Button("取消关注")
                refresh_watchlist = gr.Button("加载关注列表")
                status = gr.Markdown()
            with gr.Column(scale=3):
                profile = gr.Markdown()
                with gr.Tab("核心业绩"):
                    with gr.Row():
                        period = gr.Radio(
                            choices=["单季", "年度"],
                            value="单季",
                            label="报告周期",
                            container=False,
                        )
                        load_facts = gr.Button("刷新 SEC 财务数据")
                    overview = gr.HTML("<p>从关注列表选择公司，查看核心业绩。</p>")
                    gr.Markdown(
                        "同比看上年同期，环比看上一季度。点击数据来源可核对原文。"
                    )
                    ask_company = gr.Button(
                        "问这家公司 · 继续财报对话", variant="primary"
                    )
                    with gr.Accordion("查看各期财务明细", open=False):
                        metrics = gr.Dataframe(
                            headers=self.metric_headers(False),
                            datatype=["str"] * 9,
                            interactive=False,
                            wrap=True,
                        )
                with gr.Tab("趋势、对比与公告"):
                    panel(self, False)
                with gr.Tab("监管申报"):
                    refresh = gr.Button("查询近期 SEC 申报")
                    filings = gr.Dataframe(
                        headers=[
                            "申报类型",
                            "提交日期",
                            "报告期末",
                            "申报编号",
                            "导入状态",
                            "SEC 原文",
                        ],
                        datatype=["str"] * 6,
                        interactive=False,
                        wrap=True,
                    )
                    selection = gr.Dropdown(
                        label="选择要导入的申报", multiselect=True, choices=[]
                    )
                    import_filings = gr.Button("导入所选申报", variant="primary")
                with gr.Tab("研究报告"):
                    question = gr.Textbox(
                        label="研究问题",
                        lines=2,
                        value="营收和经营业绩有哪些变化？主要驱动因素是什么？",
                    )
                    generate = gr.Button("生成并保存报告", variant="primary")
                    saved = gr.Dropdown(label="已保存的报告", choices=[])
                    report = gr.Markdown()

        search.click(self.search_company, [query], [company_hits, company_result])
        query.submit(self.search_company, [query], [company_hits, company_result])
        refresh_watchlist.click(self.load_watchlist, [app.user_id], [watchlist])
        add.click(
            self.add_company,
            [app.user_id, company_result, company_hits],
            [watchlist, status],
        )
        remove.click(self.remove_company, [app.user_id, watchlist], [watchlist, status])
        watchlist.change(self.show_company, [app.user_id, watchlist], [profile, saved])
        gr.on(
            triggers=[watchlist.change, period.change],
            fn=self.show_financials,
            inputs=[app.user_id, watchlist, period],
            outputs=[overview, metrics],
            trigger_mode="always_last",
        )
        watchlist.change(
            lambda: ([], [], gr.update(choices=[], value=[]), ""),
            outputs=[filing_hits, filings, selection, report],
        )
        refresh.click(
            self.load_filings,
            [app.user_id, watchlist],
            [filing_hits, filings, selection, profile],
        )
        import_filings.click(
            self.import_selected,
            [app.user_id, watchlist, selection, filing_hits],
            [filings, status],
        )
        load_facts.click(
            self.refresh_facts, [app.user_id, watchlist], [status]
        ).success(
            self.show_financials, [app.user_id, watchlist, period], [overview, metrics]
        )
        generate.click(
            self.generate, [app.user_id, watchlist, question], [report, saved]
        )
        saved.change(self.saved_report, [app.user_id, saved], [report])
        app.chat_page.bind_company_controls()
        app.chat_page.bind_company_chat(ask_company, watchlist, self.open_chat)
        with gr.Column(visible=True, elem_classes=["ko-space"]) as cn_panel:
            panel(self, True)
            with gr.Accordion(
                "本地示例 · 两份年报摘要", open=False, visible=bool(self.pilot)
            ):
                gr.Markdown(
                    "### A 股财报问答\n以下仅为本地示例。其他公司请用上方「财报原文与问答」。"
                )
                cn_company = gr.Dropdown(label="公司与知识库", choices=[])
                cn_status = gr.Markdown()
                cn_ask = gr.Button("问这家公司 · 继续财报对话", variant="primary")
        if self.pilot:
            app.app.load(self.switch_market, [app.user_id, market], [us_panel, cn_panel, cn_company, cn_status, cn_ask])
        market.change(
            self.switch_market,
            inputs=[app.user_id, market],
            outputs=[us_panel, cn_panel, cn_company, cn_status, cn_ask],
        )
        app.chat_page.bind_company_chat(cn_ask, cn_company, self.open_pilot)

    def pilot_choices(self, user):
        from ktem.db.engine import engine

        owner = self.owner(user)
        for index in self._app.index_manager.indices:
            if not isinstance(index.selector, tuple) or "Source" not in getattr(
                index, "_resources", {}
            ):
                continue
            for code, report in self.pilot.items():
                ids = pilot_files(engine, owner, index, report)
                if ids:
                    key = f"{index.id}:{code}"
                    yield key, (report, index, ids)

    def switch_market(self, user, market):
        cn = market == "A 股"
        choices = (
            [
                (f"{r['company_name']} · {r['stock_code']} · {index.name}", key)
                for key, (r, index, _) in self.pilot_choices(user)
            ]
            if cn
            else []
        )
        return (
            gr.update(visible=not cn),
            gr.update(visible=cn),
            gr.update(choices=choices, value=choices[0][1] if choices else None),
            "可询问 2025 年营收、净利润和现金流，回答范围仅限已导入的摘要。"
            if choices
            else "暂无试点财报。请按 docs/A-SHARE.zh-CN.md 导入贵州茅台和比亚迪的年报摘要。",
            gr.update(interactive=bool(choices)),
        )

    def open_pilot(self, user, key):
        from ktem.db.engine import engine

        entry = dict(self.pilot_choices(user)).get(key)
        if not entry:
            raise gr.Error("请先选择已导入的 A 股财报。")
        report, index, ids = entry
        return open_company_chat(
            engine,
            self.owner(user),
            index.id,
            key.split(":", 1)[1],
            report["company_name"],
            ids,
        )

    def chat_index(self):
        try:
            return self.workflow.index
        except ValueError as exc:
            raise gr.Error("请先创建 Financial Research Demo 财报知识库。") from exc

    def chat_files(self, user, cik):
        owner, company = self.company(user, cik)
        index = self.chat_index()
        ids = [
            row["file_id"]
            for row in self.store.imports(owner, index.id, cik)
            if row["status"] == "imported" and row["file_id"]
        ]
        selector = getattr(self._app.chat_page, f"_index_{index.id}", None)
        if not selector or not isinstance(index.selector, tuple):
            raise gr.Error("请先启用财报知识库的文件选择器。")
        ids = selector.get_selected_ids(("select", ids, owner))
        if not ids:
            raise gr.Error("请先在「监管申报」中导入这家公司的财报。")
        return company, index, ids

    def open_chat(self, user, cik):
        from ktem.db.engine import engine

        company, index, ids = self.chat_files(user, cik)
        return open_company_chat(
            engine,
            self.owner(user),
            index.id,
            f"SEC.{company.cik}",
            company.ticker,
            ids,
        )

    def chat_scope(self, user, conversation_id):
        owner = self.owner(user)
        issuer = conversation_id.partition("-")[2].partition("-")[0]
        if issuer.startswith("CN."):
            from .dashboard import cn_scope

            index = self.chat_index()
            if conversation_id == company_chat_id(owner, index.id, issuer):
                return index, list(cn_scope(self, owner, issuer[3:]))
        if issuer in self.pilot:
            for _, (report, index, ids) in self.pilot_choices(user):
                if report == self.pilot[issuer] and conversation_id == company_chat_id(
                    owner, index.id, issuer
                ):
                    return index, ids
            raise gr.Error("未找到这家公司的试点财报，请检查已导入的文件。")
        if issuer.startswith("SEC.") and issuer[4:].isdigit():
            if conversation_id == company_chat_id(owner, self.chat_index().id, issuer):
                _, index, ids = self.chat_files(user, int(issuer[4:]))
                return index, ids
        raise gr.Error("公司对话与当前用户或知识库不匹配。")

    def on_subscribe_public_events(self):
        app = self._app
        if app.f_user_management:
            app.subscribe_event(
                "onSignIn",
                {
                    "fn": self.watchlist,
                    "inputs": [app.user_id],
                    "outputs": [self.watchlist_control],
                },
            )
            app.subscribe_event(
                "onSignOut",
                {
                    "fn": lambda: gr.update(choices=[], value=None),
                    "outputs": [self.watchlist_control],
                },
            )

    @staticmethod
    def owner(user):
        if user is None:
            raise gr.Error("登录后即可进入研究工作区。")
        return str(user)

    def company(self, user, cik):
        owner = self.owner(user)
        company = next(
            (company for company in self.store.companies(owner) if company.cik == cik),
            None,
        )
        if company is None:
            raise gr.Error("请从关注列表选择一家公司。")
        return owner, company

    def search_company(self, query):
        try:
            hits = sec.search(query)
        except (ValueError, RuntimeError) as exc:
            raise gr.Error(str(exc)) from exc
        choices = [(f"{c.ticker} · {c.name} · {c.cik:010}", c.cik) for c in hits]
        return hits, gr.update(choices=choices, value=hits[0].cik if hits else None)

    def watchlist(self, user, value=None):
        choices = [
            (f"{c.ticker} · {c.name}", c.cik)
            for c in self.store.companies(self.owner(user))
        ]
        return gr.update(choices=choices, value=value)

    def load_watchlist(self, user):
        choices = self.store.companies(self.owner(user))
        return self.watchlist(user, choices[0].cik if len(choices) == 1 else None)

    def add_company(self, user, cik, hits):
        company = next((c for c in hits if c.cik == cik), None)
        if company is None:
            raise gr.Error("请从搜索结果选择一家公司。")
        self.store.watch(self.owner(user), company)
        return self.watchlist(user, cik), f"已关注 {company.ticker}。"

    def remove_company(self, user, cik):
        owner, company = self.company(user, cik)
        self.store.unwatch(owner, company.cik)
        return self.watchlist(user), f"已取消关注 {company.ticker}。"

    def show_company(self, user, cik):
        if cik is None:
            return "", gr.update(choices=[], value=None)
        owner, company = self.company(user, cik)

        return (
            f"## {company.name}\n\n{company.ticker} · SEC CIK `{cik:010}`",
            gr.update(choices=self.store.reports(owner, cik), value=None),
        )

    def show_financials(self, user, cik, period):
        annual = period == "年度"
        rows = []
        summary = "<p>从关注列表选择公司，查看核心业绩。</p>"
        if cik is not None:
            self.company(user, cik)
            rows = comparisons(self.store.facts(cik), annual=annual)
            summary = overview_html(rows, annual)
        headers = self.metric_headers(annual)
        return summary, gr.update(
            headers=headers,
            datatype=["str"] * len(headers),
            value=self.metric_rows(rows, annual),
        )

    def filing_rows(self, owner, cik, hits):
        state = {
            r["accession"]: r["status"]
            for r in self.store.imports(owner, self.workflow.index.id, cik)
        }
        labels = {"imported": "已导入", "importing": "导入中", "failed": "导入失败"}
        return [
            [
                f.form,
                f.filed,
                f.period,
                f.accession,
                labels.get(state.get(f.accession), "待导入"),
                f.url,
            ]
            for f in hits
        ]

    def load_filings(self, user, cik):
        owner, company = self.company(user, cik)
        try:
            profile, hits = sec.discover(cik)
        except (ValueError, RuntimeError) as exc:
            raise gr.Error(str(exc)) from exc
        label = (
            f"## {company.name}\n\n{company.ticker} · SEC CIK `{cik:010}` · "
            f"{profile.get('sicDescription') or '暂无行业信息'}\n\n"
            f"[SEC 公司档案](https://www.sec.gov/edgar/browse/?CIK={cik})"
        )
        choices = [
            (f"{f.form} · {f.period or f.filed} · {f.accession}", f.accession)
            for f in hits
        ]
        return (
            hits,
            self.filing_rows(owner, cik, hits),
            gr.update(choices=choices, value=[]),
            label,
        )

    def import_selected(self, user, cik, accessions, hits):
        owner, _ = self.company(user, cik)
        selected = [
            f for f in hits if f.cik == cik and f.accession in (accessions or [])
        ]
        if not selected:
            raise gr.Error("请选择至少一份申报。")
        messages = []
        for filing in selected:
            try:
                messages.append(self.workflow.import_filing(owner, filing))
            except (ValueError, RuntimeError, OSError) as exc:
                messages.append(f"{filing.accession} 导入失败：{exc}")
        return self.filing_rows(owner, cik, hits), "\n\n".join(messages)

    @staticmethod
    def metric_headers(annual):
        return [
            "财务指标",
            "期初",
            "期末",
            "美元",
            "数据口径",
            "同比",
            *([] if annual else ["环比"]),
            "利润率",
            "来源申报",
        ]

    @staticmethod
    def metric_rows(metrics, annual=False):
        def pct(value):
            return f"{value:.2f}%" if value is not None else "暂无数据"

        return [
            [
                METRIC_LABELS_ZH[row["metric"]],
                p.start or "时点数据",
                p.end,
                f"{p.value:,}",
                "披露值" if p.origin == "reported" else "差额推算",
                pct(row["yoy"]),
                *([] if annual else [pct(row["qoq"])]),
                pct(row["margin"]),
                "\n".join(
                    dict.fromkeys(
                        f.source
                        for period in (
                            p,
                            row["previous"],
                            row["prior_year"],
                            row["margin_revenue"],
                        )
                        if period
                        for f in period.inputs
                    )
                ),
            ]
            for row in metrics
            for p in [row["current"]]
        ]

    def refresh_facts(self, user, cik):
        _, company = self.company(user, cik)
        try:
            self.workflow.refresh_metrics(cik)
        except (ValueError, RuntimeError) as exc:
            raise gr.Error(str(exc)) from exc
        return f"已刷新 {company.ticker} 的财务数据。"

    def generate(self, user, cik, question):
        owner, company = self.company(user, cik)
        if not question.strip():
            raise gr.Error("请输入研究问题。")
        try:
            report = self.workflow.generate_report(owner, company, question.strip())
        except (ValueError, RuntimeError) as exc:
            raise gr.Error(str(exc)) from exc
        return report, gr.update(choices=self.store.reports(owner, cik), value=None)

    def saved_report(self, user, report_id):
        return (
            self.store.report(self.owner(user), report_id)
            if report_id is not None
            else gr.update()
        )
