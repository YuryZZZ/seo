"""
Security hardening regression tests for webhook SSRF protection,
redirect blocking, bounded delivery ledger, typing resolution,
and secret-safe redrive API endpoints (TASK-156).

All tests run 100% offline with mocked DNS and HTTP transports.
"""

from __future__ import annotations

import socket
import typing
from typing import List
from unittest.mock import AsyncMock, MagicMock, patch
from uuid import uuid4

import httpx
import pytest
from fastapi.testclient import TestClient

from src.api.main import app
from src.api.schemas import WebhookConfig, WebhookDeliveryRecord
from src.api.webhooks import (
    DEFAULT_MAX_DELIVERIES,
    WebhookDispatcher,
    WebhookURLError,
    get_webhook_dispatcher,
    validate_webhook_url,
    verify_signature,
)


def _fake_getaddrinfo(ips: list[str]):
    """Build a deterministic offline socket.getaddrinfo stub returning the given IPs."""

    def _resolver(host, port, family=0, type=0, proto=0, flags=0):
        results = []
        for ip in ips:
            if ":" in ip:
                results.append((socket.AF_INET6, socket.SOCK_STREAM, 6, "", (ip, port or 443, 0, 0)))
            else:
                results.append((socket.AF_INET, socket.SOCK_STREAM, 6, "", (ip, port or 443)))
        return results

    return _resolver


@pytest.fixture
def api_client():
    return TestClient(app)


@pytest.fixture(autouse=True)
def reset_dispatcher_state(monkeypatch):
    monkeypatch.delenv("ALLOW_LOCAL_WEBHOOKS", raising=False)
    dispatcher = get_webhook_dispatcher()
    original_client = dispatcher._client
    dispatcher.clear_deliveries()
    yield
    dispatcher.clear_deliveries()
    dispatcher._client = original_client


