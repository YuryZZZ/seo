"""Offline tests for the OpenAI web search provider. All HTTP is faked; nothing touches the network."""
from __future__ import annotations

import os as _os; _os.environ.setdefault("SEARCH_SILO_ENV_FILE", _os.devnull)  # tests never read a local .env
import json
import os
import unittest

from search_silo import http
from search_silo.errors import NotConfigured, ProviderError
from search_silo.providers.ai_openai import OpenAIWebSearch

ENV_KEYS = ["OPENAI_API_KEY", "OPENAI_SEARCH_MODEL"]

URL_A = "https://acme.example/loft-conversions"
URL_B = "https://rival.example/guide"


class Fake:
    def __init__(self):
        self.calls = []
        self.status = 200
        self.payload = {}

    def __call__(self, method, url, headers, body, timeout):
        self.calls.append({"method": method, "url": url, "headers": headers,
                           "body": json.loads(body) if body else None})
        return self.status, json.dumps(self.payload).encode()


def realistic_response():
    """Shape of a Responses API reply with web search: a web_search_call item, then a message
    whose output_text carries url_citation annotations. URL_A is cited twice."""
    return {
        "id": "resp_test_1",
        "object": "response",
        "status": "completed",
        "output": [
            {"id": "ws_1", "type": "web_search_call", "status": "completed"},
            {"id": "msg_1", "type": "message", "role": "assistant", "status": "completed",
             "content": [
                 {"type": "output_text",
                  "text": "Loft conversions in London usually cost more than a rear extension. "
                          "Pricing guides differ by borough.",
                  "annotations": [
                      {"type": "url_citation", "url": URL_A, "title": "Acme loft conversions",
                       "start_index": 0, "end_index": 40},
                      {"type": "url_citation", "url": URL_B, "title": "Rival guide",
                       "start_index": 41, "end_index": 80},
                      {"type": "url_citation", "url": URL_A, "title": "Acme loft conversions",
                       "start_index": 81, "end_index": 120},
                  ]}]},
        ],
    }


class OpenAIWebSearchTests(unittest.TestCase):
    def setUp(self):
        self.saved = {k: os.environ.pop(k, None) for k in ENV_KEYS}
        self.fake = Fake()
        self._transport, self._sleep = http.TRANSPORT, http.SLEEP
        http.TRANSPORT, http.SLEEP = self.fake, lambda s: None

    def tearDown(self):
        http.TRANSPORT, http.SLEEP = self._transport, self._sleep
        for k, v in self.saved.items():
            if v is not None:
                os.environ[k] = v
            else:
                os.environ.pop(k, None)

    def test_missing_key_raises_not_configured_without_http(self):
        with self.assertRaises(NotConfigured) as ctx:
            OpenAIWebSearch().ask("best loft conversion company london")
        self.assertEqual(ctx.exception.missing, ["OPENAI_API_KEY"])
        self.assertEqual(self.fake.calls, [])

    def test_answer_and_deduplicated_citations(self):
        os.environ["OPENAI_API_KEY"] = "test-key-not-real"
        self.fake.payload = realistic_response()
        out = OpenAIWebSearch().ask("best loft conversion company london")
        self.assertEqual(set(out), {"answer", "citations"})
        self.assertTrue(out["answer"].startswith("Loft conversions in London"))
        self.assertIn("Pricing guides differ by borough.", out["answer"])
        self.assertEqual(out["citations"], [URL_A, URL_B])  # de-duplicated, order kept
        self.assertEqual(len(self.fake.calls), 1)

    def test_request_carries_bearer_model_and_web_search_tool(self):
        os.environ["OPENAI_API_KEY"] = "test-key-not-real"
        os.environ["OPENAI_SEARCH_MODEL"] = "gpt-test-model"
        self.fake.payload = realistic_response()
        OpenAIWebSearch().ask("loft conversion london")
        call = self.fake.calls[0]
        self.assertEqual(call["method"], "POST")
        self.assertEqual(call["url"], "https://api.openai.com/v1/responses")
        self.assertEqual(call["headers"]["Authorization"], "Bearer test-key-not-real")
        self.assertEqual(call["body"]["model"], "gpt-test-model")
        self.assertEqual(call["body"]["tools"], [{"type": "web_search"}])
        self.assertEqual(call["body"]["input"], "loft conversion london")

    def test_default_model_when_env_unset(self):
        os.environ["OPENAI_API_KEY"] = "test-key-not-real"
        self.fake.payload = realistic_response()
        OpenAIWebSearch().ask("loft conversion london")
        self.assertEqual(self.fake.calls[0]["body"]["model"], "gpt-6.3-astra")

    def test_http_401_raises_provider_error(self):
        os.environ["OPENAI_API_KEY"] = "test-key-not-real"
        self.fake.status = 401
        self.fake.payload = {"error": {"message": "Incorrect API key provided", "type": "invalid_request_error"}}
        with self.assertRaises(ProviderError) as ctx:
            OpenAIWebSearch().ask("loft conversion london")
        self.assertEqual(ctx.exception.status, 401)
        self.assertEqual(ctx.exception.provider, "openai_web_search")
        self.assertEqual(len(self.fake.calls), 1)  # 401 is not retried


if __name__ == "__main__":
    unittest.main()
