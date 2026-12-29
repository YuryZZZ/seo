"""Google APIs that take a plain API key: PageSpeed Insights, CrUX, Knowledge Graph.

The Custom Search JSON API is deliberately absent: Google discontinues it on 1 Jan 2027.
"""
from __future__ import annotations

from typing import Any

from ..http import request_json
from .base import Provider


class PageSpeedInsights(Provider):
    name = "google_pagespeed"
    kind = "page_quality"
    required_env = ["GOOGLE_API_KEY"]
    capabilities = ["lab_performance", "field_core_web_vitals"]

    def run(self, url: str, strategy: str = "mobile") -> dict[str, Any]:
        self.require()
        # key is a URL parameter because the vendor requires it; http.request_json redacts key parameters from error text.
        data = request_json(self.name, "GET", "https://www.googleapis.com/pagespeedonline/v5/runPagespeed",
                            params={"url": url, "strategy": strategy, "category": "performance",
                                    "key": self.env("GOOGLE_API_KEY")}, timeout=90)
        lab = data.get("lighthouseResult", {})
        field = data.get("loadingExperience", {}).get("metrics", {})
        score = lab.get("categories", {}).get("performance", {}).get("score")
        return {
            "url": url, "strategy": strategy,
            "lab_performance_score": None if score is None else round(score * 100),
            "field_data_available": bool(field),
            "field_p75": {k: v.get("percentile") for k, v in field.items()},
            "field_category": {k: v.get("category") for k, v in field.items()},
        }


class ChromeUXReport(Provider):
    name = "google_crux"
    kind = "page_quality"
    required_env = ["GOOGLE_API_KEY"]
    capabilities = ["field_core_web_vitals_p75"]
    notes = "Real-user data. Returns 404 for pages or origins without enough traffic."

    def query(self, url: str | None = None, origin: str | None = None, form_factor: str = "PHONE") -> dict[str, Any]:
        self.require()
        if bool(url) == bool(origin):
            raise ValueError("pass exactly one of url or origin")
        body = {"formFactor": form_factor, **({"url": url} if url else {"origin": origin})}
        # key is a URL parameter because the vendor requires it; http.request_json redacts key parameters from error text.
        data = request_json(self.name, "POST", "https://chromeuxreport.googleapis.com/v1/records:queryRecord",
                            params={"key": self.env("GOOGLE_API_KEY")}, json_body=body)
        metrics = data.get("record", {}).get("metrics", {})
        return {"key": data.get("record", {}).get("key", {}),
                "p75": {k: v.get("percentiles", {}).get("p75") for k, v in metrics.items()}}


class KnowledgeGraph(Provider):
    name = "google_knowledge_graph"
    kind = "entity"
    required_env = ["GOOGLE_API_KEY"]
    capabilities = ["entity_lookup"]

    def search(self, query: str, limit: int = 5, languages: str = "en") -> list[dict[str, Any]]:
        self.require()
        # key is a URL parameter because the vendor requires it; http.request_json redacts key parameters from error text.
        data = request_json(self.name, "GET", "https://kgsearch.googleapis.com/v1/entities:search",
                            params={"query": query, "limit": limit, "languages": languages,
                                    "key": self.env("GOOGLE_API_KEY")})
        out = []
        for el in data.get("itemListElement", []):
            r = el.get("result", {})
            out.append({"id": r.get("@id"), "name": r.get("name"), "types": r.get("@type", []),
                        "description": r.get("description"), "score": el.get("resultScore"),
                        "url": r.get("url")})
        return out
