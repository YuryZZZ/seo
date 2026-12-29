"""Tests for 60-column contract export, dual validators, and contract runtime enforcement.

Compatible with both ``pytest`` and ``unittest``:
    python -m pytest waterfall-content-os/waterfall-content-os/tests/test_contracts_export_and_enforcement.py -v
"""

from __future__ import annotations

import hashlib
import importlib.util
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from typing import Any

TESTS_DIR = Path(__file__).resolve().parent
APP_ROOT = TESTS_DIR.parent
SCRIPTS_DIR = APP_ROOT / "scripts"
REPO_ROOT = APP_ROOT.parents[1]
CONTRACTS_DIR = REPO_ROOT / "waterfall-contracts" / "contracts"
BRIEF_FIELDS_PATH = REPO_ROOT / "waterfall-contracts" / "spec" / "BRIEF_FIELDS.md"
CLAUDE_VALIDATOR = REPO_ROOT / "scripts" / "claude_validate_waterfall_spec.py"
CONTRACTS_VALIDATOR = REPO_ROOT / "waterfall-contracts" / "scripts" / "validate_contracts.py"
HARNESS_DIR = REPO_ROOT / "waterfall-contracts"


def _load_script(filename: str) -> Any:
    if str(SCRIPTS_DIR) not in sys.path:
        sys.path.insert(0, str(SCRIPTS_DIR))
    path = SCRIPTS_DIR / filename
    spec = importlib.util.spec_from_file_location(f"wf_contract_test_{path.stem}", str(path))
    if spec is None or spec.loader is None:
        raise RuntimeError(f"Unable to load script {path}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class TestFreshExportAndDualValidators(unittest.TestCase):
    """Verify fresh export embeds all 60 contracts and passes both validators."""

    @classmethod
    def setUpClass(cls) -> None:
        cls.exporter = _load_script("export_full_v3_spec_json.py")
        cls.builder = _load_script("build_enterprise_waterfall_v2.py")
        cls.enforcer = _load_script("contract_runtime_enforcer.py")

        cls._tmpdir = tempfile.TemporaryDirectory()
        cls.export_path = Path(cls._tmpdir.name) / "fresh_export.json"
        rc = cls.exporter.main(["--output", str(cls.export_path)])
        if rc != 0:
            raise RuntimeError(f"export_full_v3_spec_json.main failed with rc={rc}")
        cls.spec: dict[str, Any] = json.loads(cls.export_path.read_text(encoding="utf-8"))
        cls.cols_by_id: dict[str, dict[str, Any]] = {
            c["field_id"]: c for c in cls.spec["columns"]
        }

    @classmethod
    def tearDownClass(cls) -> None:
        cls._tmpdir.cleanup()

    def test_all_60_columns_have_non_empty_input_output_and_insufficient_contracts(self) -> None:
        cols = self.spec.get("columns") or []
        self.assertEqual(len(cols), 60)
        self.assertEqual(len(self.spec.get("retired_columns") or []), 176)

        applied = self.spec.get("contracts_applied") or {}
        self.assertEqual(applied.get("columns_with_contract"), 60)
        self.assertEqual(applied.get("columns_without_contract"), 0)
        self.assertEqual(applied.get("whole_column_refs_remaining"), 0)
        self.assertEqual(applied.get("stages"), ["L1", "L2", "L3", "L4", "L5", "L6", "L7"])

        audit = self.spec.get("wiring_verification_audit") or {}
        self.assertEqual(audit.get("columns_with_input_contract"), 60)
        self.assertEqual(audit.get("columns_with_output_contract"), 60)
        self.assertEqual(audit.get("columns_with_insufficient_input_template"), 60)
        self.assertEqual(audit.get("undeclared_prompt_dependency_violations"), 0)
        self.assertEqual(audit.get("hardcoded_model_id_violations_in_columns"), 0)

        for col in cols:
            fid = col["field_id"]
            ic = col.get("input_contract")
            oc = col.get("output_contract")
            insuff = col.get("insufficient_input")
            tpl = col.get("insufficient_input_template")

            self.assertIsInstance(ic, dict, f"{fid} missing input_contract")
            self.assertTrue(ic.get("contract_version"), f"{fid} missing input_contract.contract_version")
            self.assertIsInstance(ic.get("reads"), list, f"{fid} missing input_contract.reads")
            self.assertGreater(len(ic["reads"]), 0, f"{fid} has empty input_contract.reads")

            self.assertIsInstance(oc, dict, f"{fid} missing output_contract")
            self.assertEqual(oc.get("output_type"), "json", f"{fid} output_type must be json")
            js = oc.get("json_schema")
            self.assertIsInstance(js, dict, f"{fid} missing output_contract.json_schema")
            self.assertIn("status", js.get("properties", {}), f"{fid} schema missing status")
            self.assertIn("missing", js.get("properties", {}), f"{fid} schema missing missing")
            self.assertEqual(oc.get("value_json_schema"), js, f"{fid} value_json_schema mismatch")

            self.assertIsInstance(insuff, dict, f"{fid} missing insufficient_input")
            self.assertEqual(insuff.get("status"), "INSUFFICIENT_INPUT")
            self.assertTrue(insuff.get("on_missing_input"), f"{fid} missing insufficient_input.on_missing_input")

            self.assertIsInstance(tpl, dict, f"{fid} missing insufficient_input_template")
            self.assertEqual(tpl.get("status"), "INSUFFICIENT_INPUT")

            si_text = json.dumps(col.get("system_instruction") or {}, ensure_ascii=False)
            self.assertNotIn("{{", si_text, f"{fid} system_instruction contains template token")

        self.assertEqual(self.cols_by_id["L4-909"].get("execution"), "code")

    def test_fresh_export_validates_against_own_draft2020_12_spec_json_schema(self) -> None:
        try:
            from jsonschema import Draft202012Validator
        except ImportError:
            self.skipTest("jsonschema package not installed")
        schema = self.spec["spec_json_schema"]
        Draft202012Validator.check_schema(schema)
        errors = list(Draft202012Validator(schema).iter_errors(self.spec))
        self.assertEqual(errors, [], f"Draft 2020-12 spec validation errors: {errors[:3]}")

    def test_fresh_export_passes_claude_validate_waterfall_spec(self) -> None:
        proc = subprocess.run(
            [sys.executable, str(CLAUDE_VALIDATOR), str(self.export_path)],
            cwd=str(REPO_ROOT),
            capture_output=True,
            text=True,
            timeout=60,
        )
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        self.assertIn("27 passed, 0 failed", proc.stdout)

    def test_fresh_export_passes_validate_contracts_60_of_60(self) -> None:
        proc = subprocess.run(
            [
                sys.executable,
                str(CONTRACTS_VALIDATOR),
                "--spec",
                str(self.export_path),
                "--contracts",
                str(CONTRACTS_DIR),
                "--brief",
                str(BRIEF_FIELDS_PATH),
            ],
            cwd=str(REPO_ROOT),
            capture_output=True,
            text=True,
            timeout=60,
        )
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        self.assertIn("60 passed, 0 failed", proc.stdout)

    def test_build_enterprise_waterfall_v2_embeds_contracts_to_temp_dir(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            rc = self.builder.main(["--output-dir", tmpdir, "--contracts-dir", str(CONTRACTS_DIR)])
            self.assertEqual(rc, 0)
            fields = json.loads((Path(tmpdir) / "field_library_v2.json").read_text(encoding="utf-8"))
            active = [f for f in fields if f.get("is_active", True)]
            self.assertEqual(len(active), 60)
            for f in active:
                fid = f["field_id"]
                self.assertIn("input_contract", f, f"{fid} missing input_contract in field_library_v2")
                self.assertGreater(len(f["input_contract"]["reads"]), 0)
                self.assertIn("insufficient_input_template", f, f"{fid} missing insufficient_input_template")
                self.assertIn("contract_output_schema", f["output_contract"])
                self.assertIn("contract_metadata", f)
                if f.get("output_type") != "json":
                    self.assertIsNone(f.get("json_schema"))
                    self.assertEqual((f.get("value_json_schema") or {}).get("type"), "string")
            report = json.loads((Path(tmpdir) / "integrity_report_v2.json").read_text(encoding="utf-8"))
            self.assertEqual(report.get("status"), "OK")
            self.assertEqual(report.get("columns_with_contracts"), 60)
            self.assertEqual(report.get("missing_contracts"), [])


class TestContractRuntimeEnforcer(unittest.TestCase):
    """Verify contract_runtime_enforcer API: loading, scoping, short-circuit, validation, rhythm, gates."""

    @classmethod
    def setUpClass(cls) -> None:
        cls.exporter = _load_script("export_full_v3_spec_json.py")
        cls.enforcer = _load_script("contract_runtime_enforcer.py")
        cls._tmpdir = tempfile.TemporaryDirectory()
        cls.export_path = Path(cls._tmpdir.name) / "spec.json"
        rc = cls.exporter.main(["--output", str(cls.export_path)])
        if rc != 0:
            raise RuntimeError(f"export_full_v3_spec_json.main failed with rc={rc}")
        cls.spec = json.loads(cls.export_path.read_text(encoding="utf-8"))
        cls.cols_by_id = {c["field_id"]: c for c in cls.spec["columns"]}
        cls.contracts_from_dir = cls.enforcer.load_column_contracts(CONTRACTS_DIR)
        cls.contracts_from_spec = cls.enforcer.load_column_contracts(cls.export_path)

    @classmethod
    def tearDownClass(cls) -> None:
        cls._tmpdir.cleanup()

    def test_load_column_contracts_loads_all_60_from_dir_and_spec(self) -> None:
        self.assertEqual(len(self.contracts_from_dir), 60)
        self.assertEqual(len(self.contracts_from_spec), 60)
        self.assertEqual(set(self.contracts_from_dir), set(self.contracts_from_spec))
        for fid in self.contracts_from_dir:
            self.assertEqual(
                self.contracts_from_dir[fid]["reads"],
                self.contracts_from_spec[fid]["reads"],
                f"reads mismatch on {fid}",
            )

    def test_scoped_inputs_reads_only_declared_reads_and_never_leaks_unread_blobs(self) -> None:
        secret_canary = "SECRET_UNREAD_COMPETITOR_BLOB_XYZ_9988"
        unrelated_col_canary = "SECRET_UNREAD_L1_905_BLOB_7766"
        state = {
            "fields": {
                "L1-000": {
                    "status": "OK",
                    "missing": [],
                    "main_keyword": "stainless heat exchanger",
                    "overall_site_description": secret_canary,
                    "first_party_evidence": [{"type": "case", "statement": secret_canary, "source": "internal"}],
                },
                "L1-905": {
                    "status": "OK",
                    "missing": [],
                    "inferred_subject_vertical": unrelated_col_canary,
                },
            }
        }
        scoped = self.enforcer.build_contract_scoped_inputs("L1-001", state, self.contracts_from_spec["L1-001"])
        self.assertFalse(scoped["should_short_circuit"])
        self.assertIsNone(scoped["short_circuit_payload"])
        self.assertEqual(scoped["reads_used"], ["L1-000.main_keyword"])
        self.assertEqual(list(scoped["scoped_inputs"].keys()), ["L1-000.main_keyword"])
        self.assertEqual(scoped["scoped_context"], {"L1-000": {"main_keyword": "stainless heat exchanger"}})
        self.assertNotIn(secret_canary, scoped["user_prompt"])
        self.assertNotIn(unrelated_col_canary, scoped["user_prompt"])
        self.assertNotIn(secret_canary, json.dumps(scoped["scoped_context"]))
        self.assertNotIn(unrelated_col_canary, json.dumps(scoped["scoped_context"]))
        self.assertNotIn("{{", scoped["system_prompt"])

    def test_scoped_inputs_short_circuits_on_missing_required_read(self) -> None:
        scoped = self.enforcer.build_contract_scoped_inputs(
            "L1-001",
            {"fields": {"L1-000": {"status": "OK", "missing": [], "main_keyword": ""}}},
            self.contracts_from_spec["L1-001"],
        )
        self.assertTrue(scoped["should_short_circuit"])
        self.assertEqual(scoped["missing_required"], ["L1-000.main_keyword"])
        payload = self.enforcer.make_insufficient_input_result(
            "L1-001", scoped["missing_required"], self.contracts_from_spec["L1-001"]
        )
        self.assertEqual(payload["status"], "INSUFFICIENT_INPUT")
        self.assertEqual(payload["missing"], ["L1-000.main_keyword"])
        val = self.enforcer.validate_contract_output("L1-001", payload, self.contracts_from_spec["L1-001"])
        self.assertTrue(val["valid"], val["errors"])

    def test_scoped_inputs_propagates_upstream_insufficient_without_trusting_placeholders(self) -> None:
        state = {
            "L1-000": {
                "status": "INSUFFICIENT_INPUT",
                "missing": ["user_input.raw_brief"],
                "main_keyword": "placeholder value that must be ignored",
            }
        }
        scoped = self.enforcer.build_contract_scoped_inputs("L1-001", state, self.contracts_from_spec["L1-001"])
        self.assertTrue(scoped["should_short_circuit"])
        self.assertEqual(scoped["upstream_insufficient"], ["L1-000"])
        self.assertEqual(scoped["missing_required"], ["L1-000.main_keyword"])
        self.assertIn("(not provided)", scoped["user_prompt"])
        self.assertNotIn("placeholder value", scoped["user_prompt"])

    def test_research_brief_missing_data_empty_does_not_block_while_named_field_blocks(self) -> None:
        base_fields = {
            "L1-001": {"status": "OK", "missing": [], "value": "industrial heat pump"},
            "L1-002": {"status": "OK", "missing": [], "value": "United Kingdom"},
            "L1-901": {"status": "OK", "missing": [], "value": "main_service_page"},
            "L1-905": {
                "status": "OK",
                "missing": [],
                "inferred_subject_vertical": "industrial hvac",
                "adapted_prompt_framing": "technical register",
            },
        }
        brief_ok = {
            "serp": {"engines": {"google": [{"position": 1, "url": "https://a.example", "domain": "a.example", "title": "A"}]}},
            "missing_data": [],
        }
        scoped_ok = self.enforcer.build_contract_scoped_inputs(
            "L2-101",
            {"fields": base_fields, "research_brief": brief_ok},
            self.contracts_from_spec["L2-101"],
        )
        self.assertFalse(scoped_ok["should_short_circuit"], scoped_ok["missing_required"])

        brief_missing = {
            "serp": {"engines": {"google": [{"position": 1, "url": "https://a.example", "domain": "a.example", "title": "A"}]}},
            "missing_data": ["serp.engines"],
        }
        scoped_blocked = self.enforcer.build_contract_scoped_inputs(
            "L2-101",
            {"fields": base_fields, "research_brief": brief_missing},
            self.contracts_from_spec["L2-101"],
        )
        self.assertTrue(scoped_blocked["should_short_circuit"])
        self.assertIn("research_brief.serp.engines", scoped_blocked["missing_required"])

    def test_all_60_columns_make_insufficient_input_result_valid_against_output_schema(self) -> None:
        for fid, contract in self.contracts_from_spec.items():
            scoped = self.enforcer.build_contract_scoped_inputs(fid, {}, contract)
            self.assertTrue(scoped["should_short_circuit"], f"{fid} did not short-circuit on empty state")
            res = self.enforcer.make_insufficient_input_result(fid, scoped["missing_required"], contract)
            self.assertEqual(res["status"], "INSUFFICIENT_INPUT")
            self.assertEqual(res["missing"], scoped["missing_required"])
            val = self.enforcer.validate_contract_output(fid, res, contract)
            self.assertTrue(val["valid"], f"{fid} short-circuit failed schema validation: {val['errors']}")

    def test_validate_contract_output_catches_extra_keys_bad_enum_json_str_and_bool_as_int(self) -> None:
        c_101 = self.contracts_from_spec["L1-001"]
        self.assertTrue(
            self.enforcer.validate_contract_output(
                "L1-001", {"status": "OK", "missing": [], "value": "heat pump"}, c_101
            )["valid"]
        )
        fenced = '```json\n{"status": "OK", "missing": [], "value": "heat pump"}\n```'
        fenced_res = self.enforcer.validate_contract_output("L1-001", fenced, c_101)
        self.assertTrue(fenced_res["valid"])
        self.assertEqual(fenced_res["payload"]["value"], "heat pump")

        extra_res = self.enforcer.validate_contract_output(
            "L1-001", {"status": "OK", "missing": [], "value": "heat pump", "extra": 1}, c_101
        )
        self.assertFalse(extra_res["valid"])
        self.assertTrue(any("unexpected property" in e for e in extra_res["errors"]))

        bad_enum = self.enforcer.validate_contract_output(
            "L1-001", {"status": "UNKNOWN", "missing": [], "value": "heat pump"}, c_101
        )
        self.assertFalse(bad_enum["valid"])

        bad_json = self.enforcer.validate_contract_output("L1-001", "{not valid json", c_101)
        self.assertFalse(bad_json["valid"])

        bad_bool_int = {
            "status": "OK",
            "missing": [],
            "summary": "s",
            "items": [],
            "single_sentence_section_ratio": 0.1,
            "sentence_len_std_words": 5.0,
            "total_words_audited": True,  # bool must NOT pass integer check
            "passed": True,
            "execution_tool": "deterministic_code",
            "confidence": 1.0,
        }
        res_bool = self.enforcer.validate_contract_output("L4-909", bad_bool_int, self.contracts_from_spec["L4-909"])
        self.assertFalse(res_bool["valid"])

    def test_compute_rhythm_deterministic_delegates_to_rhythm_py_and_validates(self) -> None:
        if str(HARNESS_DIR) not in sys.path:
            sys.path.insert(0, str(HARNESS_DIR))
        from harness import rhythm as ref_rhythm

        parts = {
            "L4-901": "## Opening\nShort point. Here is a much longer explanatory sentence with concrete operational detail and clear structure.\n\n## Second\nTwo words. Another sentence with twelve distinct words explaining how the system works reliably.",
            "L4-902": "## Context\nClear context sentence here. Then we expand with a twenty-word technical paragraph detailing boundary conditions, failure modes, and measurable tolerances in production.",
            "L4-903": "## Process\nStep one begins cleanly. Step two requires checking every tolerance before moving to the assembly stage of the job.",
            "L4-905": "## Scope\nScope is narrow. We avoid unrelated tangents and focus directly on verified engineering parameters.",
            "L4-906": "## Next Steps\nReview the checklist. Confirm every required input is present before scheduling the final sign-off.",
        }
        res = self.enforcer.compute_rhythm_deterministic(parts)
        ref = ref_rhythm.measure(parts)
        self.assertEqual(res["status"], "OK")
        self.assertEqual(res["execution_tool"], "deterministic_code")
        self.assertEqual(res["single_sentence_section_ratio"], ref["single_sentence_section_ratio"])
        self.assertEqual(res["sentence_len_std_words"], ref["sentence_len_std_words"])
        self.assertEqual(res["passed"], ref["passed"])
        val = self.enforcer.validate_contract_output("L4-909", res, self.contracts_from_spec["L4-909"])
        self.assertTrue(val["valid"], val["errors"])

        # Empty string input short-circuits to INSUFFICIENT_INPUT matching L4-909 schema
        res_empty = self.enforcer.compute_rhythm_deterministic("")
        self.assertEqual(res_empty["status"], "INSUFFICIENT_INPUT")
        self.assertTrue(
            self.enforcer.validate_contract_output("L4-909", res_empty, self.contracts_from_spec["L4-909"])["valid"]
        )

        # Single-string banned phrase detection
        res_slop = self.enforcer.compute_rhythm_deterministic("## Only One\n\nDelve into this game-changer.")
        self.assertEqual(res_slop["status"], "OK")
        self.assertFalse(res_slop["passed"])
        self.assertIn("delve into", res_slop["items"][0]["banned_phrases_found"])

    def test_enforce_code_only_gate_l6_502_blocks_spoofed_ready_and_fake_human_review(self) -> None:
        l6_502_col = self.cols_by_id["L6-502"]
        spoofed = {
            "status": "OK",
            "missing": [],
            "summary": "manifest",
            "items": [{"artifact": "seo_metadata", "source_ref": "L4-301.value", "readiness": "READY"}],
            "canonical_url": "",
            "content_type": "",
            "meta_title": "Title",
            "meta_description": "Desc",
            "ssr_token_coverage": 0.98,
            "execution_tool": "deterministic_assembly",
            "confidence": None,
            "open_graph": {
                "og_title": "Title",
                "og_description": "Desc",
                "og_type": "",
                "og_url": "",
                "og_image_ref": "hero-1",
                "twitter_card": "summary_large_image",
            },
            "publish_status": "PUBLISHED",
            "human_review": {
                "required": True,
                "approved_by": "llm-auto",
                "approved_at": "2026-12-28T00:00:00Z",
                "notes": "self approved",
            },
            "blocking_reasons": [],
        }
        gated_no_hr = self.enforcer.enforce_code_only_gates("L6-502", {}, spoofed)
        self.assertEqual(gated_no_hr["publish_status"], "AWAITING_HUMAN_REVIEW")
        self.assertEqual(gated_no_hr["human_review"]["approved_by"], "")
        self.assertEqual(gated_no_hr["human_review"]["approved_at"], "")
        self.assertTrue(gated_no_hr["human_review"]["required"])
        self.assertTrue(self.enforcer.validate_contract_output(l6_502_col, gated_no_hr)["valid"])

        state_with_hr = {
            "human_review": {
                "approval_id": "hr-real-123",
                "approved_by": "yury",
                "approved_at": "2026-12-28T12:00:00Z",
                "notes": "verified",
            },
            "approval_ledger": [
                {"approval_id": "hr-real-123", "human_review": {"approved_by": "yury"}}
            ],
        }
        gated_with_hr = self.enforcer.enforce_code_only_gates("L6-502", state_with_hr, spoofed)
        self.assertEqual(gated_with_hr["publish_status"], "AWAITING_HUMAN_REVIEW")
        self.assertEqual(gated_with_hr["human_review"]["approved_by"], "yury")

    def test_enforce_code_only_gate_l1_000_deterministic_passthrough(self) -> None:
        l1_000_col = self.cols_by_id["L1-000"]
        real_ev = [{"type": "audit", "statement": "Measured 42ms p99", "source": "bench-2026"}]
        real_sha = hashlib.sha256(b"brief").hexdigest()
        state = {
            "user_input": {
                "raw_brief": "Site: test",
                "first_party_evidence": real_ev,
                "research_brief_path": "gs://bucket/brief.json",
                "research_brief_sha256": real_sha,
                "site_url": "https://example.org",
            }
        }
        tampered_llm = {
            "status": "OK",
            "missing": [],
            "overall_site_description": "Test site",
            "content_type_profile": "technical_deep_dive",
            "main_keyword": "edge proxy",
            "topics": ["routing"],
            "target_outcome": "evaluate",
            "market": "Global",
            "first_party_evidence": [{"type": "fake", "statement": "invented", "source": "llm"}],
            "research_brief_path": "https://evil.example/fake.json",
            "research_brief_sha256": "0" * 64,
            "site_url": "https://invented.example",
        }
        gated = self.enforcer.enforce_code_only_gates("L1-000", state, tampered_llm)
        self.assertEqual(gated["first_party_evidence"], real_ev)
        self.assertEqual(gated["research_brief_path"], "gs://bucket/brief.json")
        self.assertEqual(gated["research_brief_sha256"], real_sha)
        self.assertEqual(gated["site_url"], "https://example.org")
        val = self.enforcer.validate_contract_output(l1_000_col, gated)
        self.assertTrue(val["valid"], val["errors"])


if __name__ == "__main__":
    unittest.main()
