#!/usr/bin/env python3
"""Security & CLI regression tests for W7 (run_wave_orchestrator_job) and W13 (excel_batch_runner)."""
from __future__ import annotations

import importlib.util
import io
import json
import os
import sys
import unittest
import urllib.parse
import zipfile
from pathlib import Path
from unittest import mock

APP_ROOT = Path(__file__).resolve().parents[1]
SCRIPTS_DIR = APP_ROOT / "scripts"


def _load_script(module_name: str, filename: str):
    if str(SCRIPTS_DIR) not in sys.path:
        sys.path.insert(0, str(SCRIPTS_DIR))
    path = SCRIPTS_DIR / filename
    spec = importlib.util.spec_from_file_location(module_name, str(path))
    assert spec is not None and spec.loader is not None, f"Unable to load {path}"
    mod = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = mod
    spec.loader.exec_module(mod)
    return mod


wave_job = _load_script("wf_sec_run_wave_orchestrator_job", "run_wave_orchestrator_job.py")
excel_runner = _load_script("wf_sec_excel_batch_runner", "excel_batch_runner.py")


class _FakeHTTPResponse:
    def __init__(self, body: bytes) -> None:
        self._body = body

    def read(self) -> bytes:
        return self._body

    def __enter__(self) -> _FakeHTTPResponse:
        return self

    def __exit__(self, exc_type, exc, tb) -> None:
        return None


def _build_zip(entries: dict[str, bytes]) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for name, data in entries.items():
            zf.writestr(name, data)
    return buf.getvalue()


class TestW7WaveOrchestratorSecurity(unittest.TestCase):
    """W7: metadata ID-token audience derivation from normalized --base-url and --no-defer-media."""

    def setUp(self) -> None:
        wave_job._TOKEN_CACHE.clear()

    def tearDown(self) -> None:
        wave_job._TOKEN_CACHE.clear()

    def test_audience_matches_normalized_base_url_with_trailing_slash(self) -> None:
        seen_urls: list[str] = []

        def fake_urlopen(req, timeout=5):  # noqa: ANN001, ARG001
            seen_urls.append(req.full_url)
            self.assertEqual(req.get_header("Metadata-flavor"), "Google")
            return _FakeHTTPResponse(b"id-tok-normalized")

        env_patch = {
            "CLOUD_RUN_JOB": "seo-waterfall-wave-driver",
            "SEO_WATERFALL_V2_URL": "https://stale-env-target.run.app/",
            "WATERFALL_AUTH_TOKEN": "",
        }
        with mock.patch.dict(os.environ, env_patch, clear=False), mock.patch.object(
            wave_job.urllib.request, "urlopen", side_effect=fake_urlopen
        ):
            tok = wave_job._identity_token(base_url="https://My-Runner.europe-west2.run.app/v2/extra/")

        self.assertEqual(tok, "id-tok-normalized")
        self.assertEqual(len(seen_urls), 1)
        qs = urllib.parse.parse_qs(urllib.parse.urlsplit(seen_urls[0]).query)
        self.assertEqual(qs["audience"], ["https://my-runner.europe-west2.run.app"])

    def test_main_uses_normalized_base_url_audience_and_no_defer_media(self) -> None:
        meta_audiences: list[str] = []
        api_calls: list[tuple[str, str, dict | None]] = []

        def fake_urlopen(req, timeout=5):  # noqa: ANN001, ARG001
            url = req.full_url
            if url.startswith("http://metadata.google.internal/"):
                qs = urllib.parse.parse_qs(urllib.parse.urlsplit(url).query)
                meta_audiences.extend(qs.get("audience", []))
                return _FakeHTTPResponse(b"meta-jwt-xyz")
            payload = json.loads(req.data.decode("utf-8")) if req.data else None
            api_calls.append((req.get_method(), url, payload))
            if "/v2/jobs/wave-plan" in url:
                return _FakeHTTPResponse(
                    json.dumps({"waves": [{"wave_id": "L1-W01", "stage_level": 1, "field_ids": ["L1-000"]}]}).encode(
                        "utf-8"
                    )
                )
            if "/v2/jobs/run-wave" in url:
                return _FakeHTTPResponse(
                    json.dumps(
                        {"stage_status": "PASS", "completed_columns": ["L1-000"], "row_context": {"L1-000": "ok"}}
                    ).encode("utf-8")
                )
            if "/v2/assemble-deliverable" in url:
                return _FakeHTTPResponse(
                    json.dumps({"summary": {"ok": True}, "gcs_upload": {"status": "dry_run"}}).encode("utf-8")
                )
            raise AssertionError(f"Unexpected URL: {url}")

        env_patch = {
            "K_SERVICE": "seo-waterfall-v2-runner",
            "SEO_WATERFALL_V2_URL": "https://divergent-env.run.app/",
            "WATERFALL_AUTH_TOKEN": "",
        }
        with mock.patch.dict(os.environ, env_patch, clear=False), mock.patch.object(
            wave_job.urllib.request, "urlopen", side_effect=fake_urlopen
        ):
            rc = wave_job.main(
                [
                    "--base-url",
                    "https://override-runner.europe-west2.run.app/",
                    "--gcs-bucket",
                    "isolated-seo-assets",
                    "--job-id",
                    "w7-job-1",
                    "--keyword",
                    "commercial roofing",
                    "--no-defer-media",
                ]
            )

        self.assertEqual(rc, 0)
        self.assertEqual(meta_audiences, ["https://override-runner.europe-west2.run.app"])
        self.assertEqual(api_calls[0][0], "GET")
        self.assertIn("defer_media=false", api_calls[0][1])
        self.assertIsNotNone(api_calls[1][2])
        self.assertFalse(api_calls[1][2]["defer_media"])
        self.assertIsNotNone(api_calls[2][2])
        self.assertFalse(api_calls[2][2]["defer_media"])

    def test_no_defer_media_flag_sets_defer_media_false(self) -> None:
        parser = wave_job.build_parser()
        base = [
            "--base-url",
            "https://runner.europe-west2.run.app/",
            "--gcs-bucket",
            "bucket",
            "--job-id",
            "j1",
            "--keyword",
            "kw",
        ]
        self.assertTrue(parser.parse_args(base).defer_media)
        self.assertTrue(parser.parse_args(base + ["--defer-media"]).defer_media)
        self.assertFalse(parser.parse_args(base + ["--no-defer-media"]).defer_media)


