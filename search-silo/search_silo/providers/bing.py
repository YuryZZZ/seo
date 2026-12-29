"""Bing Webmaster Tools (owned-site data) and IndexNow (URL submission).

The Bing Web Search API was retired in August 2025, so Bing *results* come through
the SerpApi provider (engine=bing). Bing's AI Performance report has no API yet.
"""
from __future__ import annotations

import re
import urllib.parse
from datetime import datetime, timezone
from typing import Any, Callable

from ..errors import NotConfigured
from ..http import request_json
from ..models import MetricRow
from .base import Provider

BWT = "https://ssl.bing.com/webmaster/api.svc/json/"
BWT_OAUTH = "https://www.bing.com/webmaster/api.svc/json/"

# Set by the desktop app: a callable returning an OAuth access token, or None when not signed in.
TOKEN_SOURCE: "Callable[[], str | None] | None" = None
_DATE = re.compile(r"/Date\((-?\d+)")


def _date(value: Any) -> str:
    m = _DATE.search(str(value or ""))
    if not m:
        return str(value or "")
    return datetime.fromtimestamp(int(m.group(1)) / 1000, tz=timezone.utc).date().isoformat()


class BingWebmaster(Provider):
    name = "bing_webmaster"
    kind = "owned_site_data"
    required_env = ["BING_WEBMASTER_API_KEY"]
    capabilities = ["query_stats", "page_stats", "rank_and_traffic", "sites", "submit_urls"]
    notes = "AI Performance (Copilot citations) is dashboard-only; Microsoft has no API for it yet."

    def missing(self) -> list[str]:
        try:
            if TOKEN_SOURCE and TOKEN_SOURCE():
                return []
        except NotConfigured as exc:
            return super().missing() and exc.missing
        return super().missing()

    def _call(self, method: str, name: str, params: dict[str, Any] | None = None, body: Any = None) -> Any:
        token = TOKEN_SOURCE() if TOKEN_SOURCE else None
        if token:
            return request_json(self.name, method, BWT_OAUTH + name, params=params, json_body=body,
                                headers={"Authorization": f"Bearer {token}"}).get("d")
        self.require()
        p = {"apikey": self.env("BING_WEBMASTER_API_KEY"), **(params or {})}
        # apikey is a URL parameter because the vendor requires it; http.request_json redacts key parameters from error text.
        return request_json(self.name, method, BWT + name, params=p, json_body=body).get("d")

    def list_sites(self) -> list[dict[str, Any]]:
        return self._call("GET", "GetUserSites") or []

    def _rows(self, name: str, site_url: str, key_field: str, key_name: str) -> list[MetricRow]:
        rows = []
        for r in self._call("GET", name, {"siteUrl": site_url}) or []:
            imp, clk = float(r.get("Impressions", 0)), float(r.get("Clicks", 0))
            rows.append(MetricRow({key_name: str(r.get(key_field, "")), "date": _date(r.get("Date"))},
                                  clk, imp, (clk / imp) if imp else 0.0, r.get("AvgImpressionPosition")))
        return rows

    def query_stats(self, site_url: str) -> list[MetricRow]:
        return self._rows("GetQueryStats", site_url, "Query", "query")

    def page_stats(self, site_url: str) -> list[MetricRow]:
        return self._rows("GetPageStats", site_url, "Query", "page")

    def rank_and_traffic(self, site_url: str) -> list[MetricRow]:
        rows = []
        for r in self._call("GET", "GetRankAndTrafficStats", {"siteUrl": site_url}) or []:
            imp, clk = float(r.get("Impressions", 0)), float(r.get("Clicks", 0))
            rows.append(MetricRow({"date": _date(r.get("Date"))}, clk, imp, (clk / imp) if imp else 0.0))
        return rows

    def submit_urls(self, site_url: str, urls: list[str]) -> Any:
        return self._call("POST", "SubmitUrlBatch", body={"siteUrl": site_url, "urlList": urls})


class IndexNow(Provider):
    name = "indexnow"
    kind = "submission"
    required_env = ["INDEXNOW_KEY"]
    capabilities = ["submit_urls"]
    notes = "Notifies Bing, Yandex, Naver, Seznam and Yep. Google does not use IndexNow."

    def submit(self, urls: list[str], key_location: str | None = None) -> dict[str, Any]:
        self.require()
        if not urls:
            raise ValueError("no urls")
        host = urllib.parse.urlparse(urls[0]).netloc
        if any(urllib.parse.urlparse(u).netloc != host for u in urls):
            raise ValueError("all urls must share one host")
        body = {"host": host, "key": self.env("INDEXNOW_KEY"), "urlList": urls}
        if key_location:
            body["keyLocation"] = key_location
        request_json(self.name, "POST", "https://api.indexnow.org/indexnow", json_body=body)
        return {"host": host, "submitted": len(urls)}
