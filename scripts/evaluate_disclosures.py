"""Tiny dated disclosure regression set. Evaluates title routing, not issuers."""

from datetime import date, timedelta
from pathlib import Path
from statistics import mean
import json
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "libs/ktem"))
from ktem.research.financial_review import evaluate

CASES = [
    (
        "dev",
        "康美药业",
        "2018-12-29",
        "关于收到中国证券监督管理委员会调查通知书的公告",
        True,
        "https://pdf.dfcfw.com/pdf/H2_AN201812281280436418_1.pdf",
        "2020-05-15",
        "https://static.cninfo.com.cn/finalpage/2020-05-15/1207813837.PDF",
    ),
    (
        "dev",
        "贵州茅台",
        "2019-03-29",
        "2018年年度报告",
        False,
        "https://static.cninfo.com.cn/finalpage/2019-03-29/1205958206.PDF",
        None,
        None,
    ),
    (
        "check",
        "康得新",
        "2019-01-23",
        "关于收到中国证券监督管理委员会调查通知书的公告",
        True,
        "https://disc.static.szse.cn/disc/disk01/finalpage/2019-01-23/6a2102a0-03a3-4465-b1de-b15ce15f6b6c.PDF",
        "2020-09-29",
        "https://disc.static.szse.cn/download/disc/disk02/finalpage/2020-09-29/b54cceda-654c-4663-9f69-970e03cd0e86.PDF",
    ),
    (
        "check",
        "宜华生活",
        "2020-04-27",
        "关于收到中国证券监督管理委员会调查通知书的公告",
        True,
        "https://epaper.cs.com.cn/zgzqb/html/2020-04/27/nw.D110000zgzqb_20200427_9-B026.htm",
        "2021-11-03",
        "https://file.finance.sina.com.cn/211.154.219.97%3A9494/MRGG/SBGG/2021/2021-11/2021-11-03/7638127.PDF",
    ),
    (
        "check",
        "高斯贝尔",
        "2025-02-22",
        "关于公司股票交易可能被实施退市风险警示的第二次风险提示公告",
        True,
        "https://static.cninfo.com.cn/finalpage/2025-02-22/1222605229.PDF",
        "2025-04-25",
        "https://static.cninfo.com.cn/finalpage/2025-04-25/1223287397.PDF",
    ),
    (
        "check",
        "招商银行",
        "2020-03-21",
        "财务报表及审计报告",
        False,
        "https://static.cninfo.com.cn/finalpage/2020-03-21/1207390593.PDF",
        None,
        None,
    ),
]


def replay(row):
    group, name, day, summary, label, url, outcome, ref = row
    t = date.fromisoformat(day)
    inputs = [[day, "", summary, url]]
    before = evaluate({}, {}, inputs, (t - timedelta(days=1)).isoformat())[0]
    assert not before
    signals = evaluate({}, {}, inputs, day)[0]
    detected = any(f["level"] >= 2 for f in signals)
    return dict(
        group=group,
        issuer=name,
        as_of=day,
        topic=summary,
        url=url,
        expected_notice=label,
        detected=detected,
        reasons=signals,
        before_publication=before,
        followup_publication=outcome,
        followup_link=ref,
        gap_calendar_days=(date.fromisoformat(outcome) - t).days
        if outcome and detected
        else None,
    )


def score(rows):
    def count(a, b):
        return sum(r["expected_notice"] == a and r["detected"] == b for r in rows)

    tp, tn, fp, fn = count(1, 1), count(0, 0), count(0, 1), count(1, 0)

    def ratio(a, b):
        return a / b if b else None

    gaps = [r["gap_calendar_days"] for r in rows if r["gap_calendar_days"] is not None]
    return dict(
        tp=tp,
        tn=tn,
        fp=fp,
        fn=fn,
        precision=ratio(tp, tp + fp),
        recall=ratio(tp, tp + fn),
        f1=ratio(2 * tp, 2 * tp + fp + fn),
        false_positive_rate=ratio(fp, fp + tn),
        miss_rate=ratio(fn, tp + fn),
        mean_followup_gap_days=mean(gaps) if gaps else None,
    )


if __name__ == "__main__":
    rows = list(map(replay, CASES))
    report = dict(
        scope="公告主题识别回归检查。事后选例，非独立预测评测。对照为常规报告标题，非公司无风险标签。间隔截至后续处罚或实施公告，非预测提前量。",
        rows=rows,
        scores={
            k: score([r for r in rows if r["group"] == k]) for k in ("dev", "check")
        },
    )
    dest = Path(sys.argv[1]) if len(sys.argv) > 1 else Path("v5-notices.json")
    dest.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf8")
    print(report["scores"])
