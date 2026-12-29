"""Comprehensive unit tests for GoogleAnalyticsClient in src/apis/google_analytics.py."""

from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import pytest
import requests

from src.apis import google_analytics as ga_mod
from src.apis.google_analytics import (
    DEFAULT_ADMIN_API_BASE_URL,
    DEFAULT_DATA_API_BASE_URL,
    GoogleAnalyticsAPI,
    GoogleAnalyticsAuthError,
    GoogleAnalyticsClient,
    GoogleAnalyticsError,
    GoogleAnalyticsRateLimitError,
    GoogleAnalyticsValidationError,
    redact_credentials,
)
from src.apis.service_registry import BudgetEvent, BudgetLimitExceeded


def _make_response(status_code=200, json_data=None, text="ok", headers=None, json_raises=False):
    resp = MagicMock(spec=requests.Response)
    resp.status_code = status_code
    resp.text = text
    resp.headers = headers or {}
    if json_raises:
        resp.json.side_effect = ValueError("invalid json")
    else:
        resp.json.return_value = json_data if json_data is not None else {}
    return resp


def _make_client(**kwargs) -> GoogleAnalyticsClient:
    session = kwargs.pop("session", MagicMock(spec=requests.Session))
    client = GoogleAnalyticsClient(
        access_token=kwargs.pop("access_token", "ya29.test_secret_token_12345"),
        calls_per_second=kwargs.pop("calls_per_second", 1000.0),
        session=session,
        **kwargs,
    )
    client.rate_limiter.wait = MagicMock()
    return client


# ---------------------------------------------------------------------------
# Redaction, URL validation, coercion, and parsing helpers
# ---------------------------------------------------------------------------


def test_redact_credentials_and_objects():
    assert redact_credentials("") == ""
    raw = (
        "Bearer abcdef123456 token=ya29.secret_tok AIzaSyDummyApiKey12345678 "
        "1//refreshToken999 ?access_token=xyz123&foo=bar "
        "\"client_secret\":\"my_super_secret\" "
        "-----BEGIN PRIVATE KEY-----\nABC\n-----END PRIVATE KEY----- "
        "custom=my_custom_secret_val"
    )
    cleaned = redact_credentials(raw, extra_secrets=["my_custom_secret_val", "ab"])
    assert "abcdef123456" not in cleaned
    assert "ya29.secret_tok" not in cleaned
    assert "AIzaSyDummyApiKey12345678" not in cleaned
    assert "1//refreshToken999" not in cleaned
    assert "xyz123" not in cleaned
    assert "my_super_secret" not in cleaned
    assert "-----BEGIN PRIVATE KEY-----" not in cleaned
    assert "my_custom_secret_val" not in cleaned
    assert "foo=bar" in cleaned

    nested = {
        "access_token": "secret1",
        "nested": [{"refresh_token": "secret2", "message": "Bearer tok999"}],
        "count": 42,
    }
    redacted = ga_mod._redact_obj(nested)
    assert redacted["access_token"] == "[REDACTED]"
    assert redacted["nested"][0]["refresh_token"] == "[REDACTED]"
    assert "[REDACTED]" in redacted["nested"][0]["message"]
    assert redacted["count"] == 42


def test_validate_https_url():
    assert ga_mod._validate_https_url("https://example.com/v1/", "url") == "https://example.com/v1"
    with pytest.raises(GoogleAnalyticsValidationError, match="https://"):
        ga_mod._validate_https_url("http://example.com", "base_url")
    with pytest.raises(GoogleAnalyticsValidationError, match="https://"):
        ga_mod._validate_https_url("https://", "base_url")


def test_coerce_dimensions_and_metrics():
    assert ga_mod._coerce_dimensions(None) == []
    assert ga_mod._coerce_metrics([]) == []
    assert ga_mod._coerce_dimensions(["pagePath", {"name": "pageTitle"}]) == [
        {"name": "pagePath"},
        {"name": "pageTitle"},
    ]
    assert ga_mod._coerce_metrics(["sessions", {"name": "activeUsers"}]) == [
        {"name": "sessions"},
        {"name": "activeUsers"},
    ]

    with pytest.raises(GoogleAnalyticsValidationError, match="Dimension name"):
        ga_mod._coerce_dimensions(["   "])
    with pytest.raises(GoogleAnalyticsValidationError, match="Each dimension"):
        ga_mod._coerce_dimensions([{"bad": "key"}])  # type: ignore[list-item]
    with pytest.raises(GoogleAnalyticsValidationError, match="Metric name"):
        ga_mod._coerce_metrics([""])
    with pytest.raises(GoogleAnalyticsValidationError, match="Each metric"):
        ga_mod._coerce_metrics([123])  # type: ignore[list-item]


