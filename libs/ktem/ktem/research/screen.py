"""Deterministic A-share screening on comparable YTD disclosures."""

from datetime import date
from decimal import Decimal
from html import escape

from .markets import ENDS


def periods(today):
    return [
        f"{year}-{suffix}"
        for year in range(today.year, today.year - 3, -1)
        for suffix in reversed(ENDS)
        if date.fromisoformat(f"{year}-{suffix}") < today
    ]


def evaluate(rows, end, revenue_min, profit_min, debt_max, cash_positive):
    previous = str(int(end[:4]) - 1) + end[4:]

    def get(period, index):
        if period not in rows or len(rows[period][2]) <= index:
            return None
        value = rows[period][2][index]
        if value is None:
            return None
        number = Decimal(str(value))
        return number if number.is_finite() else None

    checks = []
    for i, (name, threshold) in enumerate(
        [("营收同比", revenue_min), ("归母净利润同比", profit_min)]
    ):
        current, base = get(end, i), get(previous, i)
        if current is None or base is None:
            checks.append((None, name + "缺本期或上年同期值"))
        elif base <= 0:
            checks.append((None, name + "基期非正，单独核查"))
        else:
            rate = (current - base) * 100 / base
            checks.append(
                (
                    rate >= Decimal(str(threshold)),
                    f"{name} {rate:+.2f}%（最低 {threshold}%）",
                )
            )
    debt = get(end, 4)
    checks.append(
        (None, "缺资产负债率")
        if debt is None
        else (
            debt <= Decimal(str(debt_max)),
            f"资产负债率 {debt:.2f}%（最高 {debt_max}%）",
        )
    )
    if cash_positive:
        cash = get(end, 2)
        checks.append(
            (None, "缺经营现金流")
            if cash is None
            else (cash > 0, f"经营现金流 {cash:,.2f} 元（须为正）")
        )
    flags = [flag for flag, _ in checks]
    status = "未通过" if False in flags else "待核实" if None in flags else "通过"
    return status, checks


def render(feed, labels, end, *criteria):
    sections = []
    hits = 0
    for code, name in labels.items():
        title = escape(f"{name} · {code}")
        try:
            rows = feed.company(code)
            status, checks = evaluate(rows, end, *criteria)
        except (ValueError, ArithmeticError, OSError):
            sections.append(f"<p>{title} · 待核实，财务数据暂不可用</p>")
            continue
        hits += status == "通过"
        marks = {True: "符合", False: "未达标", None: "待核实"}
        lines = "".join(
            f"<li>{marks[flag]} · {escape(detail)}</li>" for flag, detail in checks
        )
        filed = escape(rows[end][0]) if end in rows else "缺本期报告"
        url = "https://emweb.securities.eastmoney.com/PC_HSF10/NewFinanceAnalysis/Index?type=web&code="
        sections.append(
            f"<p><strong>{title} · {status}</strong>　{filed}　"
            f'<a href="{url}{code[-2:]}{code[:6]}" target="_blank" rel="noopener">东方财富财务分析</a>'
            f"</p><ul>{lines}</ul>"
        )
    notes = escape(" · ".join(feed.notes))
    return (
        f"<p><strong>{end} · {hits} / {len(labels)} 家通过</strong>　{notes}</p>"
        + "<hr>".join(sections)
    )
