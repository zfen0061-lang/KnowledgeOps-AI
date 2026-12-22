"""Company trends, matched-period comparisons and on-demand event review."""

import json
from datetime import date
from decimal import Decimal
from html import escape

import gradio as gr
import httpx
from theflow.settings import settings

from . import china_reports, screen, sec
from .conversations import open_company_chat
from .markets import CN, US, Feeds, cn_series, save, us_series


def prior(series, key, year):
    start, end, metric = key
    s, e = date.fromisoformat(start), date.fromisoformat(end)
    matches = []
    for (a, b, i), row in series.items():
        if metric != i:
            continue
        x, y = date.fromisoformat(a), date.fromisoformat(b)
        if abs((e - s).days - (y - x).days) > 8:
            continue
        if year and 350 <= (e - y).days <= 380 and 350 <= (s - x).days <= 380:
            matches.append(row[0])
        elif not year and (s - y).days == 1 and 75 <= (e - y).days <= 105:
            matches.append(row[0])
    return matches[0] if len(matches) == 1 else None


def growth(value, base):
    if base is None:
        return "—"
    if base <= 0:
        return "基期非正"
    return f"{(value / base - 1) * 100:+.2f}%"


def signed_growth(value, base):
    text = growth(value, base)
    if base is None or base <= 0 or value == base:
        return "0.00%" if text == "+0.00%" else text
    style = "ko-gain" if value > base else "ko-loss"
    return f'<span class="{style}">{text}</span>'


def amount(value):
    return (
        f"{value / Decimal(100000000):,.2f}"
        if abs(value) >= 1000000
        else f"{value / Decimal(100000000):f}"
    )


def insights(rows, start, end, cn, annual):
    values = [rows.get((start, end, i), (None,))[0] for i in range(6)]
    revenue, profit, cash, gross, debt, roe = values
    metrics = []
    if revenue is not None and revenue > 0:
        for name, v in (
            ("毛利率", gross),
            ("归母净利润率" if cn else "净利率", profit),
        ):
            if v is not None:
                metrics.append((name, v * 100 / revenue))
    if profit is not None and profit > 0 and cash is not None:
        metrics.append(
            ("经营现金流 / " + ("归母净利润" if cn else "净利润"), cash * 100 / profit)
        )
    if debt is not None:
        metrics.append(("期末资产负债率", debt))
    if roe is not None:
        metrics.append(("年度加权 ROE" if annual else "年初至今加权 ROE", roe))
    if not metrics:
        return ""
    text = ""
    if profit is not None and cash is not None and profit > 0 and cash < 0:
        text = "利润为正，经营现金流为负。可查应收账款、存货和付款时间。"
    elif profit is not None and revenue is not None:
        p = prior(rows, (start, end, 1), True)
        r = prior(rows, (start, end, 0), True)
        if (
            p is not None
            and r is not None
            and p > 0
            and r > 0
            and profit < p
            and revenue > r
        ):
            text = "收入同比增长，利润同比下降。可核对成本、费用和非经常性损益。"
    return (
        '<div class="ko-ratios">'
        + "".join(
            f"<div><span>{name}</span><strong>{value:.2f}%</strong></div>"
            for name, value in metrics
        )
        + "</div>"
        + (f'<p class="ko-tip">{text}</p>' if text else "")
    )


