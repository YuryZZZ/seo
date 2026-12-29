"""Regression tests for Waterfall Content OS security & durability fixes (W1, W3, W4, W5, W7, W12, W13)."""

from __future__ import annotations

import importlib.util
import io
import json
import os
import sys
import threading
import urllib.error
import urllib.parse
import zipfile
from contextlib import contextmanager
from datetime import date
from pathlib import Path
from typing import Any
from unittest import mock
import unittest

APP_ROOT = Path(__file__).resolve().parents[1]
SCRIPTS_DIR = APP_ROOT / "scripts"


def _load_script(filename: str) -> Any:
    if str(SCRIPTS_DIR) not in sys.path:
        sys.path.insert(0, str(SCRIPTS_DIR))
    path = SCRIPTS_DIR / filename
    spec = importlib.util.spec_from_file_location(f"wf_sec_test_{path.stem}", str(path))
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class _FakeHttpResponse:
    def __init__(self, body: bytes, status: int = 200, headers: dict[str, str] | None = None) -> None:
        self._body = body
        self.status = status
        self.headers = headers or {}

    def read(self) -> bytes:
        return self._body

    def __enter__(self) -> "_FakeHttpResponse":
        return self

    def __exit__(self, *args: Any) -> bool:
        return False


class FakeGCSHub:
    """In-memory transactional fake GCS JSON API + GCP metadata server for urllib.request.urlopen."""

    def __init__(self) -> None:
        self.lock = threading.Lock()
        self.objects: dict[tuple[str, str], tuple[bytes, int]] = {}
        self.next_generation = 1
        self.read_error: Exception | None = None
        self.write_error: Exception | None = None
        self.token_error: Exception | None = None
        self.inject_412_once_for: str | None = None
        self.captured_identity_audiences: list[str] = []
        self.read_calls: list[tuple[str, str]] = []
        self.write_calls: list[dict[str, Any]] = []

    def put_json(self, bucket: str, obj_name: str, data: Any) -> int:
        raw = json.dumps(data, ensure_ascii=False, indent=2).encode("utf-8")
        with self.lock:
            gen = self.next_generation
            self.next_generation += 1
            self.objects[(bucket, obj_name)] = (raw, gen)
            return gen

    def get_json(self, bucket: str, obj_name: str) -> Any | None:
        with self.lock:
            entry = self.objects.get((bucket, obj_name))
            if entry is None:
                return None
            return json.loads(entry[0].decode("utf-8"))

    def urlopen(self, req: Any, timeout: float | None = None) -> _FakeHttpResponse:
        url = str(getattr(req, "full_url", req))
        method = str(getattr(req, "get_method", lambda: "GET")()).upper()
        parsed = urllib.parse.urlsplit(url)

        if parsed.netloc == "metadata.google.internal":
            if parsed.path.endswith("/identity"):
                qs = urllib.parse.parse_qs(parsed.query)
                self.captured_identity_audiences.append((qs.get("audience") or [""])[0])
                return _FakeHttpResponse(b"fake-id-token", status=200)
            if self.token_error is not None:
                raise self.token_error
            return _FakeHttpResponse(json.dumps({"access_token": "fake-access-token"}).encode("utf-8"), status=200)

        if parsed.netloc == "storage.googleapis.com":
            parts = [p for p in parsed.path.split("/") if p]
            # Upload: /upload/storage/v1/b/{bucket}/o?uploadType=media&name={obj}[&ifGenerationMatch=...]
            if method == "POST" and parsed.path.startswith("/upload/storage/v1/b/"):
                bucket = urllib.parse.unquote(parts[4])
                qs = urllib.parse.parse_qs(parsed.query)
                obj_name = urllib.parse.unquote((qs.get("name") or [""])[0])
                if_gen_raw = (qs.get("ifGenerationMatch") or [None])[0]
                if_gen = int(if_gen_raw) if if_gen_raw is not None else None
                body = bytes(getattr(req, "data", b"") or b"")
                self.write_calls.append(
                    {"bucket": bucket, "object": obj_name, "ifGenerationMatch": if_gen, "bytes": len(body)}
                )
                if self.write_error is not None:
                    raise self.write_error
                with self.lock:
                    if self.inject_412_once_for == obj_name:
                        self.inject_412_once_for = None
                        # Simulate a concurrent writer bumping generation before our write lands
                        cur = self.objects.get((bucket, obj_name))
                        if cur is not None:
                            new_g = self.next_generation
                            self.next_generation += 1
                            self.objects[(bucket, obj_name)] = (cur[0], new_g)
                        raise urllib.error.HTTPError(url, 412, "Precondition Failed", {}, io.BytesIO(b"412"))
                    cur = self.objects.get((bucket, obj_name))
                    cur_gen = cur[1] if cur is not None else 0
                    if if_gen is not None and if_gen != cur_gen:
                        raise urllib.error.HTTPError(url, 412, "Precondition Failed", {}, io.BytesIO(b"412"))
                    new_gen = self.next_generation
                    self.next_generation += 1
                    self.objects[(bucket, obj_name)] = (body, new_gen)
                return _FakeHttpResponse(
                    json.dumps({"name": obj_name, "bucket": bucket, "generation": str(new_gen)}).encode("utf-8"),
                    status=200,
                )

            # Download: /storage/v1/b/{bucket}/o/{obj}?alt=media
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
                return _FakeHttpResponse(raw, status=200, headers={"X-Goog-Generation": str(gen)})

        raise AssertionError(f"Unexpected HTTP call in FakeGCSHub: {method} {url}")

    @contextmanager
    def patch(self):
        with mock.patch("urllib.request.urlopen", side_effect=self.urlopen), mock.patch.dict(
            os.environ, {"GCP_ACCESS_TOKEN": "", "GCS_UPLOAD_DRY_RUN": ""}, clear=False
        ):
            yield


