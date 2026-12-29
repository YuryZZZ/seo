#!/usr/bin/env python3
"""Focused regression tests for Waterfall Content OS fixes W1, W3, W4, W5, W12, and W13."""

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
import zipfile
from contextlib import contextmanager
from datetime import date
from http.server import ThreadingHTTPServer
from pathlib import Path
from typing import Any
from unittest import mock

TESTS_DIR = Path(__file__).resolve().parent
APP_ROOT = TESTS_DIR.parent
SCRIPTS_DIR = APP_ROOT / "scripts"


def _load_script(module_name: str, filename: str) -> Any:
    if str(SCRIPTS_DIR) not in sys.path:
        sys.path.insert(0, str(SCRIPTS_DIR))
    path = SCRIPTS_DIR / filename
    spec = importlib.util.spec_from_file_location(module_name, str(path))
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = mod
    spec.loader.exec_module(mod)
    return mod


class _FakeHttpResponse(io.BytesIO):
    def __init__(self, body: bytes, status: int = 200, headers: dict[str, str] | None = None) -> None:
        super().__init__(body)
        self.status = status
        self.headers = headers or {}

    def __enter__(self) -> "_FakeHttpResponse":
        return self

    def __exit__(self, *args: Any) -> bool:
        return False


class FakeGCSStub:
    """Thread-safe generation-aware GCS JSON API + metadata token stub for urllib.request.urlopen."""

    def __init__(self) -> None:
        self.lock = threading.Lock()
        self.objects: dict[tuple[str, str], tuple[bytes, int]] = {}
        self.next_gen = 1
        self.read_error: Exception | None = None
        self.token_error: Exception | None = None
        self.fail_next_writes_with_412 = 0
        self.read_calls: list[tuple[str, str]] = []
        self.write_calls: list[dict[str, Any]] = []

    def seed_json(self, bucket: str, obj_name: str, data: Any) -> int:
        raw = json.dumps(data, ensure_ascii=False, indent=2).encode("utf-8")
        with self.lock:
            gen = self.next_gen
            self.next_gen += 1
            self.objects[(bucket, obj_name.lstrip("/"))] = (raw, gen)
            return gen

    def get_json(self, bucket: str, obj_name: str) -> Any | None:
        with self.lock:
            entry = self.objects.get((bucket, obj_name.lstrip("/")))
            if entry is None:
                return None
            return json.loads(entry[0].decode("utf-8"))

    def urlopen(self, req: Any, timeout: float = 5.0) -> _FakeHttpResponse:
        url = str(getattr(req, "full_url", req))
        method = str(getattr(req, "get_method", lambda: "GET")()).upper()
        parsed = urllib.parse.urlsplit(url)

        if parsed.netloc == "metadata.google.internal":
            if self.token_error is not None:
                raise self.token_error
            return _FakeHttpResponse(json.dumps({"access_token": "fake-gcs-token"}).encode("utf-8"), status=200)

        if parsed.netloc == "storage.googleapis.com":
            parts = [p for p in parsed.path.split("/") if p]
            if method == "GET" and parsed.path.startswith("/storage/v1/b/"):
                bucket = urllib.parse.unquote(parts[3])
                obj_name = urllib.parse.unquote(parts[5]).lstrip("/")
                with self.lock:
                    self.read_calls.append((bucket, obj_name))
                if self.read_error is not None:
                    raise self.read_error
                with self.lock:
                    entry = self.objects.get((bucket, obj_name))
                    if entry is None:
                        raise urllib.error.HTTPError(url, 404, "Not Found", {}, io.BytesIO(b"Not Found"))
                    raw, gen = entry
                return _FakeHttpResponse(raw, status=200, headers={"x-goog-generation": str(gen)})

            if method == "POST" and parsed.path.startswith("/upload/storage/v1/b/"):
                bucket = urllib.parse.unquote(parts[4])
                qs = urllib.parse.parse_qs(parsed.query)
                obj_name = urllib.parse.unquote((qs.get("name") or [""])[0]).lstrip("/")
                if_gen_raw = (qs.get("ifGenerationMatch") or [None])[0]
                payload = bytes(getattr(req, "data", b"") or b"")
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
                        cur = self.objects.get((bucket, obj_name))
                        if cur is not None:
                            bump = self.next_gen
                            self.next_gen += 1
                            self.objects[(bucket, obj_name)] = (cur[0], bump)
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

        raise AssertionError(f"Unexpected URL in FakeGCSStub: {method} {url}")

    @contextmanager
    def patched(self, env: dict[str, str] | None = None):
        merged_env = {"GCS_UPLOAD_DRY_RUN": "0", **(env or {})}
        with mock.patch("urllib.request.urlopen", side_effect=self.urlopen):
            with mock.patch.dict(os.environ, merged_env, clear=False):
                yield