class TestWebhookURLValidationSSRF:
    def test_allows_public_http_and_https_urls(self, monkeypatch):
        monkeypatch.setattr(socket, "getaddrinfo", _fake_getaddrinfo(["93.184.216.34"]))
        assert validate_webhook_url("https://hooks.example.com/events") == "https://hooks.example.com/events"
        assert validate_webhook_url("http://hooks.example.com:8080/events") == "http://hooks.example.com:8080/events"
        assert validate_webhook_url("https://93.184.216.34/webhook") == "https://93.184.216.34/webhook"
        assert (
            validate_webhook_url("https://[2606:2800:220:1:248:1893:25c8:1946]/webhook")
            == "https://[2606:2800:220:1:248:1893:25c8:1946]/webhook"
        )

    def test_offline_dns_gaierror_does_not_break_public_domain(self, monkeypatch):
        def _raise_gaierror(*args, **kwargs):
            raise socket.gaierror("offline DNS")

        monkeypatch.setattr(socket, "getaddrinfo", _raise_gaierror)
        assert validate_webhook_url("https://example.com/webhook") == "https://example.com/webhook"
        assert validate_webhook_url("https://unreachable.domain/webhook") == "https://unreachable.domain/webhook"

    @pytest.mark.parametrize(
        "bad_url",
        [
            "",
            "   ",
            "not-a-url",
            "file:///etc/passwd",
            "ftp://example.com/hook",
            "gopher://127.0.0.1:6379/_INFO",
            "javascript:alert(1)",
            "data:text/plain;base64,SGVsbG8=",
            "https://",
            "https:///only-path",
            "https://./path",
            "https://example.com:99999/hook",
            "https://example.com/hook\r\nX-Evil: 1",
            "https://example.com/hook\x7fbad",
            "https://example.com/hook with space",
            "https://example.com\\@169.254.169.254/hook",
        ],
    )
    def test_rejects_invalid_schemes_hosts_and_smuggling(self, bad_url):
        with pytest.raises(WebhookURLError):
            validate_webhook_url(bad_url)

    @pytest.mark.parametrize(
        "cred_url",
        [
            "https://user:pass@example.com/hook",
            "https://user@example.com/hook",
            "https://:pass@example.com/hook",
            "https://@example.com/hook",
            "http://example.com@169.254.169.254/latest/meta-data/",
        ],
    )
    def test_rejects_embedded_userinfo_credentials(self, cred_url):
        with pytest.raises(WebhookURLError, match="credentials"):
            validate_webhook_url(cred_url)

    @pytest.mark.parametrize(
        "blocked_url",
        [
            # Cloud metadata endpoints
            "http://169.254.169.254/latest/meta-data/",
            "http://169.254.170.2/v2/credentials",
            "http://100.100.100.200/latest/meta-data/",
            "http://[fd00:ec2::254]/latest/meta-data/",
            "http://metadata.google.internal/computeMetadata/v1/",
            "http://metadata.goog/computeMetadata/v1/",
            "http://metadata/computeMetadata/v1/",
            "http://instance-data/latest/meta-data/",
            "http://instance-data.ec2.internal/latest/meta-data/",
            # RFC1918 / private / link-local / CGNAT / unspecified / multicast / reserved
            "http://10.0.0.1/internal",
            "http://172.16.0.1/internal",
            "http://192.168.1.10/hook",
            "http://100.64.0.1/cgnat",
            "http://0.0.0.0:8000/hook",
            "http://224.0.0.1/multicast",
            "http://198.18.0.1/benchmark",
            "http://192.0.2.1/doc-net",
            "http://[fc00::1]/ula",
            "http://[fe80::1]/link-local",
            "http://[fe80::1%25eth0]/link-local-zone",
            "http://[::]/unspecified",
            # IPv6 tunneling / IPv4-mapped bypasses
            "http://[::ffff:127.0.0.1]/mapped-loopback",
            "http://[::ffff:169.254.169.254]/mapped-imds",
            "http://[::ffff:10.0.0.5]/mapped-private",
            "http://[2002:a9fe:a9fe::1]/6to4-imds",
            # Alternate numeric IPv4 encodings
            "http://2130706433/decimal-loopback",
            "http://0x7f000001/hex-loopback",
            "http://0177.0.0.1/octal-loopback",
            "http://127.1/short-loopback",
            "http://2852039166/decimal-imds",
            # Loopback blocked by default
            "http://127.0.0.1:8000/hook",
            "http://[::1]:8000/hook",
            "http://localhost:8000/hook",
            "http://sub.localhost/hook",
        ],
    )
    def test_rejects_metadata_private_non_global_and_default_loopback(self, blocked_url):
        with pytest.raises(WebhookURLError):
            validate_webhook_url(blocked_url)

    def test_allow_local_webhooks_opt_in_permits_only_loopback(self, monkeypatch):
        monkeypatch.setenv("ALLOW_LOCAL_WEBHOOKS", "1")
        assert validate_webhook_url("http://127.0.0.1:8000/hook") == "http://127.0.0.1:8000/hook"
        assert validate_webhook_url("http://[::1]:8000/hook") == "http://[::1]:8000/hook"
        assert validate_webhook_url("http://localhost:3000/hook") == "http://localhost:3000/hook"
        assert validate_webhook_url("http://dev.localhost:3000/hook") == "http://dev.localhost:3000/hook"
        assert validate_webhook_url("http://[::ffff:127.0.0.1]:8000/hook") == "http://[::ffff:127.0.0.1]:8000/hook"

        # Non-loopback private/metadata/invalid URLs must STILL be rejected
        for still_blocked in [
            "http://169.254.169.254/latest/meta-data/",
            "http://metadata.google.internal/computeMetadata/v1/",
            "http://10.0.0.1/internal",
            "http://192.168.1.1/admin",
            "http://0.0.0.0:8000/hook",
            "http://[2002:7f00:0001::1]/6to4-loopback",
            "ftp://127.0.0.1/hook",
            "http://user:pass@127.0.0.1/hook",
        ]:
            with pytest.raises(WebhookURLError):
                validate_webhook_url(still_blocked)

    @pytest.mark.parametrize(
        "resolved_ips",
        [
            ["169.254.169.254"],
            ["10.0.0.42"],
            ["127.0.0.1"],
            ["::1"],
            ["93.184.216.34", "192.168.0.5"],  # Mixed public + private A records
        ],
    )
    def test_rejects_dns_resolved_non_global_ips(self, monkeypatch, resolved_ips):
        monkeypatch.setattr(socket, "getaddrinfo", _fake_getaddrinfo(resolved_ips))
        with pytest.raises(WebhookURLError):
            validate_webhook_url("https://rebind.example.com/hook")

    def test_allows_dns_resolved_loopback_when_opted_in(self, monkeypatch):
        monkeypatch.setenv("ALLOW_LOCAL_WEBHOOKS", "1")
        monkeypatch.setattr(socket, "getaddrinfo", _fake_getaddrinfo(["127.0.0.1"]))
        assert validate_webhook_url("http://localdev.example.test/hook") == "http://localdev.example.test/hook"


