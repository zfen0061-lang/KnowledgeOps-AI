"""Turn an explicit user request into a non-executable, validated form draft."""

import json
from .lab import RECIPES, validate


def model_json(prompt):
    from ktem.llms.manager import llms

    return llms.get_default()(prompt).text


def draft(sentence):
    if not 1 <= len(sentence.strip()) <= 180:
        raise ValueError("描述应为 1 至 180 字")
    spec = {k: v[:4] for k, v in RECIPES.items()}
    prompt = (
        "只输出单个 JSON 对象。只将用户明确提出的条件映射到一个模板。"
        "可选模板及三项指标："
        + json.dumps(spec, ensure_ascii=False)
        + "。kind 为模板键。m0,m1,m2 对应三项门槛，w0,w1,w2 为权重百分数。"
        "holder 的 org 0中央汇金投资 1汇金资产 2证金公司，exit为退出比例。"
        "ma/macd 的 fast,slow 是周期，step是调仓间隔。top 是观察名次上限。"
        "仅 ma/macd 单标的回测支持 holdDays 持有交易日上限，lossPct 止损跌幅百分数，profitPct 止盈涨幅百分数，0 为关闭。"
        "所有数字直接输出数值，百分之三写3。未指定字段省略。无法完整表示时返回空对象。禁止返回代码。用户描述："
        + json.dumps(sentence, ensure_ascii=False)
    )
    try:
        data = json.loads(model_json(prompt))
    except Exception:
        raise ValueError(
            "默认聊天模型未配置、调用失败或未返回有效草稿。可使用本地句式。"
        ) from None
    if (
        not isinstance(data, dict)
        or not isinstance(data.get("kind"), str)
        or data["kind"] not in spec
    ):
        raise ValueError("现有模板无法表达该条件，请简化描述")
    kind = data.pop("kind")
    allowed = {"m0", "m1", "m2", "w0", "w1", "w2", "top"}
    if kind == "holder":
        allowed |= {"org", "exit"}
    if kind in ("ma", "macd"):
        allowed |= {"fast", "slow", "step", "holdDays", "lossPct", "profitPct"}
    if set(data) - allowed or any(
        type(x) not in (int, float) or abs(x) > 1e12 for x in data.values()
    ):
        raise ValueError("草稿含有不支持的参数，请手动核对")
    return validate(dict(kind=kind, name=spec[kind][0] + "草稿", **data))
