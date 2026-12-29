"""AI answer engines that return their sources through an API."""
from __future__ import annotations

from typing import Any

from ..http import request_json
from .base import Provider


class PerplexitySonar(Provider):
    name = "perplexity_sonar"
    engine = "perplexity"
    kind = "ai_answers"
    required_env = ["PERPLEXITY_API_KEY"]
    capabilities = ["ai_answer_citations"]
    notes = "Returns the answer plus the URLs it cited. Model set by PERPLEXITY_MODEL (default 'sonar')."

    def ask(self, query: str) -> dict[str, Any]:
        self.require()
        data = request_json(self.name, "POST", "https://api.perplexity.ai/chat/completions",
                            headers={"Authorization": f"Bearer {self.env('PERPLEXITY_API_KEY')}"},
                            json_body={"model": self.env("PERPLEXITY_MODEL") or "sonar",
                                       "messages": [{"role": "user", "content": query}]}, timeout=90)
        urls: list[str] = []
        for c in data.get("citations") or []:
            u = c if isinstance(c, str) else (c or {}).get("url")
            if u:
                urls.append(u)
        if not urls:
            urls = [r.get("url") for r in data.get("search_results") or [] if r.get("url")]
        choices = data.get("choices") or [{}]
        return {"answer": (choices[0].get("message") or {}).get("content") or "",
                "citations": list(dict.fromkeys(urls))}
