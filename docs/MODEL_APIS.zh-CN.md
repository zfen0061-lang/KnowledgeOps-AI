### 接入 DeepSeek 或 OpenAI

1. 在对应的服务商后台创建 API 密钥。[DeepSeek API 密钥](https://platform.deepseek.com/api_keys) · [OpenAI API 密钥](https://platform.openai.com/api-keys)
2. 在 `KnowledgeOps-AI` 根目录打开 `.env`。首次配置时，将 `.env.example` 复制为 `.env`，然后填下面任意一组。已有 `.env` 时直接编辑。
3. 保存并重启程序。回到「知识库与模型 → 模型设置」查看已读取的模型和当前默认模型。

**DeepSeek**

```dotenv
DEEPSEEK_API_KEY=替换为你的密钥
DEEPSEEK_MODEL=deepseek-flash
DEEPSEEK_BASE_URL=https://api.deepseek.com
```

**OpenAI**

```dotenv
OPENAI_API_KEY=替换为你的密钥
OPENAI_CHAT_MODEL=gpt-4o-mini
OPENAI_API_BASE=https://api.openai.com/v1
```

两组同时配置时，DeepSeek 为默认模型。可在「检索设置 → 问答设置 → 语言模型」为 AI 问答另选 OpenAI。仅配置 OpenAI 时，OpenAI 为默认模型。

密钥仅填在本机 `.env` 或环境变量中。使用云端模型时，相关问题和检索到的文档片段会发送给所选服务商，并按服务商的 API 规则计费。
