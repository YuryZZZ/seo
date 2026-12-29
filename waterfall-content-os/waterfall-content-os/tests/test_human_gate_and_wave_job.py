#!/usr/bin/env python3
"""Unit tests for W4 (ledger-verified human review pre-publish gate),
W7 (wave orchestrator audience & --no-defer-media flag), and
W13-xlsx (XLSX decompression bomb & XXE/DTD guards).
"""
from __future__ import annotations

import base64
import importlib.util
import io
import json
import os
import sys
import unittest
import urllib.parse
import zipfile
from pathlib import Path
from typing import Any
from unittest import mock

SCRIPTS_DIR = Path(__file__).resolve().parent.parent / "scripts"


def _load_script(name: str) -> Any:
    path = SCRIPTS_DIR / name
    spec = importlib.util.spec_from_file_location(f"test_mod_{path.stem}", str(path))
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = mod
    spec.loader.exec_module(mod)
    return mod


def _clean_html_and_markdown(keyword: str = "cloud finops governance") -> tuple[str, str]:
    html = (
        "<!DOCTYPE html><html lang='en'><head>"
        f"<title>{keyword} guide</title>"
        "<meta name='description' content='Actionable cloud finops governance checklist for engineering teams.'>"
        "<link rel='canonical' href='https://proof.cloudfinops.example/cloud-finops-governance'>"
        "<meta property='og:title' content='Cloud FinOps Governance Guide'>"
        "<meta property='og:description' content='Actionable guide for engineering teams.'>"
        "<meta name='twitter:card' content='summary_large_image'>"
        "<script type='application/ld+json'>{\"@context\":\"https://schema.org\",\"@type\":\"Article\"}</script>"
        "</head><body>"
        f"<h1>{keyword}</h1>"
        "<p>Clear engineering governance keeps cloud spend predictable across multi-account environments.</p>"
        "</body></html>"
    )
    markdown = (
        f"# {keyword}\n\n"
        "Engineering teams use structured cloud finops governance policies to track unit economics, "
        "enforce tagging compliance across accounts, eliminate idle compute waste, and review commitment "
        "coverage weekly with clear ownership across finance and platform operations."
    )
    return html, markdown


def _make_zip_bytes(entries: dict[str, bytes]) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for name, data in entries.items():
            zf.writestr(name, data)
    return buf.getvalue()


