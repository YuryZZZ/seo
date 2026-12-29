#!/usr/bin/env python3
"""Hardening & failure-path tests for Waterfall v2 Cloud Run server (W1, W3, W4, W5, W12, W13)."""

from __future__ import annotations

import http.client
import importlib.util
import io
import json
import os
import sys
import threading
import unittest
import urllib.error
import urllib.parse
from datetime import date
from http.server import ThreadingHTTPServer
from pathlib import Path
from typing import Any
from unittest import mock

TESTS_DIR = Path(__file__).resolve().parent
APP_ROOT = TESTS_DIR.parent
SCRIPTS_DIR = APP_ROOT / "scripts"


def _load_script(module_name: str, filename: str) -> Any:
    path = SCRIPTS_DIR / filename
    spec = importlib.util.spec_from_file_location(module_name, str(path))
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = mod
    spec.loader.exec_module(mod)
    return mod


class _FakeHttpResponse(io.BytesIO):
    def __init__(self, body: bytes, status: int = 200, headers: dict[str, str] | None = None) -> None:
        super().__init__(body)
        self.status = status
        self.headers = headers or {}

    def __enter__(self) -> _FakeHttpResponse:
        return self

    def __exit__(self, *args: Any) -> bool:
        return False


class _StubbedGCS:
    """In-memory generation-tracked GCS JSON API stub for urllib.request.urlopen."""

    def __init__(self) -> None:
        self.objects: dict[tuple[str, str], tuple[bytes, int]] = {}
        self.next_gen = 1
        self.lock = threading.Lock()
        self.read_error: Exception | None = None
        self.write_calls: list[dict[str, Any]] = []
        self.fail_next_writes_with_412 = 0

    def seed(self, bucket: str, obj_name: str, data: Any) -> int:
        raw = json.dumps(data, ensure_ascii=False).encode("utf-8")
        with self.lock:
            gen = self.next_gen
            self.next_gen += 1
            self.objects[(bucket, obj_name.lstrip("/"))] = (raw, gen)
            return gen

    def urlopen(self, req: Any, timeout: float = 5.0) -> _FakeHttpResponse:
        url = req.full_url
        method = req.get_method().upper()
        parsed = urllib.parse.urlsplit(url)
        if parsed.netloc == "metadata.google.internal":
            return _FakeHttpResponse(b'{"access_token":"stub-gcs-token"}', status=200)

        # Download: /storage/v1/b/<bucket>/o/<obj>?alt=media
        if parsed.netloc == "storage.googleapis.com" and parsed.path.startswith("/storage/v1/b/") and method == "GET":
            parts = parsed.path.split("/")
            # ['', 'storage', 'v1', 'b', bucket, 'o', obj]
            bucket = urllib.parse.unquote(parts[4])
            obj_name = urllib.parse.unquote(parts[6]).lstrip("/")
            if self.read_error is not None:
                raise self.read_error
            with self.lock:
                entry = self.objects.get((bucket, obj_name))
                if entry is None:
                    raise urllib.error.HTTPError(url, 404, "Not Found", {}, io.BytesIO(b"Not Found"))
                raw, gen = entry
            return _FakeHttpResponse(raw, status=200, headers={"x-goog-generation": str(gen)})

        # Upload: /upload/storage/v1/b/<bucket>/o?uploadType=media&name=<obj>&ifGenerationMatch=<gen>
        if parsed.netloc == "storage.googleapis.com" and parsed.path.startswith("/upload/storage/v1/b/") and method == "POST":
            parts = parsed.path.split("/")
            bucket = urllib.parse.unquote(parts[5])
            qs = urllib.parse.parse_qs(parsed.query)
            obj_name = urllib.parse.unquote((qs.get("name") or [""])[0]).lstrip("/")
            if_gen_raw = (qs.get("ifGenerationMatch") or [None])[0]
            payload = req.data or b""
            with self.lock:
                self.write_calls.append(
                    {
                        "bucket": bucket,
                        "object": obj_name,
                        "ifGenerationMatch": if_gen_raw,
                        "bytes": len(payload),
                    }
                )
                if self.fail_next_writes_with_412 > 0:
                    self.fail_next_writes_with_412 -= 1
                    raise urllib.error.HTTPError(
                        url, 412, "Precondition Failed", {}, io.BytesIO(b"Precondition Failed")
                    )
                cur = self.objects.get((bucket, obj_name))
                cur_gen = cur[1] if cur is not None else 0
                if if_gen_raw is not None and int(if_gen_raw) != cur_gen:
                    raise urllib.error.HTTPError(
                        url, 412, "Precondition Failed", {}, io.BytesIO(b"Precondition Failed")
                    )
                new_gen = self.next_gen
                self.next_gen += 1
                self.objects[(bucket, obj_name)] = (payload, new_gen)
            meta = json.dumps({"name": obj_name, "generation": str(new_gen)}).encode("utf-8")
            return _FakeHttpResponse(meta, status=200)

        raise AssertionError(f"Unexpected URL in stubbed urlopen: {method} {url}")


