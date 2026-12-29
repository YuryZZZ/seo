"""Unit tests for W7 (run_wave_orchestrator_job.py) and W13-xlsx (excel_batch_runner.py).

Compatible with both ``pytest`` and ``unittest``.
"""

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


def _load_script(name: str, filename: str):
    if str(SCRIPTS_DIR) not in sys.path:
        sys.path.insert(0, str(SCRIPTS_DIR))
    path = SCRIPTS_DIR / filename
    spec = importlib.util.spec_from_file_location(name, str(path))
    assert spec is not None and spec.loader is not None, f"Unable to load {path}"
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


wave_job = _load_script("wf_test_run_wave_orchestrator_job", "run_wave_orchestrator_job.py")
excel_runner = _load_script("wf_test_excel_batch_runner", "excel_batch_runner.py")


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


class TestWaveOrchestratorAudienceAndFlags(unittest.TestCase):
    """W7: metadata ID-token audience derivation and --defer-media / --no-defer-media toggle."""

    def setUp(self) -> None:
        wave_job._TOKEN_CACHE.clear()

    def tearDown(self) -> None:
        wave_job._TOKEN_CACHE.clear()

    def test_normalize_audience_strips_trailing_slash_and_path(self) -> None:
        self.assertEqual(
            wave_job._normalize_audience("https://seo-waterfall-v2-runner-xyz.run.app/"),
            "https://seo-waterfall-v2-runner-xyz.run.app",
        )
        self.assertEqual(
            wave_job._normalize_audience("https://seo-waterfall-v2-runner-xyz.run.app"),
            "https://seo-waterfall-v2-runner-xyz.run.app",
        )
        self.assertEqual(
            wave_job._normalize_audience("  https://SEO-Runner.run.app/v2/extra/  "),
            "https://seo-runner.run.app",
        )
        self.assertEqual(wave_job._normalize_audience(""), "")

    def test_identity_token_derives_audience_from_base_url_ignoring_mismatched_env(self) -> None:
        seen_urls: list[str] = []

        def fake_urlopen(req, timeout=5):
            seen_urls.append(req.full_url)
            self.assertEqual(req.get_header("Metadata-flavor"), "Google")
            return _FakeHTTPResponse(b"fake-id-token")

        env_patch = {
            "K_SERVICE": "seo-waterfall-v2-runner",
            "SEO_WATERFALL_V2_URL": "https://wrong-service.run.app/",
            "WATERFALL_AUTH_TOKEN": "",
        }
        with mock.patch.dict(os.environ, env_patch, clear=False), mock.patch.object(
            wave_job.urllib.request, "urlopen", side_effect=fake_urlopen
        ):
            tok_with_slash = wave_job._identity_token(
                base_url="https://target-runner.europe-west2.run.app/"
            )
            # Same normalized audience should reuse cached token
            tok_without_slash = wave_job._identity_token(
                base_url="https://target-runner.europe-west2.run.app"
            )
            # Different base_url must mint a separate token for the new audience
            tok_other = wave_job._identity_token(
                base_url="https://second-runner.europe-west2.run.app/"
            )

        self.assertEqual(tok_with_slash, "fake-id-token")
        self.assertEqual(tok_without_slash, "fake-id-token")
        self.assertEqual(tok_other, "fake-id-token")
        self.assertEqual(len(seen_urls), 2)

        q0 = urllib.parse.parse_qs(urllib.parse.urlsplit(seen_urls[0]).query)
        q1 = urllib.parse.parse_qs(urllib.parse.urlsplit(seen_urls[1]).query)
        self.assertEqual(q0["audience"], ["https://target-runner.europe-west2.run.app"])
        self.assertEqual(q1["audience"], ["https://second-runner.europe-west2.run.app"])

    def test_run_wave_job_passes_normalized_base_url_for_metadata_audience(self) -> None:
        metadata_audiences: list[str] = []
        http_calls: list[tuple[str, str]] = []

        def fake_urlopen(req, timeout=5):
            url = req.full_url
            if url.startswith("http://metadata.google.internal/"):
                qs = urllib.parse.parse_qs(urllib.parse.urlsplit(url).query)
                metadata_audiences.extend(qs.get("audience", []))
                return _FakeHTTPResponse(b"meta-jwt-token")
            http_calls.append((req.get_method(), url))
            if "/v2/jobs/wave-plan" in url:
                return _FakeHTTPResponse(
                    json.dumps(
                        {"waves": [{"wave_id": "w1", "stage_level": 1, "field_ids": ["L1-000"]}]}
                    ).encode("utf-8")
                )
            if "/v2/jobs/run-wave" in url:
                return _FakeHTTPResponse(
                    json.dumps(
                        {
                            "stage_status": "PASS",
                            "completed_columns": 1,
                            "row_context": {"masterpiece_score": 95},
                        }
                    ).encode("utf-8")
                )
            if "/v2/assemble-deliverable" in url:
                return _FakeHTTPResponse(
                    json.dumps({"summary": {"ok": True}, "gcs_upload": {"uploaded": True}}).encode(
                        "utf-8"
                    )
                )
            raise AssertionError(f"Unexpected URL: {url}")

        env_patch = {
            "CLOUD_RUN_JOB": "seo-waterfall-job",
            "SEO_WATERFALL_V2_URL": "",
            "WATERFALL_AUTH_TOKEN": "",
        }
        with mock.patch.dict(os.environ, env_patch, clear=False), mock.patch.object(
            wave_job.urllib.request, "urlopen", side_effect=fake_urlopen
        ):
            res = wave_job.run_wave_job(
                "https://cli-override.europe-west2.run.app/",
                {"content_type": "main_service_page", "keyword": "commercial roofing"},
                job_id="job-123",
                gcs_bucket="isolated-seo-assets",
            )

        self.assertEqual(res["stage_status"], "PASS")
        self.assertEqual(metadata_audiences, ["https://cli-override.europe-west2.run.app"])
        self.assertTrue(
            all(url.startswith("https://cli-override.europe-west2.run.app/v2/") for _, url in http_calls)
        )

    def test_cli_defer_media_toggle_with_no_defer_media(self) -> None:
        captured: list[dict[str, object]] = []

        def fake_run_wave_job(base_url, intake, **kwargs):
            captured.append({"base_url": base_url, "intake": intake, **kwargs})
            return {"stage_status": "PASS"}

        base_args = [
            "--base-url",
            "https://runner.example.run.app/",
            "--gcs-bucket",
            "my-assets-bucket",
            "--job-id",
            "j1",
            "--keyword",
            "industrial hvac",
        ]

        with mock.patch.object(wave_job, "run_wave_job", side_effect=fake_run_wave_job):
            self.assertEqual(wave_job.main(base_args), 0)
            self.assertEqual(wave_job.main(base_args + ["--defer-media"]), 0)
            self.assertEqual(wave_job.main(base_args + ["--no-defer-media"]), 0)
            self.assertEqual(wave_job.main(base_args + ["--defer-media", "--media-only"]), 0)

        self.assertEqual([c["defer_media"] for c in captured], [True, True, False, False])
        self.assertEqual([c["media_only"] for c in captured], [False, False, False, True])


