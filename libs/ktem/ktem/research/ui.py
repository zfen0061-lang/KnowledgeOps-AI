"""Gradio controls for the company research workspace."""

import gradio as gr
from ktem.app import BasePage

from . import sec
from .financials import METRIC_LABELS_ZH
from .workflow import ResearchWorkflow


class ResearchTab(BasePage):
    def __init__(self, app):
        self._app = app
        self.workflow = ResearchWorkflow(app)
        self.store = self.workflow.store
        company_hits = gr.State([])
        filing_hits = gr.State([])
        with gr.Row():
            with gr.Column(scale=1):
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
                with gr.Tab("季度财务"):
                    load_facts = gr.Button("刷新 SEC 财务数据")
                    metrics = gr.Dataframe(
                        headers=[
                            "财务指标",
                            "期初",
                            "期末",
                            "美元",
                            "数据口径",
                            "环比",
                            "同比",
                            "利润率",
                            "来源申报",
                        ],
                        datatype=["str"] * 9,
                        interactive=False,
                        wrap=True,
                    )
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
        watchlist.change(
            self.show_company, [app.user_id, watchlist], [profile, saved, metrics]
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
            self.refresh_facts, [app.user_id, watchlist], [metrics, status]
        )
        generate.click(
            self.generate, [app.user_id, watchlist, question], [report, saved]
        )
        saved.change(self.saved_report, [app.user_id, saved], [report])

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
            return "", gr.update(choices=[], value=None), []
        owner, company = self.company(user, cik)
        from .financials import comparisons

        return (
            f"## {company.name}\n\n{company.ticker} · SEC CIK `{cik:010}`",
            gr.update(choices=self.store.reports(owner, cik), value=None),
            self.metric_rows(comparisons(self.store.facts(cik))),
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
    def metric_rows(metrics):
        def pct(value):
            return f"{value:.2f}%" if value is not None else "暂无数据"

        return [
            [
                METRIC_LABELS_ZH[row["metric"]],
                p.start or "时点数据",
                p.end,
                f"{p.value:,}",
                "申报值" if len(p.inputs) == 1 else "差额推算",
                pct(row["qoq"]),
                pct(row["yoy"]),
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
            metrics = self.workflow.refresh_metrics(cik)
        except (ValueError, RuntimeError) as exc:
            raise gr.Error(str(exc)) from exc
        return self.metric_rows(metrics), f"已刷新 {company.ticker} 的财务数据。"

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