@pytest.mark.asyncio
class TestDispatcherSSRFAndRedirects:
    async def test_dispatch_blocks_ssrf_url_without_http_call(self):
        mock_client = AsyncMock()
        dispatcher = WebhookDispatcher(client=mock_client)
        webhook = WebhookConfig(
            url="http://169.254.169.254/latest/meta-data/iam/security-credentials/",
            max_retries=3,
        )

        ok = await dispatcher.dispatch(webhook=webhook, event_type="job.completed", job_id=uuid4())

        assert ok is False
        assert mock_client.post.call_count == 0
        deliveries = dispatcher.list_deliveries()
        assert len(deliveries) == 1
        assert deliveries[0].status == "failed"
        assert deliveries[0].attempts == 0
        assert "disallowed" in (deliveries[0].last_error or "").lower()

    async def test_dispatch_blocks_dns_rebinding_on_retry(self, monkeypatch):
        calls = {"n": 0}

        def _rebinding_resolver(host, port, family=0, type=0, proto=0, flags=0):
            calls["n"] += 1
            ip = "93.184.216.34" if calls["n"] == 1 else "169.254.169.254"
            return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", (ip, port or 443))]

        monkeypatch.setattr(socket, "getaddrinfo", _rebinding_resolver)

        mock_client = AsyncMock()
        mock_client.post.return_value = httpx.Response(503, text="Retry me")
        dispatcher = WebhookDispatcher(client=mock_client)
        webhook = WebhookConfig(url="https://rebind.example.com/hook", max_retries=2)

        with patch("asyncio.sleep", new_callable=AsyncMock):
            ok = await dispatcher.dispatch(webhook=webhook, event_type="job.failed", job_id=uuid4())

        assert ok is False
        assert mock_client.post.call_count == 1
        rec = dispatcher.list_deliveries()[0]
        assert rec.status == "failed"
        assert rec.attempts == 1
        assert "169.254.169.254" in (rec.last_error or "")

    async def test_dispatch_default_client_disables_redirects(self, monkeypatch):
        monkeypatch.setattr(socket, "getaddrinfo", _fake_getaddrinfo(["93.184.216.34"]))
        captured_init_kwargs = {}

        class _FakeAsyncClient:
            def __init__(self, **kwargs):
                captured_init_kwargs.update(kwargs)

            async def __aenter__(self):
                return self

            async def __aexit__(self, exc_type, exc, tb):
                return False

            async def post(self, url, **kwargs):
                return httpx.Response(200, json={"ok": True})

        monkeypatch.setattr(httpx, "AsyncClient", _FakeAsyncClient)
        dispatcher = WebhookDispatcher()
        webhook = WebhookConfig(url="https://example.com/hook", max_retries=0)

        ok = await dispatcher.dispatch(webhook=webhook, event_type="job.completed", job_id=uuid4())

        assert ok is True
        assert captured_init_kwargs.get("follow_redirects") is False

    async def test_dispatch_does_not_follow_3xx_redirect_to_metadata(self, monkeypatch):
        monkeypatch.setattr(socket, "getaddrinfo", _fake_getaddrinfo(["93.184.216.34"]))
        seen_urls = []

        def _handler(request: httpx.Request) -> httpx.Response:
            seen_urls.append(str(request.url))
            if str(request.url) == "https://example.com/redirect":
                return httpx.Response(
                    302,
                    headers={"Location": "http://169.254.169.254/latest/meta-data/"},
                )
            return httpx.Response(200, text="SECRET_METADATA")

        transport = httpx.MockTransport(_handler)
        # Even if an injected AsyncClient has follow_redirects=True, dispatcher must override to False
        async with httpx.AsyncClient(transport=transport, follow_redirects=True) as client:
            dispatcher = WebhookDispatcher(client=client)
            webhook = WebhookConfig(url="https://example.com/redirect", max_retries=2)
            ok = await dispatcher.dispatch(webhook=webhook, event_type="job.completed", job_id=uuid4())

        assert ok is False
        assert seen_urls == ["https://example.com/redirect"]
        rec = dispatcher.list_deliveries()[0]
        assert rec.status == "failed"
        assert rec.attempts == 1
        assert rec.last_status_code == 302
        assert "Redirect blocked" in (rec.last_error or "")


