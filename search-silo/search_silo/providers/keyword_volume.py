"""Keyword search volume from official sources: DataForSEO and the Google Ads API.

Verification log (checked 2026-12-27 against the official docs):

DataForSEO (Google Ads keyword data, live endpoint)
  - Endpoint, POST:  https://api.dataforseo.com/v3/keywords_data/google_ads/search_volume/live
    https://docs.dataforseo.com/v3/keywords_data/google_ads/search_volume/live/   VERIFIED
  - Auth: HTTP Basic (login:password), Content-Type application/json.          VERIFIED
  - Body: a JSON array with one task object:
      [{"keywords": [...], "location_code": 2840, "language_code": "en"}]          VERIFIED
  - Max keywords per task: 1000 ("Up to 1000 keywords per keywords array").      VERIFIED
    Each keyword: up to 80 characters and 10 words (not enforced here).
  - Live endpoints: each call holds one task; max 12 requests per minute per
    account on Google Ads Live endpoints.                                       VERIFIED
  - Response: top-level status_code (20000 = success); tasks[].result[] items
    with keyword, competition ("HIGH"/"MEDIUM"/"LOW"/null), search_volume, cpc
    (USD), monthly_searches[] {year, month, search_volume}.                     VERIFIED
  - location_code 2840 (United States) appears in the official example.          VERIFIED
  - location_code 2826 (United Kingdom) and the other country codes below come
    from a third-party table (api.seoreviewtools.com/documentation/locations/),
    NOT from the official DataForSEO page, which only lists 2840 and points to
    a CSV we could not parse.                                                  UNVERIFIED (official)
  - language_code "en" appears in the official example.                         VERIFIED
    "de", "fr", "es": the official languages page could not be read.           UNVERIFIED

Google Ads API (KeywordPlanIdeaService.GenerateKeywordHistoricalMetrics)
  - API version: v26 is the newest version in the official docs. Released
    14 Oct 2026 (developers.google.com/ads/blog/posts/2026/10/announcing-v26-of-google-ads-api).
    v23 sunset is estimated for Feb 2027 (developers.google.com/ads/blog/posts/2026/10/google-ads-api-release-and-sunset).  VERIFIED
  - REST path: POST https://googleads.googleapis.com/{version}/customers/{customerId}:generateKeywordHistoricalMetrics
    (confirmed in the v18 REST reference; the v26 REST page could not be read). VERIFIED (v18 path)
  - Headers: Authorization: Bearer <token>; developer-token: <token>;
    login-customer-id only when acting as a manager account.
    (developers.google.com/google-ads/api/rest/auth)                             VERIFIED
  - OAuth scope: https://www.googleapis.com/auth/adwords                        VERIFIED
  - Max keywords per request: 10,000. Max geo_target_constants: 10.
    (developers.google.com/google-ads/api/docs/keyword-planning/generate-historical-metrics) VERIFIED
  - Body fields (camelCase in REST): keywords[], geoTargetConstants[]
    ("geoTargetConstants/{id}"), language ("languageConstants/{id}"),
    historicalMetricsOptions.includeAverageCpc.                                 VERIFIED
    Language 1000 (English) appears in the official sample. Geo 2840 appears in
    the official sample. Language 1001/1002/1003 and geo 2826, 2372, 2036,
    2124, 2276, 2250, 2724 are from third-party tables only.                    UNVERIFIED (official)
  - Response: results[] with text, closeVariants[], keywordMetrics
    (avgMonthlySearches, monthlySearchVolumes[] {year, month, monthlySearches},
    competition, competitionIndex, lowTopOfPageBidMicros, highTopOfPageBidMicros,
    averageCpcMicros when includeAverageCpc is true).                          VERIFIED (guide page, snake_case)
    Close variants are merged, so some requested keywords come back only as
    closeVariants and are absent from results. Those are omitted, not guessed.
  - Field types: int64 values arrive as JSON strings, so they are coerced.     STANDARD protobuf JSON mapping
  - monthly_search_volumes.month: the docs do not state the type. The code
    samples call .name on it, which suggests an enum (JANUARY...). Both an
    integer and an enum name are accepted.                                      UNVERIFIED
  - competition values (LOW/MEDIUM/HIGH) and the UNSPECIFIED/UNKNOWN values
    were not listed on the pages read.                                          UNVERIFIED
  - Bids and average CPC are in micros of the account currency. DataForSEO CPC
    is in USD. The two are not interchangeable.

Nothing here invents a value: a keyword the API did not return is absent from
the output, and an unmapped country or language raises ValueError.

Pacing and partial results: batches run in order with SLEEP(min_seconds_between_batches)
between consecutive requests (DataForSEO 5 s for the 12 requests/minute limit; Google Ads
1 s). A batch that raises ProviderError is recorded in volumes_detailed()["failed_batches"]
and the loop continues, so rows already paid for are kept.
"""
from __future__ import annotations

