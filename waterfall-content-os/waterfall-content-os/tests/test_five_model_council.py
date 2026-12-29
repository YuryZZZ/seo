"""Comprehensive verification suite for the Waterfall v2 5-Model Self-Improving Council.

Covers:
  1. Config & field library invariants (5 slots, 6 stages, 60 active fields, text-only, no leaks)
  2. Slot candidate resolution & environment overrides
  3. Proposal schema/DAG/prompt/media validation (positive + all negative rules)
  4. 6-stage consensus runner (dry-run 60/60 campaign, mocked live success, mocked failure
     never-fail guard, S4/S5 self-healing repair, Langfuse recording + never-fail guard)
  5. Langflow v2 exporter & validate_artifacts (positive + negative mutations)
  6. Full 10-node Langflow v2 flow execution simulation (C0 -> C1..C5 -> C6 -> C7 -> C8 -> C9)
     including tampered-media injection and self-healing recovery.
"""

from __future__ import annotations

import copy
import importlib.util
import json
import os
import sys
import types
import unittest
from pathlib import Path

APP_ROOT = Path(__file__).resolve().parents[1]
SCRIPTS_DIR = APP_ROOT / "scripts"
DATA_DIR = APP_ROOT / "data"
IMPORTS_DIR = DATA_DIR / "imports" / "enterprise_v2"

if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))


def _load_module(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, str(path))
    assert spec is not None and spec.loader is not None, f"Unable to load {path}"
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


consensus = _load_module("run_5model_consensus", SCRIPTS_DIR / "run_5model_consensus.py")
seven_stage = _load_module("export_langflow_v2_7stage_flow", SCRIPTS_DIR / "export_langflow_v2_7stage_flow.py")
exporter = _load_module(
    "export_langflow_v2_5model_council_flow",
    SCRIPTS_DIR / "export_langflow_v2_5model_council_flow.py",
)


class FakeLangfuseClient:
    """In-memory Langfuse recorder compatible with run_council_for_field."""

    def __init__(self, *, fail_on_call: bool = False):
        self.configured = True
        self.fail_on_call = fail_on_call
        self.traces: list[dict] = []
        self.spans: list[dict] = []
        self.generations: list[dict] = []
        self.scores: list[dict] = []
        self.improvement_examples: list[dict] = []
        self.prompt_versions: list[dict] = []

    def _maybe_fail(self):
        if self.fail_on_call:
            raise RuntimeError("simulated langfuse outage")

    def log_trace(self, trace_id, name, payload, tags=None):
        self._maybe_fail()
        self.traces.append({"trace_id": trace_id, "name": name, "payload": payload, "tags": tags or []})

    def log_span(self, trace_id, span_id, name, metadata=None):
        self._maybe_fail()
        self.spans.append({"trace_id": trace_id, "span_id": span_id, "name": name, "metadata": metadata or {}})

    def log_generation(self, trace_id, gen_id, name, **kwargs):
        self._maybe_fail()
        self.generations.append({"trace_id": trace_id, "gen_id": gen_id, "name": name, **kwargs})

    def record_score(self, trace_id, name, value, comment=None):
        self._maybe_fail()
        self.scores.append({"trace_id": trace_id, "name": name, "value": value, "comment": comment})

    def record_improvement_example(self, dataset_name, example, prepared_output, metadata=None):
        self._maybe_fail()
        self.improvement_examples.append(
            {
                "dataset_name": dataset_name,
                "example": example,
                "prepared_output": prepared_output,
                "metadata": metadata or {},
            }
        )

    def upsert_prompt_version(
        self,
        prompt_name,
        content,
        labels=None,
        approval_score=None,
        min_approval_score=None,
    ):
        self._maybe_fail()
        self.prompt_versions.append(
            {
                "prompt_name": prompt_name,
                "content": content,
                "labels": labels or [],
                "approval_score": approval_score,
                "min_approval_score": min_approval_score,
            }
        )


