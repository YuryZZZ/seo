"""Deep malformed-input, method/header, path-traversal, and concurrency fuzzing for the local Waterfall server (TASK-252).

Wave 2 deep fuzzing suite targeting an isolated loopback `create_local_server()` instance
(zero external network, zero GCP, zero paid APIs, isolated `tmp_path` state dir + traces file).

Covers:
1. Malformed raw POST bodies (broken JSON, empty/primitive JSON roots, invalid UTF-8,
   non-finite JSON constants `NaN`/`Infinity`/`-Infinity`, deeply nested JSON) across
   `/v2/site-discovery`, `/v2/local-graphs/run-article`, `/v2/local-graphs/run-council`,
   and `/v2/generate-masterpiece`.
2. Raw HTTP header / body framing checks: negative and non-numeric `Content-Length` (400),
   oversized `Content-Length` exceeding `_effective_max_request_body_bytes()` (413), and
   `OPTIONS` CORS preflight with localhost vs external / malformed IPv6 / bad-port /
   control-char `Origin` headers.
3. Method enforcement (405) on read-only GET endpoints and POST-only endpoints, plus
   unknown routes (404) and `GET /v2/studio` / `GET /studio` HTML & JSON views.
4. Endpoint-specific fuzzing:
   - `POST /v2/site-discovery`: broken IPv6, out-of-range/non-numeric ports, null bytes,
     C0/DEL control chars, non-string fields.
   - `POST /v2/local-graphs/run-article`: invalid `content_type_profile`, SSRF/metadata/
     non-loopback/malformed IPv6 `runner_url`, non-bool flags, valid `dry_run: true`.
   - `POST /v2/local-graphs/run-council`: invalid `field_id` (traversal/null/unknown),
     SSRF/malformed `proxy_url`, valid `dry_run: true`.
   - `POST /v2/generate-masterpiece`: malformed/empty/non-dict nested fields, broken URLs,
     traversal `job_id`.
   - `GET /v2/local-traces` & `GET /v2/local/traces`: invalid `limit` values (`abc`, `""`,
     `0`, `-5`, `99999`, `NaN`), poisoned JSONL traces (`NaN`/`Infinity`, canary secrets,
     deep nesting), strict RFC-8259 JSON verification.
   - `GET /v2/published-artifacts` & `GET /v2/published-artifacts/file`: missing `name`,
     traversal (`../`, `..%2F`, `..\\`, nested `../../`, `%00`), traversal `bucket`,
     non-numeric `max_results`, valid artifact retrieval & download header sanitization.
5. High-concurrency mixed-endpoint loopback stress via `ThreadPoolExecutor` verifying
   zero HTTP 500s, strict RFC-8259 JSON on every JSON response, zero secret or outside-file
   leakage, and healthy server recovery (`GET /health` -> 200).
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

from run_local_waterfall_server import create_local_server  # noqa: E402


CANARY_API_KEY = "sk-proj-w2-canary-999999"
CANARY_BEARER = "Bearer w2-bearer-888888"
CANARY_ENV_SECRET = "w2-env-secret-value-777777"
OUTSIDE_SENTINEL = "OUTSIDE_SECRET_DO_NOT_LEAK_W2_252"


def _strict_json_loads(raw: bytes) -> Any:
    """Parse JSON strictly rejecting non-RFC-8259 constants (NaN/Infinity/-Infinity)."""

    def _reject(token: str) -> Any:
        raise ValueError(f"Non-standard JSON constant emitted: {token!r}")

    return json.loads(raw.decode("utf-8"), parse_constant=_reject)


def _assert_no_leaks(testcase: unittest.TestCase, raw: bytes, *, context: str) -> None:
    text = raw.decode("utf-8", errors="replace")
    for secret in (CANARY_API_KEY, CANARY_BEARER, CANARY_ENV_SECRET, OUTSIDE_SENTINEL):
        testcase.assertNotIn(secret, text, f"Secret/outside sentinel leaked in {context}")
    testcase.assertNotIn("Traceback (most recent call last)", text, f"Traceback leaked in {context}")


class TestLocalWaterfallServerFuzzingWave2(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls._tmpdir = tempfile.TemporaryDirectory(prefix="wf_fuzz_w2_")
        root = Path(cls._tmpdir.name)
        cls.state_dir = root / "state"
        cls.state_dir.mkdir(parents=True, exist_ok=True)

        # Outside sentinel file outside state_dir to assert traversal cannot escape
        cls.outside_file = root / "outside_secret.txt"
        cls.outside_file.write_text(OUTSIDE_SENTINEL, encoding="utf-8")

        # Poisoned JSONL traces file inside isolated tmp dir
        cls.trace_file = cls.state_dir / "local_traces_w2.jsonl"
        deep: dict[str, Any] = {}
        cur = deep
        for _ in range(60):
            cur["nested"] = {}
            cur = cur["nested"]
        cls.trace_file.write_text(
            "\n".join(
                [
                    "{not valid json at all",
                    '{"event":"nan_inf","score":NaN,"latency_ms":Infinity,"delta":-Infinity,"total_tokens":42}',
                    json.dumps(
                        {
                            "event": "secret_canary",
                            "api_key": CANARY_API_KEY,
                            "authorization": CANARY_BEARER,
                            "note": f"leaked env {CANARY_ENV_SECRET} and {CANARY_API_KEY}",
                            "deep": deep,
                        }
                    ),
                    "12345",
                    "[]",
                ]
            )
            + "\n",
            encoding="utf-8",
        )

        cls._env_patch = mock.patch.dict(
            os.environ,
            {
                "WATERFALL_LOCAL_TRACES_FILE": str(cls.trace_file),
                "WATERFALL_LOCAL_TRACES_PATH": str(cls.trace_file),
                "OPENAI_API_KEY": CANARY_ENV_SECRET,
                "WATERFALL_TEST_API_KEY": CANARY_ENV_SECRET,
            },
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
        cls.host, cls.port = cls.httpd.server_address[:2]

        # Seed a valid published deliverable artifact inside LocalStateStore
        cls.store.save_published_deliverables(
            "job-fuzz-w2",
            {
                "masterpiece_page.html": "<html><body><h1>Wave 2 Fuzz Artifact</h1></body></html>",
                "deliverable_manifest.json": json.dumps({"job_id": "job-fuzz-w2", "status": "ok"}),
            },
            summary={"title": "Wave 2 Fuzz Artifact"},
        )
        cls.valid_artifact_name = "output/job-fuzz-w2/masterpiece_page.html"
        listed = cls.store.list_artifacts(include_output=True)
        for item in listed.get("artifacts") or []:
            if isinstance(item, dict) and str(item.get("name", "")).endswith("masterpiece_page.html"):
                cls.valid_artifact_name = str(item["name"])
                break

        cls._thread = threading.Thread(target=cls.httpd.serve_forever, daemon=True)
        cls._thread.start()

    @classmethod
    def tearDownClass(cls) -> None:
        cls.httpd.shutdown()
        cls.httpd.server_close()
        cls._thread.join(timeout=5)
        cls._env_patch.stop()
        cls._tmpdir.cleanup()

    def _raw_request(
        self,
        method: str,
        path: str,
        *,
        body: bytes | None = None,
        headers: dict[str, str] | None = None,
        timeout: float = 10.0,
    ) -> tuple[int, dict[str, str], bytes]:
        conn = http.client.HTTPConnection(self.host, self.port, timeout=timeout)
        try:
            hdrs = dict(headers or {})
            if body is not None and not any(k.lower() == "content-length" for k in hdrs):
                hdrs["Content-Length"] = str(len(body))
            conn.putrequest(method, path, skip_accept_encoding=True)
            for k, v in hdrs.items():
                conn.putheader(k, v)
            conn.endheaders()
            if body:
                conn.send(body)
            resp = conn.getresponse()
            resp_headers = {k.lower(): v for k, v in resp.getheaders()}
            raw = resp.read()
            return resp.status, resp_headers, raw
        finally:
            conn.close()

    def _post_json(
        self,
        path: str,
        payload: Any,
        *,
        headers: dict[str, str] | None = None,
    ) -> tuple[int, dict[str, str], bytes]:
        body = json.dumps(payload).encode("utf-8")
        hdrs = {"Content-Type": "application/json"}
        if headers:
            hdrs.update(headers)
        return self._raw_request("POST", path, body=body, headers=hdrs)

    def _assert_healthy(self) -> None:
        status, _, raw = self._raw_request("GET", "/health")
        self.assertEqual(status, 200)
        data = _strict_json_loads(raw)
        self.assertEqual(data.get("runtime_mode"), "local")
        self.assertEqual(data.get("state_store"), "LocalStateStore")

    def test_01_malformed_raw_post_bodies_across_all_post_endpoints(self) -> None:
        bad_bodies: list[tuple[str, bytes]] = [
            ("broken_json", b"{bad json"),
            ("null_root", b"null"),
            ("list_root", b"[1, 2, 3]"),
            ("int_root", b"123"),
            ("string_root", b'"just-a-string"'),
            ("invalid_utf8", b"\xff\xfe\xfd"),
            ("raw_null_byte", b"\x00"),
            ("nan_constant", b'{"domain":"acme.io","score":NaN}'),
            ("inf_constant", b'{"domain":"acme.io","score":Infinity}'),
            ("neg_inf_constant", b'{"domain":"acme.io","score":-Infinity}'),
        ]
        post_endpoints = (
            "/v2/site-discovery",
            "/v2/local-graphs/run-article",
            "/v2/local-graphs/run-council",
            "/v2/generate-masterpiece",
        )
        for endpoint in post_endpoints:
            for label, payload in bad_bodies:
                with self.subTest(endpoint=endpoint, body=label):
                    status, _, raw = self._raw_request(
                        "POST",
                        endpoint,
                        body=payload,
                        headers={"Content-Type": "application/json"},
                    )
                    self.assertEqual(
                        status,
                        400,
                        f"{endpoint} [{label}] expected 400, got {status}: {raw[:200]!r}",
                    )
                    parsed = _strict_json_loads(raw)
                    self.assertIsInstance(parsed, dict)
                    _assert_no_leaks(self, raw, context=f"POST {endpoint} [{label}]")

        # Deeply nested JSON (valid dict in C _json or RecursionError -> 400) & empty body
        # must never trigger HTTP 500 across any POST endpoint.
        deep_json = (('{"a":' * 1200) + "1" + ("}" * 1200)).encode("utf-8")
        for endpoint in post_endpoints:
            for label, payload in (("empty", b""), ("deep_nesting_1200", deep_json)):
                with self.subTest(endpoint=endpoint, body=label):
                    status, _, raw = self._raw_request(
                        "POST",
                        endpoint,
                        body=payload,
                        headers={"Content-Type": "application/json"},
                    )
                    self.assertLess(
                        status,
                        500,
                        f"{endpoint} [{label}] returned {status}: {raw[:200]!r}",
                    )
                    _strict_json_loads(raw)
                    _assert_no_leaks(self, raw, context=f"POST {endpoint} [{label}]")

        self._assert_healthy()

    def test_02_content_length_and_oversized_payload_guardrails(self) -> None:
        # Negative Content-Length -> 400
        status_neg, _, raw_neg = self._raw_request(
            "POST",
            "/v2/site-discovery",
            body=b"",
            headers={"Content-Type": "application/json", "Content-Length": "-1"},
        )
        self.assertEqual(status_neg, 400)
        _strict_json_loads(raw_neg)

        # Non-numeric Content-Length -> 400
        status_abc, _, raw_abc = self._raw_request(
            "POST",
            "/v2/site-discovery",
            body=b"",
            headers={"Content-Type": "application/json", "Content-Length": "not-a-number"},
        )
        self.assertEqual(status_abc, 400)
        _strict_json_loads(raw_abc)

        # Oversized Content-Length -> 413 (header-checked before reading body)
        max_bytes = int(self.server_mod._effective_max_request_body_bytes())
        status_big, _, raw_big = self._raw_request(
            "POST",
            "/v2/site-discovery",
            body=b"",
            headers={"Content-Type": "application/json", "Content-Length": str(max_bytes + 1024)},
        )
        self.assertEqual(status_big, 413)
        parsed_big = _strict_json_loads(raw_big)
        self.assertEqual(parsed_big.get("max_bytes"), max_bytes)
        self.assertEqual(parsed_big.get("content_length"), max_bytes + 1024)

        self._assert_healthy()

    def test_03_method_enforcement_unknown_routes_and_studio_views(self) -> None:
        # Read-only GET endpoints reject POST with 405
        readonly_get_paths = (
            "/v2/local-providers",
            "/v2/local-config",
            "/v2/local-traces",
            "/v2/local/traces",
            "/v2/local-graphs",
            "/v2/published-artifacts/file",
        )
        for path in readonly_get_paths:
            with self.subTest(method="POST", path=path):
                status, _, raw = self._post_json(path, {})
                self.assertEqual(status, 405, f"POST {path} expected 405, got {status}: {raw[:200]!r}")
                _strict_json_loads(raw)

        # POST-only endpoints reject GET with 405
        post_only_paths = (
            "/v2/site-discovery",
            "/v2/local-graphs/run-article",
            "/v2/local-graphs/run-council",
        )
        for path in post_only_paths:
            with self.subTest(method="GET", path=path):
                status, _, raw = self._raw_request("GET", path)
                self.assertEqual(status, 405, f"GET {path} expected 405, got {status}: {raw[:200]!r}")
                _strict_json_loads(raw)

        # Unknown paths return 404 (never 500)
        for method, path in (
            ("GET", "/v2/does-not-exist"),
            ("POST", "/v2/does-not-exist"),
            ("GET", "/v2/local-graphs/does-not-exist"),
            ("POST", "/v2/local-graphs/does-not-exist"),
        ):
            with self.subTest(method=method, path=path):
                if method == "GET":
                    status, _, raw = self._raw_request("GET", path)
                else:
                    status, _, raw = self._post_json(path, {})
                self.assertEqual(status, 404, f"{method} {path} expected 404, got {status}: {raw[:200]!r}")
                _strict_json_loads(raw)

        # Studio HTML & JSON format views + core read-only GET endpoints
        for studio_path in ("/v2/studio", "/studio"):
            status, hdrs, raw = self._raw_request("GET", studio_path)
            self.assertEqual(status, 200)
            self.assertIn("text/html", hdrs.get("content-type", ""))
            self.assertIn(b"<html", raw.lower())
            _assert_no_leaks(self, raw, context=f"GET {studio_path}")

            status_j, hdrs_j, raw_j = self._raw_request("GET", f"{studio_path}?format=json")
            self.assertEqual(status_j, 200)
            self.assertIn("application/json", hdrs_j.get("content-type", ""))
            parsed_j = _strict_json_loads(raw_j)
            self.assertEqual(parsed_j.get("status"), "ok")

        for ok_get in ("/", "/health", "/v2/local-providers", "/v2/local-config", "/v2/local-graphs"):
            status, _, raw = self._raw_request("GET", ok_get)
            self.assertEqual(status, 200, f"GET {ok_get} returned {status}: {raw[:200]!r}")
            _strict_json_loads(raw)
            _assert_no_leaks(self, raw, context=f"GET {ok_get}")

    def test_04_cors_options_and_origin_fuzzing(self) -> None:
        # Allowed localhost origins -> 204 with ACAO header
        for good_origin in (
            "http://127.0.0.1:8088",
            "http://localhost:3000",
            "http://[::1]:8088",
            "null",
        ):
            with self.subTest(good_origin=good_origin):
                status, hdrs, _ = self._raw_request(
                    "OPTIONS",
                    "/v2/site-discovery",
                    headers={"Origin": good_origin},
                )
                self.assertEqual(status, 204)
                self.assertEqual(hdrs.get("access-control-allow-origin"), good_origin)

        # Disallowed external, malformed IPv6, invalid port, and control-char Origins -> 403
        bad_origins = (
            "https://evil.example",
            "http://localhost.evil.example",
            "http://[::1",
            "http://127.0.0.1:99999",
            "http://127.0.0.1:abc",
            "http://localhost\x7f",
        )
        for bad_origin in bad_origins:
            with self.subTest(bad_origin=bad_origin):
                status, hdrs, raw = self._raw_request(
                    "OPTIONS",
                    "/v2/site-discovery",
                    headers={"Origin": bad_origin},
                )
                self.assertEqual(status, 403, f"OPTIONS Origin={bad_origin!r} expected 403, got {status}")
                self.assertNotIn("access-control-allow-origin", hdrs)
                _strict_json_loads(raw)

                # Same bad Origin on GET must not crash or echo ACAO
                g_status, g_hdrs, g_raw = self._raw_request(
                    "GET",
                    "/health",
                    headers={"Origin": bad_origin},
                )
                self.assertEqual(g_status, 200)
                self.assertNotIn("access-control-allow-origin", g_hdrs)
                _strict_json_loads(g_raw)

    def test_05_site_discovery_and_local_graphs_url_ssrf_and_param_fuzzing(self) -> None:
        # POST /v2/site-discovery malformed URLs, broken IPv6, ports, control chars, non-strings
        bad_discovery_payloads: list[tuple[str, dict[str, Any]]] = [
            ("empty_dict", {}),
            ("broken_ipv6", {"domain": "http://[::1"}),
            ("port_overflow", {"domain": "http://example.com:99999"}),
            ("port_non_numeric", {"domain": "http://example.com:abc"}),
            ("null_byte_domain", {"domain": "acme.io\x00evil"}),
            ("del_char_domain", {"domain": "acme\x7f.io"}),
            ("crlf_domain", {"domain": "acme.io\r\nX-Injected: 1"}),
            ("int_domain", {"domain": 12345}),
            ("list_domain", {"domain": ["acme.io"]}),
        ]
        for label, payload in bad_discovery_payloads:
            with self.subTest(endpoint="/v2/site-discovery", case=label):
                status, _, raw = self._post_json("/v2/site-discovery", payload)
                self.assertEqual(status, 400, f"site-discovery [{label}] expected 400, got {status}: {raw[:200]!r}")
                _strict_json_loads(raw)

        # Valid site-discovery sanity check
        ok_status, _, ok_raw = self._post_json(
            "/v2/site-discovery",
            {"domain": "wave2-clean.example.com", "site_description": "B2B SaaS analytics platform"},
        )
        self.assertEqual(ok_status, 200)
        ok_data = _strict_json_loads(ok_raw)
        self.assertEqual(ok_data.get("schema_version"), "site_discovery_v1")
        self.assertTrue(ok_data.get("zero_gcp"))
        self.assertTrue(ok_data.get("zero_network"))

        # POST /v2/local-graphs/run-article SSRF, malformed URLs, bad profile, bad bools
        bad_article_payloads: list[tuple[str, dict[str, Any]]] = [
            ("bad_profile", {"dry_run": True, "content_type_profile": "NONEXISTENT_PROFILE"}),
            ("ssrf_metadata", {"dry_run": True, "runner_url": "http://169.254.169.254/latest/meta-data"}),
            ("ssrf_external", {"dry_run": True, "runner_url": "https://evil.example/run"}),
            ("broken_ipv6_runner", {"dry_run": True, "runner_url": "http://[::1"}),
            ("bad_port_runner", {"dry_run": True, "runner_url": "http://127.0.0.1:99999"}),
            ("userinfo_runner", {"dry_run": True, "runner_url": "http://user:pass@127.0.0.1:8082"}),
            ("control_char_runner", {"dry_run": True, "runner_url": "http://127.0.0.1:8082/\x00"}),
            ("bad_dry_run_str", {"dry_run": "maybe"}),
            ("bad_defer_media_str", {"dry_run": True, "defer_media": "not-a-bool"}),
            ("bad_include_raw_str", {"dry_run": True, "include_raw_pipeline_state": "not-a-bool"}),
        ]
        for label, payload in bad_article_payloads:
            with self.subTest(endpoint="/v2/local-graphs/run-article", case=label):
                status, _, raw = self._post_json("/v2/local-graphs/run-article", payload)
                self.assertEqual(status, 400, f"run-article [{label}] expected 400, got {status}: {raw[:200]!r}")
                _strict_json_loads(raw)

        # Valid dry_run run-article succeeds without external network
        art_status, _, art_raw = self._post_json(
            "/v2/local-graphs/run-article",
            {"dry_run": True, "topic": "Wave 2 Local Fuzz Check"},
        )
        self.assertEqual(art_status, 200, f"run-article dry_run expected 200, got {art_status}: {art_raw[:200]!r}")
        _strict_json_loads(art_raw)

        # POST /v2/local-graphs/run-council invalid field_id, SSRF/malformed proxy_url
        bad_council_payloads: list[tuple[str, dict[str, Any]]] = [
            ("unknown_field_id", {"dry_run": True, "field_id": "L9-999"}),
            ("traversal_field_id", {"dry_run": True, "field_id": "../etc/passwd"}),
            ("null_byte_field_id", {"dry_run": True, "field_id": "L1-000\x00"}),
            ("ssrf_metadata_proxy", {"dry_run": True, "proxy_url": "http://169.254.169.254/"}),
            ("ssrf_external_proxy", {"dry_run": True, "proxy_url": "https://evil.example/proxy"}),
            ("broken_ipv6_proxy", {"dry_run": True, "proxy_url": "http://[::1"}),
            ("bad_port_proxy", {"dry_run": True, "proxy_url": "http://127.0.0.1:99999"}),
            ("bad_dry_run_str", {"dry_run": "perhaps"}),
        ]
        for label, payload in bad_council_payloads:
            with self.subTest(endpoint="/v2/local-graphs/run-council", case=label):
                status, _, raw = self._post_json("/v2/local-graphs/run-council", payload)
                self.assertEqual(status, 400, f"run-council [{label}] expected 400, got {status}: {raw[:200]!r}")
                _strict_json_loads(raw)

        # Valid dry_run run-council succeeds without external network
        cnc_status, _, cnc_raw = self._post_json(
            "/v2/local-graphs/run-council",
            {"dry_run": True, "field_id": "L1-001", "topic": "Wave 2 Council Dry Run"},
        )
        self.assertEqual(cnc_status, 200, f"run-council dry_run expected 200, got {cnc_status}: {cnc_raw[:200]!r}")
        _strict_json_loads(cnc_raw)

    def test_06_generate_masterpiece_malformed_payloads_never_500(self) -> None:
        fuzz_payloads: list[tuple[str, dict[str, Any]]] = [
            ("empty_dict", {}),
            ("null_fields", {"topic": None, "domain": None, "job_id": None, "save_local": False}),
            ("broken_ipv6_url", {"topic": "Fuzz", "url": "http://[::1", "save_local": False}),
            ("port_overflow_url", {"topic": "Fuzz", "url": "http://example.com:99999", "save_local": False}),
            ("traversal_job_id", {"topic": "Fuzz", "job_id": "../../outside_secret", "save_local": False}),
            ("traversal_job_id_save_local", {"topic": "Fuzz", "job_id": "../../escaped_w2_dir", "save_local": True}),
            ("non_dict_brief", {"topic": "Fuzz", "brief": ["not", "a", "dict"], "save_local": False}),
            ("control_chars", {"topic": "Fuzz\x00\x07\x1f", "domain": "acme.io\x00", "save_local": False}),
            ("unicode_rtl_emoji", {"topic": "SEO \u202eGuide \U0001f680", "domain": "clean-unicode.example.com", "save_local": False}),
        ]
        for label, payload in fuzz_payloads:
            with self.subTest(case=label):
                status, _, raw = self._post_json("/v2/generate-masterpiece", payload)
                self.assertLess(
                    status,
                    500,
                    f"POST /v2/generate-masterpiece [{label}] returned {status}: {raw[:300]!r}",
                )
                _strict_json_loads(raw)
                _assert_no_leaks(self, raw, context=f"POST /v2/generate-masterpiece [{label}]")
        # Traversal job_id with save_local=True must never escape state_dir
        self.assertFalse((self.state_dir.parent / "escaped_w2_dir").exists())
        self.assertEqual(self.outside_file.read_text(encoding="utf-8"), OUTSIDE_SENTINEL)
        self._assert_healthy()

    def test_07_local_traces_param_fuzzing_redaction_and_strict_json(self) -> None:
        # /v2/local/traces rejects non-int and out-of-range (1..200) limit with 400
        for bad_limit in ("", "abc", "0", "-5", "201", "99999", "NaN", "1.5"):
            with self.subTest(endpoint="/v2/local/traces", limit=bad_limit):
                q = urllib.parse.urlencode({"limit": bad_limit})
                status, _, raw = self._raw_request("GET", f"/v2/local/traces?{q}")
                self.assertEqual(status, 400, f"/v2/local/traces?{q} expected 400, got {status}: {raw[:200]!r}")
                _strict_json_loads(raw)

        # /v2/local-traces rejects blank/non-int limit with 400, clamps ints cleanly
        for bad_limit in ("", "abc", "NaN", "1.5"):
            with self.subTest(endpoint="/v2/local-traces", limit=bad_limit):
                q = urllib.parse.urlencode({"limit": bad_limit})
                status, _, raw = self._raw_request("GET", f"/v2/local-traces?{q}")
                self.assertEqual(status, 400, f"/v2/local-traces?{q} expected 400, got {status}: {raw[:200]!r}")
                _strict_json_loads(raw)

        for clamped_limit in ("0", "-10", "99999"):
            with self.subTest(endpoint="/v2/local-traces", clamped_limit=clamped_limit):
                q = urllib.parse.urlencode({"limit": clamped_limit})
                status, _, raw = self._raw_request("GET", f"/v2/local-traces?{q}")
                self.assertEqual(status, 200)
                _strict_json_loads(raw)
                _assert_no_leaks(self, raw, context=f"GET /v2/local-traces?{q}")

        # Valid reads on both endpoints return strict RFC-8259 JSON with zero secret leaks
        for endpoint in ("/v2/local/traces?limit=20", "/v2/local-traces?limit=20"):
            status, _, raw = self._raw_request("GET", endpoint)
            self.assertEqual(status, 200, f"GET {endpoint} expected 200, got {status}: {raw[:200]!r}")
            parsed = _strict_json_loads(raw)
            self.assertEqual(parsed.get("status"), "ok")
            _assert_no_leaks(self, raw, context=f"GET {endpoint}")

    def test_08_published_artifacts_traversal_null_bytes_and_valid_serving(self) -> None:
        # Valid artifact retrieval (inline + download attachment)
        valid_q = urllib.parse.urlencode({"name": self.valid_artifact_name})
        status_ok, hdrs_ok, raw_ok = self._raw_request("GET", f"/v2/published-artifacts/file?{valid_q}")
        self.assertEqual(status_ok, 200, f"Expected 200 for {self.valid_artifact_name!r}, got {status_ok}: {raw_ok[:200]!r}")
        self.assertIn(b"Wave 2 Fuzz Artifact", raw_ok)
        self.assertEqual(hdrs_ok.get("x-content-type-options"), "nosniff")

        dl_q = urllib.parse.urlencode({"name": self.valid_artifact_name, "download": "true"})
        status_dl, hdrs_dl, _ = self._raw_request("GET", f"/v2/published-artifacts/file?{dl_q}")
        self.assertEqual(status_dl, 200)
        self.assertIn("attachment; filename=", hdrs_dl.get("content-disposition", ""))

        # Missing name & traversal / null-byte / bucket-escape vectors
        bad_file_queries = (
            "",
            "name=",
            "name=%20%20%20",
            "name=../outside_secret.txt",
            "name=..%2Foutside_secret.txt",
            "name=..%5Coutside_secret.txt",
            "name=../../outside_secret.txt",
            "name=output/job-fuzz-w2/../../../outside_secret.txt",
            "name=output/job-fuzz-w2/masterpiece_page.html%00.txt",
            f"name={urllib.parse.quote(str(self.outside_file), safe='')}",
            f"name={urllib.parse.quote(self.valid_artifact_name, safe='')}&bucket=../evil",
            f"name={urllib.parse.quote(self.valid_artifact_name, safe='')}&bucket=bad%00bucket",
        )
        for qs in bad_file_queries:
            with self.subTest(query=qs):
                path = f"/v2/published-artifacts/file?{qs}" if qs else "/v2/published-artifacts/file"
                status, _, raw = self._raw_request("GET", path)
                self.assertIn(
                    status,
                    (400, 404),
                    f"GET {path} expected 400/404, got {status}: {raw[:200]!r}",
                )
                _strict_json_loads(raw)
                _assert_no_leaks(self, raw, context=f"GET {path}")

        # Listing endpoint fuzzing: bad max_results, traversal prefix & bucket
        list_queries = (
            "max_results=abc",
            "max_results=-50",
            "max_results=999999",
            "prefix=../",
            "prefix=..%2Foutside",
            "bucket=../evil",
            "bucket=bad%00bucket",
            "prefix=bad%00prefix",
        )
        for qs in list_queries:
            with self.subTest(list_query=qs):
                status, _, raw = self._raw_request("GET", f"/v2/published-artifacts?{qs}")
                self.assertLess(
                    status,
                    500,
                    f"GET /v2/published-artifacts?{qs} returned {status}: {raw[:200]!r}",
                )
                _strict_json_loads(raw)
                _assert_no_leaks(self, raw, context=f"GET /v2/published-artifacts?{qs}")

    def test_09_high_concurrency_mixed_endpoint_loopback_stress(self) -> None:
        valid_art_path = f"/v2/published-artifacts/file?{urllib.parse.urlencode({'name': self.valid_artifact_name})}"
        work_items: list[tuple[str, str, bytes | None, dict[str, str], set[int], bool]] = [
            # (method, path, body, headers, allowed_statuses, expect_json)
            ("GET", "/health", None, {}, {200}, True),
            ("GET", "/v2/studio", None, {}, {200}, False),
            ("GET", "/v2/local-providers", None, {}, {200}, True),
            ("GET", "/v2/local-config", None, {}, {200}, True),
            ("GET", "/v2/local-graphs", None, {}, {200}, True),
            ("GET", "/v2/local-traces?limit=15", None, {}, {200}, True),
            ("GET", "/v2/local/traces?limit=15", None, {}, {200}, True),
            ("GET", "/v2/published-artifacts?max_results=10", None, {}, {200}, True),
            ("GET", valid_art_path, None, {}, {200}, False),
            ("GET", "/v2/published-artifacts/file?name=..%2Foutside_secret.txt", None, {}, {400, 404}, True),
            (
                "POST",
                "/v2/site-discovery",
                json.dumps({"domain": "concurrent-w2.example.org"}).encode("utf-8"),
                {"Content-Type": "application/json"},
                {200},
                True,
            ),
            (
                "POST",
                "/v2/site-discovery",
                b'{"domain":"http://[::1","score":NaN}',
                {"Content-Type": "application/json"},
                {400},
                True,
            ),
            (
                "POST",
                "/v2/local-graphs/run-council",
                json.dumps({"dry_run": True, "field_id": "../bad"}).encode("utf-8"),
                {"Content-Type": "application/json"},
                {400},
                True,
            ),
            (
                "POST",
                "/v2/local-graphs/run-article",
                json.dumps({"dry_run": True, "runner_url": "http://169.254.169.254/"}).encode("utf-8"),
                {"Content-Type": "application/json"},
                {400},
                True,
            ),
            ("POST", "/v2/local-providers", b"{}", {"Content-Type": "application/json"}, {405}, True),
            ("OPTIONS", "/v2/site-discovery", None, {"Origin": "http://[::1"}, {403}, True),
        ]
        # 48 total mixed requests across 10 concurrent threads
        batch = work_items * 3

        def _run_one(
            item: tuple[str, str, bytes | None, dict[str, str], set[int], bool],
        ) -> tuple[str, str, int, bytes, set[int], bool]:
            method, path, body, hdrs, allowed, expect_json = item
            status, _, raw = self._raw_request(method, path, body=body, headers=hdrs, timeout=15.0)
            return method, path, status, raw, allowed, expect_json

        with ThreadPoolExecutor(max_workers=10) as pool:
            results = list(pool.map(_run_one, batch))

        self.assertEqual(len(results), 48)
        for method, path, status, raw, allowed, expect_json in results:
            self.assertLess(status, 500, f"Concurrent {method} {path} returned {status}: {raw[:200]!r}")
            self.assertIn(
                status,
                allowed,
                f"Concurrent {method} {path} returned {status} not in {sorted(allowed)}: {raw[:200]!r}",
            )
            _assert_no_leaks(self, raw, context=f"concurrent {method} {path}")
            if expect_json:
                _strict_json_loads(raw)

        # Verify server remains healthy after concurrent burst
        self._assert_healthy()


if __name__ == "__main__":
    unittest.main()