class TestTypingAndBoundedDeliveries:
    def test_get_type_hints_resolves_list_deliveries_and_public_api(self):
        hints = typing.get_type_hints(WebhookDispatcher.list_deliveries)
        assert hints["return"] == List[WebhookDeliveryRecord]

        # Also verify other annotated callables resolve cleanly
        assert "return" in typing.get_type_hints(WebhookDispatcher.dispatch)
        assert "return" in typing.get_type_hints(WebhookDispatcher.redrive_delivery)
        assert "return" in typing.get_type_hints(validate_webhook_url)

    def test_max_entries_default_and_validation(self):
        assert DEFAULT_MAX_DELIVERIES == 1000
        assert WebhookDispatcher().max_entries == 1000
        with pytest.raises(ValueError):
            WebhookDispatcher(max_entries=0)
        with pytest.raises(ValueError):
            WebhookDispatcher(max_entries=-5)

    @pytest.mark.asyncio
    async def test_deliveries_evicts_oldest_when_max_entries_exceeded(self, monkeypatch):
        monkeypatch.setattr(socket, "getaddrinfo", _fake_getaddrinfo(["93.184.216.34"]))
        mock_client = AsyncMock()
        mock_client.post.return_value = httpx.Response(200, json={"ok": True})

        dispatcher = WebhookDispatcher(client=mock_client, max_entries=3)
        webhook = WebhookConfig(url="https://example.com/hook", max_retries=0)

        for idx in range(5):
            ok = await dispatcher.dispatch(
                webhook=webhook,
                event_type="job.completed",
                job_id=uuid4(),
                delivery_id=f"deliv-{idx}",
            )
            assert ok is True

        assert dispatcher.count_deliveries() == 3
        assert dispatcher.get_delivery("deliv-0") is None
        assert dispatcher.get_delivery("deliv-1") is None
        assert dispatcher.get_delivery("deliv-2") is not None
        assert dispatcher.get_delivery("deliv-3") is not None
        assert dispatcher.get_delivery("deliv-4") is not None

        # Redriving deliv-2 refreshes it so deliv-3 becomes oldest and is evicted next
        await dispatcher.redrive_delivery("deliv-2")
        await dispatcher.dispatch(
            webhook=webhook,
            event_type="job.completed",
            job_id=uuid4(),
            delivery_id="deliv-5",
        )
        assert dispatcher.count_deliveries() == 3
        assert dispatcher.get_delivery("deliv-3") is None
        assert dispatcher.get_delivery("deliv-2") is not None
        assert dispatcher.get_delivery("deliv-4") is not None
        assert dispatcher.get_delivery("deliv-5") is not None