def test_convert_metric_value_and_parse_rows():
    assert ga_mod._convert_metric_value("screenPageViews", None) == 0
    assert ga_mod._convert_metric_value("bounceRate", "") == 0.0
    assert ga_mod._convert_metric_value("screenPageViews", "42", "TYPE_INTEGER") == 42
    assert ga_mod._convert_metric_value("bounceRate", "0.45", "TYPE_FLOAT") == 0.45
    assert ga_mod._convert_metric_value("customMetric", "10.0") == 10
    assert ga_mod._convert_metric_value("customMetric", "10.5") == 10.5
    assert ga_mod._convert_metric_value("screenPageViews", "not-a-num") == 0
    assert ga_mod._convert_metric_value("customFloat", "not-a-num") == 0.0

    assert ga_mod._parse_report_rows("invalid") == []  # type: ignore[arg-type]
    assert ga_mod._parse_report_rows({}) == []

    payload = {
        "dimensionHeaders": [{"name": "pagePath"}, {"name": "pageTitle"}],
        "metricHeaders": [
            {"name": "screenPageViews", "type": "TYPE_INTEGER"},
            {"name": "bounceRate", "type": "TYPE_FLOAT"},
        ],
        "rows": [
            {
                "dimensionValues": [{"value": "/seo"}],
                "metricValues": [{"value": "150"}],
            }
        ],
    }
    rows = ga_mod._parse_report_rows(payload)
    assert rows == [{"pagePath": "/seo", "pageTitle": "", "screenPageViews": 150, "bounceRate": 0.0}]


def test_parse_retry_after():
    assert ga_mod._parse_retry_after(None) is None
    assert ga_mod._parse_retry_after("2.5") == 2.5
    assert ga_mod._parse_retry_after("-3") == 0.0
    assert ga_mod._parse_retry_after("Wed, 21 Oct 2026 07:28:00 GMT") is None


# ---------------------------------------------------------------------------
# Initialization, auth modes, and contract loading
# ---------------------------------------------------------------------------


def test_init_env_token_and_property(monkeypatch):
    monkeypatch.setenv("GA4_ACCESS_TOKEN", "Bearer ya29.from_env_token")
    monkeypatch.setenv("GA4_PROPERTY_ID", "properties/987654")
    client = GoogleAnalyticsClient()
    assert client.base_url == DEFAULT_DATA_API_BASE_URL
    assert client.admin_base_url == DEFAULT_ADMIN_API_BASE_URL
    assert client.property_id == "properties/987654"
    assert client._auth_mode == "bearer_token"
    assert client._auth_headers()["Authorization"] == "Bearer ya29.from_env_token"
    assert GoogleAnalyticsAPI is GoogleAnalyticsClient


def test_init_with_registered_contract(monkeypatch):
    fake_contract = SimpleNamespace(
        base_url="https://analyticsdata.googleapis.com/v1beta",
        timeout_s=15,
        retry_policy=SimpleNamespace(max_attempts=5),
    )
    with patch.object(ga_mod, "get_service_contract", return_value=fake_contract):
        client = GoogleAnalyticsClient(access_token="tok-123")
    assert client.timeout == 15
    assert client.max_retries == 5