def dashboard(series, labels, annual, metric, cn):
    unit = "亿元人民币" if cn else "亿美元"
    sets = [{k[:2] for k in rows if k[2] == metric} for rows in series.values()]
    if not sets or not all(sets):
        return "<p>所选公司缺少该指标，无法完整比较。请调整公司或指标。</p>"
    common = sorted(set.intersection(*sets), reverse=True)
    if not common:
        return "<p>没有起止日完全一致的报告期。请单独查看，或选择财年一致的公司。</p>"
    start, end = common[0]
    names = CN if cn else US
    title = (
        escape(next(iter(labels.values())))
        if len(series) == 1
        else f"{len(series)} 家公司对比"
    )
    parts = [
        f'<div class="ko-summary"><strong>{title}</strong><span>最近共同期间 {start} 至 {end}</span><em>{unit}</em></div>'
    ]
    parts.append('<button type="button" class="ko-attach">✧ 带入业绩提问</button>')
    if any(max(periods) != common[0] for periods in sets):
        parts.append("<p>各家公司披露进度不同，已回到最近共同期间。</p>")
    if len(series)>1 and cn:
        parts.append('<div class="ko-matrix"><table><thead><tr><th>同一报告期</th><th>营收</th><th>同比</th><th>归母净利</th><th>同比</th><th>经营现金流</th></tr></thead><tbody>')
        for code, rows in series.items():
            cells = [escape(labels[code])]
            for i in range(3):
                key = start, end, i
                if key not in rows:
                    cells.extend(["—"] * (2 if i < 2 else 1))
                    continue
                value = rows[key][0]
                cells.append(amount(value))
                if i < 2:
                    cells.append(signed_growth(value,prior(rows,key,True)))
            parts.append("<tr>"+"".join(f"<td>{cell}</td>" for cell in cells)+"</tr>")
        parts.append("</tbody></table></div>")
    dates = common[: 6 if annual else 8]
    vmax = (
        max(abs(rows[a, b, metric][0]) for rows in series.values() for a, b in dates)
        or 1
    )
    parts.append(
        '<div style="display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,300px),1fr));gap:18px">'
    )
    for code, rows in series.items():
        parts.append('<div class="ko-company">')
        if len(series) > 1:
            parts.append(f"<h3>{escape(labels[code])}</h3>")
        for i, title in enumerate(names):
            key = start, end, i
            if key not in rows:
                parts.append(f'<div class="ko-kpi">{title}<b>暂无</b></div>')
                continue
            value, origin, url = rows[key]
            rates = "同比 " + signed_growth(value, prior(rows, key, True))
            if not annual:
                rates += " · 环比 " + signed_growth(value, prior(rows, key, False))
            parts.append(
                f'<div class="ko-kpi"><span>{title}</span><b title="{value:,}">{amount(value)}</b>'
                f'<small>{rates}</small><a target="_blank" rel="noopener noreferrer" href="{escape(url)}">{escape(origin)} ↗</a></div>'
            )
        parts.append(
            f'<section class="ko-history"><h4>{names[metric]}趋势 · 近 {len(dates)} 期</h4>'
        )
        for a, b in reversed(dates):
            value = rows[a, b, metric][0]
            width = float(abs(value) / vmax) * 100
            color = "#09815d" if value < 0 else "#cb3348"
            parts.append(
                f'<div style="display:grid;grid-template-columns:88px 1fr auto;align-items:center;gap:6px">'
                f'<small>{b}</small><div style="background:#8995a322;border-radius:4px">'
                f'<div style="height:10px;width:{width:.3f}%;background:{color};border-radius:4px"></div></div>'
                f"<b>{amount(value)}</b></div>"
            )
        parts.append("</section>")
        extra = insights(rows, start, end, cn, annual)
        if extra:
            parts.append(
                '<section class="ko-quality"><h4>盈利与现金流</h4>'
                + extra
                + "</section>"
            )
        parts.append("</div>")
    parts.append(
        "</div><small>按共同报告期展示，条长为绝对值，橙色为负数。缺可比基期显示 —。</small>"
    )
    return "".join(parts)


def read(path, default):
    return json.loads(path.read_text(encoding="utf8")) if path.exists() else default


def cn_scope(tab, owner, code):
    from ktem.db.engine import engine

    index = tab.chat_index()
    records = china_reports.sources(engine, owner, index, code)
    selector = getattr(tab._app.chat_page, f"_index_{index.id}")
    ids = selector.get_selected_ids(("select", list(records), owner))
    if not ids:
        raise gr.Error("请先导入当前公司的定期报告。")
    return {i: records[i] for i in ids}


