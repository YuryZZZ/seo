"""Google Analytics 4 (GA4) Data API v1beta & Admin API Client for SEO/GEO Framework.

Supports OAuth2 Bearer tokens, Service Account credentials, and Application
Default Credentials (ADC) with rate limiting, no-redirect HTTP safety, and
automatic credential redaction in errors and logs.
"""

from __future__ import annotations

import logging
import os
import re
import time
import urllib.parse
from typing import Any, Dict, List, Optional, Sequence, Tuple, Union

import requests

try:
    from src.api_client import APIError, RateLimiter
    from .service_registry import BudgetLimitExceeded, enforce_service_budget, get_service_contract
except ImportError:  # pragma: no cover - fallback for direct script imports
    from api_client import APIError, RateLimiter
    from apis.service_registry import BudgetLimitExceeded, enforce_service_budget, get_service_contract

try:  # pragma: no cover - optional dependency fallback
    import google.auth
    from google.auth.transport.requests import Request as GoogleAuthRequest
    from google.oauth2 import service_account
except ImportError:  # pragma: no cover
    google = None  # type: ignore[assignment]
    GoogleAuthRequest = None  # type: ignore[assignment,misc]
    service_account = None  # type: ignore[assignment]

logger = logging.getLogger(__name__)

DEFAULT_DATA_API_BASE_URL = "https://analyticsdata.googleapis.com/v1beta"
DEFAULT_ADMIN_API_BASE_URL = "https://analyticsadmin.googleapis.com/v1beta"
GA4_READONLY_SCOPE = "https://www.googleapis.com/auth/analytics.readonly"

_PROPERTY_ID_RE = re.compile(r"^[A-Za-z0-9_-]+$")
_RETRYABLE_STATUS_CODES = {429, 500, 502, 503, 504}

_INT_METRICS = {
    "screenPageViews",
    "activeUsers",
    "totalUsers",
    "newUsers",
    "sessions",
    "engagedSessions",
    "conversions",
    "keyEvents",
    "eventCount",
}

_FLOAT_METRICS = {
    "averageSessionDuration",
    "bounceRate",
    "engagementRate",
    "sessionConversionRate",
    "userConversionRate",
    "totalRevenue",
    "screenPageViewsPerSession",
}

AI_REFERRAL_SOURCES: Tuple[str, ...] = (
    "chatgpt.com",
    "chat.openai.com",
    "openai.com",
    "perplexity.ai",
    "claude.ai",
    "anthropic.com",
    "copilot.microsoft.com",
    "gemini.google.com",
    "bard.google.com",
)

_REDACTION_PATTERNS: Tuple[Tuple[re.Pattern[str], str], ...] = (
    (re.compile(r"Bearer\s+[A-Za-z0-9\-._~+/]+=*", re.IGNORECASE), "Bearer [REDACTED]"),
    (re.compile(r"ya29\.[A-Za-z0-9\-_]+"), "[REDACTED]"),
    (re.compile(r"AIza[0-9A-Za-z\-_]{16,}"), "[REDACTED]"),
    (re.compile(r"1//[0-9A-Za-z\-_]+"), "[REDACTED]"),
    (
        re.compile(
            r"-----BEGIN [A-Z ]*PRIVATE KEY-----[\s\S]*?-----END [A-Z ]*PRIVATE KEY-----",
            re.MULTILINE,
        ),
        "[REDACTED_PRIVATE_KEY]",
    ),
    (
        re.compile(
            r"([?&](?:key|access_token|token|client_secret|api_key|refresh_token)=)[^&\s]+",
            re.IGNORECASE,
        ),
        r"\1[REDACTED]",
    ),
    (
        re.compile(
            r'(["\']?(?:access_token|refresh_token|client_secret|private_key|api_key|authorization|secret)["\']?\s*[:=]\s*["\']?)([^"\'\s,}&]+)(["\']?)',
            re.IGNORECASE,
        ),
        r"\1[REDACTED]\3",
    ),
)

_SENSITIVE_KEYS = {
    "access_token",
    "refresh_token",
    "client_secret",
    "private_key",
    "private_key_id",
    "api_key",
    "token",
    "authorization",
    "secret",
    "password",
    "credential",
}


class GoogleAnalyticsError(APIError):
    """Base error for Google Analytics 4 API client operations."""


class GoogleAnalyticsAuthError(GoogleAnalyticsError):
    """Raised when GA4 credentials are missing, invalid, or rejected."""


class GoogleAnalyticsRateLimitError(GoogleAnalyticsError):
    """Raised when GA4 API rate limits (HTTP 429) are exhausted."""

    def __init__(
        self,
        message: str,
        status_code: Optional[int] = 429,
        response: Optional[Dict[str, Any]] = None,
        retry_after: Optional[float] = None,
    ):
        super().__init__(message, status_code=status_code, response=response)
        self.retry_after = retry_after


