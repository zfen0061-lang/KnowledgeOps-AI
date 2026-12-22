import json

import gradio as gr
from theflow.settings import settings

from .desk import CACHE_ERRORS, Desk


def dispatch(user, payload):
    if not user or not isinstance(payload, str) or len(payload) > 2000:
        raise gr.Error("请先登录并检查请求。")
    desk = Desk(settings.KH_USER_DATA_DIR / "market-cache")
    req = json.loads(payload)
    if (
        not isinstance(req, dict)
        or not all(
            isinstance(v, str) and len(v) <= (180 if k in ("sentence", "codes") else 50)
            for k, v in req.items()
            if k != "id"
        )
        or type(req.get("id")) is not int
    ):
        raise gr.Error("请求参数无效。")
    if settings.KH_ACCESS_MODE in (
        "local",
        "multiuser",
    ):
        from decouple import config

        if config("KO_HITHINK_ENABLED", default=False, cast=bool):
            desk.hithink_key = config("HITHINK_FINANCE_API_KEY", default="").strip()
            if not desk.hithink_key:
                desk.notes.append("同花顺密钥未配置，沿用原行情源。")
    try:
        if req.get("task", "").startswith("lab"):
            from .lab import handle

            try:
                data = handle(desk, user, req)
            except ValueError as exc:
                message = str(exc)
                if not message or not "\u4e00" <= message[0] <= "\u9fff":
                    message = "无有效数据，请检查参数与数据日期"
                return json.dumps(dict(id=req["id"], error=message), ensure_ascii=False)
        else:
            data = desk.route(user, req)
        response = dict(
            data=data, notes=desk.notes + desk.feed.notes, ths=bool(desk.hithink_key)
        )
    except CACHE_ERRORS:
        response = dict(error="数据暂不可用，请检查代码、报告期或稍后重试。")
    return json.dumps(
        dict(id=req.get("id"), **response), ensure_ascii=False, allow_nan=False
    )


def build(app):
    gr.HTML('<div id="ko-desk-root"></div>')
    app.user_id.change(None, js="() => window.koDeskReset?.()")
    with gr.Column(elem_id="desk-bridge"):
        query = gr.Textbox(container=False)
        send = gr.Button("查询行情")
        reply = gr.Textbox(visible=False)
    send.click(
        dispatch,
        [app.user_id, query],
        reply,
        show_progress="hidden",
        api_name=False,
        trigger_mode="multiple",
        concurrency_limit=4,
    ).then(None, inputs=reply, js="payload => { window.koDeskReply?.(payload); }")
