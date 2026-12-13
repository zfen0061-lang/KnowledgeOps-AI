"""Discover issuer-specific CNINFO statements and ingest verified PDFs with Kotaemon."""

import hashlib
from decimal import Decimal
import re
from datetime import date, timedelta
from pathlib import Path
from tempfile import TemporaryDirectory

import httpx
from sqlalchemy import select
from sqlmodel import Session

from .markets import DIRECTORY, check


def verified_revenue(question, docs, feed):
    """Answer only a single-period query supported by a matching CNY row in the filing."""
    from ktem.index.file.filing_scope import chinese_period

    end = chinese_period(question)
    if (
        not end
        or not docs
        or len({d.metadata.get("announcement_id") for d in docs}) != 1
    ):
        return None
    m = docs[0].metadata
    issuer = m.get("company_name", "")
    if not issuer or m.get("market") != "CN-A" or m.get("period_end") != end:
        return None
    query = re.sub(r"[\s，,。？?：:]", "", question).removeprefix("请问")
    query = query.removeprefix(issuer).removeprefix(m.get("stock_code", ""))
    if not re.fullmatch(
        r"20\d{2}年(?:年度|度|年报|报|上半年|半年度|第?一季度|前三季度|第?三季度报告中?年初至报告期末)(?:报告)?中?的?(?:累计)?营业收入(?:是|为)?多少元?",
        query,
    ):
        return None
    exchange = {"SSE": "SH", "SZSE": "SZ", "BSE": "BJ"}.get(m.get("exchange"))
    if not exchange or not re.fullmatch(r"\d{6}", m.get("stock_code", "")):
        return None
    url = m.get("source_url", "")
    if not re.fullmatch(
        r"https://static\.cninfo\.com\.cn/finalpage/\d{4}-\d\d-\d\d/\d+\.pdf", url, re.I
    ):
        return None
    try:
        record = feed.company(m["stock_code"] + "." + exchange)[end]
        if record[2][0] is None:
            return None
        amount = Decimal(record[2][0])
    except (ValueError, KeyError, OSError, ArithmeticError):
        return None
    for doc in docs:
        meta = doc.metadata
        page = str(meta.get("physical_page") or "")
        if (
            meta.get("source_url") != url
            or not page.isdigit()
            or not 0 < int(page) < 10000
        ):
            continue
        for line in doc.text.splitlines():
            clean = re.sub(r"[,，]", "", line.strip())
            if not re.search(
                r"(?:^|其中[：:])\s*营业收入(?:[（(]元[）)])?(?=\s|\d|[|])", clean
            ):
                continue
            if not re.search(
                r"(?<![\d.\-])" + re.escape(f"{amount:.2f}") + r"(?![\d.])", clean
            ):
                continue
            return f"{issuer} {end[:4]} 年 1 月至 {int(end[5:7])} 月累计营业收入为 **{amount:,.2f} 元**。\n\n[巨潮资讯原文 · 第 {page} 页]({url}#page={page})"
    return None


QUERY = "https://www.cninfo.com.cn/new/hisAnnouncement/query"
STATIC = "https://static.cninfo.com.cn/"
LIMIT = 50 * 1024 * 1024
CATEGORIES = (
    "category_ndbg_szsh;category_bndbg_szsh;category_yjdbg_szsh;category_sjdbg_szsh"
)
PERIODS = {
    "年度": "12-31",
    "半年度": "06-30",
    "第一季度": "03-31",
    "第三季度": "09-30",
    "一季度": "03-31",
    "三季度": "09-30",
}


def normalize(rows, code, org):
    result = {}
    for row in rows:
        if row.get("secCode") != code[:6] or row.get("orgId") != org:
            continue
        key = str(row.get("announcementId", ""))
        path = row.get("adjunctUrl") or ""
        title = re.sub("<[^>]+>|\\s+", "", row.get("announcementTitle") or "")
        match = re.search(r"(20\d{2})年(半年度|年度|第?[一三]季度)报告", title)
        if not match or re.search(
            "英文|摘要的|说明|意见|审计|公告|提示|取消|已取消|译本", title
        ):
            continue
        if not re.fullmatch(r"\d{8,16}", key) or not re.fullmatch(
            rf"finalpage/\d{{4}}-\d\d-\d\d/{key}\.pdf", path, re.I
        ):
            continue
        end = f"{match[1]}-{PERIODS[match[2]]}"
        filed = path.split("/")[1]
        if date.fromisoformat(filed) < date.fromisoformat(end):
            continue
        kind = "annual" if match[2] == "年度" else "interim"
        result[key] = dict(
            announcement_id=key,
            source_url=STATIC + path,
            stock_code=code[:6],
            exchange={"SH": "SSE", "SZ": "SZSE", "BJ": "BSE"}[code[-2:]],
            market="CN-A",
            language="zh",
            company_name=row["secName"].replace(" ", ""),
            period_end=end,
            disclosure_date=filed,
            title=title,
            report_type=kind + ("_report_summary" if "摘要" in title else "_report"),
        )
    return result