def original_reports(tab, chosen, user):
    with gr.Tab("财报原文与问答") as report_tab:
        gr.Markdown(
            "选一家 A 股公司，打开这里自动查找近三年报告。只看数字可直接去 AI 问答，不用下载。进入原文对话时，系统会保存所选 PDF 和索引，并检索本公司已收录的全部报告。"
        )
        search = gr.Button("刷新报告列表")
        reports = gr.Dropdown(
            label="选择报告 · 默认最新一期",
            choices=[],
            interactive=True,
        )
        with gr.Row():
            add = gr.Button("仅收藏到知识库")
            ask = gr.Button("自动准备并问财报", variant="primary")
        status = gr.Markdown()
        link = gr.Markdown()
        state = gr.State({})

    def single(codes):
        if not codes or len(codes) != 1:
            raise gr.Error("请仅选择一家 A 股公司。")
        china_reports.check(codes[0])
        return codes[0]

    def find_reports(owner, codes):
        from ktem.db.engine import engine

        owner = tab.owner(owner)
        code = single(codes)
        try:
            rows = china_reports.discover(code)
        except (httpx.HTTPError, ValueError, KeyError) as exc:
            raise gr.Error("无法加载巨潮资讯定期报告，请稍后重试。") from exc
        stored = china_reports.sources(engine, owner, tab.chat_index(), code)
        known = {r["announcement_id"] for r in stored.values()}
        rows = dict(sorted(rows.items(), key=lambda kv: (
            kv[1]["period_end"], kv[1]["disclosure_date"],
            "摘要" not in kv[1]["title"], kv[0]
        ), reverse=True))
        options = [
            (
                f"{r['disclosure_date']} · {r['title']}"
                + (" · 已导入" if k in known else ""),
                k,
            )
            for k, r in rows.items()
        ]
        return (
            gr.update(choices=options, value=next(iter(rows), None)),
            dict(owner=owner, code=code, rows=rows),
            f"可选 {len(rows)} 份，当前知识库已导入 {len(stored)} 份。",
        )

    def add_report(owner, codes, key, snap):
        owner = tab.owner(owner)
        code = single(codes)
        if (
            snap.get("owner") != owner
            or snap.get("code") != code
            or key not in snap.get("rows", {})
        ):
            raise gr.Error("公司或选择有变化，请重新查找定期报告。")
        row = snap["rows"][key]
        try:
            china_reports.ingest(tab, owner, code, row)
        except (httpx.HTTPError, RuntimeError, ValueError, OSError) as exc:
            raise gr.Error(
                "导入未完成，请检查文件大小（限 50 MB）、同名文件、网络和嵌入模型。"
            ) from exc
        return f"已就绪 · {row['period_end']} · [核对巨潮资讯原文]({row['source_url']})"

    def resume_company(owner, codes, key, snap):
        from ktem.db.engine import engine

        owner = tab.owner(owner)
        code = single(codes)
        if key:
            add_report(owner, codes, key, snap)
        elif snap.get("rows"):
            raise gr.Error("请选择一份报告。")
        records = cn_scope(tab, owner, code)
        label = next(iter(records.values()))["company_name"]
        return open_company_chat(
            engine, owner, tab.chat_index().id, "CN." + code, label, list(records)
        )

    chosen.change(
        lambda: (gr.update(choices=[], value=None), {}, ""),
        outputs=[reports, state, status],
    )
    search.click(find_reports, [user, chosen], [reports, state, status])
    add.click(add_report, [user, chosen, reports, state], status, concurrency_limit=1)
    def auto_find(owner, codes):
        if not codes or len(codes) != 1:
            return gr.update(choices=[], value=None), {}, "请先选择一家公司，再刷新报告列表。"
        return find_reports(owner, codes)

    def original(key, snap):
        row = snap.get("rows", {}).get(key)
        return f"[查看巨潮资讯原文 ↗]({row['source_url']})" if row else ""

    report_tab.select(auto_find, [user, chosen], [reports, state, status])
    reports.change(original, [reports, state], link)
    tab._app.chat_page.bind_company_chat(ask, chosen, resume_company, (reports, state))