def test_auth_with_oauth_credentials_and_refresh():
    creds = MagicMock()
    creds.token = "ya29.stale_token"
    creds.refresh_token = "1//refresh_secret"
    creds.client_secret = "client_secret_val"
    creds.valid = False
    creds.expired = True

    def do_refresh(_req):
        creds.token = "ya29.fresh_token"
        creds.valid = True
        creds.expired = False

    creds.refresh.side_effect = do_refresh

    client = GoogleAnalyticsClient(credentials=creds)
    with patch.object(ga_mod, "GoogleAuthRequest", MagicMock()):
        headers = client._auth_headers()
        assert headers["Authorization"] == "Bearer ya29.fresh_token"
        creds.refresh.assert_called_once()

        # Refresh fails -> secrets redacted
        creds.valid = False
        creds.refresh.side_effect = RuntimeError("refresh failed for 1//refresh_secret and client_secret_val")
        with pytest.raises(GoogleAnalyticsAuthError) as exc_info:
            client._auth_headers()
        assert "1//refresh_secret" not in str(exc_info.value)
        assert "client_secret_val" not in str(exc_info.value)

        # Refresh succeeds without providing token
        creds.refresh.side_effect = None
        creds.token = None
        with pytest.raises(GoogleAnalyticsAuthError, match="did not provide an access token"):
            client._auth_headers()

    # Missing transport
    with patch.object(ga_mod, "GoogleAuthRequest", None):
        with pytest.raises(GoogleAnalyticsAuthError, match="google-auth transport"):
            client._auth_headers()


def test_auth_with_service_account_info_and_file(monkeypatch):
    sa_info = {
        "type": "service_account",
        "project_id": "demo",
        "private_key_id": "keyid_secret",
        "private_key": "-----BEGIN PRIVATE KEY-----\nSECRET\n-----END PRIVATE KEY-----",
        "client_email": "sa@demo.iam.gserviceaccount.com",
    }
    mock_creds = MagicMock(token="ya29.sa_token", valid=True, expired=False)
    fake_sa = SimpleNamespace(Credentials=MagicMock())

    with patch.object(ga_mod, "service_account", fake_sa):
        fake_sa.Credentials.from_service_account_info.return_value = mock_creds
        client = GoogleAnalyticsClient(service_account_info=sa_info)
        assert client._auth_mode == "service_account_info"
        assert client._auth_headers()["Authorization"] == "Bearer ya29.sa_token"
        secrets = client._secret_values()
        assert "keyid_secret" in secrets
        assert sa_info["private_key"] in secrets
        fake_sa.Credentials.from_service_account_info.assert_called_once()

        fake_sa.Credentials.from_service_account_info.side_effect = ValueError("bad key keyid_secret")
        with pytest.raises(GoogleAnalyticsAuthError) as exc_info:
            GoogleAnalyticsClient(service_account_info=sa_info)
        assert "keyid_secret" not in str(exc_info.value)

        fake_sa.Credentials.from_service_account_file.return_value = mock_creds
        client = GoogleAnalyticsClient(service_account_file="/tmp/sa.json")
        assert client._auth_mode == "service_account_file"
        fake_sa.Credentials.from_service_account_file.assert_called_once_with(
            "/tmp/sa.json", scopes=[ga_mod.GA4_READONLY_SCOPE]
        )

        with pytest.raises(GoogleAnalyticsAuthError, match="cannot be empty"):
            GoogleAnalyticsClient(service_account_file="   ")

        fake_sa.Credentials.from_service_account_file.side_effect = OSError("missing file")
        with pytest.raises(GoogleAnalyticsAuthError, match="Failed to load service account file"):
            GoogleAnalyticsClient(service_account_file="/nonexistent.json")

        # Env GOOGLE_APPLICATION_CREDENTIALS fallback
        for var in ("GA4_ACCESS_TOKEN", "GOOGLE_ANALYTICS_ACCESS_TOKEN", "GOOGLE_ANALYTICS_API_KEY", "GCP_ACCESS_TOKEN"):
            monkeypatch.delenv(var, raising=False)
        monkeypatch.setenv("GOOGLE_APPLICATION_CREDENTIALS", "/env/creds.json")
        fake_sa.Credentials.from_service_account_file.side_effect = None
        fake_sa.Credentials.from_service_account_file.return_value = mock_creds
        env_client = GoogleAnalyticsClient()
        assert env_client._auth_mode == "service_account_env"

    # Missing google-auth service_account module
    with patch.object(ga_mod, "service_account", None):
        with pytest.raises(GoogleAnalyticsAuthError, match="google-auth is required"):
            GoogleAnalyticsClient(service_account_info=sa_info)
        with pytest.raises(GoogleAnalyticsAuthError, match="google-auth is required"):
            GoogleAnalyticsClient(service_account_file="/tmp/sa.json")