class TestW1FailClosedGCSCheckpoints(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.srv = _load_script("waterfall_v2_cloudrun_server.py")
        cls.assemble = cls.srv.ASSEMBLE_MOD

    def test_read_json_from_gcs_distinguishes_404_from_errors(self) -> None:
        hub = FakeGCSHub()
        with hub.patch():
            # 404 -> None cleanly
            self.assertIsNone(self.srv._read_json_from_gcs("test-bucket", "missing/checkpoint.json"))

            # HTTP 500 -> GCSReadError
            hub.read_error = urllib.error.HTTPError("https://storage.googleapis.com/x", 500, "Internal Error", {}, io.BytesIO(b""))
            with self.assertRaises(self.srv.GCSReadError):
                self.srv._read_json_from_gcs("test-bucket", "any.json")

            # Network error -> GCSReadError
            hub.read_error = urllib.error.URLError("connection reset")
            with self.assertRaises(self.srv.GCSReadError):
                self.srv._read_json_from_gcs("test-bucket", "any.json")

            # Auth/token failure -> GCSReadError
            hub.read_error = None
            hub.token_error = OSError("metadata unreachable")
            with self.assertRaises(self.srv.GCSReadError):
                self.srv._read_json_from_gcs("test-bucket", "any.json")

            # Corrupt JSON -> GCSReadError
            hub.token_error = None
            with hub.lock:
                hub.objects[("test-bucket", "bad.json")] = (b"{not-valid-json", 1)
            with self.assertRaises(self.srv.GCSReadError):
                self.srv._read_json_from_gcs("test-bucket", "bad.json")

    def test_run_wave_fails_closed_503_on_gcs_read_error_without_erasing_prior_waves(self) -> None:
        hub = FakeGCSHub()
        prior_state = {
            "content_type": "technical_deep_dive",
            "keyword": "envoy wasm",
            "location": "Global",
            "fields": {"L1-000": {"keyword": "envoy wasm"}, "L1-905": {"adapted_system_directive": "keep me"}},
        }
        hub.put_json("ckpt-bucket", "v3-jobs/job1-checkpoint.json", prior_state)
        hub.read_error = urllib.error.HTTPError("https://storage.googleapis.com/x", 503, "Service Unavailable", {}, io.BytesIO(b""))

        with hub.patch():
            code, resp = self.srv.dispatch_request(
                "POST",
                "/v2/jobs/run-wave",
                {
                    "stage_level": 2,
                    "content_type": "technical_deep_dive",
                    "keyword": "envoy wasm",
                    "checkpoint_uri": "gs://ckpt-bucket/v3-jobs/job1-checkpoint.json",
                    "dry_run": True,
                },
            )
        self.assertEqual(code, 503)
        self.assertEqual(resp.get("error"), "GCS_CHECKPOINT_READ_FAILED")
        self.assertEqual(hub.write_calls, [])
        self.assertEqual(hub.get_json("ckpt-bucket", "v3-jobs/job1-checkpoint.json"), prior_state)

    def test_run_wave_conditional_write_and_dry_run_never_reports_checkpoint_saved_true(self) -> None:
        hub = FakeGCSHub()
        with hub.patch():
            # Wave 1: 404 -> create with ifGenerationMatch=0
            c1, r1 = self.srv.dispatch_request(
                "POST",
                "/v2/jobs/run-wave",
                {
                    "stage_level": 1,
                    "content_type": "technical_deep_dive",
                    "keyword": "zero trust mesh",
                    "checkpoint_uri": "gs://ckpt-bucket/v3-jobs/job2-checkpoint.json",
                    "dry_run": True,
                },
            )
            self.assertEqual(c1, 200, r1)
            self.assertTrue(r1["checkpoint_saved"])
            self.assertEqual(hub.write_calls[-1]["ifGenerationMatch"], 0)

            # Wave 2: reads gen=1, writes with ifGenerationMatch=1
            c2, r2 = self.srv.dispatch_request(
                "POST",
                "/v2/jobs/run-wave",
                {
                    "stage_level": 2,
                    "content_type": "technical_deep_dive",
                    "keyword": "zero trust mesh",
                    "checkpoint_uri": "gs://ckpt-bucket/v3-jobs/job2-checkpoint.json",
                    "dry_run": True,
                },
            )
            self.assertEqual(c2, 200, r2)
            self.assertTrue(r2["checkpoint_saved"])
            self.assertEqual(hub.write_calls[-1]["ifGenerationMatch"], 1)
            self.assertEqual(r2["completed_columns"], 15)

        # Dry-run GCS upload must NEVER set checkpoint_saved=True
        with hub.patch(), mock.patch.dict(os.environ, {"GCS_UPLOAD_DRY_RUN": "1"}, clear=False):
            c3, r3 = self.srv.dispatch_request(
                "POST",
                "/v2/jobs/run-wave",
                {
                    "stage_level": 1,
                    "content_type": "technical_deep_dive",
                    "keyword": "zero trust mesh",
                    "checkpoint_uri": "gs://ckpt-bucket/v3-jobs/job3-checkpoint.json",
                    "dry_run": True,
                },
            )
            self.assertEqual(c3, 200, r3)
            self.assertFalse(r3["checkpoint_saved"])
            self.assertEqual(r3.get("checkpoint_write_status"), "dry_run")

    def test_run_wave_returns_409_on_gcs_412_conflict(self) -> None:
        hub = FakeGCSHub()
        hub.put_json(
            "ckpt-bucket",
            "v3-jobs/job4-checkpoint.json",
            {"content_type": "technical_deep_dive", "keyword": "envoy", "location": "Global", "fields": {}},
        )
        hub.inject_412_once_for = "v3-jobs/job4-checkpoint.json"
        with hub.patch():
            code, resp = self.srv.dispatch_request(
                "POST",
                "/v2/jobs/run-wave",
                {
                    "stage_level": 1,
                    "content_type": "technical_deep_dive",
                    "keyword": "envoy",
                    "checkpoint_uri": "gs://ckpt-bucket/v3-jobs/job4-checkpoint.json",
                    "dry_run": True,
                },
            )
        self.assertEqual(code, 409)
        self.assertEqual(resp.get("error"), "GCS_CHECKPOINT_CONFLICT")
        self.assertFalse(resp.get("checkpoint_saved"))


class TestW3FailClosedHumanReviewLedger(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.srv = _load_script("waterfall_v2_cloudrun_server.py")

    def setUp(self) -> None:
        store = getattr(self.srv, "_HUMAN_REVIEW_APPROVALS", None)
        if isinstance(store, list):
            store.clear()

    def test_approve_fails_closed_503_on_hydration_error_and_never_overwrites_ledger(self) -> None:
        hub = FakeGCSHub()
        existing = [{"approval_id": "hr-existing-1", "target_ref": "page-1", "human_review": {"approved_by": "alice", "approved_at": "2026-12-28T10:00:00Z"}}]
        hub.put_json("ledger-bucket", "v3-state/human_review_approvals.json", existing)
        hub.read_error = urllib.error.HTTPError("https://storage.googleapis.com/x", 500, "Internal Error", {}, io.BytesIO(b""))

        with hub.patch():
            code, resp = self.srv.dispatch_request(
                "POST",
                "/v2/approve-human-review",
                {"approved_by": "bob", "target_ref": "page-2", "gcs_bucket": "ledger-bucket"},
            )
        self.assertEqual(code, 503)
        self.assertEqual(resp.get("error"), "GCS_LEDGER_HYDRATION_FAILED")
        self.assertEqual(hub.write_calls, [])
        self.assertEqual(hub.get_json("ledger-bucket", "v3-state/human_review_approvals.json"), existing)

    def test_approve_creates_new_ledger_on_404_and_retries_on_412(self) -> None:
        hub = FakeGCSHub()
        with hub.patch():
            # First approval on 404 -> creates with ifGenerationMatch=0
            c1, r1 = self.srv.dispatch_request(
                "POST",
                "/v2/approve-human-review",
                {"approved_by": "alice", "principal": "alice@example.com", "target_ref": "page-1", "gcs_bucket": "ledger-bucket"},
            )
            self.assertEqual(c1, 200, r1)
            self.assertEqual(r1["gcs_sync"]["hydration_source"], "gcs_404_new_ledger")
            self.assertEqual(hub.write_calls[-1]["ifGenerationMatch"], 0)

            # Simulate cold start + 412 race once -> retries and preserves both approvals
            self.srv._HUMAN_REVIEW_APPROVALS.clear()
            hub.inject_412_once_for = "v3-state/human_review_approvals.json"
            c2, r2 = self.srv.dispatch_request(
                "POST",
                "/v2/approve-human-review",
                {"approved_by": "bob", "principal": "bob@example.com", "target_ref": "page-2", "gcs_bucket": "ledger-bucket"},
            )
            self.assertEqual(c2, 200, r2)
            self.assertEqual(r2["gcs_sync"]["attempts"], 2)
            ledger = hub.get_json("ledger-bucket", "v3-state/human_review_approvals.json")
            self.assertEqual(len(ledger), 2)
            self.assertEqual({rec["approval_id"] for rec in ledger}, {r1["approval_id"], r2["approval_id"]})

    def test_concurrent_approvals_preserve_all_records(self) -> None:
        hub = FakeGCSHub()
        results: list[tuple[int, dict[str, Any]]] = []
        res_lock = threading.Lock()

        def _worker(idx: int) -> None:
            c, r = self.srv.dispatch_request(
                "POST",
                "/v2/approve-human-review",
                {"approved_by": f"reviewer-{idx}", "target_ref": f"doc-{idx}", "gcs_bucket": "ledger-bucket"},
            )
            with res_lock:
                results.append((c, r))

        with hub.patch():
            threads = [threading.Thread(target=_worker, args=(i,)) for i in range(6)]
            for t in threads:
                t.start()
            for t in threads:
                t.join(timeout=10)

        self.assertEqual(len(results), 6)
        self.assertTrue(all(c == 200 for c, _ in results), results)
        ledger = hub.get_json("ledger-bucket", "v3-state/human_review_approvals.json")
        self.assertEqual(len(ledger), 6)


class TestW4RealHumanReviewGate(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.srv = _load_script("waterfall_v2_cloudrun_server.py")
        cls.assemble = cls.srv.ASSEMBLE_MOD
        cls.sample_html = (
            "<!doctype html><html><head><title>Zero Trust Guide</title>"
            '<meta name="description" content="Enterprise zero trust mesh guide.">'
            '<link rel="canonical" href="https://proof.zero-trust.example/zero-trust">'
            '<meta property="og:title" content="Zero Trust">'
            '<meta property="og:description" content="Enterprise zero trust mesh guide.">'
            '<meta name="twitter:card" content="summary_large_image">'
            '<script type="application/ld+json">{"@context":"https://schema.org","@graph":[{"@type":"WebPage","@id":"https://proof.zero-trust.example/zero-trust"}]}</script>'
            "</head><body><h1>Zero Trust Guide</h1><h2>Architecture</h2><p>"
            + ("zero trust service mesh controls " * 20)
            + "</p></body></html>"
        )
        cls.sample_md = (
            "# Zero Trust Guide\n\n"
            "Zero trust service mesh enforces mutual TLS across microservices. "
            "Teams rotate workload certificates every 24 hours automatically.\n\n"
            "## Controls\n\n- mTLS identity\n- Policy enforcement\n"
        )

    def test_gate_rejects_client_asserted_bypass_and_forged_id(self) -> None:
        # Direct call without ledger-backed approval_id
        direct = self.assemble.run_pre_publish_gate(
            self.sample_html,
            self.sample_md,
            primary_keyword="zero trust",
            human_review={"approved_by": "spoofed", "approved_at": "2026-12-28T00:00:00Z"},
        )
        self.assertFalse(direct["ready_to_publish"])
        self.assertEqual(direct["publish_status"], "AWAITING_HUMAN_REVIEW")
        self.assertFalse(direct["human_review"]["approved"])

        hub = FakeGCSHub()
        with hub.patch():
            # Server endpoint rejects client-asserted approved_by/approved_at
            c1, r1 = self.srv.dispatch_request(
                "POST",
                "/v2/pre-publish-gate",
                {
                    "html_text": self.sample_html,
                    "markdown_text": self.sample_md,
                    "primary_keyword": "zero trust",
                    "gcs_bucket": "gate-bucket",
                    "human_review": {"approved_by": "attacker", "approved_at": "2026-12-28T00:00:00Z"},
                },
            )
            self.assertEqual(c1, 200)
            self.assertFalse(r1["gate"]["ready_to_publish"])

            # Server endpoint rejects forged approval_id
            c2, r2 = self.srv.dispatch_request(
                "POST",
                "/v2/pre-publish-gate",
                {
                    "html_text": self.sample_html,
                    "markdown_text": self.sample_md,
                    "primary_keyword": "zero trust",
                    "gcs_bucket": "gate-bucket",
                    "approval_id": "hr-forged999999",
                },
            )
            self.assertEqual(c2, 200)
            self.assertFalse(r2["gate"]["ready_to_publish"])

    def test_gate_verifies_ledger_target_ref_and_content_sha256(self) -> None:
        hub = FakeGCSHub()
        content_hash = self.assemble.compute_content_sha256(self.sample_html, self.sample_md)

        with hub.patch():
            c_app, r_app = self.srv.dispatch_request(
                "POST",
                "/v2/approve-human-review",
                {
                    "approved_by": "yury",
                    "principal": "yury@example.com",
                    "target_ref": "zero-trust-page",
                    "content_sha256": content_hash,
                    "gcs_bucket": "gate-bucket",
                },
            )
            self.assertEqual(c_app, 200, r_app)
            approval_id = r_app["approval_id"]
            self.assertEqual(r_app["principal"], "yury@example.com")
            self.assertEqual(r_app["content_sha256"], content_hash)

            # Matching approval_id + target_ref + content -> APPROVED_FOR_PUBLISH
            c_ok, r_ok = self.srv.dispatch_request(
                "POST",
                "/v2/pre-publish-gate",
                {
                    "html_text": self.sample_html,
                    "markdown_text": self.sample_md,
                    "primary_keyword": "zero trust",
                    "gcs_bucket": "gate-bucket",
                    "approval_id": approval_id,
                    "target_ref": "zero-trust-page",
                    "content_sha256": content_hash,
                },
            )
            self.assertEqual(c_ok, 200)
            self.assertTrue(r_ok["gate"]["ready_to_publish"], r_ok["gate"]["blockers"])
            self.assertEqual(r_ok["gate"]["publish_status"], "APPROVED_FOR_PUBLISH")
            self.assertEqual(r_ok["gate"]["human_review"]["approved_by"], "yury")
            self.assertEqual(r_ok["gate"]["human_review"]["principal"], "yury@example.com")

            # Spoofed approved_by alongside valid approval_id must also be rejected
            c_spoof, r_spoof = self.srv.dispatch_request(
                "POST",
                "/v2/pre-publish-gate",
                {
                    "html_text": self.sample_html,
                    "markdown_text": self.sample_md,
                    "primary_keyword": "zero trust",
                    "gcs_bucket": "gate-bucket",
                    "approval_id": approval_id,
                    "target_ref": "zero-trust-page",
                    "content_sha256": content_hash,
                    "human_review": {"approved_by": "imposter"},
                },
            )
            self.assertEqual(c_spoof, 200)
            self.assertFalse(r_spoof["gate"]["ready_to_publish"])

            # Mismatched target_ref -> BLOCKED
            c_bad_ref, r_bad_ref = self.srv.dispatch_request(
                "POST",
                "/v2/pre-publish-gate",
                {
                    "html_text": self.sample_html,
                    "markdown_text": self.sample_md,
                    "primary_keyword": "zero trust",
                    "gcs_bucket": "gate-bucket",
                    "approval_id": approval_id,
                    "target_ref": "other-page",
                },
            )
            self.assertEqual(c_bad_ref, 200)
            self.assertFalse(r_bad_ref["gate"]["ready_to_publish"])

            # Mutated page content -> content_sha256 mismatch -> BLOCKED
            c_bad_hash, r_bad_hash = self.srv.dispatch_request(
                "POST",
                "/v2/pre-publish-gate",
                {
                    "html_text": self.sample_html + "<!-- edited -->",
                    "markdown_text": self.sample_md,
                    "primary_keyword": "zero trust",
                    "gcs_bucket": "gate-bucket",
                    "approval_id": approval_id,
                    "target_ref": "zero-trust-page",
                },
            )
            self.assertEqual(c_bad_hash, 200)
            self.assertFalse(r_bad_hash["gate"]["ready_to_publish"])

            # GCS ledger read error -> fail closed 503
            hub.read_error = urllib.error.URLError("gcs timeout")
            c_err, r_err = self.srv.dispatch_request(
                "POST",
                "/v2/pre-publish-gate",
                {
                    "html_text": self.sample_html,
                    "markdown_text": self.sample_md,
                    "primary_keyword": "zero trust",
                    "gcs_bucket": "gate-bucket",
                    "approval_id": approval_id,
                    "target_ref": "zero-trust-page",
                },
            )
            self.assertEqual(c_err, 503)
            self.assertEqual(r_err.get("error"), "GCS_LEDGER_READ_FAILED")

    def test_gate_rejects_self_approval_and_accepts_content_hash_kwarg(self) -> None:
        hub = FakeGCSHub()
        content_hash = self.assemble.compute_content_sha256(self.sample_html, self.sample_md)

        # Direct self-approval in run_pre_publish_gate -> blocked
        rec = {
            "approval_id": "hr-self-1",
            "target_ref": "page-self",
            "content_sha256": content_hash,
            "submitted_by": "alice",
            "human_review": {"approved_by": "alice", "approved_at": "2026-12-28T00:00:00Z"},
        }
        res_self = self.assemble.run_pre_publish_gate(
            self.sample_html,
            self.sample_md,
            primary_keyword="zero trust",
            human_review={"approval_id": "hr-self-1"},
            approval_ledger=[rec],
            target_ref="page-self",
            content_hash=content_hash,
        )
        self.assertFalse(res_self["ready_to_publish"])
        self.assertTrue(any("self-approval" in b.lower() for b in res_self["blockers"]))

        # /v2/approve-human-review rejects same submitter and approver
        with hub.patch():
            c_self, r_self = self.srv.dispatch_request(
                "POST",
                "/v2/approve-human-review",
                {
                    "approved_by": "alice",
                    "submitted_by": "alice",
                    "target_ref": "page-self",
                    "content_sha256": content_hash,
                    "gcs_bucket": "gate-bucket",
                },
            )
        self.assertEqual(c_self, 403)
        self.assertIn("SELF_APPROVAL_FORBIDDEN", r_self.get("error", ""))


class TestW5W7W12W13ServerAndBatchHardening(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.srv = _load_script("waterfall_v2_cloudrun_server.py")
        cls.orch = _load_script("run_wave_orchestrator_job.py")
        cls.excel = _load_script("excel_batch_runner.py")

    def test_w5_optimize_routing_opt_in_and_circuit_status_readonly_get(self) -> None:
        probe_mock = mock.MagicMock(return_value={"healthy_count": 1, "probed": True})
        with mock.patch.object(self.srv.STAGE_RUNNER, "run_provider_selfcheck", probe_mock):
            # Default POST /v2/optimize-routing (even dry_run=False) must NOT run paid probes
            code, resp = self.srv.dispatch_request(
                "POST",
                "/v2/optimize-routing",
                {"dry_run": False, "persist": False},
            )
            self.assertEqual(code, 200)
            self.assertIsNone(resp.get("provider_selfcheck"))
            probe_mock.assert_not_called()

            # Explicit run_probes=True triggers probe
            code_opt, resp_opt = self.srv.dispatch_request(
                "POST",
                "/v2/optimize-routing",
                {"dry_run": True, "persist": False, "run_probes": True},
            )
            self.assertEqual(code_opt, 200)
            self.assertEqual(resp_opt.get("provider_selfcheck"), {"healthy_count": 1, "probed": True})
            probe_mock.assert_called_once()

            probe_mock.reset_mock()
            # GET /v2/provider-circuit-status?probe=1 must NOT trigger probes
            c_get_probe, r_get_probe = self.srv.dispatch_request("GET", "/v2/provider-circuit-status?probe=1")
            self.assertEqual(c_get_probe, 405)
            probe_mock.assert_not_called()

            # GET /v2/provider-circuit-status is strictly read-only
            c_get, r_get = self.srv.dispatch_request("GET", "/v2/provider-circuit-status")
            self.assertEqual(c_get, 200)
            self.assertTrue(r_get.get("read_only"))
            probe_mock.assert_not_called()

            # POST /v2/provider-circuit-status without confirm_paid_probe=True returns 400
            c_post_no, _ = self.srv.dispatch_request("POST", "/v2/provider-circuit-status", {"probe": True})
            self.assertEqual(c_post_no, 400)
            probe_mock.assert_not_called()

            # POST /v2/provider-circuit-status with confirm_paid_probe=True triggers probe
            c_post, r_post = self.srv.dispatch_request(
                "POST", "/v2/provider-circuit-status", {"confirm_paid_probe": True}
            )
            self.assertEqual(c_post, 200)
            self.assertEqual(r_post.get("selfcheck"), {"healthy_count": 1, "probed": True})
            probe_mock.assert_called_once()

    def test_w7_audience_from_base_url_and_no_defer_media_cli_flag(self) -> None:
        hub = FakeGCSHub()
        self.orch._TOKEN_CACHE.clear()
        with hub.patch(), mock.patch.dict(
            os.environ,
            {
                "K_SERVICE": "1",
                "WATERFALL_AUTH_TOKEN": "",
                "SEO_WATERFALL_V2_URL": "https://wrong-env-host.run.app/",
            },
            clear=False,
        ):
            tok = self.orch._identity_token(base_url="https://target-service.run.app/custom/path/")
        self.assertEqual(tok, "fake-id-token")
        self.assertEqual(hub.captured_identity_audiences, ["https://target-service.run.app"])

        # --no-defer-media disables deferral
        captured: dict[str, Any] = {}

        def _fake_run_wave_job(base_url: str, intake: dict[str, Any], **kwargs: Any) -> dict[str, Any]:
            captured["defer_media"] = kwargs["defer_media"]
            return {"stage_status": "PASS"}

        with mock.patch.object(self.orch, "run_wave_job", side_effect=_fake_run_wave_job):
            rc = self.orch.main(
                [
                    "--base-url",
                    "https://target-service.run.app/",
                    "--gcs-bucket",
                    "test-bucket",
                    "--job-id",
                    "job-w7",
                    "--keyword",
                    "cloud waf",
                    "--no-defer-media",
                ]
            )
        self.assertEqual(rc, 0)
        self.assertFalse(captured["defer_media"])

    def test_w12_dynamic_today_dates_not_hardcoded_past(self) -> None:
        today_iso = date.today().isoformat()
        _, r_stage = self.srv.dispatch_request(
            "POST",
            "/v2/run-stage",
            {"stage_level": 1, "content_type": "technical_deep_dive", "keyword": "ebpf tracing", "dry_run": True},
        )
        self.assertEqual(r_stage["state"]["analysis_date"], today_iso)

        _, r_wave = self.srv.dispatch_request(
            "POST",
            "/v2/jobs/run-wave",
            {"stage_level": 1, "content_type": "technical_deep_dive", "keyword": "ebpf tracing", "dry_run": True},
        )
        self.assertEqual(r_wave["row_context"]["analysis_date"], today_iso)

        _, r_start = self.srv.dispatch_request(
            "POST",
            "/v2/jobs/start",
            {
                "mode": "masterpiece",
                "content_type": "technical_deep_dive",
                "keyword": "ebpf tracing",
                "start_stage": 1,
                "end_stage": 1,
                "dry_run": True,
                "run_synchronously": True,
            },
        )
        self.assertEqual(r_start["job"]["status"], "SUCCEEDED")
        self.assertEqual(r_start["job"]["summary"]["content_type"], "technical_deep_dive")

    def test_w13_request_body_cap_returns_413_without_reading_body(self) -> None:
        handler = self.srv.WaterfallV2Handler.__new__(self.srv.WaterfallV2Handler)
        handler.path = "/v2/health"
        handler.headers = {"Content-Length": str(self.srv.MAX_REQUEST_BODY_BYTES + 1)}
        handler.rfile = mock.MagicMock()
        sent: list[tuple[int, dict[str, Any]]] = []
        handler._send = lambda code, data: sent.append((code, data))

        handler.do_POST()
        self.assertEqual(len(sent), 1)
        self.assertEqual(sent[0][0], 413)
        self.assertEqual(sent[0][1].get("error"), "Payload Too Large")
        handler.rfile.read.assert_not_called()

    def test_w13_xlsx_rejects_oversized_member_and_xml_dtd_entity_bombs(self) -> None:
        # 1) XML bomb (<!DOCTYPE / <!ENTITY) rejected
        buf_bomb = io.BytesIO()
        with zipfile.ZipFile(buf_bomb, "w", compression=zipfile.ZIP_DEFLATED) as zf:
            zf.writestr(
                "xl/worksheets/sheet1.xml",
                b'<?xml version="1.0"?><!DOCTYPE foo [<!ENTITY lol "lol">]><worksheet><sheetData/></worksheet>',
            )
        with self.assertRaises(ValueError) as ctx_bomb:
            self.excel.read_xlsx_rows(buf_bomb.getvalue())
        self.assertIn("DTD/ENTITY", str(ctx_bomb.exception))

        # 2) Decompressed member size cap enforced
        buf_big = io.BytesIO()
        with zipfile.ZipFile(buf_big, "w", compression=zipfile.ZIP_DEFLATED) as zf:
            zf.writestr(
                "xl/worksheets/sheet1.xml",
                b'<?xml version="1.0"?><worksheet><sheetData>' + (b" " * 2048) + b"</sheetData></worksheet>",
            )
        with mock.patch.object(self.excel, "MAX_XLSX_MEMBER_BYTES", 512):
            with self.assertRaises(ValueError) as ctx_big:
                self.excel.read_xlsx_rows(buf_big.getvalue())
            self.assertIn("exceeds per-member limit", str(ctx_big.exception))

        # 3) Total decompressed archive cap enforced
        buf_total = io.BytesIO()
        with zipfile.ZipFile(buf_total, "w", compression=zipfile.ZIP_DEFLATED) as zf:
            zf.writestr("xl/sharedStrings.xml", b'<?xml version="1.0"?><sst>' + (b" " * 600) + b"</sst>")
            zf.writestr("xl/worksheets/sheet1.xml", b'<?xml version="1.0"?><worksheet><sheetData>' + (b" " * 600) + b"</sheetData></worksheet>")
        with mock.patch.object(self.excel, "MAX_XLSX_TOTAL_UNCOMPRESSED_BYTES", 1000):
            with self.assertRaises(ValueError) as ctx_total:
                self.excel.read_xlsx_rows(buf_total.getvalue())
            self.assertIn("exceeds limit", str(ctx_total.exception))


if __name__ == "__main__":
    unittest.main()
