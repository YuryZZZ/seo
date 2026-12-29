"""Tests for prompt-approval status helper (review gap W14)."""
from __future__ import annotations

import os as _os

_os.environ.setdefault("SEARCH_SILO_ENV_FILE", _os.devnull)  # tests never read a local .env

import base64
import json
import os
import tempfile
import unittest
import urllib.error
from pathlib import Path
from unittest.mock import patch

from search_silo import http, prompt_approval

_ENV_KEYS = (
    "K_SERVICE",
    "CLOUD_RUN_JOB",
    "SEARCH_SILO_ENV",
    "LANGFUSE_HOST",
    "LANGFUSE_BASE_URL",
    "LANGFUSE_PUBLIC_KEY",
    "LANGFUSE_SECRET_KEY",
    "SEO_LANGFUSE_HOST",
    "SEO_LANGFUSE_BASE_URL",
    "SEO_LANGFUSE_PUBLIC_KEY",
    "SEO_LANGFUSE_SECRET_KEY",
    "ALLOWED_EGRESS_HOSTS",
    "TRUSTED_PROXY_HOSTS",
    "TRUSTED_LANGFUSE_HOSTS",
    "LANGFUSE_ALLOWED_HOSTS",
    "ALLOWED_CREDENTIAL_HOSTS",
    "PROMPT_APPROVAL_STRICT",
    "PROMPT_APPROVAL_MANIFEST",
    "WATERFALL_PROMPT_APPROVAL_MANIFEST",
    "PROMPT_APPROVAL_TIMEOUT",
)

_PUB = "pk-lf-test-public-secret-123456"
_SEC = "sk-lf-test-secret-key-654321"
_TOKEN = base64.b64encode(f"{_PUB}:{_SEC}".encode("utf-8")).decode("ascii")
_PROMPT_NAME = "waterfall_v2.L1-000.excel_base_brief"


class _FakeResponse:
    def __init__(self, status: int = 200, body: bytes = b"{}") -> None:
        self.status = status
        self._body = body

    def __enter__(self) -> "_FakeResponse":
        return self

    def __exit__(self, exc_type, exc, tb) -> bool:
        return False

    def read(self, limit: int | None = None) -> bytes:
        return self._body if limit is None else self._body[:limit]


def _manifest_json(columns: list[dict], **extra) -> str:
    payload = {"schema_version": "test", "columns": columns}
    payload.update(extra)
    return json.dumps(payload)


def _pending_column(name: str = _PROMPT_NAME, **extra) -> dict:
    col = {
        "field_id": "L1-000",
        "field_name": "Excel Base Brief",
        "langfuse_prompt_name": name,
        "langfuse_required_label": "production",
        "approval_status": "PENDING_5_AGENT_APPROVAL",
        "min_approval_score": 0.9,
    }
    col.update(extra)
    return col


def _approved_column(name: str = _PROMPT_NAME, **extra) -> dict:
    col = _pending_column(name=name, approval_status="APPROVED")
    col.update(extra)
    return col