def panel(tab, cn):
    names = CN if cn else US
    market = "cn" if cn else "us"
    root = settings.KH_USER_DATA_DIR / "market-cache"
    user = tab._app.user_id
    with gr.Row(elem_classes=["ko-desk"]):
        with gr.Column(scale=1, min_width=248, elem_classes=["ko-side"]):
            gr.HTML('<div class="ko-side-heading">研究对象<span>最多 4 家</span></div>')
            query = gr.Textbox(
                label="代码、简称或拼音首字母",
                visible=cn,
                container=False,
                elem_classes=["ko-entry"],
                elem_id="cn-peer-search" if cn else None,
                placeholder="例如 600519 或 比亚迪" if cn else "",
            )
            search = gr.Button(
                "搜索公司" if cn else "加载已关注公司",
                min_width=100,
                elem_classes=["ko-find"] if cn else [],
            )
            chosen = gr.Dropdown(
                label="已选公司",
                choices=[],
                multiselect=True,
                max_choices=4,
                interactive=True,
            )
            go = gr.Button("查看业绩", variant="primary")
            with gr.Row(elem_classes=["ko-actions"]):
                track = gr.Button("保存列表", min_width=80)
                load = gr.Button("载入列表", min_width=80)
            update = gr.Button("刷新数据" if cn else "重载指标", min_width=80)
            status = gr.Markdown(elem_classes=["ko-status"])
        with gr.Column(scale=3, min_width=280, elem_classes=["ko-content"]):
            with gr.Tab("业绩与对比"):
                with gr.Row(elem_classes=["ko-switches"]):
                    period = gr.Radio(
                        ["单季", "年度"],
                        value="单季",
                        label="报告周期",
                        container=False,
                        min_width=140,
                    )
                    metric = gr.Radio(
                        list(names),
                        value=names[0],
                        label="趋势指标",
                        container=False,
                        scale=2,
                    )
                if cn:
                    with gr.Group(visible=False, elem_classes=["ko-peers"]) as peer_group:
                        gr.HTML('<div class="ko-side-heading">一起看哪些公司？<span>按首家匹配 · 最多再选 3 家</span></div>')
                        peer_choices = gr.CheckboxGroup(choices=[],label="同行与相关公司",interactive=True)
                        with gr.Row():
                            add_peers = gr.Button("加入业绩对比", variant="primary")
                            reset_peers = gr.Button("只看首家公司")
                        peer_info = gr.HTML()
                        peer_state = gr.State({})
                body = gr.HTML(
                    '<div class="ko-empty">选一家公司读业绩，或添加同行查看同一期间的变化。</div>'
                )
                gr.Markdown(
                    "来源为东方财富财务分析。营业收入与营业总收入分列口径不同。季度由同年累计值相减，金额单位为人民币。"
                    if cn
                    else "数据取自已保存的 SEC 指标。请先在核心业绩页逐家公司刷新。"
                )
            if cn:
                original_reports(tab, chosen, user)
                with gr.Tab("条件筛选"):
                    gr.Markdown(
                        "筛选左侧已选公司（最多 4 家）。按年初至报告期末累计值与上年同期比较，"
                        "负债率取期末值。示例门槛可修改，全部满足才通过。"
                    )
                    ends = screen.periods(date.today())
                    cutoff = gr.Dropdown(ends, value=ends[0], label="报告期末")
                    with gr.Row():
                        sales = gr.Number(value=10, label="营收同比下限 (%)")
                        profit = gr.Number(value=0, label="归母净利润同比下限 (%)")
                        debt = gr.Number(value=60, label="资产负债率上限 (%)")
                    cash = gr.Checkbox(value=True, label="要求经营现金流为正")
                    run_screen = gr.Button("检查已选公司", variant="primary")
                    result = gr.HTML()
                    gr.Markdown("按未舍入数值判断。数据可能包含后续修订，不用于历史回测。金融企业请单独核查负债率口径。")
            with gr.Tab("公告与重大事件"):
                categories = (
                    ["财报", "业绩", "更正", "重大事项", "其他"]
                    if cn
                    else ["10-K", "10-Q", "8-K"]
                )
                category = gr.Radio(
                    ["全部", "未读", *categories], value="全部", label="检查范围"
                )
                with gr.Row():
                    refresh = gr.Button("检查最新公告", variant="primary")
                    mark = gr.Button("将当前列表标为已读")
                gr.Markdown(
                    "手动刷新，每家公司最近最多 100 条。分类仅供筛选，请核对原文。"
                    if cn
                    else "手动查询 SEC 近期 10-K、10-Q、8-K，每类最多 8 条。"
                )
                events = gr.HTML()
                snapshot = gr.State({})

    def directory(owner, feed):
        tab.owner(owner)
        try:
            return (
                feed.stocks()
                if cn
                else {
                    str(c.cik): (f"{c.ticker} · {c.name}", c.ticker)
                    for c in tab.store.companies(str(owner))
                }
            )
        except ValueError as exc:
            raise gr.Error("暂时无法获取公司目录，请稍后重试。") from exc

    def lookup(owner, q, selected, restore=False):
        feed = Feeds(root)
        stocks = directory(owner, feed)
        if restore:
            selected = read(feed.personal(owner, market), [])
        kept = [x for x in selected or [] if x in stocks]
        q = (q or "").strip().casefold()
        hits = [
            x
            for x, (n, p) in stocks.items()
            if not cn or not q or q in f"{x} {n} {p}".casefold()
        ]
        if cn and q and len(hits)>1:
            from .brief import resolve

            best=resolve(q,stocks)
            if len(best)==1 and best[0] in hits and q==stocks[best[0]][0].casefold():
                hits=best
        choices = [
            (f"{stocks[x][0]} · {x}", x) for x in dict.fromkeys(kept + hits[:80])
        ]
        note = (
            "已载入保存的公司。"
            if restore and kept
            else ("还没有保存的公司。" if restore else f"找到 {len(hits)} 项。")
        )
        if cn:
            note += " 巨潮资讯目录含历史代码。"
        if (
            not restore
            and q
            and len(hits) == 1
            and hits[0] not in kept
            and len(kept) < 4
        ):
            kept.append(hits[0])
        return gr.update(choices=choices, value=kept), note + " ".join(feed.notes)

    def valid(owner, codes, feed):
        stocks = directory(owner, feed)
        if not codes or len(codes) > 4 or any(c not in stocks for c in codes):
            raise gr.Error("请先选择 1 至 4 家可用公司。")
        return {x: stocks[x][0] for x in codes}

    def remember(owner, codes):
        feed = Feeds(root)
        if codes:
            valid(owner, codes, feed)
        save(feed.personal(tab.owner(owner), market), codes or [])
        return f"已保存 {len(codes or [])} 家公司。下次点「载入我的跟踪列表」即可恢复。"

    def show(owner, codes, p, m, force=False):
        from .financial_review import banners
        from .desk import Desk
        if not codes:
            return ""
        feed = Feeds(root)
        labels = valid(owner, codes, feed)
        rows = {}
        annual = p == "年度"
        for code in labels:
            try:
                rows[code] = (
                    cn_series(code, feed.company(code, force), annual)
                    if cn
                    else us_series(tab.store.facts(int(code)), annual)
                )
            except ValueError:
                return f"<p>{escape(labels[code])} 暂无可用报表或数据源连接失败，请重试或单独选择其他公司。</p>"
        return (
            "<p>"
            + escape(" · ".join(feed.notes))
            + "</p>"
            + (banners(Desk(root),labels) if cn else "")
            + dashboard(rows, labels, annual, names.index(m), cn)
        )

    def check_events(owner, codes, scope):
        feed = Feeds(root)
        labels = valid(owner, codes, feed)
        result = {}
        lines = []
        for c in labels:
            try:
                if cn:
                    items = feed.news(c, True)
                else:
                    _, hits = sec.discover(int(c))
                    items = {
                        f.accession: (f.filed, f.form, f"{f.form} · {f.period}", f.url)
                        for f in hits
                    }
            except (RuntimeError, ValueError, KeyError):
                feed.notes.append(labels[c] + " 查询失败，请检查网络或访问配置。")
                continue
            seen = read(feed.personal(owner, market + "-" + c), [])
            result[c] = []
            for k, (day, kind, title, url) in items.items():
                if scope == "未读" and k in seen:
                    continue
                if scope not in ("全部", "未读", kind):
                    continue
                result[c].append(k)
                badge = "" if k in seen else "<b>未读</b> "
                lines.append(
                    (
                        day,
                        f"<p>{badge}{escape(day)} · {escape(labels[c])} · {escape(kind)} · "
                        f'<a href="{escape(url)}" target="_blank" rel="noopener noreferrer">{escape(title)} ↗</a></p>',
                    )
                )
        html = "<p>" + escape(" · ".join(feed.notes)) + "</p>"
        html += f"<p>本次匹配 {len(lines)} 条</p>"
        html += (
            '<div style="max-height:460px;overflow:auto">'
            + "".join(line for _, line in sorted(lines, reverse=True))
            + "</div>"
        )
        return html, dict(owner=owner, items=result)

    def acknowledge(owner, codes, snap):
        feed = Feeds(root)
        valid(owner, codes, feed)
        if (
            snap.get("owner") != owner
            or not snap.get("items")
            or not set(snap["items"]).issubset(codes)
        ):
            raise gr.Error("请先检查最新公告。")
        for c, ids in snap["items"].items():
            path = feed.personal(owner, market + "-" + c)
            save(path, list(dict.fromkeys(ids + read(path, [])))[:1000])
        return "已标记本次成功加载的公告，下次检查时将突出显示未读项目。"

    inputs = [user, chosen, period, metric]
    if cn:
        from .desk import CACHE_ERRORS, Desk
        from .peers import discover

        def suggest(owner, codes):
            if not codes:
                return gr.update(visible=False), gr.update(choices=[],value=[]), "", {}
            stocks = directory(owner, Feeds(root))
            anchor = codes[0]
            if anchor not in stocks:
                raise gr.Error("请重新选择公司")
            try:
                options, info = discover(Desk(root), anchor, stocks)
            except CACHE_ERRORS:
                options, info = [], "同行数据暂不可用，可手动添加公司。"
            options = [(label,c) for label,c in options if c not in codes]
            ids = [c for _,c in options]
            picks = [c for label,c in options if " · 同" in label][:2] if len(codes)==1 else []
            return gr.update(visible=True), gr.update(choices=options,value=picks,visible=True), info if len(codes)==1 else "<details><summary>查看主营业务与入选依据</summary>"+info+"</details>", dict(anchor=anchor,ids=ids)

        def include(owner,codes,extra,state):
            if not codes or codes[0]!=state.get("anchor") or not extra or not set(extra)<=set(state["ids"]):
                raise gr.Error("请勾选当前公司的候选同行。")
            codes = list(dict.fromkeys([*codes,*extra]))
            if len(codes)>4:
                raise gr.Error("最多对比 4 家，请减少勾选数量。")
            labels = valid(owner,codes,Feeds(root))
            return gr.update(choices=[(f"{n} · {c}",c) for c,n in labels.items()],value=codes)

        chosen.change(suggest,[user,chosen],[peer_group,peer_choices,peer_info,peer_state],trigger_mode="always_last")
        add_peers.click(include,[user,chosen,peer_choices,peer_state],chosen)
        reset_peers.click(lambda codes: gr.update(value=(codes or [])[:1]),chosen,chosen)

        def apply_screen(owner, codes, end, r, p, d, positive):
            if end not in ends or any(
                x is None or not Decimal(str(x)).is_finite() for x in (r, p, d)
            ) or d < 0:
                raise gr.Error("请选择报告期并填写有效门槛，资产负债率上限不能为负。")
            feed = Feeds(root)
            labels = valid(owner, codes, feed)
            return screen.render(feed, labels, end, r, p, d, positive)

        filters = [chosen, cutoff, sales, profit, debt, cash]
        run_screen.click(apply_screen, [user, *filters], result)
        gr.on([field.change for field in filters], lambda: "", outputs=result)
    gr.on([search.click, query.submit], lookup, [user, query, chosen], [chosen, status])
    load.click(lambda u: lookup(u, "", [], True), user, [chosen, status])
    track.click(remember, [user, chosen], status)
    chosen.change(lambda: ("", "", {}), outputs=[body, events, snapshot]).success(
        show, inputs, body, trigger_mode="always_last"
    )
    gr.on(
        [go.click, period.change, metric.change],
        show,
        inputs,
        body,
        trigger_mode="always_last",
    )
    update.click(lambda u, c, p, m: show(u, c, p, m, True), inputs, body)
    category.change(lambda: ("", {}), outputs=[events, snapshot])
    refresh.click(check_events, [user, chosen, category], [events, snapshot])
    mark.click(acknowledge, [user, chosen, snapshot], events)