class TestXlsxSecurityAndParsing(unittest.TestCase):
    """W13-xlsx: zip-bomb caps, XML DOCTYPE/ENTITY rejection, and valid XLSX parsing."""

    def test_valid_xlsx_round_trip_and_shared_strings(self) -> None:
        rows = [
            ["keyword", "location", "notes"],
            ["heat pump repair", "London, UK", "Includes & special <chars>"],
            ["boiler service", "Manchester", ""],
        ]
        xlsx_bytes = excel_runner.write_xlsx_workbook(rows, sheet_name="Batch_Test")
        parsed = excel_runner.read_xlsx_rows(xlsx_bytes)
        self.assertEqual(parsed, rows)

        # Also test sharedStrings.xml + workbook.xml.rels resolution (non-sheet1 path)
        workbook_xml = (
            '<?xml version="1.0" encoding="UTF-8"?>'
            '<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" '
            'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">'
            '<sheets><sheet name="Primary" sheetId="1" r:id="rId9"/></sheets>'
            "</workbook>"
        ).encode("utf-8")
        rels_xml = (
            '<?xml version="1.0" encoding="UTF-8"?>'
            '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
            '<Relationship Id="rId9" '
            'Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" '
            'Target="worksheets/sheet2.xml"/>'
            "</Relationships>"
        ).encode("utf-8")
        shared_strings_xml = (
            '<?xml version="1.0" encoding="UTF-8"?>'
            '<sst xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
            "<si><t>alpha</t></si>"
            "<si><r><t>beta </t></r><r><t>gamma</t></r></si>"
            "</sst>"
        ).encode("utf-8")
        sheet2_xml = (
            '<?xml version="1.0" encoding="UTF-8"?>'
            '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
            "<sheetData>"
            '<row r="1">'
            '<c r="A1" t="s"><v>0</v></c>'
            '<c r="C1" t="s"><v>1</v></c>'
            '<c r="D1" t="b"><v>1</v></c>'
            '<c r="E1"><v>42</v></c>'
            "</row>"
            "</sheetData>"
            "</worksheet>"
        ).encode("utf-8")
        archive = _build_zip(
            {
                "xl/workbook.xml": workbook_xml,
                "xl/_rels/workbook.xml.rels": rels_xml,
                "xl/sharedStrings.xml": shared_strings_xml,
                "xl/worksheets/sheet2.xml": sheet2_xml,
            }
        )
        self.assertEqual(
            excel_runner.read_xlsx_rows(archive),
            [["alpha", "", "beta gamma", "TRUE", "42"]],
        )

    def test_rejects_doctype_and_entity_in_xml_members(self) -> None:
        doctype_sheet = (
            b'<?xml version="1.0" encoding="UTF-8"?>'
            b'<!DOCTYPE worksheet [<!ENTITY xxe SYSTEM "file:///etc/passwd">]>'
            b'<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
            b"<sheetData><row r=\"1\"><c r=\"A1\" t=\"inlineStr\"><is><t>&xxe;</t></is></c></row></sheetData>"
            b"</worksheet>"
        )
        bomb_xlsx = _build_zip({"xl/worksheets/sheet1.xml": doctype_sheet})
        with mock.patch.object(excel_runner.ET, "fromstring") as mock_fromstring:
            with self.assertRaisesRegex(ValueError, "DOCTYPE|ENTITY"):
                excel_runner.read_xlsx_rows(bomb_xlsx)
            mock_fromstring.assert_not_called()

        entity_shared = (
            b'<?xml version="1.0" encoding="UTF-8"?>'
            b'<!ENTITY lol "lololol">'
            b'<sst xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"><si><t>x</t></si></sst>'
        )
        valid_sheet = (
            b'<?xml version="1.0" encoding="UTF-8"?>'
            b'<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"><sheetData/></worksheet>'
        )
        entity_xlsx = _build_zip(
            {
                "xl/sharedStrings.xml": entity_shared,
                "xl/worksheets/sheet1.xml": valid_sheet,
            }
        )
        with self.assertRaisesRegex(ValueError, "DOCTYPE|ENTITY"):
            excel_runner.read_xlsx_rows(entity_xlsx)

        # UTF-16 encoded <!DOCTYPE declaration must also be rejected
        utf16_sheet = (
            '<?xml version="1.0" encoding="UTF-16"?>'
            "<!DOCTYPE worksheet>"
            '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"><sheetData/></worksheet>'
        ).encode("utf-16")
        utf16_xlsx = _build_zip({"xl/worksheets/sheet1.xml": utf16_sheet})
        with self.assertRaisesRegex(ValueError, "DOCTYPE|ENTITY"):
            excel_runner.read_xlsx_rows(utf16_xlsx)

    def test_rejects_oversized_entry_zip_bomb(self) -> None:
        # >10 MiB compressed padding inside sheet1.xml triggers default MAX_XLSX_MEMBER_BYTES guard
        oversized_payload = (
            b'<?xml version="1.0" encoding="UTF-8"?>'
            b'<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
            b"<!-- " + (b"A" * (11 * 1024 * 1024)) + b" -->"
            b"<sheetData/></worksheet>"
        )
        zip_bomb = _build_zip({"xl/worksheets/sheet1.xml": oversized_payload})
        self.assertLess(len(zip_bomb), 200_000)
        with self.assertRaisesRegex(ValueError, "per-member|exceeds"):
            excel_runner.read_xlsx_rows(zip_bomb)

    def test_rejects_cumulative_total_decompressed_limit_and_stream_overflow(self) -> None:
        shared_xml = (
            b'<?xml version="1.0" encoding="UTF-8"?>'
            b'<sst xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
            b"<si><t>" + (b"x" * 700) + b"</t></si></sst>"
        )
        sheet_xml = (
            b'<?xml version="1.0" encoding="UTF-8"?>'
            b'<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
            b"<sheetData><row r=\"1\"><c r=\"A1\" t=\"s\"><v>0</v></c></row></sheetData>"
            b"<!-- " + (b"y" * 700) + b" -->"
            b"</worksheet>"
        )
        archive = _build_zip(
            {
                "xl/sharedStrings.xml": shared_xml,
                "xl/worksheets/sheet1.xml": sheet_xml,
            }
        )

        # Total declared size > limit raises ValueError immediately
        with mock.patch.object(excel_runner, "MAX_XLSX_TOTAL_UNCOMPRESSED_BYTES", 1024):
            with self.assertRaisesRegex(ValueError, "exceeds limit|total"):
                excel_runner.read_xlsx_rows(archive)

        # Simulate spoofed ZipInfo.file_size in central directory infolist()
        # (infolist() claims 10 bytes per entry to bypass the total_declared pre-check,
        # while streamed read must stop at remaining budget + 1 and raise ValueError).
        orig_infolist = zipfile.ZipFile.infolist

        def fake_infolist(self):
            import copy
            spoofed = []
            for inf in orig_infolist(self):
                c = copy.copy(inf)
                c.file_size = 10
                spoofed.append(c)
            return spoofed

        with (
            mock.patch.object(excel_runner, "MAX_XLSX_TOTAL_UNCOMPRESSED_BYTES", 1024),
            mock.patch.object(zipfile.ZipFile, "infolist", fake_infolist),
        ):
            with self.assertRaisesRegex(ValueError, "total decompressed limit"):
                excel_runner.read_xlsx_rows(archive)

        big_sheet_xml = (
            b'<?xml version="1.0" encoding="UTF-8"?>'
            b'<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
            b"<sheetData/>"
            b"<!-- " + (b"z" * (120 * 1024)) + b" -->"
            b"</worksheet>"
        )
        single_entry_archive = _build_zip({"xl/worksheets/sheet1.xml": big_sheet_xml})
        with (
            mock.patch.object(excel_runner, "MAX_XLSX_TOTAL_UNCOMPRESSED_BYTES", 50_000),
            mock.patch.object(zipfile.ZipFile, "infolist", fake_infolist),
        ):
            with self.assertRaisesRegex(ValueError, "total decompressed limit"):
                excel_runner.read_xlsx_rows(single_entry_archive)


if __name__ == "__main__":
    unittest.main()