import base64
import math
import time
from typing import Any, Callable

from .. import auth
from ..errors import ProviderError
from ..http import redact, request_json
from .base import Provider

# Pause hook between batch requests. Tests replace it with a recording fake.
SLEEP: Callable[[float], None] = time.sleep

# Country code -> numeric geo target ID (Google geo target constant criterion ID,
# which DataForSEO's location_code uses as well). See the verification log above.
GEO_IDS: dict[str, int] = {
    "gb": 2826,  # United Kingdom        (2826: third-party table only)
    "us": 2840,  # United States         (2840: official example)
    "ie": 2372,  # Ireland               (third-party table only)
    "au": 2036,  # Australia             (third-party table only)
    "ca": 2124,  # Canada                (third-party table only)
    "de": 2276,  # Germany               (third-party table only)
    "fr": 2250,  # France                (third-party table only)
    "es": 2724,  # Spain                 (third-party table only)
}

# Language code -> (DataForSEO language_code, Google Ads language constant ID)
LANGUAGE_IDS: dict[str, tuple[str, int]] = {
    "en": ("en", 1000),  # 1000 = English (official sample); "en" official
    "de": ("de", 1001),  # German: unverified
    "fr": ("fr", 1002),  # French: unverified
    "es": ("es", 1003),  # Spanish: unverified
}

GOOGLE_ADS_SCOPE = "https://www.googleapis.com/auth/adwords"
GOOGLE_ADS_DEFAULT_VERSION = "v26"
DATAFORSEO_MAX_KEYWORDS = 1000
GOOGLE_ADS_MAX_KEYWORDS = 10000
_OK = 20000  # DataForSEO success status_code
_UNKNOWN_COMPETITION = {"UNSPECIFIED", "UNKNOWN"}
_MONTH_NAMES = {name: i for i, name in enumerate(
    ["JANUARY", "FEBRUARY", "MARCH", "APRIL", "MAY", "JUNE", "JULY", "AUGUST",
     "SEPTEMBER", "OCTOBER", "NOVEMBER", "DECEMBER"], 1)}


def _geo_id(country: str) -> int:
    key = (country or "").strip().lower()
    if key not in GEO_IDS:
        raise ValueError(f"unmapped country '{country}'; add it to GEO_IDS rather than guessing an ID")
    return GEO_IDS[key]


def _language(language: str) -> tuple[str, int]:
    key = (language or "").strip().lower()
    if key not in LANGUAGE_IDS:
        raise ValueError(f"unmapped language '{language}'; add it to LANGUAGE_IDS rather than guessing an ID")
    return LANGUAGE_IDS[key]


def _clean(keywords: list[str]) -> list[str]:
    """Trim, collapse whitespace, drop empties and case-insensitive duplicates, keep order."""
    seen: set[str] = set()
    out: list[str] = []
    for raw in keywords:
        kw = " ".join(str(raw).split())
        if not kw or kw.lower() in seen:
            continue
        seen.add(kw.lower())
        out.append(kw)
    return out


def _batches(items: list[str], size: int) -> list[list[str]]:
    return [items[i:i + size] for i in range(0, len(items), size)]


def _int_or_none(value: Any) -> int | None:
    if value is None or value == "" or isinstance(value, bool):
        return None
    if isinstance(value, float):
        if not math.isfinite(value):
            return None
        return int(value)
    try:
        return int(value)
    except (TypeError, ValueError, OverflowError):
        return None


def _float_or_none(value: Any) -> float | None:
    if value is None or value == "" or isinstance(value, bool):
        return None
    try:
        num = float(value)
    except (TypeError, ValueError, OverflowError):
        return None
    return num if math.isfinite(num) else None


