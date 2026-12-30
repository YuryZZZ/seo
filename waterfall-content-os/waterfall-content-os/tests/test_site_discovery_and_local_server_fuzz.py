"""Malformed-input fuzzing and concurrent loopback hardening tests for site_discovery and local server (TASK-200).

Covers:
1. Null bytes, control chars (C0 + DEL), non-dict/deeply nested payloads, and non-finite JSON
   constants (`NaN`/`Infinity`/`-Infinity`) against `site_discovery` and `POST /v2/site-discovery`.
2. `NaN`/`Infinity`/`-Infinity` lines, secret keys/patterns, and deeply nested objects in local
   JSONL trace files on both `GET /v2/local-traces` and `GET /v2/local/traces` (strict RFC 8259 JSON).
3. Malformed IPv6 `Origin` headers, null-byte/traversal artifact queries, and invalid `limit` values.
4. Concurrent loopback HTTP requests via `ThreadPoolExecutor` across `/v2/site-discovery`,
   `/v2/local-traces`, `/v2/local/traces`, and `/v2/published-artifacts/file`.

Strictly offline/local loopback + tmp_path (zero GCP, zero external network, zero paid APIs).
"""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
import http.client
import json
import os
import sys
import tempfile
import threading
import unittest
import urllib.parse
from pathlib import Path
from typing import Any
from unittest import mock

APP_ROOT = Path(__file__).resolve().parents[1]
SCRIPTS_DIR = APP_ROOT / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

from run_local_waterfall_server import (  # noqa: E402
    _cors_origin_for,
    _redact_trace_payload,
    _redact_trace_secrets,
    create_local_server,
    dispatch_local_request,
    handle_site_discovery_request,
)
import site_discovery  # noqa: E402


def _strict_json_loads(raw: bytes) -> Any:
    """Parse JSON strictly rejecting non-RFC-8259 constants (NaN/Infinity/-Infinity)."""

    def _reject(token: str) -> Any:
        raise ValueError(f"Non-standard JSON constant emitted: {token!r}")

    return json.loads(raw.decode("utf-8"), parse_constant=_reject)