class TestConfigAndFieldLibraryInvariants(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.config = consensus.load_council_config()
        cls.library = consensus.load_field_library()
        cls.by_id = {str(f.get("field_id")): f for f in cls.library}

    def test_five_vendor_slots_and_six_stages(self):
        slots = self.config.get("vendor_slots", [])
        stages = self.config.get("protocol_stages", [])
        slot_ids = [s.get("slot_id") for s in slots]
        stage_ids = [s.get("stage_id") for s in stages]
        self.assertEqual(slot_ids, exporter.EXPECTED_SLOT_IDS)
        self.assertEqual(len(slot_ids), 5)
        self.assertEqual(stage_ids, exporter.EXPECTED_STAGE_IDS)
        self.assertEqual(len(stage_ids), 6)

    def test_text_only_and_never_fail_flags(self):
        self.assertTrue(self.config.get("defer_media"))
        self.assertTrue(self.config.get("text_only"))
        self.assertTrue(self.config.get("never_fail_guard"))
        self.assertEqual(self.config.get("min_vendor_slots_required"), 3)
        self.assertEqual(self.config.get("min_consensus_score"), 0.8)
        self.assertEqual(self.config.get("min_approval_score"), 0.9)
        self.assertEqual(self.config.get("langfuse", {}).get("production_label_threshold"), 0.9)
        self.assertEqual(
            self.config.get("schema_dialect"),
            "https://json-schema.org/draft/2020-12/schema",
        )

    def test_no_hardcoded_projects_models_or_media_keys_in_config(self):
        raw = json.dumps(self.config, ensure_ascii=False)
        lowered = raw.lower()
        for forbidden in ("legalai-", "fish.audio", "fish audio", "fish_audio", "fish-audio", "elevenlabs"):
            self.assertNotIn(forbidden, lowered)
        self.assertEqual(exporter._find_forbidden_media_keys(self.config), [])
        forbidden_keys = seven_stage._find_forbidden_keys(self.config)
        non_slot_default = [
            hit for hit in forbidden_keys
            if not (hit.startswith("$.vendor_slots[") and hit.endswith(".primary_model"))
        ]
        self.assertEqual(non_slot_default, [], f"Unexpected forbidden keys: {non_slot_default}")
        for slot in self.config.get("vendor_slots", []):
            self.assertTrue(
                str(slot.get("env_model_key", "")).startswith("COUNCIL_MODEL_"),
                f"Slot {slot.get('slot_id')} must declare COUNCIL_MODEL_* env_model_key",
            )

    def test_field_library_has_60_active_fields_and_core_ids(self):
        active = [f for f in self.library if f.get("is_active")]
        self.assertEqual(len(active), 60)
        self.assertIn("L1-000", self.by_id)
        self.assertIn("L2-101", self.by_id)
        for f in self.library:
            self.assertLessEqual(len(str(f.get("field_id", ""))), 64)
            schema = consensus.get_effective_schema(f)
            self.assertIsInstance(schema, dict)


class TestSlotCandidateResolution(unittest.TestCase):
    def test_empty_env_uses_primary_and_fallbacks(self):
        config = consensus.load_council_config()
        for slot in config["vendor_slots"]:
            res = consensus.resolve_slot_candidates(slot, env={})
            self.assertEqual(res["slot_id"], slot["slot_id"])
            self.assertEqual(res["env_model_key"], slot["env_model_key"])
            self.assertEqual(res["primary"], slot["primary_model"])
            self.assertFalse(res["from_env"])
            self.assertLessEqual(len(res["candidates"]), 3)
            self.assertGreaterEqual(len(res["candidates"]), 1)
            self.assertEqual(res["candidates"][0], res["primary"])
            self.assertEqual(len(res["candidates"]), len(set(res["candidates"])))

    def test_env_override_sets_primary_and_dedupes(self):
        config = consensus.load_council_config()
        claude_slot = next(s for s in config["vendor_slots"] if s["slot_id"] == "claude")
        env = {claude_slot["env_model_key"]: "custom-claude-override"}
        res = consensus.resolve_slot_candidates(claude_slot, env=env)
        self.assertTrue(res["from_env"])
        self.assertEqual(res["primary"], "custom-claude-override")
        self.assertEqual(res["candidates"][0], "custom-claude-override")
        self.assertLessEqual(len(res["candidates"]), 3)
        self.assertEqual(len(res["candidates"]), len(set(res["candidates"])))


class TestProposalValidation(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.config = consensus.load_council_config()
        cls.library = consensus.load_field_library()
        cls.by_id = {str(f.get("field_id")): f for f in cls.library}

    def _valid_proposal_for(self, field_id: str) -> dict:
        field = self.by_id[field_id]
        return consensus._deterministic_proposal(
            field=field,
            field_library=self.library,
            by_id=self.by_id,
            source_tag="unit_test",
        )

    def test_positive_validation_l1_000_and_l2_101(self):
        for fid in ("L1-000", "L2-101"):
            prop = self._valid_proposal_for(fid)
            report = consensus.validate_proposal(
                proposal=prop,
                field=self.by_id[fid],
                field_library=self.library,
                council_config=self.config,
                by_id=self.by_id,
            )
            self.assertTrue(report["valid"], f"{fid} failed: {report['errors']}")
            self.assertEqual(report["errors"], [])

    def test_negative_schema_rules(self):
        field = self.by_id["L1-000"]

        # schema missing / not object
        p = self._valid_proposal_for("L1-000")
        p["schema"] = {}
        r = consensus.validate_proposal(proposal=p, field=field, field_library=self.library, council_config=self.config)
        self.assertIn("schema_missing_or_not_object", r["errors"])

        # dialect mismatch
        p = self._valid_proposal_for("L1-000")
        p["schema"]["$schema"] = "http://json-schema.org/draft-07/schema#"
        r = consensus.validate_proposal(proposal=p, field=field, field_library=self.library, council_config=self.config)
        self.assertIn("schema_dialect_mismatch", r["errors"])

        # root type mismatch (L1-000 authoritative schema expects object)
        p = self._valid_proposal_for("L1-000")
        p["schema"] = {"$schema": consensus.DRAFT_2020_12, "type": "string"}
        r = consensus.validate_proposal(proposal=p, field=field, field_library=self.library, council_config=self.config)
        self.assertTrue(
            any(e == "schema_root_type_must_be_object" or e.startswith("schema_root_type_mismatch") for e in r["errors"]),
            r["errors"],
        )

        # required mismatch
        p = self._valid_proposal_for("L1-000")
        if isinstance(p["schema"].get("required"), list) and p["schema"]["required"]:
            p["schema"]["required"] = []
        else:
            p["schema"]["required"] = ["unexpected_extra_key"]
        r = consensus.validate_proposal(proposal=p, field=field, field_library=self.library, council_config=self.config)
        self.assertIn("schema_required_mismatch", r["errors"])

        # example output invalid against schema
        p = self._valid_proposal_for("L1-000")
        p["schema"] = {
            "$schema": consensus.DRAFT_2020_12,
            "type": "object",
            "properties": {"count": {"type": "integer"}},
            "required": ["count"],
        }
        p["example_output"] = {"count": "not-an-integer"}
        r = consensus.validate_proposal(proposal=p, field=field, field_library=self.library, council_config=self.config)
        self.assertTrue(any(e.startswith("example_output_invalid:") for e in r["errors"]), r["errors"])

    def test_negative_dag_placeholder_media_and_warning_rules(self):
        field = self.by_id["L2-101"]
        base = self._valid_proposal_for("L2-101")

        # self reference + unknown + forward level
        p = copy.deepcopy(base)
        p["depends_on"] = ["L2-101", "L9-999", "L4-901"]
        r = consensus.validate_proposal(proposal=p, field=field, field_library=self.library, council_config=self.config)
        self.assertIn("depends_on_self_reference", r["errors"])
        self.assertIn("depends_on_unknown:L9-999", r["errors"])
        self.assertTrue(any(e.startswith("depends_on_forward_level:") for e in r["errors"]), r["errors"])

        # same-level dependency cycle
        p = copy.deepcopy(base)
        p["depends_on"] = ["L2-101", "L2-102"]
        r = consensus.validate_proposal(proposal=p, field=field, field_library=self.library, council_config=self.config)
        self.assertIn("depends_on_cycle_detected", r["errors"])

        # missing upstream row refs
        p = copy.deepcopy(base)
        p["dynamic_prompt"] = "Static prompt with no row refs"
        r = consensus.validate_proposal(proposal=p, field=field, field_library=self.library, council_config=self.config)
        self.assertTrue(any(e.startswith("missing_upstream_row_refs:") for e in r["errors"]), r["errors"])

        # unresolved placeholder
        p = copy.deepcopy(base)
        p["dynamic_prompt"] = p["dynamic_prompt"] + " {{todo_placeholder}}"
        r = consensus.validate_proposal(proposal=p, field=field, field_library=self.library, council_config=self.config)
        self.assertTrue(any(e.startswith("unresolved_placeholders:") for e in r["errors"]), r["errors"])

        # forbidden media key / marker in schema
        p = copy.deepcopy(base)
        p["schema"] = copy.deepcopy(p["schema"])
        p["schema"]["properties"] = dict(p["schema"].get("properties") or {})
        p["schema"]["properties"]["audio_base64"] = {"type": "string"}
        if isinstance(p["schema"].get("required"), list):
            p["schema"]["required"] = list(p["schema"]["required"]) + ["audio_base64"]
            p["example_output"] = {**p["example_output"], "audio_base64": "data:audio/mp3;base64,AAAA"}
        r = consensus.validate_proposal(proposal=p, field=field, field_library=self.library, council_config=self.config)
        self.assertTrue(any(e.startswith("forbidden_media_payload:") for e in r["errors"]), r["errors"])

        # short instruction warning
        p = copy.deepcopy(base)
        p["instruction"] = "too short"
        r = consensus.validate_proposal(proposal=p, field=field, field_library=self.library, council_config=self.config)
        self.assertIn("short_instruction", r["warnings"])


class TestFiveModelConsensusRunner(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.config = consensus.load_council_config()
        cls.library = consensus.load_field_library()
        cls.by_id = {str(f.get("field_id")): f for f in cls.library}

    def test_dry_run_all_active_campaign_60_of_60(self):
        campaign = consensus.run_council_campaign(
            field_library=self.library,
            council_config=self.config,
            dry_run=True,
        )
        self.assertEqual(campaign["total_fields"], 60)
        self.assertEqual(campaign["passed_fields"], 60)
        self.assertTrue(campaign["all_passed"])
        self.assertTrue(campaign["defer_media"])
        self.assertTrue(campaign["text_only"])
        ids = {r["field_id"] for r in campaign["results"]}
        self.assertIn("L1-000", ids)
        self.assertIn("L2-101", ids)
        for res in campaign["results"]:
            self.assertTrue(res["defer_media"])
            self.assertTrue(res["text_only"])
            s6 = res["s6"]["selfcheck_and_promotion_record"]
            self.assertTrue(s6["promoted"], f"{res['field_id']} did not promote: {s6}")
            self.assertGreaterEqual(s6["selfcheck_score"], 0.9)
            raw_pkg = json.dumps(res["agreement_package"], ensure_ascii=False).lower()
            self.assertNotIn("audio_base64", raw_pkg)
            self.assertNotIn("data:audio/", raw_pkg)
            self.assertNotIn("data:video/", raw_pkg)
            self.assertNotIn("base64,", raw_pkg)

    def test_mocked_live_success_path(self):
        field = self.by_id["L2-101"]
        auth = consensus._deterministic_proposal(
            field=field,
            field_library=self.library,
            by_id=self.by_id,
            source_tag="mock_live_auth",
        )
        auth_schema_for_proposer = dict(auth)
        auth_schema_for_proposer["schema"] = auth["schema"]

        def llm_invoker(*, model_id, system_prompt, user_prompt, temperature, max_tokens, thinking):
            if "reviewer" in system_prompt.lower() or "critically evaluate" in system_prompt.lower():
                return {
                    "content": json.dumps(
                        {
                            "score": 0.96,
                            "issues": [],
                            "strengths": ["Aligned with Draft 2020-12 and DAG"],
                            "preferred_slot_id": "claude",
                        }
                    ),
                    "latency_ms": 42,
                }
            proposal_payload = {
                "instruction": auth["instruction"],
                "dynamic_prompt": auth["dynamic_prompt"],
                "depends_on": list(auth["depends_on"]),
                "schema": copy.deepcopy(auth["schema"]),
                "rationale": f"mocked live proposal from {model_id}",
            }
            return {"content": json.dumps(proposal_payload), "latency_ms": 77}

        langfuse = FakeLangfuseClient()
        res = consensus.run_council_for_field(
            field=field,
            field_library=self.library,
            council_config=self.config,
            dry_run=False,
            llm_invoker=llm_invoker,
            langfuse_client=langfuse,
        )
        self.assertFalse(res["never_fail_guard_triggered"])
        for slot_id in exporter.EXPECTED_SLOT_IDS:
            self.assertEqual(res["s1"]["proposals"][slot_id]["source"], "llm")
            self.assertEqual(res["s1"]["slot_status"][slot_id]["source"], "llm")
            self.assertEqual(res["s2"]["critiques"][slot_id]["source"], "llm")
        self.assertAlmostEqual(res["s2"]["agreement_score"], 0.96, places=4)
        s6 = res["s6"]["selfcheck_and_promotion_record"]
        self.assertTrue(s6["promoted"])
        self.assertGreaterEqual(s6["selfcheck_score"], 0.9)
        self.assertEqual(len(langfuse.traces), 1)
        self.assertEqual(len(langfuse.spans), 1)
        self.assertGreaterEqual(len(langfuse.generations), 10)  # 5 S1 + 5 S2
        score_names = {s["name"] for s in langfuse.scores}
        self.assertTrue(
            {
                "council_agreement_score",
                "schema_validity_score",
                "dag_validity_score",
                "selfcheck_score",
                "vendor_coverage_score",
            }.issubset(score_names)
        )
        self.assertEqual(len(langfuse.prompt_versions), 1)
        self.assertEqual(langfuse.prompt_versions[0]["labels"], ["production"])

    def test_mocked_live_failure_never_fail_guard(self):
        field = self.by_id["L1-000"]

        def failing_invoker(**kwargs):
            raise RuntimeError("simulated upstream outage")

        res = consensus.run_council_for_field(
            field=field,
            field_library=self.library,
            council_config=self.config,
            dry_run=False,
            llm_invoker=failing_invoker,
        )
        self.assertTrue(res["never_fail_guard_triggered"])
        self.assertTrue(res["s1"]["never_fail_guard_triggered"])
        self.assertTrue(res["s2"]["never_fail_guard_triggered"])
        for slot_id in exporter.EXPECTED_SLOT_IDS:
            self.assertEqual(res["s1"]["proposals"][slot_id]["source"], "never_fail_fallback")
            self.assertEqual(res["s2"]["critiques"][slot_id]["source"], "never_fail_fallback")
            self.assertIn("simulated upstream outage", res["s1"]["slot_status"][slot_id]["error"])
        self.assertTrue(res["s5"]["passed"])
        self.assertTrue(res["s6"]["selfcheck_and_promotion_record"]["promoted"])

    def test_s4_detects_breakage_and_s5_self_heals(self):
        field = self.by_id["L2-101"]
        auth = consensus._deterministic_proposal(
            field=field,
            field_library=self.library,
            by_id=self.by_id,
            source_tag="unit_test",
        )
        broken = copy.deepcopy(auth)
        broken["depends_on"] = ["L2-101", "L9-999"]
        broken["dynamic_prompt"] = "Missing upstream refs {{todo_placeholder}}"
        broken["schema"] = copy.deepcopy(broken["schema"])
        broken["schema"]["properties"] = dict(broken["schema"].get("properties") or {})
        broken["schema"]["properties"]["audio_base64"] = {"type": "string"}
        broken["example_output"] = dict(broken["example_output"] or {})
        broken["example_output"]["audio_base64"] = "data:audio/mp3;base64,AAAA"

        audit = consensus.run_s4_schema_and_dag_audit(
            field=field,
            field_library=self.library,
            merged_proposal=broken,
            council_config=self.config,
        )
        self.assertFalse(audit["passed"])
        self.assertFalse(audit["audit_report"]["valid"])

        repair = consensus.run_s5_self_healing_repair(
            field=field,
            field_library=self.library,
            merged_proposal=broken,
            audit_report=audit["audit_report"],
            council_config=self.config,
        )
        self.assertTrue(repair["passed"])
        self.assertTrue(repair["final_audit"]["valid"])
        self.assertTrue(repair["repairs_applied"])
        healed_json = json.dumps(repair["repaired_agreement_package"], ensure_ascii=False).lower()
        self.assertNotIn("audio_base64", healed_json)
        self.assertNotIn("todo_placeholder", healed_json)
        self.assertNotIn("l9-999", healed_json)

    def test_langfuse_outage_never_fail_guard(self):
        field = self.by_id["L1-000"]
        fail_client = FakeLangfuseClient(fail_on_call=True)
        res = consensus.run_council_for_field(
            field=field,
            field_library=self.library,
            council_config=self.config,
            dry_run=True,
            langfuse_client=fail_client,
        )
        s6 = res["s6"]["selfcheck_and_promotion_record"]
        self.assertTrue(s6["never_fail_langfuse_guard"])
        self.assertTrue(s6["promoted"])
        self.assertTrue(res["never_fail_guard_triggered"])


class TestLangflowV2Exporter(unittest.TestCase):
    def test_dry_run_export_and_validation(self):
        summary = exporter.export_all(dry_run=True)
        self.assertEqual(summary["status"], "ok")
        self.assertTrue(summary["dry_run"])
        self.assertEqual(summary["active_field_count"], 60)
        self.assertEqual(summary["flow_node_count"], 10)
        self.assertEqual(summary["flow_edge_count"], 13)
        self.assertTrue(summary["zero_hardcoded_model_ids"])
        self.assertTrue(summary["defer_media"])
        self.assertTrue(summary["text_only"])
        self.assertTrue(summary["never_fail_guard"])

        contract_path = Path(summary["contract_path"])
        flow_path = Path(summary["flow_path"])
        self.assertTrue(contract_path.exists())
        self.assertTrue(flow_path.exists())
        contract = json.loads(contract_path.read_text(encoding="utf-8"))
        flow = json.loads(flow_path.read_text(encoding="utf-8"))
        exporter.validate_artifacts(contract, flow)

    def test_embedded_catalog_matches_field_library_and_is_v4_8_17(self):
        import re

        from council_v2.embedded_catalog import build_catalog_dict, decode_embedded_catalog_b85

        flow_path = IMPORTS_DIR / "langflow_v2_5model_council_flow.json"
        contract_path = IMPORTS_DIR / "langflow_5model_council_contract.json"
        flow = json.loads(flow_path.read_text(encoding="utf-8"))
        contract = json.loads(contract_path.read_text(encoding="utf-8"))

        self.assertEqual(contract["architecture_version"], "4.8.17")
        self.assertEqual(contract["contract_version"], "2026.12-v4.8.17")
        self.assertEqual(flow["metadata"]["architecture_version"], "4.8.17")
        self.assertEqual(flow["metadata"]["contract_version"], "2026.12-v4.8.17")
        config = json.loads((IMPORTS_DIR / "five_model_council_config_v2.json").read_text(encoding="utf-8"))
        self.assertIn("v4.8.17", config["description"])
        self.assertNotIn("v4.8.11", config["description"])
        self.assertIn("v4.8.17", contract["description"])
        self.assertNotIn("v4.8.11", contract["description"])

        payloads = set(re.findall(r"[0-9a-f]{200,}", json.dumps(flow)))
        self.assertEqual(len(payloads), 1, "Expected one embedded catalog payload in the flow")
        embedded = decode_embedded_catalog_b85(next(iter(payloads)))
        expected = build_catalog_dict(sanitize_schemas=False)

        self.assertEqual(embedded["all_field_ids"], expected["all_field_ids"])
        self.assertEqual(embedded["levels"], expected["levels"])
        self.assertEqual(embedded["primary_prop"], expected["primary_prop"])
        self.assertEqual(embedded["active_fields"], expected["active_fields"])
        self.assertEqual(len(embedded["active_fields"]), 60)
        for fid in ("L4-910", "L5-913", "L6-502"):
            self.assertIn(fid, embedded["active_fields"])

    def test_validate_artifacts_catches_negative_mutations(self):
        contract = exporter.build_contract()
        flow = exporter.build_langflow_v2_flow(contract)
        exporter.validate_artifacts(contract, flow)

        # 1. Missing node
        bad_flow = copy.deepcopy(flow)
        bad_flow["data"]["nodes"].pop()
        with self.assertRaises(ValueError):
            exporter.validate_artifacts(contract, bad_flow)

        # 2. RTL edge
        bad_flow = copy.deepcopy(flow)
        first_edge = bad_flow["data"]["edges"][0]
        first_edge["source"] = "C9_Langfuse_SelfCheck_Promote"
        first_edge["target"] = "C0_Field_Spec_Schema_Sampler"
        with self.assertRaises(ValueError):
            exporter.validate_artifacts(contract, bad_flow)

        # 3. Hardcoded project leak
        bad_contract = copy.deepcopy(contract)
        bad_contract["council_name"] = "council legalai-480809"
        with self.assertRaises(ValueError):
            exporter.validate_artifacts(bad_contract, flow)

        # 4. Forbidden media key
        bad_contract = copy.deepcopy(contract)
        bad_contract["fish_audio"] = {"enabled": True}
        with self.assertRaises(ValueError):
            exporter.validate_artifacts(bad_contract, flow)

        # 5. defer_media disabled in contract
        bad_contract = copy.deepcopy(contract)
        bad_contract["defer_media"] = False
        with self.assertRaises(ValueError):
            exporter.validate_artifacts(bad_contract, flow)

    def test_data_handle_template_fields_use_valid_langflow_v2_schema(self):
        contract = exporter.build_contract()
        flow = exporter.build_langflow_v2_flow(contract)
        data_fields = []
        for node in flow["data"]["nodes"]:
            nid = node["id"]
            template = node["data"]["node"]["template"]
            for fname, fspec in template.items():
                if not isinstance(fspec, dict):
                    continue
                self.assertNotEqual(
                    fspec.get("type"),
                    "Data",
                    f"{nid}.{fname} must not use invalid Langflow v2 type 'Data'",
                )
                if "input_types" in fspec and "Data" in (fspec.get("input_types") or []):
                    data_fields.append((nid, fname, fspec))
                    self.assertEqual(fspec.get("type"), "other")
                    self.assertEqual(fspec.get("_input_type"), "HandleInput")
                    self.assertEqual(fspec.get("input_types"), ["Data"])
                    self.assertIs(fspec.get("list"), False)
                    self.assertEqual(fspec.get("value"), "")
        self.assertEqual(len(data_fields), 13)

        # Mutating any Data handle back to type='Data' must fail validation
        bad_flow = copy.deepcopy(flow)
        c1_template = bad_flow["data"]["nodes"][1]["data"]["node"]["template"]
        c1_template["field_spec_package"]["type"] = "Data"
        with self.assertRaises(ValueError):
            exporter.validate_artifacts(contract, bad_flow)

        # Mutating HandleInput metadata must also fail validation
        bad_flow2 = copy.deepcopy(flow)
        c1_template2 = bad_flow2["data"]["nodes"][1]["data"]["node"]["template"]
        c1_template2["field_spec_package"]["_input_type"] = "DataInput"
        with self.assertRaises(ValueError):
            exporter.validate_artifacts(contract, bad_flow2)


class _LangflowStubData:
    def __init__(self, data=None):
        self.data = data


class _LangflowStubComponent:
    pass


class TestLangflowComponentSimulation(unittest.TestCase):
    """Executes the actual embedded Python code of all 10 flow nodes end-to-end."""

    def _run_flow_nodes(self, field_id: str, tamper_media: bool = False) -> dict:
        flow_path = IMPORTS_DIR / "langflow_v2_5model_council_flow.json"
        flow = json.loads(flow_path.read_text(encoding="utf-8"))
        nodes = {n["id"]: n for n in flow["data"]["nodes"]}
        self.assertEqual(len(nodes), 10)

        # Build minimal langflow stubs
        langflow_pkg = types.ModuleType("langflow")
        langflow_custom = types.ModuleType("langflow.custom")
        langflow_custom.Component = _LangflowStubComponent
        langflow_io = types.ModuleType("langflow.io")
        for cls_name in (
            "BoolInput",
            "DataInput",
            "FloatInput",
            "IntInput",
            "MultilineInput",
            "Output",
            "SecretStrInput",
            "StrInput",
        ):
            setattr(langflow_io, cls_name, type(cls_name, (), {"__init__": lambda self, *a, **kw: None}))
        langflow_schema = types.ModuleType("langflow.schema")
        langflow_schema.Data = _LangflowStubData
        langflow_pkg.custom = langflow_custom
        langflow_pkg.io = langflow_io
        langflow_pkg.schema = langflow_schema

        stub_modules = {
            "langflow": langflow_pkg,
            "langflow.custom": langflow_custom,
            "langflow.io": langflow_io,
            "langflow.schema": langflow_schema,
        }
        saved_modules = {k: sys.modules.get(k) for k in stub_modules}
        saved_env = os.environ.get("FIELD_LIBRARY_PATH")
        try:
            sys.modules.update(stub_modules)
            os.environ["FIELD_LIBRARY_PATH"] = str(IMPORTS_DIR / "field_library_v2.json")

            instances = {}
            for nid, node in nodes.items():
                template = node["data"]["node"]["template"]
                code = template["code"]["value"]
                ns: dict = {}
                exec(compile(code, f"<{nid}>", "exec"), ns)  # noqa: S102
                node_type = node["data"]["type"]
                cls = ns[node_type]
                inst = cls()
                for k, v in template.items():
                    if k == "code":
                        continue
                    if isinstance(v, dict) and "value" in v:
                        setattr(inst, k, copy.deepcopy(v["value"]))
                instances[nid] = inst

            # C0 -> field_spec_package
            instances["C0_Field_Spec_Schema_Sampler"].field_id = field_id
            field_cmd = instances["C0_Field_Spec_Schema_Sampler"].build_field_spec()
            self.assertEqual(field_cmd.data["field_id"], field_id)
            self.assertTrue(field_cmd.data["defer_media"])
            self.assertTrue(field_cmd.data["text_only"])

            # C1..C5 -> proposal_package
            slot_outputs = {}
            for cid, attr in (
                ("C1_Slot_Claude", "claude_proposal"),
                ("C2_Slot_OpenAI", "openai_proposal"),
                ("C3_Slot_Vertex_Gemini", "gemini_proposal"),
                ("C4_Slot_Qwen_Token_Plan", "qwen_proposal"),
                ("C5_Slot_Chinese_LLM", "chinese_proposal"),
            ):
                inst = instances[cid]
                inst.field_spec_package = field_cmd
                out = inst.build_proposal()
                self.assertTrue(out.data["defer_media"])
                self.assertTrue(out.data["text_only"])
                self.assertEqual(out.data["field_id"], field_id)
                slot_outputs[attr] = out

            # C6 merge
            c6 = instances["C6_Consensus_Merge"]
            for attr, out in slot_outputs.items():
                setattr(c6, attr, out)
            merged = c6.merge_proposals()
            self.assertEqual(merged.data["field_id"], field_id)
            self.assertEqual(merged.data["vendor_slots_received"], 5)
            self.assertTrue(merged.data["defer_media"])
            self.assertTrue(merged.data["text_only"])

            # Optional tamper step: inject forbidden media before C7
            if tamper_media:
                tampered = copy.deepcopy(merged.data)
                tampered["audio_base64"] = "data:audio/mp3;base64,AAAA"
                tampered["rendered_media_url"] = "https://example.com/rendered.mp4"
                merged = _LangflowStubData(data=tampered)

            # C7 audit
            c7 = instances["C7_Schema_Dag_Audit"]
            c7.merged_proposal = merged
            audit = c7.audit_merged_proposal()
            self.assertTrue(audit.data["defer_media"])
            self.assertTrue(audit.data["text_only"])

            # C8 repair
            c8 = instances["C8_Self_Healing_Repair"]
            c8.audit_report = audit
            repaired = c8.repair_package()
            self.assertTrue(repaired.data["defer_media"])
            self.assertTrue(repaired.data["text_only"])

            # C9 Langfuse self-check & promote
            c9 = instances["C9_Langfuse_SelfCheck_Promote"]
            c9.repaired_package = repaired
            promoted = c9.selfcheck_and_promote()
            self.assertTrue(promoted.data["defer_media"])
            self.assertTrue(promoted.data["text_only"])

            return {
                "field_spec": field_cmd.data,
                "props": {k: v.data for k, v in slot_outputs.items()},
                "merged": merged.data,
                "audit": audit.data,
                "repaired": repaired.data,
                "promoted": promoted.data,
            }
        finally:
            for k, orig in saved_modules.items():
                if orig is None:
                    sys.modules.pop(k, None)
                else:
                    sys.modules[k] = orig
            if saved_env is None:
                os.environ.pop("FIELD_LIBRARY_PATH", None)
            else:
                os.environ["FIELD_LIBRARY_PATH"] = saved_env

    def test_full_10_node_flow_l1_000_and_l2_101(self):
        for fid in ("L1-000", "L2-101"):
            res = self._run_flow_nodes(fid, tamper_media=False)
            self.assertTrue(res["audit"]["valid"], f"{fid}: {res['audit']['errors']}")
            self.assertTrue(res["audit"]["media_clean"])
            self.assertEqual(res["audit"]["errors"], [])
            self.assertTrue(res["repaired"]["valid_after_repair"])
            self.assertEqual(res["repaired"]["remaining_errors"], [])
            self.assertFalse(res["repaired"]["never_fail_guard_triggered"])
            self.assertTrue(res["promoted"]["promoted"])
            self.assertGreaterEqual(res["promoted"]["selfcheck_score"], 0.9)
            self.assertEqual(res["promoted"]["promotion_label"], "production_candidate")
            self.assertTrue(res["promoted"]["defer_media"])
            self.assertTrue(res["promoted"]["text_only"])

    def test_tampered_media_stripped_and_promoted_by_c7_c8_c9(self):
        res = self._run_flow_nodes("L1-000", tamper_media=True)
        self.assertFalse(res["audit"]["valid"])
        self.assertFalse(res["audit"]["media_clean"])
        self.assertTrue(any("audio_base64" in e for e in res["audit"]["errors"]), res["audit"]["errors"])
        self.assertTrue(res["repaired"]["repaired"])
        self.assertTrue(res["repaired"]["valid_after_repair"])
        self.assertEqual(res["repaired"]["remaining_errors"], [])
        pkg = res["repaired"]["agreement_package"]
        self.assertNotIn("audio_base64", pkg)
        self.assertNotIn("rendered_media_url", pkg)
        self.assertTrue(res["promoted"]["promoted"])
        self.assertGreaterEqual(res["promoted"]["selfcheck_score"], 0.9)
        self.assertEqual(res["promoted"]["promotion_label"], "production_candidate")


if __name__ == "__main__":
    unittest.main()