def discover(code):
    check(code)
    today = date.today()
    with httpx.Client(
        timeout=20, headers={"Referer": "https://www.cninfo.com.cn/"}
    ) as client:
        res = client.get(DIRECTORY)
        res.raise_for_status()
        org = next(
            (
                x["orgId"]
                for x in res.json()["stockList"]
                if x["code"] == code[:6] and x["category"] == "A股"
            ),
            None,
        )
        if not org:
            raise ValueError("找不到对应的披露主体。")
        res = client.post(
            QUERY,
            data=dict(
                pageNum=1,
                pageSize=50,
                column="szse",
                tabName="fulltext",
                stock=f"{code[:6]},{org}",
                category=CATEGORIES,
                seDate=f"{today - timedelta(days=1095)}~{today}",
                isHLtitle="true",
            ),
        )
        res.raise_for_status()
        return normalize(res.json().get("announcements") or [], code, org)


def sources(engine, owner, index, code):
    check(code)
    source = index._resources["Source"]
    with Session(engine) as db:
        rows = db.execute(
            select(source.id, source.note, source.path).where(
                source.user == owner, source.name.like(f"CN-{code}-%")
            )
        )
        return {
            i: note["cn_report"]
            for i, note, path in rows
            if (note or {}).get("cn_report", {}).get("code") == code
            and note["cn_report"].get("sha256") == path
        }


def download(report, path):
    key = report["announcement_id"]
    url = report["source_url"]
    if not re.fullmatch(r"\d+", key) or not re.fullmatch(
        re.escape(STATIC) + rf"finalpage/\d{{4}}-\d\d-\d\d/{key}\.pdf", url, re.I
    ):
        raise ValueError("公告地址校验失败。")
    with httpx.stream("GET", url, timeout=45) as r, path.open("wb") as out:
        r.raise_for_status()
        digest = hashlib.sha256()
        for block in r.iter_bytes(65536):
            if out.tell() + len(block) > LIMIT:
                raise ValueError("文件超过单次 50 MB 限制。")
            out.write(block)
            digest.update(block)
    with path.open("rb") as f:
        if f.read(5) != b"%PDF-":
            raise ValueError("返回文件不是 PDF。")
    return digest.hexdigest()


def ingest(tab, owner, code, report):
    from ktem.db.engine import engine
    from theflow.settings import settings

    index = tab.chat_index()
    check(code)
    key = report["announcement_id"]
    if report["stock_code"] != code[:6] or not re.fullmatch(r"\d+", key):
        raise ValueError("请选择该公司的报告。")
    with tab.store.import_lock(owner, index.id, "cn-" + key) as locked:
        if not locked:
            raise ValueError("正在导入，请稍后查看。")
        for file_id, info in sources(engine, owner, index, code).items():
            if info["announcement_id"] == key:
                return file_id
        options = tab._app.default_settings.flatten()
        options[f"index.options.{index.id}.quick_index_mode"] = False
        pipeline = index.get_indexing_pipeline(options, owner)
        with TemporaryDirectory(dir=settings.KH_APP_DATA_DIR) as temp:
            path = Path(temp) / f"CN-{code}-{key}.pdf"
            sha = download(report, path)
            progress = pipeline.stream(
                path, source_metadata={**report, "source_sha256": sha}
            )
            try:
                while True:
                    next(progress)
            except StopIteration as result:
                ids, errors, _ = result.value
            if any(errors) or len(ids) != 1 or not ids[0]:
                raise ValueError("未完成索引，请检查文档管理中的同名文件和解析设置。")
            with Session(engine) as db:
                source = index._resources["Source"]
                record = db.get(source, ids[0])
                if not record or record.user != owner or record.path != sha:
                    raise ValueError("导入文件归属或摘要不匹配。")
                record.note = {
                    **(record.note or {}),
                    "cn_report": {**report, "code": code, "sha256": sha},
                }
                db.commit()
            return ids[0]