def test_auth_with_adc_and_missing_credentials(monkeypatch):
    for var in (
        "GA4_ACCESS_TOKEN",
        "GOOGLE_ANALYTICS_ACCESS_TOKEN",
        "GOOGLE_ANALYTICS_API_KEY",
        "GCP_ACCESS_TOKEN",
        "GOOGLE_APPLICATION_CREDENTIALS",
    ):
        monkeypatch.delenv(var, raising=False)

    mock_creds = MagicMock(token="ya29.adc_token", valid=True, expired=False)
    fake_google = SimpleNamespace(auth=MagicMock())
    with patch.object(ga_mod, "google", fake_google):
        fake_google.auth.default.return_value = (mock_creds, "proj-1")
        adc_client = GoogleAnalyticsClient(use_adc=True)
        assert adc_client._auth_mode == "adc"
        assert adc_client._auth_headers()["Authorization"] == "Bearer ya29.adc_token"

        fake_google.auth.default.side_effect = RuntimeError("no adc")
        with pytest.raises(GoogleAnalyticsAuthError, match="Application Default Credentials"):
            GoogleAnalyticsClient(use_adc=True)

    with patch.object(ga_mod, "google", None):
        with pytest.raises(GoogleAnalyticsAuthError, match="google-auth is required"):
            GoogleAnalyticsClient(use_adc=True)

    unconfigured = GoogleAnalyticsClient(access_token="")
    with pytest.raises(GoogleAnalyticsAuthError, match="credentials are required"):
        unconfigured._auth_headers()


# ---------------------------------------------------------------------------
# Property normalization, budget enforcement, and HTTP safety/retries
# ---------------------------------------------------------------------------


def test_normalize_property_resource():
    client = _make_client(property_id="111222")
    assert client._normalize_property_resource() == "properties/111222"
    assert client._normalize_property_resource(987654) == "properties/987654"
    assert client._normalize_property_resource("properties/555666") == "properties/555666"

    client_no_prop = _make_client()
    with pytest.raises(GoogleAnalyticsValidationError, match="required"):
        client_no_prop._normalize_property_resource()
    with pytest.raises(GoogleAnalyticsValidationError, match="Invalid GA4 property_id"):
        client_no_prop._normalize_property_resource("properties/  ")
    with pytest.raises(GoogleAnalyticsValidationError, match="Invalid GA4 property_id"):
        client_no_prop._normalize_property_resource("../etc/passwd")


def test_budget_enforcement():
    client = _make_client()
    fake_event = BudgetEvent(
        service_name="google_analytics",
        tier="tier_1",
        units=1.0,
        estimated_cost_usd=0.0,
        cumulative_cost_usd=0.0,
        budget_usd=0.0,
        budget_remaining_usd=0.0,
        budget_utilization_pct=0.0,
        status="ok",
        blocked=False,
    )
    with patch.object(ga_mod, "enforce_service_budget", return_value=fake_event):
        client._enforce_budget(1.0)
        assert client.last_budget_event == fake_event

    with patch.object(ga_mod, "enforce_service_budget", side_effect=BudgetLimitExceeded("stop", fake_event)):
        with pytest.raises(BudgetLimitExceeded):
            client._enforce_budget(1.0)


