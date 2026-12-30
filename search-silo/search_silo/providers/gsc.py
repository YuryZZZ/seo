"""Google Search Console. Auth is keyless (service account / ADC), never an API key."""
from __future__ import annotations

import math
import urllib.parse
from typing import Any

from ..auth import GSC_SCOPE, google_access_token
from ..errors import NotConfigured
from ..http import request_json
from ..models import MetricRow
from .base import Provider

BASE = "https://searchconsole.googleapis.com"
GENERATIVE_AI_TYPES = {"web", "webMultimodal", "discover"}
GENERATIVE_AI_MIN_START_DATE = "2026-05-18"
GENERATIVE_AI_ALLOWED_DIMS = {"page", "device", "country", "date"}
GENERATIVE_AI_FORBIDDEN_DIMS = {"query", "searchAppearance"}


def _safe_finite_float(value: Any, default: float = 0.0) -> float:
    if value is None or isinstance(value, bool):
        return default
    try:
        num = float(value)
    except (TypeError, ValueError, OverflowError):
        return default
    return num if math.isfinite(num) else default


def _safe_opt_finite_float(value: Any) -> float | None:
    if value is None or isinstance(value, bool) or value == "":
        return None
    try:
        num = float(value)
    except (TypeError, ValueError, OverflowError):
        return None
    return num if math.isfinite(num) else None


def generative_ai_share(overall_rows: list[MetricRow], genai_rows: list[MetricRow]) -> dict[str, float | None]:
    """Compute generativeAi / overall click and impression share without double-counting."""
    overall_clicks = sum(_safe_finite_float(r.clicks, 0.0) for r in overall_rows)
    overall_impr = sum(_safe_finite_float(r.impressions, 0.0) for r in overall_rows)
    genai_clicks = sum(_safe_finite_float(r.clicks, 0.0) for r in genai_rows)
    genai_impr = sum(_safe_finite_float(r.impressions, 0.0) for r in genai_rows)
    return {
        "overall_clicks": overall_clicks,
        "genai_clicks": genai_clicks,
        "click_share": round(genai_clicks / overall_clicks, 4) if overall_clicks > 0 else None,
        "overall_impressions": overall_impr,
        "genai_impressions": genai_impr,
        "impression_share": round(genai_impr / overall_impr, 4) if overall_impr > 0 else None,
    }


