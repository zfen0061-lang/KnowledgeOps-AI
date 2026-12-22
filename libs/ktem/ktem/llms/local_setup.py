"""Local-only connection check. Never put the credential in model parameters."""

import re

import httpx
from kotaemon.llms.chats.openai import DeepSeekChat, EnvironmentChatOpenAI

_keys = {}


class LocalDeepSeek(DeepSeekChat):
    def _get_api_key(self):
        return _keys["DeepSeek"]


class LocalOpenAI(EnvironmentChatOpenAI):
    def _get_api_key(self):
        return _keys["OpenAI"]


class LocalCompatible(EnvironmentChatOpenAI):
    def _get_api_key(self):
        # Only use the key assigned to this exact, allowlisted endpoint.
        provider = next(
            name for name, (url, _, _) in PROVIDERS.items() if url == self.base_url
        )
        return _keys[provider]


PROVIDERS = {
    "Gemini": (
        "https://generativelanguage.googleapis.com/v1beta/openai",
        "gemini-3.8-flash",
        LocalCompatible,
    ),
    "Claude": ("https://api.anthropic.com/v1", "claude-haiku-4-5", LocalCompatible),
    "通义千问 · 北京": (
        "https://dashscope.aliyuncs.com/compatible-mode/v1",
        "qwen-plus",
        LocalCompatible,
    ),
    "智谱 GLM": (
        "https://open.bigmodel.cn/api/paas/v4",
        "glm-4.5-flash",
        LocalCompatible,
    ),
    "Mistral": ("https://api.mistral.ai/v1", "mistral-small-latest", LocalCompatible),
    "Grok": ("https://api.x.ai/v1", "grok-4-fast-non-reasoning", LocalCompatible),
    "DeepSeek": ("https://api.deepseek.com", "deepseek-flash", LocalDeepSeek),
    "OpenAI": ("https://api.openai.com/v1", "gpt-4o-mini", LocalOpenAI),
}


def connect(mode, provider, model, key, manager):
    if mode != "local" or provider not in PROVIDERS:
        return None, "此功能仅限本机个人模式。"
    key, model = (key or "").strip(), (model or "").strip()
    if not re.fullmatch(r"[A-Za-z0-9._:-]{1,100}", model) or not re.fullmatch(
        r"[!-~]{8,512}", key
    ):
        return None, "请填写有效的模型名称和 API 密钥。"
    base, _, adapter = PROVIDERS[provider]
    body = dict(
        model=model, messages=[dict(role="user", content="Reply OK")], max_tokens=128
    )
    if provider == "DeepSeek":
        body["thinking"] = {"type": "disabled"}
    try:
        response = httpx.post(
            base + "/chat/completions",
            headers={"Authorization": "Bearer " + key},
            json=body,
            timeout=18,
            follow_redirects=False,
        )
        if response.status_code != 200:
            why = {
                401: "密钥无效",
                402: "余额不足",
                403: "无访问权限",
                404: "模型不可用",
                429: "超过限额或请求过快",
            }.get(response.status_code, "请核对模型名和服务状态")
            return None, f"连接失败（{response.status_code}） · {why}。"
        text = response.json()["choices"][0]["message"]["content"]
        if not isinstance(text, str) or not text.strip():
            return None, "服务未返回有效文本，请检查模型。"
        client = adapter(base_url=base, model=model, timeout=90, max_tokens=2048)
    except (httpx.HTTPError, ValueError, TypeError, IndexError, KeyError):
        return None, "未收到有效回答，请检查网络和模型名称。"
    alias = "临时 · " + provider
    _keys[provider] = key
    manager.use_local(alias, client)
    return alias, f"连接成功，已为本机问答启用 {provider} · {model}。重启后失效。"