def _run_batches(batches: list[list[str]], fetch: Callable[[list[str]], list[dict]],
                 pause_seconds: float) -> tuple[list[dict], list[tuple[int, int, ProviderError]]]:
    """Call fetch() for each batch in order, pausing between consecutive requests.

    A ProviderError fails only its own batch: rows from earlier batches are kept and
    the loop continues. Returns (rows, failures) where each failure is
    (batch_number starting at 1, keyword_count, exception).
    """
    rows: list[dict] = []
    failures: list[tuple[int, int, ProviderError]] = []
    for number, batch in enumerate(batches, start=1):
        if number > 1:
            SLEEP(pause_seconds)
        try:
            rows.extend(fetch(batch))
        except ProviderError as exc:
            failures.append((number, len(batch), exc))
    return rows, failures


def _detailed(rows: list[dict], batch_count: int,
              failures: list[tuple[int, int, ProviderError]]) -> dict:
    return {"rows": rows,
            "batches": batch_count,
            "failed_batches": [{"batch": n, "keywords": k, "error": str(exc)[:200]}
                               for n, k, exc in failures],
            "complete": not failures}


class DataForSeoKeywords(Provider):
    name = "dataforseo_keywords"
    kind = "keyword_volume"
    required_env = ["DATAFORSEO_LOGIN", "DATAFORSEO_PASSWORD"]
    capabilities = ["search_volume"]
    notes = ("DataForSEO Google Ads search volume (live). Paid per request. "
             "Live Google Ads endpoints are limited to 12 requests per minute per account.")
    URL = "https://api.dataforseo.com/v3/keywords_data/google_ads/search_volume/live"
    min_seconds_between_batches = 5.0  # 12 requests per minute on live endpoints

    def _auth_header(self) -> str:
        raw = f"{self.env('DATAFORSEO_LOGIN')}:{self.env('DATAFORSEO_PASSWORD')}".encode("utf-8")
        return "Basic " + base64.b64encode(raw).decode("ascii")

    def volumes(self, keywords: list[str], country: str = "gb", language: str = "en") -> list[dict]:
        """Rows only. Raises ProviderError when every batch failed; partial rows are returned."""
        rows, batch_count, failures = self._collect(keywords, country, language)
        if failures and len(failures) == batch_count:
            raise failures[0][2]
        return rows

    def volumes_detailed(self, keywords: list[str], country: str = "gb", language: str = "en") -> dict:
        rows, batch_count, failures = self._collect(keywords, country, language)
        return _detailed(rows, batch_count, failures)

    def _collect(self, keywords: list[str], country: str, language: str):
        self.require()
        geo = _geo_id(country)
        dfs_lang, _ = _language(language)
        batches = _batches(_clean(keywords), DATAFORSEO_MAX_KEYWORDS)

        def fetch(batch: list[str]) -> list[dict]:
            body = [{"keywords": batch, "location_code": geo, "language_code": dfs_lang}]
            data = request_json(self.name, "POST", self.URL,
                                headers={"Authorization": self._auth_header()}, json_body=body)
            self._check(data)
            out: list[dict] = []
            tasks = data.get("tasks") if isinstance(data, dict) else None
            for task in (tasks if isinstance(tasks, list) else []):
                if not isinstance(task, dict):
                    continue
                self._check(task)
                res_items = task.get("result")
                for item in (res_items if isinstance(res_items, list) else []):
                    if not isinstance(item, dict) or item.get("keyword") is None:
                        continue
                    out.append(self._normalise(item))
            return out

        rows, failures = _run_batches(batches, fetch, self.min_seconds_between_batches)
        return rows, len(batches), failures

    def _check(self, obj: dict) -> None:
        if not isinstance(obj, dict):
            return
        code = obj.get("status_code")
        if code is not None and code != _OK:
            raise ProviderError(self.name, code, redact(str(obj.get("status_message") or "unknown error")))

    def _normalise(self, item: dict) -> dict:
        monthly = []
        raw_monthly = item.get("monthly_searches")
        for m in (raw_monthly if isinstance(raw_monthly, list) else []):
            if not isinstance(m, dict):
                continue
            year = _int_or_none(m.get("year"))
            month = _month(m.get("month"))
            searches = _int_or_none(m.get("search_volume"))
            if year is None or month is None or searches is None:
                continue
            monthly.append({"year": year, "month": month, "searches": searches})
        return {"keyword": str(item["keyword"]),
                "avg_monthly_searches": _int_or_none(item.get("search_volume")),
                "competition": item.get("competition"),
                "cpc": _float_or_none(item.get("cpc")),
                "monthly": monthly,
                "source": self.name}