def test_request_no_redirect_safety_and_errors():
    session = MagicMock(spec=requests.Session)
    client = _make_client(session=session, max_retries=2)

    # 302 Redirect blocked
    session.request.return_value = _make_response(status_code=302, headers={"Location": "https://evil.example"})
    with pytest.raises(GoogleAnalyticsError, match="redirect"):
        client._request("GET", "properties/123/metadata")
    _, kwargs = session.request.call_args
    assert kwargs["allow_redirects"] is False

    # 401 Auth Error with secret redaction
    session.request.return_value = _make_response(
        status_code=401,
        json_data={"error": {"message": "Invalid token ya29.test_secret_token_12345"}},
    )
    with pytest.raises(GoogleAnalyticsAuthError) as exc_info:
        client._request("GET", "properties/123/metadata")
    assert exc_info.value.status_code == 401
    assert "ya29.test_secret_token_12345" not in str(exc_info.value.response)

    # 403 Non-dict JSON list error
    session.request.return_value = _make_response(status_code=403, json_data=["denied"])
    with pytest.raises(GoogleAnalyticsAuthError) as exc_info_403:
        client._request("GET", "properties/123/metadata")
    assert exc_info_403.value.response == {"raw_data": ["denied"]}

    # 400 Non-retryable client error with non-JSON body
    session.request.return_value = _make_response(
        status_code=400,
        text="Bad request with Bearer ya29.test_secret_token_12345",
        json_raises=True,
    )
    with pytest.raises(GoogleAnalyticsError) as exc_info_400:
        client._request("POST", "properties/123:runReport", json_body={})
    assert exc_info_400.value.status_code == 400
    assert "ya29.test_secret_token_12345" not in exc_info_400.value.response["raw_text"]

    # Empty response -> {}
    session.request.return_value = _make_response(status_code=204, text="   ")
    assert client._request("GET", "properties/123/metadata") == {}

    # Invalid JSON on 200 -> GoogleAnalyticsError
    session.request.return_value = _make_response(status_code=200, text="not-json", json_raises=True)
    with pytest.raises(GoogleAnalyticsError, match="Invalid JSON"):
        client._request("GET", "properties/123/metadata")

    # Non-dict JSON on 200 -> wrapped in {"data": ...}
    session.request.return_value = _make_response(status_code=200, text='[{"a": 1}]', json_data=[{"a": 1}])
    assert client._request("GET", "properties/123/metadata") == {"data": [{"a": 1}]}


def test_request_rate_limit_5xx_and_network_retries():
    session = MagicMock(spec=requests.Session)
    client = _make_client(session=session, max_retries=2, max_backoff_seconds=1.0)

    # 429 then 200 success
    session.request.side_effect = [
        _make_response(status_code=429, headers={"Retry-After": "0.1"}, json_data={"error": "rate_limit"}),
        _make_response(status_code=200, text='{"rows": []}', json_data={"rows": []}),
    ]
    with patch.object(ga_mod.time, "sleep") as mock_sleep:
        res = client._request("POST", "properties/123:runReport", json_body={})
    assert res == {"rows": []}
    mock_sleep.assert_called_once_with(0.1)
    assert client.rate_limiter.wait.call_count == 2

    # 429 exhausted -> GoogleAnalyticsRateLimitError
    session.request.side_effect = [
        _make_response(status_code=429, headers={"Retry-After": "5"}, json_data={"error": "quota"}),
        _make_response(status_code=429, headers={"Retry-After": "5"}, json_data={"error": "quota"}),
    ]
    with patch.object(ga_mod.time, "sleep"):
        with pytest.raises(GoogleAnalyticsRateLimitError) as rl_exc:
            client._request("POST", "properties/123:runReport", json_body={})
    assert rl_exc.value.status_code == 429
    assert rl_exc.value.retry_after == 5.0

    # 503 then 200
    session.request.side_effect = [
        _make_response(status_code=503, json_data={"error": "unavailable"}),
        _make_response(status_code=200, text='{"ok": true}', json_data={"ok": True}),
    ]
    with patch.object(ga_mod.time, "sleep"):
        assert client._request("GET", "properties/123/metadata") == {"ok": True}

    # 500 exhausted
    session.request.side_effect = [
        _make_response(status_code=500, json_data={"error": "internal"}),
        _make_response(status_code=500, json_data={"error": "internal"}),
    ]
    with patch.object(ga_mod.time, "sleep"):
        with pytest.raises(GoogleAnalyticsError, match="HTTP 500"):
            client._request("GET", "properties/123/metadata")

    # Timeout retry then fail with secret redaction
    session.request.side_effect = [
        requests.exceptions.Timeout("timeout with ya29.test_secret_token_12345"),
        requests.exceptions.ConnectionError("conn err with ya29.test_secret_token_12345"),
    ]
    with patch.object(ga_mod.time, "sleep"):
        with pytest.raises(GoogleAnalyticsError) as net_exc:
            client._request("GET", "properties/123/metadata")
    assert "ya29.test_secret_token_12345" not in str(net_exc.value)

    # Non-retryable RequestException fails immediately
    session.request.side_effect = requests.exceptions.TooManyRedirects("redirects")
    with pytest.raises(GoogleAnalyticsError, match="Network error"):
        client._request("GET", "properties/123/metadata")


