"""Explainable A-share peer discovery using public filings and F10 profiles."""

from html import escape
import re
from .desk import CACHE_ERRORS, default_end, symbol

BASE = "https://emweb.securities.eastmoney.com/PC_HSF10/CoreConception/"
# Candidate seeds only. Require a matching product tag or business in both profiles.
THEMES = [
    *[
        (label, pattern, "")
        for label, pattern in [
            ("算力与数据中心", r"数据中心|算力租赁|服务器|液冷|智算中心"),
            ("人工智能", r"人工智能|大模型|机器学习"),
            ("消费电子", r"消费电子|智能终端|智能手机"),
            ("新能源汽车", r"新能源汽车|电驱动|汽车电子"),
            ("锂电池", r"锂电|正极材料|负极材料"),
            ("光伏", r"光伏|太阳能电池|硅片"),
            ("军工", r"军工|国防装备|航空装备"),
            ("医药", r"创新药|生物制药|医药制造"),
            ("银行", r"商业银行"),
            ("证券", r"证券经纪"),
            ("保险", r"人寿保险|财产保险"),
            ("白酒", r"白酒"),
        ]
    ],
    (
        "光通信",
        r"光通信模块|光模块|光芯片|光器件|光互连|CPO概念",
        "300308.SZ 300502.SZ 300394.SZ 002384.SZ 688498.SH 688313.SH",
    ),
    (
        "MLCC",
        r"MLCC|片式多层陶瓷|多层瓷介|积层陶瓷",
        "000636.SZ 300408.SZ 002484.SZ 603678.SH",
    ),
    (
        "机器人",
        r"机器人|谐波减速|伺服系统",
        "300024.SZ 300124.SZ 688017.SH 002747.SZ 002472.SZ",
    ),
]


def profile(desk, code):
    def load():
        from .desk import fetch

        payload = fetch(BASE + "PageAjax", {"code": symbol(code).upper()})
        tags = [r["BOARD_NAME"] for r in payload["ssbk"] if r["SECUCODE"] == code]
        notes = [
            r
            for r in payload["hxtc"]
            if r["SECUCODE"] == code and r["KEYWORD"] != "经营范围"
        ]
        if not tags or not notes:
            raise ValueError("业务资料不完整")
        row = notes[0]
        desc = re.sub(r"\s+", " ", row["MAINPOINT_CONTENT"]).strip()
        return dict(tags=tags, title=row["KEYWORD"], desc=desc[:260])

    return desk.cached("business-" + code, 86400, load)


def matches(info, pattern):
    return bool(
        re.search(pattern, " ".join([*info["tags"], info["title"], info["desc"]]), re.I)
    )


def discover(desk, code, stocks):
    end = default_end()
    pool = {row[0]: row for row in desk.pool(end) if row[0] in stocks}
    if code not in pool or pool[code][2] in ("未分类", ""):
        return [], "本期没有可靠的行业分类，可手动选择对比对象。"
    base = pool[code]

    def read(c):
        try:
            return profile(desk, c)
        except CACHE_ERRORS:
            return dict(tags=[], title="", desc="")

    info = read(code)
    theme = next(
        (t for t in sorted(THEMES, key=lambda x: not x[2]) if matches(info, t[1])), None
    )
    seeds = theme[2].split() if theme else []
    if not seeds:
        theme = theme or next(
            (
                t
                for t in [
                    ("工业自动化", "工业自动化|工业控制", ""),
                    ("半导体", "半导体|集成电路", ""),
                ]
                if matches(info, t[1])
            ),
            None,
        )
    # Compare scale using the same reporting period. Never rank by stock returns.
    candidates = sorted(
        (c for c, r in pool.items() if r[2] == base[2] and c != code),
        key=lambda c: (pool[c][9] is None, abs((pool[c][9] or 0) - (base[9] or 0)), c),
    )
    codes = [c for c in dict.fromkeys(seeds + candidates) if c != code and c in pool][
        :9
    ]

    def assess(c):
        other = read(c)
        same = pool[c][2] == base[2]
        related = theme and matches(other, theme[1])
        if not same and not related:
            return None
        fine = (
            len(info["tags"]) >= 3
            and info["tags"][:3] == other["tags"][:3]
            and info["tags"][1] == base[2]
        )
        why = (
            ("同细分行业 · " + info["tags"][2] if fine else "同行业 · " + base[2])
            if same
            else "相关主题 · " + theme[0] + " / " + pool[c][2]
        )
        score = (not bool(related), not fine, not same, codes.index(c))
        return score, c, why, other

    ranked = sorted(desk.many(codes, assess))

    # Reserve space for related industries, without implying supply relationships.
    similar = [entry for entry in ranked if pool[entry[1]][2] == base[2]]
    adjacent = [entry for entry in ranked if pool[entry[1]][2] != base[2]]
    ranked = similar[:3] + adjacent[:2] + similar[3:] + adjacent[2:]

    def intro(c, item):
        sentences = item["desc"].split("。")
        brief = next(
            (s for s in sentences if re.search("主要从事|主营业务|产品包括", s)),
            sentences[0],
        )
        title = item["title"]
        if re.search("领导者|领先|市场正处于", brief) and title:
            txt = title + "（F10 业务要点）"
        else:
            txt = (
                (
                    (title + " · " if len(title) <= 20 else "")
                    + brief[:52]
                    + ("…" if len(brief) > 52 else "")
                )
                if brief
                else "暂无主营摘录，请核对公司资料"
            )
        url = BASE + "Index?type=web&code=" + symbol(c).upper()
        return f'<a href="{url}" target="_blank" rel="noopener noreferrer">{escape(stocks[c][0])} ↗</a>　{escape(txt)}'

    lines = [f'<div class="ko-peer">{intro(code, info)}</div>']
    if theme:
        lines.append(
            "<p>产业关联 · "
            + escape(theme[0])
            + "　上游 / 下游及直接竞争关系待披露核验</p>"
        )
    choices = []
    for _, c, why, item in ranked[:5]:
        choices.append((stocks[c][0] + " · " + why, c))
        lines.append(
            f'<div class="ko-peer"><b>↳ {escape(why)}</b>　{intro(c, item)}</div>'
        )
    note = f"东方财富 · {end} 行业及累计营收规模初筛，结合 F10 业务标签。主题相关不代表直接供应关系。"
    return choices, "".join(lines) + "<small>" + escape(
        " ".join([note, *desk.notes])
    ) + "</small>"
