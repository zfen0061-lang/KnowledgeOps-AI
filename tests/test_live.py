"""Opt-in checks for public SEC and paid DeepSeek access."""

import os
import re
import unittest
from unittest.mock import patch

import httpx
import openai
from decouple import config

from kotaemon.base import Document
from kotaemon.indices.qa.citation_qa_inline import AnswerWithNumberedSources
from kotaemon.llms.chats.openai import DeepSeekChat
from ktem.research import sec


QUESTION = "NVIDIA 披露的单季度营业收入是多少百万美元？"
EVIDENCE = [Document(text="NVIDIA reported quarterly revenue of 96,221 million USD.")]


def ask(model):
    pipeline = AnswerWithNumberedSources(llm=model)
    stream = pipeline.stream(QUESTION, "Test filing text", documents=EVIDENCE)
    try:
        while True:
            next(stream)
    except StopIteration as response:
        return response.value


class ModelErrorTest(unittest.TestCase):
    def test_deepseek_http_error_returns_safe_message(self):
        factory = openai.OpenAI
        transport = httpx.MockTransport(
            lambda _: httpx.Response(
                401,
                json={
                    "error": {
                        "message": "private provider diagnostic",
                        "type": "authentication_error",
                    }
                },
            )
        )
        model = DeepSeekChat(
            base_url="https://api.deepseek.com", model="deepseek-flash", max_retries=0
        )
        with (
            httpx.Client(transport=transport) as client,
            patch.dict(os.environ, {"DEEPSEEK_API_KEY": "fixture-key"}),
            patch(
                "openai.OpenAI",
                side_effect=lambda **kwargs: factory(http_client=client, **kwargs),
            ),
        ):
            answer = ask(model)
        self.assertTrue(answer.metadata["provider_error"])
        self.assertEqual(answer.metadata["citation"], [])
        self.assertNotIn("private provider diagnostic", answer.text)


@unittest.skipUnless(
    os.getenv("KNOWLEDGEOPS_LIVE_SEC") == "1", "set KNOWLEDGEOPS_LIVE_SEC=1 to enable"
)
class LiveSECTest(unittest.TestCase):
    def test_nvda_public_submissions_and_company_facts(self):
        if not config("SEC_USER_AGENT", default="").strip():
            self.skipTest("SEC_USER_AGENT is required")
        try:
            company = sec.search("NVDA")[0]
            _, filings = sec.discover(company.cik)
            facts = sec.company_facts(company.cik)
        except Exception as exc:
            self.fail(f"Live SEC call failed ({type(exc).__name__})")
        self.assertEqual(company.cik, 1045810)
        self.assertTrue({"10-K", "10-Q"} <= {filing.form for filing in filings})
        self.assertIn("us-gaap", facts["facts"])


@unittest.skipUnless(
    os.getenv("KNOWLEDGEOPS_LIVE_DEEPSEEK") == "1",
    "set KNOWLEDGEOPS_LIVE_DEEPSEEK=1 to enable",
)
class LiveDeepSeekTest(unittest.TestCase):
    def setUp(self):
        if not config("DEEPSEEK_API_KEY", default="").strip():
            self.skipTest("DEEPSEEK_API_KEY is required")
        self.base = config("DEEPSEEK_BASE_URL", default="https://api.deepseek.com")

    def _ask(self, model):
        try:
            return ask(
                DeepSeekChat(
                    base_url=self.base,
                    model=model,
                    timeout=30,
                    max_retries=0,
                    temperature=0,
                )
            )
        except Exception as exc:
            self.fail(f"Live DeepSeek call failed ({type(exc).__name__})")

    def test_live_chinese_answer_preserves_value_unit_and_citation(self):
        answer = self._ask(config("DEEPSEEK_MODEL", default="deepseek-flash"))
        self.assertFalse(
            answer.metadata.get("provider_error"),
            "DeepSeek did not complete the request",
        )
        self.assertTrue(bool(re.search(r"[\u3400-\u9fff]", answer.text)))
        self.assertTrue(
            "96,221" in answer.text or "96221" in answer.text,
            "financial value was not preserved",
        )
        self.assertTrue(
            "百万美元" in "".join(answer.text.split()),
            "requested unit was not preserved",
        )
        self.assertEqual(answer.metadata["citation"], [1])

    def test_live_invalid_model_returns_safe_error(self):
        answer = self._ask("knowledgeops-validation-invalid-model")
        self.assertTrue(
            answer.metadata.get("provider_error"), "expected a provider error"
        )
        self.assertEqual(answer.text, "模型服务暂时无法完成请求。")