class GoogleAdsKeywordPlanner(Provider):
    name = "google_ads_keyword_planner"
    kind = "keyword_volume"
    required_env = ["GOOGLE_ADS_DEVELOPER_TOKEN", "GOOGLE_ADS_CUSTOMER_ID"]
    capabilities = ["search_volume"]
    notes = ("Google Ads Keyword Planner historical metrics via the Google Ads REST API. "
             "Needs a Google Ads account and developer token; the token is used for real "
             "accounts, test accounts have no real volume data.")

    min_seconds_between_batches = 1.0

    def _version(self) -> str:
        return self.env("GOOGLE_ADS_API_VERSION") or GOOGLE_ADS_DEFAULT_VERSION

    def volumes(self, keywords: list[str], country: str = "gb", language: str = "en") -> list[dict]:
        """Rows only. Raises ProviderError when every batch failed; partial rows are returned."""
        rows, batch_count, failures = self._collect(keywords, country, language)
        if failures and len(failures) == batch_count:
            raise failures[0][2]
        return rows

    def volumes_detailed(self, keywords: list[str], country: str = "gb", language: str = "en") -> dict:
        rows, batch_count, failures = self._collect(keywords, country, language)
        return _detailed(rows, batch_count, failures)

    def _collect(self, keywords: list[str], country: str, language: str):
        self.require()
        geo = _geo_id(country)
        _, lang_id = _language(language)
        kws = _clean(keywords)
        if not kws:
            return [], 0, []
        customer = self.env("GOOGLE_ADS_CUSTOMER_ID").replace("-", "")
        url = (f"https://googleads.googleapis.com/{self._version()}/customers/"
               f"{customer}:generateKeywordHistoricalMetrics")
        headers = {"Authorization": f"Bearer {auth.google_access_token([GOOGLE_ADS_SCOPE])}",
                   "developer-token": self.env("GOOGLE_ADS_DEVELOPER_TOKEN")}
        login = self.env("GOOGLE_ADS_LOGIN_CUSTOMER_ID").replace("-", "")
        if login:
            headers["login-customer-id"] = login
        batches = _batches(kws, GOOGLE_ADS_MAX_KEYWORDS)

        def fetch(batch: list[str]) -> list[dict]:
            body = {"keywords": batch,
                    "geoTargetConstants": [f"geoTargetConstants/{geo}"],
                    "language": f"languageConstants/{lang_id}",
                    "historicalMetricsOptions": {"includeAverageCpc": True}}
            data = request_json(self.name, "POST", url, headers=headers, json_body=body)
            out: list[dict] = []
            results = data.get("results") if isinstance(data, dict) else None
            for result in (results if isinstance(results, list) else []):
                if not isinstance(result, dict) or result.get("text") is None:
                    continue
                out.append(self._normalise(result))
            return out

        rows, failures = _run_batches(batches, fetch, self.min_seconds_between_batches)
        return rows, len(batches), failures

    def _normalise(self, result: dict) -> dict:
        raw_metrics = result.get("keywordMetrics")
        metrics = raw_metrics if isinstance(raw_metrics, dict) else {}
        monthly = []
        raw_monthly = metrics.get("monthlySearchVolumes")
        for m in (raw_monthly if isinstance(raw_monthly, list) else []):
            if not isinstance(m, dict):
                continue
            year = _int_or_none(m.get("year"))
            month = _month(m.get("month"))
            searches = _int_or_none(m.get("monthlySearches"))
            if year is None or month is None or searches is None:
                continue
            monthly.append({"year": year, "month": month, "searches": searches})
        comp = metrics.get("competition")
        micros = _int_or_none(metrics.get("averageCpcMicros"))
        return {"keyword": str(result["text"]),
                "avg_monthly_searches": _int_or_none(metrics.get("avgMonthlySearches")),
                "competition": None if comp in _UNKNOWN_COMPETITION else comp,
                "cpc": micros / 1_000_000 if micros is not None else None,
                "monthly": monthly,
                "source": self.name}


