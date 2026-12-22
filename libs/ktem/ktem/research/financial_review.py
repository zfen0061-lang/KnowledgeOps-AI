"""A-share review signals. Current revisions only, never feed back into a replay."""

from datetime import datetime, date
from html import escape

import re
import json
from .desk import DATA, CACHE_ERRORS, CN_TIME, check, number, fetch
from .markets import save

COLORS = ["#687991", "#43546b", "#9a6600", "#be530b", "#bd2138"]
LEVELS = ["数据不足", "已查项暂无明显异常", "需要关注", "高度关注", "已披露重大事项"]
SOURCE = "https://emweb.securities.eastmoney.com/PC_HSF10/NewFinanceAnalysis/Index?type=web&code="


def classify(title):
    # Title matches never establish responsibility, company identity or resolution.
    if re.search("申请撤销.*风险警示", title):
        return 2, "申请撤销，尚未确认解除"
    if re.search(
        "非经营性资金占用及其他关联资金往来|日常关联交易|关联交易.*专项说明|无保留意见|向特定对象发行股票.*审核问询",
        title,
    ):
        return (1, "例行披露或审核材料，需阅读结论")
    for pattern, level, description in [
        (
            "撤销.*警示|解除.*(质押|担保|冻结)|终止调查|不予处罚|结案|消除影响",
            1,
            "解除或后续进展，核对具体事项",
        ),
        (
            "退市风险提示|可能被实施|可能.*退市|可能.*警示|事先告知|拟处罚|拟.*终止上市",
            2,
            "风险提示或拟处理，尚待确认",
        ),
        ("询问函|问询|关注函|监管函|监管工作函", 2, "监管沟通，不代表违法"),
        ("立案调查|调查通知书|立案告知书|被立案", 3, "立案或调查披露，核对主体及后续"),
        (
            "行政处罚决定书|终止上市决定|被实施退市风险警示.*停牌",
            4,
            "决定或实施公告，需核对适用主体",
        ),
        (
            "差错更正|财务报表更正|报告.*更正|业绩预告.*修正|会计调整",
            2,
            "更正或修正，请核对原始数字",
        ),
        (
            "非标|无法表示意见|保留意见|否定意见|内控.*异常|持续经营.*不确定",
            3,
            "审计与持续经营，需核对原文",
        ),
        (
            "资金占用|违规担保|逾期债务|债务逾期|重大诉讼|重大违法",
            3,
            "公告提及潜在重大事项",
        ),
        (
            "变更.*会计师事务所|改聘.*事务所|质押|诉讼|减值准备|关联交易",
            2,
            "审计、质押或经营事项，核对金额与范围",
        ),
    ]:
        if re.search(pattern, title):
            return level, description


def reports(desk, c, table):
    def read():
        raw = fetch(
            DATA,
            dict(
                reportName=table,
                columns="ALL",
                filter=f'(SECUCODE="{c}")',
                pageSize=24,
                sortColumns="REPORT_DATE",
                sortTypes=-1,
            ),
        )["result"]["data"]
        return collect(raw, c, datetime.now(CN_TIME).date().isoformat())

    key = "review-v5-" + table + "-" + c
    return desk.cached(key, 21600, read)


def collect(raw, code, today):
    out = {}
    for row in raw:
        if row.get("SECUCODE") != code or row.get("CURRENCY", "CNY") != "CNY":
            continue
        end = row["REPORT_DATE"][:10]
        filed = (row.get("NOTICE_DATE") or "")[:10]
        if not end <= filed <= today or end[5:] not in (
            "03-31",
            "06-30",
            "09-30",
            "12-31",
        ):
            continue

        def version(r):
            return (r["NOTICE_DATE"], r.get("UPDATE_DATE") or "")

        if end in out and version(out[end]) == version(row) and out[end] != row:
            raise ValueError("同版本数据冲突")
        if end not in out or version(row) > version(out[end]):
            out[end] = row
    if not out:
        raise ValueError("没有对应报告")
    return out