class GoogleAnalyticsValidationError(GoogleAnalyticsError, ValueError):
    """Raised when client arguments or GA4 request parameters are invalid."""


def redact_credentials(text: str, extra_secrets: Optional[Sequence[str]] = None) -> str:
    """Redact tokens, API keys, and private keys from error or log strings."""
    if not text:
        return text
    sanitized = str(text)
    if extra_secrets:
        for secret in extra_secrets:
            if secret and len(secret) >= 4:
                sanitized = sanitized.replace(secret, "[REDACTED]")
    for pattern, replacement in _REDACTION_PATTERNS:
        sanitized = pattern.sub(replacement, sanitized)
    return sanitized


def _redact_obj(value: Any, extra_secrets: Optional[Sequence[str]] = None) -> Any:
    """Recursively redact sensitive fields from response payloads."""
    if isinstance(value, str):
        return redact_credentials(value, extra_secrets=extra_secrets)
    if isinstance(value, dict):
        sanitized: Dict[str, Any] = {}
        for key, item in value.items():
            key_lower = str(key).lower()
            if any(sensitive in key_lower for sensitive in _SENSITIVE_KEYS) and isinstance(item, str):
                sanitized[key] = "[REDACTED]"
            else:
                sanitized[key] = _redact_obj(item, extra_secrets=extra_secrets)
        return sanitized
    if isinstance(value, list):
        return [_redact_obj(item, extra_secrets=extra_secrets) for item in value]
    return value


def _validate_https_url(url: str, label: str) -> str:
    """Ensure API base URLs strictly use HTTPS with a valid host."""
    if not isinstance(url, str):
        raise GoogleAnalyticsValidationError(f"{label} must be a valid https:// URL.")
    cleaned = url.strip().rstrip("/")
    if not cleaned or any(ord(ch) < 32 or ord(ch) == 127 for ch in cleaned):
        raise GoogleAnalyticsValidationError(f"{label} must be a valid https:// URL.")
    try:
        parsed = urllib.parse.urlparse(cleaned)
        _ = parsed.port
    except ValueError as exc:
        raise GoogleAnalyticsValidationError(f"{label} must be a valid https:// URL.") from exc
    if parsed.scheme.lower() != "https" or not parsed.netloc:
        raise GoogleAnalyticsValidationError(f"{label} must be a valid https:// URL.")
    return cleaned


def _coerce_dimensions(
    dimensions: Optional[Sequence[Union[str, Dict[str, str]]]],
) -> List[Dict[str, str]]:
    if not dimensions:
        return []
    result: List[Dict[str, str]] = []
    for dim in dimensions:
        if isinstance(dim, str):
            name = dim.strip()
            if not name:
                raise GoogleAnalyticsValidationError("Dimension name cannot be empty.")
            result.append({"name": name})
        elif isinstance(dim, dict) and dim.get("name"):
            result.append(dim)
        else:
            raise GoogleAnalyticsValidationError("Each dimension must be a non-empty string or {'name': ...} dict.")
    return result


def _coerce_metrics(
    metrics: Optional[Sequence[Union[str, Dict[str, str]]]],
) -> List[Dict[str, str]]:
    if not metrics:
        return []
    result: List[Dict[str, str]] = []
    for metric in metrics:
        if isinstance(metric, str):
            name = metric.strip()
            if not name:
                raise GoogleAnalyticsValidationError("Metric name cannot be empty.")
            result.append({"name": name})
        elif isinstance(metric, dict) and metric.get("name"):
            result.append(metric)
        else:
            raise GoogleAnalyticsValidationError("Each metric must be a non-empty string or {'name': ...} dict.")
    return result


def _convert_metric_value(name: str, raw_value: Any, metric_type: str = "") -> Union[int, float]:
    """Convert GA4 string metric values into int or float safely."""
    if raw_value is None or raw_value == "":
        return 0 if (metric_type == "TYPE_INTEGER" or name in _INT_METRICS) else 0.0
    try:
        if metric_type == "TYPE_INTEGER" or (not metric_type and name in _INT_METRICS):
            return int(float(raw_value))
        if metric_type in {"TYPE_FLOAT", "TYPE_CURRENCY", "TYPE_SECONDS"} or name in _FLOAT_METRICS:
            return float(raw_value)
        num = float(raw_value)
        return int(num) if num.is_integer() else num
    except (TypeError, ValueError):
        return 0 if name in _INT_METRICS else 0.0


