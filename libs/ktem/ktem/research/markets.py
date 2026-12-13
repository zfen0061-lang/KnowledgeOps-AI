"""Public read-only market feeds. Cache public responses separately from private read markers."""

import hashlib
import json
import re
import time
from datetime import date
from decimal import Decimal
from pathlib import Path
from uuid import uuid4

import httpx

DIRECTORY = "https://www.cninfo.com.cn/new/data/szse_stock.json"
DATA = "https://datacenter-web.eastmoney.com/api/data/v1/get"
NEWS = "https://np-anotice-stock.eastmoney.com/api/security/ann"
CN = ("营业收入", "归母净利润", "经营现金流")
US = ("营业收入", "净利润", "经营现金流")
FIELDS = ("OPERATE_INCOME_PK", "PARENTNETPROFIT", "NETCASH_OPERATE_PK")
ENDS = ("03-31", "06-30", "09-30", "12-31")


def save(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix("." + uuid4().hex)
    tmp.write_text(json.dumps(data, ensure_ascii=False), encoding="utf8")
    tmp.replace(path)


def directory(data):
    result = {}
    for item in data["stockList"]:
        code = item["code"]
        if item["category"] != "A股" or not re.fullmatch(
            r"(?:00|30|60|68|92|43|83|87)\d{4}", code
        ):
            continue
        exchange = {"0": "SZ", "3": "SZ", "6": "SH"}.get(code[0], "BJ")
        result[f"{code}.{exchange}"] = (item["zwjc"], item.get("pinyin", ""))
    if not result:
        raise ValueError("empty directory")
    return result


def financial_rows(data, code):
    rows = {}
    for row in data["result"]["data"]:
        if row["SECUCODE"] != code or row["CURRENCY"] != "CNY":
            continue
        end = row["REPORT_DATE"][:10]
        filed = row["NOTICE_DATE"][:10]
        if end[5:] not in ENDS or date.fromisoformat(end) > date.fromisoformat(filed):
            continue
        values = [str(row[k]) if row.get(k) is not None else None for k in FIELDS]
        for val in values:
            if val is not None and not Decimal(val).is_finite():
                raise ValueError("invalid amount")
        if not any(values):
            continue
        values.extend(
            str(row[k]) if row.get(k) is not None else None
            for k in ("MLR", "ZCFZL", "ROEJQ")
        )
        rev = [filed, row.get("UPDATE_DATE") or filed]
        if end not in rows or rev > rows[end][:2]:
            rows[end] = [*rev, values]
        elif rev == rows[end][:2] and values != rows[end][2]:
            raise ValueError("conflicting reports")
    if not rows:
        raise ValueError("no matching data")
    return rows


def cn_series(code, rows, annual):
    result = {}
    url = f"https://emweb.securities.eastmoney.com/PC_HSF10/NewFinanceAnalysis/Index?type=web&code={code[-2:]}{code[:6]}"
    for end, (filed, _, values) in rows.items():
        q = ENDS.index(end[5:])
        if annual and q != 3:
            continue
        start = end[:4] + ("-01-01" if annual else f"-{3 * q + 1:02d}-01")
        previous = rows.get(end[:5] + ENDS[q - 1]) if q and not annual else None
        for i, v in enumerate(values):
            if v is None:
                continue
            amount = Decimal(v)
            if not amount.is_finite():
                raise ValueError("invalid figure")
            origin = f"累计披露 · {filed}"
            if q and not annual and i < 4:
                if not previous or previous[2][i] is None or previous[0] > filed:
                    continue
                amount -= Decimal(previous[2][i])
                origin = f"差额推算 · {filed} 减 {previous[0]}"
            result[start, end, i] = (amount, origin, url)
    return result


def us_series(facts, annual):
    from .financials import comparisons
    from .overview import CORE

    result = {}
    keys = (*CORE, "Gross profit")
    for row in comparisons(facts, limit=32, annual=annual):
        if row["metric"] in keys:
            p = row["current"]
            result[p.start, p.end, keys.index(row["metric"])] = (
                Decimal(p.value),
                "披露值" if len(p.inputs) == 1 else "差额推算",
                p.inputs[0].source,
            )
    points = {
        (r["current"].end, r["metric"]): r["current"]
        for r in comparisons(facts, limit=48)
        if r["metric"] in ("Assets", "Liabilities")
    }
    for start, end, _ in list(result):
        assets = points.get((end, "Assets"))
        debt = points.get((end, "Liabilities"))
        if assets and debt and assets.value > 0:
            result[start, end, 4] = (
                Decimal(debt.value) * 100 / assets.value,
                "期末",
                debt.inputs[0].source,
            )
    return result


def announcements(data, code):
    events = {}
    for row in data["data"]["list"]:
        key = row["art_code"]
        if not re.fullmatch(r"AN\d+", key) or not any(
            c["stock_code"] == code[:6] for c in row["codes"]
        ):
            continue
        title = row["title"]
        category = next(
            (
                label
                for label, pattern in (
                    ("更正", "更正|修订|补充"),
                    ("业绩", "业绩预告|业绩快报"),
                    ("财报", "年度报告|季度报告|半年度报告|年报|季报"),
                    (
                        "重大事项",
                        "回购|分红|权益分派|诉讼|并购|重组|担保|减持|增持|重大|处罚|停牌|复牌",
                    ),
                )
                if re.search(pattern, title)
            ),
            "其他",
        )
        events[key] = [
            row["notice_date"][:10],
            category,
            title,
            f"https://data.eastmoney.com/notices/detail/{code[:6]}/{key}.html",
        ]
    return events


class Feeds:
    def __init__(self, root):
        self.root = Path(root)
        self.notes = []

    def fetch(self, name, url, params, parse, ttl, force=False):
        path = self.root / (name + ".json")
        old = None
        if path.exists():
            old = json.loads(path.read_text(encoding="utf8"))
            if not force and time.time() - path.stat().st_mtime < ttl:
                return old
        try:
            with httpx.Client(
                transport=httpx.HTTPTransport(retries=1), timeout=12
            ) as client:
                response = client.get(url, params=params)
                response.raise_for_status()
                fresh = parse(json.loads(response.content, parse_float=str))
        except (
            httpx.HTTPError,
            ValueError,
            KeyError,
            TypeError,
            ArithmeticError,
        ) as exc:
            if old is None:
                raise ValueError("接口不可用或暂无匹配数据") from exc
            stamp = time.strftime(
                "%Y-%m-%d %H:%M", time.localtime(path.stat().st_mtime)
            )
            self.notes.append(f"{name} 刷新失败，使用 {stamp} 缓存")
            return old
        save(path, fresh)
        return fresh

    def stocks(self, force=False):
        return self.fetch("directory", DIRECTORY, {}, directory, 86400, force)

    def company(self, code, force=False):
        check(code)
        return self.fetch(
            "finance-v2-" + code,
            DATA,
            dict(
                reportName="RPT_F10_FINANCE_MAINFINADATA",
                columns="ALL",
                filter=f'(SECUCODE="{code}")',
                sortColumns="REPORT_DATE",
                sortTypes=-1,
                pageSize=40,
            ),
            lambda data: financial_rows(data, code),
            21600,
            force,
        )

    def news(self, code, force=False):
        check(code)
        return self.fetch(
            "events-" + code,
            NEWS,
            dict(
                sr=-1,
                page_size=100,
                page_index=1,
                ann_type="A",
                stock_list=code[:6],
            ),
            lambda data: announcements(data, code),
            900,
            force,
        )

    def personal(self, user, key):
        if not user:
            raise ValueError("请先登录")
        digest = hashlib.sha256(str(user).encode()).hexdigest()
        return self.root / "private" / digest / (key + ".json")


def check(code):
    if not re.fullmatch(r"\d{6}\.(SH|SZ|BJ)", code):
        raise ValueError("无效证券代码")