class PromptApprovalTests(unittest.TestCase):
    def setUp(self) -> None:
        self._saved_env = {key: os.environ.get(key) for key in _ENV_KEYS}
        for key in _ENV_KEYS:
            os.environ.pop(key, None)
        self._live_patcher = patch("search_silo.http.no_redirect_urlopen")
        self.mock_open = self._live_patcher.start()

    def tearDown(self) -> None:
        self._live_patcher.stop()
        for key, value in self._saved_env.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value

    def _set_live_env(self, host: str = "https://cloud.langfuse.com") -> None:
        os.environ["LANGFUSE_HOST"] = host
        os.environ["LANGFUSE_PUBLIC_KEY"] = _PUB
        os.environ["LANGFUSE_SECRET_KEY"] = _SEC

    def _write_manifest(self, tmpdir: str, content: str, env_name: str = "PROMPT_APPROVAL_MANIFEST") -> Path:
        path = Path(tmpdir) / "manifest.json"
        path.write_text(content, encoding="utf-8")
        os.environ[env_name] = str(path)
        return path

    def _assert_no_secrets(self, result: dict) -> None:
        blob = json.dumps(result)
        for secret in (_PUB, _SEC, _TOKEN, "user:pass"):
            self.assertNotIn(secret, blob)

    # 1) Unconfigured advisory mode
    def test_unconfigured_advisory_not_blocked(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            os.environ["PROMPT_APPROVAL_MANIFEST"] = str(Path(tmpdir) / "missing.json")
            result = prompt_approval.evaluate_generation_approval()

        self.assertEqual(result["mode"], "advisory")
        self.assertIs(result["approved"], False)
        self.assertIs(result["blocked"], False)
        self.assertEqual(result["status"], "unconfigured")
        self.assertEqual(result["source"], "unconfigured")
        self.assertEqual(result["prompts"], [])
        self.assertIsInstance(result["summary"], str)
        self.assertTrue(result["summary"])
        json.dumps(result)
        self.mock_open.assert_not_called()

    # 2) Manifest fallback, pending vs approved
    def test_manifest_fallback_pending_then_approved(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            self._write_manifest(tmpdir, _manifest_json([_pending_column()]))
            pending = prompt_approval.evaluate_generation_approval()

            self.assertEqual(pending["source"], "manifest")
            self.assertEqual(pending["mode"], "advisory")
            self.assertIs(pending["approved"], False)
            self.assertIs(pending["blocked"], False)
            self.assertEqual(pending["status"], "unapproved")
            self.assertEqual(len(pending["prompts"]), 1)
            self.assertEqual(pending["prompts"][0]["name"], _PROMPT_NAME)
            self.assertEqual(pending["prompts"][0]["approval_status"], "PENDING_5_AGENT_APPROVAL")
            self.mock_open.assert_not_called()

            self._write_manifest(tmpdir, _manifest_json([_approved_column()]))
            approved = prompt_approval.evaluate_generation_approval(strict=True)

            self.assertEqual(approved["source"], "manifest")
            self.assertEqual(approved["mode"], "strict")
            self.assertIs(approved["approved"], True)
            self.assertIs(approved["blocked"], False)
            self.assertEqual(approved["status"], "approved")
            self.assertEqual(approved["prompts"][0]["status"], "approved")
            self.mock_open.assert_not_called()

    def test_default_repo_manifest_is_used_when_no_override(self) -> None:
        self.assertTrue(prompt_approval.DEFAULT_MANIFEST_PATH.is_file())
        result = prompt_approval.evaluate_generation_approval()
        self.assertEqual(result["source"], "manifest")
        self.assertEqual(result["mode"], "advisory")
        self.assertIs(result["approved"], False)
        self.assertIs(result["blocked"], False)
        self.assertEqual(result["status"], "unapproved")
        self.assertGreaterEqual(len(result["prompts"]), 1)
        self.mock_open.assert_not_called()

    def test_manifest_override_alias_env(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            self._write_manifest(
                tmpdir,
                _manifest_json([_approved_column()]),
                env_name="WATERFALL_PROMPT_APPROVAL_MANIFEST",
            )
            result = prompt_approval.evaluate_generation_approval()
        self.assertEqual(result["source"], "manifest")
        self.assertIs(result["approved"], True)

    def test_manifest_approved_flag_and_no_columns(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            self._write_manifest(tmpdir, _manifest_json([{"langfuse_prompt_name": _PROMPT_NAME, "approved": True}]))
            flagged = prompt_approval.evaluate_generation_approval()
            self.assertIs(flagged["approved"], True)
            self.assertEqual(flagged["status"], "approved")

            self._write_manifest(tmpdir, _manifest_json([]))
            empty = prompt_approval.evaluate_generation_approval()
            self.assertEqual(empty["source"], "manifest")
            self.assertIs(empty["approved"], False)
            self.assertIs(empty["blocked"], False)
            self.assertEqual(empty["status"], "unconfigured")
            self.assertEqual(empty["prompts"], [])
            self.mock_open.assert_not_called()

    def test_manifest_mixed_prompts_aggregate_unapproved(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            self._write_manifest(
                tmpdir,
                _manifest_json(
                    [
                        _approved_column("waterfall_v2.L1-001.ok"),
                        _pending_column("waterfall_v2.L1-002.pending"),
                    ]
                ),
            )
            result = prompt_approval.evaluate_generation_approval()
        self.assertEqual(result["source"], "manifest")
        self.assertIs(result["approved"], False)
        self.assertEqual(result["status"], "unapproved")
        self.assertEqual(len(result["prompts"]), 2)

    # 3) Strict mode
    def test_strict_mode_blocks_when_unapproved(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            self._write_manifest(tmpdir, _manifest_json([_pending_column()]))

            explicit = prompt_approval.evaluate_generation_approval(strict=True)
            self.assertEqual(explicit["mode"], "strict")
            self.assertIs(explicit["approved"], False)
            self.assertIs(explicit["blocked"], True)
            self.assertTrue(explicit["summary"].startswith("Strict mode blocked generation:"))

            for truthy in ("1", "true", "TRUE", "yes", "on"):
                os.environ["PROMPT_APPROVAL_STRICT"] = truthy
                from_env = prompt_approval.evaluate_generation_approval(strict=None)
                self.assertEqual(from_env["mode"], "strict")
                self.assertIs(from_env["blocked"], True)

            os.environ["PROMPT_APPROVAL_STRICT"] = "1"
            overridden = prompt_approval.evaluate_generation_approval(strict=False)
            self.assertEqual(overridden["mode"], "advisory")
            self.assertIs(overridden["blocked"], False)

            os.environ["PROMPT_APPROVAL_STRICT"] = "0"
            not_strict = prompt_approval.evaluate_generation_approval(strict=None)
            self.assertEqual(not_strict["mode"], "advisory")
            self.assertIs(not_strict["blocked"], False)

    def test_strict_mode_blocks_when_unconfigured(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            os.environ["PROMPT_APPROVAL_MANIFEST"] = str(Path(tmpdir) / "missing.json")
            result = prompt_approval.evaluate_generation_approval(strict=True)
        self.assertEqual(result["mode"], "strict")
        self.assertIs(result["approved"], False)
        self.assertIs(result["blocked"], True)
        self.assertEqual(result["status"], "unconfigured")
        self.mock_open.assert_not_called()

    # 4) Live Langfuse (mocked, zero paid/network calls)
    def test_langfuse_live_approved_and_unapproved_mocked(self) -> None:
        self._set_live_env()
        with tempfile.TemporaryDirectory() as tmpdir:
            os.environ["PROMPT_APPROVAL_MANIFEST"] = str(Path(tmpdir) / "missing.json")

            approved_body = json.dumps(
                {
                    "labels": ["staging", "production"],
                    "version": 3,
                    "config": {"approval_score": 0.95, "min_approval_score": 0.9},
                }
            ).encode("utf-8")
            self.mock_open.return_value = _FakeResponse(200, approved_body)

            approved = prompt_approval.evaluate_generation_approval(
                prompt_names=[_PROMPT_NAME], strict=True
            )

            self.assertEqual(approved["source"], "langfuse")
            self.assertEqual(approved["mode"], "strict")
            self.assertIs(approved["approved"], True)
            self.assertIs(approved["blocked"], False)
            self.assertEqual(approved["status"], "approved")
            entry = approved["prompts"][0]
            self.assertEqual(entry["name"], _PROMPT_NAME)
            self.assertEqual(entry["version"], 3)
            self.assertEqual(entry["labels"], ["staging", "production"])
            self.assertAlmostEqual(entry["approval_score"], 0.95)

            call_args = self.mock_open.call_args
            req = call_args.args[0]
            self.assertEqual(
                req.full_url,
                f"https://cloud.langfuse.com/api/public/v2/prompts/{_PROMPT_NAME}?label=production",
            )
            self.assertEqual(req.get_method(), "GET")
            self.assertEqual(req.get_header("Authorization"), f"Basic {_TOKEN}")
            self.assertLessEqual(call_args.kwargs["timeout"], 30.0)
            self._assert_no_secrets(approved)

            # Missing production label -> unapproved (404/staging-only).
            unapproved_body = json.dumps({"labels": ["staging"], "version": 4}).encode("utf-8")
            self.mock_open.return_value = _FakeResponse(200, unapproved_body)
            unapproved = prompt_approval.evaluate_generation_approval(
                prompt_names=[_PROMPT_NAME], strict=True
            )
            self.assertEqual(unapproved["source"], "langfuse")
            self.assertIs(unapproved["approved"], False)
            self.assertIs(unapproved["blocked"], True)
            self.assertEqual(unapproved["status"], "unapproved")

            # Production label but approval_score below threshold -> unapproved.
            low_score_body = json.dumps(
                {
                    "labels": ["production"],
                    "version": 5,
                    "config": {"approval_score": 0.5, "min_approval_score": 0.9},
                }
            ).encode("utf-8")
            self.mock_open.return_value = _FakeResponse(200, low_score_body)
            low_score = prompt_approval.evaluate_generation_approval(
                prompt_names=[_PROMPT_NAME]
            )
            self.assertIs(low_score["approved"], False)
            self.assertEqual(low_score["status"], "unapproved")
            self.assertIn("below min_approval_score", low_score["prompts"][0]["detail"])

            # Production label with no score metadata -> approved.
            no_score_body = json.dumps({"labels": ["PRODUCTION"], "version": 6}).encode("utf-8")
            self.mock_open.return_value = _FakeResponse(200, no_score_body)
            no_score = prompt_approval.evaluate_generation_approval(prompt_names=_PROMPT_NAME)
            self.assertIs(no_score["approved"], True)
            self.assertEqual(no_score["status"], "approved")

            # Requests use quoted prompt names.
            self.mock_open.return_value = _FakeResponse(200, no_score_body)
            prompt_approval.evaluate_generation_approval(prompt_names="a/b c")
            quoted_req = self.mock_open.call_args.args[0]
            self.assertIn("/api/public/v2/prompts/a%2Fb%20c?label=production", quoted_req.full_url)

    def test_langfuse_404_is_unapproved_and_500_is_unknown(self) -> None:
        self._set_live_env()
        with tempfile.TemporaryDirectory() as tmpdir:
            os.environ["PROMPT_APPROVAL_MANIFEST"] = str(Path(tmpdir) / "missing.json")

            # HTTPError 404 -> definitive unapproved.
            self.mock_open.side_effect = urllib.error.HTTPError(
                "https://cloud.langfuse.com/api/public/v2/prompts/x",
                404,
                "Not Found",
                {},
                None,
            )
            not_found = prompt_approval.evaluate_generation_approval(
                prompt_names=[_PROMPT_NAME], strict=True
            )
            self.assertEqual(not_found["source"], "langfuse")
            self.assertEqual(not_found["status"], "unapproved")
            self.assertIs(not_found["approved"], False)
            self.assertIs(not_found["blocked"], True)

            # Fake non-2xx 404 response is also unapproved.
            self.mock_open.side_effect = None
            self.mock_open.return_value = _FakeResponse(404, b"{}")
            not_found_resp = prompt_approval.evaluate_generation_approval(
                prompt_names=[_PROMPT_NAME]
            )
            self.assertEqual(not_found_resp["status"], "unapproved")

            # HTTP 500 -> unknown, advisory does not block.
            self.mock_open.side_effect = urllib.error.HTTPError(
                "https://cloud.langfuse.com/api/public/v2/prompts/x",
                500,
                "Server Error",
                {},
                None,
            )
            server_err = prompt_approval.evaluate_generation_approval(
                prompt_names=[_PROMPT_NAME]
            )
            self.assertEqual(server_err["source"], "langfuse")
            self.assertEqual(server_err["status"], "unknown")
            self.assertIs(server_err["approved"], False)
            self.assertIs(server_err["blocked"], False)

    # 5) No network when unconfigured / credentials partial / untrusted URL
    def test_no_network_on_unconfigured_or_untrusted_host(self) -> None:
        os.environ["SEARCH_SILO_ENV"] = "production"
        untrusted_hosts = (
            "https://evil.attacker.example",
            "http://169.254.169.254",
            "http://127.0.0.1:8080",
            "https://user:pass@cloud.langfuse.com",
            "file:///etc/passwd",
            "https://cloud.langfuse.com?token=abc",
        )
        with tempfile.TemporaryDirectory() as tmpdir:
            os.environ["PROMPT_APPROVAL_MANIFEST"] = str(Path(tmpdir) / "missing.json")
            for host in untrusted_hosts:
                with self.subTest(host=host):
                    self._set_live_env(host)
                    advisory = prompt_approval.evaluate_generation_approval(
                        prompt_names=[_PROMPT_NAME]
                    )
                    self.assertEqual(advisory["mode"], "advisory")
                    self.assertEqual(advisory["source"], "unconfigured")
                    self.assertEqual(advisory["status"], "unknown")
                    self.assertIs(advisory["approved"], False)
                    self.assertIs(advisory["blocked"], False)
                    self._assert_no_secrets(advisory)

                    blocked = prompt_approval.evaluate_generation_approval(
                        prompt_names=[_PROMPT_NAME], strict=True
                    )
                    self.assertIs(blocked["blocked"], True)
            self.mock_open.assert_not_called()

            # Partial credentials -> no network.
            for key in ("LANGFUSE_HOST", "LANGFUSE_PUBLIC_KEY", "LANGFUSE_SECRET_KEY"):
                os.environ.pop(key, None)
            os.environ["LANGFUSE_HOST"] = "https://cloud.langfuse.com"
            os.environ["LANGFUSE_PUBLIC_KEY"] = _PUB
            partial = prompt_approval.evaluate_generation_approval()
            self.assertEqual(partial["status"], "unconfigured")
            self.assertIs(partial["blocked"], False)
            self.mock_open.assert_not_called()

    # 6) Bad JSON / missing file / live failures never crash
    def test_no_crash_bad_json_and_missing_file(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            path = Path(tmpdir) / "bad.json"
            path.write_text("{not valid json", encoding="utf-8")
            os.environ["PROMPT_APPROVAL_MANIFEST"] = str(path)
            bad = prompt_approval.evaluate_generation_approval()
            self.assertEqual(bad["source"], "unconfigured")
            self.assertEqual(bad["status"], "unknown")
            self.assertIs(bad["approved"], False)
            self.assertIs(bad["blocked"], False)
            self.assertTrue(bad["summary"])

            bad_strict = prompt_approval.evaluate_generation_approval(strict=True)
            self.assertIs(bad_strict["blocked"], True)

            # Non-dict and missing/non-list columns JSON are invalid.
            for text in ("[]", "{}", "null", json.dumps({"schema_version": "test"}),
                         json.dumps({"schema_version": "test", "columns": "nope"})):
                self._write_manifest(tmpdir, text)
                res = prompt_approval.evaluate_generation_approval()
                self.assertIs(res["blocked"], False)
                self.assertEqual(res["source"], "unconfigured")
                self.assertEqual(res["status"], "unknown")

            os.environ["PROMPT_APPROVAL_MANIFEST"] = str(Path(tmpdir) / "does_not_exist.json")
            missing = prompt_approval.evaluate_generation_approval(prompt_names=[_PROMPT_NAME])
            self.assertEqual(missing["source"], "unconfigured")
            self.assertEqual(missing["status"], "unconfigured")
            self.assertIs(missing["blocked"], False)
            self.assertEqual(len(missing["prompts"]), 1)
            self.assertEqual(missing["prompts"][0]["status"], "unknown")
            self.mock_open.assert_not_called()

    def test_live_transport_and_auth_failures_do_not_crash_or_leak(self) -> None:
        self._set_live_env()
        with tempfile.TemporaryDirectory() as tmpdir:
            os.environ["PROMPT_APPROVAL_MANIFEST"] = str(Path(tmpdir) / "missing.json")

            # Transport failure with secrets in exception text -> scrubbed, advisory not blocked.
            self.mock_open.side_effect = OSError(f"connect failed {_PUB} {_SEC} {_TOKEN}")
            err = prompt_approval.evaluate_generation_approval(
                prompt_names=[_PROMPT_NAME], strict=False
            )
            self.assertEqual(err["source"], "langfuse")
            self.assertEqual(err["status"], "unknown")
            self.assertIs(err["approved"], False)
            self.assertIs(err["blocked"], False)
            self._assert_no_secrets(err)

            # Fatal 401 aborts remaining prompts and blocks in strict mode when no manifest.
            self.mock_open.reset_mock()
            self.mock_open.side_effect = urllib.error.HTTPError(
                "https://cloud.langfuse.com/api/public/v2/prompts/p1",
                401,
                "Unauthorized",
                {},
                None,
            )
            aborted = prompt_approval.evaluate_generation_approval(
                prompt_names=["p-one", "p-two"], strict=True
            )
            self.assertEqual(self.mock_open.call_count, 1)
            self.assertEqual(aborted["source"], "langfuse")
            self.assertEqual(aborted["status"], "unknown")
            self.assertIs(aborted["blocked"], True)
            self.assertEqual(len(aborted["prompts"]), 2)
            self.assertEqual(aborted["prompts"][1]["status"], "unknown")
            self.assertIn("aborted after auth_or_redirect_error", aborted["prompts"][1]["detail"])
            self._assert_no_secrets(aborted)

            # 3xx redirect status treated as fatal redirect error.
            self.mock_open.reset_mock()
            self.mock_open.side_effect = None
            self.mock_open.return_value = _FakeResponse(302, b"")
            redirected = prompt_approval.evaluate_generation_approval(
                prompt_names=["p-one", "p-two"]
            )
            self.assertEqual(self.mock_open.call_count, 1)
            self.assertIn("aborted after auth_or_redirect_error", redirected["prompts"][1]["detail"])

            # Invalid JSON body -> unknown, no crash.
            self.mock_open.return_value = _FakeResponse(200, b"not-json")
            invalid_json = prompt_approval.evaluate_generation_approval(prompt_names=["p1"])
            self.assertEqual(invalid_json["status"], "unknown")
            self.assertEqual(invalid_json["source"], "langfuse")
            self.assertIn("invalid JSON", invalid_json["prompts"][0]["detail"])

            # Non-dict JSON payload -> unknown, no crash.
            self.mock_open.return_value = _FakeResponse(200, b"[1, 2, 3]")
            non_dict = prompt_approval.evaluate_generation_approval(prompt_names=["p1"])
            self.assertEqual(non_dict["status"], "unknown")

            # Fatal live error falls back to a usable manifest.
            self._write_manifest(tmpdir, _manifest_json([_pending_column()]))
            self.mock_open.side_effect = urllib.error.HTTPError(
                "https://cloud.langfuse.com/api/public/v2/prompts/x",
                403,
                "Forbidden",
                {},
                None,
            )
            fallback = prompt_approval.evaluate_generation_approval(strict=False)
            self.assertEqual(fallback["source"], "manifest")
            self.assertEqual(fallback["status"], "unapproved")
            self.assertIs(fallback["approved"], False)
            self.assertIs(fallback["blocked"], False)
            self.assertIn("fell back to approval manifest", fallback["summary"])

    def test_untrusted_host_falls_back_to_usable_manifest(self) -> None:
        self._set_live_env("https://evil.attacker.example")
        with tempfile.TemporaryDirectory() as tmpdir:
            self._write_manifest(tmpdir, _manifest_json([_pending_column()]))
            result = prompt_approval.evaluate_generation_approval()
        self.assertEqual(result["source"], "manifest")
        self.assertEqual(result["status"], "unapproved")
        self.assertIs(result["blocked"], False)
        self.assertIn("Langfuse host rejected; fell back to approval manifest.", result["summary"])
        self._assert_no_secrets(result)
        self.mock_open.assert_not_called()

    # 7) Prompt-name normalization / filtering
    def test_prompt_names_dedupe_and_unknown_manifest_name(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            self._write_manifest(tmpdir, _manifest_json([_approved_column("p1")]))
            deduped = prompt_approval.evaluate_generation_approval(prompt_names=" p1, p1 , p2,p1")
            self.assertEqual([p["name"] for p in deduped["prompts"]], ["p1", "p2"])
            self.assertEqual(deduped["status"], "unknown")
            self.assertIs(deduped["approved"], False)
            self.assertEqual(deduped["prompts"][1]["detail"], "not listed in approval manifest")

            empty = prompt_approval.evaluate_generation_approval(prompt_names=[])
            self.assertEqual(empty["prompts"], [])
            self.assertIs(empty["blocked"], False)
            self.mock_open.assert_not_called()

    def test_timeout_env_bounds(self) -> None:
        self.assertEqual(prompt_approval._timeout(), 3.0)
        os.environ["PROMPT_APPROVAL_TIMEOUT"] = "1.5"
        self.assertEqual(prompt_approval._timeout(), 1.5)
        os.environ["PROMPT_APPROVAL_TIMEOUT"] = "999"
        self.assertEqual(prompt_approval._timeout(), 3.0)
        os.environ["PROMPT_APPROVAL_TIMEOUT"] = "-1"
        self.assertEqual(prompt_approval._timeout(), 3.0)
        os.environ["PROMPT_APPROVAL_TIMEOUT"] = "abc"
        self.assertEqual(prompt_approval._timeout(), 3.0)

    def test_scrub_uses_http_redact(self) -> None:
        self.assertEqual(http.redact("Bearer abcdefghijklmnop").startswith("Bearer ***"), True)
        self.assertNotIn(_SEC, prompt_approval._scrub(f"error {_SEC}", (_SEC,)))


if __name__ == "__main__":
    unittest.main()