def _parse_report_rows(payload: Dict[str, Any]) -> List[Dict[str, Any]]:
    """Flatten GA4 Data API report rows into typed dictionaries."""
    if not isinstance(payload, dict):
        return []
    rows = payload.get("rows") or []
    if not rows:
        return []

    dim_headers = [h.get("name", f"dim_{idx}") for idx, h in enumerate(payload.get("dimensionHeaders") or [])]
    metric_headers = [
        (h.get("name", f"metric_{idx}"), h.get("type", ""))
        for idx, h in enumerate(payload.get("metricHeaders") or [])
    ]

    parsed_rows: List[Dict[str, Any]] = []
    for row in rows:
        item: Dict[str, Any] = {}
        dim_values = row.get("dimensionValues") or []
        metric_values = row.get("metricValues") or []

        for idx, dim_name in enumerate(dim_headers):
            val = dim_values[idx].get("value", "") if idx < len(dim_values) else ""
            item[dim_name] = val

        for idx, (metric_name, metric_type) in enumerate(metric_headers):
            raw_val = metric_values[idx].get("value") if idx < len(metric_values) else None
            item[metric_name] = _convert_metric_value(metric_name, raw_val, metric_type=metric_type)

        parsed_rows.append(item)
    return parsed_rows


def _parse_retry_after(header_value: Optional[str]) -> Optional[float]:
    if not header_value:
        return None
    try:
        seconds = float(header_value.strip())
        return max(0.0, seconds)
    except ValueError:
        return None