class TestRedriveRoutesSecurityHardening:
    def _seed_exhausted_delivery(
        self,
        delivery_id: str = "dlq-sec-1",
        url: str = "https://example.com/webhook",
    ) -> WebhookDeliveryRecord:
        dispatcher = get_webhook_dispatcher()
        rec = WebhookDeliveryRecord(
            delivery_id=delivery_id,
            job_id=uuid4(),
            event_type="job.completed",
            url=url,
            status="exhausted",
            attempts=3,
            max_retries=1,
            last_status_code=500,
            payload={"data": {"k": "v"}},
        )
        dispatcher._deliveries[delivery_id] = rec
        return rec

    @pytest.mark.parametrize(
        "path",
        [
            "/api/v1/webhooks/deliveries/dlq-sec-1/redrive?secret=leaked-token",
            "/api/v1/webhooks/deliveries/dlq-sec-1/redrive?SECRET=leaked-token",
            "/api/v1/webhooks/deliveries/dlq-sec-1/redrive?secret=",
            "/api/v1/webhooks/dlq/dlq-sec-1/redrive?secret=leaked-token",
            "/api/v1/webhooks/dlq/dlq-sec-1/redrive?SECRET=leaked-token",
        ],
    )
    def test_rejects_secret_in_query_string_with_400(self, api_client, path):
        self._seed_exhausted_delivery()
        dispatcher = get_webhook_dispatcher()
        mock_http = AsyncMock()
        dispatcher._client = mock_http

        resp = api_client.post(path)
        assert resp.status_code == 400
        detail = resp.json()["detail"]
        assert "query string" in detail.lower()
        assert "x-webhook-secret" in detail.lower()
        assert "json" in detail.lower()
        assert mock_http.post.call_count == 0

    def test_openapi_schema_does_not_expose_secret_query_param(self, api_client):
        schema = api_client.get("/openapi.json").json()
        for route_path in [
            "/api/v1/webhooks/deliveries/{delivery_id}/redrive",
            "/api/v1/webhooks/dlq/{delivery_id}/redrive",
        ]:
            post_op = schema["paths"][route_path]["post"]
            query_params = [
                p["name"] for p in post_op.get("parameters", []) if p.get("in") == "query"
            ]
            assert "secret" not in query_params

    @pytest.mark.parametrize(
        "endpoint",
        [
            "/api/v1/webhooks/deliveries/dlq-body/redrive",
            "/api/v1/webhooks/dlq/dlq-body/redrive",
        ],
    )
    def test_redrive_accepts_secret_in_json_body(self, api_client, monkeypatch, endpoint):
        monkeypatch.setattr(socket, "getaddrinfo", _fake_getaddrinfo(["93.184.216.34"]))
        self._seed_exhausted_delivery(delivery_id="dlq-body")
        dispatcher = get_webhook_dispatcher()

        captured = {}

        async def _capture_post(url, content, headers, timeout=None):
            captured["content"] = content
            captured["headers"] = headers
            return httpx.Response(200, json={"ok": True})

        mock_http = AsyncMock()
        mock_http.post = AsyncMock(side_effect=_capture_post)
        dispatcher._client = mock_http

        resp = api_client.post(endpoint, json={"secret": "body-hmac-secret"})
        assert resp.status_code == 200
        assert resp.json()["status"] == "success"
        sig = captured["headers"].get("X-SEO-Signature", "")
        assert verify_signature("body-hmac-secret", captured["content"], sig) is True

    @pytest.mark.parametrize(
        "endpoint",
        [
            "/api/v1/webhooks/deliveries/dlq-hdr/redrive",
            "/api/v1/webhooks/dlq/dlq-hdr/redrive",
        ],
    )
    def test_redrive_accepts_secret_in_header(self, api_client, monkeypatch, endpoint):
        monkeypatch.setattr(socket, "getaddrinfo", _fake_getaddrinfo(["93.184.216.34"]))
        self._seed_exhausted_delivery(delivery_id="dlq-hdr")
        dispatcher = get_webhook_dispatcher()

        captured = {}

        async def _capture_post(url, content, headers, timeout=None):
            captured["content"] = content
            captured["headers"] = headers
            return httpx.Response(200, json={"ok": True})

        mock_http = AsyncMock()
        mock_http.post = AsyncMock(side_effect=_capture_post)
        dispatcher._client = mock_http

        resp = api_client.post(endpoint, headers={"X-Webhook-Secret": "header-hmac-secret"})
        assert resp.status_code == 200
        assert resp.json()["status"] == "success"
        sig = captured["headers"].get("X-SEO-Signature", "")
        assert verify_signature("header-hmac-secret", captured["content"], sig) is True

    def test_redrive_body_secret_precedence_and_empty_body_fallback(self, api_client, monkeypatch):
        monkeypatch.setattr(socket, "getaddrinfo", _fake_getaddrinfo(["93.184.216.34"]))
        self._seed_exhausted_delivery(delivery_id="dlq-prec")
        dispatcher = get_webhook_dispatcher()

        captured = {}

        async def _capture_post(url, content, headers, timeout=None):
            captured["content"] = content
            captured["headers"] = headers
            return httpx.Response(200, json={"ok": True})

        mock_http = AsyncMock()
        mock_http.post = AsyncMock(side_effect=_capture_post)
        dispatcher._client = mock_http

        # Body takes precedence over header when both provided
        resp = api_client.post(
            "/api/v1/webhooks/deliveries/dlq-prec/redrive",
            json={"secret": "body-wins"},
            headers={"X-Webhook-Secret": "header-loses"},
        )
        assert resp.status_code == 200
        assert verify_signature("body-wins", captured["content"], captured["headers"]["X-SEO-Signature"]) is True

        # Empty JSON object falls back to X-Webhook-Secret header
        resp2 = api_client.post(
            "/api/v1/webhooks/deliveries/dlq-prec/redrive",
            json={},
            headers={"X-Webhook-Secret": "header-fallback"},
        )
        assert resp2.status_code == 200
        assert verify_signature("header-fallback", captured["content"], captured["headers"]["X-SEO-Signature"]) is True

    def test_redrive_rejects_unknown_body_fields(self, api_client):
        self._seed_exhausted_delivery(delivery_id="dlq-extra")
        resp = api_client.post(
            "/api/v1/webhooks/deliveries/dlq-extra/redrive",
            json={"secret": "ok", "unexpected": True},
        )
        assert resp.status_code == 422

    @pytest.mark.parametrize(
        "endpoint",
        [
            "/api/v1/webhooks/deliveries/dlq-ssrf/redrive",
            "/api/v1/webhooks/dlq/dlq-ssrf/redrive",
        ],
    )
    def test_redrive_blocks_ssrf_target_url_with_400(self, api_client, endpoint):
        self._seed_exhausted_delivery(
            delivery_id="dlq-ssrf",
            url="http://169.254.169.254/latest/meta-data/",
        )
        dispatcher = get_webhook_dispatcher()
        mock_http = AsyncMock()
        dispatcher._client = mock_http

        resp = api_client.post(endpoint)
        assert resp.status_code == 400
        assert "security policy" in resp.json()["detail"].lower()
        assert mock_http.post.call_count == 0
