"""Tests for scripts/make_case.py. Run from the workspace root:

    python3 -m unittest tests.test_make_case
"""

import hashlib
import importlib.util
import io
import json
import re
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

sys.dont_write_bytecode = True  # keep the workspace free of __pycache__

WORKSPACE = Path(__file__).resolve().parent.parent
SCRIPT = WORKSPACE / "scripts" / "make_case.py"
SAMPLE = WORKSPACE / "cases" / "sample_synthetic_case.json"
TEMPLATE = WORKSPACE / "cases" / "user_input.template.json"

_spec = importlib.util.spec_from_file_location("make_case", SCRIPT)
mc = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(mc)

COMPLETENESS = {"serp": True, "competitor_pages": True, "owned_metrics": False, "ai_citations": False}

# Only keywords that harness.schema.validate enforces: the full check runs.
FULL_SCHEMA = {
    "type": "object",
    "additionalProperties": False,
    "required": ["keyword", "own_domain", "country", "data_completeness", "serp", "missing_data"],
    "properties": {
        "keyword": {"type": "string"},
        "own_domain": {"type": "string"},
        "country": {"type": ["string", "null"]},
        "data_completeness": {
            "type": "object",
            "additionalProperties": False,
            "required": ["serp", "competitor_pages", "owned_metrics", "ai_citations"],
            "properties": {k: {"type": "boolean"} for k in COMPLETENESS},
        },
        "serp": {"type": "object"},
        "missing_data": {"type": "array", "items": {"type": "string"}},
    },
}

# anyOf is not supported by the validator, so the check falls back to top-level keys.
FALLBACK_SCHEMA = {
    "$schema": "https://json-schema.org/draft/2020-12/schema",
    "type": "object",
    "required": ["keyword", "own_domain", "data_completeness", "serp", "missing_data"],
    "properties": {
        "own_domain": {"type": "string", "anyOf": [{"type": "string"}]},
    },
}


def make_brief(**overrides):
    brief = {
        "keyword": "example keyword",
        "own_domain": "example.com",
        "country": None,
        "data_completeness": dict(COMPLETENESS),
        "serp": {"engines": {}, "people_also_ask": [], "related_searches": []},
        "missing_data": ["own.search_console"],
    }
    brief.update(overrides)
    return brief


def make_input(**overrides):
    data = {
        "raw_brief": "An example business described in the owner's own words.",
        "first_party_evidence": [{"type": "fact", "statement": "Opened in 2001.", "source": "owner"}],
        "site_url": "https://example.com",
    }
    data.update(overrides)
    return data


class MakeCaseTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self._tmp.name)
        self.cases = self.dir / "cases"
        self.cases.mkdir()
        self.user_input = self.dir / "user_input.json"
        self.brief = self.dir / "brief.json"
        self.schema = self.dir / "brief.schema.json"
        self.out = self.cases / "case.json"
        self._write(self.user_input, make_input())
        self._write(self.brief, make_brief())
        self._write(self.schema, FULL_SCHEMA)

    def tearDown(self):
        self._tmp.cleanup()

    @staticmethod
    def _write(path, obj):
        path.write_text(json.dumps(obj, indent=2), encoding="utf-8")

    def run_cli(self, *argv):
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            code = mc.main(list(argv))
        return code, out.getvalue(), err.getvalue()

    def build_argv(self, *extra, out=None):
        return ["--user-input", str(self.user_input), "--brief", str(self.brief),
                "--brief-schema", str(self.schema), "--out", str(out or self.out), *extra]

    def build_good_case(self, out=None):
        code, _, err = self.run_cli(*self.build_argv(out=out))
        self.assertEqual(code, 0, err)
        return json.loads((out or self.out).read_text(encoding="utf-8"))

    # ------------------------------------------------------------ happy path

    def test_happy_path_writes_meta_and_sha(self):
        code, stdout, err = self.run_cli(*self.build_argv("--label", "real case one"))
        self.assertEqual(code, 0, err)
        self.assertIn("wrote", stdout)
        case = json.loads(self.out.read_text(encoding="utf-8"))
        raw = self.brief.read_bytes()
        digest = hashlib.sha256(raw).hexdigest()

        meta = case["_meta"]
        self.assertEqual(meta["label"], "real case one")
        self.assertIs(meta["synthetic"], False)
        self.assertEqual(meta["brief_sha256"], digest)
        self.assertEqual(meta["brief_file"], str(self.brief))
        self.assertEqual(meta["brief_schema_check"], "full")
        self.assertEqual(meta["data_completeness"], COMPLETENESS)
        self.assertEqual(meta["missing_data"], ["own.search_console"])
        self.assertRegex(meta["created_at"], r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z$")

        ui = case["user_input"]
        self.assertEqual(ui["research_brief_sha256"], digest)
        self.assertEqual(ui["research_brief_path"], str(self.brief))
        self.assertEqual(ui["raw_brief"], make_input()["raw_brief"])
        self.assertEqual(ui["first_party_evidence"], make_input()["first_party_evidence"])
        self.assertEqual(ui["site_url"], "https://example.com")

        self.assertEqual(case["research_brief"], make_brief())

    def test_label_defaults_to_output_stem(self):
        self.build_good_case()
        self.assertEqual(json.loads(self.out.read_text())["_meta"]["label"], "case")

    def test_missing_first_party_evidence_becomes_empty_list(self):
        self._write(self.user_input, {"raw_brief": "Brief text."})
        case = self.build_good_case()
        self.assertEqual(case["user_input"]["first_party_evidence"], [])
        self.assertNotIn("site_url", case["user_input"])

    # ------------------------------------------------------------ refusals

    def test_brief_failing_full_schema_is_refused(self):
        self._write(self.brief, make_brief(own_domain=123))
        code, _, err = self.run_cli(*self.build_argv())
        self.assertEqual(code, 1)
        self.assertIn("own_domain", err)
        self.assertFalse(self.out.exists())

    def test_empty_keyword_refused(self):
        self._write(self.brief, make_brief(keyword="   "))
        code, _, err = self.run_cli(*self.build_argv())
        self.assertEqual(code, 1)
        self.assertIn("keyword is missing or empty", err)
        self.assertFalse(self.out.exists())

    def test_no_serp_refused_unless_flag_given(self):
        completeness = dict(COMPLETENESS, serp=False)
        self._write(self.brief, make_brief(data_completeness=completeness))
        code, _, err = self.run_cli(*self.build_argv())
        self.assertEqual(code, 1)
        self.assertIn("--allow-incomplete", err)
        self.assertFalse(self.out.exists())

        code, _, err = self.run_cli(*self.build_argv("--allow-incomplete"))
        self.assertEqual(code, 0, err)
        meta = json.loads(self.out.read_text())["_meta"]
        self.assertIs(meta["data_completeness"]["serp"], False)

    def test_existing_out_needs_force(self):
        self.out.write_text('{"old": true}', encoding="utf-8")
        code, _, err = self.run_cli(*self.build_argv())
        self.assertEqual(code, 1)
        self.assertIn("--force", err)
        self.assertEqual(self.out.read_text(), '{"old": true}')

        code, _, err = self.run_cli(*self.build_argv("--force"))
        self.assertEqual(code, 0, err)
        self.assertIn("_meta", json.loads(self.out.read_text()))

    def test_bad_user_input_is_refused_with_clear_message(self):
        cases = {
            "raw_brief missing": ({"first_party_evidence": []}, "raw_brief is required"),
            "raw_brief empty": ({"raw_brief": "   "}, "raw_brief is empty"),
            "raw_brief not a string": ({"raw_brief": 5}, "raw_brief is required"),
            "evidence missing source": (
                {"raw_brief": "x", "first_party_evidence": [{"type": "t", "statement": "s"}]},
                "missing 'source'"),
            "evidence not a list": ({"raw_brief": "x", "first_party_evidence": "none"}, "must be a list"),
            "unknown field": ({"raw_brief": "x", "keyword": "y"}, "unknown field 'keyword'"),
            "site_url not a string": ({"raw_brief": "x", "site_url": 3}, "site_url must be a string"),
            "pointer set by user": ({"raw_brief": "x", "research_brief_sha256": "ab"},
                                    "make_case sets this field itself"),
        }
        for name, (payload, expected) in cases.items():
            with self.subTest(name):
                self._write(self.user_input, payload)
                code, _, err = self.run_cli(*self.build_argv())
                self.assertEqual(code, 1)
                self.assertIn(expected, err)
                self.assertFalse(self.out.exists())

    def test_template_placeholder_is_refused(self):
        self._write(self.user_input, json.loads(TEMPLATE.read_text(encoding="utf-8")))
        code, _, err = self.run_cli(*self.build_argv())
        self.assertEqual(code, 1)
        self.assertIn("template placeholder", err)
        self.assertFalse(self.out.exists())

    def test_missing_required_option_is_usage_error(self):
        with self.assertRaises(SystemExit) as caught, redirect_stderr(io.StringIO()):
            mc.main(["--brief", str(self.brief)])
        self.assertEqual(caught.exception.code, 2)

    # ------------------------------------------------------------ fallback

    def test_unsupported_keyword_falls_back_to_top_level_keys(self):
        # own_domain has a non-string value, which the full check would reject.
        self._write(self.brief, make_brief(own_domain=123))
        self._write(self.schema, FALLBACK_SCHEMA)
        code, stdout, err = self.run_cli(*self.build_argv())
        self.assertEqual(code, 0, err)
        self.assertIn("top_level_only", stdout)
        self.assertIn("anyOf", stdout)
        meta = json.loads(self.out.read_text())["_meta"]
        self.assertEqual(meta["brief_schema_check"], "top_level_only")

    def test_fallback_still_requires_top_level_keys(self):
        brief = make_brief()
        del brief["missing_data"]
        self._write(self.brief, brief)
        self._write(self.schema, FALLBACK_SCHEMA)
        code, _, err = self.run_cli(*self.build_argv())
        self.assertEqual(code, 1)
        self.assertIn("missing required property 'missing_data'", err)

    def test_full_check_is_used_for_supported_schema(self):
        code, _, _ = self.run_cli(*self.build_argv())
        self.assertEqual(code, 0)
        self.assertEqual(json.loads(self.out.read_text())["_meta"]["brief_schema_check"], "full")

    # ------------------------------------------------------------ --check

    def test_check_folder_with_one_good_and_one_malformed_case(self):
        self.build_good_case()
        (self.cases / "bad.json").write_text(json.dumps({
            "_meta": {"label": "broken"},
            "user_input": {"raw_brief": ""},
            "research_brief": {},
        }), encoding="utf-8")
        code, stdout, _ = self.run_cli("--check", str(self.cases))
        self.assertEqual(code, 1)
        ok_lines = [ln for ln in stdout.splitlines() if ln.startswith("OK")]
        bad_lines = [ln for ln in stdout.splitlines() if ln.startswith("MALFORMED")]
        self.assertEqual(len(ok_lines), 1)
        self.assertIn("synthetic=false", ok_lines[0])
        self.assertIn("serp=true", ok_lines[0])
        self.assertIn("bad.json", bad_lines[0])
        self.assertIn("1 malformed case(s)", stdout)

    def test_check_passes_for_good_folder(self):
        self.build_good_case()
        code, stdout, _ = self.run_cli("--check", str(self.cases))
        self.assertEqual(code, 0)
        self.assertNotIn("MALFORMED", stdout)

    def test_check_detects_brief_changed_after_case_was_made(self):
        self.build_good_case()
        self._write(self.brief, make_brief(keyword="a different keyword"))
        code, stdout, _ = self.run_cli("--check", str(self.out))
        self.assertEqual(code, 1)
        self.assertIn("sha256 mismatch", stdout)

    def test_check_flags_sha_that_is_not_hex(self):
        case = self.build_good_case()
        case["_meta"]["brief_sha256"] = "not-a-digest"
        case["user_input"]["research_brief_sha256"] = "not-a-digest"
        self._write(self.out, case)
        code, stdout, _ = self.run_cli("--check", str(self.out))
        self.assertEqual(code, 1)
        self.assertIn("64-character", stdout)

    def test_sample_is_legacy_not_malformed(self):
        status, line = mc.check_case_file(SAMPLE)
        self.assertEqual(status, "LEGACY", line)
        self.assertIn("synthetic=true", line)
        self.assertIn("legacy", line)

    def test_cli_check_on_sample_exits_zero(self):
        proc = subprocess.run(
            [sys.executable, str(SCRIPT), "--check", str(SAMPLE)],
            cwd=str(WORKSPACE), capture_output=True, text=True, timeout=60,
        )
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        self.assertIn("LEGACY", proc.stdout)

    def test_check_skips_templates_in_a_folder(self):
        self.build_good_case()
        (self.cases / "user_input.template.json").write_text(
            TEMPLATE.read_text(encoding="utf-8"), encoding="utf-8")
        code, stdout, _ = self.run_cli("--check", str(self.cases))
        self.assertEqual(code, 0)
        self.assertIn("SKIP", stdout)

    # ------------------------------------------------------------ template

    def test_template_holds_only_placeholders(self):
        template = json.loads(TEMPLATE.read_text(encoding="utf-8"))
        self.assertEqual(template["first_party_evidence"], [])
        for key in ("raw_brief", "site_url"):
            self.assertTrue(re.fullmatch(r"<[^<>]+>", template[key]), key)
        with self.assertRaises(mc.CaseError):
            mc.parse_user_input(template)

    def test_schema_mode_reports_unsupported_keywords(self):
        mode, reason = mc.schema_check_mode(FALLBACK_SCHEMA)
        self.assertEqual(mode, "top_level_only")
        self.assertIn("anyOf", reason)
        self.assertEqual(mc.schema_check_mode(FULL_SCHEMA), ("full", ""))


if __name__ == "__main__":
    unittest.main()