class TestW13ExcelSecurity(unittest.TestCase):
    """W13: XLSX zip-bomb limits and XXE / DTD / ENTITY rejection."""

    def test_oversized_xlsx_zip_entry_rejected(self) -> None:
        payload = (
            b'<?xml version="1.0" encoding="UTF-8"?>'
            b'<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
            b"<!-- " + (b"Z" * (11 * 1024 * 1024)) + b" -->"
            b"<sheetData/></worksheet>"
        )
        bomb = _build_zip({"xl/worksheets/sheet1.xml": payload})
        with self.assertRaisesRegex(ValueError, "per-member|exceeds"):
            excel_runner.read_xlsx_rows(bomb)

    def test_excessive_zip_entries_rejected(self) -> None:
        valid_sheet = (
            b'<?xml version="1.0" encoding="UTF-8"?>'
            b'<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"><sheetData/></worksheet>'
        )
        entries = {f"xl/junk/{i}.txt": b"x" for i in range(60)}
        entries["xl/worksheets/sheet1.xml"] = valid_sheet
        archive = _build_zip(entries)
        with mock.patch.object(excel_runner, "MAX_XLSX_ZIP_ENTRIES", 50):
            with self.assertRaisesRegex(ValueError, "entry count|exceeds"):
                excel_runner.read_xlsx_rows(archive)

    def test_cumulative_total_decompressed_size_rejected(self) -> None:
        shared_xml = (
            b'<?xml version="1.0" encoding="UTF-8"?>'
            b'<sst xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
            b"<si><t>" + (b"a" * 800) + b"</t></si></sst>"
        )
        sheet_xml = (
            b'<?xml version="1.0" encoding="UTF-8"?>'
            b'<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
            b'<sheetData><row r="1"><c r="A1" t="s"><v>0</v></c></row></sheetData>'
            b"<!-- " + (b"b" * 800) + b" -->"
            b"</worksheet>"
        )
        archive = _build_zip(
            {
                "xl/sharedStrings.xml": shared_xml,
                "xl/worksheets/sheet1.xml": sheet_xml,
            }
        )
        with mock.patch.object(excel_runner, "MAX_XLSX_TOTAL_UNCOMPRESSED_BYTES", 1024):
            with self.assertRaisesRegex(ValueError, "exceeds limit|total"):
                excel_runner.read_xlsx_rows(archive)

    def test_doctype_and_entity_xml_rejected_before_parsing(self) -> None:
        xxe_sheet = (
            b'<?xml version="1.0" encoding="UTF-8"?>'
            b'<!DOCTYPE worksheet [<!ENTITY secret SYSTEM "file:///etc/passwd">]>'
            b'<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
            b'<sheetData><row r="1"><c r="A1" t="inlineStr"><is><t>&secret;</t></is></c></row></sheetData>'
            b"</worksheet>"
        )
        xxe_zip = _build_zip({"xl/worksheets/sheet1.xml": xxe_sheet})
        with mock.patch.object(excel_runner.ET, "fromstring") as mock_fromstring:
            with self.assertRaisesRegex(ValueError, "DOCTYPE|ENTITY"):
                excel_runner.read_xlsx_rows(xxe_zip)
            mock_fromstring.assert_not_called()

        entity_sst = (
            b'<?xml version="1.0" encoding="UTF-8"?>'
            b'<!ENTITY lol "lololol">'
            b'<sst xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"><si><t>x</t></si></sst>'
        )
        clean_sheet = (
            b'<?xml version="1.0" encoding="UTF-8"?>'
            b'<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"><sheetData/></worksheet>'
        )
        entity_zip = _build_zip({"xl/sharedStrings.xml": entity_sst, "xl/worksheets/sheet1.xml": clean_sheet})
        with self.assertRaisesRegex(ValueError, "DOCTYPE|ENTITY"):
            excel_runner.read_xlsx_rows(entity_zip)

        utf16_doctype = (
            '<?xml version="1.0" encoding="UTF-16"?>'
            "<!DOCTYPE worksheet>"
            '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"><sheetData/></worksheet>'
        ).encode("utf-16")
        utf16_zip = _build_zip({"xl/worksheets/sheet1.xml": utf16_doctype})
        with self.assertRaisesRegex(ValueError, "DOCTYPE|ENTITY"):
            excel_runner.read_xlsx_rows(utf16_zip)

    def test_valid_xlsx_round_trip(self) -> None:
        rows = [["keyword", "location"], ["heat pump", "London"]]
        data = excel_runner.write_xlsx_workbook(rows)
        self.assertEqual(excel_runner.read_xlsx_rows(data), rows)


if __name__ == "__main__":
    unittest.main()