# ---------------------------------------------------------------------------
# GA4 Data API, Admin API, SEO/GEO methods, and health check
# ---------------------------------------------------------------------------


def test_run_report_and_realtime_report():
    session = MagicMock(spec=requests.Session)
    session.request.return_value = _make_response(status_code=200, text='{"rows": []}', json_data={"rows": []})
    client = _make_client(session=session)

    with pytest.raises(GoogleAnalyticsValidationError, match="date_ranges"):
        client.run_report("123", date_ranges=[], metrics=["sessions"])
    with pytest.raises(GoogleAnalyticsValidationError, match="metrics"):
        client.run_report("123", date_ranges=[{"startDate": "7daysAgo", "endDate": "today"}], metrics=[])
    with pytest.raises(GoogleAnalyticsValidationError, match="limit"):
        client.run_report("123", date_ranges=[{"startDate": "7daysAgo", "endDate": "today"}], metrics=["sessions"], limit=0)
    with pytest.raises(GoogleAnalyticsValidationError, match="offset"):
        client.run_report("123", date_ranges=[{"startDate": "7daysAgo", "endDate": "today"}], metrics=["sessions"], offset=-1)

    res = client.run_report(
        "123",
        date_ranges=[{"startDate": "2026-01-01", "endDate": "2026-01-31"}],
        dimensions=["pagePath"],
        metrics=["screenPageViews"],
        dimension_filter={"filter": {"fieldName": "pagePath"}},
        metric_filter={"filter": {"fieldName": "screenPageViews"}},
        order_bys=[{"desc": True}],
        keep_empty_rows=True,
    )
    assert res == {"rows": []}
    _, kwargs = session.request.call_args
    assert kwargs["url"] == f"{DEFAULT_DATA_API_BASE_URL}/properties/123:runReport"
    assert kwargs["json"]["keepEmptyRows"] is True
    assert kwargs["json"]["dimensionFilter"] == {"filter": {"fieldName": "pagePath"}}
    assert kwargs["json"]["metricFilter"] == {"filter": {"fieldName": "screenPageViews"}}

    with pytest.raises(GoogleAnalyticsValidationError, match="metrics"):
        client.run_realtime_report("123", metrics=[])
    with pytest.raises(GoogleAnalyticsValidationError, match="limit"):
        client.run_realtime_report("123", metrics=["activeUsers"], limit=0)

    rt_res = client.run_realtime_report(
        "properties/456",
        dimensions=["country"],
        metrics=["activeUsers"],
        dimension_filter={"filter": {"fieldName": "country"}},
        metric_filter={"filter": {"fieldName": "activeUsers"}},
        minute_ranges=[{"startMinutesAgo": 29, "endMinutesAgo": 0}],
    )
    assert rt_res == {"rows": []}
    _, rt_kwargs = session.request.call_args
    assert rt_kwargs["url"] == f"{DEFAULT_DATA_API_BASE_URL}/properties/456:runRealtimeReport"
    assert rt_kwargs["json"]["minuteRanges"] == [{"startMinutesAgo": 29, "endMinutesAgo": 0}]


def test_list_properties_admin_api():
    session = MagicMock(spec=requests.Session)
    client = _make_client(session=session)

    with pytest.raises(GoogleAnalyticsValidationError, match="page_size"):
        client.list_properties(page_size=0)
    with pytest.raises(GoogleAnalyticsValidationError, match="Invalid GA4 account_id"):
        client.list_properties(account_id="accounts/../../bad")

    # accountSummaries mode
    session.request.return_value = _make_response(
        status_code=200,
        text="{}",
        json_data={
            "accountSummaries": [
                {
                    "account": "accounts/100",
                    "displayName": "Main Account",
                    "propertySummaries": [
                        {
                            "property": "properties/200",
                            "displayName": "Marketing Site",
                            "propertyType": "PROPERTY_TYPE_ORDINARY",
                        }
                    ],
                }
            ],
            "nextPageToken": "next-tok",
        },
    )
    summaries = client.list_properties(page_token="tok-1")
    assert summaries["status"] == "ok"
    assert summaries["count"] == 1
    assert summaries["properties"][0]["property_id"] == "200"
    assert summaries["next_page_token"] == "next-tok"

    # properties filter mode with account_id
    session.request.return_value = _make_response(
        status_code=200,
        text="{}",
        json_data={
            "properties": [
                {
                    "name": "properties/300",
                    "displayName": "Docs Site",
                    "propertyType": "PROPERTY_TYPE_ORDINARY",
                    "timeZone": "America/New_York",
                    "currencyCode": "USD",
                }
            ]
        },
    )
    props = client.list_properties(account_id="accounts/100", page_token="p2")
    assert props["status"] == "ok"
    assert props["properties"][0]["property_id"] == "300"
    _, kwargs = session.request.call_args
    assert kwargs["url"] == f"{DEFAULT_ADMIN_API_BASE_URL}/properties"
    assert kwargs["params"]["filter"] == "parent:accounts/100"