class GoogleAnalyticsClient:
    """Client for Google Analytics 4 Data API v1beta and Admin API v1beta."""

    service_name = "google_analytics"

    def __init__(
        self,
        access_token: Optional[str] = None,
        property_id: Optional[Union[str, int]] = None,
        *,
        credentials: Optional[Any] = None,
        service_account_file: Optional[str] = None,
        service_account_info: Optional[Dict[str, Any]] = None,
        use_adc: bool = False,
        scopes: Optional[Sequence[str]] = None,
        base_url: Optional[str] = None,
        admin_base_url: str = DEFAULT_ADMIN_API_BASE_URL,
        timeout: Optional[int] = None,
        max_retries: Optional[int] = None,
        calls_per_second: float = 5.0,
        max_backoff_seconds: float = 8.0,
        session: Optional[requests.Session] = None,
    ) -> None:
        self.contract = self._load_contract()
        resolved_base = base_url or (self.contract.base_url if self.contract else None) or DEFAULT_DATA_API_BASE_URL
        self.base_url = _validate_https_url(resolved_base, "base_url")
        self.admin_base_url = _validate_https_url(admin_base_url, "admin_base_url")

        self.timeout = int(timeout if timeout is not None else (self.contract.timeout_s if self.contract else 30))
        self.max_retries = int(
            max_retries
            if max_retries is not None
            else (self.contract.retry_policy.max_attempts if self.contract else 3)
        )
        self.max_backoff_seconds = float(max_backoff_seconds)
        self.scopes = list(scopes) if scopes else [GA4_READONLY_SCOPE]
        self.rate_limiter = RateLimiter(calls_per_second=calls_per_second)
        self.session = session or requests.Session()
        self.last_budget_event = None

        env_property = os.getenv("GA4_PROPERTY_ID") or os.getenv("GOOGLE_ANALYTICS_PROPERTY_ID")
        self.property_id: Optional[str] = str(property_id).strip() if property_id is not None else (
            env_property.strip() if env_property else None
        )

        self._access_token: Optional[str] = self._clean_bearer(access_token) if access_token is not None else None
        self._credentials: Optional[Any] = credentials
        self._service_account_info = service_account_info
        self._service_account_file = service_account_file
        self._use_adc = use_adc
        self._auth_mode: str = "unconfigured"

        self._initialize_auth()

    @classmethod
    def _load_contract(cls):
        try:
            return get_service_contract(cls.service_name)
        except KeyError:
            return None

    @staticmethod
    def _clean_bearer(token: str) -> str:
        cleaned = token.strip()
        if cleaned.lower().startswith("bearer "):
            return cleaned[7:].strip()
        return cleaned

    def _initialize_auth(self) -> None:
        if self._credentials is not None:
            self._auth_mode = "oauth2_credentials"
            return

        if self._access_token is not None:
            self._auth_mode = "bearer_token" if self._access_token else "unconfigured"
            return

        if self._service_account_info is not None:
            self._credentials = self._load_service_account_from_info(self._service_account_info)
            self._auth_mode = "service_account_info"
            return

        if self._service_account_file is not None:
            self._credentials = self._load_service_account_from_file(self._service_account_file)
            self._auth_mode = "service_account_file"
            return

        env_token = (
            os.getenv("GA4_ACCESS_TOKEN")
            or os.getenv("GOOGLE_ANALYTICS_ACCESS_TOKEN")
            or os.getenv("GOOGLE_ANALYTICS_API_KEY")
            or os.getenv("GCP_ACCESS_TOKEN")
        )
        if env_token:
            self._access_token = self._clean_bearer(env_token)
            self._auth_mode = "bearer_token"
            return

        env_sa_file = os.getenv("GOOGLE_APPLICATION_CREDENTIALS")
        if env_sa_file:
            self._credentials = self._load_service_account_from_file(env_sa_file)
            self._auth_mode = "service_account_env"
            return

        if self._use_adc:
            self._credentials = self._load_adc_credentials()
            self._auth_mode = "adc"

    def _load_service_account_from_info(self, info: Dict[str, Any]) -> Any:
        if service_account is None:
            raise GoogleAnalyticsAuthError("google-auth is required for service account credentials.")
        try:
            return service_account.Credentials.from_service_account_info(info, scopes=self.scopes)
        except Exception as exc:
            secrets = [str(info.get("private_key", "")), str(info.get("private_key_id", ""))]
            raise GoogleAnalyticsAuthError(
                f"Failed to load service account info: {redact_credentials(str(exc), secrets)}"
            ) from exc

    def _load_service_account_from_file(self, file_path: str) -> Any:
        if service_account is None:
            raise GoogleAnalyticsAuthError("google-auth is required for service account credentials.")
        if not file_path or not file_path.strip():
            raise GoogleAnalyticsAuthError("Service account file path cannot be empty.")
        try:
            return service_account.Credentials.from_service_account_file(file_path.strip(), scopes=self.scopes)
        except Exception as exc:
            raise GoogleAnalyticsAuthError(
                f"Failed to load service account file: {redact_credentials(str(exc))}"
            ) from exc

    def _load_adc_credentials(self) -> Any:
        if google is None:
            raise GoogleAnalyticsAuthError("google-auth is required for Application Default Credentials (ADC).")
        try:
            creds, _ = google.auth.default(scopes=self.scopes)
            return creds
        except Exception as exc:
            raise GoogleAnalyticsAuthError(
                f"Failed to load Application Default Credentials: {redact_credentials(str(exc))}"
            ) from exc

    def _secret_values(self) -> List[str]:
        secrets: List[str] = []
        if self._access_token:
            secrets.append(self._access_token)
        if self._credentials is not None:
            for attr in ("token", "refresh_token", "client_secret"):
                val = getattr(self._credentials, attr, None)
                if isinstance(val, str) and val:
                    secrets.append(val)
        if isinstance(self._service_account_info, dict):
            for key in ("private_key", "private_key_id", "client_secret"):
                val = self._service_account_info.get(key)
                if isinstance(val, str) and val:
                    secrets.append(val)
        return secrets

    def _resolve_bearer_token(self) -> str:
        if self._credentials is not None:
            token = getattr(self._credentials, "token", None)
            is_valid = getattr(self._credentials, "valid", None)
            is_expired = getattr(self._credentials, "expired", False)
            if not token or is_valid is False or is_expired:
                if GoogleAuthRequest is None:
                    raise GoogleAnalyticsAuthError("google-auth transport is required to refresh credentials.")
                try:
                    self._credentials.refresh(GoogleAuthRequest())
                except Exception as exc:
                    raise GoogleAnalyticsAuthError(
                        f"Failed to refresh Google Analytics credentials: {redact_credentials(str(exc), self._secret_values())}"
                    ) from exc
                token = getattr(self._credentials, "token", None)
            if not token:
                raise GoogleAnalyticsAuthError("Refreshed credentials did not provide an access token.")
            return token

        if self._access_token:
            return self._access_token

        raise GoogleAnalyticsAuthError(
            "Google Analytics OAuth2 / Bearer / ADC credentials are required. "
            "Pass access_token, credentials, service_account_file, service_account_info, or set use_adc=True."
        )

    def _auth_headers(self) -> Dict[str, str]:
        token = self._resolve_bearer_token()
        return {
            "Authorization": f"Bearer {token}",
            "Accept": "application/json",
            "Content-Type": "application/json",
        }

    def _normalize_property_resource(self, property_id: Optional[Union[str, int]] = None) -> str:
        target = self.property_id if property_id is None else str(property_id).strip()
        if not target:
            raise GoogleAnalyticsValidationError("GA4 property_id is required and cannot be empty.")

        if target.startswith("properties/"):
            clean_id = target[len("properties/"):].strip()
        else:
            clean_id = target

        if not clean_id or not _PROPERTY_ID_RE.match(clean_id):
            raise GoogleAnalyticsValidationError(
                f"Invalid GA4 property_id '{target}'. Expected numeric ID or 'properties/<id>'."
            )
        return f"properties/{clean_id}"

    def _enforce_budget(self, cost_units: float) -> None:
        try:
            self.last_budget_event = enforce_service_budget(self.service_name, units=cost_units)
        except KeyError:
            self.last_budget_event = None
        except BudgetLimitExceeded:
            raise

    def _extract_error_payload(self, response: requests.Response, secrets: Sequence[str]) -> Dict[str, Any]:
        try:
            raw = response.json()
            if isinstance(raw, dict):
                return _redact_obj(raw, extra_secrets=secrets)
            return {"raw_data": _redact_obj(raw, extra_secrets=secrets)}
        except ValueError:
            return {"raw_text": redact_credentials(response.text or "", extra_secrets=secrets)}

    def _request(
        self,
        method: str,
        endpoint: str,
        *,
        base_url: Optional[str] = None,
        params: Optional[Dict[str, Any]] = None,
        json_body: Optional[Dict[str, Any]] = None,
        cost_units: float = 1.0,
    ) -> Dict[str, Any]:
        target_base = base_url or self.base_url
        url = f"{target_base}/{endpoint.lstrip('/')}" if endpoint else target_base
        self._enforce_budget(cost_units)

        attempts = max(1, self.max_retries)
        for attempt in range(1, attempts + 1):
            self.rate_limiter.wait()
            headers = self._auth_headers()
            secrets = self._secret_values()

            try:
                response = self.session.request(
                    method=method,
                    url=url,
                    headers=headers,
                    params=params,
                    json=json_body,
                    timeout=self.timeout,
                    allow_redirects=False,
                )
            except requests.exceptions.RequestException as exc:
                safe_msg = redact_credentials(str(exc), extra_secrets=secrets)
                is_transient = isinstance(exc, (requests.exceptions.Timeout, requests.exceptions.ConnectionError))
                if is_transient and attempt < attempts:
                    time.sleep(min(2 ** (attempt - 1), self.max_backoff_seconds))
                    continue
                logger.error("Google Analytics network error for %s: %s", url, safe_msg)
                raise GoogleAnalyticsError(f"Network error contacting Google Analytics API: {safe_msg}") from exc

            status = int(response.status_code)

            if 300 <= status < 400:
                logger.warning("Blocked HTTP redirect (%s) from %s", status, url)
                raise GoogleAnalyticsError(
                    f"HTTP redirect ({status}) blocked for security.",
                    status_code=status,
                )

            if status in (401, 403):
                err_payload = self._extract_error_payload(response, secrets)
                raise GoogleAnalyticsAuthError(
                    f"Google Analytics authentication/authorization failed (HTTP {status}).",
                    status_code=status,
                    response=err_payload,
                )

            if status == 429:
                retry_after = _parse_retry_after(response.headers.get("Retry-After"))
                err_payload = self._extract_error_payload(response, secrets)
                if attempt < attempts:
                    delay = retry_after if retry_after is not None else float(2 ** (attempt - 1))
                    time.sleep(min(delay, self.max_backoff_seconds))
                    continue
                raise GoogleAnalyticsRateLimitError(
                    "Google Analytics API rate limit exceeded (HTTP 429).",
                    status_code=429,
                    response=err_payload,
                    retry_after=retry_after,
                )

            if status in _RETRYABLE_STATUS_CODES:
                err_payload = self._extract_error_payload(response, secrets)
                if attempt < attempts:
                    time.sleep(min(float(2 ** (attempt - 1)), self.max_backoff_seconds))
                    continue
                raise GoogleAnalyticsError(
                    f"Google Analytics API server error (HTTP {status}).",
                    status_code=status,
                    response=err_payload,
                )

            if status >= 400:
                err_payload = self._extract_error_payload(response, secrets)
                raise GoogleAnalyticsError(
                    f"Google Analytics API request failed (HTTP {status}).",
                    status_code=status,
                    response=err_payload,
                )

            if not getattr(response, "text", None) or not str(response.text).strip():
                return {}

            try:
                data = response.json()
            except ValueError as exc:
                raise GoogleAnalyticsError(
                    "Invalid JSON response from Google Analytics API.",
                    status_code=status,
                ) from exc

            return data if isinstance(data, dict) else {"data": data}

        raise GoogleAnalyticsError("Google Analytics API request failed after retries.")  # pragma: no cover

    def run_report(
        self,
        property_id: Optional[Union[str, int]] = None,
        *,
        date_ranges: List[Dict[str, str]],
        metrics: Sequence[Union[str, Dict[str, str]]],
        dimensions: Optional[Sequence[Union[str, Dict[str, str]]]] = None,
        dimension_filter: Optional[Dict[str, Any]] = None,
        metric_filter: Optional[Dict[str, Any]] = None,
        limit: int = 10000,
        offset: int = 0,
        order_bys: Optional[List[Dict[str, Any]]] = None,
        keep_empty_rows: bool = False,
    ) -> Dict[str, Any]:
        """Execute a GA4 Data API v1beta :runReport query."""
        property_resource = self._normalize_property_resource(property_id)
        if not date_ranges:
            raise GoogleAnalyticsValidationError("date_ranges must be provided and cannot be empty.")
        coerced_metrics = _coerce_metrics(metrics)
        if not coerced_metrics:
            raise GoogleAnalyticsValidationError("metrics must be provided and cannot be empty.")
        if limit <= 0:
            raise GoogleAnalyticsValidationError("limit must be greater than 0.")
        if offset < 0:
            raise GoogleAnalyticsValidationError("offset cannot be negative.")

        body: Dict[str, Any] = {
            "dateRanges": date_ranges,
            "metrics": coerced_metrics,
            "limit": int(limit),
            "offset": int(offset),
            "keepEmptyRows": bool(keep_empty_rows),
        }
        coerced_dims = _coerce_dimensions(dimensions)
        if coerced_dims:
            body["dimensions"] = coerced_dims
        if dimension_filter:
            body["dimensionFilter"] = dimension_filter
        if metric_filter:
            body["metricFilter"] = metric_filter
        if order_bys:
            body["orderBys"] = order_bys

        return self._request("POST", f"{property_resource}:runReport", json_body=body)

    def run_realtime_report(
        self,
        property_id: Optional[Union[str, int]] = None,
        *,
        metrics: Sequence[Union[str, Dict[str, str]]],
        dimensions: Optional[Sequence[Union[str, Dict[str, str]]]] = None,
        dimension_filter: Optional[Dict[str, Any]] = None,
        metric_filter: Optional[Dict[str, Any]] = None,
        limit: int = 10000,
        minute_ranges: Optional[List[Dict[str, int]]] = None,
    ) -> Dict[str, Any]:
        """Execute a GA4 Data API v1beta :runRealtimeReport query."""
        property_resource = self._normalize_property_resource(property_id)
        coerced_metrics = _coerce_metrics(metrics)
        if not coerced_metrics:
            raise GoogleAnalyticsValidationError("metrics must be provided and cannot be empty.")
        if limit <= 0:
            raise GoogleAnalyticsValidationError("limit must be greater than 0.")

        body: Dict[str, Any] = {
            "metrics": coerced_metrics,
            "limit": int(limit),
        }
        coerced_dims = _coerce_dimensions(dimensions)
        if coerced_dims:
            body["dimensions"] = coerced_dims
        if dimension_filter:
            body["dimensionFilter"] = dimension_filter
        if metric_filter:
            body["metricFilter"] = metric_filter
        if minute_ranges:
            body["minuteRanges"] = minute_ranges

        return self._request("POST", f"{property_resource}:runRealtimeReport", json_body=body)

    def list_properties(
        self,
        account_id: Optional[Union[str, int]] = None,
        *,
        filter_expr: Optional[str] = None,
        page_size: int = 50,
        page_token: Optional[str] = None,
        show_deleted: bool = False,
    ) -> Dict[str, Any]:
        """List accessible GA4 properties using the GA4 Admin API v1beta."""
        if page_size <= 0:
            raise GoogleAnalyticsValidationError("page_size must be greater than 0.")

        if account_id is not None or filter_expr is not None:
            resolved_filter = filter_expr
            if account_id is not None:
                raw_acc = str(account_id).strip()
                clean_acc = raw_acc[len("accounts/"):] if raw_acc.startswith("accounts/") else raw_acc
                if not clean_acc or not _PROPERTY_ID_RE.match(clean_acc):
                    raise GoogleAnalyticsValidationError("Invalid GA4 account_id.")
                resolved_filter = f"parent:accounts/{clean_acc}"

            params: Dict[str, Any] = {
                "filter": resolved_filter,
                "pageSize": int(page_size),
                "showDeleted": str(bool(show_deleted)).lower(),
            }
            if page_token:
                params["pageToken"] = page_token

            raw = self._request("GET", "properties", base_url=self.admin_base_url, params=params)
            properties = []
            for prop in raw.get("properties") or []:
                resource_name = prop.get("name", "")
                prop_id = resource_name.split("/")[-1] if "/" in resource_name else resource_name
                properties.append(
                    {
                        "property_id": prop_id,
                        "resource_name": resource_name,
                        "display_name": prop.get("displayName", ""),
                        "property_type": prop.get("propertyType", ""),
                        "time_zone": prop.get("timeZone", ""),
                        "currency_code": prop.get("currencyCode", ""),
                    }
                )
            return {
                "status": "ok" if properties else "empty",
                "properties": properties,
                "count": len(properties),
                "next_page_token": raw.get("nextPageToken"),
                "raw": raw,
            }

        params = {"pageSize": int(page_size)}
        if page_token:
            params["pageToken"] = page_token
        raw = self._request("GET", "accountSummaries", base_url=self.admin_base_url, params=params)

        properties: List[Dict[str, Any]] = []
        for summary in raw.get("accountSummaries") or []:
            acc_name = summary.get("account", "")
            acc_display = summary.get("displayName", "")
            for prop_summary in summary.get("propertySummaries") or []:
                resource_name = prop_summary.get("property", "")
                prop_id = resource_name.split("/")[-1] if "/" in resource_name else resource_name
                properties.append(
                    {
                        "property_id": prop_id,
                        "resource_name": resource_name,
                        "display_name": prop_summary.get("displayName", ""),
                        "property_type": prop_summary.get("propertyType", ""),
                        "account": acc_name,
                        "account_display_name": acc_display,
                    }
                )

        return {
            "status": "ok" if properties else "empty",
            "properties": properties,
            "count": len(properties),
            "next_page_token": raw.get("nextPageToken"),
            "raw": raw,
        }

    def get_page_performance(
        self,
        property_id: Optional[Union[str, int]] = None,
        *,
        start_date: str = "30daysAgo",
        end_date: str = "today",
        limit: int = 50,
        path_prefix: Optional[str] = None,
    ) -> Dict[str, Any]:
        """Retrieve structured page-level SEO performance metrics."""
        dimension_filter = None
        if path_prefix:
            dimension_filter = {
                "filter": {
                    "fieldName": "pagePath",
                    "stringFilter": {"matchType": "BEGINS_WITH", "value": path_prefix},
                }
            }

        raw = self.run_report(
            property_id=property_id,
            date_ranges=[{"startDate": start_date, "endDate": end_date}],
            dimensions=["pagePath", "pageTitle"],
            metrics=[
                "screenPageViews",
                "activeUsers",
                "sessions",
                "averageSessionDuration",
                "bounceRate",
                "engagementRate",
            ],
            dimension_filter=dimension_filter,
            order_bys=[{"metric": {"metricName": "screenPageViews"}, "desc": True}],
            limit=limit,
        )
        rows = _parse_report_rows(raw)
        return {
            "status": "ok" if rows else "empty",
            "property_id": self._normalize_property_resource(property_id),
            "date_range": {"start_date": start_date, "end_date": end_date},
            "rows": rows,
            "row_count": len(rows),
            "totals": {
                "screenPageViews": sum(int(r.get("screenPageViews", 0)) for r in rows),
                "activeUsers": sum(int(r.get("activeUsers", 0)) for r in rows),
                "sessions": sum(int(r.get("sessions", 0)) for r in rows),
            },
            "raw": raw,
        }

    def get_top_pages(
        self,
        property_id: Optional[Union[str, int]] = None,
        *,
        start_date: str = "30daysAgo",
        end_date: str = "today",
        limit: int = 50,
        path_prefix: Optional[str] = None,
    ) -> Dict[str, Any]:
        """Retrieve top pages ranked by screen page views."""
        return self.get_page_performance(
            property_id=property_id,
            start_date=start_date,
            end_date=end_date,
            limit=limit,
            path_prefix=path_prefix,
        )

    def get_organic_traffic(
        self,
        property_id: Optional[Union[str, int]] = None,
        *,
        start_date: str = "30daysAgo",
        end_date: str = "today",
        limit: int = 50,
        include_ai_referrals: bool = True,
    ) -> Dict[str, Any]:
        """Retrieve organic search and optional GEO/AI referral traffic metrics."""
        organic_filter: Dict[str, Any] = {
            "filter": {
                "fieldName": "sessionDefaultChannelGroup",
                "stringFilter": {"matchType": "EXACT", "value": "Organic Search"},
            }
        }
        if include_ai_referrals:
            dimension_filter: Dict[str, Any] = {
                "orGroup": {
                    "expressions": [
                        organic_filter,
                        {
                            "filter": {
                                "fieldName": "sessionSource",
                                "inListFilter": {"values": list(AI_REFERRAL_SOURCES)},
                            }
                        },
                    ]
                }
            }
        else:
            dimension_filter = organic_filter

        raw = self.run_report(
            property_id=property_id,
            date_ranges=[{"startDate": start_date, "endDate": end_date}],
            dimensions=["sessionDefaultChannelGroup", "sessionSource", "sessionMedium", "landingPage"],
            metrics=["sessions", "activeUsers", "engagedSessions", "engagementRate", "conversions"],
            dimension_filter=dimension_filter,
            order_bys=[{"metric": {"metricName": "sessions"}, "desc": True}],
            limit=limit,
        )
        rows = _parse_report_rows(raw)
        for row in rows:
            source = str(row.get("sessionSource", "")).lower()
            row["is_ai_referral"] = any(ai_domain in source for ai_domain in AI_REFERRAL_SOURCES)

        return {
            "status": "ok" if rows else "empty",
            "property_id": self._normalize_property_resource(property_id),
            "date_range": {"start_date": start_date, "end_date": end_date},
            "rows": rows,
            "row_count": len(rows),
            "totals": {
                "sessions": sum(int(r.get("sessions", 0)) for r in rows),
                "activeUsers": sum(int(r.get("activeUsers", 0)) for r in rows),
                "engagedSessions": sum(int(r.get("engagedSessions", 0)) for r in rows),
                "conversions": sum(int(r.get("conversions", 0)) for r in rows),
                "ai_referral_sessions": sum(int(r.get("sessions", 0)) for r in rows if r.get("is_ai_referral")),
            },
            "raw": raw,
        }

    def get_organic_traffic_metrics(
        self,
        property_id: Optional[Union[str, int]] = None,
        *,
        start_date: str = "30daysAgo",
        end_date: str = "today",
        limit: int = 50,
        include_ai_referrals: bool = True,
    ) -> Dict[str, Any]:
        """Retrieve organic search and optional GEO/AI referral traffic metrics."""
        return self.get_organic_traffic(
            property_id=property_id,
            start_date=start_date,
            end_date=end_date,
            limit=limit,
            include_ai_referrals=include_ai_referrals,
        )

    def get_landing_page_conversions(
        self,
        property_id: Optional[Union[str, int]] = None,
        *,
        start_date: str = "30daysAgo",
        end_date: str = "today",
        limit: int = 50,
        organic_only: bool = False,
    ) -> Dict[str, Any]:
        """Retrieve landing page conversion and revenue attribution metrics."""
        dimension_filter = None
        if organic_only:
            dimension_filter = {
                "filter": {
                    "fieldName": "sessionDefaultChannelGroup",
                    "stringFilter": {"matchType": "EXACT", "value": "Organic Search"},
                }
            }

        raw = self.run_report(
            property_id=property_id,
            date_ranges=[{"startDate": start_date, "endDate": end_date}],
            dimensions=["landingPage", "sessionDefaultChannelGroup"],
            metrics=["sessions", "activeUsers", "conversions", "sessionConversionRate", "totalRevenue"],
            dimension_filter=dimension_filter,
            order_bys=[{"metric": {"metricName": "conversions"}, "desc": True}],
            limit=limit,
        )
        rows = _parse_report_rows(raw)
        return {
            "status": "ok" if rows else "empty",
            "property_id": self._normalize_property_resource(property_id),
            "date_range": {"start_date": start_date, "end_date": end_date},
            "rows": rows,
            "row_count": len(rows),
            "totals": {
                "sessions": sum(int(r.get("sessions", 0)) for r in rows),
                "conversions": sum(int(r.get("conversions", 0)) for r in rows),
                "totalRevenue": round(sum(float(r.get("totalRevenue", 0.0)) for r in rows), 2),
            },
            "raw": raw,
        }

    def get_realtime_active_users(
        self,
        property_id: Optional[Union[str, int]] = None,
        *,
        dimensions: Optional[Sequence[Union[str, Dict[str, str]]]] = None,
        minute_ranges: Optional[List[Dict[str, int]]] = None,
        limit: int = 50,
    ) -> Dict[str, Any]:
        """Retrieve real-time active users breakdown for a GA4 property."""
        dims = dimensions if dimensions is not None else ["country", "unifiedScreenName"]
        raw = self.run_realtime_report(
            property_id=property_id,
            dimensions=dims,
            metrics=["activeUsers", "screenPageViews"],
            minute_ranges=minute_ranges,
            limit=limit,
        )
        rows = _parse_report_rows(raw)
        return {
            "status": "ok" if rows else "empty",
            "property_id": self._normalize_property_resource(property_id),
            "total_active_users": sum(int(r.get("activeUsers", 0)) for r in rows),
            "total_screen_page_views": sum(int(r.get("screenPageViews", 0)) for r in rows),
            "breakdown": rows,
            "row_count": len(rows),
            "raw": raw,
        }

    def health_check(self, property_id: Optional[Union[str, int]] = None) -> Dict[str, Any]:
        """Verify credentials and live GA4 API connectivity without leaking secrets."""
        target_property = property_id if property_id is not None else self.property_id
        try:
            if target_property:
                resource = self._normalize_property_resource(target_property)
                data = self._request("GET", f"{resource}/metadata")
                return {
                    "status": "ok",
                    "healthy": True,
                    "service": self.service_name,
                    "auth_mode": self._auth_mode,
                    "property_id": resource,
                    "dimensions_count": len(data.get("dimensions") or []),
                    "metrics_count": len(data.get("metrics") or []),
                }

            listed = self.list_properties(page_size=1)
            return {
                "status": "ok",
                "healthy": True,
                "service": self.service_name,
                "auth_mode": self._auth_mode,
                "properties_accessible": listed.get("count", 0),
            }
        except (APIError, ValueError) as exc:
            return {
                "status": "error",
                "healthy": False,
                "service": self.service_name,
                "auth_mode": self._auth_mode,
                "error": redact_credentials(str(exc), extra_secrets=self._secret_values()),
                "error_status_code": getattr(exc, "status_code", None),
            }


GoogleAnalyticsAPI = GoogleAnalyticsClient

__all__ = [
    "AI_REFERRAL_SOURCES",
    "DEFAULT_ADMIN_API_BASE_URL",
    "DEFAULT_DATA_API_BASE_URL",
    "GA4_READONLY_SCOPE",
    "GoogleAnalyticsAPI",
    "GoogleAnalyticsAuthError",
    "GoogleAnalyticsClient",
    "GoogleAnalyticsError",
    "GoogleAnalyticsRateLimitError",
    "GoogleAnalyticsValidationError",
    "redact_credentials",
]
