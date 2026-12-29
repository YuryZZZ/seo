"""Offline tests for the Gemini grounded provider. All HTTP is faked; nothing touches the network."""
from __future__ import annotations

import os as _os; _os.environ.setdefault("SEARCH_SILO_ENV_FILE", _os.devnull)  # tests never read a local .env
import json
import os
import unittest

from search_silo import http
from search_silo.errors import NotConfigured, ProviderError
from search_silo.providers.ai_gemini import GeminiGrounded

KEYS = ["GEMINI_API_KEY", "GOOGLE_API_KEY", "GEMINI_SEARCH_MODEL", "VERTEX_PROJECT", "VERTEX_LOCATION"]
SECRET = "test-gemini-key-123"


class Fake:
    def __init__(self):
        self.calls = []
        self.routes = {}

    def __call__(self, method, url, headers, body, timeout):
        self.calls.append({"method": method, "url": url, "headers": headers,
                           "body": json.loads(body) if body else None})
        for key, resp in self.routes.items():
            if key in url:
                status, payload = resp
                return status, json.dumps(payload).encode()
        return 404, b"{}"


GROUNDED = {"candidates": [{
    "content": {"role": "model", "parts": [
        {"text": "Spain won Euro 2024, defeating England in the final. "},
        {"text": "The final was played in Berlin."}]},
    "groundingMetadata": {
        "webSearchQueries": ["who won euro 2024"],
        "groundingChunks": [
            {"web": {"uri": "https://vertexaisearch.cloud.google.com/grounding-api-redirect/a1",
                     "title": "aljazeera.com"}},
            {"web": {"uri": "https://vertexaisearch.cloud.google.com/grounding-api-redirect/b2",
                     "title": "uefa.com"}},
            {"web": {"uri": "https://vertexaisearch.cloud.google.com/grounding-api-redirect/a1",
                     "title": "aljazeera.com"}},
        ],
        "groundingSupports": [{"segment": {"startIndex": 0, "endIndex": 46,
                                           "text": "Spain won Euro 2024, defeating England in the final."},
                               "groundingChunkIndices": [0, 1]}],
    },
    "finishReason": "STOP",
}]}


class Base(unittest.TestCase):
    def setUp(self):
        self.saved = {k: os.environ.pop(k, None) for k in KEYS}
        self.fake = Fake()
        self._t, self._s = http.TRANSPORT, http.SLEEP
        http.TRANSPORT, http.SLEEP = self.fake, lambda s: None

    def tearDown(self):
        http.TRANSPORT, http.SLEEP = self._t, self._s
        for k, v in self.saved.items():
            if v is not None:
                os.environ[k] = v
            else:
                os.environ.pop(k, None)


class TestGeminiGrounded(Base):
    def test_missing_key_raises_not_configured_with_no_http(self):
        with self.assertRaises(NotConfigured) as cm:
            GeminiGrounded().ask("best loft conversion firm london")
        self.assertIn("GEMINI_API_KEY", cm.exception.missing)
        self.assertEqual(self.fake.calls, [])

    def test_answer_and_deduplicated_citations_and_titles(self):
        os.environ["GEMINI_API_KEY"] = SECRET
        self.fake.routes["generativelanguage.googleapis.com"] = (200, GROUNDED)
        out = GeminiGrounded().ask("who won euro 2024")
        self.assertEqual(set(out), {"answer", "citations", "citation_titles"})
        self.assertEqual(out["answer"],
                         "Spain won Euro 2024, defeating England in the final. The final was played in Berlin.")
        self.assertEqual(out["citations"], [
            "https://vertexaisearch.cloud.google.com/grounding-api-redirect/a1",
            "https://vertexaisearch.cloud.google.com/grounding-api-redirect/b2"])
        self.assertEqual(out["citation_titles"], ["aljazeera.com", "uefa.com"])
        self.assertEqual(len(self.fake.calls), 1)

    def test_request_shape_header_model_and_key_not_in_url(self):
        os.environ["GEMINI_API_KEY"] = SECRET
        os.environ["GEMINI_SEARCH_MODEL"] = "gemini-test-model"
        self.fake.routes["generativelanguage.googleapis.com"] = (200, GROUNDED)
        GeminiGrounded().ask("q?")
        call = self.fake.calls[0]
        self.assertEqual(call["method"], "POST")
        self.assertEqual(call["headers"]["x-goog-api-key"], SECRET)
        self.assertNotIn(SECRET, call["url"])
        self.assertNotIn("key=", call["url"])
        self.assertIn("/v1beta/models/gemini-test-model:generateContent", call["url"])
        self.assertIn({"google_search": {}}, call["body"]["tools"])
        self.assertEqual(call["body"]["contents"], [{"parts": [{"text": "q?"}]}])

    def test_default_model_when_env_unset(self):
        os.environ["GEMINI_API_KEY"] = SECRET
        self.fake.routes["generativelanguage.googleapis.com"] = (200, GROUNDED)
        GeminiGrounded().ask("q?")
        self.assertIn("/models/gemini-4-neon:generateContent", self.fake.calls[0]["url"])

    def test_no_grounding_metadata_returns_empty_citations(self):
        os.environ["GEMINI_API_KEY"] = SECRET
        self.fake.routes["generativelanguage.googleapis.com"] = (200, {"candidates": [{
            "content": {"parts": [{"text": "An answer with no sources."}]}, "finishReason": "STOP"}]})
        out = GeminiGrounded().ask("q?")
        self.assertEqual(out, {"answer": "An answer with no sources.", "citations": [], "citation_titles": []})

    def test_http_403_raises_provider_error(self):
        os.environ["GEMINI_API_KEY"] = SECRET
        self.fake.routes["generativelanguage.googleapis.com"] = (403, {"error": {"message": "denied"}})
        with self.assertRaises(ProviderError) as cm:
            GeminiGrounded().ask("q?")
        self.assertEqual(cm.exception.status, 403)

    def test_vertex_403_falls_back_to_google_api_key(self):
        os.environ["VERTEX_PROJECT"] = "leadenrich-a2b9d"
        os.environ["GOOGLE_API_KEY"] = SECRET
        self.fake.routes["aiplatform.googleapis.com"] = (403, {"error": {"message": "policy"}})
        self.fake.routes["generativelanguage.googleapis.com"] = (200, GROUNDED)
        from search_silo import auth
        orig_tok = auth.google_access_token
        auth.google_access_token = lambda scopes: "fake-adc-tok"
        try:
            out = GeminiGrounded().ask("who won euro 2024")
        finally:
            auth.google_access_token = orig_tok
        self.assertEqual(out["answer"],
                         "Spain won Euro 2024, defeating England in the final. The final was played in Berlin.")
        self.assertEqual(len(self.fake.calls), 2)
        self.assertIn("aiplatform.googleapis.com", self.fake.calls[0]["url"])
        self.assertIn("generativelanguage.googleapis.com", self.fake.calls[1]["url"])

    def test_vertex_403_without_api_key_reports_missing_data(self):
        os.environ["VERTEX_PROJECT"] = "leadenrich-a2b9d"
        self.fake.routes["aiplatform.googleapis.com"] = (403, {"error": {"message": "policy"}})
        from search_silo import auth
        orig_tok = auth.google_access_token
        auth.google_access_token = lambda scopes: "fake-adc-tok"
        try:
            with self.assertRaises(ProviderError) as cm:
                GeminiGrounded().ask("q?")
        finally:
            auth.google_access_token = orig_tok
        self.assertEqual(cm.exception.status, 403)
        self.assertIn("missing_data", str(cm.exception))


if __name__ == "__main__":
    unittest.main()
