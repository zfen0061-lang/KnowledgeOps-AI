"""Fast A-share answers from period-matched figures, without a PDF or LLM."""

import re
from datetime import date
from decimal import Decimal
from html import escape

from .markets import CN, ENDS, cn_series

INTENT = re.compile(
    r"财报|业绩|年报|季报|半年报|中报|年度报告|季度报告|营收|营业收入|净利润|现金流|盈利|财务"
)
CODES = re.compile(r"(?<!\d)\d{6}(?!\d)")


def resolve(query, stocks):
    # Prefer the longest matching company name. Never pick between multiple issuers.
    text = query.upper()
    ids = set(CODES.findall(text))
    names = [
        (code, name.upper().strip())
        for code, (name, _) in stocks.items()
        if len(name.strip()) >= 2 and name.upper().strip() in text
    ]
    matches = {
        code
        for code, name in names
        if not any(name in other and name != other for _, other in names)
    }
    # If two different tickers share a name, an explicit code wins.
    if ids and len({stocks[c][0] for c in matches})==1 and any(c[:6] in ids for c in matches):
        matches = {c for c in matches if c[:6] in ids}
    # CNINFO retains old BSE identifiers alongside the 920 codes.
    if (
        len(matches) > 1
        and all(c.endswith(".BJ") for c in matches)
        and len({stocks[c][0] for c in matches}) == 1
    ):
        current = {c for c in matches if c.startswith("920")}
        explicit = {c for c in matches if c[:6] in ids}
        if explicit or len(current) == 1:
            matches = explicit or current
    matches.update(code for code in stocks if code[:6] in ids)
    if ids - {code[:6] for code in matches}:
        return []
    if not matches:
        term = re.sub(
            r"帮我|分析|一下|看看|最近|最新|的|怎么样|如何|查查|请|[，。？?\s]|"
            + INTENT.pattern,
            "",
            text,
        )
        if len(term) >= 2:
            matches.update(c for c, (name, _) in stocks.items() if term in name.upper())
    return sorted(matches)


def period(query, rows):
    years = set(re.findall(r"(?<!\d)20\d\d(?!\d)", query))
    if len(years) > 1 or re.search(
        "去年|前年|上一个季度|上季度|预测|预告|明年|下季度|未来", query
    ):
        return None
    ends = [
        end
        for end, pattern in zip(
            ENDS,
            (
                r"一季|1季|Q1",
                r"半年|中报|二季|2季|Q2",
                r"三季|3季|Q3",
                r"(?<!半)年报|(?<!半)年度报告|四季|4季|Q4",
            ),
        )
        if re.search(pattern, query, re.I)
    ]
    if len(ends) > 1:
        return None
    today = date.today().isoformat()
    return max(
        (
            end
            for end, (filed, _, _) in rows.items()
            if end <= filed <= today
            and (not years or end[:4] in years)
            and (not ends or end[5:] in ends)
        ),
        default=None,
    )