def test_seo_geo_methods_and_empty_responses():
    session = MagicMock(spec=requests.Session)
    client = _make_client(session=session, property_id="12345")

    # 1. get_page_performance
    session.request.return_value = _make_response(
        status_code=200,
        text="{}",
        json_data={
            "dimensionHeaders": [{"name": "pagePath"}, {"name": "pageTitle"}],
            "metricHeaders": [
                {"name": "screenPageViews", "type": "TYPE_INTEGER"},
                {"name": "activeUsers", "type": "TYPE_INTEGER"},
                {"name": "sessions", "type": "TYPE_INTEGER"},
                {"name": "averageSessionDuration", "type": "TYPE_SECONDS"},
                {"name": "bounceRate", "type": "TYPE_FLOAT"},
                {"name": "engagementRate", "type": "TYPE_FLOAT"},
            ],
            "rows": [
                {
                    "dimensionValues": [{"value": "/blog/seo"}, {"value": "SEO Guide"}],
                    "metricValues": [
                        {"value": "500"},
                        {"value": "320"},
                        {"value": "380"},
                        {"value": "95.5"},
                        {"value": "0.35"},
                        {"value": "0.65"},
                    ],
                }
            ],
        },
    )
    perf = client.get_page_performance(path_prefix="/blog/")
    assert perf["status"] == "ok"
    assert perf["row_count"] == 1
    assert perf["totals"]["screenPageViews"] == 500
    assert perf["rows"][0]["bounceRate"] == 0.35
    top_pages = client.get_top_pages(path_prefix="/blog/")
    assert top_pages["status"] == "ok"
    assert top_pages["totals"]["screenPageViews"] == 500

    # 2. get_organic_traffic (with and without AI referrals)
    session.request.return_value = _make_response(
        status_code=200,
        text="{}",
        json_data={
            "dimensionHeaders": [
                {"name": "sessionDefaultChannelGroup"},
                {"name": "sessionSource"},
                {"name": "sessionMedium"},
                {"name": "landingPage"},
            ],
            "metricHeaders": [
                {"name": "sessions", "type": "TYPE_INTEGER"},
                {"name": "activeUsers", "type": "TYPE_INTEGER"},
                {"name": "engagedSessions", "type": "TYPE_INTEGER"},
                {"name": "engagementRate", "type": "TYPE_FLOAT"},
                {"name": "conversions", "type": "TYPE_INTEGER"},
            ],
            "rows": [
                {
                    "dimensionValues": [
                        {"value": "Organic Search"},
                        {"value": "google"},
                        {"value": "organic"},
                        {"value": "/"},
                    ],
                    "metricValues": [{"value": "100"}, {"value": "90"}, {"value": "70"}, {"value": "0.7"}, {"value": "5"}],
                },
                {
                    "dimensionValues": [
                        {"value": "Referral"},
                        {"value": "chatgpt.com"},
                        {"value": "referral"},
                        {"value": "/geo-guide"},
                    ],
                    "metricValues": [{"value": "25"}, {"value": "22"}, {"value": "20"}, {"value": "0.8"}, {"value": "3"}],
                },
            ],
        },
    )
    org = client.get_organic_traffic(include_ai_referrals=True)
    assert org["status"] == "ok"
    assert org["totals"]["sessions"] == 125
    assert org["totals"]["ai_referral_sessions"] == 25
    assert org["rows"][1]["is_ai_referral"] is True

    org_only = client.get_organic_traffic(include_ai_referrals=False)
    assert org_only["status"] == "ok"
    org_metrics = client.get_organic_traffic_metrics(include_ai_referrals=True)
    assert org_metrics["status"] == "ok"
    assert org_metrics["totals"]["sessions"] == 125

    # 3. get_landing_page_conversions
    session.request.return_value = _make_response(
        status_code=200,
        text="{}",
        json_data={
            "dimensionHeaders": [{"name": "landingPage"}, {"name": "sessionDefaultChannelGroup"}],
            "metricHeaders": [
                {"name": "sessions", "type": "TYPE_INTEGER"},
                {"name": "activeUsers", "type": "TYPE_INTEGER"},
                {"name": "conversions", "type": "TYPE_INTEGER"},
                {"name": "sessionConversionRate", "type": "TYPE_FLOAT"},
                {"name": "totalRevenue", "type": "TYPE_CURRENCY"},
            ],
            "rows": [
                {
                    "dimensionValues": [{"value": "/pricing"}, {"value": "Organic Search"}],
                    "metricValues": [
                        {"value": "200"},
                        {"value": "180"},
                        {"value": "10"},
                        {"value": "0.05"},
                        {"value": "1499.95"},
                    ],
                }
            ],
        },
    )
    conv = client.get_landing_page_conversions(organic_only=True)
    assert conv["status"] == "ok"
    assert conv["totals"]["conversions"] == 10
    assert conv["totals"]["totalRevenue"] == 1499.95

    # 4. get_realtime_active_users
    session.request.return_value = _make_response(
        status_code=200,
        text="{}",
        json_data={
            "dimensionHeaders": [{"name": "country"}, {"name": "unifiedScreenName"}],
            "metricHeaders": [
                {"name": "activeUsers", "type": "TYPE_INTEGER"},
                {"name": "screenPageViews", "type": "TYPE_INTEGER"},
            ],
            "rows": [
                {
                    "dimensionValues": [{"value": "United States"}, {"value": "/"}],
                    "metricValues": [{"value": "14"}, {"value": "30"}],
                }
            ],
        },
    )
    rt = client.get_realtime_active_users()
    assert rt["status"] == "ok"
    assert rt["total_active_users"] == 14
    assert rt["total_screen_page_views"] == 30

    # Empty responses handled cleanly across all methods
    session.request.return_value = _make_response(status_code=200, text="{}", json_data={})
    assert client.get_page_performance()["status"] == "empty"
    assert client.get_organic_traffic()["status"] == "empty"
    assert client.get_landing_page_conversions()["status"] == "empty"
    assert client.get_realtime_active_users()["status"] == "empty"


