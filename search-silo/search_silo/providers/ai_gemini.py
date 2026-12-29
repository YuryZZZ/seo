"""Gemini API with Google Search grounding: returns the answer and the sources Gemini cited.

Verified against Google's official docs (checked 2026-12-27 with WebFetch; the tool returned
stored copies stamped 2026-11-01/02, not a live fetch, so re-check if the API changes):

- Grounding guide: https://ai.google.dev/gemini-api/docs/generate-content/google-search
  - REST endpoint shown there:
      POST https://generativelanguage.googleapis.com/v1beta/models/{MODEL}:generateContent
  - API key header shown there: "x-goog-api-key: $GEMINI_API_KEY"
  - Enable grounding in the body with the tools array:
      "tools": [{"google_search": {}}]
    The guide says older models use a "google_search_retrieval" tool and that current models
    use "google_search". This provider only sends "google_search".
  - Default model chosen: gemini-4-neon (overridable dynamically with GEMINI_SEARCH_MODEL).
  - Response sources: candidates[0].groundingMetadata.groundingChunks[].web.uri and .web.title.
    The example also shows webSearchQueries and groundingSupports (not used here).
- REST reference: https://ai.google.dev/api/generate-content
  - Confirms the POST {model=models/*}:generateContent path on generativelanguage.googleapis.com/v1beta.
  - Its tool text only lists Function and codeExecution, so the google_search field is
    documented in the grounding guide, not the reference page.
- Answer text: candidates[0].content.parts[].text, concatenated.

Not verified: the grounding guide's table and the models page were read as summaries. Whether
every listed model accepts "google_search" was not checked against a live API call. Parsing is
defensive: a missing candidates list or groundingMetadata yields empty citations, not an error.
Redirect URIs (vertexaisearch.cloud.google.com) are kept as returned; they are not resolved.
"""
from __future__ import annotations

from typing import Any

from .. import auth
from ..errors import NotConfigured, ProviderError
from ..http import request_json
from .base import Provider

GEMINI_ENDPOINT = "https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
VERTEX_ENDPOINT = (
    "https://{location}-aiplatform.googleapis.com/v1/projects/{project}/locations/{location}"
    "/publishers/google/models/{model}:generateContent"
)
VERTEX_GLOBAL_ENDPOINT = (
    "https://aiplatform.googleapis.com/v1/projects/{project}/locations/global"
    "/publishers/google/models/{model}:generateContent"
)
CLOUD_SCOPE = "https://www.googleapis.com/auth/cloud-platform"
DEFAULT_MODEL = "gemini-4-neon"


class GeminiGrounded(Provider):
    name = "gemini_grounded"
    engine = "gemini"
    kind = "ai_answers"
    required_env = []
    capabilities = ["ai_answer_citations"]
    notes = ("Vertex AI Gemini (ADC/service account, zero API keys) with Google Search grounding; "
             "falls back to GEMINI_API_KEY only when VERTEX_PROJECT is unset. "
             "Model set by GEMINI_SEARCH_MODEL (default 'gemini-4-neon').")

    def _vertex_project(self) -> str:
        explicit = (self.env("VERTEX_PROJECT") or "").strip()
        if explicit:
            return explicit
        if (self.env("K_SERVICE") or self.env("CLOUD_RUN_JOB")) and not (self.env("GEMINI_API_KEY") or "").strip():
            return (self.env("GOOGLE_CLOUD_PROJECT") or self.env("GCP_PROJECT") or "").strip()
        return ""

    def _vertex_location(self) -> str:
        return (self.env("VERTEX_LOCATION") or "global").strip()

    def _api_key(self) -> str:
        return (self.env("GEMINI_API_KEY") or self.env("GOOGLE_API_KEY") or "").strip()

    def is_configured(self) -> bool:
        return bool(self._vertex_project() or self._api_key())

    def missing(self) -> list[str]:
        if self.is_configured():
            return []
        return ["GEMINI_API_KEY", "VERTEX_PROJECT"]

    def require(self) -> None:
        if not self.is_configured():
            raise NotConfigured(self.name, self.missing())

    def ask(self, query: str, model: str | None = None) -> dict[str, Any]:
        self.require()
        chosen = (model or "").strip() or self.env("GEMINI_SEARCH_MODEL") or DEFAULT_MODEL
        if chosen.startswith("models/"):
            chosen = chosen[len("models/"):]
        model = chosen
        project = self._vertex_project()
        api_key = self._api_key()
        data: dict[str, Any]
        if project:
            loc = self._vertex_location()
            url = (
                VERTEX_GLOBAL_ENDPOINT.format(project=project, model=model)
                if loc == "global"
                else VERTEX_ENDPOINT.format(project=project, location=loc, model=model)
            )
            token = auth.google_access_token([CLOUD_SCOPE])
            headers = {"Authorization": f"Bearer {token}"}
            body = {
                "contents": [{"role": "user", "parts": [{"text": query}]}],
                "tools": [{"google_search": {}}],
            }
            try:
                data = request_json(
                    self.name, "POST", url,
                    headers=headers,
                    json_body=body,
                    timeout=90,
                )
            except ProviderError as exc:
                if exc.status == 403 and api_key:
                    data = request_json(
                        self.name, "POST", GEMINI_ENDPOINT.format(model=model),
                        headers={"x-goog-api-key": api_key},
                        json_body={
                            "contents": [{"parts": [{"text": query}]}],
                            "tools": [{"google_search": {}}],
                        },
                        timeout=90,
                    )
                elif exc.status == 403:
                    raise ProviderError(
                        self.name,
                        403,
                        f"missing_data: Vertex AI returned HTTP 403 ({exc}); no GEMINI_API_KEY/GOOGLE_API_KEY configured for fallback",
                    ) from exc
                else:
                    raise
        else:
            url = GEMINI_ENDPOINT.format(model=model)
            headers = {"x-goog-api-key": api_key}
            body = {
                "contents": [{"parts": [{"text": query}]}],
                "tools": [{"google_search": {}}],
            }
            data = request_json(
                self.name, "POST", url,
                headers=headers,
                json_body=body,
                timeout=90,
            )
        candidates = data.get("candidates") or [{}]
        first = candidates[0] if isinstance(candidates[0], dict) else {}

        parts = ((first.get("content") or {}).get("parts")) or []
        answer = "".join(p.get("text", "") for p in parts if isinstance(p, dict))

        # Keep first occurrence order; keep the first non-empty title seen for each URI.
        seen: dict[str, str] = {}
        grounding = first.get("groundingMetadata") or {}
        for chunk in grounding.get("groundingChunks") or []:
            web = (chunk or {}).get("web") or {}
            uri = web.get("uri")
            if not uri:
                continue
            title = web.get("title") or ""
            if uri not in seen or (not seen[uri] and title):
                seen[uri] = title

        return {"answer": answer,
                "citations": list(seen.keys()),
                "citation_titles": list(seen.values())}
