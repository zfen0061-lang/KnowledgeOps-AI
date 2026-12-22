"""Filter candidates by directory, admit only documented equity ETF benchmarks."""

from datetime import datetime
import json
import re
import time
from html import unescape
import httpx
from .desk import CN_TIME, CACHE_ERRORS
from .markets import save

TARGETS = {
    "创业板": ("创业板指数", "创业板指数(价格)", "创业板指", "创业板100指数"),
    "创业板50": ("创业板50指数",),
    "科创板": ("上证科创板50成份指数", "上证科创板50成分指数"),
    "科创100": ("上证科创板100指数",),
    "科创200": ("上证科创板200指数",),
    "沪深300": ("沪深300指数",),
    "中证500": ("中证500指数",),
    "中证1000": ("中证1000指数",),
    "中证2000": ("中证2000指数",),
    "上证50": ("上证50指数",),
    "中证A500": ("中证A500指数",),
    "中证A50": ("中证A50指数",),
    "双创50": ("中证科创创业50指数",),
}
URL = "https://fundf10.eastmoney.com/jbgk_{}.html"
DIRECTORY = "https://fund.eastmoney.com/js/fundcode_search.js"


def parse(code, html):
    def field(title):
        match = re.search(
            r"<th[^>]*>\s*" + title + r"\s*</th>\s*<td[^>]*>(.*?)</td>", html, re.S
        )
        if not match:
            raise ValueError(title)
        return unescape(re.sub("<[^>]*>", "", match[1])).strip()

    name = field("基金全称")
    if (
        not field("基金代码").startswith(code)
        or "交易型开放式" not in name
        or re.search("联接|增强|债券|货币|QDII", name)
    ):
        return None
    target = field("跟踪标的").replace(" ", "")
    group = next((g for g, values in TARGETS.items() if target in values), None)
    inception = (
        datetime.strptime(field("成立日期/规模").split()[0], "%Y年%m月%d日")
        .date()
        .isoformat()
    )
    return dict(
        group=group,
        target=target,
        manager=field("基金管理人"),
        name=field("基金简称"),
        full=name,
        listed=inception,
        source=URL.format(code),
    )


def refresh(root):
    root.mkdir(exist_ok=True, parents=True)
    dest = root / "etf-directory-v5.json"
    with httpx.Client(
        timeout=10, headers={"Referer": "https://fund.eastmoney.com/"}
    ) as client:
        r = client.get(DIRECTORY)
        r.raise_for_status()
        rows = json.loads(r.text[r.text.index("[") : r.text.rindex("]") + 1])
        codes = {
            c
            for c, _, n, t, *_ in rows
            if re.fullmatch(r"[15]\d{5}", c)
            and "ETF" in n
            and "股票" in t
            and not re.search("增强|联接", n)
            and re.search("创业板|科创|双创|300|500|1000|2000|50ETF|A50", n)
        }
        if not codes:
            raise ValueError("基金清单为空")
        data = dict(
            asof=datetime.now(CN_TIME).isoformat(timespec="minutes"),
            candidates=len(codes),
            funds={},
            failed=[],
            unmapped=[],
        )
        for c in sorted(codes):
            try:
                path = root / ("profile-" + c + ".json")
                if path.exists() and time.time() - path.stat().st_mtime < 86400 * 7:
                    item = json.loads(path.read_text(encoding="utf8"))
                else:
                    time.sleep(0.27)
                    page = client.get(URL.format(c))
                    page.raise_for_status()
                    item = parse(c, page.text)
                    if item:
                        save(path, item)
                if item:
                    item["group"] = next(
                        (g for g, v in TARGETS.items() if item["target"] in v), None
                    )
                if item and item["group"]:
                    data["funds"][c + (".SH" if c.startswith("5") else ".SZ")] = item
                elif item:
                    data["unmapped"].append(item["target"])
            except CACHE_ERRORS:
                data["failed"].append(c)
        if not data["funds"]:
            raise ValueError("没有核实到指数样本")
        if dest.exists():
            old = json.loads(dest.read_text(encoding="utf8"))
            save(root / ("directory-" + old["asof"][:10] + ".json"), old)
            if data["failed"] and len(old["funds"]) > len(data["funds"]):
                save(root / "directory-partial.json", data)
                raise ValueError("目录刷新不完整，已保留上次结果")
        save(dest, data)
        return data


def load(root):
    path = root / "etf-directory-v5.json"
    if not path.exists():
        return {}
    return json.loads(path.read_text(encoding="utf8"))