def test_health_check():
    session = MagicMock(spec=requests.Session)
    client = _make_client(session=session)

    # With property_id -> metadata check
    session.request.return_value = _make_response(
        status_code=200,
        text="{}",
        json_data={"dimensions": [{"apiName": "pagePath"}], "metrics": [{"apiName": "sessions"}]},
    )
    hc_prop = client.health_check(property_id="123")
    assert hc_prop["status"] == "ok"
    assert hc_prop["healthy"] is True
    assert hc_prop["dimensions_count"] == 1

    # Without property_id -> list_properties check
    session.request.return_value = _make_response(
        status_code=200,
        text="{}",
        json_data={"accountSummaries": []},
    )
    hc_list = client.health_check()
    assert hc_list["status"] == "ok"
    assert hc_list["properties_accessible"] == 0

    # Failure -> healthy=False with secret redacted
    session.request.return_value = _make_response(
        status_code=401,
        json_data={"error": "invalid ya29.test_secret_token_12345"},
    )
    hc_err = client.health_check(property_id="123")
    assert hc_err["status"] == "error"
    assert hc_err["healthy"] is False
    assert hc_err["error_status_code"] == 401
    assert "ya29.test_secret_token_12345" not in hc_err["error"]


def test_apis_package_exports_and_service_registry():
    from src import apis
    from src.apis.service_registry import SERVICE_REGISTRY

    assert apis.GoogleAnalyticsClient is GoogleAnalyticsClient
    assert apis.GoogleAnalyticsAPI is GoogleAnalyticsClient
    assert "google_analytics" in SERVICE_REGISTRY
    contract = SERVICE_REGISTRY["google_analytics"]
    assert contract.base_url == DEFAULT_DATA_API_BASE_URL
    assert contract.timeout_s == 30