def describe(code, name, rows, query=""):
    end = period(query, rows)
    if not end:
        return ["未找到可核对的单一报告期。请写明年份和报告类型，例如 2025 年报。"], ""
    filed, _, values = rows[end]
    series = cn_series(code, rows, False)
    url = f"https://emweb.securities.eastmoney.com/PC_HSF10/NewFinanceAnalysis/Index?type=web&code={code[-2:]}{code[:6]}"
    quarter = ENDS.index(end[5:]) + 1
    single = bool(re.search(r"单季|环比|第?[二四]季|[24]季|Q[24]", query, re.I))

    def figures(day):
        if single:
            start = day[:5] + f"{ENDS.index(day[5:]) * 3 + 1:02}-01"
            return [series.get((start, day, i), (None,))[0] for i in range(3)]
        vals = rows.get(day, ("", "", [None] * 3))[2]
        return [Decimal(v) if v is not None else None for v in vals[:3]]

    year = int(end[:4])
    current = figures(end)
    last = figures(str(year - 1) + end[4:])
    previous = figures(f"{year - (quarter == 1)}-{ENDS[quarter - 2]}")
    scope = (
        ("单季" + ("（累计值相减）" if quarter > 1 else ""))
        if single
        else ("全年" if quarter == 4 else "年初至报告期末累计")
    )
    lines = [f"{name} · {code} ｜ 截至 {end} · {scope} · {filed} 披露"]

    def change(v, base):
        if base is None:
            return "缺少可比数据"
        if base <= 0:
            return f"基期 {base / 10**8:,.2f} 亿元，不算增速"
        return f"{(v / base - 1) * 100:+.2f}%"

    for i, v in enumerate(current):
        if v is None:
            lines.append(f"{CN[i]}：暂无可核对数据")
            continue
        line = f"{CN[i]}：{v / 10**8:,.2f} 亿元，同比 {change(v, last[i])}"
        if single:
            line += f"，环比 {change(v, previous[i])}"
        lines.append(line)
    rev, profit, cash = current
    if all(x is not None for x in (*current,*last)):
        def direction(v,base):
            return "增加" if v>base else "减少" if v<base else "持平"
        changes = "、".join(label+direction(v,base) for label,v,base in zip(("营收","归母净利润","经营现金流"),current,last))
        lines.append("与上年同期相比，"+changes+"。")
    if rev is not None and profit is not None and rev > 0:
        margin = profit / rev * 100
        tip = f"每 100 元营收对应归母净利润 {margin:.2f} 元。"
        if last[0] is not None and last[0] > 0 and last[1] is not None:
            tip += (
                f"这一比率同比变化 {margin - last[1] / last[0] * 100:+.2f} 个百分点。"
            )
        lines.append(tip)
    if profit is not None and profit > 0 and cash is not None:
        lines.append(
            "利润为正，但经营现金净流出，可核对回款和存货变化。"
            if cash < 0
            else "经营现金流为正，仍需结合回款周期和季节性判断。"
            if cash > 0
            else "经营现金流为零。"
        )
    return lines, url


def answer(query, feed, previous=None):
    if (
        not isinstance(query, str)
        or len(query) > 400
        or re.search("美股|SEC申报|10-K|10-Q", query, re.I)
    ):
        return None
    followup = previous and re.fullmatch(
        r"(那|换成|再看|还有)?.{2,14}(呢|怎么样|如何)[？?]?", query
    )
    if not INTENT.search(query) and not followup:
        return None
    try:
        stocks = feed.stocks()
        matches = resolve(query, stocks)
        if (
            not matches
            and previous in stocks
            and re.fullmatch(
                r"(那|它|这家|该公司|再看看|再看|还有|上面这家)*((20\d\d年?)?(最新|最近|单季|一季报|三季报|中报|年报|半年报|财报|营收|业绩|营业收入|归母|净利润|现金流|经营|同比|环比|增长|是多少|多少|如何|怎么样|呢|的|[？?，。\s]))+",
                query,
            )
        ):
            matches = [previous]
        if not matches and not INTENT.search(query):
            return None
        if len(matches) != 1:
            if (
                not matches
                and not CODES.search(query)
                and not re.search("A股|A 股", query)
            ):
                return None
            options = "、".join(f"{stocks[c][0]} {c[:6]}" for c in matches[:4])
            return ("请指定一家 A 股公司，可用股票简称或六位代码。" + options, "", None)
        code = matches[0]
        rows = feed.company(code)
        lines, url = describe(code, stocks[code][0], rows, query)
        lines += feed.notes
        if url and re.search("原文|PDF|链接|出处", query, re.I):
            from .china_reports import discover
            import httpx

            try:
                reports = discover(code)
                end = period(query, rows)
                matched = [
                    r
                    for r in reports.values()
                    if r["period_end"] == end and "摘要" not in r["title"]
                ]
                if matched:
                    doc = max(matched, key=lambda r: r["disclosure_date"])
                    lines.append(f"[巨潮资讯 · {doc['title']}]({doc['source_url']})")
                else:
                    lines.append("该期原文链接暂未查到。")
            except (httpx.HTTPError, ValueError, KeyError, TypeError):
                lines.append("巨潮资讯暂不可用，以下为结构化数据来源。")
        refs = ""
        if url:
            lines += [
                "[东方财富 · 财务数据]("
                + url
                + ") · 如需核对经营原因，请在「公司研究 → 财报原文与问答」查看原文。"
            ]
            refs = f'<a href="{url}" target="_blank" rel="noopener">{escape(lines[0])} · 东方财富</a>'
        return "**" + lines[0] + "**" + "\n\n" + "\n\n".join(lines[1:]), refs, code
    except (OSError, ValueError, KeyError, TypeError, ArithmeticError, IndexError):
        return "暂时无法核对财务数据，请检查公司代码或稍后重试。", "", None
