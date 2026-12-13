"""Compact, period-aligned presentation of SEC financial comparisons."""

from decimal import Decimal
from html import escape

from .financials import METRIC_LABELS_ZH

CORE = ("Revenue", "Net income", "Operating cash flow")


def amount(value):
    if 0 < abs(value) < 1_000_000:
        return f"{value:,} 美元"
    return f"{Decimal(value) / 100_000_000:,.2f} 亿美元"


def change(row, key):
    rate = row[key]
    if rate is not None:
        return f"{rate:+.2f}%"
    prior = row["prior_year" if key == "yoy" else "previous"]
    if not prior:
        return "缺可比数据"
    current = row["current"].value
    if row["metric"] == "Net income" and prior.value < 0:
        if current > 0:
            return "扭亏为盈"
        if current == 0:
            return "盈亏平衡"
        if current == prior.value:
            return "亏损持平"
        return "亏损收窄" if current > prior.value else "亏损扩大"
    return "基期为零" if prior.value == 0 else "基期为负"


def overview_html(metrics, annual=False):
    rows = [row for row in metrics if row["metric"] in CORE]
    label = "年度" if annual else "单季"
    if not rows:
        return f"<p>暂无{label}业绩。可刷新 SEC 财务数据或切换报告周期。</p>"

    # Avoid filling gaps in the newest period with older or differently scoped figures.
    end = max(row["current"].end for row in rows)
    recent = [row for row in rows if row["current"].end == end]
    anchor = next((row for row in recent if row["metric"] == "Revenue"), recent[0])
    start = anchor["current"].start
    aligned = {row["metric"]: row for row in recent if row["current"].start == start}
    cards = []
    for metric in CORE:
        title = METRIC_LABELS_ZH[metric]
        row = aligned.get(metric)
        if not row:
            cards.append(f"<div>{title}<h3>本期暂无数据</h3></div>")
            continue
        period = row["current"]
        origin = "披露值" if period.origin == "reported" else "差额推算"
        details = [f"本期 · {period.value:,} 美元"]
        changes = [("同比", "yoy", "prior_year")]
        if not annual:
            changes.append(("环比", "qoq", "previous"))
        links = {}
        comparisons = []
        for name, key, reference in changes:
            comparisons.append(f"{name} {change(row, key)}")
            prior = row[reference]
            if prior:
                details.append(f"{name}基期 · {prior.end} · {prior.value:,} 美元")
        for source_period in (period, row["prior_year"], row["previous"]):
            if source_period:
                for fact in source_period.inputs:
                    links[fact.source] = fact.accession
        details.extend(
            f'<a href="{escape(url)}" target="_blank" rel="noopener noreferrer">'
            f'SEC · {escape(accession)}</a>' for url, accession in links.items()
        )
        cards.append(
            f'<div class="ko-company">{title}<h3>{amount(period.value)}</h3>'
            f"<strong>{comparisons[0]}</strong>"
            + (f"<div>{comparisons[1]}</div>" if not annual else "")
            + f"<details><summary>{origin} · 查来源</summary>"
            + "<br>".join(details)
            + "</details></div>"
        )
    return (
        f"<p>{label} · {start} 至 {end}</p>"
        '<div style="display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,'
        '195px),1fr));gap:16px;margin:12px 0;overflow-wrap:anywhere">'
        + "".join(cards)
        + "</div>"
    )