HOLDER_URL = (
    "https://stock.finance.sina.com.cn/fundInfo/view/FundInfo_JJCYR.php?symbol={}"
)


def parse_holders(code, html):
    if not re.search(r"fund_app\.code\s*=\s*'" + code[:6] + "'", html):
        raise ValueError("代码不符")
    section = html.split("tc_slt", 1)[1].split("</table>", 1)[0]
    report = re.search(r'<option[^>]*value="(\d{4}-\d{2}-\d{2})"', section)
    if not report or not report[1].endswith(("06-30", "12-31")):
        raise ValueError("报告期未知")
    day = datetime.strptime(report[1], "%Y-%m-%d").date()
    if day >= datetime.now(CN_TIME).date():
        raise ValueError("报告期异常")
    cells = re.findall(r"<td[^>]*>\s*(.*?)\s*</td>", section, re.S)
    rows = {}
    for i, name in enumerate(cells):
        if name in (
            "中央汇金投资有限责任公司",
            "中央汇金资产管理有限责任公司",
            "中国证券金融股份有限公司",
            "全国社会保障基金理事会",
        ):
            if name in rows:
                raise ValueError("重复持有人")
            shares = float(cells[i + 1].replace(",", ""))
            ratio = float(cells[i + 2].strip("%"))
            if not (shares > 0 and 0 < ratio <= 100):
                raise ValueError("持有数据异常")
            rows[name] = (shares, ratio)
    if not rows or sum(v[1] for v in rows.values()) > 100:
        raise ValueError("无可核实的持有人")
    return dict(
        code=code,
        report=report[1],
        rows=rows,
        amount=sum(v[0] for v in rows.values()),
        ratio=round(sum(v[1] for v in rows.values()), 4),
        url=HOLDER_URL.format(code[:6]),
    )


def refresh_holders(root, directory):
    path = root / "etf-holders-v5.json"
    records = json.loads(path.read_text(encoding="utf8")) if path.exists() else {}
    failed = []
    with httpx.Client(timeout=8) as client:
        for code in sorted(directory["funds"]):
            try:
                time.sleep(0.4)
                page = client.get(HOLDER_URL.format(code[:6]))
                page.raise_for_status()
                row = parse_holders(code, page.content.decode("gb18030", "replace"))
                records.setdefault(code, {})[row["report"]] = dict(
                    row, checked=datetime.now(CN_TIME).isoformat(timespec="minutes")
                )
                save(path, records)
            except CACHE_ERRORS:
                failed.append(code)
    return records, failed


def holdings(root):
    path = root / "etf-holders-v5.json"
    if not path.exists():
        return {}
    records = json.loads(path.read_text(encoding="utf8"))
    return {c: v[max(v)] for c, v in records.items() if v}


def backfill(path, group):
    from .desk import Desk, fund_scale
    from .pulse import nav
    from .lab import bar_day
    from .etf_check import supplement

    if path.name != "desk" or group not in TARGETS:
        raise ValueError("请指定 desk 缓存目录与有效指数")
    desk = Desk(path.parent)
    codes = [c for c, r in load(path)["funds"].items() if r["group"] == group]
    if not codes:
        raise ValueError("本机目录没有该组样本")
    dates = [
        bar_day(b)
        for b in desk.bars("000001.SH")
        if b["volume"] > 0 and bar_day(b) < datetime.now(CN_TIME).date().isoformat()
    ][-121:]
    supplement(desk, [dict(code=c) for c in codes], dates, {}, True)
    if any(c.endswith(".SH") for c in codes):
        for day in dates:
            try:
                if not (path / ("sse-" + day + ".json")).exists():
                    time.sleep(0.28)
                    desk.cached("sse-" + day, 43200, lambda: fund_scale(day))
            except CACHE_ERRORS:
                desk.notes.append(day + " 上交所份额缺失")
    for c in codes:
        dest = path / ("pulse-nav-" + c + ".json")
        data = json.loads(dest.read_text(encoding="utf8")) if dest.exists() else {}
        for page in range(1, 8):
            try:
                time.sleep(0.25)
                current = nav(c, page)
                data = {
                    day: v
                    for day, v in data.items()
                    if day < min(current) or day > max(current)
                }
                data.update(current)
                save(dest, data)
                if min(current) <= dates[0]:
                    break
            except CACHE_ERRORS:
                desk.notes.append(f"{c} 净值第 {page} 页未取到")
    return dict(products=len(codes), days=len(dates), warnings=desk.notes)