class TestSiteDiscoveryAndRedactionUnitFuzz(unittest.TestCase):
    def test_site_discovery_handles_control_chars_non_dicts_and_deep_nesting(self) -> None:
        # Null bytes, C0 controls, and DEL in URL/domain fields must return HTTP 400
        for bad_domain in (
            "acme.io\x00evil",
            "acme\x07.io",
            "acme\x1f.io",
            "acme\x7f.io",
            "https://acme.io/\x00path",
        ):
            code, resp = handle_site_discovery_request({"domain": bad_domain})
            self.assertEqual(code, 400, f"Expected 400 for {bad_domain!r}, got {code}: {resp!r}")
            self.assertEqual(resp["status"], "error")

        # Control chars inside free-text description/evidence must not crash and must serialize cleanly
        code_ok, resp_ok = handle_site_discovery_request(
            {
                "domain": "clean-fuzz.example.uk",
                "site_description": "Boiler\x00\x01\x07\x1f repair service in Manchester.",
                "first_party_evidence": [
                    "Gas Safe\x00 certified 99.5% uptime",
                    {"statement": "Verified\x1f review", "type": "review", "source": "internal\x00log"},
                ],
            }
        )
        self.assertEqual(code_ok, 200)
        self.assertEqual(resp_ok["schema_version"], site_discovery.SCHEMA_VERSION)
        json.dumps(resp_ok, allow_nan=False)

        # Direct site_discovery fuzzing with non-dict profiles and deeply nested objects
        deep: dict[str, Any] = {}
        cur = deep
        for _ in range(150):
            cur["nested"] = {}
            cur = cur["nested"]
        for bad_profile in (None, 123, ["list"], "str", {"site_description": "saas api", "extra": deep}):
            plan = site_discovery.build_site_discovery_plan(profile_or_state=bad_profile)  # type: ignore[arg-type]
            self.assertEqual(plan["schema_version"], site_discovery.SCHEMA_VERSION)
            json.dumps(plan, allow_nan=False)

    def test_cors_and_trace_redactors_handle_malformed_ipv6_nonfinite_and_deep_nesting(self) -> None:
        # Malformed IPv6 and control-char Origins must return None, never raise
        for bad_origin in ("http://[::1", "http://127.0.0.1:99999", "http://localhost\r\nX:1", "http://localhost\x7f"):
            self.assertIsNone(_cors_origin_for({"Origin": bad_origin}))

        # Non-finite floats in trace structures must become None (strict RFC 8259 JSON)
        poisoned_trace = {
            "score": float("nan"),
            "latency_ms": float("inf"),
            "delta": float("-inf"),
            "api_key": "sk-proj-unit-secret-111111",
            "token": "tok-unit-secret-222222",
            "total_tokens": 256,
        }
        red_s = _redact_trace_secrets(poisoned_trace)
        red_p = _redact_trace_payload(poisoned_trace, ())
        for cleaned in (red_s, red_p):
            dumped = json.dumps(cleaned, allow_nan=False)
            self.assertNotIn("sk-proj-unit-secret-111111", dumped)
            self.assertNotIn("tok-unit-secret-222222", dumped)
            self.assertIsNone(cleaned["score"])
            self.assertIsNone(cleaned["latency_ms"])
            self.assertIsNone(cleaned["delta"])
            self.assertEqual(cleaned["total_tokens"], 256)

        # Deeply nested trace dicts (>32 levels) must truncate cleanly without RecursionError
        deep_trace: Any = {"leaf": "ok"}
        for _ in range(80):
            deep_trace = {"n": deep_trace}
        self.assertIn("TRUNCATED", json.dumps(_redact_trace_secrets(deep_trace), allow_nan=False))
        self.assertIn("TRUNCATED", json.dumps(_redact_trace_payload(deep_trace, ()), allow_nan=False))

    def test_dispatch_rejects_malformed_request_path(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            from local_state_store import LocalStateStore

            store = LocalStateStore(tmp)
            code, resp = dispatch_local_request(object(), store, "GET", "http://[::1/v2/studio")
            self.assertEqual(code, 400)
            self.assertEqual(resp["status"], "error")


class TestLocalServerFuzzAndConcurrencyHTTP(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls._tmp = tempfile.TemporaryDirectory()
        cls.state_dir = Path(cls._tmp.name) / "wf_state"
        cls.trace_file = cls.state_dir / "traces" / "langfuse_local_traces.jsonl"
        cls.trace_file.parent.mkdir(parents=True, exist_ok=True)

        # Seed outside sentinel to guarantee traversal never reads it
        cls.outside_secret = "FUZZ_TRAVERSAL_SECRET_NEVER_LEAK"
        (cls.state_dir / "outside_secret.txt").write_text(cls.outside_secret, encoding="utf-8")

        # Seed JSONL trace file with valid line, corrupt line, NaN/Inf line, secrets, and deep nesting
        deep_nested: Any = {"leaf": "deep"}
        for _ in range(60):
            deep_nested = {"lvl": deep_nested}
        cls.trace_secret_key = "sk-proj-fuzz-trace-secret-999999"
        cls.trace_bearer = "fuzz-bearer-secret-888888"
        lines = [
            "{corrupt json line",
            '{"trace_id":"t-nan","score":NaN,"latency_ms":Infinity,"neg":-Infinity,"api_key":"'
            + cls.trace_secret_key
            + '","authorization":"Bearer '
            + cls.trace_bearer
            + '","token":"tok-fuzz-777777","total_tokens":321}',
            json.dumps({"trace_id": "t-deep", "nested": deep_nested, "total_tokens": 12}),
        ]
        cls.trace_file.write_text("\n".join(lines) + "\n", encoding="utf-8")

        cls._env_patch = mock.patch.dict(
            os.environ,
            {"WATERFALL_LOCAL_TRACES_FILE": str(cls.trace_file)},
            clear=False,
        )
        cls._env_patch.start()

        cls.httpd, cls.store, cls.server_mod = create_local_server(
            host="127.0.0.1",
            port=0,
            state_dir=cls.state_dir,
            load_env=False,
            quiet=True,
        )
        cls.html_payload = "<!DOCTYPE html><html><body><h1>Fuzz Artifact</h1></body></html>"
        cls.store.save_published_deliverables(
            "job-fuzz",
            {
                "masterpiece_page.html": cls.html_payload,
                "deliverable_manifest.json": {"job_id": "job-fuzz", "ok": True},
            },
        )
        cls.port = int(cls.httpd.server_address[1])
        cls._thread = threading.Thread(target=cls.httpd.serve_forever, daemon=True)
        cls._thread.start()

    @classmethod
    def tearDownClass(cls) -> None:
        cls.httpd.shutdown()
        cls.httpd.server_close()
        cls._thread.join(timeout=5)
        cls._env_patch.stop()
        cls._tmp.cleanup()

    def _raw_http(
        self,
        method: str,
        path: str,
        body: bytes | None = None,
        headers: dict[str, str] | None = None,
    ) -> tuple[int, dict[str, str], bytes]:
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=15)
        req_hdrs = {"Host": f"127.0.0.1:{self.port}"}
        if headers:
            req_hdrs.update(headers)
        if body is not None:
            req_hdrs.setdefault("Content-Type", "application/json")
            req_hdrs.setdefault("Content-Length", str(len(body)))
        try:
            conn.request(method, path, body=body, headers=req_hdrs)
            resp = conn.getresponse()
            return int(resp.status), {k.lower(): v for k, v in resp.getheaders()}, resp.read()
        finally:
            conn.close()

    def test_post_site_discovery_rejects_nonfinite_json_deep_nesting_and_malformed_origin(self) -> None:
        # 1. Non-finite JSON constants must be rejected with HTTP 400
        for raw_bad in (
            b'{"domain":"acme.io","score":NaN}',
            b'{"domain":"acme.io","score":Infinity}',
            b'{"domain":"acme.io","score":-Infinity}',
        ):
            code, _h, raw = self._raw_http("POST", "/v2/site-discovery", body=raw_bad)
            self.assertEqual(code, 400, f"Expected 400 for {raw_bad!r}, got {code}")
            body = _strict_json_loads(raw)
            self.assertIn("Invalid JSON", body.get("error", ""))

        # 2. Extremely deep JSON payload (1500 levels) must return HTTP 400 (never 500 RecursionError)
        deep_bytes = (b'{"a":' * 1500) + b"1" + (b"}" * 1500)
        code_deep, _h2, raw_deep = self._raw_http("POST", "/v2/site-discovery", body=deep_bytes)
        self.assertEqual(code_deep, 400)
        _strict_json_loads(raw_deep)

        # 3. Malformed IPv6 Origin on GET/OPTIONS must not crash with 500
        code_opt, hdrs_opt, _ = self._raw_http(
            "OPTIONS",
            "/v2/site-discovery",
            headers={"Origin": "http://[::1"},
        )
        self.assertEqual(code_opt, 403)
        self.assertNotIn("access-control-allow-origin", hdrs_opt)

        code_get, hdrs_get, raw_get = self._raw_http(
            "GET",
            "/v2/local-traces?limit=10",
            headers={"Origin": "http://[::1"},
        )
        self.assertEqual(code_get, 200)
        self.assertNotIn("access-control-allow-origin", hdrs_get)
        _strict_json_loads(raw_get)

    def test_local_traces_both_endpoints_sanitize_nan_inf_secrets_and_depth(self) -> None:
        for endpoint, list_key in (("/v2/local-traces?limit=20", "traces"), ("/v2/local/traces?limit=20", "events")):
            code, hdrs, raw = self._raw_http("GET", endpoint)
            self.assertEqual(code, 200, f"{endpoint} failed with {code}: {raw!r}")
            self.assertIn("application/json", hdrs.get("content-type", "").lower())
            # Strict RFC 8259 parse proves zero NaN/Infinity emitted
            parsed = _strict_json_loads(raw)
            self.assertEqual(parsed["status"], "ok")
            items = parsed[list_key]
            self.assertEqual(len(items), 2)
            raw_text = raw.decode("utf-8")
            self.assertNotIn(self.trace_secret_key, raw_text)
            self.assertNotIn(self.trace_bearer, raw_text)
            self.assertNotIn("tok-fuzz-777777", raw_text)
            nan_item = next(ev for ev in items if ev.get("trace_id") == "t-nan")
            self.assertIsNone(nan_item["score"])
            self.assertIsNone(nan_item["latency_ms"])
            self.assertIsNone(nan_item["neg"])
            self.assertEqual(nan_item["total_tokens"], 321)
            self.assertEqual(nan_item["api_key"], "[REDACTED]")

    def test_published_artifact_file_fuzz_null_bytes_and_traversal_rejected(self) -> None:
        for bad_name in (
            "../outside_secret.txt",
            "..%2Foutside_secret.txt",
            "output/job-fuzz/../../outside_secret.txt",
            "output/job-fuzz/masterpiece_page.html%00.txt",
            "%00",
        ):
            code, _hdrs, raw = self._raw_http("GET", f"/v2/published-artifacts/file?name={bad_name}")
            self.assertEqual(code, 400, f"Expected 400 for {bad_name!r}, got {code}: {raw!r}")
            self.assertNotIn(self.outside_secret, raw.decode("utf-8", errors="replace"))
            _strict_json_loads(raw)

    def test_concurrent_loopback_requests_across_all_endpoints(self) -> None:
        valid_sd_bytes = json.dumps(
            {
                "domain": "concurrent-fuzz.example.uk",
                "site_description": "Enterprise B2B SaaS platform with REST API.",
                "first_party_evidence": [{"type": "credential", "statement": "ISO 27001", "source": "cert"}],
            }
        ).encode("utf-8")
        artifact_q = urllib.parse.urlencode({"name": "output/job-fuzz/masterpiece_page.html"})

        tasks: list[tuple[str, str, str, bytes | None]] = []
        for idx in range(32):
            slot = idx % 6
            if slot == 0:
                tasks.append(("sd_ok", "POST", "/v2/site-discovery", valid_sd_bytes))
            elif slot == 1:
                tasks.append(("sd_bad", "POST", "/v2/site-discovery", b'{"url":"http://[::1"}'))
            elif slot == 2:
                tasks.append(("traces_dash", "GET", "/v2/local-traces?limit=20", None))
            elif slot == 3:
                tasks.append(("traces_slash", "GET", "/v2/local/traces?limit=20", None))
            elif slot == 4:
                tasks.append(("art_ok", "GET", f"/v2/published-artifacts/file?{artifact_q}", None))
            else:
                tasks.append(("art_trav", "GET", "/v2/published-artifacts/file?name=../outside_secret.txt", None))

        def _run_one(item: tuple[str, str, str, bytes | None]) -> tuple[str, int, dict[str, str], bytes]:
            kind, method, path, body = item
            code, hdrs, raw = self._raw_http(method, path, body=body)
            return kind, code, hdrs, raw

        with ThreadPoolExecutor(max_workers=8) as pool:
            results = list(pool.map(_run_one, tasks))

        self.assertEqual(len(results), 32)
        sd_ok_payloads: list[dict[str, Any]] = []
        for kind, code, hdrs, raw in results:
            if kind == "sd_ok":
                self.assertEqual(code, 200)
                body = _strict_json_loads(raw)
                self.assertEqual(body["schema_version"], "site_discovery_v1")
                self.assertTrue(body["zero_gcp"])
                sd_ok_payloads.append(body)
            elif kind == "sd_bad":
                self.assertEqual(code, 400)
                _strict_json_loads(raw)
            elif kind in ("traces_dash", "traces_slash"):
                self.assertEqual(code, 200)
                _strict_json_loads(raw)
                text = raw.decode("utf-8")
                self.assertNotIn(self.trace_secret_key, text)
                self.assertNotIn(self.trace_bearer, text)
            elif kind == "art_ok":
                self.assertEqual(code, 200)
                self.assertEqual(hdrs.get("x-content-type-options"), "nosniff")
                self.assertEqual(raw.decode("utf-8"), self.html_payload)
            else:
                self.assertEqual(code, 400)
                self.assertNotIn(self.outside_secret, raw.decode("utf-8", errors="replace"))

        self.assertGreaterEqual(len(sd_ok_payloads), 5)
        for payload in sd_ok_payloads[1:]:
            self.assertEqual(payload, sd_ok_payloads[0])


if __name__ == "__main__":
    unittest.main()
