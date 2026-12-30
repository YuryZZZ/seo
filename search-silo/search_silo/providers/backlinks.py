"""Real backlink data from the DataForSEO Backlinks API.

VERIFICATION RECORD (checked 2026-12-27 against the official DataForSEO docs,
via WebFetch of the pages below; the fetch tool returns a summary, not raw text,
so field names should be re-checked against a live response before relying on them):

- Endpoint (verified): POST https://api.dataforseo.com/v3/backlinks/summary/live
  Source: https://docs.dataforseo.com/v3/backlinks/summary/live/
- Endpoint (verified): POST https://api.dataforseo.com/v3/backlinks/referring_domains/live
  Source: https://docs.dataforseo.com/v3/backlinks/referring_domains/live/
- Auth (verified): HTTP Basic, base64 of "login:password". Credentials come from
  https://app.dataforseo.com/api-access (named on the summary page).
- Request body (verified): a JSON array of task objects. Each Live call carries one
  task, e.g. [{"target": "example.com"}]. Domains go without https:// and www.
- Parameters used (verified): "target" (required); "limit" for referring_domains
  (default 100, max 1000). All other parameters are left at the API defaults.
- Response envelope (verified): top level has "status_code" and "status_message";
  each entry in "tasks" has "status_code", "status_message" and "result" (array).
  Doc examples show 20000 as success.
- Summary result fields used (verified on the summary page): "target", "first_seen",
  "rank", "backlinks", "backlinks_spam_score", "referring_domains",
  "referring_main_domains", "broken_backlinks".
  Mapping decision: the task's "spam_score" output key is filled from the API's
  "backlinks_spam_score" field.
- referring_domains result (verified): result[0] holds "items" (array); each item has
  "domain", "rank", "backlinks", "first_seen" (verified on the referring_domains page).
  Items are returned in the API's order and not re-sorted.

UNVERIFIED:
- The full status_code table (meaning of 20000 vs other codes, e.g. 40xxx/50xxx) was
  not fetched; only the doc examples were seen. The code treats any value other than
  20000 as an error.
- The rank scale: the default rank_scale is one_thousand per the summary page. No
  rank_scale is sent, so ranks are on the API default scale.
- No live API call was made, so the response shapes are documented, not tested live.

House rule: this provider never fabricates data. Missing fields come back as None,
an empty result comes back as None or [], and failures raise ProviderError or
NotConfigured.
"""
from __future__ import annotations

import base64
import math
from typing import Any

from ..errors import ProviderError
from ..http import request_json
from .base import Provider

API_BASE = "https://api.dataforseo.com/v3/"
OK_STATUS = 20000


def _finite_metric(value: Any) -> int | float | None:
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, int):
        return value
    if isinstance(value, float):
        return value if math.isfinite(value) else None
    try:
        num = float(value)
    except (TypeError, ValueError, OverflowError):
        return None
    if not math.isfinite(num):
        return None
    return int(num) if num.is_integer() else num


class DataForSeoBacklinks(Provider):
    name = "dataforseo_backlinks"
    kind = "authority"
    required_env = ["DATAFORSEO_LOGIN", "DATAFORSEO_PASSWORD"]
    capabilities = ["backlink_summary", "referring_domains"]
    notes = "DataForSEO Backlinks API (paid, pay per request). Real backlink data for any domain."

    def _auth_header(self) -> str:
        raw = f"{self.env('DATAFORSEO_LOGIN')}:{self.env('DATAFORSEO_PASSWORD')}".encode("utf-8")
        return "Basic " + base64.b64encode(raw).decode("ascii")

    @staticmethod
    def _target(domain: str) -> str:
        if not isinstance(domain, str):
            raise ValueError("domain must be a non-empty string")
        target = domain.strip()
        if not target:
            raise ValueError("domain must be a non-empty string")
        return target

    def _post(self, endpoint: str, task: dict[str, Any]) -> dict[str, Any] | None:
        """POST one live task. Returns result[0] of the task, or None when the API
        returned no result. Raises ProviderError on any non-20000 status."""
        data = request_json(self.name, "POST", API_BASE + endpoint,
                            headers={"Authorization": self._auth_header()},
                            json_body=[task])
        if not isinstance(data, dict):
            raise ProviderError(self.name, None, "unexpected response shape")
        top = data.get("status_code")
        if top != OK_STATUS:
            raise ProviderError(self.name, None,
                                f"DataForSEO status {top}: {data.get('status_message')}")
        tasks = data.get("tasks")
        for item in (tasks if isinstance(tasks, list) else []):
            if not isinstance(item, dict):
                continue
            code = item.get("status_code")
            if code != OK_STATUS:
                raise ProviderError(self.name, None,
                                    f"DataForSEO task status {code}: {item.get('status_message')}")
            results = item.get("result")
            if isinstance(results, list) and results and isinstance(results[0], dict):
                return results[0]
        return None

    def summary(self, domain: str) -> dict[str, Any]:
        self.require()
        target = self._target(domain)
        row = self._post("backlinks/summary/live", {"target": target}) or {}
        return {
            "domain": target,
            "backlinks": _finite_metric(row.get("backlinks")),
            "referring_domains": _finite_metric(row.get("referring_domains")),
            "referring_main_domains": _finite_metric(row.get("referring_main_domains")),
            "rank": _finite_metric(row.get("rank")),
            "spam_score": _finite_metric(row.get("backlinks_spam_score")),
            "broken_backlinks": _finite_metric(row.get("broken_backlinks")),
            "first_seen": row.get("first_seen"),
            "source": self.name,
        }

    def summaries(self, domains: list[str]) -> dict[str, Any]:
        self.require()
        results: list[dict[str, Any]] = []
        failed: list[dict[str, str]] = []
        for domain in domains:
            try:
                results.append(self.summary(domain))
            except ProviderError as exc:
                failed.append({"domain": domain, "error": str(exc)})
        return {"results": results, "failed": failed}

    def referring_domains(self, domain: str, limit: int = 100) -> list[dict[str, Any]]:
        self.require()
        if isinstance(limit, bool) or not isinstance(limit, int) or not 1 <= limit <= 1000:
            raise ValueError("limit must be between 1 and 1000")
        target = self._target(domain)
        result = self._post("backlinks/referring_domains/live",
                            {"target": target, "limit": limit}) or {}
        raw_items = result.get("items")
        items = raw_items if isinstance(raw_items, list) else []
        out: list[dict[str, Any]] = []
        for item in items[:limit]:
            if not isinstance(item, dict):
                continue
            out.append({
                "domain": item.get("domain"),
                "rank": _finite_metric(item.get("rank")),
                "backlinks": _finite_metric(item.get("backlinks")),
                "first_seen": item.get("first_seen"),
            })
        return out