def _month(value: Any) -> int | None:
    """Accept an integer month or a MonthOfYear enum name (the enum form is unverified)."""
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, int):
        return value if 1 <= value <= 12 else None
    text = str(value).strip().upper()
    if text.isdigit():
        num = int(text)
        return num if 1 <= num <= 12 else None
    return _MONTH_NAMES.get(text)


KEYWORDS_EVERYWHERE_URL = "https://api.keywordseverywhere.com/v1/get_keyword_data"
KEYWORDS_EVERYWHERE_MAX_KEYWORDS = 100
_KE_CURRENCY = {"gb": "gbp", "us": "usd", "ie": "eur", "au": "aud", "ca": "cad", "de": "eur", "fr": "eur", "es": "eur"}


class KeywordsEverywhere(Provider):
    name = "keywords_everywhere"
    engine = "google"
    kind = "keyword_volume"
    required_env = ["KEYWORDS_EVERYWHERE_API_KEY"]
    capabilities = ["search_volume"]
    notes = (
        "Keywords Everywhere REST API (POST /v1/get_keyword_data). "
        "Returns monthly search volume, CPC, competition score, and 12-month trend "
        "at a fraction of DataForSEO cost."
    )

    min_seconds_between_batches = 0.5

    def volumes(self, keywords: list[str], country: str = "gb", language: str = "en") -> list[dict]:
        """Rows only. Raises ProviderError when every batch failed; partial rows are returned."""
        rows, batch_count, failures = self._collect(keywords, country, language)
        if failures and len(failures) == batch_count:
            raise failures[0][2]
        return rows

    def volumes_detailed(self, keywords: list[str], country: str = "gb", language: str = "en") -> dict:
        rows, batch_count, failures = self._collect(keywords, country, language)
        return _detailed(rows, batch_count, failures)

    def _collect(self, keywords: list[str], country: str, language: str):
        del language  # Keywords Everywhere scopes by country + dataSource=gkp
        self.require()
        cc = (country or "gb").strip().lower()
        currency = _KE_CURRENCY.get(cc, "usd")
        kws = _clean(keywords)
        if not kws:
            return [], 0, []
        key = self.env("KEYWORDS_EVERYWHERE_API_KEY")
        headers = {
            "Authorization": f"Bearer {key}",
            "Accept": "application/json",
            "Content-Type": "application/x-www-form-urlencoded",
        }
        batches = _batches(kws, KEYWORDS_EVERYWHERE_MAX_KEYWORDS)

        def fetch(batch: list[str]) -> list[dict]:
            import urllib.parse
            params: list[tuple[str, str]] = [
                ("dataSource", "gkp"),
                ("country", cc),
                ("currency", currency),
            ]
            for kw in batch:
                params.append(("kw[]", kw))
            form_body = urllib.parse.urlencode(params).encode("utf-8")
            data = request_json(
                self.name,
                "POST",
                KEYWORDS_EVERYWHERE_URL,
                headers=headers,
                raw_body=form_body,
            )
            out: list[dict] = []
            for item in data.get("data") or []:
                if not isinstance(item, dict) or item.get("keyword") is None:
                    continue
                out.append(self._normalise(item))
            return out

        rows, failures = _run_batches(batches, fetch, self.min_seconds_between_batches)
        return rows, len(batches), failures

    def _normalise(self, item: dict) -> dict:
        cpc_obj = item.get("cpc")
        cpc_val: float | None = None
        if isinstance(cpc_obj, dict):
            cpc_val = _float_or_none(cpc_obj.get("value"))
        else:
            cpc_val = _float_or_none(cpc_obj)
        monthly = []
        raw_trend = item.get("trend")
        for m in (raw_trend if isinstance(raw_trend, list) else []):
            if not isinstance(m, dict):
                continue
            month = _month(m.get("month"))
            searches = _int_or_none(m.get("value"))
            year = _int_or_none(m.get("year"))
            if year is None or month is None or searches is None:
                continue
            monthly.append({"year": year, "month": month, "searches": searches})
        return {
            "keyword": str(item["keyword"]),
            "avg_monthly_searches": _int_or_none(item.get("vol")),
            "competition": item.get("competition"),
            "cpc": cpc_val,
            "monthly": monthly,
            "source": self.name,
        }