def _build_zip(entries: dict[str, bytes]) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for name, data in entries.items():
            zf.writestr(name, data)
    return buf.getvalue()


class TestW1W3W4W5W12W13(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.assembler = _load_script("wf_gate_test_assemble", "assemble_masterpiece_deliverable.py")
        cls.runner = _load_script("wf_gate_test_runner", "run_enterprise_waterfall_7stage.py")
        cls.srv = _load_script("wf_gate_test_srv", "waterfall_v2_cloudrun_server.py")
        cls.excel = _load_script("wf_gate_test_excel", "excel_batch_runner.py")

    def _clean_deliverable(self, keyword: str = "envoy wasm filter architecture") -> tuple[str, str]:
        res = self.runner.run_pipeline(
            content_type="technical_deep_dive",
            keyword=keyword,
            location="Global",
            dry_run=True,
        )
        compiled = self.assembler.compile_deliverables(
            res, site_base_url="https://proof.envoy-wasm.example"
        )
        return compiled["masterpiece_page_ssr_html"], compiled["masterpiece_page_md"]

    # ── W1: Fail-closed GCS checkpoint read/write ──────────────────────────

    def test_w1_read_json_distinguishes_404_from_errors(self) -> None:
        gcs = FakeGCSStub()
        with gcs.patched():
            self.assertIsNone(self.srv._read_json_from_gcs("bkt", "missing.json"))

            for err in (
                urllib.error.HTTPError("https://storage.googleapis.com/x", 500, "Server Error", {}, io.BytesIO(b"err")),
                urllib.error.HTTPError("https://storage.googleapis.com/x", 403, "Forbidden", {}, io.BytesIO(b"denied")),
                urllib.error.URLError("network timeout"),
            ):
                gcs.read_error = err
                with self.assertRaises(self.srv.GCSCheckpointError):
                    self.srv._read_json_from_gcs("bkt", "missing.json")

            gcs.read_error = None
            gcs.objects[("bkt", "bad.json")] = (b"{not-valid-json", 1)
            with self.assertRaises(self.srv.GCSCheckpointError):
                self.srv._read_json_from_gcs("bkt", "bad.json")

    def test_w1_run_wave_read_failure_returns_503_and_never_calls_init_or_overwrites(self) -> None:
        gcs = FakeGCSStub()
        prior_gen = gcs.seed_json(
            "ckpt-bkt",
            "v3-jobs/wave-run-1.json",
            {"content_type": "technical_deep_dive", "fields": {"L1-000": {"wave": 1}}},
        )
        gcs.read_error = urllib.error.HTTPError(
            "https://storage.googleapis.com/storage/v1/b/ckpt-bkt/o/v3-jobs%2Fwave-run-1.json?alt=media",
            503,
            "Service Unavailable",
            {},
            io.BytesIO(b"503"),
        )
        with gcs.patched():
            with mock.patch.object(self.srv.STAGE_RUNNER, "init_pipeline_state") as init_spy:
                code, resp = self.srv.dispatch_request(
                    "POST",
                    "/v2/jobs/run-wave",
                    {
                        "stage_level": 2,
                        "content_type": "technical_deep_dive",
                        "keyword": "envoy wasm",
                        "checkpoint_uri": "gs://ckpt-bkt/v3-jobs/wave-run-1.json",
                        "dry_run": True,
                    },
                )
        self.assertEqual(code, 503)
        self.assertEqual(resp.get("error"), "GCS_CHECKPOINT_READ_FAILED")
        init_spy.assert_not_called()
        self.assertEqual(gcs.write_calls, [])
        self.assertEqual(gcs.objects[("ckpt-bkt", "v3-jobs/wave-run-1.json")][1], prior_gen)

    def test_w1_run_wave_dry_run_never_reports_checkpoint_saved_and_enforces_generation(self) -> None:
        gcs = FakeGCSStub()
        with gcs.patched({"GCS_UPLOAD_DRY_RUN": "1"}):
            code_dry, resp_dry = self.srv.dispatch_request(
                "POST",
                "/v2/jobs/run-wave",
                {
                    "stage_level": 1,
                    "content_type": "technical_deep_dive",
                    "keyword": "envoy wasm",
                    "checkpoint_uri": "gs://ckpt-bkt/v3-jobs/new-run.json",
                    "dry_run": True,
                },
            )
        self.assertEqual(code_dry, 200)
        self.assertFalse(resp_dry["checkpoint_saved"])
        self.assertEqual(resp_dry.get("checkpoint_write_status"), "dry_run")

        with gcs.patched({"GCS_UPLOAD_DRY_RUN": "0"}):
            code_up, resp_up = self.srv.dispatch_request(
                "POST",
                "/v2/jobs/run-wave",
                {
                    "stage_level": 1,
                    "content_type": "technical_deep_dive",
                    "keyword": "envoy wasm",
                    "checkpoint_uri": "gs://ckpt-bkt/v3-jobs/new-run.json",
                    "dry_run": True,
                },
            )
            self.assertEqual(code_up, 200)
            self.assertTrue(resp_up["checkpoint_saved"])
            self.assertEqual(gcs.write_calls[-1]["ifGenerationMatch"], "0")

            # Simulate concurrent retry losing the generation race -> HTTP 409
            gcs.fail_next_writes_with_412 = 1
            code_409, resp_409 = self.srv.dispatch_request(
                "POST",
                "/v2/jobs/run-wave",
                {
                    "stage_level": 2,
                    "content_type": "technical_deep_dive",
                    "keyword": "envoy wasm",
                    "checkpoint_uri": "gs://ckpt-bkt/v3-jobs/new-run.json",
                    "dry_run": True,
                },
            )
        self.assertEqual(code_409, 409)
        self.assertFalse(resp_409["checkpoint_saved"])

    def test_w1_concurrent_run_wave_serialized_by_checkpoint_lock(self) -> None:
        gcs = FakeGCSStub()
        results: list[tuple[int, dict[str, Any]]] = []
        res_lock = threading.Lock()

        def _run_wave(stage: int) -> None:
            c, r = self.srv.dispatch_request(
                "POST",
                "/v2/jobs/run-wave",
                {
                    "stage_level": stage,
                    "content_type": "technical_deep_dive",
                    "keyword": "envoy wasm",
                    "checkpoint_uri": "gs://ckpt-bkt/v3-jobs/concurrent.json",
                    "dry_run": True,
                },
            )
            with res_lock:
                results.append((c, r))

        with gcs.patched():
            c1, r1 = self.srv.dispatch_request(
                "POST",
                "/v2/jobs/run-wave",
                {
                    "stage_level": 1,
                    "content_type": "technical_deep_dive",
                    "keyword": "envoy wasm",
                    "checkpoint_uri": "gs://ckpt-bkt/v3-jobs/concurrent.json",
                    "dry_run": True,
                },
            )
            self.assertEqual(c1, 200)
            self.assertTrue(r1["checkpoint_saved"])
            t1 = threading.Thread(target=_run_wave, args=(2,))
            t2 = threading.Thread(target=_run_wave, args=(3,))
            t1.start()
            t2.start()
            t1.join(timeout=15)
            t2.join(timeout=15)

        self.assertEqual(len(results), 2)
        self.assertTrue(all(c == 200 and r["checkpoint_saved"] for c, r in results), results)
        final_ckpt = gcs.get_json("ckpt-bkt", "v3-jobs/concurrent.json")
        self.assertIsInstance(final_ckpt, dict)
        # Stage 1 + Stage 2 + Stage 3 fields preserved without clobbering
        self.assertIn("L1-000", final_ckpt["fields"])
        self.assertIn("L2-901", final_ckpt["fields"])
        self.assertIn("L3-901", final_ckpt["fields"])

    # ── W3: Fail-closed human-review ledger hydration & concurrency ────────

    def test_w3_hydration_failure_returns_503_and_never_overwrites_prior_approvals(self) -> None:
        gcs = FakeGCSStub()
        gcs.seed_json(
            "ledger-bkt",
            "v3-state/human_review_approvals.json",
            [{"approval_id": "hr-prior1", "target_ref": "doc-1", "human_review": {"approved_by": "alice", "approved_at": "2026-12-28T00:00:00Z"}}],
        )
        gcs.read_error = urllib.error.HTTPError(
            "https://storage.googleapis.com/storage/v1/b/ledger-bkt/o/v3-state%2Fhuman_review_approvals.json?alt=media",
            503,
            "Unavailable",
            {},
            io.BytesIO(b"unavailable"),
        )
        store = self.srv._HUMAN_REVIEW_APPROVALS
        saved = list(store)
        store.clear()
        try:
            with gcs.patched():
                code, resp = self.srv.dispatch_request(
                    "POST",
                    "/v2/approve-human-review",
                    {
                        "approved_by": "bob",
                        "target_ref": "doc-2",
                        "content_sha256": "a" * 64,
                        "gcs_bucket": "ledger-bkt",
                    },
                )
            self.assertEqual(code, 503)
            self.assertEqual(resp.get("error"), "GCS_LEDGER_HYDRATION_FAILED")
            self.assertEqual(gcs.write_calls, [])
            self.assertEqual(len(gcs.get_json("ledger-bkt", "v3-state/human_review_approvals.json")), 1)
        finally:
            store[:] = saved

    def test_w3_always_refreshes_from_gcs_and_retries_412(self) -> None:
        gcs = FakeGCSStub()
        gcs.seed_json(
            "ledger-bkt",
            "v3-state/human_review_approvals.json",
            [{"approval_id": "hr-inst-a", "target_ref": "doc-a", "human_review": {"approved_by": "alice", "approved_at": "2026-12-28T00:00:00Z"}}],
        )
        store = self.srv._HUMAN_REVIEW_APPROVALS
        saved = list(store)
        # Pre-populate stale in-memory store on Instance B (without hr-inst-a)
        store[:] = [{"approval_id": "hr-stale", "target_ref": "stale", "human_review": {"approved_by": "old", "approved_at": "2026-12-28T00:00:00Z"}}]
        gcs.fail_next_writes_with_412 = 2
        try:
            with gcs.patched():
                code, resp = self.srv.dispatch_request(
                    "POST",
                    "/v2/approve-human-review",
                    {
                        "approved_by": "bob",
                        "target_ref": "doc-b",
                        "content_sha256": "b" * 64,
                        "gcs_bucket": "ledger-bkt",
                    },
                )
            self.assertEqual(code, 200, resp)
            self.assertEqual(resp["gcs_sync"]["attempts"], 3)
            persisted = gcs.get_json("ledger-bkt", "v3-state/human_review_approvals.json")
            ids = [r["approval_id"] for r in persisted]
            self.assertEqual(ids, ["hr-inst-a", resp["approval_id"]])
        finally:
            store[:] = saved

    # ── W4: Real human-review gate ─────────────────────────────────────────

    def test_w4_rejects_arbitrary_strings_and_enforces_ledger_target_hash_and_principal(self) -> None:
        html_text, md_text = self._clean_deliverable()
        content_hash = self.assembler.compute_content_sha256(html_text, md_text)

        # Direct call without ledger-backed approval_id MUST block
        direct_bypass = self.assembler.run_pre_publish_gate(
            html_text,
            md_text,
            primary_keyword="envoy wasm filter architecture",
            human_review={"approved_by": "yury", "approved_at": "2026-12-28T00:00:00Z"},
        )
        self.assertFalse(direct_bypass["ready_to_publish"])
        self.assertEqual(direct_bypass["publish_status"], "AWAITING_HUMAN_REVIEW")

        gcs = FakeGCSStub()
        store = self.srv._HUMAN_REVIEW_APPROVALS
        saved = list(store)
        store.clear()
        try:
            with gcs.patched():
                # Endpoint rejects arbitrary approved_by/approved_at strings
                c_bypass, r_bypass = self.srv.dispatch_request(
                    "POST",
                    "/v2/pre-publish-gate",
                    {
                        "html_text": html_text,
                        "markdown_text": md_text,
                        "primary_keyword": "envoy wasm filter architecture",
                        "gcs_bucket": "gate-bkt",
                        "human_review": {"approved_by": "attacker", "approved_at": "2026-12-28T00:00:00Z"},
                    },
                )
                self.assertEqual(c_bypass, 200)
                self.assertFalse(r_bypass["gate"]["ready_to_publish"])

                # Automation / service account rejected when require_distinct_human=True
                c_sa, _ = self.srv.dispatch_request(
                    "POST",
                    "/v2/approve-human-review",
                    {
                        "approved_by": "yury",
                        "target_ref": "envoy-page",
                        "content_sha256": content_hash,
                        "require_distinct_human": True,
                        "gcs_bucket": "gate-bkt",
                    },
                    headers={"X-Goog-Authenticated-User-Email": "accounts.google.com:bot@proj.iam.gserviceaccount.com"},
                )
                self.assertEqual(c_sa, 403)

                # Missing authenticated header rejected when require_distinct_human=True
                c_no_hdr, _ = self.srv.dispatch_request(
                    "POST",
                    "/v2/approve-human-review",
                    {
                        "approved_by": "yury",
                        "target_ref": "envoy-page",
                        "content_sha256": content_hash,
                        "require_distinct_human": True,
                        "gcs_bucket": "gate-bkt",
                    },
                )
                self.assertEqual(c_no_hdr, 403)

                # Valid distinct human approval via IAP header
                c_app, r_app = self.srv.dispatch_request(
                    "POST",
                    "/v2/approve-human-review",
                    {
                        "approved_by": "yury",
                        "target_ref": "envoy-page",
                        "content_sha256": content_hash,
                        "require_distinct_human": True,
                        "gcs_bucket": "gate-bkt",
                    },
                    headers={"X-Goog-Authenticated-User-Email": "accounts.google.com:yury@example.com"},
                )
                self.assertEqual(c_app, 200, r_app)
                self.assertEqual(r_app["principal"], "yury@example.com")
                self.assertEqual(r_app["principal_metadata"]["auth_source"], "iap_header")
                app_id = r_app["approval_id"]

                # Matching ledger approval_id + target_ref + content -> APPROVED_FOR_PUBLISH
                c_ok, r_ok = self.srv.dispatch_request(
                    "POST",
                    "/v2/pre-publish-gate",
                    {
                        "html_text": html_text,
                        "markdown_text": md_text,
                        "primary_keyword": "envoy wasm filter architecture",
                        "approval_id": app_id,
                        "target_ref": "envoy-page",
                        "gcs_bucket": "gate-bkt",
                    },
                )
                self.assertEqual(c_ok, 200)
                self.assertTrue(r_ok["gate"]["ready_to_publish"], r_ok["gate"]["blockers"])
                self.assertEqual(r_ok["gate"]["publish_status"], "APPROVED_FOR_PUBLISH")
                self.assertEqual(r_ok["gate"]["human_review"]["principal"], "yury@example.com")

                # Tampered content -> content_sha256 mismatch -> BLOCKED
                c_mod, r_mod = self.srv.dispatch_request(
                    "POST",
                    "/v2/pre-publish-gate",
                    {
                        "html_text": html_text + "<!-- tampered -->",
                        "markdown_text": md_text,
                        "primary_keyword": "envoy wasm filter architecture",
                        "approval_id": app_id,
                        "target_ref": "envoy-page",
                        "gcs_bucket": "gate-bkt",
                    },
                )
                self.assertEqual(c_mod, 200)
                self.assertFalse(r_mod["gate"]["ready_to_publish"])

                # Mismatched target_ref -> BLOCKED
                c_tgt, r_tgt = self.srv.dispatch_request(
                    "POST",
                    "/v2/pre-publish-gate",
                    {
                        "html_text": html_text,
                        "markdown_text": md_text,
                        "primary_keyword": "envoy wasm filter architecture",
                        "approval_id": app_id,
                        "target_ref": "wrong-page",
                        "gcs_bucket": "gate-bkt",
                    },
                )
                self.assertEqual(c_tgt, 200)
                self.assertFalse(r_tgt["gate"]["ready_to_publish"])
        finally:
            store[:] = saved

    # ── W5: Self-check probes strictly opt-in ──────────────────────────────

    def test_w5_selfcheck_probes_require_explicit_opt_in(self) -> None:
        probe_mock = mock.MagicMock(return_value={"healthy_count": 1})
        with mock.patch.object(self.srv.STAGE_RUNNER, "run_provider_selfcheck", probe_mock):
            with mock.patch.object(
                self.srv.STAGE_RUNNER,
                "refresh_adaptive_routing_policy",
                return_value={"policy_version": "test", "telemetry_window": {}, "model_leaderboard": []},
            ):
                # Default dry_run=False does not probe; probe_providers is now an
                # explicit opt-in (the scheduler already sends it).
                c1, r1 = self.srv.dispatch_request("POST", "/v2/optimize-routing", {"dry_run": False, "persist": False})
                self.assertEqual(c1, 200)
                self.assertIsNone(r1["provider_selfcheck"])
                c2, r2 = self.srv.dispatch_request(
                    "POST", "/v2/optimize-routing", {"dry_run": False, "probe_providers": True}
                )
                self.assertEqual(c2, 200)
                self.assertEqual(r2["provider_selfcheck"], {"healthy_count": 1})
                probe_mock.assert_called_once()

                # Explicit run_live_probe=True runs selfcheck
                c3, r3 = self.srv.dispatch_request(
                    "POST", "/v2/optimize-routing", {"dry_run": True, "run_live_probe": True}
                )
                self.assertEqual(c3, 200)
                self.assertEqual(r3["provider_selfcheck"], {"healthy_count": 1})
                self.assertEqual(probe_mock.call_count, 2)

            probe_mock.reset_mock()
            # GET /v2/provider-circuit-status?probe=1 never probes
            cg1, _ = self.srv.dispatch_request("GET", "/v2/provider-circuit-status?probe=1")
            self.assertEqual(cg1, 405)
            cg2, rg2 = self.srv.dispatch_request("GET", "/v2/provider-circuit-status")
            self.assertEqual(cg2, 200)
            self.assertTrue(rg2["read_only"])
            probe_mock.assert_not_called()

            # POST /v2/provider-circuit-status without confirm_paid_probe=True returns 400
            cp_no, _ = self.srv.dispatch_request("POST", "/v2/provider-circuit-status", {"probe": True})
            self.assertEqual(cp_no, 400)
            probe_mock.assert_not_called()

            cp_yes, rp_yes = self.srv.dispatch_request(
                "POST", "/v2/provider-circuit-status", {"confirm_paid_probe": True}
            )
            self.assertEqual(cp_yes, 200)
            self.assertEqual(rp_yes["selfcheck"], {"healthy_count": 1})
            probe_mock.assert_called_once()

    # ── W12: Dynamic today default dates ───────────────────────────────────

    def test_w12_default_analysis_date_uses_today(self) -> None:
        today_iso = date.today().isoformat()
        seen_dates: list[str] = []
        orig_init = self.srv.STAGE_RUNNER.init_pipeline_state

        def _spy_init(*args: Any, **kwargs: Any) -> dict[str, Any]:
            seen_dates.append(str(kwargs.get("analysis_date") or ""))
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
                },
            )
        self.assertEqual((c1, c2, c3), (200, 200, 200))
        self.assertEqual(seen_dates, [today_iso, today_iso, today_iso])

    # ── W13: Bounded request body & safe XLSX parsing ──────────────────────

    def test_w13_http_413_and_safe_xlsx_zip_and_xml_guards(self) -> None:
        server = ThreadingHTTPServer(("127.0.0.1", 0), self.srv.WaterfallV2Handler)
        port = server.server_address[1]
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            with mock.patch.object(self.srv, "MAX_REQUEST_BODY_BYTES", 128):
                conn = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
                conn.putrequest("POST", "/v2/audit-prose-quality")
                conn.putheader("Content-Type", "application/json")
                conn.putheader("Content-Length", "512")
                conn.endheaders()
                resp = conn.getresponse()
                body = json.loads(resp.read().decode("utf-8"))
                conn.close()
                self.assertEqual(resp.status, 413)
                self.assertEqual(body.get("max_bytes"), 128)
        finally:
            server.shutdown()
            server.server_close()

        # Reject DOCTYPE/ENTITY before ET.fromstring
        xxe_xlsx = _build_zip(
            {
                "xl/worksheets/sheet1.xml": (
                    b'<?xml version="1.0"?><!DOCTYPE worksheet [<!ENTITY xxe "boom">]>'
                    b'<worksheet><sheetData/></worksheet>'
                )
            }
        )
        with mock.patch.object(self.excel.ET, "fromstring") as et_spy:
            with self.assertRaises(ValueError):
                self.excel.read_xlsx_rows(xxe_xlsx)
            et_spy.assert_not_called()

        # Reject oversized member and oversized total archive
        big_xlsx = _build_zip(
            {"xl/worksheets/sheet1.xml": b'<?xml version="1.0"?><worksheet><sheetData>' + (b" " * 1500) + b"</sheetData></worksheet>"}
        )
        with mock.patch.object(self.excel, "MAX_XLSX_MEMBER_BYTES", 256):
            with self.assertRaises(ValueError):
                self.excel.read_xlsx_rows(big_xlsx)

        with mock.patch.object(self.excel, "MAX_XLSX_TOTAL_UNCOMPRESSED_BYTES", 512):
            with self.assertRaises(ValueError):
                self.excel.read_xlsx_rows(big_xlsx)


if __name__ == "__main__":
    unittest.main()