class TestWaterfallServerHardening(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.assembler = _load_script("wf_hard_assemble", "assemble_masterpiece_deliverable.py")
        cls.runner = _load_script("wf_hard_runner", "run_enterprise_waterfall_7stage.py")
        cls.srv = _load_script("wf_hard_srv", "waterfall_v2_cloudrun_server.py")

    def _clean_compiled(self, keyword: str = "envoy wasm filter architecture") -> dict[str, Any]:
        res = self.runner.run_pipeline(
            content_type="technical_deep_dive",
            keyword=keyword,
            location="Global",
            dry_run=True,
        )
        return self.assembler.compile_deliverables(
            res, site_base_url="https://proof.envoy-wasm.example"
        )

    # ── W1: Fail-closed GCS checkpoint reads/writes ────────────────────────

    def test_w1_checkpoint_read_transient_error_returns_503_and_never_overwrites(self) -> None:
        gcs = _StubbedGCS()
        existing_gen = gcs.seed(
            "test-bucket",
            "v3-jobs/job-1.json",
            {"content_type": "technical_deep_dive", "fields": {"L1-000": {"seeded": True}}},
        )
        self.assertGreater(existing_gen, 0)
        gcs.read_error = urllib.error.HTTPError(
            "https://storage.googleapis.com/storage/v1/b/test-bucket/o/v3-jobs%2Fjob-1.json?alt=media",
            503,
            "Service Unavailable",
            {},
            io.BytesIO(b"Service Unavailable"),
        )
        with mock.patch("urllib.request.urlopen", side_effect=gcs.urlopen):
            code, resp = self.srv.dispatch_request(
                "POST",
                "/v2/jobs/run-wave",
                {
                    "stage_level": 1,
                    "content_type": "technical_deep_dive",
                    "keyword": "envoy wasm filters",
                    "checkpoint_uri": "gs://test-bucket/v3-jobs/job-1.json",
                    "dry_run": True,
                },
            )
        self.assertEqual(code, 503)
        self.assertEqual(resp.get("error"), "GCS_CHECKPOINT_READ_FAILED")
        self.assertEqual(gcs.write_calls, [])
        stored_raw, stored_gen = gcs.objects[("test-bucket", "v3-jobs/job-1.json")]
        self.assertEqual(stored_gen, existing_gen)
        self.assertIn("L1-000", json.loads(stored_raw.decode("utf-8"))["fields"])

    def test_w1_checkpoint_404_initializes_with_generation_zero_and_dry_run_not_saved(self) -> None:
        # 404 read -> returns (None, 0) cleanly; dry_run write -> checkpoint_saved MUST be False
        gcs = _StubbedGCS()
        with mock.patch("urllib.request.urlopen", side_effect=gcs.urlopen):
            with mock.patch.dict(os.environ, {"GCS_UPLOAD_DRY_RUN": "1"}, clear=False):
                code, resp = self.srv.dispatch_request(
                    "POST",
                    "/v2/jobs/run-wave",
                    {
                        "stage_level": 1,
                        "content_type": "technical_deep_dive",
                        "keyword": "envoy wasm filters",
                        "checkpoint_uri": "gs://test-bucket/v3-jobs/new-job.json",
                        "dry_run": True,
                    },
                )
        self.assertEqual(code, 200)
        self.assertFalse(resp["checkpoint_saved"])
        self.assertEqual(resp.get("checkpoint_write_status"), "dry_run")

        # Real write after 404 sends ifGenerationMatch=0 and sets checkpoint_saved=True
        with mock.patch("urllib.request.urlopen", side_effect=gcs.urlopen):
            with mock.patch.dict(os.environ, {"GCS_UPLOAD_DRY_RUN": "0"}, clear=False):
                code2, resp2 = self.srv.dispatch_request(
                    "POST",
                    "/v2/jobs/run-wave",
                    {
                        "stage_level": 1,
                        "content_type": "technical_deep_dive",
                        "keyword": "envoy wasm filters",
                        "checkpoint_uri": "gs://test-bucket/v3-jobs/new-job.json",
                        "dry_run": True,
                    },
                )
        self.assertEqual(code2, 200)
        self.assertTrue(resp2["checkpoint_saved"])
        self.assertEqual(gcs.write_calls[-1]["ifGenerationMatch"], "0")

    def test_w1_checkpoint_generation_mismatch_returns_409(self) -> None:
        gcs = _StubbedGCS()
        gen1 = gcs.seed(
            "test-bucket",
            "v3-jobs/race.json",
            {
                "content_type": "technical_deep_dive",
                "keyword": "envoy wasm filters",
                "location": "Global",
                "fields": {},
                "stage_reports": {},
            },
        )
        gcs.fail_next_writes_with_412 = 1
        with mock.patch("urllib.request.urlopen", side_effect=gcs.urlopen):
            with mock.patch.dict(os.environ, {"GCS_UPLOAD_DRY_RUN": "0"}, clear=False):
                code, resp = self.srv.dispatch_request(
                    "POST",
                    "/v2/jobs/run-wave",
                    {
                        "stage_level": 1,
                        "content_type": "technical_deep_dive",
                        "keyword": "envoy wasm filters",
                        "checkpoint_uri": "gs://test-bucket/v3-jobs/race.json",
                        "dry_run": True,
                    },
                )
        self.assertEqual(code, 409)
        self.assertEqual(resp.get("error"), "GCS_CHECKPOINT_CONFLICT")
        self.assertFalse(resp["checkpoint_saved"])
        self.assertEqual(gcs.write_calls[-1]["ifGenerationMatch"], str(gen1))

    # ── W3: Fail-closed durable human-review ledger ────────────────────────

    def test_w3_cold_start_gcs_read_failure_returns_503_and_preserves_ledger(self) -> None:
        gcs = _StubbedGCS()
        prior = [{"approval_id": "hr-existing1", "target_ref": "page-a", "human_review": {"approved_by": "alice", "approved_at": "2026-12-28T00:00:00Z"}}]
        gcs.seed("ledger-bucket", "v3-state/human_review_approvals.json", prior)
        gcs.read_error = urllib.error.HTTPError(
            "https://storage.googleapis.com/storage/v1/b/ledger-bucket/o/v3-state%2Fhuman_review_approvals.json?alt=media",
            500,
            "Internal Server Error",
            {},
            io.BytesIO(b"boom"),
        )
        store = self.srv._HUMAN_REVIEW_APPROVALS
        saved_store = list(store)
        store.clear()
        try:
            with mock.patch("urllib.request.urlopen", side_effect=gcs.urlopen):
                code, resp = self.srv.dispatch_request(
                    "POST",
                    "/v2/approve-human-review",
                    {
                        "approved_by": "bob",
                        "target_ref": "page-b",
                        "gcs_bucket": "ledger-bucket",
                        "content_sha256": "a" * 64,
                    },
                )
            self.assertEqual(code, 503)
            self.assertEqual(resp.get("error"), "GCS_LEDGER_HYDRATION_FAILED")
            self.assertEqual(gcs.write_calls, [])
            self.assertEqual(store, [])
            # Prior GCS ledger untouched
            raw, _ = gcs.objects[("ledger-bucket", "v3-state/human_review_approvals.json")]
            self.assertEqual(len(json.loads(raw.decode("utf-8"))), 1)
        finally:
            store[:] = saved_store

    def test_w3_ledger_retries_on_412_and_preserves_concurrent_appends(self) -> None:
        gcs = _StubbedGCS()
        prior = [{"approval_id": "hr-existing1", "target_ref": "page-a", "human_review": {"approved_by": "alice", "approved_at": "2026-12-28T00:00:00Z"}}]
        gcs.seed("ledger-bucket", "v3-state/human_review_approvals.json", prior)
        gcs.fail_next_writes_with_412 = 2
        store = self.srv._HUMAN_REVIEW_APPROVALS
        saved_store = list(store)
        store.clear()
        try:
            with mock.patch("urllib.request.urlopen", side_effect=gcs.urlopen):
                with mock.patch.dict(os.environ, {"GCS_UPLOAD_DRY_RUN": "0"}, clear=False):
                    code, resp = self.srv.dispatch_request(
                        "POST",
                        "/v2/approve-human-review",
                        {
                            "approved_by": "bob",
                            "target_ref": "page-b",
                            "gcs_bucket": "ledger-bucket",
                            "content_sha256": "b" * 64,
                        },
                    )
            self.assertEqual(code, 200, resp)
            self.assertEqual(resp["gcs_sync"]["attempts"], 3)
            raw, _ = gcs.objects[("ledger-bucket", "v3-state/human_review_approvals.json")]
            persisted = json.loads(raw.decode("utf-8"))
            self.assertEqual(len(persisted), 2)
            self.assertEqual(persisted[0]["approval_id"], "hr-existing1")
            self.assertEqual(persisted[1]["approval_id"], resp["approval_id"])

            # Exhausting retries (4 consecutive 412s) returns 409
            gcs.fail_next_writes_with_412 = 5
            with mock.patch("urllib.request.urlopen", side_effect=gcs.urlopen):
                with mock.patch.dict(os.environ, {"GCS_UPLOAD_DRY_RUN": "0"}, clear=False):
                    code_409, resp_409 = self.srv.dispatch_request(
                        "POST",
                        "/v2/approve-human-review",
                        {
                            "approved_by": "carol",
                            "target_ref": "page-c",
                            "gcs_bucket": "ledger-bucket",
                            "content_sha256": "c" * 64,
                        },
                    )
            self.assertEqual(code_409, 409)
            self.assertEqual(resp_409.get("error"), "GCS_LEDGER_WRITE_CONFLICT")
        finally:
            store[:] = saved_store

    # ── W4: Real human-review gate ─────────────────────────────────────────

    def test_w4_rejects_fake_two_string_approval_and_verifies_ledger_hash_and_target(self) -> None:
        compiled = self._clean_compiled()
        html_text = compiled["masterpiece_page_ssr_html"]
        md_text = compiled["masterpiece_page_md"]

        # Direct call with ledger/verifier rejects client-supplied approved_by/approved_at
        gate_fake_direct = self.assembler.run_pre_publish_gate(
            html_text,
            md_text,
            primary_keyword="envoy wasm filter architecture",
            human_review={"approved_by": "attacker", "approved_at": "2026-12-28T00:00:00Z"},
            approval_ledger=[],
        )
        self.assertFalse(gate_fake_direct["ready_to_publish"])
        self.assertEqual(gate_fake_direct["publish_status"], "AWAITING_HUMAN_REVIEW")
        self.assertTrue(any("approval_id" in b for b in gate_fake_direct["blockers"]))

        # Endpoint in strict mode rejects fake two-string approval
        with mock.patch.dict(os.environ, {"WATERFALL_STRICT_HUMAN_REVIEW": "1"}, clear=False):
            code_fake, resp_fake = self.srv.dispatch_request(
                "POST",
                "/v2/pre-publish-gate",
                {
                    "html_text": html_text,
                    "markdown_text": md_text,
                    "primary_keyword": "envoy wasm filter architecture",
                    "human_review": {"approved_by": "attacker", "approved_at": "2026-12-28T00:00:00Z"},
                },
            )
        self.assertEqual(code_fake, 200)
        self.assertFalse(resp_fake["gate"]["ready_to_publish"])

        # Reject anonymous & service-account approvers
        code_anon, _ = self.srv.dispatch_request(
            "POST",
            "/v2/approve-human-review",
            {"approved_by": "anonymous", "target_ref": "envoy-page", "content_sha256": "a" * 64},
        )
        self.assertEqual(code_anon, 400)
        code_sa, _ = self.srv.dispatch_request(
            "POST",
            "/v2/approve-human-review",
            {"approved_by": "runner@proj.iam.gserviceaccount.com", "target_ref": "envoy-page", "content_sha256": "a" * 64},
        )
        self.assertEqual(code_sa, 403)

        # Full ledger-backed approval bound to target_ref + content_sha256
        gcs = _StubbedGCS()
        store = self.srv._HUMAN_REVIEW_APPROVALS
        saved_store = list(store)
        store.clear()
        try:
            with mock.patch("urllib.request.urlopen", side_effect=gcs.urlopen):
                with mock.patch.dict(
                    os.environ,
                    {"GCS_UPLOAD_DRY_RUN": "0", "WATERFALL_STRICT_HUMAN_REVIEW": "1"},
                    clear=False,
                ):
                    c_app, r_app = self.srv.dispatch_request(
                        "POST",
                        "/v2/approve-human-review",
                        {
                            "approved_by": "yury.reviewer",
                            "target_ref": "envoy-page-v1",
                            "html_text": html_text,
                            "markdown_text": md_text,
                            "gcs_bucket": "ledger-bucket",
                        },
                    )
                    self.assertEqual(c_app, 200, r_app)
                    app_id = r_app["approval_id"]
                    self.assertEqual(
                        r_app["content_sha256"],
                        self.assembler.compute_content_sha256(html_text, md_text),
                    )

                    # Valid approval_id + matching target_ref + matching content passes
                    c_ok, r_ok = self.srv.dispatch_request(
                        "POST",
                        "/v2/pre-publish-gate",
                        {
                            "html_text": html_text,
                            "markdown_text": md_text,
                            "primary_keyword": "envoy wasm filter architecture",
                            "approval_id": app_id,
                            "target_ref": "envoy-page-v1",
                            "gcs_bucket": "ledger-bucket",
                        },
                    )
                    self.assertEqual(c_ok, 200)
                    self.assertTrue(r_ok["gate"]["ready_to_publish"], r_ok)
                    self.assertEqual(r_ok["gate"]["publish_status"], "APPROVED_FOR_PUBLISH")

                    # Tampered markdown fails content_sha256 check
                    c_tamper, r_tamper = self.srv.dispatch_request(
                        "POST",
                        "/v2/pre-publish-gate",
                        {
                            "html_text": html_text,
                            "markdown_text": md_text + "\nTampered paragraph.",
                            "primary_keyword": "envoy wasm filter architecture",
                            "approval_id": app_id,
                            "target_ref": "envoy-page-v1",
                            "gcs_bucket": "ledger-bucket",
                        },
                    )
                    self.assertEqual(c_tamper, 200)
                    self.assertFalse(r_tamper["gate"]["ready_to_publish"])
                    self.assertTrue(any("content_sha256" in b for b in r_tamper["gate"]["blockers"]))

                    # Wrong target_ref fails
                    c_tgt, r_tgt = self.srv.dispatch_request(
                        "POST",
                        "/v2/pre-publish-gate",
                        {
                            "html_text": html_text,
                            "markdown_text": md_text,
                            "primary_keyword": "envoy wasm filter architecture",
                            "approval_id": app_id,
                            "target_ref": "other-page",
                            "gcs_bucket": "ledger-bucket",
                        },
                    )
                    self.assertEqual(c_tgt, 200)
                    self.assertFalse(r_tgt["gate"]["ready_to_publish"])
                    self.assertTrue(any("target_ref" in b for b in r_tgt["gate"]["blockers"]))
        finally:
            store[:] = saved_store

    # ── W5: Opt-in probes & spend guardrails ───────────────────────────────

    def test_w5_circuit_status_get_and_optimize_routing_do_not_auto_probe(self) -> None:
        probe_mock = mock.Mock(return_value={"healthy_count": 1})
        with mock.patch.object(self.srv.STAGE_RUNNER, "run_provider_selfcheck", probe_mock):
            code_get, resp_get = self.srv.dispatch_request("GET", "/v2/provider-circuit-status")
            self.assertEqual(code_get, 200)
            self.assertTrue(resp_get.get("read_only"))
            code_get_q, _ = self.srv.dispatch_request("GET", "/v2/provider-circuit-status?probe=1")
            self.assertEqual(code_get_q, 405)
            probe_mock.assert_not_called()

            # POST /v2/optimize-routing with dry_run=False does NOT probe by default
            with mock.patch.object(
                self.srv.STAGE_RUNNER,
                "refresh_adaptive_routing_policy",
                return_value={"policy_version": "test", "telemetry_window": {}, "model_leaderboard": []},
            ):
                code_opt, resp_opt = self.srv.dispatch_request(
                    "POST", "/v2/optimize-routing", {"dry_run": False, "persist": False}
                )
            self.assertEqual(code_opt, 200)
            self.assertIsNone(resp_opt["provider_selfcheck"])
            probe_mock.assert_not_called()

            # Explicit opt-in run_selfcheck=True / run_probes=True DOES probe
            with mock.patch.object(
                self.srv.STAGE_RUNNER,
                "refresh_adaptive_routing_policy",
                return_value={"policy_version": "test", "telemetry_window": {}, "model_leaderboard": []},
            ):
                code_opt2, resp_opt2 = self.srv.dispatch_request(
                    "POST", "/v2/optimize-routing", {"dry_run": False, "persist": False, "run_probes": True}
                )
            self.assertEqual(code_opt2, 200)
            self.assertEqual(resp_opt2["provider_selfcheck"], {"healthy_count": 1})
            self.assertEqual(probe_mock.call_count, 1)

            # Opt-in POST /v2/provider-circuit-status/probe runs selfcheck
            code_post, resp_post = self.srv.dispatch_request("POST", "/v2/provider-circuit-status/probe", {})
            self.assertEqual(code_post, 200)
            self.assertEqual(resp_post["selfcheck"], {"healthy_count": 1})
            self.assertEqual(probe_mock.call_count, 2)

    def test_w1_job_status_returns_503_on_gcs_error_and_concurrent_waves_serialize(self) -> None:
        gcs = _StubbedGCS()
        gcs.read_error = urllib.error.HTTPError(
            "https://storage.googleapis.com/storage/v1/b/test-bucket/o/v3-jobs%2Fmissing.json?alt=media",
            503,
            "Service Unavailable",
            {},
            io.BytesIO(b"Service Unavailable"),
        )
        with mock.patch("urllib.request.urlopen", side_effect=gcs.urlopen):
            code_err, resp_err = self.srv.dispatch_request(
                "GET", "/v2/jobs/status?job_id=nonexistent-job-503&gcs_bucket=test-bucket"
            )
        self.assertEqual(code_err, 503)
        self.assertEqual(resp_err.get("error"), "GCS_JOB_READ_FAILED")

        # Two concurrent in-process wave calls targeting the same checkpoint_uri serialize cleanly
        gcs2 = _StubbedGCS()
        results: list[tuple[int, dict[str, Any]]] = []
        res_lock = threading.Lock()

        def _run_wave(stage_lvl: int) -> None:
            c, r = self.srv.dispatch_request(
                "POST",
                "/v2/jobs/run-wave",
                {
                    "stage_level": stage_lvl,
                    "content_type": "technical_deep_dive",
                    "keyword": "envoy wasm filters",
                    "checkpoint_uri": "gs://test-bucket/v3-jobs/concurrent-wave.json",
                    "dry_run": True,
                },
            )
            with res_lock:
                results.append((c, r))

        with mock.patch("urllib.request.urlopen", side_effect=gcs2.urlopen):
            with mock.patch.dict(os.environ, {"GCS_UPLOAD_DRY_RUN": "0"}, clear=False):
                t1 = threading.Thread(target=_run_wave, args=(1,))
                t2 = threading.Thread(target=_run_wave, args=(1,))
                t1.start()
                t2.start()
                t1.join(timeout=15)
                t2.join(timeout=15)
        self.assertEqual(len(results), 2)
        self.assertTrue(all(c == 200 and r.get("checkpoint_saved") for c, r in results), results)
        self.assertEqual([w["ifGenerationMatch"] for w in gcs2.write_calls], ["0", "1"])

    # ── W12: No hardcoded past dates ───────────────────────────────────────

    def test_w12_default_analysis_date_uses_today(self) -> None:
        expected_today = date.today().isoformat()
        captured_dates: list[str] = []
        orig_init = self.srv.STAGE_RUNNER.init_pipeline_state

        def _spy_init(*args: Any, **kwargs: Any) -> dict[str, Any]:
            captured_dates.append(str(kwargs.get("analysis_date") or ""))
            return orig_init(*args, **kwargs)

        with mock.patch.object(self.srv.STAGE_RUNNER, "init_pipeline_state", side_effect=_spy_init):
            c1, _ = self.srv.dispatch_request(
                "POST",
                "/v2/run-stage",
                {"stage_level": 1, "content_type": "technical_deep_dive", "keyword": "k", "dry_run": True},
            )
            c2, _ = self.srv.dispatch_request(
                "POST",
                "/v2/jobs/run-wave",
                {"stage_level": 1, "content_type": "technical_deep_dive", "keyword": "k", "dry_run": True},
            )
            c3, _ = self.srv.dispatch_request(
                "POST",
                "/v2/jobs/start",
                {
                    "mode": "masterpiece",
                    "content_type": "technical_deep_dive",
                    "keyword": "k",
                    "start_stage": 1,
                    "end_stage": 1,
                    "dry_run": True,
                    "run_synchronously": True,
                    "persist_gcs": False,
                },
            )
        self.assertEqual(c1, 200)
        self.assertEqual(c2, 200)
        self.assertEqual(c3, 200)
        self.assertEqual(captured_dates, [expected_today, expected_today, expected_today])

    # ── W13: Request body cap (HTTP 413) ───────────────────────────────────

    def test_w13_oversized_content_length_returns_413(self) -> None:
        server = ThreadingHTTPServer(("127.0.0.1", 0), self.srv.WaterfallV2Handler)
        port = server.server_address[1]
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            with mock.patch.object(self.srv, "MAX_REQUEST_BODY_BYTES", 64):
                conn = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
                conn.putrequest("POST", "/v2/audit-prose-quality")
                conn.putheader("Content-Type", "application/json")
                conn.putheader("Content-Length", "1024")
                conn.endheaders()
                resp = conn.getresponse()
                body = json.loads(resp.read().decode("utf-8"))
                conn.close()
                self.assertEqual(resp.status, 413)
                self.assertEqual(body.get("max_bytes"), 64)
                self.assertEqual(body.get("content_length"), 1024)
        finally:
            server.shutdown()
            server.server_close()


if __name__ == "__main__":
    unittest.main()
