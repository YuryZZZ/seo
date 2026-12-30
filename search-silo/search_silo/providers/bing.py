"""Bing Webmaster Tools (owned-site data) and IndexNow (URL submission).

The Bing Web Search API was retired in August 2025, so Bing *results* come through
the SerpApi provider (engine=bing). Bing's AI Performance report has no API yet.
"""
from __future__ import annotations

import math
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


def _safe_ctr(clicks: float, impressions: float) -> float:
    if not impressions:
        return 0.0
    try:
        ctr = clicks / impressions
    except (ZeroDivisionError, OverflowError):
        return 0.0
    return ctr if math.isfinite(ctr) else 0.0


def _safe_netloc(url: Any) -> str:
    if not isinstance(url, str):
        raise ValueError("invalid url")
    raw = url.strip()
    if not raw:
        raise ValueError("invalid url")
    try:
        parsed = urllib.parse.urlparse(raw)
        _ = parsed.port
    except ValueError as exc:
        raise ValueError(f"invalid url: {raw[:120]}") from exc
    if (
        parsed.scheme.lower() not in ("http", "https")
        or not parsed.netloc
        or not parsed.hostname
        or any(c.isspace() for c in parsed.netloc)
    ):
        raise ValueError(f"invalid url: {raw[:120]}")
    return parsed.netloc


def _date(value: Any) -> str:
    m = _DATE.search(str(value or ""))
    if not m:
        return str(value or "")
    try:
        return datetime.fromtimestamp(int(m.group(1)) / 1000, tz=timezone.utc).date().isoformat()
    except (ValueError, OverflowError, OSError):
        return str(value or "")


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
            res = request_json(self.name, method, BWT_OAUTH + name, params=params, json_body=body,
                               headers={"Authorization": f"Bearer {token}"})
            return res.get("d") if isinstance(res, dict) else None
        self.require()
        p = {"apikey": self.env("BING_WEBMASTER_API_KEY"), **(params or {})}
        # apikey is a URL parameter because the vendor requires it; http.request_json redacts key parameters from error text.
        res = request_json(self.name, method, BWT + name, params=p, json_body=body)
        return res.get("d") if isinstance(res, dict) else None

    def list_sites(self) -> list[dict[str, Any]]:
        raw = self._call("GET", "GetUserSites")
        return [item for item in raw if isinstance(item, dict)] if isinstance(raw, list) else []

    def _rows(self, name: str, site_url: str, key_field: str, key_name: str) -> list[MetricRow]:
        rows = []
        raw = self._call("GET", name, {"siteUrl": site_url})
        items = raw if isinstance(raw, list) else []
        for r in items:
            if not isinstance(r, dict):
                continue
            imp = _safe_finite_float(r.get("Impressions", 0), 0.0)
            clk = _safe_finite_float(r.get("Clicks", 0), 0.0)
            pos = _safe_opt_finite_float(r.get("AvgImpressionPosition"))
            key_val = r.get(key_field)
            rows.append(MetricRow({key_name: "" if key_val is None else str(key_val), "date": _date(r.get("Date"))},
                                  clk, imp, _safe_ctr(clk, imp), pos))
        return rows

    def query_stats(self, site_url: str) -> list[MetricRow]:
        return self._rows("GetQueryStats", site_url, "Query", "query")

    def page_stats(self, site_url: str) -> list[MetricRow]:
        return self._rows("GetPageStats", site_url, "Query", "page")

    def rank_and_traffic(self, site_url: str) -> list[MetricRow]:
        rows = []
        raw = self._call("GET", "GetRankAndTrafficStats", {"siteUrl": site_url})
        items = raw if isinstance(raw, list) else []
        for r in items:
            if not isinstance(r, dict):
                continue
            imp = _safe_finite_float(r.get("Impressions", 0), 0.0)
            clk = _safe_finite_float(r.get("Clicks", 0), 0.0)
            rows.append(MetricRow({"date": _date(r.get("Date"))}, clk, imp, _safe_ctr(clk, imp)))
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
        host = _safe_netloc(urls[0])
        if any(_safe_netloc(u) != host for u in urls):
            raise ValueError("all urls must share one host")
        body = {"host": host, "key": self.env("INDEXNOW_KEY"), "urlList": urls}
        if key_location:
            _safe_netloc(key_location)
            body["keyLocation"] = key_location
        request_json(self.name, "POST", "https://api.indexnow.org/indexnow", json_body=body)
        return {"host": host, "submitted": len(urls)}
