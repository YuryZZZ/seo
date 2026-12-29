"""Unit and concurrency tests for Waterfall Cloud Run server GCS state, ledger locking, W4 binding, W5 opt-in probes, W12 dates, and W13 body size caps."""

from __future__ import annotations

import importlib.util
import io
import json
import os
import sys
import threading
import unittest
import urllib.error
import urllib.parse
from contextlib import contextmanager
from datetime import date
from pathlib import Path
from typing import Any
from unittest import mock

APP_ROOT = Path(__file__).resolve().parents[1]
SCRIPTS_DIR = APP_ROOT / "scripts"


def _load_server() -> Any:
    if str(SCRIPTS_DIR) not in sys.path:
        sys.path.insert(0, str(SCRIPTS_DIR))
    path = SCRIPTS_DIR / "waterfall_v2_cloudrun_server.py"
    spec = importlib.util.spec_from_file_location("wf2_server_gcs_locks_test", str(path))
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class _FakeResponse:
    def __init__(self, body: bytes, status: int = 200, headers: dict[str, str] | None = None) -> None:
        self._body = body
        self.status = status
        self.headers = headers or {}

    def read(self) -> bytes:
        return self._body

    def __enter__(self) -> "_FakeResponse":
        return self

    def __exit__(self, *args: Any) -> bool:
        return False


class _FakeGCSBackend:
    """Thread-safe fake GCS JSON API + metadata server."""

    def __init__(self) -> None:
        self.lock = threading.Lock()
        self.objects: dict[tuple[str, str], tuple[bytes, int]] = {}
        self.next_gen = 1
        self.read_error: Exception | None = None
        self.token_error: Exception | None = None
        self.inject_412_once_for: str | None = None
        self.read_calls: list[tuple[str, str]] = []
        self.write_calls: list[dict[str, Any]] = []

    def seed_json(self, bucket: str, obj_name: str, data: Any) -> int:
        raw = json.dumps(data, ensure_ascii=False, indent=2).encode("utf-8")
        with self.lock:
            gen = self.next_gen
            self.next_gen += 1
            self.objects[(bucket, obj_name)] = (raw, gen)
            return gen

    def read_stored_json(self, bucket: str, obj_name: str) -> Any | None:
        with self.lock:
            entry = self.objects.get((bucket, obj_name))
            return json.loads(entry[0].decode("utf-8")) if entry is not None else None

    def urlopen(self, req: Any, timeout: float | None = None) -> _FakeResponse:
        url = str(getattr(req, "full_url", req))
        method = str(getattr(req, "get_method", lambda: "GET")()).upper()
        parsed = urllib.parse.urlsplit(url)

        if parsed.netloc == "metadata.google.internal":
            if self.token_error is not None:
                raise self.token_error
            return _FakeResponse(json.dumps({"access_token": "fake-gcp-token"}).encode("utf-8"), status=200)

        if parsed.netloc == "storage.googleapis.com":
            parts = [p for p in parsed.path.split("/") if p]
            if method == "POST" and parsed.path.startswith("/upload/storage/v1/b/"):
                bucket = urllib.parse.unquote(parts[4])
                qs = urllib.parse.parse_qs(parsed.query)
                obj_name = urllib.parse.unquote((qs.get("name") or [""])[0])
                raw_if_gen = (qs.get("ifGenerationMatch") or [None])[0]
                if_gen = int(raw_if_gen) if raw_if_gen is not None else None
                body = bytes(getattr(req, "data", b"") or b"")
                self.write_calls.append({"bucket": bucket, "object": obj_name, "ifGenerationMatch": if_gen})
                with self.lock:
                    if self.inject_412_once_for == obj_name:
                        self.inject_412_once_for = None
                        cur = self.objects.get((bucket, obj_name))
                        if cur is not None:
                            bumped = self.next_gen
                            self.next_gen += 1
                            self.objects[(bucket, obj_name)] = (cur[0], bumped)
                        raise urllib.error.HTTPError(url, 412, "Precondition Failed", {}, io.BytesIO(b"412"))
                    cur = self.objects.get((bucket, obj_name))
                    cur_gen = cur[1] if cur is not None else 0
                    if if_gen is not None and if_gen != cur_gen:
                        raise urllib.error.HTTPError(url, 412, "Precondition Failed", {}, io.BytesIO(b"412"))
                    new_gen = self.next_gen
                    self.next_gen += 1
                    self.objects[(bucket, obj_name)] = (body, new_gen)
                return _FakeResponse(
                    json.dumps({"name": obj_name, "bucket": bucket, "generation": str(new_gen)}).encode("utf-8"),
                    status=200,
                )

            if method == "GET" and parsed.path.startswith("/storage/v1/b/"):
                bucket = urllib.parse.unquote(parts[3])
                obj_name = urllib.parse.unquote(parts[5])
                self.read_calls.append((bucket, obj_name))
                if self.read_error is not None:
                    raise self.read_error
                with self.lock:
                    entry = self.objects.get((bucket, obj_name))
                if entry is None:
                    raise urllib.error.HTTPError(url, 404, "Not Found", {}, io.BytesIO(b"Not Found"))
                raw, gen = entry
                return _FakeResponse(raw, status=200, headers={"X-Goog-Generation": str(gen)})

        raise AssertionError(f"Unexpected urlopen call: {method} {url}")

    @contextmanager
    def active(self):
        with mock.patch("urllib.request.urlopen", side_effect=self.urlopen), mock.patch.dict(
            os.environ, {"GCP_ACCESS_TOKEN": "", "GCS_UPLOAD_DRY_RUN": ""}, clear=False
        ):
            yield


