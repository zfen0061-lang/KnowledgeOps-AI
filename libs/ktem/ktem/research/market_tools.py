"""Provider-neutral, read-only function descriptors. No model calls or keys."""

from .desk import INDEX, FUNDS, symbol

TASKS = {
    "lookup_quote": "获取证券报价和实际报价时间",
    "recent_prices": "最近30根未复权日K线",
    "recent_disclosures": "近期公告和原文链接",
    "reported_owners": "十大流通股东历史快照，并非实时持仓",
    "financial_history": "近八个报告期累计营业收入、归母净利润、经营现金流，人民币元",
}
TOOLS = [
    {
        "type": "function",
        "function": {
            "name": name,
            "description": text,
            "parameters": {
                "type": "object",
                "properties": {
                    "code": {"type": "string", "pattern": r"^[0-9]{6}\.(SH|SZ|BJ)$"}
                },
                "required": ["code"],
                "additionalProperties": False,
            },
        },
    }
    for name, text in TASKS.items()
]


def invoke(desk, name, args):
    if (
        name not in TASKS
        or not isinstance(args, dict)
        or set(args) != {"code"}
        or not isinstance(args["code"], str)
    ):
        raise ValueError("未知工具或参数")
    code = args["code"]
    symbol(code)
    stock = code not in INDEX and code not in FUNDS
    if stock and code not in desk.feed.stocks():
        raise ValueError("无效代码")
    if name == "lookup_quote":
        value = desk.quote(code)
    elif name == "recent_prices":
        value = desk.bars(code)[-30:]
    elif not stock:
        raise ValueError("仅个股")
    elif name == "recent_disclosures":
        value = desk.events(code)
    elif name == "reported_owners":
        value = desk.holders(code, None)
    else:
        rows = desk.feed.company(code)
        value = [
            dict(
                end=k,
                disclosed=rows[k][0],
                revenue=rows[k][2][0],
                profit=rows[k][2][1],
                operating_cash=rows[k][2][2],
            )
            for k in sorted(rows, reverse=True)[:8]
        ]
    return {"code": code, "data": value, "warnings": desk.notes + desk.feed.notes}