class TestW4HardenedHumanGate(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.assembler = _load_script("assemble_masterpiece_deliverable.py")

    def test_rejects_raw_self_asserted_approved_by_when_ledger_active(self) -> None:
        html, md = _clean_html_and_markdown()
        for kwargs in (
            {"ledger_records": []},
            {"lookup_approval": lambda _aid: None},
            {"require_ledger": True},
            {"require_verified_approval": True},
        ):
            gate = self.assembler.run_pre_publish_gate(
                html,
                md,
                primary_keyword="cloud finops governance",
                human_review={"approved_by": "self-asserted-user", "approved_at": "2026-12-28T10:00:00Z"},
                **kwargs,
            )
            self.assertFalse(gate["ready_to_publish"], f"Should block for {kwargs}")
            self.assertEqual(gate["publish_status"], "AWAITING_HUMAN_REVIEW")
            self.assertFalse(gate["human_review"]["approved"])
            self.assertTrue(
                any("approval_id" in b for b in gate["blockers"]),
                f"Expected approval_id blocker in {gate['blockers']}",
            )

    def test_accepts_verified_approval_via_ledger_records(self) -> None:
        html, md = _clean_html_and_markdown()
        digest = self.assembler.compute_content_sha256(html, md)
        ledger = [
            {
                "approval_id": "hr-w4-001",
                "target_ref": "page/cloud-finops",
                "content_sha256": digest,
                "human_review": {
                    "approved_by": "yury@example.com",
                    "approved_at": "2026-12-28T10:15:00Z",
                },
            }
        ]
        gate = self.assembler.run_pre_publish_gate(
            html,
            md,
            primary_keyword="cloud finops governance",
            human_review={"approval_id": "hr-w4-001"},
            target_ref="page/cloud-finops",
            content_sha256=digest,
            ledger_records=ledger,
        )
        self.assertTrue(gate["ready_to_publish"], gate["blockers"])
        self.assertEqual(gate["publish_status"], "APPROVED_FOR_PUBLISH")
        self.assertTrue(gate["human_review"]["approved"])
        self.assertTrue(gate["human_review"]["ledger_verified"])
        self.assertEqual(gate["human_review"]["approval_id"], "hr-w4-001")
        self.assertEqual(gate["human_review"]["approved_by"], "yury@example.com")
        self.assertEqual(gate["human_review"]["target_ref"], "page/cloud-finops")
        self.assertEqual(gate["human_review"]["content_sha256"], digest)

    def test_accepts_verified_approval_via_lookup_callback_and_blocks_missing(self) -> None:
        html, md = _clean_html_and_markdown()
        digest = self.assembler.compute_content_sha256(html, md)
        record = {
            "approval_id": "hr-lookup-1",
            "target_ref": "site/landing-a",
            "content_sha256": digest,
            "approved_by": "alice@example.com",
            "approved_at": "2026-12-28T11:00:00Z",
        }

        def lookup_1arg(aid: str) -> dict[str, Any] | None:
            return record if aid == "hr-lookup-1" else None

        gate_ok = self.assembler.run_pre_publish_gate(
            html,
            md,
            primary_keyword="cloud finops governance",
            human_review={"approval_id": "hr-lookup-1", "target_ref": "site/landing-a"},
            lookup_approval=lookup_1arg,
        )
        self.assertTrue(gate_ok["ready_to_publish"], gate_ok["blockers"])

        gate_missing = self.assembler.run_pre_publish_gate(
            html,
            md,
            primary_keyword="cloud finops governance",
            human_review={"approval_id": "hr-unknown", "target_ref": "site/landing-a"},
            lookup_approval=lookup_1arg,
        )
        self.assertFalse(gate_missing["ready_to_publish"])
        self.assertTrue(any("not found" in b for b in gate_missing["blockers"]))

    def test_rejects_target_ref_and_content_sha256_mismatches(self) -> None:
        html, md = _clean_html_and_markdown()
        digest = self.assembler.compute_content_sha256(html, md)
        ledger = [
            {
                "approval_id": "hr-bind-1",
                "target_ref": "page/alpha",
                "content_sha256": digest,
                "approved_by": "reviewer@example.com",
                "approved_at": "2026-12-28T11:30:00Z",
            }
        ]

        # target_ref mismatch
        gate_target = self.assembler.run_pre_publish_gate(
            html,
            md,
            primary_keyword="cloud finops governance",
            human_review={"approval_id": "hr-bind-1"},
            target_ref="page/beta",
            ledger_records=ledger,
        )
        self.assertFalse(gate_target["ready_to_publish"])
        self.assertTrue(any("target_ref mismatch" in b for b in gate_target["blockers"]))

        # Content modified after approval -> computed sha256 diverges
        tampered_md = md + " Extra unapproved sentence."
        gate_tampered = self.assembler.run_pre_publish_gate(
            html,
            tampered_md,
            primary_keyword="cloud finops governance",
            human_review={"approval_id": "hr-bind-1"},
            target_ref="page/alpha",
            ledger_records=ledger,
        )
        self.assertFalse(gate_tampered["ready_to_publish"])
        self.assertTrue(any("content_sha256" in b for b in gate_tampered["blockers"]))

        # Explicit mismatched content_sha256
        gate_bad_hash = self.assembler.run_pre_publish_gate(
            html,
            md,
            primary_keyword="cloud finops governance",
            human_review={"approval_id": "hr-bind-1"},
            target_ref="page/alpha",
            content_sha256="0" * 64,
            ledger_records=ledger,
        )
        self.assertFalse(gate_bad_hash["ready_to_publish"])
        self.assertTrue(any("content_sha256" in b for b in gate_bad_hash["blockers"]))

    def test_rejects_spoofed_approver_revoked_and_unbound_records(self) -> None:
        html, md = _clean_html_and_markdown()
        digest = self.assembler.compute_content_sha256(html, md)
        ledger = [
            {
                "approval_id": "hr-valid",
                "target_ref": "page/alpha",
                "content_sha256": digest,
                "approved_by": "real-human@example.com",
                "approved_at": "2026-12-28T11:30:00Z",
            },
            {
                "approval_id": "hr-revoked",
                "target_ref": "page/alpha",
                "content_sha256": digest,
                "approved_by": "real-human@example.com",
                "approved_at": "2026-12-28T11:30:00Z",
                "revoked": True,
            },
            {
                "approval_id": "hr-unbound",
                "approved_by": "real-human@example.com",
                "approved_at": "2026-12-28T11:30:00Z",
            },
        ]

        gate_spoof = self.assembler.run_pre_publish_gate(
            html,
            md,
            primary_keyword="cloud finops governance",
            human_review={"approval_id": "hr-valid", "approved_by": "impostor@example.com"},
            target_ref="page/alpha",
            ledger_records=ledger,
        )
        self.assertFalse(gate_spoof["ready_to_publish"])
        self.assertTrue(any("does not match ledger record" in b for b in gate_spoof["blockers"]))

        gate_revoked = self.assembler.run_pre_publish_gate(
            html,
            md,
            primary_keyword="cloud finops governance",
            human_review={"approval_id": "hr-revoked"},
            target_ref="page/alpha",
            ledger_records=ledger,
        )
        self.assertFalse(gate_revoked["ready_to_publish"])
        self.assertTrue(any("revoked" in b for b in gate_revoked["blockers"]))

        gate_unbound = self.assembler.run_pre_publish_gate(
            html,
            md,
            primary_keyword="cloud finops governance",
            human_review={"approval_id": "hr-unbound"},
            target_ref="page/alpha",
            ledger_records=ledger,
        )
        self.assertFalse(gate_unbound["ready_to_publish"])
        self.assertTrue(any("target_ref" in b for b in gate_unbound["blockers"]))
        self.assertTrue(any("content_sha256" in b for b in gate_unbound["blockers"]))


class TestW7WaveOrchestratorAudienceAndDeferMedia(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.wave = _load_script("run_wave_orchestrator_job.py")

    def test_normalize_audience_derives_origin_without_trailing_slash_or_path(self) -> None:
        self.assertEqual(
            self.wave._normalize_audience("https://WaterFall-V2.europe-west2.run.app/v2/jobs/"),
            "https://waterfall-v2.europe-west2.run.app",
        )
        self.assertEqual(
            self.wave._normalize_audience("https://localhost:8443/prefix?a=1#frag"),
            "https://localhost:8443",
        )
        self.assertEqual(self.wave._normalize_audience(""), "")

    def test_identity_token_uses_base_url_audience_ignoring_drifting_env(self) -> None:
        captured_urls: list[str] = []

        class _FakeResp(io.BytesIO):
            def __enter__(self):
                return self

            def __exit__(self, *args):
                return False

        def _fake_urlopen(req, timeout=None):
            captured_urls.append(req.full_url)
            return _FakeResp(b"eyJ.fake.jwt")

        self.wave._TOKEN_CACHE.clear()
        with mock.patch.dict(
            os.environ,
            {
                "SEO_WATERFALL_V2_URL": "https://stale-env.example.run.app/",
                "CLOUD_RUN_JOB": "waterfall-wave-job",
                "WATERFALL_AUTH_TOKEN": "",
            },
            clear=False,
        ):
            with mock.patch("urllib.request.urlopen", side_effect=_fake_urlopen):
                tok = self.wave._identity_token(base_url="https://Custom-Target.run.app:8443/v2/")

        self.assertEqual(tok, "eyJ.fake.jwt")
        self.assertEqual(len(captured_urls), 1)
        qs = urllib.parse.parse_qs(urllib.parse.urlsplit(captured_urls[0]).query)
        self.assertEqual(qs.get("audience"), ["https://custom-target.run.app:8443"])
        self.wave._TOKEN_CACHE.clear()

    def test_defer_media_boolean_optional_action_and_main_forwarding(self) -> None:
        parser = self.wave.build_parser()
        args_default = parser.parse_args(["--job-id", "j1", "--keyword", "kw"])
        self.assertTrue(args_default.defer_media)

        args_true = parser.parse_args(["--job-id", "j1", "--keyword", "kw", "--defer-media"])
        self.assertTrue(args_true.defer_media)

        args_false = parser.parse_args(["--job-id", "j1", "--keyword", "kw", "--no-defer-media"])
        self.assertFalse(args_false.defer_media)

        captured_kwargs: dict[str, Any] = {}

        def _fake_run_wave_job(base_url, intake, **kwargs):
            captured_kwargs["base_url"] = base_url
            captured_kwargs["intake"] = intake
            captured_kwargs.update(kwargs)
            return {"stage_status": "PASS"}

        with mock.patch.object(self.wave, "run_wave_job", side_effect=_fake_run_wave_job):
            rc = self.wave.main(
                [
                    "--base-url",
                    "https://svc.run.app/",
                    "--gcs-bucket",
                    "test-bucket",
                    "--job-id",
                    "job-42",
                    "--keyword",
                    "cloud finops",
                    "--no-defer-media",
                ]
            )
        self.assertEqual(rc, 0)
        self.assertFalse(captured_kwargs["defer_media"])


class TestW13XlsxDecompressionAndXxeGuards(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.excel = _load_script("excel_batch_runner.py")

    def test_valid_xlsx_roundtrip_still_succeeds(self) -> None:
        xlsx_bytes = self.excel.write_xlsx_workbook(
            [["keyword", "location"], ["cloud finops", "United Kingdom"]]
        )
        rows = self.excel.read_xlsx_rows(xlsx_bytes)
        self.assertEqual(rows, [["keyword", "location"], ["cloud finops", "United Kingdom"]])

    def test_rejects_oversized_compressed_xlsx_and_base64(self) -> None:
        with mock.patch.object(self.excel, "MAX_XLSX_COMPRESSED_BYTES", 512):
            with self.assertRaises(ValueError) as ctx:
                self.excel.read_xlsx_rows(b"PK\x03\x04" + b"A" * 600)
            self.assertIn("compressed", str(ctx.exception).lower())

            oversized_b64 = base64.b64encode(b"A" * 700).decode("ascii")
            with self.assertRaises(ValueError) as ctx_b64:
                self.excel._decode_xlsx_base64(oversized_b64)
            self.assertIn("compressed", str(ctx_b64.exception).lower())

    def test_rejects_excessive_zip_entry_count(self) -> None:
        entries = {f"extra/item_{i}.txt": b"ok" for i in range(12)}
        entries["xl/worksheets/sheet1.xml"] = (
            b'<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"><sheetData/></worksheet>'
        )
        bomb_zip = _make_zip_bytes(entries)
        with mock.patch.object(self.excel, "MAX_XLSX_ZIP_ENTRIES", 5):
            with self.assertRaises(ValueError) as ctx:
                self.excel.read_xlsx_rows(bomb_zip)
            self.assertIn("entry count", str(ctx.exception).lower())

    def test_rejects_total_uncompressed_size_bomb(self) -> None:
        big_xml = (
            b'<?xml version="1.0"?>'
            b'<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
            b"<sheetData>"
            + b" " * (150 * 1024)
            + b"</sheetData></worksheet>"
        )
        bomb_zip = _make_zip_bytes({"xl/worksheets/sheet1.xml": big_xml})
        self.assertLess(len(bomb_zip), 10 * 1024)
        with mock.patch.object(self.excel, "MAX_XLSX_TOTAL_UNCOMPRESSED_BYTES", 64 * 1024):
            with self.assertRaises(ValueError) as ctx:
                self.excel.read_xlsx_rows(bomb_zip)
            self.assertIn("uncompressed", str(ctx.exception).lower())

    def test_rejects_per_member_uncompressed_limit(self) -> None:
        big_xml = (
            b'<?xml version="1.0"?>'
            b'<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
            b"<sheetData>"
            + b" " * 16384
            + b"</sheetData></worksheet>"
        )
        xlsx_zip = _make_zip_bytes({"xl/worksheets/sheet1.xml": big_xml})
        with mock.patch.object(self.excel, "MAX_XLSX_MEMBER_BYTES", 4096):
            with self.assertRaises(ValueError) as ctx:
                self.excel.read_xlsx_rows(xlsx_zip)
            self.assertIn("per-member limit", str(ctx.exception).lower())

    def test_rejects_doctype_and_entity_before_elementtree_fromstring(self) -> None:
        xxe_sheet = (
            b'<?xml version="1.0"?>'
            b'<!DOCTYPE foo [<!ENTITY xxe SYSTEM "file:///etc/passwd">]>'
            b'<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
            b"<sheetData><row r=\"1\"><c r=\"A1\" t=\"inlineStr\"><is><t>&xxe;</t></is></c></row></sheetData>"
            b"</worksheet>"
        )
        entity_only_sst = (
            b'<?xml version="1.0"?>'
            b'<!ENTITY lol "lol">'
            b'<sst xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"/>'
        )
        valid_sheet = (
            b'<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"><sheetData/></worksheet>'
        )

        zip_xxe = _make_zip_bytes({"xl/worksheets/sheet1.xml": xxe_sheet})
        zip_entity = _make_zip_bytes(
            {"xl/sharedStrings.xml": entity_only_sst, "xl/worksheets/sheet1.xml": valid_sheet}
        )

        with mock.patch.object(self.excel.ET, "fromstring") as mock_fromstring:
            with self.assertRaises(ValueError) as ctx1:
                self.excel.read_xlsx_rows(zip_xxe)
            self.assertIn("DTD/ENTITY", str(ctx1.exception))

            with self.assertRaises(ValueError) as ctx2:
                self.excel.read_xlsx_rows(zip_entity)
            self.assertIn("DTD/ENTITY", str(ctx2.exception))
            mock_fromstring.assert_not_called()


if __name__ == "__main__":
    unittest.main()