def evaluate(main, balances, events, today):
    flags = []
    missing = []

    def add(level, name, reason, day, link=""):
        flags.append(dict(level=level, name=name, reason=reason, date=day, url=link))

    for notice, _, title, url in sorted(events, reverse=True):
        if (
            notice > today
            or (date.fromisoformat(today) - date.fromisoformat(notice)).days > 365
        ):
            continue
        rule = classify(title)
        if rule:
            add(rule[0], rule[1], title, notice, url)
    if not events:
        missing.append("公告")
    # Do not use a later filing to complete an earlier check.
    main, balances = [
        {
            day: row
            for day, row in table.items()
            if day <= today and (row.get("NOTICE_DATE") or day)[:10] <= today
        }
        for table in (main, balances)
    ]
    if not main:
        return flags, missing + ["财报"], {}
    end = max(main)
    former = str(int(end[:4]) - 1) + end[4:]
    row = main[end]
    bal = balances.get(end, {})
    industry = bal.get("INDUSTRY_NAME") or row.get("ORG_TYPE", "")
    if not bal:
        missing.append("同季资产负债表")
    if former not in main:
        missing.append("上年同期")
    if (date.fromisoformat(today) - date.fromisoformat(end)).days > 185:
        missing.append("近期财报")
    basic = dict(
        period=end,
        notice=row["NOTICE_DATE"][:10],
        industry=industry,
        revision=(row.get("UPDATE_DATE") or "")[:10],
    )
    finance = re.search("银行|证券|保险|金融|地产|信托|多元金融", industry) or row.get(
        "ORG_TYPE"
    ) not in ("通用", "一般企业")
    if finance or not industry or industry == "通用":
        return flags, missing + ["特殊行业或类型不明，常规工商企业规则不适用"], basic

    def val(field, when=end):
        value = main.get(when, {}).get(field)
        return number(balances.get(when, {}).get(field) if value is None else value)

    def growth(k):
        a, b = val(k), val(k, former)
        if a is None or b is None or b <= 0:
            return None
        return (a / b - 1) * 100

    rev = growth("OPERATE_INCOME_PK")
    checks = basic["checks"] = []

    def check_item(name, value, rule, hit, unit="%", precision=1):
        checks.append(
            dict(
                name=name,
                value="—" if value is None else f"{value:.{precision}f}{unit}",
                rule=rule,
                status="不可比" if value is None else "需核对" if hit else "未触发",
            )
        )

    if rev is None:
        missing.append("可比营收")
    for field, title in (("ACCOUNTS_RECE", "应收账款"), ("INVENTORY", "存货")):
        g = growth(field)
        gap = g - rev if g is not None and rev is not None else None
        check_item(
            title + "增速减营收增速",
            gap,
            "超过 20 个百分点",
            gap is not None and gap > 20,
            " 个百分点",
        )
        if g is None:
            missing.append(title + "同比")
        elif rev is not None and g > rev + 20:
            add(
                2,
                title + "增长快于营收",
                f"上年同期 {val(field, former) / 1e8:.2f} 亿，本期 {val(field) / 1e8:.2f} 亿。同比 {g:+.1f}% − 营收同比 {rev:+.1f}% > 20 个百分点，核对回款或去库存。",
                end,
            )
    profit, cash, core = map(
        val, ("PARENTNETPROFIT", "NETCASH_OPERATE_PK", "KCFJCXSYJLR")
    )
    conversion = cash / profit if profit and profit > 0 and cash is not None else None
    dependence = (
        (profit - core) / profit if profit and profit > 0 and core is not None else None
    )
    check_item(
        "经营现金流 ÷ 归母净利",
        conversion,
        "低于 0.5",
        conversion is not None and conversion < 0.5,
        " 倍",
        2,
    )
    check_item(
        "非经常损益占归母净利",
        dependence * 100 if dependence is not None else None,
        "超过 30%",
        dependence is not None and dependence > 0.3,
    )
    if core is None:
        missing.append("扣非归母净利")
    if profit is None or cash is None:
        missing.append("盈利质量")
    elif profit > 0:
        ratio = cash / profit
        basic.update(conversion=ratio)
        if ratio < 0.5:
            add(
                3 if cash < 0 else 2,
                "经营现金与盈利背离",
                f"累计经营现金流 {cash / 1e8:.2f} 亿 ÷ 归母净利 {profit / 1e8:.2f} 亿 = {ratio:.2f}，低于 0.5。两者合并口径不同，需检查季节性。",
                end,
            )
    if dependence is not None and dependence > 0.3:
        add(
            2,
            "盈利依赖非经常项目",
            f"（归母净利 − 扣非归母）÷ 归母净利 = {dependence:.1%}，超过 30%。核对补助、处置收益等明细。",
            end,
        )
    if profit is not None and profit < 0:
        add(2, "累计亏损", f"归母净利润 {profit / 1e8:.2f} 亿元，低于零。", end)
    if (
        core is not None
        and growth("KCFJCXSYJLR") is not None
        and growth("KCFJCXSYJLR") < -30
    ):
        add(
            2,
            "扣非利润下滑",
            f"累计扣非净利润同比 {growth('KCFJCXSYJLR'):+.1f}%，降幅超过 30%。",
            end,
        )
    dates = sorted(main, reverse=True)

    def quarter(d):
        m = int(d[5:7])
        a = val("NETCASH_OPERATE_PK", d)
        if m == 3:
            return a
        b = val("NETCASH_OPERATE_PK", d[:5] + {6: "03-31", 9: "06-30", 12: "09-30"}[m])
        if a is not None and b is not None:
            return a - b

    q = [quarter(d) for d in dates[:3]]
    seq = [int(d[:4]) * 4 + int(d[5:7]) // 3 for d in dates[:3]]
    if (
        len(q) == 3
        and seq == list(range(seq[0], seq[0] - 3, -1))
        and all(v is not None and v < 0 for v in q)
    ):
        add(
            3,
            "连续三个季度经营现金流为负",
            "累计数相减还原单季，近期在前（亿元） "
            + " / ".join(f"{x / 1e8:.2f}" for x in q),
            end,
        )
    for k, title in (("YSZKZZL", "应收周转率"), ("CHZZL", "存货周转率")):
        if growth(k) is not None and growth(k) < -25:
            add(
                2,
                title + "下降",
                f"上年同期 {val(k, former):.2f} 次 → 本期 {val(k):.2f} 次，降幅超过 25%。",
                end,
            )
    debt, liquid, assets, money, short = map(
        val, ("ZCFZL", "LD", "TOTAL_ASSETS", "MONETARYFUNDS", "SHORT_LOAN")
    )
    check_item("资产负债率", debt, "超过 75%", debt is not None and debt > 75)
    check_item(
        "流动比率", liquid, "低于 1", liquid is not None and liquid < 1, " 倍", 2
    )
    if debt is None or liquid is None:
        missing.append("偿债指标不完整")
    margin, prior_margin = val("XSMLL"), val("XSMLL", former)
    delta = (
        margin - prior_margin
        if margin is not None and prior_margin is not None
        else None
    )
    check_item(
        "毛利率同比变化",
        delta,
        "下降超过 5 个百分点",
        delta is not None and delta < -5,
        " 个百分点",
    )
    if delta is not None and delta < -5:
        add(
            2,
            "毛利率同比下降",
            f"上年同期 {prior_margin:.1f}% → 本期 {margin:.1f}%。核对原材料成本、售价及产品结构变化。",
            end,
        )
    elif delta is None:
        missing.append("可比毛利率")
    if debt is not None and debt > 75:
        add(2, "负债率偏高", f"总负债 ÷ 总资产 = {debt:.1f}%，超过 75%。", end)
    if liquid is not None and liquid < 1:
        add(2, "短债覆盖待核实", f"流动资产 ÷ 流动负债 = {liquid:.2f}，低于 1。", end)
    if assets and assets > 0 and money and short and min(money, short) / assets > 0.15:
        add(
            2,
            "货币资金和短借占比较高",
            f"货币资金 / 总资产 {money / assets:.1%}，短期借款 / 总资产 {short / assets:.1%}，均超过 15%。",
            end,
        )
    basic["history"] = [
        [
            d,
            val("OPERATE_INCOME_PK", d),
            val("PARENTNETPROFIT", d),
            val("NETCASH_OPERATE_PK", d),
            val("XSMLL", d),
        ]
        for d in dates
        if d[5:] == end[5:]
    ][:5]
    return flags, missing, basic


def quote_check(desk, code):
    from .desk import secid, parse_bars
    from .lab import bar_day

    def check_prices():
        q = desk.quote(code)
        if q["stamp"][11:16] < "15:00":
            raise ValueError("未收盘")
        try:
            data = fetch(
                "https://push2his.eastmoney.com/api/qt/stock/kline/get",
                dict(
                    secid=secid(code),
                    klt=101,
                    fqt=0,
                    end=20500101,
                    lmt=5,
                    fields1="f1,f2,f3,f4,f5",
                    fields2="f51,f52,f53,f54,f55,f56,f57,f58",
                ),
            )["data"]
            b = parse_bars(data, code)[-1]
            provider, stamp, value = "东方财富", bar_day(b), b["close"]
        except CACHE_ERRORS:
            import httpx
            from .desk import symbol

            sym = symbol(code)
            page = httpx.get(
                "https://hq.sinajs.cn/list=" + sym,
                headers={"Referer": "https://finance.sina.com.cn/"},
                timeout=5,
            )
            page.raise_for_status()
            parts = page.content.decode("gb18030", "replace").split(",")
            if (
                not parts[0].startswith("var hq_str_" + sym + "=")
                or parts[31] < "15:00"
            ):
                raise ValueError("未收盘或代码错误")
            provider, stamp, value = "新浪", parts[30], number(parts[3])
        if q["stamp"][:10] != stamp or not value or value <= 0:
            raise ValueError("日期不一致")
        status = "渠道一致" if abs(q["price"] - value) < 0.005 else "来源冲突，暂停引用"
        return f"{stamp} 不复权收盘（元）· 腾讯 {q['price']} / {provider} {value} · {status}，可能同源"

    try:
        return desk.cached("cross-close-" + code, 900, check_prices)
    except CACHE_ERRORS:
        return "收盘价独立渠道缺失或日期不一致，未确认"


def review(desk, code):
    check(code)
    from .china_reports import discover

    now = datetime.now(CN_TIME)
    today = now.date().isoformat()

    def get(name):
        if name == "news":
            return name, list(desk.feed.news(code).values())
        if name == "documents":
            return name, desk.cached(
                "review-documents-" + code, 21600, lambda: discover(code)
            )
        return name, reports(desk, code, name)

    data = dict(
        desk.many(
            [
                "news",
                "documents",
                "RPT_DMSK_FN_BALANCE",
                "RPT_F10_FINANCE_MAINFINADATA",
            ],
            get,
        )
    )
    main = data.get("RPT_F10_FINANCE_MAINFINADATA", {})
    events = data.get("news", [])
    flags, missing, info = evaluate(
        main, data.get("RPT_DMSK_FN_BALANCE", {}), events, today
    )
    quality = "单一来源 · 东方财富（多张表不构成独立验证）"
    if not main:
        quality = "数据缺失"
    if desk.notes or desk.feed.notes:
        quality += " · 部分数据未更新或缺失"
    if info.get("period"):
        path = desk.root / ("pool-" + info["period"] + ".json")
        if path.exists():
            try:
                pool = json.loads(path.read_text(encoding="utf8"))
                current = next((p for p in pool if p[0] == code), None)
                peers = [
                    p[4]
                    for p in pool
                    if current
                    and p[0] != code
                    and p[2] == current[2]
                    and p[4] is not None
                    and p[3] <= today
                ]
                if (
                    current
                    and current[4] is not None
                    and len(peers) >= 8
                    and current[2] != "未分类"
                ):
                    from statistics import median

                    rank = sum(x <= current[4] for x in peers) / len(peers)
                    info["peer"] = (
                        f"同报告期总营收同比 {current[4]:+.1f}% · {current[2]} 其他 {len(peers)} 家中位数 {median(peers):+.1f}% · 分位 {rank:.0%}（缓存截面）"
                    )
            except CACHE_ERRORS:
                pass
    flags.sort(key=lambda f: (f["level"], f["date"]), reverse=True)
    level = max((f["level"] for f in flags), default=1)
    if level < 2 and missing:
        level = 0
    # Cache first observation separately from filing dates, never backdate it.
    path = desk.root / ("review-history-" + code + ".json")
    from .desk import LOCKS

    with LOCKS[hash(path) % len(LOCKS)]:
        history = json.loads(path.read_text(encoding="utf8")) if path.exists() else {}
        for f in flags:
            key = f["url"] or f["name"] + f["date"]
            f["first"] = history.setdefault(key, now.isoformat(timespec="minutes"))
        if flags:
            save(path, history)
    ref = SOURCE + code[-2:] + code[:6]
    return dict(
        level=level,
        label=LEVELS[level],
        code=code,
        flags=flags,
        missing=missing,
        info=info,
        checked=now.isoformat(timespec="minutes"),
        source=ref,
        quality=quality,
        documents=list(data.get("documents", {}).values())[:6],
        events=sorted(events, reverse=True)[:4],
    )


def render(r, name):
    def link(url, text):
        if not isinstance(url, str) or not url.startswith(
            (
                "https://data.eastmoney.com/",
                "https://emweb.securities.eastmoney.com/",
                "https://static.cninfo.com.cn/",
            )
        ):
            return escape(text)
        return (
            '<a target="_blank" rel="noopener noreferrer" href="'
            + escape(url)
            + '">'
            + escape(text)
            + " ↗</a>"
        )

    i = r["info"]
    body = [
        f'<details class="ko-review" style="border-left:4px solid {COLORS[r["level"]]};padding:10px 14px;margin:10px 0;background:#f8fafc"><summary style="cursor:pointer;color:{COLORS[r["level"]]}"><b>⚠ {escape(name)} · {r["label"]}</b>　{escape(i.get("period", ""))} · 展开核对</summary>'
    ]
    body.append("<p>" + escape(r["quality"] + " · 检查时间 " + r["checked"]) + "</p>")
    if i:
        body.append(
            "<p>"
            + escape(
                i["industry"]
                + " · 公告日 "
                + i["notice"]
                + " · 数据版本 "
                + (i["revision"] or "未知")
            )
            + "</p>"
        )
    if r["missing"]:
        body.append("<p>未覆盖　" + escape("、".join(r["missing"])) + "</p>")
    if i.get("peer"):
        body.append("<p>" + escape(i["peer"]) + "</p>")
    if i.get("checks"):
        checks = i["checks"]
        hits = sum(x["status"] == "需核对" for x in checks)
        valid = sum(x["status"] != "不可比" for x in checks)
        body.append(
            f"<h4>财务体检 · 核心指标 {valid}/{len(checks)} 项可比，{hits} 项需核对</h4>"
            "<div style='overflow:auto'><table><thead><tr><th>指标</th><th>当期结果</th>"
            "<th>关注条件</th><th>状态</th></tr></thead><tbody>"
        )
        for x in checks:
            color = {"需核对": COLORS[3], "不可比": COLORS[0]}.get(
                x["status"], COLORS[1]
            )
            body.append(
                "<tr>"
                + "".join(
                    "<td>" + escape(x[k]) + "</td>" for k in ("name", "value", "rule")
                )
                + f'<td style="color:{color}">{escape(x["status"])}</td></tr>'
            )
        body.append(
            "</tbody></table></div><small>同比对照上年同期。净利非正时不计算以净利为分母的两项比率。阈值为研究假设，按未舍入值判断。公告线索与其他检查另列。</small>"
        )
    for f in r["flags"][:20]:
        body.append(
            f'<p><b style="color:{COLORS[f["level"]]}">{escape(f["date"])} · {escape(f["name"])}</b>　{escape(f["reason"])}　'
            + link(f["url"] or r["source"], "查证")
            + "<br><small>本机首次发现 "
            + escape(f["first"])
            + " · 后续状态须查原公告</small></p>"
        )
    body.append(
        "<small>仅筛查所取最近公告标题及最新修订财务数据。问询、调查、指标偏离均不代表违法；标题可能涉及股东或子公司。阈值未校准，不能判断造假、ST 或退市。</small>"
    )
    if i.get("history"):
        body.append(
            "<h4>历年同期 · 年初累计（亿元）</h4><div style='overflow:auto'><table><tr><th>报告期</th><th>营业收入</th><th>归母净利</th><th>经营现金流</th><th>毛利率</th></tr>"
        )
        for day, *values in i["history"]:
            body.append(
                "<tr><td>"
                + escape(day)
                + "</td>"
                + "".join(
                    "<td>"
                    + (
                        "—"
                        if v is None
                        else f"{v:.1f}%"
                        if j == 3
                        else f"{v / 1e8:.2f}"
                    )
                    + "</td>"
                    for j, v in enumerate(values)
                )
                + "</tr>"
            )
        body.append("</table></div>")
    body.append(
        "<p>"
        + link(r["source"], "财务数据")
        + "　"
        + "　".join(
            link(d.get("source_url"), d.get("title", "定期报告"))
            for d in r["documents"][:3]
        )
        + "</p>"
    )
    return "".join(body) + "</details>"


def banners(desk, labels):
    def one(c):
        try:
            return render(review(desk, c), labels[c])
        except CACHE_ERRORS:
            return "<p>⚠ " + escape(labels[c]) + " · 风险数据不足</p>"

    return "".join(desk.many(list(labels), one))


def extract_revenue(text, period):
    if not period.endswith(("03-31", "09-30")):
        return None
    compact = re.sub(r"\s+", " ", text)
    match = re.search(r"营业收入\s*(?:（元）|\(元\))?\s+([\d,]+\.\d\d)(?!\d)", compact)
    if not match:
        return None
    header = compact[max(0, match.start() - 320) : match.start()]
    if re.search("万元|千元|百万元", header) or not (
        ("单位" in header and "元" in header) or "元" in match[0]
    ):
        return None
    if period.endswith("09-30"):
        if not re.search("年初至报告期末", header.replace(" ", "")):
            return None
        rest = re.match(
            r"\s+[+\-−]?\d+(?:\.\d+)?%?\s+([\d,]+\.\d\d)(?!\d)", compact[match.end() :]
        )
        if not rest:
            return None
        match = rest
    return float(match[1].replace(",", ""))


def verify_pdf(desk, r):
    import tempfile
    from pathlib import Path
    from .china_reports import download

    i = r["info"]
    for doc in r["documents"]:
        if not i.get("history") or doc.get("period_end") != i["period"]:
            continue
        if (
            doc.get("stock_code") != r["code"][:6]
            or doc.get("disclosure_date") != i["notice"]
        ):
            continue

        def extract():
            import fitz

            with tempfile.TemporaryDirectory() as folder:
                p = Path(folder) / "public.pdf"
                download(doc, p)
                with fitz.open(p) as pdf:
                    for page in range(min(len(pdf), 6)):
                        value = extract_revenue(pdf[page].get_text(), i["period"])
                        if value is not None:
                            return [value, page + 1]
            raise ValueError("未识别可比表头")

        try:
            reported, page = desk.cached(
                "verify-v5-" + doc["announcement_id"], 86400, extract
            )
            raw = i["history"][0][1]
            if raw is None:
                break
            return (
                (
                    "原文核对一致"
                    if abs(raw - reported) < 0.005
                    else "来源冲突 · 不合并，请查看原文"
                )
                + f"　累计营业收入 · 巨潮原文第 {page} 页 {reported:,.2f} 元 / 东方财富 {raw:,.2f} 元。"
            )
        except (ImportError, RuntimeError, *CACHE_ERRORS):
            break
    return "没有核实到同日、同单位、同期间的原文数字，仅供单源参考。"


def company_report(desk, code, name, r):
    from .peers import discover, profile
    from .brief import describe
    from .desk import default_end

    def section(name):
        if name == "brief":
            return name, describe(
                code, desk.feed.stocks()[code][0], desk.feed.company(code)
            )[0]
        if name == "business":
            return name, profile(desk, code)["desc"]
        if name == "peers":
            return name, discover(desk, code, desk.feed.stocks())
        if name == "holders":
            return name, desk.holders(code, default_end())
        if name == "check":
            return name, verify_pdf(desk, r)
        return name, quote_check(desk, code)

    parts = dict(
        desk.many(["brief", "business", "peers", "holders", "check", "price"], section)
    )
    body = [
        "<article id='v5-report'><h3>" + escape(name + " · " + code) + " 研究简报</h3>",
        render(r, name).replace("<details ", "<details open ", 1),
    ]
    body.append(
        "<h4>一分钟看懂</h4><p>"
        + escape("　".join(parts.get("brief", ["财务摘要缺失"])))
        + "</p>"
    )
    body.append(
        "<p>"
        + escape(parts.get("check", "未核对原文"))
        + "</p><p>"
        + escape(parts.get("price", "未核对收盘价"))
        + "</p>"
    )
    body.append(
        "<h4>主营与同业</h4><p>" + escape(parts.get("business", "缺主营说明")) + "</p>"
    )
    options, info = parts.get("peers", ([], "暂无同行"))
    body.append(info)
    if options:
        try:
            rows = {p[0]: p for p in desk.pool(default_end())}
            values = []
            for c in [code] + [c for _, c in options]:
                row = rows.get(c)
                if row and row[9] is not None and row[8] is not None:
                    values.append(
                        f"{escape(row[1])}　{row[9] / 1e8:.2f} / {row[8] / 1e8:.2f}"
                    )
            if values:
                body.append(
                    "<h4>"
                    + default_end()
                    + " 累计总营收 / 归母净利（亿元）</h4><p>"
                    + "　·　".join(values)
                    + "</p>"
                )
        except CACHE_ERRORS:
            pass
    body.append("<h4>十大流通股东 · 东方财富（股）</h4>")
    holders = parts.get("holders", [])
    if holders:
        end = max(row[6] for row in holders)
        for row in holders:
            if row[6] == end and row[3] is not None:
                body.append(
                    "<p>"
                    + escape(
                        end
                        + "　"
                        + row[2]
                        + f" {row[3]:,.0f}　变动 "
                        + str(row[5] or "待核对")
                    )
                    + "</p>"
                )
    else:
        body.append("<p>暂无可核实披露</p>")
    body.append("<h4>近期公告</h4>")
    for day, _, title, url in r["events"]:
        if url.startswith("https://data.eastmoney.com/"):
            body.append(
                '<p><a target="_blank" rel="noopener" href="'
                + escape(url)
                + '">'
                + escape(day + "　" + title)
                + " ↗</a></p>"
            )
    body.append(
        "<small>业绩为最新可得版本，公告只覆盖有限条目，未上榜不代表清仓。公司业务来自东方财富 F10，不推断供货关系。仅供研究。</small></article>"
    )
    return "".join(body)