class GoogleSearchConsole(Provider):
    name = "google_search_console"
    kind = "owned_site_data"
    capabilities = ["search_analytics", "generative_ai_analytics", "sites", "sitemaps", "url_inspection"]
    notes = ("Keyless: add the runner's service account as a user on the Search Console "
             "property. Returns data only for sites you own.")
    last_truncated: bool = False   # set by every search_analytics call; see its docstring

    def _token(self) -> str:
        return google_access_token([GSC_SCOPE])

    def missing(self) -> list[str]:
        try:
            self._token()
            return []
        except NotConfigured as exc:
            return exc.missing

    def _call(self, method: str, path: str, body: Any = None) -> Any:
        return request_json(self.name, method, BASE + path, json_body=body,
                            headers={"Authorization": f"Bearer {self._token()}"})

    @staticmethod
    def _site(site_url: str) -> str:
        if not isinstance(site_url, str) or not site_url.strip():
            raise ValueError("site_url must be a non-empty string")
        return urllib.parse.quote(site_url, safe="")

    def list_sites(self) -> list[dict[str, Any]]:
        data = self._call("GET", "/webmasters/v3/sites")
        raw = data.get("siteEntry") if isinstance(data, dict) else []
        return [item for item in raw if isinstance(item, dict)] if isinstance(raw, list) else []

    def list_sitemaps(self, site_url: str) -> list[dict[str, Any]]:
        data = self._call("GET", f"/webmasters/v3/sites/{self._site(site_url)}/sitemaps")
        raw = data.get("sitemap") if isinstance(data, dict) else []
        return [item for item in raw if isinstance(item, dict)] if isinstance(raw, list) else []

    def inspect_url(self, site_url: str, url: str, language: str = "en-GB") -> dict[str, Any]:
        body = {"inspectionUrl": url, "siteUrl": site_url, "languageCode": language}
        data = self._call("POST", "/v1/urlInspection/index:inspect", body)
        res = data.get("inspectionResult") if isinstance(data, dict) else {}
        return res if isinstance(res, dict) else {}

    def search_analytics(
        self,
        site_url: str,
        start_date: str,
        end_date: str,
        dimensions: list[str] | None = None,
        search_type: str = "web",
        generative_ai: bool = False,
        row_limit: int = 25000,
        max_rows: int = 100000,
    ) -> list[MetricRow]:
        """Search Analytics rows. `generative_ai=True` asks for the AI-features slice
        (AI Overviews / AI Mode), available since 9 Dec 2026 with data from 18 May 2026.

        For `generative_ai=True`: enforces `start_date >= "2026-05-18"`, strips forbidden
        `query` / `searchAppearance` dimensions to prevent HTTP 400, and omits `position`.

        Returns a list, as before. `self.last_truncated` is set on every call: True when `max_rows`
        stopped the paging after a full page, so more rows may exist and the result is incomplete;
        False otherwise. Check it before treating the totals as the full window."""
        if isinstance(row_limit, bool) or not isinstance(row_limit, int) or row_limit <= 0:
            raise ValueError("row_limit must be a positive integer")
        if isinstance(max_rows, bool) or not isinstance(max_rows, int) or max_rows < 0:
            raise ValueError("max_rows must be a non-negative integer")
        if generative_ai:
            if search_type not in GENERATIVE_AI_TYPES:
                raise ValueError(f"generative_ai needs search_type in {sorted(GENERATIVE_AI_TYPES)}")
            if start_date < GENERATIVE_AI_MIN_START_DATE:
                start_date = GENERATIVE_AI_MIN_START_DATE
            raw_dims = dimensions if dimensions is not None else ["page"]
            dims = [d for d in raw_dims if d not in GENERATIVE_AI_FORBIDDEN_DIMS and d in GENERATIVE_AI_ALLOWED_DIMS]
            if not dims:
                dims = ["page"]
        else:
            dims = dimensions or ["query", "page"]
        rows: list[MetricRow] = []
        self.last_truncated = False
        start = 0
        while start < max_rows:
            body: dict[str, Any] = {"startDate": start_date, "endDate": end_date, "dimensions": dims,
                                    "type": search_type, "rowLimit": row_limit, "startRow": start}
            if generative_ai:
                body["scope"] = "generativeAi"
            data = self._call("POST", f"/webmasters/v3/sites/{self._site(site_url)}/searchAnalytics/query", body)
            raw_batch = data.get("rows") if isinstance(data, dict) else []
            batch = raw_batch if isinstance(raw_batch, list) else []
            for r in batch:
                if not isinstance(r, dict):
                    continue
                raw_keys = r.get("keys")
                keys_list = raw_keys if isinstance(raw_keys, list) else []
                pos = None if generative_ai else _safe_opt_finite_float(r.get("position"))
                rows.append(MetricRow(
                    dict(zip(dims, keys_list)),
                    _safe_finite_float(r.get("clicks"), 0.0),
                    _safe_finite_float(r.get("impressions"), 0.0),
                    _safe_finite_float(r.get("ctr"), 0.0),
                    pos,
                ))
            if len(batch) < row_limit:
                break
            start += row_limit
            if start >= max_rows:
                self.last_truncated = True   # a full page came back and the cap stops further paging
        return rows

    def branded_classification(
        self,
        site_url: str,
        start_date: str,
        end_date: str,
        search_type: str = "web",
        row_limit: int = 25000,
    ) -> list[MetricRow]:
        """Separate query-unfiltered call fetching `brandedClassification` rows (Dec 2026 GSC API)."""
        return self.search_analytics(
            site_url,
            start_date,
            end_date,
            dimensions=["brandedClassification"],
            search_type=search_type,
            generative_ai=False,
            row_limit=row_limit,
        )
