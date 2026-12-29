"""OpenAI Responses API with the hosted web search tool enabled.

Used to measure whether a site is cited in ChatGPT-style answers.

VERIFIED against OpenAI's official docs on 2026-12-27:

* Guide: https://developers.openai.com/api/docs/guides/tools-web-search
  (redirects from https://platform.openai.com/docs/guides/tools-web-search)
  - Endpoint: POST https://api.openai.com/v1/responses (the curl examples use this URL).
  - Tool entry in the request: {"type": "web_search"}. No version suffix is shown.
    The page says "web_search_preview" remains only for legacy integrations and
    recommends "web_search" for new integrations.
  - Citations: each annotation is an object with "type": "url_citation" and fields
    "url", "title", "start_index", "end_index". They sit in
    output[] (type "message") -> content[] (type "output_text") -> annotations[].
  - Models: the guide's examples use "gpt-6.3-astra" and recommend it for new
    integrations. It also names "gpt-6.2-sol" as a migration target.
  - The model page for gpt-5-mini (checked the same day) reports the model as shut down,
    so it is not used here.

NOT independently confirmed:
  - That the request field "input" accepts a plain string. The examples use it,
    but I did not read the schema.
  - Access to gpt-6.3-astra and web search depends on the account. If it is not
    available, OpenAI returns an error, which surfaces as ProviderError.
  - The docs page shows no "last updated" date.

Parsing is defensive: the answer text is read from output[] message content, and
citations are every object in the whole JSON with type "url_citation" and a "url".
"""
from __future__ import annotations

from typing import Any

from ..http import request_json
from .base import Provider

DEFAULT_MODEL = "gpt-6.3-astra"  # used in every web search example in the OpenAI guide
RESPONSES_URL = "https://api.openai.com/v1/responses"


def _collect_url_citations(node: Any, out: list[str]) -> None:
    """Walk the whole JSON in document order and collect url_citation urls."""
    if isinstance(node, dict):
        url = node.get("url")
        if node.get("type") == "url_citation" and isinstance(url, str) and url:
            out.append(url)
        for value in node.values():
            _collect_url_citations(value, out)
    elif isinstance(node, list):
        for value in node:
            _collect_url_citations(value, out)


def _answer_text(data: dict[str, Any]) -> str:
    parts: list[str] = []
    for item in data.get("output") or []:
        if not isinstance(item, dict) or item.get("type") != "message":
            continue
        for block in item.get("content") or []:
            if isinstance(block, dict) and block.get("type") == "output_text":
                text = block.get("text")
                if isinstance(text, str):
                    parts.append(text)
    if parts:
        return "".join(parts)
    top = data.get("output_text")
    return top if isinstance(top, str) else ""


class OpenAIWebSearch(Provider):
    name = "openai_web_search"
    engine = "chatgpt"
    kind = "ai_answers"
    required_env = ["OPENAI_API_KEY"]
    capabilities = ["ai_answer_citations"]
    notes = ("Asks the OpenAI Responses API with the web_search tool and returns the URLs it cited. "
             "Model set by OPENAI_SEARCH_MODEL (default 'gpt-6.3-astra').")

    def ask(self, query: str) -> dict[str, Any]:
        self.require()
        model = self.env("OPENAI_SEARCH_MODEL") or DEFAULT_MODEL
        data = request_json(self.name, "POST", RESPONSES_URL,
                            headers={"Authorization": f"Bearer {self.env('OPENAI_API_KEY')}"},
                            json_body={"model": model,
                                       "tools": [{"type": "web_search"}],
                                       "input": query},
                            timeout=120)
        urls: list[str] = []
        _collect_url_citations(data, urls)
        return {"answer": _answer_text(data), "citations": list(dict.fromkeys(urls))}
