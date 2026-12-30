"""Unit tests for LocalStateStore.read_artifact_bytes, offline Langfuse JSONL traces, and env parsing."""

from __future__ import annotations

import json
import os
import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest import mock

APP_ROOT = Path(__file__).resolve().parents[1]
SCRIPTS_DIR = APP_ROOT / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

from langfuse_client_v2 import LangfuseClientV2, load_local_traces, read_local_traces  # noqa: E402
from local_env_loader import parse_env_text  # noqa: E402
from local_state_store import LocalStateStore  # noqa: E402
from run_local_waterfall_server import dispatch_local_request  # noqa: E402


class TestLocalArtifactReading(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.store = LocalStateStore(self._tmp.name)

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def test_read_published_deliverables_html_and_bundle_json(self) -> None:
        html_body = "<!DOCTYPE html><html><body><h1>Masterpiece</h1></body></html>"
        bundle_payload = {"job_id": "job-99", "status": "published", "score": 0.96}

        saved = self.store.save_published_deliverables(
            "job-99",
            {
                "masterpiece_page.html": html_body,
                "deliverable_bundle.json": bundle_payload,
            },
        )
        self.assertEqual(saved["status"], "saved")

        res_html = self.store.read_artifact_bytes("output/job-99/masterpiece_page.html")
        self.assertIsNotNone(res_html)
        assert res_html is not None
        raw_html, ct_html, fname_html = res_html
        self.assertEqual(raw_html.decode("utf-8"), html_body)
        self.assertEqual(ct_html, "text/html; charset=utf-8")
        self.assertEqual(fname_html, "masterpiece_page.html")

        res_json = self.store.read_artifact_bytes("output/job-99/deliverable_bundle.json")
        self.assertIsNotNone(res_json)
        assert res_json is not None
        raw_json, ct_json, fname_json = res_json
        self.assertEqual(json.loads(raw_json.decode("utf-8")), bundle_payload)
        self.assertEqual(ct_json, "application/json; charset=utf-8")
        self.assertEqual(fname_json, "deliverable_bundle.json")

        # Explicit local-output bucket alias also resolves output/<job_id>/<file>
        res_html_alias = self.store.read_artifact_bytes(
            "output/job-99/masterpiece_page.html",
            bucket="local-output",
        )
        self.assertEqual(res_html_alias, res_html)

        # Compiled deliverable bundle path also serves cleanly
        compiled_saved = self.store.save_published_deliverables(
            "job-100",
            {
                "masterpiece_page_md": "# Title\n\nBody.",
                "masterpiece_page_ssr_html": "<html><body>Compiled</body></html>",
                "summary": {"slug": "demo-slug"},
            },
        )
        self.assertEqual(compiled_saved["status"], "saved")
        res_md = self.store.read_artifact_bytes("output/job-100/masterpiece_page.md")
        self.assertIsNotNone(res_md)
        assert res_md is not None
        raw_md, ct_md, fname_md = res_md
        self.assertEqual(raw_md.decode("utf-8"), "# Title\n\nBody.")
        self.assertEqual(ct_md, "text/markdown; charset=utf-8")
        self.assertEqual(fname_md, "masterpiece_page.md")

    def test_read_stored_object_paths_and_safe_mime_detection(self) -> None:
        samples = [
            ("assets/page.html", b"<h1>Hi</h1>", "text/html; charset=utf-8"),
            ("assets/readme.md", b"# Heading", "text/markdown; charset=utf-8"),
            ("assets/data.json", b'{"ok": true}', "application/json; charset=utf-8"),
            ("assets/notes.txt", b"plain text", "text/plain; charset=utf-8"),
            ("assets/sitemap.xml", b"<urlset/>", "application/xml; charset=utf-8"),
            ("assets/metrics.csv", b"a,b\n1,2\n", "text/csv; charset=utf-8"),
            ("assets/styles.css", b"body{color:#111}", "text/css; charset=utf-8"),
            ("assets/app.js", b"console.log(1);", "application/javascript; charset=utf-8"),
            ("assets/blob.bin", b"\x00\x01\x02", "application/octet-stream"),
        ]
        upload_res = self.store.upload_bytes(
            [(rel, payload, "application/octet-stream") for rel, payload, _ct in samples],
            bucket_name="custom-bucket",
        )
        self.assertEqual(upload_res["status"], "uploaded")

        for rel, expected_bytes, expected_ct in samples:
            got = self.store.read_artifact_bytes(rel, bucket="custom-bucket")
            self.assertIsNotNone(got)
            assert got is not None
            got_bytes, got_ct, got_name = got
            self.assertEqual(got_bytes, expected_bytes)
            self.assertEqual(got_ct, expected_ct)
            self.assertEqual(got_name, Path(rel).name)

        # Also works without explicit bucket by scanning stored object buckets
        got_auto = self.store.read_artifact_bytes("assets/data.json")
        self.assertIsNotNone(got_auto)
        assert got_auto is not None
        self.assertEqual(got_auto[0], b'{"ok": true}')
        self.assertEqual(got_auto[1], "application/json; charset=utf-8")

    def test_traversal_and_unsafe_paths_rejected_with_value_error(self) -> None:
        # Plant a real file outside output_dir/objects_dir to ensure traversal never reaches it
        outside_file = self.store.root_dir / "outside_secret.txt"
        outside_file.write_text("TOP_SECRET", encoding="utf-8")

        unsafe_names = [
            "../outside_secret.txt",
            "..\\outside_secret.txt",
            "output/../outside_secret.txt",
            "output\\..\\outside_secret.txt",
            "output/job-1/../../outside_secret.txt",
            "output/job-1/..\\..\\outside_secret.txt",
            "/etc/passwd",
            "\\Windows\\win.ini",
            "C:\\Windows\\win.ini",
            "C:/Windows/win.ini",
            "output/job-1/page.html\x00.txt",
            "output/./page.html",
            "",
            "   ",
        ]
        for bad in unsafe_names:
            with self.subTest(bad=bad):
                with self.assertRaises(ValueError):
                    self.store.read_artifact_bytes(bad)

        for bad_bucket in ("../escape", "a/b", "a\\b", "bad\x00bucket"):
            with self.subTest(bad_bucket=bad_bucket):
                with self.assertRaises(ValueError):
                    self.store.read_artifact_bytes("assets/data.json", bucket=bad_bucket)

    def test_missing_artifact_returns_none_and_raises_file_not_found_when_requested(self) -> None:
        # Default behavior (for /v2/published-artifacts/file 404 handling): returns None
        self.assertIsNone(self.store.read_artifact_bytes("output/job-404/masterpiece_page.html"))
        self.assertIsNone(self.store.read_artifact_bytes("output/job-404/masterpiece_page.html", bucket="local-output"))
        self.assertIsNone(self.store.read_artifact_bytes("nonexistent/deliverable_bundle.json"))
        self.assertIsNone(self.store.read_artifact_bytes("output"))

        # Explicit raise_if_missing=True raises FileNotFoundError
        with self.assertRaises(FileNotFoundError):
            self.store.read_artifact_bytes("output/job-404/masterpiece_page.html", raise_if_missing=True)
        with self.assertRaises(FileNotFoundError):
            self.store.read_artifact_bytes("nonexistent/deliverable_bundle.json", raise_if_missing=True)
        with self.assertRaises(FileNotFoundError):
            self.store.read_artifact_bytes("output", raise_if_missing=True)

    def test_published_artifacts_file_endpoint_dispatch_compatibility(self) -> None:
        self.store.save_published_deliverables(
            "job-http-1",
            {
                "masterpiece_page.html": "<html><body>Served</body></html>",
                "deliverable_bundle.json": {"ready": True},
            },
        )
        dummy_server = types.SimpleNamespace(dispatch_request=lambda *a, **kw: (404, {"error": "not reached"}))

        code_ok, resp_ok = dispatch_local_request(
            dummy_server,
            self.store,
            "GET",
            "/v2/published-artifacts/file?name=output/job-http-1/masterpiece_page.html&download=1",
        )
        self.assertEqual(code_ok, 200)
        self.assertEqual(resp_ok["content_type"], "text/html; charset=utf-8")
        self.assertEqual(resp_ok["body_bytes"], b"<html><body>Served</body></html>")
        self.assertEqual(resp_ok["headers"]["X-Content-Type-Options"], "nosniff")
        self.assertIn("attachment; filename=", resp_ok["headers"]["Content-Disposition"])

        code_400, _resp_400 = dispatch_local_request(
            dummy_server,
            self.store,
            "GET",
            "/v2/published-artifacts/file?name=../secret.txt",
        )
        self.assertEqual(code_400, 400)

        code_404, _resp_404 = dispatch_local_request(
            dummy_server,
            self.store,
            "GET",
            "/v2/published-artifacts/file?name=output/job-http-1/missing.json",
        )
        self.assertEqual(code_404, 404)


class TestOfflineLangfuseTraces(unittest.TestCase):
    def test_dry_run_persists_traces_generations_scores_across_restarts(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            trace_file = Path(tmp) / "nested" / "local_traces.jsonl"
            client1 = LangfuseClientV2(dry_run=True, local_trace_path=trace_file)

            r_trace = client1.log_trace(
                "trace-local-1",
                "waterfall-v2-local-run",
                {"keyword": "industrial battery analytics"},
                tags=["local", "dry-run"],
                user_id="tester-1",
            )
            r_gen = client1.log_generation(
                "trace-local-1",
                "obs-gen-1",
                "L3-010-draft",
                model="local-ollama",
                temperature=0.2,
                thinking={"budget": 0},
                system_instruction="Write factual SEO copy.",
                dynamic_prompt="Draft section 1.",
                output={"markdown": "# Draft"},
                latency_ms=42.5,
            )
            r_score = client1.record_score(
                "trace-local-1",
                "quality_overall",
                0.94,
                observation_id="obs-gen-1",
                comment="Passed offline checks",
            )
            self.assertTrue(r_trace["ok"])
            self.assertTrue(r_gen["ok"])
            self.assertTrue(r_score["ok"])
            # Backward compatibility: buffered_events still populated
            self.assertEqual(len(client1.buffered_events), 3)
            self.assertTrue(trace_file.is_file())

            # Module-level helpers both read back all 3 events cleanly
            reloaded = load_local_traces(trace_file)
            self.assertEqual(len(reloaded), 3)
            self.assertEqual(len(read_local_traces(trace_file)), 3)
            self.assertEqual(reloaded[0]["path"], "/api/public/ingestion")
            self.assertEqual(reloaded[1]["path"], "/api/public/ingestion")
            self.assertEqual(reloaded[2]["path"], "/api/public/scores")

            # Same-instance list calls do not duplicate persisted events
            self.assertEqual(len(client1.list_traces()["data"]["data"]), 1)
            self.assertEqual(len(client1.list_observations()["data"]["data"]), 1)
            self.assertEqual(len(client1.list_scores()["data"]["data"]), 1)

            # Simulate restart: fresh client pointing to the same JSONL file
            client2 = LangfuseClientV2(dry_run=True, local_trace_path=trace_file)
            self.assertEqual(client2.buffered_events, [])
            self.assertEqual(len(client2.load_local_traces()), 3)

            traces = client2.list_traces()["data"]["data"]
            observations = client2.list_observations(trace_id="trace-local-1")["data"]["data"]
            scores = client2.list_scores(trace_id="trace-local-1")["data"]["data"]

            self.assertEqual(len(traces), 1)
            self.assertEqual(traces[0]["id"], "trace-local-1")
            self.assertEqual(len(observations), 1)
            self.assertEqual(observations[0]["id"], "obs-gen-1")
            self.assertEqual(observations[0]["model"], "local-ollama")
            self.assertEqual(len(scores), 1)
            self.assertEqual(scores[0]["name"], "quality_overall")
            self.assertAlmostEqual(scores[0]["value"], 0.94)

    def test_env_var_persistence_and_malformed_jsonl_resilience(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            trace_file = Path(tmp) / "env_traces.jsonl"
            with mock.patch.dict(os.environ, {"WATERFALL_LOCAL_TRACES_FILE": str(trace_file)}, clear=False):
                client = LangfuseClientV2(dry_run=True)
                self.assertEqual(client.local_trace_path, trace_file)
                client.log_trace("trace-env-1", "env-test", {"source": "env"})

                # Inject blank and corrupt lines; loader must skip them fail-open
                with trace_file.open("a", encoding="utf-8") as fh:
                    fh.write("\n{not-valid-json\n[]\n")

                loaded = load_local_traces()
                self.assertEqual(len(loaded), 1)
                self.assertEqual(loaded[0]["payload"]["batch"][0]["body"]["id"], "trace-env-1")

    def test_fail_open_on_unwritable_trace_path(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            # Pointing local_trace_path to an existing directory guarantees open() fails on Windows & POSIX
            unwritable_dir = Path(tmp) / "is_a_directory"
            unwritable_dir.mkdir(parents=True, exist_ok=True)

            client = LangfuseClientV2(dry_run=True, local_trace_path=unwritable_dir)
            r1 = client.log_trace("trace-failopen-1", "failopen-run", {"k": "v"})
            r2 = client.log_generation(
                "trace-failopen-1",
                "obs-failopen-1",
                "stage-1",
                model="local-mock",
                temperature=0.0,
                thinking={},
                system_instruction="sys",
                dynamic_prompt="usr",
                output="ok",
            )
            r3 = client.record_score("trace-failopen-1", "cohesion", 0.88)

            self.assertTrue(r1["ok"])
            self.assertTrue(r2["ok"])
            self.assertTrue(r3["ok"])
            self.assertEqual(len(client.buffered_events), 3)
            # In-memory queries still return all unpersisted events
            self.assertEqual(len(client.list_traces()["data"]["data"]), 1)
            self.assertEqual(len(client.list_observations()["data"]["data"]), 1)
            self.assertEqual(len(client.list_scores()["data"]["data"]), 1)
            # Loader also fails open cleanly
            self.assertEqual(load_local_traces(unwritable_dir), [])


class TestLocalEnvLoaderQuoteEdgeCases(unittest.TestCase):
    def test_quotes_inline_comments_bom_and_exports(self) -> None:
        raw = "\ufeff" + "\n".join(
            [
                'OLLAMA_MODEL="llama3.2" # inline comment',
                'OPENAI_MODEL="gpt-4o-mini"',
                "DEEPSEEK_MODEL='deepseek-chat' # single-quoted comment",
                'QUOTED_HASH="value # keep hash" # strip trailing comment',
                "TAB_COMMENT=hello\t# tab inline comment",
                "export\tWATERFALL_LOCAL_PORT=8095",
            ]
        )
        parsed = parse_env_text(raw)
        self.assertEqual(parsed["OLLAMA_MODEL"], "llama3.2")
        self.assertEqual(parsed["OPENAI_MODEL"], "gpt-4o-mini")
        self.assertEqual(parsed["DEEPSEEK_MODEL"], "deepseek-chat")
        self.assertEqual(parsed["QUOTED_HASH"], "value # keep hash")
        self.assertEqual(parsed["TAB_COMMENT"], "hello")
        self.assertEqual(parsed["WATERFALL_LOCAL_PORT"], "8095")


if __name__ == "__main__":
    unittest.main()
