"""Google APIs that take a plain API key: PageSpeed Insights, CrUX, Knowledge Graph.

The Custom Search JSON API is deliberately absent: Google discontinues it on 1 Jan 2027.
"""
from __future__ import annotations

import math
from typing import Any

from ..http import request_json
from .base import Provider


def _safe_opt_finite_float(value: Any) -> float | None:
    if value is None or isinstance(value, bool) or value == "":
        return None
    try:
        num = float(value)
    except (TypeError, ValueError, OverflowError):
        return None
    return num if math.isfinite(num) else None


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
        if not isinstance(data, dict):
            data = {}
        lab = data.get("lighthouseResult")
        lab = lab if isinstance(lab, dict) else {}
        loading = data.get("loadingExperience")
        raw_field = loading.get("metrics") if isinstance(loading, dict) else {}
        field = raw_field if isinstance(raw_field, dict) else {}
        categories = lab.get("categories")
        perf = categories.get("performance") if isinstance(categories, dict) else {}
        score_raw = perf.get("score") if isinstance(perf, dict) else None
        score = _safe_opt_finite_float(score_raw)
        return {
            "url": url, "strategy": strategy,
            "lab_performance_score": None if score is None else round(score * 100),
            "field_data_available": bool(field),
            "field_p75": {k: v.get("percentile") for k, v in field.items() if isinstance(v, dict)},
            "field_category": {k: v.get("category") for k, v in field.items() if isinstance(v, dict)},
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
        record = data.get("record") if isinstance(data, dict) else {}
        record = record if isinstance(record, dict) else {}
        raw_metrics = record.get("metrics")
        metrics = raw_metrics if isinstance(raw_metrics, dict) else {}
        rec_key = record.get("key")
        return {
            "key": rec_key if isinstance(rec_key, dict) else {},
            "p75": {
                k: (v.get("percentiles") or {}).get("p75")
                if isinstance(v.get("percentiles"), dict) else None
                for k, v in metrics.items()
                if isinstance(v, dict)
            },
        }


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
        raw_items = data.get("itemListElement") if isinstance(data, dict) else []
        items = raw_items if isinstance(raw_items, list) else []
        out = []
        for el in items:
            if not isinstance(el, dict):
                continue
            r = el.get("result")
            r = r if isinstance(r, dict) else {}
            out.append({"id": r.get("@id"), "name": r.get("name"), "types": r.get("@type", []),
                        "description": r.get("description"), "score": _safe_opt_finite_float(el.get("resultScore")),
                        "url": r.get("url")})
        return out