class TestW1Checkpoints(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.srv = _load_server()

    def test_read_json_404_vs_errors(self) -> None:
        gcs = _FakeGCSBackend()
        with gcs.active():
            self.assertIsNone(self.srv._read_json_from_gcs("bkt", "does/not/exist.json"))

            gcs.read_error = urllib.error.HTTPError("https://storage.googleapis.com/x", 502, "Bad Gateway", {}, io.BytesIO(b""))
            with self.assertRaises(self.srv.GCSReadError):
                self.srv._read_json_from_gcs("bkt", "obj.json")

            gcs.read_error = urllib.error.URLError("dns failure")
            with self.assertRaises(self.srv.GCSReadError):
                self.srv._read_json_from_gcs("bkt", "obj.json")

            gcs.read_error = None
            gcs.token_error = RuntimeError("metadata down")
            with self.assertRaises(self.srv.GCSReadError):
                self.srv._read_json_from_gcs("bkt", "obj.json")

            gcs.token_error = None
            with gcs.lock:
                gcs.objects[("bkt", "corrupt.json")] = (b"{bad-json", 1)
            with self.assertRaises(self.srv.GCSReadError):
                self.srv._read_json_from_gcs("bkt", "corrupt.json")

    def test_run_wave_503_on_read_error_and_dry_run_never_saved(self) -> None:
        gcs = _FakeGCSBackend()
        prior = {"content_type": "technical_deep_dive", "keyword": "grpc mesh", "location": "Global", "fields": {"L1-000": {"ok": True}}}
        gcs.seed_json("ckpt-bkt", "waves/w1.json", prior)
        gcs.read_error = urllib.error.HTTPError("https://storage.googleapis.com/x", 503, "Unavailable", {}, io.BytesIO(b""))

        with gcs.active():
            code, resp = self.srv.dispatch_request(
                "POST",
                "/v2/jobs/run-wave",
                {
                    "stage_level": 2,
                    "content_type": "technical_deep_dive",
                    "keyword": "grpc mesh",
                    "checkpoint_uri": "gs://ckpt-bkt/waves/w1.json",
                    "dry_run": True,
                },
            )
        self.assertEqual(code, 503)
        self.assertEqual(resp.get("error"), "GCS_CHECKPOINT_READ_FAILED")
        self.assertEqual(gcs.write_calls, [])
        self.assertEqual(gcs.read_stored_json("ckpt-bkt", "waves/w1.json"), prior)

        # dry_run upload must report checkpoint_saved=False
        with gcs.active(), mock.patch.dict(os.environ, {"GCS_UPLOAD_DRY_RUN": "1"}, clear=False):
            gcs.read_error = None
            c_dry, r_dry = self.srv.dispatch_request(
                "POST",
                "/v2/jobs/run-wave",
                {
                    "stage_level": 1,
                    "content_type": "technical_deep_dive",
                    "keyword": "grpc mesh",
                    "checkpoint_uri": "gs://ckpt-bkt/waves/w2.json",
                    "dry_run": True,
                },
            )
        self.assertEqual(c_dry, 200)
        self.assertFalse(r_dry["checkpoint_saved"])
        self.assertEqual(r_dry.get("checkpoint_write_status"), "dry_run")

    def test_run_wave_generation_precondition_and_412_conflict(self) -> None:
        gcs = _FakeGCSBackend()
        with gcs.active():
            c1, r1 = self.srv.dispatch_request(
                "POST",
                "/v2/jobs/run-wave",
                {
                    "stage_level": 1,
                    "content_type": "technical_deep_dive",
                    "keyword": "service mesh",
                    "checkpoint_uri": "gs://ckpt-bkt/waves/cas.json",
                    "dry_run": True,
                },
            )
            self.assertEqual(c1, 200)
            self.assertTrue(r1["checkpoint_saved"])
            self.assertEqual(gcs.write_calls[-1]["ifGenerationMatch"], 0)

            gcs.inject_412_once_for = "waves/cas.json"
            c2, r2 = self.srv.dispatch_request(
                "POST",
                "/v2/jobs/run-wave",
                {
                    "stage_level": 2,
                    "content_type": "technical_deep_dive",
                    "keyword": "service mesh",
                    "checkpoint_uri": "gs://ckpt-bkt/waves/cas.json",
                    "dry_run": True,
                },
            )
            self.assertEqual(c2, 409)
            self.assertEqual(r2.get("error"), "GCS_CHECKPOINT_CONFLICT")
            self.assertFalse(r2.get("checkpoint_saved"))


class TestW3W4LedgerLockingAndBinding(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.srv = _load_server()
        cls.assemble = cls.srv.ASSEMBLE_MOD
        cls.html = (
            "<!doctype html><html><head><title>API Security Mesh</title>"
            '<meta name="description" content="Enterprise API security mesh architecture guide.">'
            '<link rel="canonical" href="https://proof.api-mesh.example/api-mesh">'
            '<meta property="og:title" content="API Security Mesh">'
            '<meta property="og:description" content="Enterprise API security mesh architecture guide.">'
            '<meta name="twitter:card" content="summary_large_image">'
            '<script type="application/ld+json">{"@context":"https://schema.org","@graph":[{"@type":"WebPage","@id":"https://proof.api-mesh.example/api-mesh"}]}</script>'
            "</head><body><h1>API Security Mesh</h1><h2>Design</h2><p>"
            + ("zero trust api security mesh gateway " * 20)
            + "</p></body></html>"
        )
        cls.md = (
            "# API Security Mesh\n\n"
            "Zero trust API security mesh validates every service identity with short-lived certificates.\n\n"
            "## Design\n\n- mTLS enforcement\n- Policy verification\n"
        )

    def setUp(self) -> None:
        store = getattr(self.srv, "_HUMAN_REVIEW_APPROVALS", None)
        if isinstance(store, list):
            store.clear()

    def test_ledger_503_on_hydration_failure_and_412_retry_and_lock(self) -> None:
        gcs = _FakeGCSBackend()
        seeded = [{"approval_id": "hr-seed-1", "target_ref": "doc-0", "human_review": {"approved_by": "alice", "approved_at": "2026-12-28T10:00:00Z"}}]
        gcs.seed_json("ledger-bkt", "v3-state/human_review_approvals.json", seeded)
        gcs.read_error = urllib.error.HTTPError("https://storage.googleapis.com/x", 500, "Server Error", {}, io.BytesIO(b""))

        with gcs.active():
            c_fail, r_fail = self.srv.dispatch_request(
                "POST",
                "/v2/human-review/approve",
                {"approved_by": "bob", "target_ref": "doc-1", "gcs_bucket": "ledger-bkt"},
            )
        self.assertEqual(c_fail, 503)
        self.assertEqual(r_fail.get("error"), "GCS_LEDGER_HYDRATION_FAILED")
        self.assertEqual(gcs.write_calls, [])
        self.assertEqual(gcs.read_stored_json("ledger-bkt", "v3-state/human_review_approvals.json"), seeded)

        # Clear read_error and test 412 retry + concurrency
        gcs.read_error = None
        gcs.inject_412_once_for = "v3-state/human_review_approvals.json"
        with gcs.active():
            c_ok, r_ok = self.srv.dispatch_request(
                "POST",
                "/v2/human-review/approve",
                {"approved_by": "bob", "target_ref": "doc-1", "gcs_bucket": "ledger-bkt"},
                headers={"X-Goog-Authenticated-User-Email": "accounts.google.com:bob@example.com"},
            )
        self.assertEqual(c_ok, 200, r_ok)
        self.assertEqual(r_ok["gcs_sync"]["attempts"], 2)
        self.assertEqual(r_ok["caller_principal"], "bob@example.com")
        stored = gcs.read_stored_json("ledger-bkt", "v3-state/human_review_approvals.json")
        self.assertEqual(len(stored), 2)

        # Concurrent writes within instance must preserve all approvals
        results: list[int] = []
        rlock = threading.Lock()

        def _post(i: int) -> None:
            c, _ = self.srv.dispatch_request(
                "POST",
                "/v2/human-review/approve",
                {"approved_by": f"user-{i}", "target_ref": f"ref-{i}", "gcs_bucket": "ledger-bkt"},
                headers={"X-Forwarded-User": f"user-{i}@example.com"},
            )
            with rlock:
                results.append(c)

        with gcs.active():
            threads = [threading.Thread(target=_post, args=(i,)) for i in range(5)]
            for t in threads:
                t.start()
            for t in threads:
                t.join(timeout=10)
        self.assertEqual(results, [200] * 5)
        self.assertEqual(len(gcs.read_stored_json("ledger-bkt", "v3-state/human_review_approvals.json")), 7)

    def test_w4_approval_binding_and_rejects_forged_client_only_approved_by(self) -> None:
        gcs = _FakeGCSBackend()
        digest = self.assemble.compute_content_sha256(self.html, self.md)

        with gcs.active():
            c_app, r_app = self.srv.dispatch_request(
                "POST",
                "/v2/human-review/approve",
                {
                    "approved_by": "editor",
                    "target_ref": "api-mesh-page",
                    "content_sha256": digest,
                    "gcs_bucket": "gate-bkt",
                },
                headers={"X-Goog-Authenticated-User-Email": "accounts.google.com:editor@example.com"},
            )
            self.assertEqual(c_app, 200, r_app)
            self.assertEqual(r_app["caller_principal"], "editor@example.com")
            self.assertEqual(r_app["content_sha256"], digest)
            approval_id = r_app["approval_id"]

            # Forged client-only approved_by without approval_id must be rejected when ledger verification enabled
            c_forged, r_forged = self.srv.dispatch_request(
                "POST",
                "/v2/pre-publish-gate",
                {
                    "html_text": self.html,
                    "markdown_text": self.md,
                    "primary_keyword": "api security mesh",
                    "gcs_bucket": "gate-bkt",
                    "require_ledger_approval": True,
                    "human_review": {"approved_by": "forged-admin", "approved_at": "2026-12-28T00:00:00Z"},
                },
            )
            self.assertEqual(c_forged, 200)
            self.assertFalse(r_forged["gate"]["ready_to_publish"])
            self.assertEqual(r_forged["gate"]["publish_status"], "AWAITING_HUMAN_REVIEW")

            # Valid approval_id + matching target_ref + matching content passes
            c_pass, r_pass = self.srv.dispatch_request(
                "POST",
                "/v2/pre-publish-gate",
                {
                    "html_text": self.html,
                    "markdown_text": self.md,
                    "primary_keyword": "api security mesh",
                    "gcs_bucket": "gate-bkt",
                    "approval_id": approval_id,
                    "target_ref": "api-mesh-page",
                    "content_sha256": digest,
                },
            )
            self.assertEqual(c_pass, 200)
            self.assertTrue(r_pass["gate"]["ready_to_publish"], r_pass["gate"]["blockers"])
            self.assertEqual(r_pass["gate"]["human_review"]["principal"], "editor@example.com")

            # Wrong target_ref rejected
            c_bad_ref, r_bad_ref = self.srv.dispatch_request(
                "POST",
                "/v2/pre-publish-gate",
                {
                    "html_text": self.html,
                    "markdown_text": self.md,
                    "primary_keyword": "api security mesh",
                    "gcs_bucket": "gate-bkt",
                    "approval_id": approval_id,
                    "target_ref": "wrong-ref",
                },
            )
            self.assertEqual(c_bad_ref, 200)
            self.assertFalse(r_bad_ref["gate"]["ready_to_publish"])


class TestW5W12W13ServerControls(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.srv = _load_server()

    def test_w5_probes_opt_in_only_with_run_live_probes_true(self) -> None:
        probe_mock = mock.MagicMock(return_value={"status": "ok", "healthy_count": 2})
        with mock.patch.object(self.srv.STAGE_RUNNER, "run_provider_selfcheck", probe_mock):
            c_get, r_get = self.srv.dispatch_request("GET", "/v2/provider-circuit-status")
            self.assertEqual(c_get, 200)
            self.assertTrue(r_get.get("read_only"))
            probe_mock.assert_not_called()

            c_get_p, _ = self.srv.dispatch_request("GET", "/v2/provider-circuit-status?probe=1")
            self.assertEqual(c_get_p, 405)
            probe_mock.assert_not_called()

            c_post_no, r_post_no = self.srv.dispatch_request("POST", "/v2/provider-circuit-status", {})
            self.assertEqual(c_post_no, 400)
            self.assertEqual(r_post_no.get("status"), "error")
            probe_mock.assert_not_called()

            c_opt_no, r_opt_no = self.srv.dispatch_request(
                "POST", "/v2/optimize-routing", {"dry_run": False, "persist": False}
            )
            self.assertEqual(c_opt_no, 200)
            self.assertIsNone(r_opt_no.get("provider_selfcheck"))
            probe_mock.assert_not_called()

            c_post_yes, r_post_yes = self.srv.dispatch_request(
                "POST", "/v2/provider-circuit-status", {"run_live_probes": True}
            )
            self.assertEqual(c_post_yes, 200)
            self.assertEqual(r_post_yes.get("selfcheck"), {"status": "ok", "healthy_count": 2})
            self.assertEqual(probe_mock.call_count, 1)

            c_opt_yes, r_opt_yes = self.srv.dispatch_request(
                "POST", "/v2/optimize-routing", {"dry_run": True, "persist": False, "run_live_probes": True}
            )
            self.assertEqual(c_opt_yes, 200)
            self.assertEqual(r_opt_yes.get("provider_selfcheck"), {"status": "ok", "healthy_count": 2})
            self.assertEqual(probe_mock.call_count, 2)

    def test_w12_default_analysis_date_uses_today(self) -> None:
        today = date.today().isoformat()
        _, r_stage = self.srv.dispatch_request(
            "POST", "/v2/run-stage", {"stage_level": 1, "content_type": "technical_deep_dive", "keyword": "k8s", "dry_run": True}
        )
        self.assertEqual(r_stage["state"]["analysis_date"], today)

        _, r_wave = self.srv.dispatch_request(
            "POST", "/v2/jobs/run-wave", {"stage_level": 1, "content_type": "technical_deep_dive", "keyword": "k8s", "dry_run": True}
        )
        self.assertEqual(r_wave["row_context"]["analysis_date"], today)

    def test_w13_body_size_cap_returns_413_before_reading(self) -> None:
        handler = self.srv.WaterfallV2Handler.__new__(self.srv.WaterfallV2Handler)
        handler.path = "/v2/run-stage"
        handler.headers = {"Content-Length": str(self.srv.MAX_REQUEST_BODY_BYTES + 1)}
        handler.rfile = mock.MagicMock()
        responses: list[tuple[int, dict[str, Any]]] = []
        handler._send = lambda code, data: responses.append((code, data))

        handler.do_POST()
        self.assertEqual(len(responses), 1)
        self.assertEqual(responses[0][0], 413)
        self.assertIn("Payload Too Large", responses[0][1]["error"])
        handler.rfile.read.assert_not_called()


if __name__ == "__main__":
    unittest.main()
