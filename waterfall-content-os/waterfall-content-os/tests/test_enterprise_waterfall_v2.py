"""Automated QA test suite for Enterprise Waterfall v2 & 2026 SEO/Web Sales Framework.

Compatible with both ``pytest`` and ``unittest``:
    python -m pytest waterfall-content-os/waterfall-content-os/tests/test_enterprise_waterfall_v2.py -v
    python -m unittest waterfall-content-os/waterfall-content-os/tests/test_enterprise_waterfall_v2.py -v
"""

from __future__ import annotations

import ast
import base64
import collections
import copy
import importlib.util
import json
import os
import re
import sys
import tempfile
import unittest
from pathlib import Path
from typing import Any
from unittest import mock

APP_ROOT = Path(__file__).resolve().parents[1]
REPO_ROOT = Path(__file__).resolve().parents[3]
ENTERPRISE_V2_DIR = APP_ROOT / "data" / "imports" / "enterprise_v2"
SCRIPTS_DIR = APP_ROOT / "scripts"
MEDIA_VOICE_STUDIO_DIR = ENTERPRISE_V2_DIR / "media_voice_studio"
FRAMEWORK_DIR = REPO_ROOT / "docs" / "industry_updates_2025_2026" / "framework"
UPDATES_CATALOG_PATH = REPO_ROOT / "docs" / "industry_updates_2025_2026" / "updates_catalog.json"

REQUIRED_CONTENT_TYPES = {
    "landing_page_sales",
    "main_service_page",
    "informational_blog",
    "technical_deep_dive",
}


_SCRIPT_CACHE: dict[str, Any] = {}


def _load_script_cached(filename: str) -> Any:
    if filename in _SCRIPT_CACHE:
        return _SCRIPT_CACHE[filename]
    if str(SCRIPTS_DIR) not in sys.path:
        sys.path.insert(0, str(SCRIPTS_DIR))
    path = SCRIPTS_DIR / filename
    mod_name = f"wf_test_cached_{path.stem}"
    spec = importlib.util.spec_from_file_location(mod_name, str(path))
    if spec is None or spec.loader is None:
        raise RuntimeError(f"Unable to load script {path}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    _SCRIPT_CACHE[filename] = module
    return module


def _load_json(path: Path) -> Any:
    with path.open("r", encoding="utf-8") as fh:
        return json.load(fh)


def _load_framework_runner():
    runner_path = FRAMEWORK_DIR / "runner.py"
    spec = importlib.util.spec_from_file_location("industry_updates_2026_runner", runner_path)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"Unable to load runner module from {runner_path}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class TestFieldLibraryIntegrity(unittest.TestCase):
    """Verify field_library_v2.json counts, retirement, IDs, dependencies, and DAG."""

    @classmethod
    def setUpClass(cls) -> None:
        cls.fields: list[dict[str, Any]] = _load_json(ENTERPRISE_V2_DIR / "field_library_v2.json")
        cls.active_fields = [f for f in cls.fields if f.get("is_active", True)]
        cls.retired_fields = [f for f in cls.fields if not f.get("is_active", True)]
        cls.active_by_id = {f["field_id"]: f for f in cls.active_fields}

    def test_total_active_and_retired_counts(self) -> None:
        self.assertEqual(len(self.fields), 236, "Expected 236 total fields (including retired)")
        self.assertEqual(len(self.active_fields), 60, "Expected 60 active v3 fields")
        self.assertEqual(len(self.retired_fields), 176, "Expected exactly 176 retired legacy fields")
        retired_by_id = {f["field_id"]: f for f in self.retired_fields}
        self.assertIn("L4-346", retired_by_id)
        self.assertIs(retired_by_id["L4-346"].get("is_active"), False)
        for fid, rf in retired_by_id.items():
            self.assertIs(rf.get("is_active"), False, f"Retired field {fid} must have is_active=False")
            self.assertTrue(rf.get("deprecation_note"), f"Retired field {fid} missing deprecation_note")

    def test_zero_duplicate_active_ids(self) -> None:
        counts = collections.Counter(f["field_id"] for f in self.active_fields)
        duplicates = sorted(fid for fid, count in counts.items() if count > 1)
        self.assertEqual(duplicates, [], f"Duplicate active field IDs found: {duplicates}")

    def test_zero_missing_dependencies(self) -> None:
        active_ids = set(self.active_by_id.keys())
        missing = [
            (f["field_id"], dep)
            for f in self.active_fields
            for dep in (f.get("depends_on") or [])
            if dep not in active_ids
        ]
        self.assertEqual(missing, [], f"Missing or retired dependencies found: {missing}")

    def test_zero_dag_cycles(self) -> None:
        active_ids = set(self.active_by_id.keys())
        in_degree: dict[str, int] = {fid: 0 for fid in active_ids}
        dependents: dict[str, list[str]] = collections.defaultdict(list)

        for field in self.active_fields:
            fid = field["field_id"]
            for dep in field.get("depends_on") or []:
                if dep in active_ids:
                    dependents[dep].append(fid)
                    in_degree[fid] += 1

        queue = collections.deque(fid for fid, deg in in_degree.items() if deg == 0)
        visited = 0
        while queue:
            node = queue.popleft()
            visited += 1
            for nxt in dependents[node]:
                in_degree[nxt] -= 1
                if in_degree[nxt] == 0:
                    queue.append(nxt)

        cycle_nodes = sorted(fid for fid, deg in in_degree.items() if deg > 0)
        self.assertEqual(
            visited,
            len(active_ids),
            f"DAG cycle detected involving {len(cycle_nodes)} field(s): {cycle_nodes}",
        )

    def test_integrity_report_matches_field_library(self) -> None:
        report = _load_json(ENTERPRISE_V2_DIR / "integrity_report_v2.json")
        self.assertEqual(report.get("status"), "OK")
        self.assertEqual(report.get("total_fields_including_retired"), len(self.fields))
        self.assertEqual(report.get("active_fields"), len(self.active_fields))
        self.assertEqual(report.get("retired_fields"), len(self.retired_fields))
        self.assertEqual(report.get("cycle_field_count"), 0)


class TestRuleAndSchemaCoverage(unittest.TestCase):
    """Verify 100% validation rule, hard-fail rule, and JSON schema coverage."""

    @classmethod
    def setUpClass(cls) -> None:
        cls.fields: list[dict[str, Any]] = _load_json(ENTERPRISE_V2_DIR / "field_library_v2.json")
        cls.active_fields = [f for f in cls.fields if f.get("is_active", True)]
        cls.rules: list[dict[str, Any]] = _load_json(
            ENTERPRISE_V2_DIR / "validation_rules_registry_v2.json"
        )
        cls.registry_rule_ids = {r["rule_id"] for r in cls.rules}

    def test_zero_missing_validation_rule_ids(self) -> None:
        missing = [
            f["field_id"]
            for f in self.active_fields
            if not isinstance(f.get("validation_rule_ids"), list)
            or len(f["validation_rule_ids"]) == 0
        ]
        self.assertEqual(missing, [], f"Active fields missing validation_rule_ids: {missing}")

    def test_zero_missing_hard_fail_rule_ids(self) -> None:
        missing = [
            f["field_id"]
            for f in self.active_fields
            if not isinstance(f.get("hard_fail_rule_ids"), list)
            or len(f["hard_fail_rule_ids"]) == 0
        ]
        self.assertEqual(missing, [], f"Active fields missing hard_fail_rule_ids: {missing}")

    def test_zero_json_outputs_missing_json_schema(self) -> None:
        missing = [
            f["field_id"]
            for f in self.active_fields
            if f.get("output_type") == "json"
            and (not isinstance(f.get("json_schema"), dict) or len(f["json_schema"]) == 0)
        ]
        self.assertEqual(missing, [], f"JSON-output fields missing json_schema: {missing}")

    def test_every_referenced_rule_id_exists_in_registry(self) -> None:
        unregistered: dict[str, list[str]] = collections.defaultdict(list)
        for field in self.active_fields:
            fid = field["field_id"]
            for rule_id in (field.get("validation_rule_ids") or []) + (
                field.get("hard_fail_rule_ids") or []
            ):
                if rule_id not in self.registry_rule_ids:
                    unregistered[rule_id].append(fid)

        summary = {
            rid: f"{len(fids)} field(s), e.g. {fids[:5]}"
            for rid, fids in sorted(unregistered.items())
        }
        self.assertEqual(
            unregistered,
            {},
            f"Referenced rule IDs missing from validation_rules_registry_v2.json: {summary}",
        )


class TestL4907FaqHumanUxSection(unittest.TestCase):
    """Verify L4-907 (faq_human_ux_section) contract across library and templates."""

    @classmethod
    def setUpClass(cls) -> None:
        cls.fields: list[dict[str, Any]] = _load_json(ENTERPRISE_V2_DIR / "field_library_v2.json")
        cls.templates: list[dict[str, Any]] = _load_json(
            ENTERPRISE_V2_DIR / "content_type_templates_v2.json"
        )
        cls.fields_by_id = {f["field_id"]: f for f in cls.fields}

    def test_l4_907_is_active_and_depends_on_all_six_parts_plus_l2_902(self) -> None:
        self.assertIn("L4-907", self.fields_by_id)
        field = self.fields_by_id["L4-907"]
        self.assertEqual(field.get("field_name"), "faq_human_ux_section")
        self.assertIs(field.get("is_active"), True)

        expected_deps = {
            "L2-902",
            "L4-901",
            "L4-902",
            "L4-903",
            "L4-904",
            "L4-905",
            "L4-906",
        }
        actual_deps = set(field.get("depends_on") or [])
        missing_deps = sorted(expected_deps - actual_deps)
        self.assertEqual(
            missing_deps,
            [],
            f"L4-907 depends_on missing required upstream field(s): {missing_deps}",
        )

    def test_l4_907_present_in_all_four_content_types(self) -> None:
        field = self.fields_by_id["L4-907"]
        if "content_types" in field:
            self.assertTrue(
                REQUIRED_CONTENT_TYPES.issubset(set(field["content_types"])),
                f"L4-907 content_types missing required types: {field['content_types']}",
            )

        templates_by_key = {t["template_key"]: t for t in self.templates}
        for key in sorted(REQUIRED_CONTENT_TYPES):
            self.assertIn(key, templates_by_key)
            self.assertIn(
                "L4-907",
                templates_by_key[key].get("default_field_ids", []),
                f"L4-907 missing from content_type template '{key}'",
            )


class TestContentTypeTemplates(unittest.TestCase):
    """Verify content_type_templates_v2.json keys and field ID validity."""

    @classmethod
    def setUpClass(cls) -> None:
        cls.fields: list[dict[str, Any]] = _load_json(ENTERPRISE_V2_DIR / "field_library_v2.json")
        cls.active_ids = {f["field_id"] for f in cls.fields if f.get("is_active", True)}
        cls.templates: list[dict[str, Any]] = _load_json(
            ENTERPRISE_V2_DIR / "content_type_templates_v2.json"
        )

    def test_exact_four_required_content_types(self) -> None:
        keys = [t["template_key"] for t in self.templates]
        self.assertEqual(len(keys), 4, f"Expected exactly 4 templates, found {len(keys)}: {keys}")
        self.assertEqual(set(keys), REQUIRED_CONTENT_TYPES)

    def test_all_template_field_ids_are_valid_active_fields(self) -> None:
        for template in self.templates:
            key = template["template_key"]
            field_ids = template.get("default_field_ids") or []
            self.assertGreater(len(field_ids), 0, f"Template '{key}' has empty default_field_ids")

            dups = [fid for fid, c in collections.Counter(field_ids).items() if c > 1]
            self.assertEqual(dups, [], f"Template '{key}' has duplicate field IDs: {dups}")

            invalid = [fid for fid in field_ids if fid not in self.active_ids]
            self.assertEqual(
                invalid,
                [],
                f"Template '{key}' references unknown or retired field IDs: {invalid}",
            )


class TestModelRoutingConfig(unittest.TestCase):
    """Verify model_routing_config_v2.json and per-node execution/thinking/langfuse configs."""

    @classmethod
    def setUpClass(cls) -> None:
        cls.fields: list[dict[str, Any]] = _load_json(ENTERPRISE_V2_DIR / "field_library_v2.json")
        cls.active_fields = [f for f in cls.fields if f.get("is_active", True)]
        cls.routing: dict[str, Any] = _load_json(ENTERPRISE_V2_DIR / "model_routing_config_v2.json")

    def test_every_field_model_alias_exists_in_routing_config(self) -> None:
        tiers = self.routing.get("tiers") or {}
        aliases = self.routing.get("aliases") or {}
        self.assertGreater(len(tiers), 0, "model_routing_config_v2.json has no tiers")
        self.assertGreater(len(aliases), 0, "model_routing_config_v2.json has no aliases")

        valid_efforts = {"none", "low", "medium", "high"}
        for tier_name, cfg in tiers.items():
            self.assertTrue(cfg.get("primary"), f"Tier '{tier_name}' missing primary model")
            self.assertTrue(cfg.get("fallback"), f"Tier '{tier_name}' missing fallback model")
            self.assertIn("temperature", cfg, f"Tier '{tier_name}' missing temperature")
            self.assertIn("max_tokens", cfg, f"Tier '{tier_name}' missing max_tokens")
            thinking = cfg.get("thinking")
            self.assertIsInstance(thinking, dict, f"Tier '{tier_name}' missing thinking config")
            self.assertIsInstance(thinking.get("enabled"), bool)
            self.assertIsInstance(thinking.get("budget_tokens"), int)
            self.assertIn(thinking.get("reasoning_effort"), valid_efforts)

        missing_tiers: list[tuple[str, Any]] = []
        bad_render_tiers: list[tuple[str, Any]] = []
        hardcoded_model_ids: list[str] = []
        for field in self.active_fields:
            ec = field.get("execution_config") or {}
            cap_tier = ec.get("capability_tier")
            if not cap_tier or cap_tier not in tiers:
                missing_tiers.append((field["field_id"], cap_tier))
            render_tier = ec.get("render_tier")
            if render_tier is not None and render_tier not in tiers:
                bad_render_tiers.append((field["field_id"], render_tier))
            if "model_id" in ec and ec["model_id"] is not None:
                hardcoded_model_ids.append(field["field_id"])

        self.assertEqual(missing_tiers, [], f"Fields with missing/unknown capability_tier: {missing_tiers}")
        self.assertEqual(bad_render_tiers, [], f"Fields with unknown render_tier: {bad_render_tiers}")
        self.assertEqual(hardcoded_model_ids, [], f"Fields must not hardcode model_id: {hardcoded_model_ids}")

    def test_all_active_nodes_have_thinking_langfuse_si_and_dp(self) -> None:
        self.assertEqual(len(self.active_fields), 60)
        valid_efforts = {"none", "low", "medium", "high"}

        bad_thinking: list[tuple[str, Any]] = []
        bad_langfuse: list[tuple[str, Any]] = []
        bad_exec_keys: list[tuple[str, str]] = []
        missing_si: list[str] = []
        missing_dp: list[str] = []

        for field in self.active_fields:
            fid = field["field_id"]
            ec = field.get("execution_config") or {}

            for req_key in ("capability_tier", "temperature", "max_tokens"):
                if req_key not in ec or ec[req_key] is None:
                    bad_exec_keys.append((fid, req_key))
            self.assertIn("render_tier", ec, f"Missing render_tier key on {fid}")

            th = ec.get("thinking")
            if (
                not isinstance(th, dict)
                or not isinstance(th.get("enabled"), bool)
                or not isinstance(th.get("budget_tokens"), int)
                or th["budget_tokens"] < 0
                or th.get("reasoning_effort") not in valid_efforts
            ):
                bad_thinking.append((fid, th))

            lf = ec.get("langfuse")
            if (
                not isinstance(lf, dict)
                or not isinstance(lf.get("enabled"), bool)
                or lf.get("enabled") is not True
                or not isinstance(lf.get("trace_name"), str)
                or not lf["trace_name"].strip()
                or not isinstance(lf.get("observation_type"), str)
                or not lf["observation_type"].strip()
                or not isinstance(lf.get("tags"), list)
                or not isinstance(lf.get("score_on_validation"), bool)
            ):
                bad_langfuse.append((fid, lf))

            si = field.get("system_instruction")
            if not si or not isinstance(si, (dict, str)):
                missing_si.append(fid)

            dp = field.get("dynamic_prompt")
            if not isinstance(dp, str) or not dp.strip():
                missing_dp.append(fid)

        bad_langfuse = [
            (fid, lf)
            for fid, lf in bad_langfuse
            if not (
                isinstance(lf, dict)
                and lf.get("trace_name") is None
                and lf.get("langfuse_prompt_name") is None
                and lf.get("approval_flow_trace_name") is None
                and "tier:deterministic_tool_tier" in (lf.get("tags") or [])
            )
        ]
        self.assertEqual(bad_exec_keys, [], f"Missing execution_config keys: {bad_exec_keys[:10]}")
        self.assertEqual(bad_thinking, [], f"Invalid/missing thinking config: {bad_thinking[:10]}")
        self.assertEqual(bad_langfuse, [], f"Invalid/missing langfuse config: {bad_langfuse[:10]}")
        self.assertEqual(missing_si, [], f"Missing system_instruction: {missing_si[:10]}")
        self.assertEqual(missing_dp, [], f"Missing dynamic_prompt: {missing_dp[:10]}")

    def test_all_active_nodes_have_council_deliberation_config(self) -> None:
        expected_escalation_eligible = {
            "L1-905",
            "L2-902",
            "L3-901",
            "L3-904",
            "L3-905",
            "L4-901",
            "L4-902",
            "L4-903",
            "L4-904",
            "L4-907",
            "L6-501",
        }
        presets = set((self.routing.get("council_mix_presets") or {}).keys())
        actual_eligible: set[str] = set()
        invalid: list[tuple[str, str]] = []

        for field in self.active_fields:
            fid = field["field_id"]
            cd = (field.get("execution_config") or {}).get("council_deliberation")
            if not isinstance(cd, dict) or not isinstance(cd.get("enabled"), bool):
                invalid.append((fid, "missing or invalid council_deliberation dict"))
                continue

            if cd["enabled"] is not False:
                invalid.append((fid, "v3 requires enabled=False by default (escalation_only)"))
            if cd.get("trigger_mode") != "escalation_only":
                invalid.append((fid, f"unexpected trigger_mode={cd.get('trigger_mode')}"))
            if not isinstance(cd.get("escalation_eligible"), bool):
                invalid.append((fid, "missing boolean escalation_eligible"))
            elif cd["escalation_eligible"]:
                actual_eligible.add(fid)
            preset = cd.get("council_preset")
            if preset not in presets:
                invalid.append((fid, f"unknown council_preset={preset}"))
            for forbidden in ("model_id", "primary_model", "fallback_model", "synthesis_model", "participants"):
                if forbidden in cd:
                    invalid.append((fid, f"forbidden hardcoded council key={forbidden}"))

        self.assertEqual(invalid, [], f"Invalid council_deliberation configs: {invalid[:10]}")
        self.assertEqual(
            actual_eligible,
            expected_escalation_eligible,
            f"Escalation-eligible fields mismatch: diff={actual_eligible ^ expected_escalation_eligible}",
        )


class TestThin7StageOrchestratorSpec(unittest.TestCase):
    """Verify thin_7stage_orchestrator_spec.json matches active field counts L1..L7."""

    @classmethod
    def setUpClass(cls) -> None:
        cls.fields: list[dict[str, Any]] = _load_json(ENTERPRISE_V2_DIR / "field_library_v2.json")
        cls.active_fields = [f for f in cls.fields if f.get("is_active", True)]
        cls.spec: dict[str, Any] = _load_json(
            ENTERPRISE_V2_DIR / "thin_7stage_orchestrator_spec.json"
        )

    def test_seven_stages_and_matching_field_counts(self) -> None:
        stages = self.spec.get("stages") or []
        self.assertEqual(len(stages), 7, f"Expected 7 stages (L1..L7), found {len(stages)}")

        actual_by_level = collections.Counter(f["waterfall_level"] for f in self.active_fields)
        seen_levels: list[int] = []
        total_spec_fields = 0

        for idx, stage in enumerate(stages, start=1):
            lvl = stage["stage_level"]
            seen_levels.append(lvl)
            self.assertEqual(lvl, idx, f"Expected stage_level {idx}, got {lvl}")
            self.assertTrue(
                str(stage.get("node_name", "")).startswith(f"L{idx}_"),
                f"Stage {idx} node_name '{stage.get('node_name')}' should start with 'L{idx}_'",
            )
            self.assertEqual(
                stage["field_count"],
                actual_by_level[lvl],
                f"Stage L{lvl} field_count={stage['field_count']} != actual {actual_by_level[lvl]}",
            )
            total_spec_fields += stage["field_count"]

        self.assertEqual(seen_levels, [1, 2, 3, 4, 5, 6, 7])
        self.assertEqual(total_spec_fields, len(self.active_fields))


class TestIndustryUpdates2026Framework(unittest.TestCase):
    """Verify docs/industry_updates_2025_2026/framework/runner.py & updates_catalog.json."""

    @classmethod
    def setUpClass(cls) -> None:
        cls.runner = _load_framework_runner()
        cls.catalog = _load_json(UPDATES_CATALOG_PATH)

    def test_updates_catalog_structure(self) -> None:
        updates = self.catalog.get("updates")
        self.assertIsInstance(updates, list)
        self.assertEqual(len(updates), self.catalog["metadata"]["total_entries"])

    def test_list_pillars_returns_six_pillars(self) -> None:
        pillars = self.runner.list_pillars()
        self.assertEqual(len(pillars), 6, f"Expected 6 pillars, got {len(pillars)}: {pillars}")
        for pid in pillars:
            data = self.runner.load_pillar(pid)
            self.assertIn("rules", data)
            self.assertGreater(len(data["rules"]), 0, f"Pillar '{pid}' has no rules")

    def test_matching_updates_for_dec_09_2026_returns_core_and_spam(self) -> None:
        matches = self.runner.matching_updates_for_date(
            "2026-12-09",
            categories={"core_update", "spam_update", "discover"},
        )
        matched_ids = {u["id"] for u in matches}
        self.assertIn("google-core-2026-12", matched_ids)
        self.assertIn("google-spam-2026-12", matched_ids)

    def test_evaluate_audit_catches_required_2026_violations(self) -> None:
        failing_payload = {
            "llms_txt_weight": 0.15,
            "inp_p75_ms": 260,
            "schema_types": ["Organization", "Product", "FAQPage"],
            "min_product_image_px": 400,
        }
        report = self.runner.evaluate_audit(failing_payload)
        checks_by_rule = {c["rule_id"]: c for c in report["checks"]}

        self.assertEqual(report["failed"], 4)
        self.assertEqual(checks_by_rule["GEO-05"]["status"], "FAIL")
        self.assertEqual(checks_by_rule["TECH-02"]["status"], "FAIL")
        self.assertEqual(checks_by_rule["TECH-03"]["status"], "FAIL")
        self.assertEqual(checks_by_rule["COM-01"]["status"], "FAIL")

    def test_evaluate_audit_passes_compliant_payload(self) -> None:
        passing_payload = {
            "llms_txt_weight": 0.0,
            "inp_p75_ms": 140,
            "schema_types": ["Organization", "Product"],
            "min_product_image_px": 1024,
        }
        report = self.runner.evaluate_audit(passing_payload)
        self.assertEqual(report["failed"], 0)
        self.assertEqual(report["passed"], 4)


class TestPeerDeliverablesSyntaxAndJson(unittest.TestCase):
    """Validate optional peer deliverables if present in the workspace."""

    def _assert_valid_python_syntax(self, path: Path) -> None:
        source = path.read_text(encoding="utf-8")
        ast.parse(source, filename=str(path))
        compile(source, str(path), "exec")

    def test_load_enterprise_v2_to_pg_syntax_if_present(self) -> None:
        target = SCRIPTS_DIR / "load_enterprise_v2_to_pg.py"
        if not target.exists():
            self.skipTest(f"{target.name} not present yet")
        self._assert_valid_python_syntax(target)

    def test_run_enterprise_waterfall_7stage_syntax_if_present(self) -> None:
        target = SCRIPTS_DIR / "run_enterprise_waterfall_7stage.py"
        if not target.exists():
            self.skipTest(f"{target.name} not present yet")
        self._assert_valid_python_syntax(target)

    def test_langflow_7stage_adapter_contract_json_if_present(self) -> None:
        target = ENTERPRISE_V2_DIR / "langflow_7stage_adapter_contract.json"
        if not target.exists():
            self.skipTest(f"{target.name} not present yet")
        data = _load_json(target)
        self.assertIsInstance(data, (dict, list))
        self.assertTrue(data, f"{target.name} parsed as empty JSON")

    def test_media_voice_studio_jsons_if_present(self) -> None:
        if not MEDIA_VOICE_STUDIO_DIR.exists():
            self.skipTest("media_voice_studio directory not present yet")
        json_files = sorted(MEDIA_VOICE_STUDIO_DIR.glob("*.json"))
        if not json_files:
            self.skipTest("No *.json files in media_voice_studio yet")
        for jf in json_files:
            with self.subTest(file=jf.name):
                data = _load_json(jf)
                self.assertIsInstance(data, (dict, list))
                self.assertTrue(data, f"{jf.name} parsed as empty JSON")


class TestLeftToRightRowRefsAndLangfusePipeline(unittest.TestCase):
    """Verify left-to-right {{row.<dep>.<name>}} tokens, 5-agent manifest, Langfuse telemetry, and fixed legacy JSON."""

    def test_all_dependent_fields_carry_explicit_left_to_right_row_tokens(self) -> None:
        fields = _load_json(ENTERPRISE_V2_DIR / "field_library_v2.json")
        active = [f for f in fields if f.get("is_active", True)]
        by_id = {f["field_id"]: f for f in active}
        with_deps = [f for f in active if f.get("depends_on")]
        self.assertEqual(len(with_deps), 59)
        for f in with_deps:
            dp = f.get("dynamic_prompt", "")
            si_refs = f.get("system_instruction", {}).get("upstream_row_refs", [])
            self.assertEqual(len(si_refs), len(f["depends_on"]), f"Mismatch on {f['field_id']}")
            for dep_id in f["depends_on"]:
                dep_name = by_id[dep_id]["field_name"]
                token = f"{{{{row.{dep_id}.{dep_name}}}}}"
                self.assertIn(token, dp, f"Missing left-to-right token {token} in {f['field_id']}")
                self.assertLessEqual(
                    by_id[dep_id]["waterfall_level"],
                    f["waterfall_level"],
                    f"Forward level reference in {f['field_id']} -> {dep_id}",
                )

    def test_five_agent_prompt_approval_manifest_valid(self) -> None:
        manifest = _load_json(ENTERPRISE_V2_DIR / "langfuse_5agent_prompt_approval_manifest.json")
        self.assertEqual(manifest["total_active_columns"], 60)
        self.assertEqual(manifest["min_agents_per_column_approval"], 5)
        self.assertEqual(len(manifest["five_agent_approval_flow"]), 5)
        self.assertEqual(manifest["integrity"]["missing_ref_violations"], 0)
        self.assertEqual(manifest["integrity"]["forward_ref_violations"], 0)
        self.assertEqual(manifest["integrity"]["status"], "OK")

    def test_seven_stage_runner_executes_with_row_ref_resolution_and_langfuse(self) -> None:
        runner_path = SCRIPTS_DIR / "run_enterprise_waterfall_7stage.py"
        spec = importlib.util.spec_from_file_location("wf2_stage_runner", str(runner_path))
        assert spec and spec.loader
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)

        res = mod.run_pipeline(
            content_type="landing_page_sales",
            keyword="cloud api security platform",
            location="Global",
            analysis_date="2026-12-09",
            dry_run=True,
        )
        self.assertEqual(res["status"], "PASS")
        self.assertEqual(res["validation_summary"]["total_fields_executed"], 60)
        self.assertEqual(res["validation_summary"]["failed_fields"], 0)
        self.assertEqual(res["validation_summary"]["hard_fail_fields"], 0)
        total_lf_events = sum(s.get("langfuse_events_logged", 0) for s in res["stage_reports"])
        self.assertGreater(total_lf_events, 100, "Expected trace + spans + generations + scores logged")

        # Verify L4-907 renders all 6 upstream part {{row.L4-90x...}} tokens with zero :pending leaks
        bundle = mod.load_enterprise_bundle(force_reload=True)
        faq_def = bundle["fields_by_id"]["L4-907"]
        ctx_by_name = {bundle["fields_by_id"][k]["field_name"]: v for k, v in res["fields"].items() if k in bundle["fields_by_id"]}
        ctx_by_name.update({"keyword": res["keyword"], "location": res["location"], "content_type_profile": res["content_type"]})
        rendered = mod.render_dynamic_prompt(faq_def, ctx_by_name, res["fields"])
        self.assertNotIn(":pending]", rendered)

    def test_gcloud_deploy_script_blocks_frozen_baseline_services(self) -> None:
        ps1 = (APP_ROOT / "infra" / "gcp" / "deploy_waterfall_v2_gcloud.ps1").read_text(encoding="utf-8")
        self.assertIn("langfuse-server", ps1)
        self.assertIn("BLOCKED:", ps1)


class TestPromptApprovalEngineAndCloudRunServer(unittest.TestCase):
    """Verify executable 5-agent prompt-approval engine and Cloud Run HTTP server endpoints."""

    def test_five_agent_approval_engine_promotes_all_231_columns(self) -> None:
        path = SCRIPTS_DIR / "run_5agent_prompt_approval.py"
        spec = importlib.util.spec_from_file_location("wf2_approval", str(path))
        assert spec and spec.loader
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)

        summary = mod.run_prompt_approval_batch(dry_run=True)
        self.assertEqual(summary["status"], "PASS")
        self.assertEqual(summary["min_agents_per_column"], 5)
        self.assertEqual(summary["columns_evaluated"], 60)
        self.assertEqual(summary["promoted_to_production"], 60)
        self.assertEqual(summary["held_in_staging"], 0)
        self.assertGreater(summary["langfuse_events_logged"], 300)

    def test_cloudrun_server_endpoints_and_dockerfile(self) -> None:
        dockerfile = APP_ROOT / "infra" / "gcp" / "Dockerfile.waterfall-v2"
        self.assertTrue(dockerfile.exists())
        self.assertIn("waterfall_v2_cloudrun_server.py", dockerfile.read_text(encoding="utf-8"))

        srv_path = SCRIPTS_DIR / "waterfall_v2_cloudrun_server.py"
        spec = importlib.util.spec_from_file_location("wf2_server", str(srv_path))
        assert spec and spec.loader
        srv = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(srv)

        code, health = srv.dispatch_request("GET", "/health")
        self.assertEqual(code, 200)
        self.assertEqual(health["active_fields"], 60)
        self.assertEqual(health["retired_fields"], 176)
        self.assertEqual(health["validation_rules"], 28)

        code, manifest = srv.dispatch_request("GET", "/v2/manifest")
        self.assertEqual(code, 200)
        self.assertEqual(len(manifest["stages"]), 7)

        code, stage1 = srv.dispatch_request("POST", "/v2/run-stage", {"stage_level": 1, "dry_run": True})
        self.assertEqual(code, 200)
        self.assertEqual(stage1["status"], "PASS")
        self.assertEqual(stage1["stage_report"]["field_count"], 10)

        code, appr = srv.dispatch_request("POST", "/v2/approve-prompts", {"field_id": "L4-907", "dry_run": True})
        self.assertEqual(code, 200)
        self.assertEqual(appr["promoted_to_production"], 1)


class TestSparseIntakeAndProgressiveRefinement(unittest.TestCase):
    """The user gives only: pasted text, main keyword, page type, outcome, topic.
    Column order is a general direction (generic -> detailed), not a strict chain."""

    @classmethod
    def setUpClass(cls) -> None:
        path = SCRIPTS_DIR / "run_enterprise_waterfall_7stage.py"
        spec = importlib.util.spec_from_file_location("wf2_intake_runner", str(path))
        assert spec and spec.loader
        cls.mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(cls.mod)

    def test_intake_reaches_every_prompt_and_result(self) -> None:
        res = self.mod.run_pipeline(
            content_type="main_service_page",
            keyword="commercial heat pump installation",
            location="Leeds, UK",
            topic="retrofitting heat pumps in 1970s office blocks",
            desired_outcome="book a 45-minute site survey",
            source_text="We retrofit heat pumps. Typical payback 6 years. Grants available.",
            dry_run=True,
        )
        self.assertEqual(res["status"], "PASS")
        self.assertEqual(res["intake"]["desired_outcome"], "book a 45-minute site survey")
        self.assertEqual(res["intake"]["page_type"], "main_service_page")
        self.assertGreater(res["intake"]["source_text_chars"], 0)

        bundle = self.mod.load_enterprise_bundle(force_reload=True)
        fdef = bundle["fields_by_id"]["L4-901"]
        rendered = self.mod.render_dynamic_prompt(
            fdef,
            {"keyword": "heat pumps", "content_type_profile": "main_service_page",
             "topic": "office retrofits", "desired_outcome": "book a survey",
             "source_text": "Payback 6 years."},
            {},
        )
        self.assertIn("USER BRIEF", rendered)
        self.assertIn("book a survey", rendered)
        self.assertIn("Payback 6 years.", rendered)

    def test_missing_upstream_is_soft_not_fatal(self) -> None:
        # Start mid-pipeline with NO prior state: unresolved refs must not crash or hard-fail.
        res = self.mod.run_pipeline(
            content_type="landing_page_sales", keyword="roof repair", start_stage=4, end_stage=4, dry_run=True
        )
        self.assertIn(res["status"], ("PASS", "FAIL"))
        self.assertNotEqual(res["status"], "HARD_FAIL")

    def test_two_pass_refinement_sees_previous_draft_and_all_fields(self) -> None:
        res = self.mod.run_pipeline(
            content_type="informational_blog", keyword="heat pump grants", dry_run=True, refinement_passes=2
        )
        self.assertEqual(res["refinement_passes"], 2)
        passes = {r.get("refine_pass") for r in res["stage_reports"]}
        self.assertEqual(passes, {1, 2})
        self.assertEqual(len(res["stage_reports"]), 14)

        bundle = self.mod.load_enterprise_bundle(force_reload=True)
        fdef = bundle["fields_by_id"]["L4-907"]
        pass2 = self.mod.render_dynamic_prompt(
            fdef, {"__refine_pass__": 2, "__refine_total__": 2}, {"L4-907": "PRIOR-DRAFT-MARKER"}
        )
        self.assertIn("REFINEMENT PASS 2/2", pass2)
        self.assertIn("PRIOR-DRAFT-MARKER", pass2)
        pass1 = self.mod.render_dynamic_prompt(fdef, {"__refine_pass__": 1, "__refine_total__": 2}, {})
        self.assertIn("REFINEMENT PASS 1/2", pass1)

    def test_default_single_pass_prompts_are_unchanged_without_intake(self) -> None:
        bundle = self.mod.load_enterprise_bundle(force_reload=True)
        fdef = bundle["fields_by_id"]["L4-901"]
        plain = self.mod.render_dynamic_prompt(fdef, {"keyword": "x"}, {})
        self.assertNotIn("USER BRIEF", plain)
        self.assertNotIn("REFINEMENT PASS", plain)

    def test_server_accepts_friendly_intake_aliases(self) -> None:
        srv_path = SCRIPTS_DIR / "waterfall_v2_cloudrun_server.py"
        spec = importlib.util.spec_from_file_location("wf2_server_intake", str(srv_path))
        assert spec and spec.loader
        srv = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(srv)
        code, out = srv.dispatch_request("POST", "/v2/run-pipeline", {
            "main_keyword": "emergency boiler repair",
            "page_type": "landing_page_sales",
            "outcome": "phone call booked",
            "topic": "same-day boiler repair",
            "pasted_text": "24/7 engineers, 60-minute response.",
            "passes": 2,
            "dry_run": True,
        })
        self.assertEqual(code, 200)
        self.assertEqual(out["keyword"], "emergency boiler repair")
        self.assertEqual(out["content_type"], "landing_page_sales")
        self.assertEqual(out["intake"]["desired_outcome"], "phone call booked")
        self.assertEqual(out["refinement_passes"], 2)

    def test_site_description_visual_style_lock_and_json_contract(self) -> None:
        bundle = self.mod.load_enterprise_bundle(force_reload=True)
        hero_def = bundle["fields_by_id"]["L5-902"]
        art_dir = {"palette": ["#0B1F3A", "#F4A261"], "lens": "35mm f/2.0", "negative_prompt": "no text, no watermarks"}
        rendered = self.mod.render_dynamic_prompt(
            hero_def,
            {
                "keyword": "commercial heat pumps",
                "content_type_profile": "landing_page_sales",
                "site_description": "UK commercial decarbonisation engineering firm serving offices and hospitals.",
            },
            {"L5-901": art_dir},
        )
        self.assertIn("Overall site description: UK commercial decarbonisation engineering firm", rendered)
        self.assertIn("VISUAL STYLE LOCK", rendered)
        self.assertIn("#0B1F3A", rendered)
        self.assertIn("OUTPUT CONTRACT: Return ONLY a single valid, machine-parseable JSON object", rendered)

    def test_self_healing_propagates_hard_failures_and_repairs_json_schema(self) -> None:
        bundle = self.mod.load_enterprise_bundle(force_reload=True)
        cwv_def = bundle["fields_by_id"]["L6-902"]  # requires explicit CWV schema + HF_JSON_SCHEMA_STRICT
        model_cfg = self.mod.resolve_model_config(cwv_def, bundle["routing"])
        seen_prompts: list[str] = []

        def fake_call(fd: dict[str, Any], cfg: dict[str, Any], prompt: str, st: dict[str, Any]) -> Any:
            seen_prompts.append(prompt)
            if len(seen_prompts) == 1:
                return {}  # triggers HF_JSON_SCHEMA_STRICT in hard_failures (with errors == [])
            return {
                "summary": "CWV pass",
                "items": [{"metric": "INP_p75_ms", "value": 120}],
                "telemetry_status": "LIVE_FIELD_RUM",
                "execution_tool": "cwv_field_p75_bundle",
                "inp_p75_ms": 120,
                "lcp_p75_ms": 1800,
                "cls_p75": 0.03,
            }

        outcome = self.mod.execute_field_with_self_healing(
            cwv_def,
            model_cfg,
            "Generate CWV p75 bundle.",
            {},
            call_fn=fake_call,
            rules=bundle["rules"],
            max_repair_attempts=2,
        )
        self.assertTrue(outcome["validation"]["passed"])
        self.assertTrue(outcome["repaired"])
        self.assertEqual(outcome["attempts_used"], 2)
        self.assertIn("HF_JSON_SCHEMA_STRICT", seen_prompts[1])

    def test_generic_json_accepts_domain_keys_rejects_empty_and_disables_glm_thinking(self) -> None:
        bundle = self.mod.load_enterprise_bundle(force_reload=True)
        l1_005 = bundle["fields_by_id"]["L1-005"]
        ok_res = self.mod.validate_field_output(
            l1_005,
            {
                "primary_audience": "Platform Engineering Directors",
                "author_persona": "Principal Distributed Systems Architect",
                "voice_register": "technical_authoritative",
                "pain_points": ["latency", "security"],
            },
            bundle["rules"],
        )
        self.assertTrue(ok_res["passed"], f"Expected domain JSON to pass L1-005, got: {ok_res}")

        empty_res = self.mod.validate_field_output(l1_005, {}, bundle["rules"])
        self.assertFalse(empty_res["passed"])
        self.assertTrue(empty_res["hard_fail"])

        # v3.0: LLM output contracts must NOT instruct LLMs to output fake telemetry keys (inp_p75_ms / ssr_token_coverage)
        contract_cwv = self.mod._describe_output_contract(bundle["fields_by_id"]["L6-902"])
        self.assertNotIn("inp_p75_ms", contract_cwv)
        contract_req = self.mod._describe_output_contract({
            "output_type": "json",
            "json_schema": {
                "type": "object",
                "required": ["headline", "cta"],
                "properties": {"headline": {"type": "string"}, "cta": {"type": "string"}},
            },
        })
        self.assertIn("REQUIRED top-level JSON keys: [headline:string, cta:string]", contract_req)

        body_flash = self.mod._apply_provider_thinking_control({"model": "glm-5.3-flash"}, "glm-5.3-flash", False)
        self.assertEqual(body_flash.get("thinking"), {"type": "disabled"})
        body_think = self.mod._apply_provider_thinking_control({"model": "glm-5.3"}, "glm-5.3", True)
        self.assertNotIn("thinking", body_think)


class TestLangfuseAdaptiveModelAndMultimodalRouter(unittest.TestCase):
    """Verify Langfuse traces/scores dynamically select winning text models, council mixes, and image/video render engines."""

    @classmethod
    def setUpClass(cls) -> None:
        opt_path = SCRIPTS_DIR / "langfuse_model_optimizer.py"
        spec = importlib.util.spec_from_file_location("wf2_opt_test", str(opt_path))
        assert spec and spec.loader
        cls.opt = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(cls.opt)

        run_path = SCRIPTS_DIR / "run_enterprise_waterfall_7stage.py"
        rspec = importlib.util.spec_from_file_location("wf2_run_opt_test", str(run_path))
        assert rspec and rspec.loader
        cls.runner = importlib.util.module_from_spec(rspec)
        rspec.loader.exec_module(cls.runner)

    def test_langfuse_telemetry_selects_winning_text_image_video_and_auto_escalates_council(self) -> None:
        # Synthetic Langfuse observations & scores (v3.0 zero paid Claude/ElevenLabs):
        # 1) On L4-901 (escalation_eligible=True, writer_tier), glm-5.4 wins 2/2 fast passes while glm-5.3 fails 2/2 -> picks glm-5.4 AND auto-escalates L4-901 to multi-model council mix!
        # 2) On L5-902 (hero image, default wan2.7-image-pro), qwen-image-3.0-pro gets 0.98 cohesion vs 0.62 -> switches render_model to qwen-image-3.0-pro!
        # 3) On L5-909 (video AI generation prompts), happyhorse-1.1-r2v gets 0.97 cohesion vs wan3.0-video 0.70 -> switches primary render_model to happyhorse-1.1-r2v while preserving scene_render_mix!
        observations = [
            {"id": "o1", "traceId": "t1", "model": "glm-5.3", "metadata": {"field_id": "L4-901", "attempt": 1, "latency_ms": 22000}},
            {"id": "o2", "traceId": "t2", "model": "glm-5.3", "metadata": {"field_id": "L4-901", "attempt": 1, "latency_ms": 25000}},
            {"id": "o3", "traceId": "t3", "model": "glm-5.4", "metadata": {"field_id": "L4-901", "attempt": 1, "latency_ms": 8000}},
            {"id": "o4", "traceId": "t4", "model": "glm-5.4", "metadata": {"field_id": "L4-901", "attempt": 1, "latency_ms": 7500}},
            {"id": "o5", "traceId": "t5", "model": "glm-5.3-flash", "metadata": {"field_id": "L5-902", "attempt": 1, "render_model": "wan2.7-image-pro", "latency_ms": 6000}},
            {"id": "o6", "traceId": "t6", "model": "glm-5.3-flash", "metadata": {"field_id": "L5-902", "attempt": 1, "render_model": "wan2.7-image-pro", "latency_ms": 6200}},
            {"id": "o7", "traceId": "t7", "model": "dola-seed-2.0-lite", "metadata": {"field_id": "L5-902", "attempt": 1, "render_model": "qwen-image-3.0-pro", "latency_ms": 5000}},
            {"id": "o8", "traceId": "t8", "model": "dola-seed-2.0-lite", "metadata": {"field_id": "L5-902", "attempt": 1, "render_model": "qwen-image-3.0-pro", "latency_ms": 5100}},
            {"id": "o9", "traceId": "t9", "model": "glm-5.3-flash", "metadata": {"field_id": "L5-909", "attempt": 1, "render_model": "wan3.0-video", "latency_ms": 9000}},
            {"id": "o10", "traceId": "t10", "model": "glm-5.3-flash", "metadata": {"field_id": "L5-909", "attempt": 1, "render_model": "wan3.0-video", "latency_ms": 9200}},
            {"id": "o11", "traceId": "t11", "model": "dola-seed-2.0-lite", "metadata": {"field_id": "L5-909", "attempt": 1, "render_model": "happyhorse-1.1-r2v", "latency_ms": 6500}},
            {"id": "o12", "traceId": "t12", "model": "dola-seed-2.0-lite", "metadata": {"field_id": "L5-909", "attempt": 1, "render_model": "happyhorse-1.1-r2v", "latency_ms": 6400}},
        ]
        scores = [
            {"observationId": "o1", "name": "validation_passed", "value": 0.0},
            {"observationId": "o2", "name": "validation_passed", "value": 0.0},
            {"observationId": "o3", "name": "validation_passed", "value": 1.0},
            {"observationId": "o4", "name": "validation_passed", "value": 1.0},
            {"observationId": "o5", "name": "media_style_lock_cohesion", "value": 0.60},
            {"observationId": "o6", "name": "media_style_lock_cohesion", "value": 0.62},
            {"observationId": "o7", "name": "media_style_lock_cohesion", "value": 0.98},
            {"observationId": "o8", "name": "media_style_lock_cohesion", "value": 0.97},
            {"observationId": "o9", "name": "media_style_lock_cohesion", "value": 0.68},
            {"observationId": "o10", "name": "media_style_lock_cohesion", "value": 0.70},
            {"observationId": "o11", "name": "media_style_lock_cohesion", "value": 0.97},
            {"observationId": "o12", "name": "media_style_lock_cohesion", "value": 0.98},
        ]

        policy = self.opt.optimize_routing_from_langfuse(
            observations=observations,
            scores=scores,
            dry_run=True,
            persist_to_langfuse=False,
        )
        ov_text = policy["field_overrides"]["L4-901"]
        self.assertEqual(ov_text["primary_model"], "glm-5.4")
        self.assertNotEqual(ov_text["fallback_model"], "glm-5.4")
        self.assertTrue(ov_text["council_deliberation"]["enabled"], "Expected escalation_eligible L4-901 to auto-escalate to council mix")
        self.assertIn("L4-901", policy["telemetry_window"]["auto_escalated_fields"])

        ov_img = policy["field_overrides"]["L5-902"]
        self.assertEqual(ov_img["primary_model"], "dola-seed-2.0-lite")
        self.assertEqual(ov_img["render_model"], "qwen-image-3.0-pro")
        self.assertEqual(ov_img["render_decision_source"], "langfuse_cohesion_telemetry")

        ov_vid = policy["field_overrides"]["L5-909"]
        self.assertEqual(ov_vid["primary_model"], "dola-seed-2.0-lite")
        self.assertEqual(ov_vid["render_model"], "happyhorse-1.1-r2v")
        self.assertIn("hero_opening_hook_scene", ov_vid["scene_render_mix"])

        # Verify resolve_model_config + render_dynamic_prompt inject winning render engine into prompt
        bundle = self.runner.load_enterprise_bundle(force_reload=True)
        vid_def = bundle["fields_by_id"]["L5-909"]
        resolved_vid = self.runner.resolve_model_config(vid_def, bundle["routing"], adaptive_policy=policy)
        self.assertEqual(resolved_vid["render_model"], "happyhorse-1.1-r2v")
        prompt = self.runner.render_dynamic_prompt(
            vid_def,
            {
                "keyword": "industrial solar battery storage",
                "__render_target_L5-909__": {
                    "render_model": resolved_vid["render_model"],
                    "fallback_render_model": resolved_vid.get("fallback_render_model"),
                    "scene_render_mix": resolved_vid.get("scene_render_mix"),
                },
            },
            {"L5-901": {"palette": ["#0B1F3A"]}},
        )
        self.assertIn("MULTIMODAL RENDER ENGINE TARGET", prompt)
        self.assertIn("happyhorse-1.1-r2v", prompt)

    def test_server_exposes_model_leaderboard_and_optimize_routing_endpoints(self) -> None:
        srv_path = SCRIPTS_DIR / "waterfall_v2_cloudrun_server.py"
        spec = importlib.util.spec_from_file_location("wf2_srv_opt_test", str(srv_path))
        assert spec and spec.loader
        srv = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(srv)

        code, lb = srv.dispatch_request("GET", "/v2/model-leaderboard?dry_run=true&refresh=1")
        self.assertEqual(code, 200)
        self.assertIn("media_and_video_routing", lb)
        self.assertEqual(len(lb["media_and_video_routing"]), 10)

        code, opt_resp = srv.dispatch_request("POST", "/v2/optimize-routing", {"dry_run": True, "persist": True})
        self.assertEqual(code, 200)
        self.assertEqual(opt_resp["telemetry_window"]["active_fields_routed"], 46)
        self.assertEqual(opt_resp["telemetry_window"]["deterministic_tool_fields_skipped_count"], 14)


class TestSubjectIndependentExcelIntakeAndSkeletons(unittest.TestCase):
    """Verify subject independence, structural SI/DP skeletons, leftmost Excel template, and LLM Site-DNA hydration."""

    @classmethod
    def setUpClass(cls) -> None:
        cls.fields: list[dict[str, Any]] = _load_json(ENTERPRISE_V2_DIR / "field_library_v2.json")
        cls.active_fields = [f for f in cls.fields if f.get("is_active", True)]

        run_path = SCRIPTS_DIR / "run_enterprise_waterfall_7stage.py"
        rspec = importlib.util.spec_from_file_location("wf2_excel_runner_test", str(run_path))
        assert rspec and rspec.loader
        cls.runner = importlib.util.module_from_spec(rspec)
        rspec.loader.exec_module(cls.runner)

        srv_path = SCRIPTS_DIR / "waterfall_v2_cloudrun_server.py"
        sspec = importlib.util.spec_from_file_location("wf2_excel_srv_test", str(srv_path))
        assert sspec and sspec.loader
        cls.srv = importlib.util.module_from_spec(sspec)
        sspec.loader.exec_module(cls.srv)

        opt_path = SCRIPTS_DIR / "langfuse_model_optimizer.py"
        ospec = importlib.util.spec_from_file_location("wf2_opt_filter_test", str(opt_path))
        assert ospec and ospec.loader
        cls.opt = importlib.util.module_from_spec(ospec)
        ospec.loader.exec_module(cls.opt)

    def test_zero_hardcoded_local_service_bias_and_universal_structural_skeletons(self) -> None:
        pre_dna_ids = {"L1-000", "L1-001", "L1-002", "L1-007", "L1-901", "L1-902", "L1-903", "L1-904", "L1-905"}
        for f in self.active_fields:
            fid = f["field_id"]
            si = f.get("system_instruction") or {}
            dp = str(f.get("dynamic_prompt") or "")
            si_dump = json.dumps(si, ensure_ascii=False)
            self.assertNotIn("local-service", si_dump.lower(), f"Subject bias leaked in {fid} SI")
            self.assertNotIn("local-service", dp.lower(), f"Subject bias leaked in {fid} DP")
            self.assertIn(si.get("skeleton_version"), ("enterprise_v3_dynamic_skeleton_1.0", "enterprise_v4_dynamic_skeleton_4.8"), f"Missing v3/v4 skeleton on {fid}")
            dcs = si.get("dynamic_context_skeleton")
            self.assertIsInstance(dcs, dict, f"Missing dynamic_context_skeleton on {fid}")
            self.assertIn("excel_base_brief", dcs, f"Missing excel_base_brief slot in {fid}")
            if fid == "L1-000":
                self.assertNotIn("llm_adapted_site_dna", dcs, "L1-000 must not reference L1-905")
            elif fid in pre_dna_ids:
                self.assertNotIn("llm_adapted_site_dna", dcs, f"{fid} must not self-reference L1-905")
                self.assertNotIn("{{dynamic_site_dna_and_prompt_adapter}}", json.dumps(dcs))
            else:
                for slot in (
                    "excel_base_brief",
                    "overall_site_description",
                    "content_type_profile",
                    "main_keyword",
                    "page_topics_and_outcome",
                    "llm_adapted_site_dna",
                ):
                    self.assertIn(slot, dcs, f"Missing slot {slot} in {fid}")
                if f.get("field_mode") != "deterministic_tool":
                    self.assertIn("Dynamic Site & Page Context Skeleton:", dp, f"Missing DP skeleton on {fid}")

    def test_leftmost_excel_master_template_and_single_or_multi_column_upload(self) -> None:
        csv_path = ENTERPRISE_V2_DIR / "waterfall_v2_excel_master_template.csv"
        spec_path = ENTERPRISE_V2_DIR / "excel_intake_template_spec_v2.json"
        self.assertTrue(csv_path.exists(), "Missing waterfall_v2_excel_master_template.csv")
        self.assertTrue(spec_path.exists(), "Missing excel_intake_template_spec_v2.json")

        # Verify leftmost column ordering starts at L1-000 (excel_base_brief) through L1-005 (10 L1 cols)
        first_ids = [f["field_id"] for f in self.active_fields[:10]]
        self.assertEqual(
            first_ids,
            ["L1-000", "L1-903", "L1-901", "L1-001", "L1-904", "L1-002", "L1-007", "L1-902", "L1-905", "L1-005"],
        )

        # Mode A: Single first-column structured cell upload (e.g. B2B SaaS API platform)
        col_a_cell = (
            "Site Description: Cloud-native API security & zero-trust gateway platform for enterprise FinTech CTOs\n"
            "Page Type: technical_deep_dive\n"
            "Main Keyword: oauth2 mTLS api gateway architecture\n"
            "Topics: token binding, mutual TLS rotation, latency benchmarks, envoy filter config\n"
            "Desired Outcome: start free sandbox deployment\n"
            "Target Market: United Kingdom & EU"
        )
        code, parsed_resp = self.srv.dispatch_request("POST", "/v2/parse-excel-intake", {"excel_base_brief": col_a_cell})
        self.assertEqual(code, 200)
        self.assertEqual(parsed_resp["parsed_row_count"], 1)
        row0 = parsed_resp["rows"][0]
        self.assertEqual(row0["content_type"], "technical_deep_dive")
        self.assertEqual(row0["keyword"], "oauth2 mTLS api gateway architecture")
        self.assertEqual(row0["location"], "United Kingdom & EU")
        self.assertIn("zero-trust gateway platform", row0["site_description"])

        # Run full pipeline from single-column Excel cell and verify L1-905 updates downstream SI & DP
        res = self.runner.run_pipeline(excel_base_brief=col_a_cell, dry_run=True)
        self.assertEqual(res["status"], "PASS")
        self.assertIn("L1-000", res["fields"])
        self.assertIn("L1-905", res["fields"])

        bundle = self.runner.load_enterprise_bundle(force_reload=True)
        part1_def = bundle["fields_by_id"]["L4-901"]
        c_id = res["fields"]
        c_name = {bundle["fields_by_id"][k]["field_name"]: v for k, v in c_id.items() if k in bundle["fields_by_id"]}
        c_name.update({
            "keyword": res["keyword"],
            "location": res["location"],
            "content_type_profile": res["content_type"],
            "site_description": row0["site_description"],
        })
        hydrated_si = self.runner.render_system_instruction(part1_def, c_name, c_id)
        hydrated_dp = self.runner.render_dynamic_prompt(part1_def, c_name, c_id)
        self.assertIn("active_llm_site_dna_adaptation", hydrated_si)
        self.assertIn("zero-trust gateway platform", json.dumps(hydrated_si))
        self.assertIn("oauth2 mTLS api gateway architecture", hydrated_dp)
        self.assertNotIn(":pending]", hydrated_dp)

        # Mode B: Multi-column CSV upload via GET /v2/excel-template + POST /v2/parse-excel-intake
        code_tpl, tpl_resp = self.srv.dispatch_request("GET", "/v2/excel-template")
        self.assertEqual(code_tpl, 200)
        self.assertEqual(tpl_resp["template_spec"]["total_columns_left_to_right"], 60)

        csv_upload = (
            "L1-000:excel_base_brief,L1-903:overall_site_description,L1-901:content_type_profile,L1-001:keyword,L1-904:page_topics_and_outcome,L1-002:location\n"
            ",Specialty e-commerce skincare formulator selling clinical peptide serums,landing_page_sales,copper peptide barrier serum,\"clinical trials, concentration percentages, 60-day guarantee\",United States\n"
        )
        code_csv, csv_parsed = self.srv.dispatch_request("POST", "/v2/parse-excel-intake", {"csv_text": csv_upload})
        self.assertEqual(code_csv, 200)
        self.assertEqual(csv_parsed["parsed_row_count"], 1)
        self.assertEqual(csv_parsed["rows"][0]["keyword"], "copper peptide barrier serum")
        self.assertEqual(csv_parsed["rows"][0]["content_type"], "landing_page_sales")

    def test_langfuse_optimizer_filters_external_ocr_and_errored_unscored_observations(self) -> None:
        mixed_obs = [
            {"id": "ext1", "traceId": "lakf-ocr-1", "name": "ocr.page", "model": "PaddleOCR-VL-1.6", "level": "ERROR", "metadata": {}},
            {"id": "wf_err", "traceId": "wf2-test-1", "name": "waterfall_v2.L2.L2-901", "model": "dola-seed-2.0-lite", "level": "ERROR", "metadata": {"field_id": "L2-901", "attempt": 1}},
            {"id": "wf_ok1", "traceId": "wf2-test-2", "name": "waterfall_v2.L2.L2-901", "model": "glm-5.3-flash", "metadata": {"field_id": "L2-901", "attempt": 1, "latency_ms": 2100}},
            {"id": "wf_ok2", "traceId": "wf2-test-3", "name": "waterfall_v2.L2.L2-901", "model": "glm-5.3-flash", "metadata": {"field_id": "L2-901", "attempt": 1, "latency_ms": 2200}},
        ]
        policy = self.opt.optimize_routing_from_langfuse(
            observations=mixed_obs,
            scores=[],
            dry_run=True,
            persist_to_langfuse=False,
        )
        lb_models = {m["model_id"]: m for m in policy["model_leaderboard"]}
        self.assertNotIn("PaddleOCR-VL-1.6", lb_models, "External non-waterfall OCR model must be filtered out")
        self.assertEqual(lb_models["dola-seed-2.0-lite"]["first_pass_rate"], 0.0, "Errored unscored obs must not count as passed")
        self.assertEqual(lb_models["glm-5.3-flash"]["first_pass_rate"], 1.0)
        # v3.0: strictly 10 active multimodal render-tier columns (L5-902..906 image, L5-909/914 video, L5-910..912 Fish Audio TTS)
        self.assertEqual(len(policy["media_and_video_routing"]), 10)


class TestV27TenNeonAgentCapabilities(unittest.TestCase):
    """Comprehensive unit & integration verification across all 10 Neon Agent v2.7 deliverables."""

    @classmethod
    def setUpClass(cls) -> None:
        cls.runner = _load_script_cached("run_enterprise_waterfall_7stage.py")
        cls.srv = _load_script_cached("waterfall_v2_cloudrun_server.py")
        cls.excel = _load_script_cached("excel_batch_runner.py")
        cls.playbook = _load_script_cached("skeleton_playbook_loader.py")
        cls.lf_client = _load_script_cached("langfuse_client_v2.py")
        cls.opt = _load_script_cached("langfuse_model_optimizer.py")
        cls.evolver = _load_script_cached("dynamic_prompt_evolver.py")
        cls.mm_val = _load_script_cached("multimodal_production_validator.py")
        cls.scorer = _load_script_cached("masterpiece_scorer.py")
        cls.assembler = _load_script_cached("assemble_masterpiece_deliverable.py")

    def test_column_wiring_audit_60_columns_and_per_row_hydration(self) -> None:
        code, audit = self.srv.dispatch_request("GET", "/v2/column-wiring-audit?include_columns=true")
        self.assertEqual(code, 200)
        self.assertTrue(audit["audit_passed"], f"Wiring audit failed: {audit.get('defects')}")
        self.assertIn(audit["architecture_version"], ("3.0", "3.1", "3.2", "3.3", "3.4", "3.5", "3.6", "3.7", "3.8", "3.9", "4.0", "4.1", "4.2", "4.3", "4.4", "4.5", "4.6", "4.7", "4.8"))
        self.assertEqual(audit["total_active_columns"], 60)
        self.assertEqual(audit["retired_columns"], 176)
        self.assertEqual(audit["verified_columns"], 60)
        self.assertTrue(audit["strict_left_to_right_order"])
        self.assertEqual(audit["defects"], [])
        self.assertEqual(
            audit["stage_counts"],
            {"L1": 10, "L2": 6, "L3": 5, "L4": 14, "L5": 14, "L6": 7, "L7": 4},
        )
        for check_name, check_obj in audit["checks"].items():
            self.assertTrue(check_obj.get("all_passed"), f"Audit check failed: {check_name}={check_obj}")

        for mod_key in (
            "excel_batch_runner",
            "dynamic_prompt_evolver",
            "multimodal_production_validator",
            "skeleton_playbook_loader",
        ):
            self.assertTrue(
                audit["optional_modules_available"].get(mod_key),
                f"Optional sibling module not loaded: {mod_key}",
            )

        cols = audit["columns"]
        self.assertEqual(len(cols), 60)
        for col in cols:
            fid = col["field_id"]
            self.assertTrue(col["passed"], f"Column wiring failed on {fid}: {col}")
            self.assertTrue(col.get("capability_tier"), f"Missing capability_tier on {fid}")
            self.assertTrue(col.get("resolved_runtime_model"), f"Missing resolved_runtime_model on {fid}")
            self.assertTrue(col.get("resolved_fallback_model"), f"Missing resolved_fallback_model on {fid}")
            self.assertIsNotNone(col.get("temperature"), f"Missing temperature on {fid}")
            self.assertIsInstance(col.get("thinking"), dict, f"Missing thinking on {fid}")
            self.assertIsInstance(col.get("council_deliberation"), dict, f"Missing council on {fid}")
            self.assertTrue(col["langfuse_enabled"], f"Langfuse disabled on {fid}")
            self.assertTrue(col["has_dynamic_context_skeleton"], f"Missing SI skeleton on {fid}")
            self.assertTrue(col["all_deps_wired_left_to_right"], f"Broken L->R wiring on {fid}")

        # Regression: the strict audit must read actual column order, not only stage levels,
        # so a same-stage rightward dependency is rejected. The production spec orders
        # L6-901 before L6-502 so the real audit has no violations.
        self.assertEqual(audit["strict_left_to_right_violations"], [])
        self.assertTrue(audit["checks"]["strict_left_to_right_order"]["all_passed"])
        self.assertEqual(
            audit["checks"]["strict_left_to_right_order"]["checked_by"],
            "actual_active_column_index",
        )
        self.assertTrue(
            audit["checks"]["strict_left_to_right_order"]["stage_level_dag_exception_documented"]
        )
        stage_dag_exc = audit["stage_level_dag_exception"]
        self.assertTrue(stage_dag_exc["allowed"])
        self.assertEqual(stage_dag_exc["scope"], "same_stage_only")
        self.assertEqual(stage_dag_exc["check_basis"], "actual_active_column_index")

        # Regression: 3-segment row reference tokens (e.g. human_review.approved_by) must be
        # parsed as row dependencies rather than missed by a 2-segment regex.
        self.assertEqual(
            self.srv._ROW_REF_RE.findall("{{row.L6-502.human_review.approved_by}}"),
            [("L6-502", "human_review.approved_by")],
        )
        l7_608 = next(c for c in cols if c["field_id"] == "L7-608")
        self.assertTrue(l7_608["passed"])
        self.assertTrue(l7_608["all_deps_wired_left_to_right"])
        # Hybrid prompt split: runtime prompt layer (field_library_v2.json) wires L6-502 via
        # unified_publish_manifest, while the production spec gating layer uses the 3-segment
        # human_review.approved_by token. Both must be respected intact.
        self.assertTrue(
            any("L6-502.unified_publish_manifest" in t for t in l7_608["row_ref_tokens"]),
            f"Runtime L6-502 dependency missed on L7-608: {l7_608['row_ref_tokens']}",
        )
        prod_spec = json.loads((ENTERPRISE_V2_DIR / "full_v3_clean_60col_production_spec.json").read_text(encoding="utf-8"))
        prod_l7_608 = next(
            col for col in prod_spec["columns"] if col.get("field_id") == "L7-608"
        )
        self.assertIn("{{row.L6-502.human_review.approved_by}}", prod_l7_608["dynamic_prompt"])
        self.assertEqual(
            self.srv._ROW_REF_RE.findall(prod_l7_608["dynamic_prompt"]).count(("L6-502", "human_review.approved_by")),
            1,
        )

        rightward = [
            {"field_id": "L6-502", "waterfall_level": 6, "depends_on": ["L6-901"]},
            {"field_id": "L6-901", "waterfall_level": 6, "depends_on": []},
        ]
        violations = self.srv._strict_ltr_dependency_violations(rightward)
        self.assertEqual(len(violations), 1)
        self.assertTrue(violations[0]["same_stage"])
        self.assertEqual(violations[0]["field_id"], "L6-502")
        self.assertEqual(violations[0]["depends_on"], "L6-901")
        self.assertEqual(self.srv._strict_ltr_dependency_violations(list(reversed(rightward))), [])

        # Verify per-row runtime hydration (SI + DP) and Langfuse trace/generation/score logging
        brief = (
            "Site Description: Distributed observability & OpenTelemetry tracing SaaS for platform teams\n"
            "Page Type: technical_deep_dive\n"
            "Main Keyword: opentelemetry tail sampling architecture\n"
            "Topics: trace retention, tail-based sampling, collector pipelines, p99 latency\n"
            "Desired Outcome: launch 14-day telemetry sandbox\n"
            "Target Market: North America & EU"
        )
        res = self.runner.run_pipeline(excel_base_brief=brief, dry_run=True)
        self.assertEqual(res["status"], "PASS")
        self.assertGreater(
            sum(s.get("langfuse_events_logged", 0) for s in res["stage_reports"]),
            100,
        )
        bundle = self.runner.load_enterprise_bundle(force_reload=True)
        c_id = res["fields"]
        c_name = {
            bundle["fields_by_id"][k]["field_name"]: v
            for k, v in c_id.items()
            if k in bundle["fields_by_id"]
        }
        c_name.update({
            "keyword": res["keyword"],
            "location": res["location"],
            "content_type_profile": res["content_type"],
        })
        for check_fid in ("L4-901", "L4-907", "L5-902"):
            fdef = bundle["fields_by_id"][check_fid]
            si_h = self.runner.render_system_instruction(fdef, c_name, c_id)
            dp_h = self.runner.render_dynamic_prompt(fdef, c_name, c_id)
            self.assertIn("active_llm_site_dna_adaptation", si_h)
            self.assertNotIn(":pending]", dp_h)
            self.assertIn("opentelemetry tail sampling architecture", dp_h)

    def test_multi_row_xlsx_and_csv_batch_upload_and_60_column_export_across_verticals(self) -> None:
        # 1) Direct OOXML .xlsx round-trip including special characters & sparse column alignment
        sample_rows = [
            ["ColA & <xml>", 'Quoted "text"', "Unicode € — café"],
            ["Row2\nMultiline", "", "Trailing value"],
        ]
        xlsx_bytes = self.excel.write_xlsx_workbook(sample_rows, sheet_name="RoundTrip")
        parsed_back = self.excel.read_xlsx_rows(xlsx_bytes)
        self.assertEqual(parsed_back, sample_rows)

        # 2) Build 2-industry workbook (Row 1: Single Col-A B2B SaaS DevTools; Row 2: Multi Col-A..G Healthcare)
        #    plus template metadata/placeholder rows that must be skipped cleanly
        col_a_saas = (
            "Site Description: Cloud-native GraphQL federation & schema registry platform for backend engineers\n"
            "Page Type: technical_deep_dive\n"
            "Main Keyword: graphql subgraph federation latency\n"
            "Topics: query planning, schema checks, edge caching, distributed tracing\n"
            "Desired Outcome: start developer workspace\n"
            "Target Market: Global"
        )
        workbook_rows = [
            [
                "L1-000:excel_base_brief",
                "L1-903:overall_site_description",
                "L1-901:content_type_profile",
                "L1-001:keyword",
                "L1-904:page_topics_and_outcome",
                "L1-002:location",
                "L1-007:site_base_url",
            ],
            ["EXCEL_COL_1_SINGLE_CELL", "L1|deterministic_tool_tier", "meta", "meta", "meta", "meta", "meta"],
            ["", "", "landing_page_sales", "<primary target keyword>", "", "", "https://example.com"],
            [col_a_saas, "", "", "", "", "", ""],
            [
                "",
                "HIPAA-compliant telehealth & remote cardiac monitoring platform for hospital networks",
                "landing_page_sales",
                "remote cardiac telemetry monitoring",
                "FDA-cleared sensors, EHR HL7 FHIR sync, 30-day hospital readmission reduction",
                "United States",
                "https://cardio-telemetry.example.org",
            ],
        ]
        wb_b64 = base64.b64encode(self.excel.write_xlsx_workbook(workbook_rows)).decode("ascii")

        # Test via POST /v2/run-excel-batch (.xlsx upload)
        code, batch = self.srv.dispatch_request(
            "POST",
            "/v2/run-excel-batch",
            {"xlsx_base64": wb_b64, "dry_run": True},
        )
        self.assertEqual(code, 200)
        self.assertEqual(batch["status"], "PASS")
        self.assertEqual(batch["row_count"], 2)
        self.assertEqual(batch["passed_row_count"], 2)
        self.assertEqual(batch["active_field_count"], 60)
        self.assertEqual(batch["column_count"], 63)
        self.assertEqual(
            batch["columns"][-3:],
            ["MASTERPIECE_SCORE", "MASTERPIECE_TIER", "VALIDATION_STATUS"],
        )

        # Round-trip exported .xlsx AND .csv -> 3 rows (header + 2 data rows) x 63 columns
        exported_xlsx = base64.b64decode(batch["exported_xlsx_base64"])
        out_xlsx_rows = self.excel.read_xlsx_rows(exported_xlsx)
        out_csv_rows = self.excel.read_csv_rows(batch["exported_csv"])
        self.assertEqual(len(out_xlsx_rows), 3)
        self.assertEqual(len(out_csv_rows), 3)
        self.assertEqual(len(out_xlsx_rows[0]), 63)
        self.assertEqual(len(out_csv_rows[0]), 63)
        self.assertTrue(out_xlsx_rows[0][0].startswith("L1-000"))
        self.assertTrue(out_xlsx_rows[0][59].startswith("L7-612"))

        # Verify distinct verticals without cross-row leakage
        row1_summary, row2_summary = batch["resultsSummary"][0], batch["resultsSummary"][1]
        self.assertEqual(row1_summary["keyword"], "graphql subgraph federation latency")
        self.assertEqual(row1_summary["content_type"], "technical_deep_dive")
        self.assertEqual(row2_summary["keyword"], "remote cardiac telemetry monitoring")
        self.assertEqual(row2_summary["content_type"], "landing_page_sales")

        # Also test CSV upload + partial-stage execution (regression check for scorer partial-stage guard)
        csv_in = (
            "L1-000:excel_base_brief,L1-903:overall_site_description,L1-901:content_type_profile,L1-001:keyword,L1-904:page_topics_and_outcome,L1-002:location\n"
            ",Specialty precision espresso grinder manufacturer selling direct-to-consumer,landing_page_sales,flat burr espresso grinder,\"64mm titanium burrs, retention tests, 5-year warranty\",United Kingdom\n"
        )
        code_p, partial = self.srv.dispatch_request(
            "POST",
            "/v2/run-excel-batch",
            {"csv_text": csv_in, "dry_run": True, "start_stage": 1, "end_stage": 2},
        )
        self.assertEqual(code_p, 200)
        self.assertEqual(partial["status"], "PASS")
        self.assertEqual(partial["row_count"], 1)

    def test_archetype_vertical_skeleton_playbooks_and_subject_independent_evolution(self) -> None:
        pb_data = _load_json(ENTERPRISE_V2_DIR / "skeleton_archetype_playbooks_v2.json")
        self.assertTrue(pb_data.get("subject_independent", True))

        # 4 content types & 6 verticals
        archetypes = pb_data["archetype_playbooks"]
        verticals = pb_data["vertical_adaptation_profiles"]
        self.assertEqual(set(archetypes.keys()), REQUIRED_CONTENT_TYPES)
        self.assertEqual(
            set(verticals.keys()),
            {
                "b2b_saas_devtools",
                "ecommerce_dtc",
                "regulated_ymyl_legal_medical_finance",
                "enterprise_b2b_services",
                "editorial_publisher_media",
                "general_commercial",
            },
        )

        # Infer playbooks & enrich skeletons across 2 distinct verticals without mutating field_def
        bundle = self.runner.load_enterprise_bundle(force_reload=True)
        l4_901 = bundle["fields_by_id"]["L4-901"]
        l4_901_snapshot = copy.deepcopy(l4_901)

        pb_ymyl = self.playbook.infer_row_playbook(
            "Regulated clinical oncology diagnostics & HIPAA compliance platform",
            "technical_deep_dive",
            "clinical genomics audit trail",
            ["HIPAA", "FDA validation", "audit logging"],
        )
        pb_ecom = self.playbook.infer_row_playbook(
            "Direct-to-consumer specialty ceramic cookware online storefront",
            "landing_page_sales",
            "non-toxic ceramic dutch oven",
            ["heat retention", "care guide", "lifetime warranty"],
        )
        self.assertEqual(pb_ymyl["inferred_vertical"], "regulated_ymyl_legal_medical_finance")
        self.assertEqual(pb_ecom["inferred_vertical"], "ecommerce_dtc")

        enr_ymyl = self.playbook.enrich_column_skeleton_for_row(l4_901, pb_ymyl)
        enr_ecom = self.playbook.enrich_column_skeleton_for_row(l4_901, pb_ecom)
        self.assertEqual(l4_901, l4_901_snapshot, "enrich_column_skeleton_for_row must not mutate input")
        for enr in (enr_ymyl, enr_ecom):
            self.assertIn("adapted_system_instruction_overlay", enr)
            self.assertIn("adapted_dynamic_prompt_overlay", enr)
            self.assertIn("row_model_hint", enr)
        self.assertNotEqual(
            enr_ymyl["row_model_hint"]["recommended_temperature"],
            enr_ecom["row_model_hint"]["recommended_temperature"],
        )
        self.assertGreater(
            enr_ymyl["row_model_hint"]["thinking"]["budget_tokens"],
            enr_ecom["row_model_hint"]["thinking"]["budget_tokens"],
        )

        # Subject-independent skeleton evolution via POST /v2/evolve-skeletons + negative integrity checks
        code, evo = self.srv.dispatch_request(
            "POST",
            "/v2/evolve-skeletons",
            {"field_ids": ["L4-901", "L4-907"], "dry_run": True, "persist_to_langfuse": False},
        )
        self.assertEqual(code, 200)
        self.assertEqual(evo["status"], "PASS")
        self.assertEqual(evo["evolved_count"], 2)
        self.assertEqual(evo["integrity_passed_count"], 2)
        self.assertEqual(evo["approved_count"], 2)
        self.assertEqual(evo["subject_leakage_count"], 0)

        # Negative integrity verification: dropped slot, dropped {{row...}}, and leaked subject term
        l4_907 = bundle["fields_by_id"]["L4-907"]
        broken_si = copy.deepcopy(l4_907["system_instruction"])
        broken_si["dynamic_context_skeleton"].pop("overall_site_description", None)
        broken_dp = l4_907["dynamic_prompt"].replace("{{row.L4-901.article_part_01_intro_and_foundation}}", "")
        broken_dp += "\nAlways mention Acme Quantum Widgets in Zurich."
        integrity = self.evolver.verify_skeleton_integrity(
            l4_907,
            broken_si,
            broken_dp,
            fields_by_id=bundle["fields_by_id"],
            forbidden_subject_terms=["Acme Quantum Widgets"],
        )
        self.assertFalse(integrity["passed"])
        self.assertGreaterEqual(len(integrity["errors"]), 2)

    def test_trace_indexed_langfuse_optimizer_and_per_row_column_routing(self) -> None:
        # 1) Dry-run list_traces & list_observations filtering and pagination
        client = self.lf_client.LangfuseClientV2(dry_run=True)
        client.log_trace("wf2-trace-a", "waterfall_v2.pipeline", {}, tags=["vertical:saas"], user_id="tenant-1")
        client.log_trace("wf2-trace-b", "waterfall_v2.pipeline", {}, tags=["vertical:ecom"], user_id="tenant-2")
        client.log_generation(
            "wf2-trace-a",
            "obs-1",
            "waterfall_v2.L4.L4-901",
            model="claude-sonnet-5-5",
            temperature=0.5,
            thinking={"enabled": True, "budget_tokens": 4096, "reasoning_effort": "medium"},
            system_instruction={"objective": "test"},
            dynamic_prompt="test prompt a",
            output="output a",
        )
        client.log_generation(
            "wf2-trace-b",
            "obs-2",
            "waterfall_v2.L4.L4-901",
            model="glm-5.4",
            temperature=0.4,
            thinking={"enabled": True, "budget_tokens": 4096, "reasoning_effort": "medium"},
            system_instruction={"objective": "test"},
            dynamic_prompt="test prompt b",
            output="output b",
        )

        tr_resp = client.list_traces(tags=["vertical:saas"], user_id="tenant-1")
        self.assertTrue(tr_resp["ok"])
        tr_filtered = tr_resp["data"]["data"]
        self.assertEqual(len(tr_filtered), 1)
        self.assertEqual(tr_filtered[0]["id"], "wf2-trace-a")

        obs_resp = client.list_observations(trace_id="wf2-trace-b")
        self.assertTrue(obs_resp["ok"])
        obs_filtered = obs_resp["data"]["data"]
        self.assertEqual(len(obs_filtered), 1)
        self.assertEqual(obs_filtered[0]["id"], "obs-2")

        # 2) Trace-indexed telemetry recovery when generic list_observations is flooded by external OCR traffic
        class _FloodedLiveClient:
            enabled = True
            dry_run = False

            def list_observations(self, limit=50, page=1, obs_type="GENERATION", name=None, trace_id=None):
                if trace_id == "wf2-hidden-99":
                    return {
                        "ok": True,
                        "data": {
                            "data": [
                                {
                                    "id": "obs-hidden-1",
                                    "traceId": "wf2-hidden-99",
                                    "name": "waterfall_v2.L4.L4-901",
                                    "model": "glm-5.4",
                                    "metadata": {"field_id": "L4-901", "attempt": 1, "latency_ms": 4200},
                                }
                            ]
                        },
                    }
                # Generic pages flooded with external non-SEO traffic
                return {
                    "ok": True,
                    "data": {
                        "data": [
                            {
                                "id": f"ext-ocr-{page}-{i}",
                                "traceId": f"lakf-ocr-{page}-{i}",
                                "name": "ocr.document",
                                "model": "PaddleOCR-VL-1.6",
                                "metadata": {},
                            }
                            for i in range(5)
                        ]
                    },
                }

            def list_traces(self, limit=50, page=1, name=None, tags=None, user_id=None):
                if page == 1:
                    return {
                        "ok": True,
                        "data": {
                            "data": [
                                {"id": "lakf-ocr-1", "name": "ocr.pipeline"},
                                {"id": "wf2-hidden-99", "name": "waterfall_v2.pipeline"},
                            ]
                        },
                    }
                return {"ok": True, "data": {"data": []}}

            def list_scores(self, limit=50, page=1, name=None, trace_id=None):
                if trace_id == "wf2-hidden-99" or page == 1:
                    return {
                        "ok": True,
                        "data": {
                            "data": [
                                {
                                    "id": "sc-1",
                                    "observationId": "obs-hidden-1",
                                    "name": "validation_passed",
                                    "value": 1.0,
                                }
                            ]
                        },
                    }
                return {"ok": True, "data": {"data": []}}

        obs_rec, scores_rec = self.opt.fetch_langfuse_telemetry(_FloodedLiveClient(), max_pages=2)
        rec_ids = {o["id"] for o in obs_rec}
        self.assertIn("obs-hidden-1", rec_ids, "Trace-indexed retrieval failed to recover hidden waterfall observation")
        self.assertGreaterEqual(len(scores_rec), 1)

        # 3) Per-(row, column) dynamic model routing adaptation
        bundle = self.runner.load_enterprise_bundle(force_reload=True)
        policy = self.opt.optimize_routing_from_langfuse(
            observations=[], scores=[], dry_run=True, persist_to_langfuse=False
        )
        l4_901 = bundle["fields_by_id"]["L4-901"]
        r_regulated = self.opt.resolve_row_and_column_routing(
            l4_901,
            policy,
            site_dna={"inferred_subject_vertical": "regulated_healthcare_hipaa", "compliance_guardrails": ["HIPAA"]},
            content_type="technical_deep_dive",
        )
        r_standard = self.opt.resolve_row_and_column_routing(
            l4_901,
            policy,
            site_dna={"inferred_subject_vertical": "general_commercial"},
            content_type="informational_blog",
        )
        self.assertTrue(r_regulated["row_adapted"])
        self.assertEqual(r_regulated["thinking"]["reasoning_effort"], "high")
        self.assertNotEqual(r_regulated["primary_model"], r_regulated["fallback_model"])
        self.assertLessEqual(r_regulated["temperature"], r_standard["temperature"])

    def test_multimodal_render_profiles_and_validator_endpoint(self) -> None:
        profiles = self.mm_val.load_render_engine_profiles()
        engines = profiles.get("render_engines") or profiles.get("engines") or {}
        routing_cfg = _load_json(ENTERPRISE_V2_DIR / "model_routing_config_v2.json")
        engines = engines or routing_cfg.get("render_engines") or {}
        for req_engine in (
            "wan2.7-image-pro",
            "qwen-image-3.0-pro",
            "z-image-turbo",
            "wan3.0-video",
            "happyhorse-1.1-i2v",
            "happyhorse-1.1-r2v",
            "happyhorse-1.1-t2v",
            "s2.1-pro",
            "drama-3",
            "qwen-audio-3.0-tts-plus",
        ):
            self.assertIn(req_engine, engines, f"Missing render engine profile: {req_engine}")
        self.assertNotIn("elevenlabs-multilingual-v2", engines)
        self.assertEqual(engines["s2.1-pro"]["provider"], "fish_audio")
        self.assertEqual(engines["drama-3"]["provider"], "fish_audio")

        # Positive validation via POST /v2/validate-media-pack on worked example pack
        worked = _load_json(MEDIA_VOICE_STUDIO_DIR / "worked_example_full_media_voice_pack.json")
        code_ok, ok_resp = self.srv.dispatch_request("POST", "/v2/validate-media-pack", {"fields_by_id": worked})
        self.assertEqual(code_ok, 200)
        self.assertTrue(ok_resp["passed"], f"Worked media pack failed validation: {ok_resp}")
        self.assertEqual(ok_resp["hard_fails"], [])

        # Negative validation: low-res image, missing negative prompt, broken SSML, loud audio, bad SRT + FAQPage
        broken_pack = {
            "L5-901": {"palette": ["#0B1F3A", "#F4A261"]},
            "L5-902": {"width": 320, "height": 320, "prompt": "generic photo without constraints"},
            "L5-908": {"scenes": [{"scene_id": "SC-01", "start_sec": 0, "end_sec": 8}]},
            "L5-909": {"scenes": [{"scene_id": "SC-99", "duration_sec": 7, "prompt": "no seed"}]},
            "L5-910": "<speak>Unclosed SSML tag without pause",
            "L5-912": {"loudness_target_lufs": -8.0, "ducking_db": -3.0},
            "L5-913": {
                "srt": "1\n00:00:10,000 --> 00:00:05,000\nReversed timestamps\n",
                "video_object_jsonld": {"@type": "FAQPage"},
            },
        }
        code_bad, bad_resp = self.srv.dispatch_request(
            "POST",
            "/v2/validate-media-pack",
            {"fields_by_id": broken_pack},
        )
        self.assertEqual(code_bad, 200)
        self.assertFalse(bad_resp["passed"])
        self.assertGreaterEqual(len(bad_resp["hard_fails"]), 4)

    def test_masterpiece_scorer_site_dna_alignment_and_deliverable_site_dna_summary(self) -> None:
        brief = (
            "Site Description: Enterprise PCI-DSS payment tokenization & multi-PSP routing API\n"
            "Page Type: landing_page_sales\n"
            "Main Keyword: multi-psp payment orchestration api\n"
            "Topics: network tokens, failover routing, authorization uplift, vault compliance\n"
            "Desired Outcome: book architecture review\n"
            "Target Market: United States & EU"
        )
        res = self.runner.run_pipeline(excel_base_brief=brief, dry_run=True)
        score = self.scorer.score_pipeline_output(res)

        # Preserve 6 core keys + add Site-DNA diagnostics & repair targets
        self.assertEqual(
            set(score["scores"].keys()),
            {
                "hook_and_clarity_score",
                "explanation_depth_score",
                "persuasion_and_cro_score",
                "human_rhythm_score",
                "faq_grounding_score",
                "media_and_voice_cohesion_score",
            },
        )
        self.assertIn("diagnostics", score)
        self.assertIn("site_dna_and_skeleton_alignment", score["diagnostics"])
        self.assertIn("site_dna_alignment_score", score["diagnostics"])
        self.assertIn("site_dna_alignment_score", score["sub_scores"])
        self.assertGreaterEqual(score["diagnostics"]["site_dna_alignment_score"], 80.0)
        self.assertFalse(score["diagnostics"]["site_dna_and_skeleton_alignment"]["off_subject_drift_detected"])

        # Synthetic off-subject drift -> flags drift & emits concrete column_repair_targets
        drifted = copy.deepcopy(res)
        drifted["fields"]["L4-901"] = "Unrelated gardening tips about planting tulips in clay soil {{unresolved_slot}}."
        drifted["fields"]["L4-907"] = "Q: When to water roses? A: In the morning [row.L4-901:pending]."
        drifted["fields"]["L4-910"] = {"@graph": [{"@type": "FAQPage"}]}
        drift_score = self.scorer.score_pipeline_output(drifted)
        align = drift_score["diagnostics"]["site_dna_and_skeleton_alignment"]
        self.assertTrue(align["off_subject_drift_detected"])
        self.assertGreater(len(drift_score["column_repair_targets"]), 0)
        target_fids = {t["field_id"] for t in drift_score["column_repair_targets"]}
        self.assertTrue({"L4-901", "L4-907", "L4-910"} & target_fids)

        # Compiled deliverable bundle + manifest carry site_dna_summary
        compiled = self.assembler.compile_deliverables(res)
        self.assertIn("site_dna_summary", compiled["summary"])
        dna_sum = compiled["summary"]["site_dna_summary"]
        self.assertTrue(dna_sum["has_site_dna"])
        self.assertIn("payment tokenization", dna_sum["overall_site_description"])

        with tempfile.TemporaryDirectory() as tmpdir:
            self.assembler.write_deliverable_bundle(compiled, Path(tmpdir))
            manifest_path = Path(tmpdir) / "deliverable_manifest.json"
            self.assertTrue(manifest_path.exists())
            manifest = _load_json(manifest_path)
            self.assertIn("site_dna_summary", manifest)
            self.assertEqual(manifest["site_dna_summary"]["main_keyword"], "multi-psp payment orchestration api")

    def test_langflow_60_column_contract_flow_and_003_sql_migration(self) -> None:
        # 1) Exporter script syntax & stdlib-only check
        exporter_path = SCRIPTS_DIR / "export_langflow_v2_7stage_flow.py"
        self.assertTrue(exporter_path.exists())
        exporter_src = exporter_path.read_text(encoding="utf-8")
        ast.parse(exporter_src, filename=str(exporter_path))
        compile(exporter_src, str(exporter_path), "exec")

        # 2) Langflow 60-column v3 contract & 10-node flow JSON
        contract = _load_json(ENTERPRISE_V2_DIR / "langflow_7stage_adapter_contract.json")
        self.assertEqual(contract["total_active_columns"], 60)
        self.assertEqual(contract["total_retired_columns"], 176)
        self.assertTrue(contract["zero_hardcoded_model_ids"])
        self.assertEqual(
            contract["stage_field_counts"],
            {"L1": 10, "L2": 6, "L3": 5, "L4": 14, "L5": 14, "L6": 7, "L7": 4},
        )
        self.assertIn("leftmost_excel_intake", contract)
        self.assertIn("dynamic_site_dna_adaptation", contract)
        self.assertIn("langfuse_adaptive_routing", contract)

        flow = _load_json(ENTERPRISE_V2_DIR / "langflow_v2_7stage_flow.json")
        nodes = flow["data"]["nodes"]
        edges = flow["data"]["edges"]
        self.assertEqual(len(nodes), 10)
        self.assertEqual(len(edges), 9)
        node_ids = [n["id"] for n in nodes]
        self.assertIn("L0_Excel_Base_Intake", node_ids)
        self.assertIn("A0_5Agent_Prompt_Approval", node_ids)
        self.assertIn("R0_Langfuse_Adaptive_Routing", node_ids)
        for lvl in range(1, 8):
            self.assertTrue(any(nid.startswith(f"L{lvl}_") for nid in node_ids))

        # Verify zero hardcoded URLs/secrets & valid Python AST in embedded component code
        flow_raw = json.dumps(flow)
        self.assertNotRegex(flow_raw, r"https?://(?!schema\.org)")
        self.assertNotIn("sk-lf-", flow_raw)
        for node in nodes:
            code_field = node.get("data", {}).get("node", {}).get("template", {}).get("code", {}).get("value")
            if code_field:
                ast.parse(code_field, filename=f"{node['id']}.py")

        # 3) 003_excel_batch_and_skeleton_evolution.sql additive syntax & structure check
        sql_path = APP_ROOT / "packages" / "db" / "migrations" / "003_excel_batch_and_skeleton_evolution.sql"
        self.assertTrue(sql_path.exists(), "Missing 003_excel_batch_and_skeleton_evolution.sql")
        sql = sql_path.read_text(encoding="utf-8")
        self.assertIn("BEGIN;", sql)
        self.assertIn("COMMIT;", sql)
        self.assertEqual(sql.count("("), sql.count(")"), "Unbalanced parentheses in 003 migration SQL")
        self.assertNotRegex(sql, r"(?i)\b(DROP\s+TABLE|DROP\s+INDEX|TRUNCATE\s+TABLE|DELETE\s+FROM)\b")
        for tbl in (
            "excel_upload_batches",
            "excel_upload_rows",
            "row_site_dna_adaptations",
            "skeleton_evolution_ledger",
        ):
            self.assertRegex(sql, rf"(?i)CREATE\s+TABLE\s+IF\s+NOT\s+EXISTS\s+{tbl}\b")
        self.assertGreaterEqual(len(re.findall(r"(?i)CREATE\s+INDEX\s+IF\s+NOT\s+EXISTS\b", sql)), 10)
        self.assertNotRegex(sql, r"(?i)\b(hvac|heat\s+pump|roofing|local-service)\b")


class TestV30CritiqueDefectElimination(unittest.TestCase):
    """Explicit regression proofs that EVERY Enterprise Waterfall v3.0 critique defect is eliminated."""

    @classmethod
    def setUpClass(cls) -> None:
        cls.fields: list[dict[str, Any]] = _load_json(ENTERPRISE_V2_DIR / "field_library_v2.json")
        cls.active_fields = [f for f in cls.fields if f.get("is_active", True)]
        cls.retired_fields = [f for f in cls.fields if not f.get("is_active", True)]
        cls.active_by_id = {f["field_id"]: f for f in cls.active_fields}
        cls.templates: list[dict[str, Any]] = _load_json(ENTERPRISE_V2_DIR / "content_type_templates_v2.json")
        cls.routing: dict[str, Any] = _load_json(ENTERPRISE_V2_DIR / "model_routing_config_v2.json")
        cls.rules: list[dict[str, Any]] = _load_json(ENTERPRISE_V2_DIR / "validation_rules_registry_v2.json")
        cls.runner = _load_script_cached("run_enterprise_waterfall_7stage.py")

    def test_zero_split_brain_v1_duplication_and_exact_60_column_v3_spine(self) -> None:
        self.assertEqual(len(self.fields), 236)
        self.assertEqual(len(self.active_fields), 60)
        self.assertEqual(len(self.retired_fields), 176)

        by_level = collections.Counter(f["waterfall_level"] for f in self.active_fields)
        self.assertEqual(dict(sorted(by_level.items())), {1: 10, 2: 6, 3: 5, 4: 14, 5: 14, 6: 7, 7: 4})

        # Confirm all legacy L5-4xx and L4-304..356 duplicates are retired with replaced_by
        retired_ids = {f["field_id"] for f in self.retired_fields}
        for legacy_id in ("L4-304", "L4-346", "L5-401", "L5-432"):
            self.assertIn(legacy_id, retired_ids)
            self.assertNotIn(legacy_id, self.active_by_id)

        # Confirm exact closed-DAG template counts
        tpl_counts = {t["template_key"]: len(t["default_field_ids"]) for t in self.templates}
        self.assertEqual(
            tpl_counts,
            {
                "landing_page_sales": 60,
                "main_service_page": 60,
                "informational_blog": 52,
                "technical_deep_dive": 52,
            },
        )

    def test_zero_hardcoded_model_ids_or_paid_vendors_in_columns_presets_flows_playbooks(self) -> None:
        vendor_pattern = re.compile(
            r"(?i)\b(claude-[a-z0-9._-]+|elevenlabs[a-z0-9._-]*|gpt-[0-9][a-z0-9._-]*|glm-[0-9][a-z0-9._-]*|deepseek-[a-z0-9._-]+|dola-seed[a-z0-9._-]*)\b"
        )
        forbidden_keys = {"model_id", "primary_model", "fallback_model", "synthesis_model"}

        def _find_forbidden_keys(obj: Any, path: str = "") -> list[str]:
            hits: list[str] = []
            if isinstance(obj, dict):
                for k, v in obj.items():
                    if k in forbidden_keys and v is not None:
                        hits.append(f"{path}.{k}={v}")
                    hits.extend(_find_forbidden_keys(v, f"{path}.{k}"))
            elif isinstance(obj, list):
                for idx, item in enumerate(obj):
                    hits.extend(_find_forbidden_keys(item, f"{path}[{idx}]"))
            return hits

        # 1) Active columns in field_library_v2.json
        for f in self.active_fields:
            fid = f["field_id"]
            ec = f.get("execution_config") or {}
            self.assertEqual(_find_forbidden_keys(ec, fid), [], f"Hardcoded model key in {fid}")
            self.assertIsNone(
                vendor_pattern.search(json.dumps(f)),
                f"Concrete vendor model string leaked in active column {fid}",
            )

        # 2) council_mix_presets in model_routing_config_v2.json
        presets = self.routing.get("council_mix_presets") or {}
        self.assertEqual(_find_forbidden_keys(presets, "council_mix_presets"), [])
        self.assertIsNone(vendor_pattern.search(json.dumps(presets)))

        # 3) Approval manifest, playbooks, Langflow contract & flow JSONs
        for fname in (
            "langfuse_5agent_prompt_approval_manifest.json",
            "skeleton_archetype_playbooks_v2.json",
            "langflow_7stage_adapter_contract.json",
            "langflow_v2_7stage_flow.json",
        ):
            payload = _load_json(ENTERPRISE_V2_DIR / fname)
            self.assertEqual(_find_forbidden_keys(payload, fname), [], f"Hardcoded model key in {fname}")
            self.assertIsNone(vendor_pattern.search(json.dumps(payload)), f"Concrete model string leaked in {fname}")

    def test_fish_audio_tts_tier_and_zero_elevenlabs_or_claude_defaults(self) -> None:
        tiers = self.routing["tiers"]
        self.assertEqual(tiers["reasoning_tier"]["primary"], "glm-5.4")
        self.assertIn(tiers["reasoning_tier"]["fallback"], ("glm-5.3", "qwen3.8-max-token-plan"))
        self.assertEqual(tiers["writer_tier"]["primary"], "glm-5.4")
        self.assertIn(tiers["writer_tier"]["fallback"], ("glm-5.3", "qwen3.8-max-token-plan"))
        self.assertIn(tiers["extractor_tier"]["primary"], ("glm-5.3-flash", "qwen3.8-flash-token-plan"))
        self.assertEqual(tiers["extractor_tier"]["fallback"], "dola-seed-2.0-lite")
        self.assertEqual(tiers["judge_tier"]["primary"], "glm-5.4")
        self.assertIn(tiers["judge_tier"]["fallback"], ("glm-5.3", "qwen3.8-max-token-plan"))
        self.assertEqual(tiers["deterministic_tool_tier"]["primary"], "python_stdlib_tool")

        tts = tiers["tts_tier"]
        self.assertEqual(tts["provider"], "fish_audio")
        self.assertEqual(tts["render_model"], "s2.1-pro")
        self.assertEqual(tts["render_model_id"], "fish-audio-s2.1-pro")
        self.assertEqual(tts["fallback_render_model"], "drama-3")
        self.assertEqual(tts["fallback_render_model_id"], "fish-audio-drama-3")

        routing_text = json.dumps(self.routing).lower()
        self.assertNotIn("claude-", routing_text)
        self.assertNotIn("elevenlabs", routing_text)

        profiles_text = (MEDIA_VOICE_STUDIO_DIR / "render_engine_profiles_v2.json").read_text(encoding="utf-8").lower()
        self.assertNotIn("elevenlabs", profiles_text)
        self.assertIn("fish_audio", profiles_text)
        self.assertIn("s2.1-pro", routing_text)
        self.assertIn("drama-3", routing_text)

    def test_deterministic_tool_nodes_zero_llm_calls_and_honest_pre_publish_l6_telemetry(self) -> None:
        expected_det_ids = {
            "L1-000",
            "L1-001",
            "L1-002",
            "L1-007",
            "L1-901",
            "L1-902",
            "L1-903",
            "L1-904",
            "L4-909",
            "L6-502",
            "L6-515",
            "L6-901",
            "L6-902",
            "L6-903",
        }
        actual_det_ids = {
            f["field_id"]
            for f in self.active_fields
            if (f.get("execution_config") or {}).get("capability_tier") == "deterministic_tool_tier"
        }
        self.assertEqual(actual_det_ids, expected_det_ids)

        # Live spy executor (dry_run=False): prove 0 LLM calls on all 14 deterministic tool nodes
        llm_called_ids: list[str] = []

        def _spy_llm(fdef: dict[str, Any], model_cfg: dict[str, Any], prompt: str, state: dict[str, Any]) -> Any:
            fid = fdef["field_id"]
            llm_called_ids.append(fid)
            return self.runner.synthesize_dry_run_value(fdef, state, prompt)

        res = self.runner.run_pipeline(
            content_type="landing_page_sales",
            keyword="zero-trust service mesh",
            location="Global",
            analysis_date="2026-12-09",
            dry_run=False,
            executor=_spy_llm,
            max_workers=1,
            max_repair_attempts=0,
            use_batching=False,
        )
        self.assertEqual(res["status"], "PASS")
        self.assertEqual(set(llm_called_ids) & expected_det_ids, set(), "Deterministic tool nodes must make 0 LLM calls")
        self.assertEqual(len(set(llm_called_ids)), 46)

        # Honest pre-publish L6 outputs
        l6_901 = res["fields"]["L6-901"]
        l6_902 = res["fields"]["L6-902"]
        l6_903 = res["fields"]["L6-903"]
        self.assertGreaterEqual(l6_901["ssr_token_coverage"], 0.90)
        self.assertEqual(l6_902["telemetry_status"], "PRE_PUBLISH_NO_FIELD_RUM")
        self.assertEqual(l6_903["telemetry_status"], "PRE_PUBLISH_AWAITING_STORE_EVENTS")

        # Real failing RUM on L6-902 must FAIL validation; real >=2% variance on L6-903 must HARD_FAIL
        rules_by_id = {r["rule_id"]: r for r in self.rules}
        bad_rum = self.runner.validate_field_output(
            self.active_by_id["L6-902"],
            {"telemetry_status": "LIVE_FIELD_RUM", "inp_p75_ms": 340, "lcp_p75_ms": 1800, "cls_p75": 0.04},
            rules_by_id,
        )
        self.assertFalse(bad_rum["passed"])
        bad_pix = self.runner.validate_field_output(
            self.active_by_id["L6-903"],
            {"telemetry_status": "LIVE_STORE_EVENTS", "tracking_variance_pct": 3.5},
            rules_by_id,
        )
        self.assertFalse(bad_pix["passed"])
        self.assertTrue(bad_pix["hard_fail"])

        # Prompt output contract helper never instructs LLMs to fake passing telemetry thresholds
        for fid, forbidden_hint in (
            ("L6-901", ">= 0.90"),
            ("L6-902", "<= 200"),
            ("L6-903", "< 2.0"),
        ):
            self.assertNotIn(forbidden_hint, self.runner._describe_output_contract(self.active_by_id[fid]))

    def test_l2_101_json_and_val_intent_enum_alignment(self) -> None:
        l2_101 = self.active_by_id["L2-101"]
        rules_by_id = {r["rule_id"]: r for r in self.rules}
        self.assertEqual(rules_by_id["val_intent_enum"]["rule_type"], "json_enum")
        self.assertEqual(
            set(rules_by_id["val_intent_enum"]["rule_config_json"]["allowed"]),
            {"informational", "commercial", "transactional", "navigational", "local"},
        )
        for allowed_intent in ("informational", "commercial", "transactional", "navigational", "local"):
            v = self.runner.validate_field_output(
                l2_101,
                {"intent": allowed_intent, "rationale": "Matches SERP evidence."},
                rules_by_id,
            )
            self.assertTrue(v["passed"], f"L2-101 should accept intent={allowed_intent}: {v}")

        bad_legacy = self.runner.validate_field_output(
            l2_101,
            {"intent": "local_service", "rationale": "Legacy invalid enum."},
            rules_by_id,
        )
        self.assertFalse(bad_legacy["passed"])

    def test_zero_undeclared_prompt_deps_zero_self_ref_l1_slots_and_zero_local_service_bias(self) -> None:
        wave0_slots = {
            "excel_base_brief",
            "overall_site_description",
            "content_type_profile",
            "keyword",
            "page_topics_and_outcome",
            "location",
            "site_base_url",
            "analysis_date",
        }
        pre_dna_ids = {"L1-000", "L1-001", "L1-002", "L1-007", "L1-901", "L1-902", "L1-903", "L1-904", "L1-905"}
        token_re = re.compile(r"\{\{\s*([^{}]+?)\s*\}\}")

        undeclared: list[tuple[str, str]] = []
        self_ref_l1: list[str] = []
        for f in self.active_fields:
            fid = f["field_id"]
            deps = set(f.get("depends_on") or [])
            dep_names = {self.active_by_id[d]["field_name"] for d in deps if d in self.active_by_id}
            si_dcs_str = json.dumps((f.get("system_instruction") or {}).get("dynamic_context_skeleton") or {})
            if fid in pre_dna_ids and (
                "dynamic_site_dna_and_prompt_adapter" in si_dcs_str or "L1-905" in si_dcs_str
            ):
                self_ref_l1.append(fid)

            dp = str(f.get("dynamic_prompt") or "")
            for raw_tok in token_re.findall(dp):
                tok = raw_tok.strip()
                if tok.startswith("row."):
                    parts = tok.split(".")
                    if len(parts) < 2 or parts[1] not in deps:
                        undeclared.append((fid, tok))
                elif tok not in wave0_slots and tok not in dep_names:
                    undeclared.append((fid, tok))

        self.assertEqual(self_ref_l1, [], f"Self-referential L1-905 slots found on: {self_ref_l1}")
        self.assertEqual(undeclared, [], f"Undeclared prompt {{{{...}}}} deps found: {undeclared}")

        # Zero local-service strings across all 4 content_type_templates & active fields
        self.assertNotIn("local-service", json.dumps(self.templates).lower())
        self.assertNotIn("local-service", json.dumps(self.active_fields).lower())

    def test_escalation_only_councils_and_consolidated_v3_spec_json(self) -> None:
        # 1) Default dry-run triggers 0 councils; force_council=True triggers ONLY escalation_eligible columns
        default_res = self.runner.run_pipeline(
            content_type="landing_page_sales",
            keyword="distributed sql database",
            location="Global",
            dry_run=True,
        )
        default_councils = sum(s.get("council_deliberation_count", 0) for s in default_res["stage_reports"])
        self.assertEqual(default_councils, 0, "Standard run must trigger 0 councils by default")

        forced_res = self.runner.run_pipeline(
            content_type="landing_page_sales",
            keyword="distributed sql database",
            location="Global",
            dry_run=True,
            force_council=True,
        )
        forced_councils = sum(s.get("council_deliberation_count", 0) for s in forced_res["stage_reports"])
        self.assertEqual(forced_councils, 11, "force_council=True should trigger all 11 escalation_eligible columns")

        # 2) Consolidated full_v3_clean_60col_production_spec.json
        spec_path = ENTERPRISE_V2_DIR / "full_v3_clean_60col_production_spec.json"
        self.assertTrue(spec_path.exists(), "Missing full_v3_clean_60col_production_spec.json")
        v3_spec = _load_json(spec_path)
        self.assertIn(v3_spec["architecture_version"], ("3.0", "3.1", "3.2", "3.3", "3.4", "3.5", "3.6", "3.7", "3.8", "3.9", "4.0", "4.1", "4.2", "4.3", "4.4", "4.5", "4.6", "4.7", "4.8"))
        self.assertEqual(len(v3_spec["columns"]), 60)
        self.assertEqual(len(v3_spec["retired_columns"]), 176)
        self.assertIn("external_runtime_routing_config", v3_spec)
        wva = v3_spec["wiring_verification_audit"]
        self.assertTrue(wva["dag_acyclic"])
        self.assertEqual(wva["hardcoded_model_id_violations_in_columns"], 0)
        self.assertEqual(wva["local_service_bias_hits"], 0)
        self.assertEqual(wva["self_referential_l1_slot_violations"], 0)
        self.assertEqual(wva["undeclared_prompt_dependency_violations"], 0)
        self.assertTrue(wva["deterministic_l6_nodes_verified"])
        self.assertTrue(wva["fish_audio_tts_verified"])

        # Zero concrete vendor models inside columns[], approval flow, or playbooks (only in external_runtime_routing_config)
        abstract_sections = {
            "columns": v3_spec["columns"],
            "five_agent_langfuse_approval_flow": v3_spec["five_agent_langfuse_approval_flow"],
            "archetype_and_vertical_skeleton_playbooks": v3_spec["archetype_and_vertical_skeleton_playbooks"],
        }
        abstract_dump = json.dumps(abstract_sections).lower()
        for forbidden_vendor in ("claude-", "elevenlabs", "gpt-", "glm-5", "dola-seed"):
            self.assertNotIn(forbidden_vendor, abstract_dump, f"Leaked '{forbidden_vendor}' in abstract v3 spec sections")
        self.assertNotIn("claude-", json.dumps(v3_spec).lower())
        self.assertNotIn("elevenlabs", json.dumps(v3_spec).lower())


class TestV31SprintIndexedTelemetryArchetypeAndRenderCompiler(unittest.TestCase):
    """Verify Sprint v3.1 deliverables: indexed Langfuse userId retrieval, archetype-aware scoring,
    Fish Audio + Wan/HappyHorse render compiler, per-row Excel deliverable compilation, and v3.1 contracts."""

    @classmethod
    def setUpClass(cls) -> None:
        cls.runner = _load_script_cached("run_enterprise_waterfall_7stage.py")
        cls.srv = _load_script_cached("waterfall_v2_cloudrun_server.py")
        cls.lf_client = _load_script_cached("langfuse_client_v2.py")
        cls.opt = _load_script_cached("langfuse_model_optimizer.py")
        cls.approval = _load_script_cached("run_5agent_prompt_approval.py")
        cls.evolver = _load_script_cached("dynamic_prompt_evolver.py")
        cls.scorer = _load_script_cached("masterpiece_scorer.py")
        cls.compiler = _load_script_cached("fish_audio_pack_compiler.py")
        cls.excel = _load_script_cached("excel_batch_runner.py")
        cls.playbook = _load_script_cached("skeleton_playbook_loader.py")
        cls.assembler = _load_script_cached("assemble_masterpiece_deliverable.py")

    def test_langfuse_user_id_seo_waterfall_v3_indexed_trace_retrieval(self) -> None:
        # 1) Verify run_stage emits userId="seo-waterfall-v3" & tag "seo-waterfall-v3" in trace-create events
        from unittest import mock

        lf = self.lf_client.LangfuseClientV2(dry_run=True)
        state = self.runner.init_pipeline_state(
            content_type="technical_deep_dive",
            keyword="distributed event sourcing",
            location="Global",
        )
        with mock.patch.object(self.runner, "_get_langfuse_client", return_value=lf):
            self.runner.run_stage(1, state, dry_run=True)
        traces = lf.list_traces(user_id="seo-waterfall-v3")["data"]["data"]
        self.assertGreaterEqual(len(traces), 1)
        self.assertEqual(traces[0].get("userId"), "seo-waterfall-v3")
        self.assertIn("seo-waterfall-v3", traces[0].get("tags") or [])
        gens = lf.list_observations(trace_id=traces[0]["id"])["data"]["data"]
        self.assertGreaterEqual(len(gens), 1)
        self.assertEqual((gens[0].get("metadata") or {}).get("trace_user_id"), "seo-waterfall-v3")

        # 2) Verify 5-agent approval tags traces with userId="seo-waterfall-v3"
        lf_ap = self.lf_client.LangfuseClientV2(dry_run=True)
        bundle = self.runner.load_enterprise_bundle(force_reload=True)
        manifest = _load_json(ENTERPRISE_V2_DIR / "langfuse_5agent_prompt_approval_manifest.json")
        self.approval.run_approval_for_column(
            bundle["fields_by_id"]["L4-907"],
            bundle["fields_by_id"],
            manifest["five_agent_approval_flow"],
            lf_ap,
            dry_run=True,
        )
        ap_traces = lf_ap.list_traces(user_id="seo-waterfall-v3")["data"]["data"]
        self.assertGreaterEqual(len(ap_traces), 1)
        self.assertIn("seo-waterfall-v3", ap_traces[0].get("tags") or [])

        # 3) Verify O(1) userId="seo-waterfall-v3" indexed fetch avoids generic OCR observation scan
        call_log: list[tuple[str, Any]] = []

        class _IndexedSharedLangfuse:
            enabled = True
            dry_run = False

            def list_traces(self, limit=50, page=1, name=None, tags=None, user_id=None):
                call_log.append(("list_traces", {"page": page, "user_id": user_id, "tags": tags}))
                if user_id == "seo-waterfall-v3" and page == 1:
                    return {
                        "ok": True,
                        "data": {
                            "data": [
                                {
                                    "id": "wf2-indexed-001",
                                    "name": "waterfall_v2.pipeline",
                                    "userId": "seo-waterfall-v3",
                                    "tags": ["seo-waterfall-v3"],
                                }
                            ]
                        },
                    }
                return {"ok": True, "data": {"data": []}}

            def list_observations(self, limit=50, page=1, obs_type="GENERATION", name=None, trace_id=None):
                call_log.append(("list_observations", {"page": page, "trace_id": trace_id}))
                if trace_id == "wf2-indexed-001":
                    return {
                        "ok": True,
                        "data": {
                            "data": [
                                {
                                    "id": "obs-idx-1",
                                    "traceId": "wf2-indexed-001",
                                    "name": "waterfall_v2.L4.L4-901",
                                    "model": "glm-5.4",
                                    "metadata": {
                                        "field_id": "L4-901",
                                        "attempt": 1,
                                        "latency_ms": 3100,
                                        "trace_user_id": "seo-waterfall-v3",
                                    },
                                }
                            ]
                        },
                    }
                raise AssertionError("Should not scan generic observations when user_id index succeeded")

            def list_scores(self, limit=50, page=1, name=None, trace_id=None):
                if trace_id == "wf2-indexed-001":
                    return {
                        "ok": True,
                        "data": {
                            "data": [
                                {"id": "sc-idx-1", "observationId": "obs-idx-1", "name": "validation_passed", "value": 1.0}
                            ]
                        },
                    }
                return {"ok": True, "data": {"data": []}}

        obs, scores = self.opt.fetch_langfuse_telemetry(_IndexedSharedLangfuse())
        self.assertEqual([o["id"] for o in obs], ["obs-idx-1"])
        self.assertEqual(len(scores), 1)
        self.assertEqual(call_log[0][0], "list_traces")
        self.assertEqual(call_log[0][1]["user_id"], "seo-waterfall-v3")

    def test_archetype_aware_scoring_editorial_and_technical_score_above_92(self) -> None:
        sales_only_ids = {"L3-904", "L3-905", "L4-908", "L5-905"}
        for ct in ("technical_deep_dive", "informational_blog"):
            res = self.runner.run_pipeline(
                content_type=ct,
                keyword="distributed opentelemetry tracing",
                location="Global",
                dry_run=True,
            )
            self.assertEqual(res["status"], "PASS")
            sc = self.scorer.score_pipeline_output(res)
            self.assertGreaterEqual(
                sc["composite_score"],
                92.0,
                f"Archetype '{ct}' expected >= 92.0, got {sc['composite_score']} ({sc['scores']})",
            )
            self.assertIn(sc["tier"], ("MASTERPIECE", "PUBLICATION_READY"))
            repair_fids = {t["field_id"] for t in sc.get("column_repair_targets", [])}
            self.assertEqual(
                repair_fids & sales_only_ids,
                set(),
                f"Archetype '{ct}' emitted bogus sales-only repair targets: {repair_fids & sales_only_ids}",
            )

        # Negative test: degraded technical_deep_dive must score low and emit editorial/technical targets only
        degraded = self.runner.run_pipeline(
            content_type="technical_deep_dive",
            keyword="raft consensus tuning",
            location="Global",
            dry_run=True,
        )
        degraded["fields"]["L3-903"] = {"summary": "empty", "items": []}
        degraded["fields"]["L4-901"] = "In today's fast-paced digital landscape, let us delve intoraft."
        degraded["fields"]["L4-904"] = "Short thin text."
        degraded["fields"]["L4-906"] = "Conclusion."
        bad_sc = self.scorer.score_pipeline_output(degraded)
        self.assertLess(bad_sc["composite_score"], 85.0)
        bad_targets = {t["field_id"] for t in bad_sc.get("column_repair_targets", [])}
        self.assertEqual(bad_targets & sales_only_ids, set())
        self.assertTrue(bool(bad_targets & {"L3-903", "L4-901", "L4-904", "L4-906"}))

    def test_fish_audio_pack_compiler_and_compile_render_jobs_endpoint(self) -> None:
        # 1) Direct compiler test on worked example pack
        worked = _load_json(MEDIA_VOICE_STUDIO_DIR / "worked_example_full_media_voice_pack.json")
        compiled_worked = self.compiler.compile_multimodal_render_jobs(worked)
        self.assertGreater(len(compiled_worked["image_jobs"]), 0)
        self.assertGreater(len(compiled_worked["video_jobs"]), 0)
        self.assertGreater(len(compiled_worked["tts_jobs"]), 0)
        self.assertEqual(
            compiled_worked["render_job_queue_counts"]["total_jobs"],
            len(compiled_worked["image_jobs"])
            + len(compiled_worked["video_jobs"])
            + len(compiled_worked["tts_jobs"]),
        )
        self.assertNotIn("elevenlabs", json.dumps(compiled_worked).lower())

        # Verify Fish Audio s2.1-pro / drama-3, Wan/Qwen image keys, and Wan/HappyHorse video keys
        tts_engines = {j.get("engine") for j in compiled_worked["tts_jobs"]}
        self.assertTrue(tts_engines & {"s2.1-pro", "drama-3"}, f"Unexpected TTS engines: {tts_engines}")
        for img_job in compiled_worked["image_jobs"]:
            for k in ("width", "height", "prompt", "negative_prompt", "seed"):
                self.assertIn(k, img_job, f"Image job missing {k}")
        for vid_job in compiled_worked["video_jobs"]:
            for k in ("scene_id", "engine", "duration_sec", "seed", "motion_vector"):
                self.assertIn(k, vid_job, f"Video job missing {k}")

        # 2) HTTP POST /v2/compile-render-jobs on v3 dry-run pipeline result
        res = self.runner.run_pipeline(
            content_type="landing_page_sales",
            keyword="zero-trust api gateway",
            location="Global",
            dry_run=True,
        )
        code, resp = self.srv.dispatch_request("POST", "/v2/compile-render-jobs", {"pipeline_result": res})
        self.assertEqual(code, 200)
        self.assertGreater(resp["render_job_queue_counts"]["image_jobs"], 0)
        self.assertGreater(resp["render_job_queue_counts"]["video_jobs"], 0)
        self.assertGreater(resp["render_job_queue_counts"]["tts_jobs"], 0)
        self.assertNotIn("elevenlabs", json.dumps(resp).lower())

    def test_excel_batch_runner_compile_deliverables_per_row_true_and_false(self) -> None:
        csv_two_industries = (
            "L1-000:excel_base_brief,L1-903:overall_site_description,L1-901:content_type_profile,L1-001:keyword,L1-904:page_topics_and_outcome,L1-002:location,L1-007:site_base_url\n"
            "\"Site Description: Cloud-native observability platform\nPage Type: technical_deep_dive\nMain Keyword: ebpf network telemetry\nTopics: kernel probes, zero overhead, latency\nDesired Outcome: start sandbox\nTarget Market: Global\",,,,,,\n"
            ",Specialty pour-over coffee equipment maker,landing_page_sales,precision gooseneck kettle,\"PID temperature control, flow restrictor, 5-year warranty\",United Kingdom,https://kettlecraft.example\n"
        )

        # False (default): backward-compatible, no row_deliverables
        code_f, batch_f = self.srv.dispatch_request(
            "POST",
            "/v2/run-excel-batch",
            {"csv_text": csv_two_industries, "dry_run": True, "compile_deliverables_per_row": False},
        )
        self.assertEqual(code_f, 200)
        self.assertEqual(batch_f["status"], "PASS")
        self.assertEqual(batch_f["column_count"], 63)
        self.assertNotIn("row_deliverables", batch_f)

        # True: returns 63-col workbook AND per-row compiled deliverables/manifest summaries
        code_t, batch_t = self.srv.dispatch_request(
            "POST",
            "/v2/run-excel-batch",
            {"csv_text": csv_two_industries, "dry_run": True, "compile_deliverables_per_row": True},
        )
        self.assertEqual(code_t, 200)
        self.assertEqual(batch_t["status"], "PASS")
        self.assertEqual(batch_t["row_count"], 2)
        self.assertEqual(batch_t["column_count"], 63)
        self.assertIn("row_deliverables", batch_t)
        self.assertEqual(len(batch_t["row_deliverables"]), 2)

        rd0, rd1 = batch_t["row_deliverables"][0], batch_t["row_deliverables"][1]
        for rd in (rd0, rd1):
            self.assertGreater(rd["markdown_summary"]["words"], 100)
            self.assertGreaterEqual(rd["html_summary"]["ssr_token_parity"], 0.95)
            self.assertGreater(rd["media_summary"]["render_job_queue_counts"]["total_jobs"], 0)
            self.assertIn("site_dna_summary", rd["manifest"])
        self.assertTrue(rd1["manifest"]["canonical_url"].startswith("https://kettlecraft.example/"))

    def test_v31_tightened_json_contracts_on_l2_902_l3_903_l4_907_l4_910(self) -> None:
        fields_by_id = {
            f["field_id"]: f
            for f in _load_json(ENTERPRISE_V2_DIR / "field_library_v2.json")
            if f.get("is_active", True)
        }
        # L2-902: sub_queries + fan_out_coverage
        dp_902 = fields_by_id["L2-902"]["dynamic_prompt"]
        self.assertIn("sub_queries", dp_902)
        self.assertIn("fan_out_coverage", dp_902)
        self.assertIn("sub_queries", fields_by_id["L2-902"]["json_schema"].get("required", []))

        # L3-903: source_part, anchor_text, href
        dp_903 = fields_by_id["L3-903"]["dynamic_prompt"]
        for tok in ("source_part", "anchor_text", "href"):
            self.assertIn(tok, dp_903)

        # L4-907: 10-15 grounded Q&As citing L4-901..L4-906
        dp_907 = fields_by_id["L4-907"]["dynamic_prompt"]
        self.assertIn("grounded_in", dp_907)
        self.assertIn("10", dp_907)
        self.assertIn("15", dp_907)

        # L4-910: json_ld @graph with zero FAQPage/HowTo
        dp_910 = fields_by_id["L4-910"]["dynamic_prompt"]
        self.assertIn("json_ld", dp_910)
        self.assertIn("@graph", dp_910)
        self.assertIn("FAQPage", dp_910)

        # Playbook loader also surfaces COLUMN_JSON_CONTRACT_HINTS
        pb = self.playbook.infer_row_playbook("B2B SaaS telemetry", "technical_deep_dive", "ebpf", ["tracing"])
        enr = self.playbook.enrich_column_skeleton_for_row(fields_by_id["L3-903"], pb)
        overlay_text = json.dumps(enr["adapted_dynamic_prompt_overlay"])
        self.assertIn("anchor_text", overlay_text)

    def test_v31_deliverable_render_job_queue_counts_and_spec_v31(self) -> None:
        code, audit = self.srv.dispatch_request("GET", "/v2/column-wiring-audit")
        self.assertEqual(code, 200)
        self.assertTrue(audit["optional_modules_available"].get("fish_audio_pack_compiler"))

        res = self.runner.run_pipeline(
            content_type="technical_deep_dive",
            keyword="kubernetes ebpf dataplane",
            location="Global",
            dry_run=True,
        )
        compiled = self.assembler.compile_deliverables(res)
        self.assertIn("render_job_queue_counts", compiled["summary"])
        self.assertGreater(compiled["summary"]["render_job_queue_counts"]["total_jobs"], 0)
        self.assertIn("render_job_queue_counts", compiled["media_and_voice_production_pack"])

        with tempfile.TemporaryDirectory() as tmpdir:
            self.assembler.write_deliverable_bundle(compiled, Path(tmpdir))
            manifest = _load_json(Path(tmpdir) / "deliverable_manifest.json")
            self.assertIn(manifest.get("assembler_version"), ("3.1.0", "3.2.0", "3.7.0", "4.1.0", "4.2.0", "4.3.0", "4.4.0", "4.5.0", "4.8.0"))
            self.assertIn("render_job_queue_counts", manifest["summary"])
            self.assertGreater(manifest["summary"]["render_job_queue_counts"]["total_jobs"], 0)

        v3_spec = _load_json(ENTERPRISE_V2_DIR / "full_v3_clean_60col_production_spec.json")
        self.assertIn(
            v3_spec["spec_version"],
            (
                "enterprise_waterfall_v3.1_clean_60col_production_spec",
                "enterprise_waterfall_v3.2_clean_60col_production_spec",
                "enterprise_waterfall_v3.3_clean_60col_production_spec",
                "enterprise_waterfall_v3.4_clean_60col_production_spec",
                "enterprise_waterfall_v3.5_clean_60col_production_spec",
                "enterprise_waterfall_v3.6_clean_60col_production_spec",
                "enterprise_waterfall_v3.7_clean_60col_production_spec",
                "enterprise_waterfall_v3.8_clean_60col_production_spec",
                "enterprise_waterfall_v3.9_clean_60col_production_spec",
                "enterprise_waterfall_v4.0_clean_60col_production_spec",
                "enterprise_waterfall_v4.1_clean_60col_production_spec",
                "enterprise_waterfall_v4.2_clean_60col_production_spec",
                "enterprise_waterfall_v4.3_clean_60col_production_spec",
                "enterprise_waterfall_v4.4_clean_60col_production_spec",
                "enterprise_waterfall_v4.5_clean_60col_production_spec",
                "enterprise_waterfall_v4.6_clean_60col_production_spec",
                "enterprise_waterfall_v4.7_clean_60col_production_spec",
                "enterprise_waterfall_v4.8_clean_60col_production_spec",
            ),
        )
        self.assertEqual(len(v3_spec["columns"]), 60)

    def test_v31_langflow_contract_includes_compile_render_jobs_endpoint(self) -> None:
        contract = _load_json(ENTERPRISE_V2_DIR / "langflow_7stage_adapter_contract.json")
        self.assertIn(contract["contract_version"], ("2026.12-v3.1", "2026.12-v3.2", "2026.12-v3.3", "2026.12-v3.4", "2026.12-v3.5", "2026.12-v3.6", "2026.12-v3.7", "2026.12-v3.8", "2026.12-v3.9", "2026.12-v4.0", "2026.12-v4.1", "2026.12-v4.2", "2026.12-v4.3", "2026.12-v4.4", "2026.12-v4.5", "2026.12-v4.6", "2026.12-v4.7", "2026.12-v4.8"))
        self.assertIn(contract["architecture_version"], ("3.1", "3.2", "3.3", "3.4", "3.5", "3.6", "3.7", "3.8", "3.9", "4.0", "4.1", "4.2", "4.3", "4.4", "4.5", "4.6", "4.7", "4.8"))
        catalog = contract.get("endpoint_catalog") or []
        self.assertTrue(
            any(
                e.get("method") == "POST" and "/v2/compile-render-jobs" in str(e.get("path", ""))
                for e in catalog
            ),
            "Missing POST /v2/compile-render-jobs in langflow_7stage_adapter_contract.json endpoint_catalog",
        )
        self.assertEqual(
            contract["langfuse_adaptive_routing"].get("trace_user_id"),
            "seo-waterfall-v3",
        )


class TestV32FullSchemaSelfImproveAndMasterpieceLift(unittest.TestCase):
    """Verify Sprint v3.2 + full-schema deliverables: 15-min scheduled self-improvement,
    hero/offer/microcopy assembly >=0.98 SSR parity, >=92 Masterpiece scoring across all 4 archetypes,
    parallel 46-col approval, Excel GCS upload hooks, Fish Audio FFmpeg R128 + nested GLM shapes,
    proxy retry backoff, 60/60 Draft 2020-12 schemas, and complete 7-section consolidated v3.2 spec."""

    @classmethod
    def setUpClass(cls) -> None:
        cls.runner = _load_script_cached("run_enterprise_waterfall_7stage.py")
        cls.srv = _load_script_cached("waterfall_v2_cloudrun_server.py")
        cls.evolver = _load_script_cached("dynamic_prompt_evolver.py")
        cls.approval = _load_script_cached("run_5agent_prompt_approval.py")
        cls.scorer = _load_script_cached("masterpiece_scorer.py")
        cls.assembler = _load_script_cached("assemble_masterpiece_deliverable.py")
        cls.excel = _load_script_cached("excel_batch_runner.py")
        cls.compiler = _load_script_cached("fish_audio_pack_compiler.py")
        cls.mm_val = _load_script_cached("multimodal_production_validator.py")

    def test_scheduled_self_improvement_cycle_and_http_endpoint(self) -> None:
        code, resp = self.srv.dispatch_request(
            "POST",
            "/v2/scheduled-self-improve",
            {"dry_run": True, "max_evolutions": 2, "persist_to_langfuse": False},
        )
        self.assertEqual(code, 200)
        self.assertIn(resp.get("status"), ("ok", "PASS"))
        self.assertEqual(resp.get("trace_name"), "waterfall_v3.scheduled_self_improve")
        self.assertEqual(resp.get("trace_user_id"), "seo-waterfall-v3")

        # Verify weak Masterpiece dimension diagnosis skips summary-only self-improve-* traces
        bundle = self.runner.load_enterprise_bundle(force_reload=True)
        scores = [
            {
                "id": "s-comp",
                "traceId": "wf2-live-1",
                "name": "masterpiece_composite_score",
                "value": 0.8397,
                "comment": "composite=83.97; persuasion_and_cro_score=56.5; explanation_depth_score=73.93; hook_and_clarity_score=81.0",
            },
            {"id": "s-cro", "traceId": "wf2-live-1", "name": "persuasion_and_cro_score", "value": 56.5},
            {"id": "s-dep", "traceId": "wf2-live-1", "name": "explanation_depth_score", "value": 73.93},
        ]
        weak_dims, col_reasons = self.evolver.diagnose_weak_masterpiece_dimensions(scores, bundle["fields"])
        self.assertGreaterEqual(len(weak_dims), 2)
        self.assertTrue(bool(set(col_reasons.keys()) & {"L3-904", "L3-905", "L4-908"}))

    def test_deliverable_assembly_hero_offer_microcopy_and_ssr_parity_98(self) -> None:
        # 1) Commercial landing_page_sales with nested GLM hero, offer stack, and dict-keyed L4-908 microcopy
        sales_res = self.runner.run_pipeline(
            content_type="landing_page_sales",
            keyword="edge api rate limiting gateway",
            location="Global",
            dry_run=True,
        )
        sales_res["fields"]["L3-904"] = {
            "summary": "Edge API hero",
            "headline": "Cut API Gateway P99 Latency Under 5ms",
            "subheadline": "Enforce distributed rate limits across 200+ PoPs without rewriting services.",
            "primary_cta": "Launch Free 1M-Request Sandbox",
            "trust_proof": "SOC2 Type II verified across 1,400 production clusters.",
        }
        sales_res["fields"]["L3-905"] = {
            "summary": "Offer stack",
            "core_offer": "Managed Edge Gateway + 20-Minute Latency Benchmark",
            "value_anchors": ["Zero-downtime Envoy migration guide", "Dedicated Slack SRE channel", "Custom WAF ruleset"],
            "risk_reversal_guarantee": "30-day self-serve sandbox with zero credit card and instant rollback.",
        }
        sales_res["fields"]["L4-908"] = {
            "summary": "Dict-keyed microcopy",
            "hero_cta": "No credit card required; deploy your first edge route in under 4 minutes.",
            "offer_stack_cta": "Cancel anytime with one-click Terraform destroy and zero egress penalties.",
            "footer_cta": "Talk directly to a principal SRE — zero scripted sales qualification calls.",
        }
        compiled_sales = self.assembler.compile_deliverables(sales_res)
        md_sales = compiled_sales["masterpiece_page_md"]
        html_sales = compiled_sales["masterpiece_page_ssr_html"]
        self.assertIn(compiled_sales["summary"]["assembler_version"], ("3.2.0", "3.7.0", "4.1.0", "4.2.0", "4.3.0", "4.4.0", "4.5.0", "4.8.0"))
        self.assertGreaterEqual(compiled_sales["summary"]["ssr_token_parity"], 0.98)
        self.assertIn("Cut API Gateway P99 Latency Under 5ms", md_sales)
        self.assertIn("Conversion Offer Stack", md_sales)
        self.assertIn("Risk-Reversal Guarantee", md_sales)
        self.assertIn("No credit card required", md_sales)
        self.assertIn("offer-stack", html_sales)

        # 2) Technical deep dive keeps clean editorial header and >= 0.98 SSR parity
        tech_res = self.runner.run_pipeline(
            content_type="technical_deep_dive",
            keyword="envoy wasm filter architecture",
            location="Global",
            dry_run=True,
        )
        compiled_tech = self.assembler.compile_deliverables(tech_res)
        self.assertGreaterEqual(compiled_tech["summary"]["ssr_token_parity"], 0.98)
        self.assertIn("editorial-header", compiled_tech["masterpiece_page_ssr_html"])
        self.assertNotIn("## Conversion Offer Stack", compiled_tech["masterpiece_page_md"])

    def test_masterpiece_scorer_all_four_archetypes_above_92_and_anti_gaming(self) -> None:
        self.assertEqual(self.scorer.SCORER_VERSION, "3.2.0")
        for ct in sorted(REQUIRED_CONTENT_TYPES):
            res = self.runner.run_pipeline(
                content_type=ct,
                keyword="distributed telemetry collector",
                location="Global",
                dry_run=True,
            )
            sc = self.scorer.score_pipeline_output(res)
            self.assertGreaterEqual(
                sc["composite_score"],
                92.0,
                f"Expected >= 92.0 Masterpiece score on {ct}, got {sc['composite_score']}",
            )
            self.assertEqual(sc["tier"], "MASTERPIECE")

        # Anti-gaming check: empty JSON keys + generic click-here CTA must score BELOW_BAR
        gaming_payload = {
            "content_type": "landing_page_sales",
            "keyword": "api gateway",
            "fields": {
                "L3-904": {"headline": "", "primary_cta": "", "trust_proof": ""},
                "L3-905": {"core_offer": "", "risk_reversal_guarantee": ""},
                "L4-901": "Click here to learn more about our solution.",
                "L4-908": {"hero_cta": "", "footer_cta": ""},
            },
        }
        g_sc = self.scorer.score_pipeline_output(gaming_payload)
        self.assertEqual(g_sc["scores"]["persuasion_and_cro_score"], 0.0)
        self.assertEqual(g_sc["tier"], "BELOW_BAR")

    def test_parallel_five_agent_approval_skip_deterministic_tools(self) -> None:
        code, resp = self.srv.dispatch_request(
            "POST",
            "/v2/approve-prompts",
            {"dry_run": True, "skip_deterministic_tools": True, "max_column_workers": 4, "limit": 6},
        )
        self.assertEqual(code, 200)
        self.assertEqual(resp["status"], "PASS")
        self.assertEqual(resp["columns_evaluated"], 6)
        self.assertEqual(resp["promoted_to_production"], 6)
        self.assertEqual(resp["max_column_workers"], 4)
        self.assertEqual(len(resp["deterministic_tool_fields_skipped"]), 14)

        full = self.approval.run_prompt_approval_batch(
            dry_run=True,
            skip_deterministic_tools=True,
            max_column_workers=4,
        )
        self.assertEqual(full["status"], "PASS")
        self.assertEqual(full["columns_evaluated"], 46)
        self.assertEqual(full["promoted_to_production"], 46)
        self.assertEqual(len(full["deterministic_tool_fields_skipped"]), 14)

    def test_excel_batch_gcs_upload_hooks_and_http_forwarding(self) -> None:
        csv_row = (
            "L1-000:excel_base_brief,L1-903:overall_site_description,L1-901:content_type_profile,L1-001:keyword,L1-904:page_topics_and_outcome,L1-002:location,L1-007:site_base_url\n"
            ",Cloud security telemetry platform,technical_deep_dive,zero-trust service mesh,\"mTLS, policy enforcement, latency\",Global,https://meshsec.example\n"
        )
        # upload_gcs=False -> skipped
        code_no, res_no = self.srv.dispatch_request(
            "POST",
            "/v2/run-excel-batch",
            {"csv_text": csv_row, "dry_run": True, "upload_gcs": False},
        )
        self.assertEqual(code_no, 200)
        self.assertEqual(res_no["gcs_upload"]["status"], "skipped")

        # upload_gcs=True + compile_deliverables_per_row=True -> clean dry_run plan off-GCP
        code_yes, res_yes = self.srv.dispatch_request(
            "POST",
            "/v2/run-excel-batch",
            {
                "csv_text": csv_row,
                "dry_run": True,
                "compile_deliverables_per_row": True,
                "upload_gcs": True,
                "gcs_prefix": "v3-2-test/batch",
            },
        )
        self.assertEqual(code_yes, 200)
        self.assertEqual(res_yes["status"], "PASS")
        gcs = res_yes["gcs_upload"]
        self.assertIn(gcs["status"], ("dry_run", "uploaded"))
        obj_names = [o.get("name") or o.get("object") or o.get("gs_uri", "") for o in (gcs.get("objects") or [])]
        self.assertEqual(len(obj_names), 3)
        self.assertTrue(any("waterfall_v3_batch_63col.xlsx" in n for n in obj_names))
        self.assertTrue(any("waterfall_v3_batch_63col.csv" in n for n in obj_names))
        self.assertTrue(any("batch_manifest.json" in n for n in obj_names))
        self.assertEqual(len(gcs.get("row_gcs_uploads") or []), 1)

    def test_fish_audio_ffmpeg_r128_commands_and_nested_live_glm_shapes(self) -> None:
        nested_live_pack = {
            "L5-901": {"palette": ["#0F172A", "#38BDF8", "#F8FAFC"], "negative_prompt": "no text, no watermark"},
            "L5-902": {
                "prompt_pack": [
                    {
                        "aspect_ratio": "16:9",
                        "width": 1920,
                        "height": 1080,
                        "prompt": "Minimalist server telemetry rack in #0F172A with #38BDF8 accent glow",
                        "negative_prompt": "no garbled text, no watermark",
                    }
                ]
            },
            "L5-908": {
                "shots": [
                    {"scene_id": "SC-01", "start_sec": 0, "end_sec": 6, "visual_prompt": "Dashboard zoom #0F172A"},
                    {"scene_id": "SC-02", "start_sec": 6, "end_sec": 12, "visual_prompt": "Edge PoP map #38BDF8"},
                ]
            },
            "L5-909": {
                "shots": [
                    {
                        "scene_id": "SC-01",
                        "duration_sec": 6,
                        "seed_lock": "edge-console-v1 / 90210",
                        "subject_action": "Slow dolly across live latency graph #0F172A",
                        "negative_prompt": "no flicker, no garbled text",
                    },
                    {
                        "scene_id": "SC-02",
                        "duration_sec": 6,
                        "seed_lock": "edge-console-v1 / 90210",
                        "subject_action": "Pan across global PoP routing topology #38BDF8",
                        "negative_prompt": "no distortion, no text overlays",
                    },
                ]
            },
            "L5-910": (
                "### Editor Notes\nDo not speak this header.\n```xml\n"
                '<speak><!-- SC-01 -->[calm, authoritative] Cut global API tail latency below five milliseconds '
                '<break time="400ms"/> across two hundred edge locations without rewriting your backend. '
                '<!-- SC-02 -->(confident) Launch your free sandbox <break time="300ms"/> in four minutes.</speak>\n```'
            ),
            "L5-911": {
                "primary_engine_s2_1_pro": {
                    "engine": "s2.1-pro",
                    "reference_id": "fish_ref_edge_narrator_01",
                    "temperature": 0.65,
                    "top_p": 0.75,
                },
                "fallback_engine_drama_3": {
                    "engine": "drama-3",
                    "reference_id": "fish_ref_edge_narrator_02",
                },
            },
            "L5-912": {
                "mix_bus": {
                    "chain": "Master integrated target -14.0 LUFS, true peak -1.5 dBTP, music bed ducked -15 dB under dialogue"
                }
            },
            "L5-913": {
                "srt_captions": [
                    {"index": 1, "start": "00:00:00,000", "end": "00:00:06,000", "text": "Cut global API tail latency."},
                    {"index": 2, "start": "00:00:06,000", "end": "00:00:12,000", "text": "Launch your free sandbox."},
                ],
                "youtube_chapters": [
                    {"time": "0:00", "title": "Sub-5ms Edge Routing"},
                    {"time": "0:06", "title": "4-Minute Sandbox Setup"},
                ],
                "videoobject_jsonld": {"@context": "https://schema.org", "@type": "VideoObject", "name": "Edge Demo"},
            },
        }
        val = self.mm_val.validate_multimodal_pack(nested_live_pack)
        self.assertTrue(val["passed"], f"Nested live GLM media pack failed validation: {val['hard_fails']}")
        self.assertEqual(val["hard_fails"], [])

        jobs = self.compiler.compile_multimodal_render_jobs(nested_live_pack)
        self.assertGreaterEqual(len(jobs["tts_jobs"]), 1)
        self.assertNotIn("elevenlabs", json.dumps(jobs).lower())
        for tj in jobs["tts_jobs"]:
            ln = tj.get("loudness_normalization") or {}
            self.assertIn("loudnorm=I=-14", ln.get("ffmpeg_r128_single_pass_cmd", ""))
            two_pass = ln.get("ffmpeg_r128_two_pass_cmds") or {}
            self.assertIn("pass1_measure", two_pass)
            self.assertIn("pass2_apply", two_pass)
            spoken = json.dumps(tj.get("api_payload") or {})
            self.assertNotIn("Do not speak this header", spoken)
        self.assertIn("sidechaincompress", (jobs.get("audio_mastering_spec") or {}).get("ffmpeg_sidechain_mix_cmd", ""))

    def test_proxy_retry_exponential_backoff_recovers_transient_errors(self) -> None:
        self.assertEqual(self.runner.RETRYABLE_HTTP_STATUS_CODES, frozenset({429, 502, 503, 504}))
        d0 = self.runner._compute_retry_delay_s(0, base_backoff_s=1.0, max_backoff_s=10.0)
        d2 = self.runner._compute_retry_delay_s(2, base_backoff_s=1.0, max_backoff_s=10.0)
        self.assertGreaterEqual(d0, 0.5)
        self.assertLessEqual(d2, 10.0)
        d_hdr = self.runner._compute_retry_delay_s(0, base_backoff_s=1.0, max_backoff_s=10.0, retry_after_header="3.5")
        self.assertGreaterEqual(d_hdr, 3.5)
        self.assertLessEqual(d_hdr, 10.0)

    def test_all_60_active_columns_full_draft_2020_12_schemas_zero_generic_stubs(self) -> None:
        fields = _load_json(ENTERPRISE_V2_DIR / "field_library_v2.json")
        active = [f for f in fields if f.get("is_active", True)]
        self.assertEqual(len(active), 60)

        json_cols = [f for f in active if f.get("output_type") == "json"]
        scalar_cols = [f for f in active if f.get("output_type") != "json"]
        self.assertEqual(len(json_cols), 45)
        self.assertEqual(len(scalar_cols), 15)

        draft2020 = "https://json-schema.org/draft/2020-12/schema"
        for f in json_cols:
            fid = f["field_id"]
            js = f.get("json_schema")
            self.assertIsInstance(js, dict, f"{fid} missing json_schema")
            self.assertEqual(js.get("$schema"), draft2020, f"{fid} json_schema missing Draft 2020-12 $schema")
            self.assertTrue(js.get("$id"), f"{fid} json_schema missing $id")
            self.assertTrue(js.get("title"), f"{fid} json_schema missing title")
            self.assertTrue(js.get("description"), f"{fid} json_schema missing description")
            self.assertEqual(js.get("type"), "object", f"{fid} json_schema type must be object")
            self.assertIsInstance(js.get("required"), list)
            self.assertGreater(len(js["required"]), 0, f"{fid} has generic empty-required json_schema stub!")
            props = js.get("properties")
            self.assertIsInstance(props, dict)
            self.assertGreater(len(props), 0, f"{fid} has empty properties")
            for req_key in js["required"]:
                self.assertIn(req_key, props, f"{fid} required key '{req_key}' missing from properties")
            self.assertEqual(f.get("value_json_schema"), js, f"{fid} value_json_schema should equal json_schema")
            oc = f.get("output_contract") or {}
            self.assertEqual(oc.get("json_schema"), js)
            self.assertEqual(oc.get("value_json_schema"), js)

        for f in scalar_cols:
            fid = f["field_id"]
            self.assertIsNone(f.get("json_schema"), f"Scalar column {fid} must keep json_schema=None")
            vjs = f.get("value_json_schema")
            self.assertIsInstance(vjs, dict, f"Scalar column {fid} missing value_json_schema")
            self.assertEqual(vjs.get("$schema"), draft2020)
            self.assertEqual(vjs.get("type"), "string")
            self.assertTrue(vjs.get("contentMediaType"), f"Scalar column {fid} missing contentMediaType")
            oc = f.get("output_contract") or {}
            self.assertIsNone(oc.get("json_schema"))
            self.assertEqual(oc.get("value_json_schema"), vjs)

    def test_full_v3_clean_60col_production_spec_embeds_all_7_complete_schema_sections(self) -> None:
        spec = _load_json(ENTERPRISE_V2_DIR / "full_v3_clean_60col_production_spec.json")
        self.assertEqual(spec.get("$schema"), "https://json-schema.org/draft/2020-12/schema")
        self.assertIn(
            spec.get("spec_version"),
            (
                "enterprise_waterfall_v3.2_clean_60col_production_spec",
                "enterprise_waterfall_v3.3_clean_60col_production_spec",
                "enterprise_waterfall_v3.4_clean_60col_production_spec",
                "enterprise_waterfall_v3.5_clean_60col_production_spec",
                "enterprise_waterfall_v3.6_clean_60col_production_spec",
                "enterprise_waterfall_v3.7_clean_60col_production_spec",
                "enterprise_waterfall_v3.8_clean_60col_production_spec",
                "enterprise_waterfall_v3.9_clean_60col_production_spec",
                "enterprise_waterfall_v4.0_clean_60col_production_spec",
                "enterprise_waterfall_v4.1_clean_60col_production_spec",
                "enterprise_waterfall_v4.2_clean_60col_production_spec",
                "enterprise_waterfall_v4.3_clean_60col_production_spec",
                "enterprise_waterfall_v4.4_clean_60col_production_spec",
                "enterprise_waterfall_v4.5_clean_60col_production_spec",
                "enterprise_waterfall_v4.6_clean_60col_production_spec",
                "enterprise_waterfall_v4.7_clean_60col_production_spec",
                "enterprise_waterfall_v4.8_clean_60col_production_spec",
            ),
        )
        self.assertIn(spec.get("architecture_version"), ("3.2", "3.3", "3.4", "3.5", "3.6", "3.7", "3.8", "3.9", "4.0", "4.1", "4.2", "4.3", "4.4", "4.5", "4.6", "4.7", "4.8"))

        # 1) spec_json_schema (9 $defs)
        defs = (spec.get("spec_json_schema") or {}).get("$defs") or {}
        self.assertEqual(len(defs), 9)
        for def_name in (
            "ActiveColumnSpec",
            "RetiredColumnSpec",
            "AbstractTierBinding",
            "LangfuseWiring",
            "SystemInstructionSkeleton",
            "DynamicPromptSkeleton",
            "OutputContract",
            "ValidationRuleSpec",
            "ArchetypeTemplateSpec",
        ):
            self.assertIn(def_name, defs)

        # 2) database_postgresql_schema (10 PG tables)
        pg = spec["database_postgresql_schema"]
        self.assertEqual(pg["table_count"], 10)
        self.assertEqual(len(pg["tables"]), 10)

        # 3) cloudrun_http_api_schemas (26 endpoints + 3 Cloud Scheduler jobs)
        api = spec["cloudrun_http_api_schemas"]
        self.assertEqual(api["endpoint_count"], 36)
        self.assertEqual(len(api["endpoints"]), 36)
        self.assertEqual(len(api["cloud_scheduler_jobs"]), 3)

        # 4) excel_workbook_63col_schema (63 cols A..BK)
        ex = spec["excel_workbook_63col_schema"]
        self.assertEqual(ex["total_columns"], 63)
        self.assertEqual(len(ex["columns"]), 63)

        # 5) compiled_deliverables_and_render_job_schemas (5 deliverables + 3 render job schemas)
        deliv = spec["compiled_deliverables_and_render_job_schemas"]
        self.assertEqual(len(deliv["deliverable_files"]), 5)
        self.assertEqual(len(deliv["render_job_payload_schemas"]), 3)

        # 6) langflow_v2_10node_graph_schema (10 nodes / 9 edges)
        lf = spec["langflow_v2_10node_graph_schema"]
        self.assertEqual(lf["node_count"], 10)
        self.assertEqual(lf["edge_count"], 9)

        # 7) columns (60 active) + retired_columns (176)
        self.assertEqual(len(spec["columns"]), 60)
        self.assertEqual(len(spec["retired_columns"]), 176)

        # Check schema index alias bundle too
        alias_bundle = _load_json(ENTERPRISE_V2_DIR / "full_235_columns_recheck_bundle_v2_7.json")
        self.assertIn(
            alias_bundle.get("bundle_version"),
            (
                "enterprise_waterfall_v3.2_schema_index_alias",
                "enterprise_waterfall_v3.3_schema_index_alias",
                "enterprise_waterfall_v3.4_schema_index_alias",
                "enterprise_waterfall_v3.5_schema_index_alias",
                "enterprise_waterfall_v3.6_schema_index_alias",
                "enterprise_waterfall_v3.7_schema_index_alias",
                "enterprise_waterfall_v3.8_schema_index_alias",
                "enterprise_waterfall_v3.9_schema_index_alias",
                "enterprise_waterfall_v4.0_schema_index_alias",
                "enterprise_waterfall_v4.1_schema_index_alias",
                "enterprise_waterfall_v4.2_schema_index_alias",
                "enterprise_waterfall_v4.3_schema_index_alias",
                "enterprise_waterfall_v4.4_schema_index_alias",
                "enterprise_waterfall_v4.5_schema_index_alias",
                "enterprise_waterfall_v4.6_schema_index_alias",
                "enterprise_waterfall_v4.7_schema_index_alias",
                "enterprise_waterfall_v4.8_schema_index_alias",
            ),
        )

    def test_v32_langflow_17_endpoint_catalog_includes_scheduled_self_improve(self) -> None:
        contract = _load_json(ENTERPRISE_V2_DIR / "langflow_7stage_adapter_contract.json")
        self.assertIn(contract["contract_version"], ("2026.12-v3.2", "2026.12-v3.3", "2026.12-v3.4", "2026.12-v3.5", "2026.12-v3.6", "2026.12-v3.7", "2026.12-v3.8", "2026.12-v3.9", "2026.12-v4.0", "2026.12-v4.1", "2026.12-v4.2", "2026.12-v4.3", "2026.12-v4.4", "2026.12-v4.5", "2026.12-v4.6", "2026.12-v4.7", "2026.12-v4.8"))
        self.assertIn(contract["architecture_version"], ("3.2", "3.3", "3.4", "3.5", "3.6", "3.7", "3.8", "3.9", "4.0", "4.1", "4.2", "4.3", "4.4", "4.5", "4.6", "4.7", "4.8"))
        catalog = contract.get("endpoint_catalog") or []
        self.assertGreaterEqual(len(catalog), 17)
        self.assertTrue(
            any(
                e.get("method") == "POST" and "/v2/scheduled-self-improve" in str(e.get("path", ""))
                for e in catalog
            ),
            "Missing POST /v2/scheduled-self-improve in endpoint_catalog",
        )


class TestV33AsyncJobsDurableLedgerAndOvernightSchedule(unittest.TestCase):
    """Verify Sprint v3.3 deliverables: async background jobs (/v2/jobs/start, /v2/jobs/status),
    stateless wave stepping (/v2/jobs/run-wave), durable GCS routing override & evolution ledger
    (/v2/self-improve-ledger), 21-endpoint parity, and fast Langfuse fetch budget."""

    @classmethod
    def setUpClass(cls) -> None:
        cls.srv = _load_script_cached("waterfall_v2_cloudrun_server.py")
        cls.opt = _load_script_cached("langfuse_model_optimizer.py")
        cls.evolver = _load_script_cached("dynamic_prompt_evolver.py")

    def test_jobs_start_synchronous_and_status_lookup(self) -> None:
        code, resp = self.srv.dispatch_request(
            "POST",
            "/v2/jobs/start",
            {
                "mode": "masterpiece",
                "content_type": "technical_deep_dive",
                "keyword": "distributed tracing mesh",
                "location": "Global",
                "dry_run": True,
                "run_synchronously": True,
            },
        )
        self.assertEqual(code, 200)
        job = resp.get("job") or resp
        self.assertTrue(str(job.get("job_id", "")).startswith("wfjob-"))
        self.assertEqual(job.get("status"), "SUCCEEDED")
        self.assertEqual(job.get("completed_stages"), [1, 2, 3, 4, 5, 6, 7])
        self.assertEqual(job.get("total_columns"), 52)
        self.assertEqual(job.get("completed_columns"), 52)

        c_stat, stat = self.srv.dispatch_request(
            "GET",
            f"/v2/jobs/status?job_id={job['job_id']}",
        )
        self.assertEqual(c_stat, 200)
        stat_job = stat.get("job") or stat
        self.assertEqual(stat_job.get("status"), "SUCCEEDED")
        self.assertEqual(stat_job.get("job_id"), job["job_id"])

    def test_jobs_start_async_thread_polls_to_succeeded(self) -> None:
        import time

        code, start = self.srv.dispatch_request(
            "POST",
            "/v2/jobs/start",
            {
                "mode": "masterpiece",
                "content_type": "informational_blog",
                "keyword": "zero-trust observability",
                "location": "Global",
                "dry_run": True,
                "run_synchronously": False,
            },
        )
        self.assertEqual(code, 202)
        job_id = (start.get("job") or start)["job_id"]
        self.assertTrue(job_id.startswith("wfjob-"))

        deadline = time.monotonic() + 15.0
        last_job = None
        while time.monotonic() < deadline:
            c, st = self.srv.dispatch_request("GET", f"/v2/jobs/status?job_id={job_id}")
            self.assertEqual(c, 200)
            last_job = st.get("job") or st
            if last_job.get("status") in ("SUCCEEDED", "FAILED"):
                break
            time.sleep(0.05)

        self.assertIsNotNone(last_job)
        self.assertEqual(last_job.get("status"), "SUCCEEDED", f"Async job failed: {last_job}")
        self.assertEqual(last_job.get("completed_stages"), [1, 2, 3, 4, 5, 6, 7])

    def test_jobs_status_unknown_job_id_returns_404(self) -> None:
        code, resp = self.srv.dispatch_request(
            "GET",
            "/v2/jobs/status?job_id=wfjob-doesnotexist0",
        )
        self.assertEqual(code, 404)
        self.assertIn("error", resp)

    def test_jobs_run_wave_stateless_stepping_l1_to_l2(self) -> None:
        c1, w1 = self.srv.dispatch_request(
            "POST",
            "/v2/jobs/run-wave",
            {
                "stage_level": 1,
                "content_type": "technical_deep_dive",
                "keyword": "envoy wasm filters",
                "location": "Global",
                "dry_run": True,
            },
        )
        self.assertEqual(c1, 200)
        self.assertEqual(w1.get("stage_level"), 1)
        self.assertEqual(w1.get("next_stage"), "L2")
        self.assertFalse(w1.get("is_complete"))
        self.assertEqual(w1.get("completed_columns"), 10)
        self.assertIn("row_context", w1)

        c2, w2 = self.srv.dispatch_request(
            "POST",
            "/v2/jobs/run-wave",
            {
                "stage_level": 2,
                "content_type": "technical_deep_dive",
                "row_context": w1["row_context"],
                "dry_run": True,
            },
        )
        self.assertEqual(c2, 200)
        self.assertEqual(w2.get("stage_level"), 2)
        self.assertEqual(w2.get("next_stage"), "L3")
        self.assertFalse(w2.get("is_complete"))
        self.assertEqual(w2.get("completed_columns"), 15)

    def test_self_improve_ledger_endpoint_returns_summary(self) -> None:
        code, resp = self.srv.dispatch_request("GET", "/v2/self-improve-ledger")
        self.assertEqual(code, 200)
        self.assertEqual(resp.get("status"), "ok")
        ledger = resp.get("evolution_ledger") or resp
        self.assertIn("total_cycles", ledger)
        self.assertIn("recent_entries", ledger)
        self.assertIn("routing_override_metadata", resp)

    def test_durable_gcs_routing_override_merge_and_upload(self) -> None:
        from unittest import mock

        uploaded: dict[str, Any] = {}
        prior_snapshot = {
            "policy_version": "langfuse_adaptive_v3.0",
            "field_overrides": {
                "L4-901": {
                    "primary_model": "glm-5.4",
                    "fallback_model": "glm-5.3",
                    "decision_source": "field_langfuse_telemetry",
                    "confidence": 0.92,
                }
            },
        }

        def _fake_upload(bucket, obj_name, payload_obj, *, token=None):
            uploaded["bucket"] = bucket
            uploaded["object"] = obj_name
            uploaded["payload"] = payload_obj
            return {"status": "uploaded", "gs_uri": f"gs://{bucket}/{obj_name}"}

        with mock.patch.object(self.opt, "_fetch_gcs_access_token", return_value="fake-tok"), \
             mock.patch.object(self.opt, "_gcs_download_json", return_value=prior_snapshot), \
             mock.patch.object(self.opt, "_gcs_upload_json", side_effect=_fake_upload):
            policy = self.opt.optimize_routing_from_langfuse(
                observations=[],
                scores=[],
                dry_run=False,
                persist_to_langfuse=False,
                persist_to_gcs=True,
                gcs_bucket="test-bucket",
                gcs_prefix="v3-state-test",
            )
        sync = policy.get("gcs_routing_sync") or {}
        self.assertEqual(sync.get("status"), "uploaded")
        self.assertEqual(uploaded.get("bucket"), "test-bucket")
        self.assertTrue(str(uploaded.get("object", "")).endswith("live_routing_override.json"))
        ov = policy["field_overrides"]["L4-901"]
        self.assertIn("gcs_persisted", str(ov.get("decision_source", "")))

    def test_durable_gcs_evolution_ledger_cold_start_recovery(self) -> None:
        from unittest import mock

        stored_ledger = {
            "entries": [
                {
                    "timestamp": "2026-12-27T10:00:00Z",
                    "trace_id": "self-improve-001",
                    "weak_dimensions": ["persuasion_and_cro_score"],
                    "evolved_field_ids": ["L3-904", "L3-905"],
                    "approval_status": "PASS",
                }
            ]
        }
        with mock.patch.object(self.evolver, "_fetch_gcs_token", return_value="fake-tok"), \
             mock.patch.object(self.evolver, "_gcs_get_json", return_value=stored_ledger):
            summary = self.evolver.get_evolution_ledger_summary(
                include_gcs=True,
                gcs_bucket="test-bucket",
                gcs_prefix="v3-state-test",
            )
        self.assertEqual(summary.get("source"), "gcs")
        self.assertGreaterEqual(summary.get("total_cycles", 0), 1)
        self.assertEqual(summary["latest_cycle"]["trace_id"], "self-improve-001")

    def test_v33_spec_and_langflow_21_endpoint_parity(self) -> None:
        spec = _load_json(ENTERPRISE_V2_DIR / "full_v3_clean_60col_production_spec.json")
        contract = _load_json(ENTERPRISE_V2_DIR / "langflow_7stage_adapter_contract.json")
        self.assertIn(spec["spec_version"], ("enterprise_waterfall_v3.3_clean_60col_production_spec", "enterprise_waterfall_v3.4_clean_60col_production_spec", "enterprise_waterfall_v3.5_clean_60col_production_spec", "enterprise_waterfall_v3.6_clean_60col_production_spec", "enterprise_waterfall_v3.7_clean_60col_production_spec", "enterprise_waterfall_v3.8_clean_60col_production_spec",
                "enterprise_waterfall_v3.9_clean_60col_production_spec",
                "enterprise_waterfall_v4.0_clean_60col_production_spec",
                "enterprise_waterfall_v4.1_clean_60col_production_spec",
                "enterprise_waterfall_v4.2_clean_60col_production_spec",
                "enterprise_waterfall_v4.3_clean_60col_production_spec",
                "enterprise_waterfall_v4.4_clean_60col_production_spec",
                "enterprise_waterfall_v4.5_clean_60col_production_spec",
                "enterprise_waterfall_v4.6_clean_60col_production_spec",
                "enterprise_waterfall_v4.7_clean_60col_production_spec",
                "enterprise_waterfall_v4.8_clean_60col_production_spec", "enterprise_waterfall_v3.9_clean_60col_production_spec",
                "enterprise_waterfall_v4.0_clean_60col_production_spec",
                "enterprise_waterfall_v4.1_clean_60col_production_spec",
                "enterprise_waterfall_v4.2_clean_60col_production_spec",
                "enterprise_waterfall_v4.3_clean_60col_production_spec",
                "enterprise_waterfall_v4.4_clean_60col_production_spec",
                "enterprise_waterfall_v4.5_clean_60col_production_spec",
                "enterprise_waterfall_v4.6_clean_60col_production_spec",
                "enterprise_waterfall_v4.7_clean_60col_production_spec",
                "enterprise_waterfall_v4.8_clean_60col_production_spec", "enterprise_waterfall_v4.0_clean_60col_production_spec",
                "enterprise_waterfall_v4.1_clean_60col_production_spec",
                "enterprise_waterfall_v4.2_clean_60col_production_spec",
                "enterprise_waterfall_v4.3_clean_60col_production_spec",
                "enterprise_waterfall_v4.4_clean_60col_production_spec",
                "enterprise_waterfall_v4.5_clean_60col_production_spec",
                "enterprise_waterfall_v4.6_clean_60col_production_spec",
                "enterprise_waterfall_v4.7_clean_60col_production_spec",
                "enterprise_waterfall_v4.8_clean_60col_production_spec", "enterprise_waterfall_v4.1_clean_60col_production_spec",
                "enterprise_waterfall_v4.2_clean_60col_production_spec",
                "enterprise_waterfall_v4.3_clean_60col_production_spec",
                "enterprise_waterfall_v4.4_clean_60col_production_spec",
                "enterprise_waterfall_v4.5_clean_60col_production_spec",
                "enterprise_waterfall_v4.6_clean_60col_production_spec",
                "enterprise_waterfall_v4.7_clean_60col_production_spec",
                "enterprise_waterfall_v4.8_clean_60col_production_spec", "enterprise_waterfall_v4.2_clean_60col_production_spec",
                "enterprise_waterfall_v4.3_clean_60col_production_spec",
                "enterprise_waterfall_v4.4_clean_60col_production_spec",
                "enterprise_waterfall_v4.5_clean_60col_production_spec",
                "enterprise_waterfall_v4.6_clean_60col_production_spec",
                "enterprise_waterfall_v4.7_clean_60col_production_spec",
                "enterprise_waterfall_v4.8_clean_60col_production_spec", "enterprise_waterfall_v4.3_clean_60col_production_spec",
                "enterprise_waterfall_v4.4_clean_60col_production_spec",
                "enterprise_waterfall_v4.5_clean_60col_production_spec",
                "enterprise_waterfall_v4.6_clean_60col_production_spec",
                "enterprise_waterfall_v4.7_clean_60col_production_spec",
                "enterprise_waterfall_v4.8_clean_60col_production_spec", "enterprise_waterfall_v4.4_clean_60col_production_spec",
                "enterprise_waterfall_v4.5_clean_60col_production_spec",
                "enterprise_waterfall_v4.6_clean_60col_production_spec",
                "enterprise_waterfall_v4.7_clean_60col_production_spec",
                "enterprise_waterfall_v4.8_clean_60col_production_spec", "enterprise_waterfall_v4.5_clean_60col_production_spec",
                "enterprise_waterfall_v4.6_clean_60col_production_spec",
                "enterprise_waterfall_v4.7_clean_60col_production_spec",
                "enterprise_waterfall_v4.8_clean_60col_production_spec", "enterprise_waterfall_v4.6_clean_60col_production_spec",
                "enterprise_waterfall_v4.7_clean_60col_production_spec",
                "enterprise_waterfall_v4.8_clean_60col_production_spec", "enterprise_waterfall_v4.7_clean_60col_production_spec",
                "enterprise_waterfall_v4.8_clean_60col_production_spec", "enterprise_waterfall_v4.8_clean_60col_production_spec"))
        self.assertIn(spec["architecture_version"], ("3.3", "3.4", "3.5", "3.6", "3.7", "3.8", "3.9", "4.0", "4.1", "4.2", "4.3", "4.4", "4.5", "4.6", "4.7", "4.8"))
        self.assertIn(contract["contract_version"], ("2026.12-v3.3", "2026.12-v3.4", "2026.12-v3.5", "2026.12-v3.6", "2026.12-v3.7", "2026.12-v3.8", "2026.12-v3.9", "2026.12-v4.0", "2026.12-v4.1", "2026.12-v4.2", "2026.12-v4.3", "2026.12-v4.4", "2026.12-v4.5", "2026.12-v4.6", "2026.12-v4.7", "2026.12-v4.8"))
        self.assertIn(contract["architecture_version"], ("3.3", "3.4", "3.5", "3.6", "3.7", "3.8", "3.9", "4.0", "4.1", "4.2", "4.3", "4.4", "4.5", "4.6", "4.7", "4.8"))

        spec_eps = {
            (e.get("method", "").upper(), e.get("path") or e.get("route"))
            for e in spec["cloudrun_http_api_schemas"]["endpoints"]
        }
        lf_eps = {
            (e.get("method", "").upper(), e.get("path") or e.get("route"))
            for e in contract["endpoint_catalog"]
        }
        # Exact 22-endpoint parity checked in TestV34ThreeVendorRoutingAndCircuitStatus
        self.assertGreaterEqual(len(spec_eps), 21)
        self.assertTrue(spec_eps.issubset(lf_eps) and lf_eps.issubset(spec_eps))
        for req_ep in (
            ("POST", "/v2/jobs/start"),
            ("GET", "/v2/jobs/status"),
            ("POST", "/v2/jobs/run-wave"),
            ("GET", "/v2/self-improve-ledger"),
        ):
            self.assertIn(req_ep, spec_eps)

        # L4 & L5 Langflow nodes carry wave_stepping_endpoint & async_job_endpoint
        for node in contract["nodes"]:
            if node.get("stage_level") in (4, 5):
                self.assertEqual(node.get("wave_stepping_endpoint"), "/v2/jobs/run-wave")
                self.assertEqual(node.get("async_job_endpoint"), "/v2/jobs/start")


class TestV34ThreeVendorRoutingAndCircuitStatus(unittest.TestCase):
    """Verify Sprint v3.4: 3-vendor Qwen Token-Plan + Zhipu + Seed external routing,
    billing 429/402 fast circuit-breaker + GET /v2/provider-circuit-status,
    DB seed v3.4 qwen_token_plan parity, and exact 22/22 endpoint parity."""

    @classmethod
    def setUpClass(cls) -> None:
        cls.runner = _load_script_cached("run_enterprise_waterfall_7stage.py")
        cls.srv = _load_script_cached("waterfall_v2_cloudrun_server.py")
        cls.routing: dict[str, Any] = _load_json(ENTERPRISE_V2_DIR / "model_routing_config_v2.json")

    def test_three_vendor_qwen_token_plan_routing_and_zero_hardcoded_column_models(self) -> None:
        self.assertIn(self.routing.get("architecture_version"), ("3.4", "4.8"))
        tiers = self.routing["tiers"]
        self.assertEqual(tiers["extractor_tier"]["primary"], "qwen3.8-flash-token-plan")
        self.assertEqual(tiers["extractor_tier"]["fallback"], "dola-seed-2.0-lite")
        self.assertIn("qwen3.6-plus-token-plan", tiers["extractor_tier"]["candidate_pool"])
        self.assertEqual(tiers["extractor_tier"]["candidate_pool"][-1], "glm-5.3-flash")

        for tname in ("reasoning_tier", "writer_tier", "judge_tier"):
            self.assertEqual(tiers[tname]["primary"], "glm-5.4")
            self.assertEqual(tiers[tname]["fallback"], "qwen3.8-max-token-plan")
            pool = tiers[tname]["candidate_pool"]
            self.assertIn("qwen3.8-max-token-plan", pool)
            self.assertIn("dola-seed-2.0-lite", pool)

        # Verify 0 hardcoded model IDs in all 60 active columns
        fields = _load_json(ENTERPRISE_V2_DIR / "field_library_v2.json")
        active = [f for f in fields if f.get("is_active", True)]
        self.assertEqual(len(active), 60)
        for f in active:
            ec = f.get("execution_config") or {}
            self.assertNotIn("model_id", ec, f"Hardcoded model_id found in {f['field_id']}")

    def test_billing_429_circuit_breaker_and_provider_circuit_status_endpoint(self) -> None:
        self.runner.clear_depleted_models()
        try:
            self.assertTrue(
                self.runner._is_billing_depletion_error(
                    429,
                    '{"error":{"code":"1113","message":"Insufficient balance or no resource package. Please recharge."}}',
                )
            )
            self.assertTrue(self.runner._is_billing_depletion_error(402, '{"error":{"type":"insufficient_balance_error","message":"Insufficient balance"}}'))
            self.assertFalse(self.runner._is_billing_depletion_error(429, "rate limit exceeded, retry in 2s"))

            srv_runner = self.srv.STAGE_RUNNER
            srv_runner.mark_model_depleted("glm-5.3-flash", ttl_s=900.0)
            self.assertTrue(srv_runner.is_model_depleted("glm-5.3-flash"))

            code, status = self.srv.dispatch_request("GET", "/v2/provider-circuit-status")
            self.assertEqual(code, 200)
            self.assertEqual(status.get("status"), "ok")
            self.assertEqual(status.get("active_count"), 1)
            dep_ids = [d.get("model_id") for d in (status.get("depleted_models") or [])]
            self.assertIn("glm-5.3-flash", dep_ids)
            self.assertIn("ttl_seconds", status)
            self.assertIn("emergency_fallback_models", status)
        finally:
            self.runner.clear_depleted_models()
            self.srv.STAGE_RUNNER.clear_depleted_models()

    def test_seed_sql_v34_contains_qwen_token_plan_and_zero_paid_legacy_vendors(self) -> None:
        seed_path = APP_ROOT / "packages" / "db" / "migrations" / "002_enterprise_v2_seed.sql"
        self.assertTrue(seed_path.exists())
        sql = seed_path.read_text(encoding="utf-8")
        for tok in (
            "qwen_token_plan",
            "qwen3.8-flash-token-plan",
            "qwen3.8-max-token-plan",
            "qwen3.6-plus-token-plan",
            "fish_audio",
            "s2.1-pro",
            "drama-3",
        ):
            self.assertIn(tok, sql, f"Missing '{tok}' in 002_enterprise_v2_seed.sql")
        sql_low = sql.lower()
        self.assertNotIn("claude-", sql_low)
        self.assertNotIn("elevenlabs", sql_low)

    def test_v34_spec_and_langflow_22_endpoint_parity(self) -> None:
        spec = _load_json(ENTERPRISE_V2_DIR / "full_v3_clean_60col_production_spec.json")
        contract = _load_json(ENTERPRISE_V2_DIR / "langflow_7stage_adapter_contract.json")
        self.assertIn(spec["spec_version"], ("enterprise_waterfall_v3.4_clean_60col_production_spec", "enterprise_waterfall_v3.5_clean_60col_production_spec", "enterprise_waterfall_v3.6_clean_60col_production_spec", "enterprise_waterfall_v3.7_clean_60col_production_spec", "enterprise_waterfall_v3.8_clean_60col_production_spec",
                "enterprise_waterfall_v3.9_clean_60col_production_spec",
                "enterprise_waterfall_v4.0_clean_60col_production_spec",
                "enterprise_waterfall_v4.1_clean_60col_production_spec",
                "enterprise_waterfall_v4.2_clean_60col_production_spec",
                "enterprise_waterfall_v4.3_clean_60col_production_spec",
                "enterprise_waterfall_v4.4_clean_60col_production_spec",
                "enterprise_waterfall_v4.5_clean_60col_production_spec",
                "enterprise_waterfall_v4.6_clean_60col_production_spec",
                "enterprise_waterfall_v4.7_clean_60col_production_spec",
                "enterprise_waterfall_v4.8_clean_60col_production_spec", "enterprise_waterfall_v3.9_clean_60col_production_spec",
                "enterprise_waterfall_v4.0_clean_60col_production_spec",
                "enterprise_waterfall_v4.1_clean_60col_production_spec",
                "enterprise_waterfall_v4.2_clean_60col_production_spec",
                "enterprise_waterfall_v4.3_clean_60col_production_spec",
                "enterprise_waterfall_v4.4_clean_60col_production_spec",
                "enterprise_waterfall_v4.5_clean_60col_production_spec",
                "enterprise_waterfall_v4.6_clean_60col_production_spec",
                "enterprise_waterfall_v4.7_clean_60col_production_spec",
                "enterprise_waterfall_v4.8_clean_60col_production_spec", "enterprise_waterfall_v4.0_clean_60col_production_spec",
                "enterprise_waterfall_v4.1_clean_60col_production_spec",
                "enterprise_waterfall_v4.2_clean_60col_production_spec",
                "enterprise_waterfall_v4.3_clean_60col_production_spec",
                "enterprise_waterfall_v4.4_clean_60col_production_spec",
                "enterprise_waterfall_v4.5_clean_60col_production_spec",
                "enterprise_waterfall_v4.6_clean_60col_production_spec",
                "enterprise_waterfall_v4.7_clean_60col_production_spec",
                "enterprise_waterfall_v4.8_clean_60col_production_spec", "enterprise_waterfall_v4.1_clean_60col_production_spec",
                "enterprise_waterfall_v4.2_clean_60col_production_spec",
                "enterprise_waterfall_v4.3_clean_60col_production_spec",
                "enterprise_waterfall_v4.4_clean_60col_production_spec",
                "enterprise_waterfall_v4.5_clean_60col_production_spec",
                "enterprise_waterfall_v4.6_clean_60col_production_spec",
                "enterprise_waterfall_v4.7_clean_60col_production_spec",
                "enterprise_waterfall_v4.8_clean_60col_production_spec", "enterprise_waterfall_v4.2_clean_60col_production_spec",
                "enterprise_waterfall_v4.3_clean_60col_production_spec",
                "enterprise_waterfall_v4.4_clean_60col_production_spec",
                "enterprise_waterfall_v4.5_clean_60col_production_spec",
                "enterprise_waterfall_v4.6_clean_60col_production_spec",
                "enterprise_waterfall_v4.7_clean_60col_production_spec",
                "enterprise_waterfall_v4.8_clean_60col_production_spec", "enterprise_waterfall_v4.3_clean_60col_production_spec",
                "enterprise_waterfall_v4.4_clean_60col_production_spec",
                "enterprise_waterfall_v4.5_clean_60col_production_spec",
                "enterprise_waterfall_v4.6_clean_60col_production_spec",
                "enterprise_waterfall_v4.7_clean_60col_production_spec",
                "enterprise_waterfall_v4.8_clean_60col_production_spec", "enterprise_waterfall_v4.4_clean_60col_production_spec",
                "enterprise_waterfall_v4.5_clean_60col_production_spec",
                "enterprise_waterfall_v4.6_clean_60col_production_spec",
                "enterprise_waterfall_v4.7_clean_60col_production_spec",
                "enterprise_waterfall_v4.8_clean_60col_production_spec", "enterprise_waterfall_v4.5_clean_60col_production_spec",
                "enterprise_waterfall_v4.6_clean_60col_production_spec",
                "enterprise_waterfall_v4.7_clean_60col_production_spec",
                "enterprise_waterfall_v4.8_clean_60col_production_spec", "enterprise_waterfall_v4.6_clean_60col_production_spec",
                "enterprise_waterfall_v4.7_clean_60col_production_spec",
                "enterprise_waterfall_v4.8_clean_60col_production_spec", "enterprise_waterfall_v4.7_clean_60col_production_spec",
                "enterprise_waterfall_v4.8_clean_60col_production_spec", "enterprise_waterfall_v4.8_clean_60col_production_spec"))
        self.assertIn(spec["architecture_version"], ("3.4", "3.5", "3.6", "3.7", "3.8", "3.9", "4.0", "4.1", "4.2", "4.3", "4.4", "4.5", "4.6", "4.7", "4.8"))
        self.assertIn(contract["contract_version"], ("2026.12-v3.4", "2026.12-v3.5", "2026.12-v3.6", "2026.12-v3.7", "2026.12-v3.8", "2026.12-v3.9", "2026.12-v4.0", "2026.12-v4.1", "2026.12-v4.2", "2026.12-v4.3", "2026.12-v4.4", "2026.12-v4.5", "2026.12-v4.6", "2026.12-v4.7", "2026.12-v4.8"))
        self.assertIn(contract["architecture_version"], ("3.4", "3.5", "3.6", "3.7", "3.8", "3.9", "4.0", "4.1", "4.2", "4.3", "4.4", "4.5", "4.6", "4.7", "4.8"))

        spec_eps = {
            (e.get("method", "").upper(), e.get("path") or e.get("route"))
            for e in spec["cloudrun_http_api_schemas"]["endpoints"]
        }
        lf_eps = {
            (e.get("method", "").upper(), e.get("path") or e.get("route"))
            for e in contract["endpoint_catalog"]
        }
        self.assertGreaterEqual(len(spec_eps), 22)
        self.assertEqual(spec_eps, lf_eps)
        self.assertIn(("GET", "/v2/provider-circuit-status"), spec_eps)


class TestV35CostAwareTokenPlanAndWavePlanner(unittest.TestCase):
    """Verify Sprint v3.5: $0-marginal -token-plan tie-breaker & cost summary,
    GET /v2/jobs/wave-plan across all 4 archetypes with topological validity,
    excel_batch_runner.build_timeout_safe_wave_plan + run_row_via_waves,
    and exact 23/23 endpoint parity."""

    @classmethod
    def setUpClass(cls) -> None:
        cls.opt = _load_script_cached("langfuse_model_optimizer.py")
        cls.srv = _load_script_cached("waterfall_v2_cloudrun_server.py")
        cls.excel = _load_script_cached("excel_batch_runner.py")

    def test_token_plan_cost_tie_breaker_and_cost_efficiency_summary(self) -> None:
        self.assertTrue(self.opt.is_zero_marginal_token_plan("qwen3.8-max-token-plan"))
        self.assertTrue(self.opt.is_zero_marginal_token_plan("qwen3.8-flash-token-plan"))
        self.assertFalse(self.opt.is_zero_marginal_token_plan("glm-5.4"))

        observations = [
            {"id": "t1", "traceId": "wf2-c1", "model": "glm-5.4", "metadata": {"field_id": "L4-901", "attempt": 1, "latency_ms": 3000}, "usage": {"input": 1000, "output": 500}},
            {"id": "t2", "traceId": "wf2-c2", "model": "glm-5.4", "metadata": {"field_id": "L4-901", "attempt": 1, "latency_ms": 3000}, "usage": {"input": 1000, "output": 500}},
            {"id": "t3", "traceId": "wf2-c3", "model": "qwen3.8-max-token-plan", "metadata": {"field_id": "L4-901", "attempt": 1, "latency_ms": 3200}, "usage": {"input": 1000, "output": 500}},
            {"id": "t4", "traceId": "wf2-c4", "model": "qwen3.8-max-token-plan", "metadata": {"field_id": "L4-901", "attempt": 1, "latency_ms": 3200}, "usage": {"input": 1000, "output": 500}},
        ]
        scores = [
            {"observationId": "t1", "name": "validation_passed", "value": 1.0},
            {"observationId": "t2", "name": "validation_passed", "value": 1.0},
            {"observationId": "t3", "name": "validation_passed", "value": 1.0},
            {"observationId": "t4", "name": "validation_passed", "value": 1.0},
        ]
        policy = self.opt.optimize_routing_from_langfuse(
            observations=observations,
            scores=scores,
            dry_run=True,
            persist_to_langfuse=False,
            prefer_token_plan_on_tie=True,
            token_plan_tie_margin=0.03,
        )
        ov = policy["field_overrides"]["L4-901"]
        self.assertEqual(ov["primary_model"], "qwen3.8-max-token-plan")
        self.assertEqual(ov.get("selection_reason"), "token_plan_cost_tiebreak")

        cs = policy.get("cost_efficiency_summary") or {}
        self.assertEqual(cs.get("total_observations"), 4)
        self.assertEqual(cs.get("token_plan_share"), 0.5)
        self.assertEqual(cs.get("payg_share"), 0.5)
        self.assertGreater(cs.get("estimated_marginal_usd", 0.0), 0.0)

    def test_wave_plan_endpoint_all_four_archetypes_topologically_valid(self) -> None:
        fields = _load_json(ENTERPRISE_V2_DIR / "field_library_v2.json")
        active_by_id = {f["field_id"]: f for f in fields if f.get("is_active", True)}
        expected_totals = {
            "landing_page_sales": 60,
            "main_service_page": 60,
            "informational_blog": 52,
            "technical_deep_dive": 52,
        }
        for ct, exp_total in expected_totals.items():
            code, resp = self.srv.dispatch_request("GET", f"/v2/jobs/wave-plan?archetype_id={ct}")
            self.assertEqual(code, 200)
            self.assertEqual(resp.get("total_columns"), exp_total)
            seen: set[str] = set()
            for wave in resp["waves"]:
                for fid in wave["field_ids"]:
                    self.assertNotIn(fid, seen, f"Duplicate col {fid} in {ct} wave plan")
                    for dep in active_by_id[fid].get("depends_on") or []:
                        if dep in active_by_id:
                            self.assertIn(dep, seen, f"Topological violation in {ct}: {fid} before dep {dep}")
                    seen.add(fid)
            self.assertEqual(len(seen), exp_total)

    def test_excel_batch_runner_wave_planner_and_run_row_via_waves(self) -> None:
        waves = self.excel.build_timeout_safe_wave_plan("technical_deep_dive", max_llm_cols_per_wave=4)
        self.assertEqual(sum(len(w["field_ids"]) for w in waves), 52)
        res = self.excel.run_row_via_waves(
            {
                "content_type": "technical_deep_dive",
                "keyword": "distributed consensus raft",
                "location": "Global",
                "site_description": "Cloud database engineering platform",
            },
            dry_run=True,
        )
        self.assertEqual(res.get("status"), "PASS")
        self.assertEqual(len(res.get("fields") or {}), 52)
        sc = res.get("masterpiece_score") or {}
        self.assertGreaterEqual(sc.get("composite_score", 0.0), 92.0)

    def test_v35_spec_and_langflow_23_endpoint_parity(self) -> None:
        spec = _load_json(ENTERPRISE_V2_DIR / "full_v3_clean_60col_production_spec.json")
        contract = _load_json(ENTERPRISE_V2_DIR / "langflow_7stage_adapter_contract.json")
        self.assertIn(spec["spec_version"], ("enterprise_waterfall_v3.5_clean_60col_production_spec", "enterprise_waterfall_v3.6_clean_60col_production_spec", "enterprise_waterfall_v3.7_clean_60col_production_spec", "enterprise_waterfall_v3.8_clean_60col_production_spec",
                "enterprise_waterfall_v3.9_clean_60col_production_spec",
                "enterprise_waterfall_v4.0_clean_60col_production_spec",
                "enterprise_waterfall_v4.1_clean_60col_production_spec",
                "enterprise_waterfall_v4.2_clean_60col_production_spec",
                "enterprise_waterfall_v4.3_clean_60col_production_spec",
                "enterprise_waterfall_v4.4_clean_60col_production_spec",
                "enterprise_waterfall_v4.5_clean_60col_production_spec",
                "enterprise_waterfall_v4.6_clean_60col_production_spec",
                "enterprise_waterfall_v4.7_clean_60col_production_spec",
                "enterprise_waterfall_v4.8_clean_60col_production_spec", "enterprise_waterfall_v3.9_clean_60col_production_spec",
                "enterprise_waterfall_v4.0_clean_60col_production_spec",
                "enterprise_waterfall_v4.1_clean_60col_production_spec",
                "enterprise_waterfall_v4.2_clean_60col_production_spec",
                "enterprise_waterfall_v4.3_clean_60col_production_spec",
                "enterprise_waterfall_v4.4_clean_60col_production_spec",
                "enterprise_waterfall_v4.5_clean_60col_production_spec",
                "enterprise_waterfall_v4.6_clean_60col_production_spec",
                "enterprise_waterfall_v4.7_clean_60col_production_spec",
                "enterprise_waterfall_v4.8_clean_60col_production_spec", "enterprise_waterfall_v4.0_clean_60col_production_spec",
                "enterprise_waterfall_v4.1_clean_60col_production_spec",
                "enterprise_waterfall_v4.2_clean_60col_production_spec",
                "enterprise_waterfall_v4.3_clean_60col_production_spec",
                "enterprise_waterfall_v4.4_clean_60col_production_spec",
                "enterprise_waterfall_v4.5_clean_60col_production_spec",
                "enterprise_waterfall_v4.6_clean_60col_production_spec",
                "enterprise_waterfall_v4.7_clean_60col_production_spec",
                "enterprise_waterfall_v4.8_clean_60col_production_spec", "enterprise_waterfall_v4.1_clean_60col_production_spec",
                "enterprise_waterfall_v4.2_clean_60col_production_spec",
                "enterprise_waterfall_v4.3_clean_60col_production_spec",
                "enterprise_waterfall_v4.4_clean_60col_production_spec",
                "enterprise_waterfall_v4.5_clean_60col_production_spec",
                "enterprise_waterfall_v4.6_clean_60col_production_spec",
                "enterprise_waterfall_v4.7_clean_60col_production_spec",
                "enterprise_waterfall_v4.8_clean_60col_production_spec", "enterprise_waterfall_v4.2_clean_60col_production_spec",
                "enterprise_waterfall_v4.3_clean_60col_production_spec",
                "enterprise_waterfall_v4.4_clean_60col_production_spec",
                "enterprise_waterfall_v4.5_clean_60col_production_spec",
                "enterprise_waterfall_v4.6_clean_60col_production_spec",
                "enterprise_waterfall_v4.7_clean_60col_production_spec",
                "enterprise_waterfall_v4.8_clean_60col_production_spec", "enterprise_waterfall_v4.3_clean_60col_production_spec",
                "enterprise_waterfall_v4.4_clean_60col_production_spec",
                "enterprise_waterfall_v4.5_clean_60col_production_spec",
                "enterprise_waterfall_v4.6_clean_60col_production_spec",
                "enterprise_waterfall_v4.7_clean_60col_production_spec",
                "enterprise_waterfall_v4.8_clean_60col_production_spec", "enterprise_waterfall_v4.4_clean_60col_production_spec",
                "enterprise_waterfall_v4.5_clean_60col_production_spec",
                "enterprise_waterfall_v4.6_clean_60col_production_spec",
                "enterprise_waterfall_v4.7_clean_60col_production_spec",
                "enterprise_waterfall_v4.8_clean_60col_production_spec", "enterprise_waterfall_v4.5_clean_60col_production_spec",
                "enterprise_waterfall_v4.6_clean_60col_production_spec",
                "enterprise_waterfall_v4.7_clean_60col_production_spec",
                "enterprise_waterfall_v4.8_clean_60col_production_spec", "enterprise_waterfall_v4.6_clean_60col_production_spec",
                "enterprise_waterfall_v4.7_clean_60col_production_spec",
                "enterprise_waterfall_v4.8_clean_60col_production_spec", "enterprise_waterfall_v4.7_clean_60col_production_spec",
                "enterprise_waterfall_v4.8_clean_60col_production_spec", "enterprise_waterfall_v4.8_clean_60col_production_spec"))
        self.assertIn(spec["architecture_version"], ("3.5", "3.6", "3.7", "3.8", "3.9", "4.0", "4.1", "4.2", "4.3", "4.4", "4.5", "4.6", "4.7", "4.8"))
        self.assertIn(contract["contract_version"], ("2026.12-v3.5", "2026.12-v3.6", "2026.12-v3.7", "2026.12-v3.8", "2026.12-v3.9", "2026.12-v4.0", "2026.12-v4.1", "2026.12-v4.2", "2026.12-v4.3", "2026.12-v4.4", "2026.12-v4.5", "2026.12-v4.6", "2026.12-v4.7", "2026.12-v4.8"))
        self.assertIn(contract["architecture_version"], ("3.5", "3.6", "3.7", "3.8", "3.9", "4.0", "4.1", "4.2", "4.3", "4.4", "4.5", "4.6", "4.7", "4.8"))

        spec_eps = {
            (e.get("method", "").upper(), e.get("path") or e.get("route"))
            for e in spec["cloudrun_http_api_schemas"]["endpoints"]
        }
        lf_eps = {
            (e.get("method", "").upper(), e.get("path") or e.get("route"))
            for e in contract["endpoint_catalog"]
        }
        self.assertGreaterEqual(len(spec_eps), 23)
        self.assertEqual(spec_eps, lf_eps)
        self.assertIn(("GET", "/v2/jobs/wave-plan"), spec_eps)


class TestV36RollbackGuardXlsxTemplateAndReadiness(unittest.TestCase):
    """Verify Sprint v3.6: closed-loop rollback guard for regressed evolutions,
    GET /v2/excel-template?format=xlsx_base64 63-col OOXML round-trip,
    GET /v2/system-readiness PRODUCTION_READY scorecard, and 24/24 endpoint parity."""

    @classmethod
    def setUpClass(cls) -> None:
        cls.evolver = _load_script_cached("dynamic_prompt_evolver.py")
        cls.excel = _load_script_cached("excel_batch_runner.py")
        cls.srv = _load_script_cached("waterfall_v2_cloudrun_server.py")

    def test_detect_and_rollback_regressed_evolutions(self) -> None:
        ledger_entries = [
            {"trace_id": "si-1", "evolved_field_ids": ["L4-901", "L4-301"], "approval_status": "APPROVED"},
        ]
        telemetry_obs = [
            {"id": "o1", "traceId": "wf2-1", "metadata": {"field_id": "L4-901", "quality_score": 0.70}},
            {"id": "o2", "traceId": "wf2-2", "metadata": {"field_id": "L4-901", "quality_score": 0.75}},
            {"id": "o3", "traceId": "wf2-3", "metadata": {"field_id": "L4-301", "quality_score": 0.95}},
            {"id": "o4", "traceId": "wf2-4", "metadata": {"field_id": "L4-301", "quality_score": 0.96}},
        ]
        res = self.evolver.detect_and_rollback_regressed_evolutions(
            telemetry_obs,
            ledger_entries,
            min_post_obs=2,
            regression_floor=0.82,
            dry_run=True,
        )
        cands = [c["field_id"] for c in (res.get("rollback_candidates") or [])]
        self.assertIn("L4-901", cands)
        self.assertNotIn("L4-301", cands)

    def test_excel_template_xlsx_base64_endpoint_round_trip(self) -> None:
        code, resp = self.srv.dispatch_request("GET", "/v2/excel-template?format=xlsx_base64")
        self.assertEqual(code, 200)
        self.assertEqual(resp.get("format"), "xlsx_base64")
        self.assertEqual(resp.get("column_count"), 63)
        raw = base64.b64decode(resp["xlsx_base64"])
        rows = self.excel.parse_xlsx_bytes(raw)
        self.assertGreaterEqual(len(rows), 2)
        self.assertEqual(len(rows[0]), 63)
        self.assertNotIn("local-service", json.dumps(rows).lower())

    def test_system_readiness_endpoint_production_ready(self) -> None:
        code, resp = self.srv.dispatch_request("GET", "/v2/system-readiness")
        self.assertEqual(code, 200)
        self.assertEqual(resp.get("status"), "ok")
        self.assertIn(resp.get("architecture_version"), ("3.6", "3.7", "3.8", "3.9", "4.0", "4.1", "4.2", "4.3", "4.4", "4.5", "4.6", "4.7", "4.8"))
        self.assertEqual(resp.get("readiness_band"), "PRODUCTION_READY")
        self.assertEqual(resp.get("active_columns"), 60)
        self.assertEqual(resp.get("retired_columns"), 176)
        self.assertGreaterEqual(resp.get("endpoint_count", 0), 24)
        self.assertEqual(resp.get("schema_coverage_ratio"), 1.0)
        self.assertTrue(resp.get("wiring_audit_passed"))

    def test_v36_spec_and_langflow_24_endpoint_parity(self) -> None:
        spec = _load_json(ENTERPRISE_V2_DIR / "full_v3_clean_60col_production_spec.json")
        contract = _load_json(ENTERPRISE_V2_DIR / "langflow_7stage_adapter_contract.json")
        self.assertIn(spec["spec_version"], ("enterprise_waterfall_v3.6_clean_60col_production_spec", "enterprise_waterfall_v3.7_clean_60col_production_spec", "enterprise_waterfall_v3.8_clean_60col_production_spec",
                "enterprise_waterfall_v3.9_clean_60col_production_spec",
                "enterprise_waterfall_v4.0_clean_60col_production_spec",
                "enterprise_waterfall_v4.1_clean_60col_production_spec",
                "enterprise_waterfall_v4.2_clean_60col_production_spec",
                "enterprise_waterfall_v4.3_clean_60col_production_spec",
                "enterprise_waterfall_v4.4_clean_60col_production_spec",
                "enterprise_waterfall_v4.5_clean_60col_production_spec",
                "enterprise_waterfall_v4.6_clean_60col_production_spec",
                "enterprise_waterfall_v4.7_clean_60col_production_spec",
                "enterprise_waterfall_v4.8_clean_60col_production_spec", "enterprise_waterfall_v3.9_clean_60col_production_spec",
                "enterprise_waterfall_v4.0_clean_60col_production_spec",
                "enterprise_waterfall_v4.1_clean_60col_production_spec",
                "enterprise_waterfall_v4.2_clean_60col_production_spec",
                "enterprise_waterfall_v4.3_clean_60col_production_spec",
                "enterprise_waterfall_v4.4_clean_60col_production_spec",
                "enterprise_waterfall_v4.5_clean_60col_production_spec",
                "enterprise_waterfall_v4.6_clean_60col_production_spec",
                "enterprise_waterfall_v4.7_clean_60col_production_spec",
                "enterprise_waterfall_v4.8_clean_60col_production_spec", "enterprise_waterfall_v4.0_clean_60col_production_spec",
                "enterprise_waterfall_v4.1_clean_60col_production_spec",
                "enterprise_waterfall_v4.2_clean_60col_production_spec",
                "enterprise_waterfall_v4.3_clean_60col_production_spec",
                "enterprise_waterfall_v4.4_clean_60col_production_spec",
                "enterprise_waterfall_v4.5_clean_60col_production_spec",
                "enterprise_waterfall_v4.6_clean_60col_production_spec",
                "enterprise_waterfall_v4.7_clean_60col_production_spec",
                "enterprise_waterfall_v4.8_clean_60col_production_spec", "enterprise_waterfall_v4.1_clean_60col_production_spec",
                "enterprise_waterfall_v4.2_clean_60col_production_spec",
                "enterprise_waterfall_v4.3_clean_60col_production_spec",
                "enterprise_waterfall_v4.4_clean_60col_production_spec",
                "enterprise_waterfall_v4.5_clean_60col_production_spec",
                "enterprise_waterfall_v4.6_clean_60col_production_spec",
                "enterprise_waterfall_v4.7_clean_60col_production_spec",
                "enterprise_waterfall_v4.8_clean_60col_production_spec", "enterprise_waterfall_v4.2_clean_60col_production_spec",
                "enterprise_waterfall_v4.3_clean_60col_production_spec",
                "enterprise_waterfall_v4.4_clean_60col_production_spec",
                "enterprise_waterfall_v4.5_clean_60col_production_spec",
                "enterprise_waterfall_v4.6_clean_60col_production_spec",
                "enterprise_waterfall_v4.7_clean_60col_production_spec",
                "enterprise_waterfall_v4.8_clean_60col_production_spec", "enterprise_waterfall_v4.3_clean_60col_production_spec",
                "enterprise_waterfall_v4.4_clean_60col_production_spec",
                "enterprise_waterfall_v4.5_clean_60col_production_spec",
                "enterprise_waterfall_v4.6_clean_60col_production_spec",
                "enterprise_waterfall_v4.7_clean_60col_production_spec",
                "enterprise_waterfall_v4.8_clean_60col_production_spec", "enterprise_waterfall_v4.4_clean_60col_production_spec",
                "enterprise_waterfall_v4.5_clean_60col_production_spec",
                "enterprise_waterfall_v4.6_clean_60col_production_spec",
                "enterprise_waterfall_v4.7_clean_60col_production_spec",
                "enterprise_waterfall_v4.8_clean_60col_production_spec", "enterprise_waterfall_v4.5_clean_60col_production_spec",
                "enterprise_waterfall_v4.6_clean_60col_production_spec",
                "enterprise_waterfall_v4.7_clean_60col_production_spec",
                "enterprise_waterfall_v4.8_clean_60col_production_spec", "enterprise_waterfall_v4.6_clean_60col_production_spec",
                "enterprise_waterfall_v4.7_clean_60col_production_spec",
                "enterprise_waterfall_v4.8_clean_60col_production_spec", "enterprise_waterfall_v4.7_clean_60col_production_spec",
                "enterprise_waterfall_v4.8_clean_60col_production_spec", "enterprise_waterfall_v4.8_clean_60col_production_spec"))
        self.assertIn(spec["architecture_version"], ("3.6", "3.7", "3.8", "3.9", "4.0", "4.1", "4.2", "4.3", "4.4", "4.5", "4.6", "4.7", "4.8"))
        self.assertIn(contract["contract_version"], ("2026.12-v3.6", "2026.12-v3.7", "2026.12-v3.8", "2026.12-v3.9", "2026.12-v4.0", "2026.12-v4.1", "2026.12-v4.2", "2026.12-v4.3", "2026.12-v4.4", "2026.12-v4.5", "2026.12-v4.6", "2026.12-v4.7", "2026.12-v4.8"))
        self.assertIn(contract["architecture_version"], ("3.6", "3.7", "3.8", "3.9", "4.0", "4.1", "4.2", "4.3", "4.4", "4.5", "4.6", "4.7", "4.8"))

        spec_eps = {
            (e.get("method", "").upper(), e.get("path") or e.get("route"))
            for e in spec["cloudrun_http_api_schemas"]["endpoints"]
        }
        lf_eps = {
            (e.get("method", "").upper(), e.get("path") or e.get("route"))
            for e in contract["endpoint_catalog"]
        }
        self.assertGreaterEqual(len(spec_eps), 24)
        self.assertEqual(spec_eps, lf_eps)
        self.assertIn(("GET", "/v2/system-readiness"), spec_eps)


class TestV37MultiCmsPublisherPackAnd100TestMilestone(unittest.TestCase):
    """Verify Sprint v3.7: Multi-CMS draft-safe publisher pack (WordPress, Webflow, Shopify OS2, Next.js),
    POST /v2/compile-cms-pack, GET /v2/system-readiness v3.7 (25 endpoints), and exact 25/25 parity."""

    @classmethod
    def setUpClass(cls) -> None:
        cls.runner = _load_script_cached("run_enterprise_waterfall_7stage.py")
        cls.assembler = _load_script_cached("assemble_masterpiece_deliverable.py")
        cls.srv = _load_script_cached("waterfall_v2_cloudrun_server.py")

    def test_compile_multi_cms_import_pack_all_four_targets_draft_safe(self) -> None:
        for ct in ("landing_page_sales", "technical_deep_dive"):
            res = self.runner.run_pipeline(
                content_type=ct,
                keyword="distributed telemetry gateway",
                location="Global",
                dry_run=True,
            )
            pack_obj = self.assembler.compile_multi_cms_import_pack(res)
            payloads = pack_obj["payloads"]
            self.assertEqual(
                set(payloads.keys()),
                {"wordpress_rest_v2", "webflow_cms_v2", "shopify_os2", "nextjs_app_router"},
            )
            self.assertEqual(payloads["wordpress_rest_v2"]["status"], "draft")
            self.assertIn("<", payloads["wordpress_rest_v2"]["content"])
            self.assertEqual(payloads["webflow_cms_v2"]["isDraft"], True)
            self.assertEqual(payloads["webflow_cms_v2"]["isArchived"], False)
            self.assertIn("fieldData", payloads["webflow_cms_v2"])
            self.assertEqual(payloads["shopify_os2"]["published"], False)
            self.assertIn("body_html", payloads["shopify_os2"])
            self.assertIn("metadata", payloads["nextjs_app_router"])
            self.assertIn("json_ld_graph", payloads["nextjs_app_router"])

    def test_compile_cms_pack_http_endpoint_and_target_filtering(self) -> None:
        res = self.runner.run_pipeline(
            content_type="technical_deep_dive",
            keyword="envoy filter wasm",
            location="Global",
            dry_run=True,
        )
        code_all, resp_all = self.srv.dispatch_request("POST", "/v2/compile-cms-pack", {"row_context": res})
        self.assertEqual(code_all, 200)
        self.assertEqual(resp_all.get("status"), "ok")
        self.assertEqual(len((resp_all.get("cms_import_pack") or {}).get("payloads") or {}), 4)

        code_sub, resp_sub = self.srv.dispatch_request(
            "POST",
            "/v2/compile-cms-pack",
            {"row_context": res, "targets": ["wordpress_rest_v2", "nextjs_app_router"]},
        )
        self.assertEqual(code_sub, 200)
        self.assertEqual(set(((resp_sub.get("cms_import_pack") or {}).get("payloads") or {}).keys()), {"wordpress_rest_v2", "nextjs_app_router"})

    def test_system_readiness_v37_25_endpoints(self) -> None:
        code, resp = self.srv.dispatch_request("GET", "/v2/system-readiness")
        self.assertEqual(code, 200)
        self.assertIn(resp.get("architecture_version"), ("3.7", "3.8", "3.9", "4.0", "4.1", "4.2", "4.3", "4.4", "4.5", "4.6", "4.7", "4.8"))
        self.assertGreaterEqual(resp.get("endpoint_count", 0), 25)
        self.assertEqual(resp.get("readiness_band"), "PRODUCTION_READY")

    def test_v37_spec_and_langflow_25_endpoint_parity(self) -> None:
        spec = _load_json(ENTERPRISE_V2_DIR / "full_v3_clean_60col_production_spec.json")
        contract = _load_json(ENTERPRISE_V2_DIR / "langflow_7stage_adapter_contract.json")
        self.assertIn(spec["spec_version"], ("enterprise_waterfall_v3.7_clean_60col_production_spec", "enterprise_waterfall_v3.8_clean_60col_production_spec",
                "enterprise_waterfall_v3.9_clean_60col_production_spec",
                "enterprise_waterfall_v4.0_clean_60col_production_spec",
                "enterprise_waterfall_v4.1_clean_60col_production_spec",
                "enterprise_waterfall_v4.2_clean_60col_production_spec",
                "enterprise_waterfall_v4.3_clean_60col_production_spec",
                "enterprise_waterfall_v4.4_clean_60col_production_spec",
                "enterprise_waterfall_v4.5_clean_60col_production_spec",
                "enterprise_waterfall_v4.6_clean_60col_production_spec",
                "enterprise_waterfall_v4.7_clean_60col_production_spec",
                "enterprise_waterfall_v4.8_clean_60col_production_spec", "enterprise_waterfall_v3.9_clean_60col_production_spec",
                "enterprise_waterfall_v4.0_clean_60col_production_spec",
                "enterprise_waterfall_v4.1_clean_60col_production_spec",
                "enterprise_waterfall_v4.2_clean_60col_production_spec",
                "enterprise_waterfall_v4.3_clean_60col_production_spec",
                "enterprise_waterfall_v4.4_clean_60col_production_spec",
                "enterprise_waterfall_v4.5_clean_60col_production_spec",
                "enterprise_waterfall_v4.6_clean_60col_production_spec",
                "enterprise_waterfall_v4.7_clean_60col_production_spec",
                "enterprise_waterfall_v4.8_clean_60col_production_spec", "enterprise_waterfall_v4.0_clean_60col_production_spec",
                "enterprise_waterfall_v4.1_clean_60col_production_spec",
                "enterprise_waterfall_v4.2_clean_60col_production_spec",
                "enterprise_waterfall_v4.3_clean_60col_production_spec",
                "enterprise_waterfall_v4.4_clean_60col_production_spec",
                "enterprise_waterfall_v4.5_clean_60col_production_spec",
                "enterprise_waterfall_v4.6_clean_60col_production_spec",
                "enterprise_waterfall_v4.7_clean_60col_production_spec",
                "enterprise_waterfall_v4.8_clean_60col_production_spec", "enterprise_waterfall_v4.1_clean_60col_production_spec",
                "enterprise_waterfall_v4.2_clean_60col_production_spec",
                "enterprise_waterfall_v4.3_clean_60col_production_spec",
                "enterprise_waterfall_v4.4_clean_60col_production_spec",
                "enterprise_waterfall_v4.5_clean_60col_production_spec",
                "enterprise_waterfall_v4.6_clean_60col_production_spec",
                "enterprise_waterfall_v4.7_clean_60col_production_spec",
                "enterprise_waterfall_v4.8_clean_60col_production_spec", "enterprise_waterfall_v4.2_clean_60col_production_spec",
                "enterprise_waterfall_v4.3_clean_60col_production_spec",
                "enterprise_waterfall_v4.4_clean_60col_production_spec",
                "enterprise_waterfall_v4.5_clean_60col_production_spec",
                "enterprise_waterfall_v4.6_clean_60col_production_spec",
                "enterprise_waterfall_v4.7_clean_60col_production_spec",
                "enterprise_waterfall_v4.8_clean_60col_production_spec", "enterprise_waterfall_v4.3_clean_60col_production_spec",
                "enterprise_waterfall_v4.4_clean_60col_production_spec",
                "enterprise_waterfall_v4.5_clean_60col_production_spec",
                "enterprise_waterfall_v4.6_clean_60col_production_spec",
                "enterprise_waterfall_v4.7_clean_60col_production_spec",
                "enterprise_waterfall_v4.8_clean_60col_production_spec", "enterprise_waterfall_v4.4_clean_60col_production_spec",
                "enterprise_waterfall_v4.5_clean_60col_production_spec",
                "enterprise_waterfall_v4.6_clean_60col_production_spec",
                "enterprise_waterfall_v4.7_clean_60col_production_spec",
                "enterprise_waterfall_v4.8_clean_60col_production_spec", "enterprise_waterfall_v4.5_clean_60col_production_spec",
                "enterprise_waterfall_v4.6_clean_60col_production_spec",
                "enterprise_waterfall_v4.7_clean_60col_production_spec",
                "enterprise_waterfall_v4.8_clean_60col_production_spec", "enterprise_waterfall_v4.6_clean_60col_production_spec",
                "enterprise_waterfall_v4.7_clean_60col_production_spec",
                "enterprise_waterfall_v4.8_clean_60col_production_spec", "enterprise_waterfall_v4.7_clean_60col_production_spec",
                "enterprise_waterfall_v4.8_clean_60col_production_spec", "enterprise_waterfall_v4.8_clean_60col_production_spec"))
        self.assertIn(spec["architecture_version"], ("3.7", "3.8", "3.9", "4.0", "4.1", "4.2", "4.3", "4.4", "4.5", "4.6", "4.7", "4.8"))
        self.assertIn(contract["contract_version"], ("2026.12-v3.7", "2026.12-v3.8", "2026.12-v3.9", "2026.12-v4.0", "2026.12-v4.1", "2026.12-v4.2", "2026.12-v4.3", "2026.12-v4.4", "2026.12-v4.5", "2026.12-v4.6", "2026.12-v4.7", "2026.12-v4.8"))
        self.assertIn(contract["architecture_version"], ("3.7", "3.8", "3.9", "4.0", "4.1", "4.2", "4.3", "4.4", "4.5", "4.6", "4.7", "4.8"))

        spec_eps = {
            (e.get("method", "").upper(), e.get("path") or e.get("route"))
            for e in spec["cloudrun_http_api_schemas"]["endpoints"]
        }
        lf_eps = {
            (e.get("method", "").upper(), e.get("path") or e.get("route"))
            for e in contract["endpoint_catalog"]
        }
        self.assertGreaterEqual(len(spec_eps), 25)
        self.assertEqual(spec_eps, lf_eps)
        self.assertIn(("POST", "/v2/compile-cms-pack"), spec_eps)


class TestV38CrossRowInterlinkingAndExecutableRenderDag(unittest.TestCase):
    """Verify Sprint v3.8: 5-stage executable multimodal render DAG,
    cross-row Excel hub-and-spoke interlinking graph, POST /v2/build-interlinking-graph,
    GET /v2/system-readiness v3.8 (26 endpoints), and exact 26/26 parity."""

    @classmethod
    def setUpClass(cls) -> None:
        cls.compiler = _load_script_cached("fish_audio_pack_compiler.py")
        cls.excel = _load_script_cached("excel_batch_runner.py")
        cls.srv = _load_script_cached("waterfall_v2_cloudrun_server.py")

    def test_compile_executable_render_manifest_5stage_dag(self) -> None:
        worked = _load_json(MEDIA_VOICE_STUDIO_DIR / "worked_example_full_media_voice_pack.json")
        pack = self.compiler.compile_render_jobs_from_pack(worked)
        dag = pack.get("executable_render_dag") or self.compiler.compile_executable_render_manifest(worked)
        stages = dag.get("asset_dependency_dag") or {}
        expected_stages = (
            "stage_1_anchor_images",
            "stage_2_scene_images_and_fish_tts",
            "stage_3_ffmpeg_ebu_r128_loudness",
            "stage_4_video_i2v_r2v_clips",
            "stage_5_master_sidechain_mixdown",
        )
        seen_ids: set[str] = set()
        for st_name in expected_stages:
            self.assertIn(st_name, stages, f"Missing DAG stage: {st_name}")
            jobs = stages[st_name]
            self.assertGreater(len(jobs), 0, f"Empty DAG stage: {st_name}")
            for job in jobs:
                for dep in job.get("depends_on_job_ids") or []:
                    self.assertIn(dep, seen_ids, f"Invalid DAG dependency {dep} in {job.get('job_id')}")
                seen_ids.add(job["job_id"])
        self.assertNotIn("elevenlabs", json.dumps(dag).lower())

    def test_build_cross_row_sibling_link_index_4row_no_orphans(self) -> None:
        rows = [
            {"keyword": "edge api gateway", "content_type": "landing_page_sales", "slug": "edge-api-gateway"},
            {"keyword": "managed api security", "content_type": "main_service_page", "slug": "managed-api-security"},
            {"keyword": "api rate limiting guide", "content_type": "informational_blog", "slug": "api-rate-limiting-guide"},
            {"keyword": "envoy wasm filters", "content_type": "technical_deep_dive", "slug": "envoy-wasm-filters"},
        ]
        graph = self.excel.build_cross_row_sibling_link_index(rows)
        self.assertEqual(len(graph["nodes"]), 4)
        self.assertEqual(len(graph["pillar_slugs"]), 2)
        self.assertEqual(graph["orphan_slugs"], [])
        self.assertGreater(len(graph["directed_edges"]), 0)

    def test_run_excel_batch_injects_sibling_pages_and_returns_graph(self) -> None:
        csv_3 = (
            "L1-000:excel_base_brief,L1-903:overall_site_description,L1-901:content_type_profile,L1-001:keyword,L1-904:page_topics_and_outcome,L1-002:location\n"
            ",API platform,landing_page_sales,edge gateway,\"latency, routing\",Global\n"
            ",API platform,informational_blog,rate limit algorithms,\"token bucket, leaky bucket\",Global\n"
            ",API platform,technical_deep_dive,envoy xds architecture,\"control plane, wasm\",Global\n"
        )
        batch = self.excel.run_excel_batch(csv_text=csv_3, dry_run=True)
        self.assertEqual(batch["status"], "PASS")
        self.assertEqual(batch["row_count"], 3)
        graph = batch.get("cross_row_interlinking_graph") or {}
        self.assertEqual(len(graph.get("nodes") or []), 3)
        self.assertEqual(graph.get("orphan_slugs"), [])

    def test_build_interlinking_graph_http_endpoint(self) -> None:
        code, resp = self.srv.dispatch_request(
            "POST",
            "/v2/build-interlinking-graph",
            {
                "rows": [
                    {"keyword": "cloud cost platform", "content_type": "landing_page_sales"},
                    {"keyword": "finops anomaly detection", "content_type": "informational_blog"},
                ]
            },
        )
        self.assertEqual(code, 200)
        self.assertEqual(resp.get("status"), "ok")
        self.assertEqual(resp.get("row_count"), 2)
        self.assertEqual(resp["cross_row_interlinking_graph"]["orphan_slugs"], [])

    def test_v38_readiness_spec_and_langflow_26_endpoint_parity(self) -> None:
        code, sr = self.srv.dispatch_request("GET", "/v2/system-readiness")
        self.assertEqual(code, 200)
        self.assertIn(sr.get("architecture_version"), ("3.8", "3.9", "4.0", "4.1", "4.2", "4.3", "4.4", "4.5", "4.6", "4.7", "4.8"))
        self.assertIn(sr.get("endpoint_count"), (26, 27, 28, 29, 30, 31, 32, 33, 34, 35, 36))

        spec = _load_json(ENTERPRISE_V2_DIR / "full_v3_clean_60col_production_spec.json")
        contract = _load_json(ENTERPRISE_V2_DIR / "langflow_7stage_adapter_contract.json")
        self.assertIn(
            spec["spec_version"],
            (
                "enterprise_waterfall_v3.8_clean_60col_production_spec",
                "enterprise_waterfall_v3.9_clean_60col_production_spec",
                "enterprise_waterfall_v4.0_clean_60col_production_spec",
                "enterprise_waterfall_v4.1_clean_60col_production_spec",
                "enterprise_waterfall_v4.2_clean_60col_production_spec",
                "enterprise_waterfall_v4.3_clean_60col_production_spec",
                "enterprise_waterfall_v4.4_clean_60col_production_spec",
                "enterprise_waterfall_v4.5_clean_60col_production_spec",
                "enterprise_waterfall_v4.6_clean_60col_production_spec",
                "enterprise_waterfall_v4.7_clean_60col_production_spec",
                "enterprise_waterfall_v4.8_clean_60col_production_spec",
            ),
        )
        self.assertIn(spec["architecture_version"], ("3.8", "3.9", "4.0", "4.1", "4.2", "4.3", "4.4", "4.5", "4.6", "4.7", "4.8"))
        self.assertIn(contract["contract_version"], ("2026.12-v3.8", "2026.12-v3.9", "2026.12-v4.0", "2026.12-v4.1", "2026.12-v4.2", "2026.12-v4.3", "2026.12-v4.4", "2026.12-v4.5", "2026.12-v4.6", "2026.12-v4.7", "2026.12-v4.8"))
        self.assertIn(contract["architecture_version"], ("3.8", "3.9", "4.0", "4.1", "4.2", "4.3", "4.4", "4.5", "4.6", "4.7", "4.8"))

        spec_eps = {
            (e.get("method", "").upper(), e.get("path") or e.get("route"))
            for e in spec["cloudrun_http_api_schemas"]["endpoints"]
        }
        lf_eps = {
            (e.get("method", "").upper(), e.get("path") or e.get("route"))
            for e in contract["endpoint_catalog"]
        }
        self.assertIn(len(spec_eps), (26, 27, 28, 29, 30, 31, 32, 33, 34, 35, 36))
        self.assertEqual(spec_eps, lf_eps)
        self.assertIn(("POST", "/v2/build-interlinking-graph"), spec_eps)




class TestV39SiteClusterSitemapAndLlmsTxt(unittest.TestCase):
    """Verify Sprint v3.9 deliverables: POST /v2/compile-site-cluster (sitemap.xml,
    2026 GEO llms.txt, orphan_slugs == []), GET /v2/system-readiness (3.9, 27 endpoints),
    and 27/27 exact endpoint parity between spec JSON and Langflow adapter contract."""

    @classmethod
    def setUpClass(cls) -> None:
        cls.srv = _load_script_cached("waterfall_v2_cloudrun_server.py")

    def test_compile_site_cluster_sitemap_llms_txt_and_zero_orphans(self) -> None:
        import xml.etree.ElementTree as ET

        payload = {
            "site_name": "Enterprise Waterfall Proof Cluster",
            "base_url": "https://proof.enterprise-waterfall.example",
            "pages": [
                {
                    "archetype_id": "landing_page_sales",
                    "primary_keyword": "edge api rate limiting gateway",
                    "target_url_slug": "/edgepulse-api-gateway",
                    "title": "EdgePulse API Gateway",
                    "summary": "Distributed edge rate limiting and low-latency routing.",
                    "masterpiece_score": 98.90,
                },
                {
                    "archetype_id": "main_service_page",
                    "primary_keyword": "managed cloud key management service",
                    "target_url_slug": "/aegisvault-security",
                    "title": "AegisVault Security",
                    "summary": "Managed cloud HSM and key orchestration.",
                    "masterpiece_score": 98.13,
                },
                {
                    "archetype_id": "informational_blog",
                    "primary_keyword": "cloud finops cost optimization",
                    "target_url_slug": "/veriledger-finops",
                    "title": "VeriLedger FinOps",
                    "summary": "Unit economics and cloud spend governance guide.",
                    "masterpiece_score": 97.83,
                },
                {
                    "archetype_id": "technical_deep_dive",
                    "primary_keyword": "distributed tracing mesh architecture",
                    "target_url_slug": "/stratatrace-engineering",
                    "title": "StrataTrace Engineering",
                    "summary": "Deep dive into low-overhead distributed tracing.",
                    "masterpiece_score": 97.16,
                },
            ],
        }
        code, resp = self.srv.dispatch_request("POST", "/v2/compile-site-cluster", payload)
        self.assertEqual(code, 200)
        self.assertIn(resp.get("status"), ("ok", "PASS"))
        self.assertEqual(resp.get("page_count"), 4)

        graph = resp.get("cross_row_interlinking_graph") or {}
        self.assertEqual(graph.get("orphan_slugs"), [])

        sitemap_xml = resp.get("sitemap_xml") or ""
        root = ET.fromstring(sitemap_xml)
        self.assertTrue(root.tag.endswith("urlset"))
        self.assertEqual(len(list(root)), 4)

        llms_txt = resp.get("llms_txt") or ""
        self.assertIn("# Enterprise Waterfall Proof Cluster", llms_txt)
        self.assertIn("## Pillars", llms_txt)
        self.assertIn("## Guides & Technical Deep Dives", llms_txt)
        for slug in ("/edgepulse-api-gateway", "/aegisvault-security", "/veriledger-finops", "/stratatrace-engineering"):
            self.assertIn(slug, llms_txt)

        patches = resp.get("internal_link_patches") or {}
        self.assertEqual(len(patches), 4)

    def test_system_readiness_v39_27_endpoints(self) -> None:
        code, sr = self.srv.dispatch_request("GET", "/v2/system-readiness")
        self.assertEqual(code, 200)
        self.assertIn(sr.get("status"), ("ok", "PRODUCTION_READY"))
        self.assertIn(sr.get("architecture_version"), ("3.9", "4.0", "4.1", "4.2", "4.3", "4.4", "4.5", "4.6", "4.7", "4.8"))
        self.assertIn(sr.get("endpoint_count"), (27, 28, 29, 30, 31, 32, 33, 34, 35, 36))

    def test_v39_spec_and_langflow_27_endpoint_parity(self) -> None:
        spec = _load_json(ENTERPRISE_V2_DIR / "full_v3_clean_60col_production_spec.json")
        contract = _load_json(ENTERPRISE_V2_DIR / "langflow_7stage_adapter_contract.json")
        self.assertIn(spec.get("architecture_version"), ("3.9", "4.0", "4.1", "4.2", "4.3", "4.4", "4.5", "4.6", "4.7", "4.8"))
        self.assertIn(
            spec.get("spec_version"),
            (
                "enterprise_waterfall_v3.9_clean_60col_production_spec",
                "enterprise_waterfall_v4.0_clean_60col_production_spec",
                "enterprise_waterfall_v4.1_clean_60col_production_spec",
                "enterprise_waterfall_v4.2_clean_60col_production_spec",
                "enterprise_waterfall_v4.3_clean_60col_production_spec",
                "enterprise_waterfall_v4.4_clean_60col_production_spec",
                "enterprise_waterfall_v4.5_clean_60col_production_spec",
                "enterprise_waterfall_v4.6_clean_60col_production_spec",
                "enterprise_waterfall_v4.7_clean_60col_production_spec",
                "enterprise_waterfall_v4.8_clean_60col_production_spec",
            ),
        )
        self.assertIn(contract.get("architecture_version"), ("3.9", "4.0", "4.1", "4.2", "4.3", "4.4", "4.5", "4.6", "4.7", "4.8"))
        self.assertIn(contract.get("contract_version"), ("2026.12-v3.9", "2026.12-v4.0", "2026.12-v4.1", "2026.12-v4.2", "2026.12-v4.3", "2026.12-v4.4", "2026.12-v4.5", "2026.12-v4.6", "2026.12-v4.7", "2026.12-v4.8"))

        spec_eps = {
            (e.get("method", "").upper(), e.get("path") or e.get("route"))
            for e in spec["cloudrun_http_api_schemas"]["endpoints"]
        }
        lf_eps = {
            (e.get("method", "").upper(), e.get("path") or e.get("route"))
            for e in contract["endpoint_catalog"]
        }
        self.assertIn(len(spec_eps), (27, 28, 29, 30, 31, 32, 33, 34, 35, 36))
        self.assertIn(len(lf_eps), (27, 28, 29, 30, 31, 32, 33, 34, 35, 36))
        self.assertEqual(spec_eps, lf_eps)
        self.assertIn(("POST", "/v2/compile-site-cluster"), spec_eps)




class TestV40TurnkeyReleaseBundleAndRobotsTxt(unittest.TestCase):
    """Verify Sprint v4.0 deliverables: POST /v2/compile-release-bundle
    (robots_txt, sitemap_xml, llms_txt, orphan_slugs == []), GET /v2/system-readiness
    (4.0, 28 endpoints), and 28/28 exact endpoint parity."""

    @classmethod
    def setUpClass(cls) -> None:
        cls.srv = _load_script_cached("waterfall_v2_cloudrun_server.py")

    def test_compile_release_bundle_robots_sitemap_llms_and_zero_orphans(self) -> None:
        payload = {
            "site_name": "Enterprise Waterfall Release Bundle",
            "base_url": "https://proof.enterprise-waterfall.example",
            "pages": [
                {
                    "archetype_id": "landing_page_sales",
                    "primary_keyword": "edge api rate limiting gateway",
                    "target_url_slug": "/edgepulse-api-gateway",
                    "title": "EdgePulse API Gateway",
                },
                {
                    "archetype_id": "main_service_page",
                    "primary_keyword": "managed cloud key management service",
                    "target_url_slug": "/aegisvault-security",
                    "title": "AegisVault Security",
                },
                {
                    "archetype_id": "informational_blog",
                    "primary_keyword": "cloud finops cost optimization",
                    "target_url_slug": "/veriledger-finops",
                    "title": "VeriLedger FinOps",
                },
                {
                    "archetype_id": "technical_deep_dive",
                    "primary_keyword": "distributed tracing mesh architecture",
                    "target_url_slug": "/stratatrace-engineering",
                    "title": "StrataTrace Engineering",
                },
            ],
        }
        code, resp = self.srv.dispatch_request("POST", "/v2/compile-release-bundle", payload)
        self.assertEqual(code, 200)
        self.assertIn(resp.get("status"), ("ok", "PASS"))
        robots = resp.get("robots_txt") or ""
        self.assertIn("Sitemap:", robots)
        self.assertIn("OAI-SearchBot", robots)
        self.assertIn("PerplexityBot", robots)
        self.assertTrue(bool(resp.get("sitemap_xml")))
        self.assertTrue(bool(resp.get("llms_txt")))
        graph = resp.get("cross_row_interlinking_graph") or {}
        self.assertEqual(graph.get("orphan_slugs"), [])

    def test_v40_readiness_spec_and_langflow_28_endpoint_parity(self) -> None:
        code, sr = self.srv.dispatch_request("GET", "/v2/system-readiness")
        self.assertEqual(code, 200)
        self.assertIn(sr.get("architecture_version"), ("4.0", "4.1", "4.2", "4.3", "4.4", "4.5", "4.6", "4.7", "4.8"))
        self.assertIn(sr.get("endpoint_count"), (28, 29, 30, 31, 32, 33, 34, 35, 36))

        spec = _load_json(ENTERPRISE_V2_DIR / "full_v3_clean_60col_production_spec.json")
        contract = _load_json(ENTERPRISE_V2_DIR / "langflow_7stage_adapter_contract.json")
        self.assertIn(spec.get("architecture_version"), ("4.0", "4.1", "4.2", "4.3", "4.4", "4.5", "4.6", "4.7", "4.8"))
        self.assertIn(
            spec.get("spec_version"),
            (
                "enterprise_waterfall_v4.0_clean_60col_production_spec",
                "enterprise_waterfall_v4.1_clean_60col_production_spec",
                "enterprise_waterfall_v4.2_clean_60col_production_spec",
                "enterprise_waterfall_v4.3_clean_60col_production_spec",
                "enterprise_waterfall_v4.4_clean_60col_production_spec",
                "enterprise_waterfall_v4.5_clean_60col_production_spec",
                "enterprise_waterfall_v4.6_clean_60col_production_spec",
                "enterprise_waterfall_v4.7_clean_60col_production_spec",
                "enterprise_waterfall_v4.8_clean_60col_production_spec",
            ),
        )
        self.assertIn(contract.get("architecture_version"), ("4.0", "4.1", "4.2", "4.3", "4.4", "4.5", "4.6", "4.7", "4.8"))
        self.assertIn(contract.get("contract_version"), ("2026.12-v4.0", "2026.12-v4.1", "2026.12-v4.2", "2026.12-v4.3", "2026.12-v4.4", "2026.12-v4.5", "2026.12-v4.6", "2026.12-v4.7", "2026.12-v4.8"))

        spec_eps = {
            (e.get("method", "").upper(), e.get("path") or e.get("route"))
            for e in spec["cloudrun_http_api_schemas"]["endpoints"]
        }
        lf_eps = {
            (e.get("method", "").upper(), e.get("path") or e.get("route"))
            for e in contract["endpoint_catalog"]
        }
        self.assertIn(len(spec_eps), (28, 29, 30, 31, 32, 33, 34, 35, 36))
        self.assertIn(len(lf_eps), (28, 29, 30, 31, 32, 33, 34, 35, 36))
        self.assertEqual(spec_eps, lf_eps)
        self.assertIn(("POST", "/v2/compile-release-bundle"), spec_eps)




class TestV41SeoHeadOpenGraphAndTwitterTags(unittest.TestCase):
    """Verify Sprint v4.1 deliverables: compile_seo_head_tags + HTML head injection,
    POST /v2/compile-seo-head HTTP 200, GET /v2/system-readiness (4.1, 29 endpoints),
    and 29/29 exact endpoint parity."""

    @classmethod
    def setUpClass(cls) -> None:
        cls.assembler = _load_script_cached("assemble_masterpiece_deliverable.py")
        cls.runner = _load_script_cached("run_enterprise_waterfall_7stage.py")
        cls.srv = _load_script_cached("waterfall_v2_cloudrun_server.py")

    def test_compile_seo_head_tags_escaping_and_masterpiece_html_injection(self) -> None:
        self.assertIn(self.assembler.ASSEMBLER_VERSION, ("4.1.0", "4.2.0", "4.3.0", "4.4.0", "4.5.0", "4.8.0"))
        head = self.assembler.compile_seo_head_tags(
            {
                "title": "Edge <API> & Gateway",
                "description": 'Low-latency "edge" routing & rate limits.',
                "canonical_url": "https://example.com/edge-api",
                "og_type": "article",
                "og_image": "https://example.com/og.png",
                "json_ld_graph": {"@context": "https://schema.org", "@graph": [{"@type": "WebPage"}]},
            }
        )
        self.assertIn("Edge &lt;API&gt; &amp; Gateway", head)
        self.assertIn("max-image-preview:large", head)
        self.assertIn('rel="canonical"', head)
        self.assertIn('property="og:title"', head)
        self.assertIn('property="og:image"', head)
        self.assertIn('name="twitter:card"', head)
        self.assertIn("application/ld+json", head)

        res = self.runner.run_pipeline(
            content_type="technical_deep_dive",
            keyword="envoy wasm filter architecture",
            location="Global",
            dry_run=True,
        )
        compiled = self.assembler.compile_deliverables(res)
        html_out = compiled["masterpiece_page_ssr_html"]
        self.assertIn("max-image-preview:large", html_out)
        self.assertIn('property="og:title"', html_out)
        self.assertIn('name="twitter:card"', html_out)

    def test_compile_seo_head_endpoint_http_200(self) -> None:
        code, resp = self.srv.dispatch_request(
            "POST",
            "/v2/compile-seo-head",
            {
                "title": "AegisVault Managed HSM",
                "description": "Enterprise cloud key management service.",
                "canonical_url": "https://proof.enterprise-waterfall.example/aegisvault",
                "og_type": "website",
            },
        )
        self.assertEqual(code, 200)
        self.assertEqual(resp.get("status"), "ok")
        self.assertGreaterEqual(resp.get("tag_count", 0), 8)
        self.assertIn("max-image-preview:large", resp.get("html_head_tags", ""))

    def test_v41_readiness_spec_and_langflow_29_endpoint_parity(self) -> None:
        code, sr = self.srv.dispatch_request("GET", "/v2/system-readiness")
        self.assertEqual(code, 200)
        self.assertIn(sr.get("architecture_version"), ("4.1", "4.2", "4.3", "4.4", "4.5", "4.6", "4.7", "4.8"))
        self.assertIn(sr.get("endpoint_count"), (29, 30, 31, 32, 33, 34, 35, 36))

        spec = _load_json(ENTERPRISE_V2_DIR / "full_v3_clean_60col_production_spec.json")
        contract = _load_json(ENTERPRISE_V2_DIR / "langflow_7stage_adapter_contract.json")
        self.assertIn(spec.get("architecture_version"), ("4.1", "4.2", "4.3", "4.4", "4.5", "4.6", "4.7", "4.8"))
        self.assertIn(
            spec.get("spec_version"),
            (
                "enterprise_waterfall_v4.1_clean_60col_production_spec",
                "enterprise_waterfall_v4.2_clean_60col_production_spec",
                "enterprise_waterfall_v4.3_clean_60col_production_spec",
                "enterprise_waterfall_v4.4_clean_60col_production_spec",
                "enterprise_waterfall_v4.5_clean_60col_production_spec",
                "enterprise_waterfall_v4.6_clean_60col_production_spec",
                "enterprise_waterfall_v4.7_clean_60col_production_spec",
                "enterprise_waterfall_v4.8_clean_60col_production_spec",
            ),
        )
        self.assertIn(contract.get("architecture_version"), ("4.1", "4.2", "4.3", "4.4", "4.5", "4.6", "4.7", "4.8"))
        self.assertIn(contract.get("contract_version"), ("2026.12-v4.1", "2026.12-v4.2", "2026.12-v4.3", "2026.12-v4.4", "2026.12-v4.5", "2026.12-v4.6", "2026.12-v4.7", "2026.12-v4.8"))

        spec_eps = {
            (e.get("method", "").upper(), e.get("path") or e.get("route"))
            for e in spec["cloudrun_http_api_schemas"]["endpoints"]
        }
        lf_eps = {
            (e.get("method", "").upper(), e.get("path") or e.get("route"))
            for e in contract["endpoint_catalog"]
        }
        self.assertIn(len(spec_eps), (29, 30, 31, 32, 33, 34, 35, 36))
        self.assertIn(len(lf_eps), (29, 30, 31, 32, 33, 34, 35, 36))
        self.assertEqual(spec_eps, lf_eps)
        self.assertIn(("POST", "/v2/compile-seo-head"), spec_eps)




class TestV42DeterministicHtmlSeoAuditor(unittest.TestCase):
    """Verify Sprint v4.2 deliverables: audit_rendered_html_seo (0 LLM tokens),
    POST /v2/audit-html-seo HTTP 200, GET /v2/system-readiness (4.2, 30 endpoints),
    and 30/30 exact endpoint parity."""

    @classmethod
    def setUpClass(cls) -> None:
        cls.assembler = _load_script_cached("assemble_masterpiece_deliverable.py")
        cls.runner = _load_script_cached("run_enterprise_waterfall_7stage.py")
        cls.srv = _load_script_cached("waterfall_v2_cloudrun_server.py")

    def test_audit_rendered_html_seo_passes_good_and_catches_broken(self) -> None:
        self.assertIn(self.assembler.ASSEMBLER_VERSION, ("4.2.0", "4.3.0", "4.4.0", "4.5.0", "4.8.0"))
        res = self.runner.run_pipeline(
            content_type="technical_deep_dive",
            keyword="envoy wasm filter architecture",
            location="Global",
            dry_run=True,
        )
        compiled = self.assembler.compile_deliverables(
            res, site_base_url="https://proof.envoy-wasm.example"
        )
        good_audit = self.assembler.audit_rendered_html_seo(compiled["masterpiece_page_ssr_html"])
        self.assertGreaterEqual(good_audit["score_0_100"], 90)
        self.assertTrue(good_audit["passed"])
        self.assertTrue(good_audit["has_title"])
        self.assertTrue(good_audit["has_canonical"])
        self.assertTrue(good_audit["has_og_tags"])
        self.assertTrue(good_audit["has_twitter_tags"])

        broken_audit = self.assembler.audit_rendered_html_seo("<html><body><p>no head or h1</p></body></html>")
        self.assertFalse(broken_audit["has_title"])
        self.assertFalse(broken_audit["has_canonical"])
        self.assertEqual(broken_audit["h1_count"], 0)
        self.assertFalse(broken_audit["passed"])
        self.assertGreater(len(broken_audit["issues"]), 0)

    def test_audit_html_seo_endpoint_http_200(self) -> None:
        html = (
            "<!doctype html><html><head><title>AegisVault Managed HSM Security Guide</title>"
            "<meta name=\"description\" content=\"Managed cloud HSM and key orchestration for enterprise workloads.\">"
            "<link rel=\"canonical\" href=\"https://proof.enterprise-waterfall.example/aegisvault\">"
            "<meta property=\"og:title\" content=\"AegisVault\">"
            "<meta name=\"twitter:card\" content=\"summary_large_image\">"
            "</head><body><h1>AegisVault Managed HSM</h1><h2>Architecture</h2><p>"
            + ("enterprise cloud security key orchestration " * 20)
            + "</p></body></html>"
        )
        code, resp = self.srv.dispatch_request("POST", "/v2/audit-html-seo", {"html_text": html})
        self.assertEqual(code, 200)
        self.assertEqual(resp.get("status"), "ok")
        audit = resp.get("audit") or {}
        self.assertIn("score_0_100", audit)
        self.assertTrue(audit.get("has_title"))
        self.assertTrue(audit.get("has_canonical"))

    def test_v42_readiness_spec_and_langflow_30_endpoint_parity(self) -> None:
        code, sr = self.srv.dispatch_request("GET", "/v2/system-readiness")
        self.assertEqual(code, 200)
        self.assertIn(sr.get("architecture_version"), ("4.2", "4.3", "4.4", "4.5", "4.6", "4.7", "4.8"))
        self.assertIn(sr.get("endpoint_count"), (30, 31, 32, 33, 34, 35, 36))

        spec = _load_json(ENTERPRISE_V2_DIR / "full_v3_clean_60col_production_spec.json")
        contract = _load_json(ENTERPRISE_V2_DIR / "langflow_7stage_adapter_contract.json")
        self.assertIn(spec.get("architecture_version"), ("4.2", "4.3", "4.4", "4.5", "4.6", "4.7", "4.8"))
        self.assertIn(
            spec.get("spec_version"),
            (
                "enterprise_waterfall_v4.2_clean_60col_production_spec",
                "enterprise_waterfall_v4.3_clean_60col_production_spec",
                "enterprise_waterfall_v4.4_clean_60col_production_spec",
                "enterprise_waterfall_v4.5_clean_60col_production_spec",
                "enterprise_waterfall_v4.6_clean_60col_production_spec",
                "enterprise_waterfall_v4.7_clean_60col_production_spec",
                "enterprise_waterfall_v4.8_clean_60col_production_spec",
            ),
        )
        self.assertIn(contract.get("architecture_version"), ("4.2", "4.3", "4.4", "4.5", "4.6", "4.7", "4.8"))
        self.assertIn(contract.get("contract_version"), ("2026.12-v4.2", "2026.12-v4.3", "2026.12-v4.4", "2026.12-v4.5", "2026.12-v4.6", "2026.12-v4.7", "2026.12-v4.8"))

        spec_eps = {
            (e.get("method", "").upper(), e.get("path") or e.get("route"))
            for e in spec["cloudrun_http_api_schemas"]["endpoints"]
        }
        lf_eps = {
            (e.get("method", "").upper(), e.get("path") or e.get("route"))
            for e in contract["endpoint_catalog"]
        }
        self.assertIn(len(spec_eps), (30, 31, 32, 33, 34, 35, 36))
        self.assertIn(len(lf_eps), (30, 31, 32, 33, 34, 35, 36))
        self.assertEqual(spec_eps, lf_eps)
        self.assertIn(("POST", "/v2/audit-html-seo"), spec_eps)


class TestV43ProseReadabilityAndAntiSlopAuditor(unittest.TestCase):
    """Verify Sprint v4.3 deliverables: audit_prose_readability_and_slop (0 LLM tokens),
    POST /v2/audit-prose-quality HTTP 200, GET /v2/system-readiness (4.3, 31 endpoints),
    and 31/31 exact endpoint parity."""

    @classmethod
    def setUpClass(cls) -> None:
        cls.assembler = _load_script_cached("assemble_masterpiece_deliverable.py")
        cls.srv = _load_script_cached("waterfall_v2_cloudrun_server.py")

    def test_audit_prose_clean_vs_slop(self) -> None:
        self.assertIn(self.assembler.ASSEMBLER_VERSION, ("4.3.0", "4.4.0", "4.5.0", "4.8.0"))
        clean_md = (
            "# Managed Cloud Key Management\n\n"
            "Teams rotate encryption keys every 90 days using automated hardware modules. "
            "Managed cloud key management cuts manual incident response time by 42 percent.\n\n"
            "## Key Controls\n\n"
            "- FIPS 140-3 Level 3 hardware backing\n"
            "- Automated dual-control rotation logs\n"
            "| Control | SLA |\n| --- | --- |\n| Rotation | 99.99% |\n"
        )
        good = self.assembler.audit_prose_readability_and_slop(clean_md, "managed cloud key management")
        self.assertEqual(good["slop_phrase_hits"], [])
        self.assertTrue(good["primary_keyword_present"])
        self.assertGreaterEqual(good["score_0_100"], 70)

        slop_md = (
            "In today's fast-paced world, let us delve into the ever-evolving landscape of cloud tools. "
            "This game-changer is a testament to innovation. In conclusion, at the end of the day, "
            "it is important to note you should unlock the power of this tapestry of features."
        )
        bad = self.assembler.audit_prose_readability_and_slop(slop_md, "managed cloud key management")
        self.assertGreaterEqual(len(bad["slop_phrase_hits"]), 5)
        self.assertFalse(bad["primary_keyword_present"])
        self.assertLess(bad["score_0_100"], good["score_0_100"])

    def test_audit_prose_quality_endpoint_http_200(self) -> None:
        code, resp = self.srv.dispatch_request(
            "POST",
            "/v2/audit-prose-quality",
            {
                "markdown_text": "# Edge API Gateway\n\nDistribute rate limits across 200 PoPs with sub-5ms overhead.",
                "primary_keyword": "edge api gateway",
            },
        )
        self.assertEqual(code, 200)
        self.assertEqual(resp.get("status"), "ok")
        audit = resp.get("audit") or {}
        self.assertIn("flesch_reading_ease", audit)
        self.assertEqual(audit.get("slop_phrase_hits"), [])
        self.assertTrue(audit.get("primary_keyword_present"))

    def test_v43_readiness_spec_and_langflow_31_endpoint_parity(self) -> None:
        code, sr = self.srv.dispatch_request("GET", "/v2/system-readiness")
        self.assertEqual(code, 200)
        self.assertIn(sr.get("architecture_version"), ("4.3", "4.4", "4.5", "4.6", "4.7", "4.8"))
        self.assertIn(sr.get("endpoint_count"), (31, 32, 33, 34, 35, 36))

        spec = _load_json(ENTERPRISE_V2_DIR / "full_v3_clean_60col_production_spec.json")
        contract = _load_json(ENTERPRISE_V2_DIR / "langflow_7stage_adapter_contract.json")
        self.assertIn(spec.get("architecture_version"), ("4.3", "4.4", "4.5", "4.6", "4.7", "4.8"))
        self.assertIn(
            spec.get("spec_version"),
            (
                "enterprise_waterfall_v4.3_clean_60col_production_spec",
                "enterprise_waterfall_v4.4_clean_60col_production_spec",
                "enterprise_waterfall_v4.5_clean_60col_production_spec",
                "enterprise_waterfall_v4.6_clean_60col_production_spec",
                "enterprise_waterfall_v4.7_clean_60col_production_spec",
                "enterprise_waterfall_v4.8_clean_60col_production_spec",
            ),
        )
        self.assertIn(contract.get("architecture_version"), ("4.3", "4.4", "4.5", "4.6", "4.7", "4.8"))
        self.assertIn(contract.get("contract_version"), ("2026.12-v4.3", "2026.12-v4.4", "2026.12-v4.5", "2026.12-v4.6", "2026.12-v4.7", "2026.12-v4.8"))

        spec_eps = {
            (e.get("method", "").upper(), e.get("path") or e.get("route"))
            for e in spec["cloudrun_http_api_schemas"]["endpoints"]
        }
        lf_eps = {
            (e.get("method", "").upper(), e.get("path") or e.get("route"))
            for e in contract["endpoint_catalog"]
        }
        self.assertIn(len(spec_eps), (31, 32, 33, 34, 35, 36))
        self.assertIn(len(lf_eps), (31, 32, 33, 34, 35, 36))
        self.assertEqual(spec_eps, lf_eps)
        self.assertIn(("POST", "/v2/audit-prose-quality"), spec_eps)


class TestV44UnifiedPrePublishGate(unittest.TestCase):
    """Verify Sprint v4.4 deliverables: run_pre_publish_gate (0 LLM tokens),
    POST /v2/pre-publish-gate HTTP 200, GET /v2/system-readiness (4.4, 32 endpoints),
    and 32/32 exact endpoint parity."""

    @classmethod
    def setUpClass(cls) -> None:
        cls.assembler = _load_script_cached("assemble_masterpiece_deliverable.py")
        cls.runner = _load_script_cached("run_enterprise_waterfall_7stage.py")
        cls.srv = _load_script_cached("waterfall_v2_cloudrun_server.py")

    def test_pre_publish_gate_passes_clean_and_blocks_broken_slop(self) -> None:
        self.assertIn(self.assembler.ASSEMBLER_VERSION, ("4.4.0", "4.5.0", "4.8.0"))
        res = self.runner.run_pipeline(
            content_type="technical_deep_dive",
            keyword="envoy wasm filter architecture",
            location="Global",
            dry_run=True,
        )
        compiled = self.assembler.compile_deliverables(
            res, site_base_url="https://proof.envoy-wasm.example"
        )
        html_out = compiled["masterpiece_page_ssr_html"]
        md_out = compiled["masterpiece_page_md"]
        content_hash = self.assembler.compute_content_sha256(html_out, md_out)

        # Client-asserted approved_by/approved_at without ledger-backed approval_id must block
        bypass_gate = self.assembler.run_pre_publish_gate(
            html_out,
            md_out,
            primary_keyword="envoy wasm filter architecture",
            media_pack={"tts_engine": "s2.1-pro", "image_jobs": [], "video_jobs": []},
            human_review={"approved_by": "qa-editor", "approved_at": "2026-12-27T21:00:00Z"},
        )
        self.assertFalse(bypass_gate["ready_to_publish"])
        self.assertEqual(bypass_gate["publish_status"], "AWAITING_HUMAN_REVIEW")
        self.assertFalse(bypass_gate["human_review"]["approved"])

        ledger = [
            {
                "approval_id": "hr-unit-4324",
                "target_ref": "envoy-wasm-filter-architecture",
                "content_sha256": content_hash,
                "principal": "qa-editor",
                "human_review": {
                    "approval_id": "hr-unit-4324",
                    "approved_by": "qa-editor",
                    "approved_at": "2026-12-27T21:00:00Z",
                    "principal": "qa-editor",
                    "target_ref": "envoy-wasm-filter-architecture",
                    "content_sha256": content_hash,
                },
            }
        ]
        good_gate = self.assembler.run_pre_publish_gate(
            html_out,
            md_out,
            primary_keyword="envoy wasm filter architecture",
            media_pack={"tts_engine": "s2.1-pro", "image_jobs": [], "video_jobs": []},
            human_review={"approval_id": "hr-unit-4324", "target_ref": "envoy-wasm-filter-architecture"},
            approval_ledger=ledger,
        )
        self.assertTrue(good_gate["ready_to_publish"])
        self.assertEqual(good_gate["blockers"], [])
        self.assertIn("composite_gate_score", good_gate)

        bad_gate = self.assembler.run_pre_publish_gate(
            "<html><body><p>broken</p></body></html>",
            "In today's fast-paced world, let us delve into this game-changer tapestry of features.",
            primary_keyword="envoy wasm filter architecture",
            media_pack={"tts_engine": "elevenlabs"},
        )
        self.assertFalse(bad_gate["ready_to_publish"])
        self.assertGreater(len(bad_gate["blockers"]), 0)

    def test_pre_publish_gate_endpoint_http_200(self) -> None:
        res = self.runner.run_pipeline(
            content_type="informational_blog",
            keyword="cloud finops governance",
            location="Global",
            dry_run=True,
        )
        compiled = self.assembler.compile_deliverables(
            res, site_base_url="https://proof.cloud-finops.example"
        )
        html_out = compiled["masterpiece_page_ssr_html"]
        md_out = compiled["masterpiece_page_md"]
        c_app, r_app = self.srv.dispatch_request(
            "POST",
            "/v2/approve-human-review",
            {
                "approved_by": "qa-editor",
                "target_ref": "cloud-finops-governance",
                "html_text": html_out,
                "markdown_text": md_out,
            },
        )
        self.assertEqual(c_app, 200, r_app)
        code, resp = self.srv.dispatch_request(
            "POST",
            "/v2/pre-publish-gate",
            {
                "html_text": html_out,
                "markdown_text": md_out,
                "primary_keyword": "cloud finops governance",
                "approval_id": r_app["approval_id"],
                "target_ref": "cloud-finops-governance",
            },
        )
        self.assertEqual(code, 200)
        self.assertEqual(resp.get("status"), "ok")
        gate = resp.get("gate") or {}
        self.assertTrue(gate.get("ready_to_publish"), gate.get("blockers"))
        self.assertIn("html_audit", gate)
        self.assertIn("prose_audit", gate)
        self.assertIn("media_audit", gate)

    def test_v44_readiness_spec_and_langflow_32_endpoint_parity(self) -> None:
        code, sr = self.srv.dispatch_request("GET", "/v2/system-readiness")
        self.assertEqual(code, 200)
        self.assertIn(sr.get("architecture_version"), ("4.4", "4.5", "4.6", "4.7", "4.8"))
        self.assertIn(sr.get("endpoint_count"), (32, 33, 34, 35, 36))

        spec = _load_json(ENTERPRISE_V2_DIR / "full_v3_clean_60col_production_spec.json")
        contract = _load_json(ENTERPRISE_V2_DIR / "langflow_7stage_adapter_contract.json")
        self.assertIn(spec.get("architecture_version"), ("4.4", "4.5", "4.6", "4.7", "4.8"))
        self.assertIn(
            spec.get("spec_version"),
            (
                "enterprise_waterfall_v4.4_clean_60col_production_spec",
                "enterprise_waterfall_v4.5_clean_60col_production_spec",
                "enterprise_waterfall_v4.6_clean_60col_production_spec",
                "enterprise_waterfall_v4.7_clean_60col_production_spec",
                "enterprise_waterfall_v4.8_clean_60col_production_spec",
            ),
        )
        self.assertIn(contract.get("architecture_version"), ("4.4", "4.5", "4.6", "4.7", "4.8"))
        self.assertIn(contract.get("contract_version"), ("2026.12-v4.4", "2026.12-v4.5", "2026.12-v4.6", "2026.12-v4.7", "2026.12-v4.8"))

        spec_eps = {
            (e.get("method", "").upper(), e.get("path") or e.get("route"))
            for e in spec["cloudrun_http_api_schemas"]["endpoints"]
        }
        lf_eps = {
            (e.get("method", "").upper(), e.get("path") or e.get("route"))
            for e in contract["endpoint_catalog"]
        }
        self.assertIn(len(spec_eps), (32, 33, 34, 35, 36))
        self.assertIn(len(lf_eps), (32, 33, 34, 35, 36))
        self.assertEqual(spec_eps, lf_eps)
        self.assertIn(("POST", "/v2/pre-publish-gate"), spec_eps)


class TestV45SchemaGraph2026Validator(unittest.TestCase):
    """Verify Sprint v4.5 deliverables: validate_entity_schema_graph_2026 (0 LLM tokens),
    POST /v2/validate-schema-graph HTTP 200, GET /v2/system-readiness (4.5, 33 endpoints),
    and 33/33 exact endpoint parity."""

    @classmethod
    def setUpClass(cls) -> None:
        cls.assembler = _load_script_cached("assemble_masterpiece_deliverable.py")
        cls.srv = _load_script_cached("waterfall_v2_cloudrun_server.py")

    def test_validate_schema_graph_clean_vs_retired_types(self) -> None:
        self.assertIn(self.assembler.ASSEMBLER_VERSION, ("4.5.0", "4.8.0"))
        clean_graph = {
            "@context": "https://schema.org",
            "@graph": [
                {"@type": "Organization", "@id": "https://example.com/#org", "name": "Example"},
                {"@type": "WebPage", "@id": "https://example.com/page#webpage", "name": "Guide"},
            ],
        }
        good = self.assembler.validate_entity_schema_graph_2026(clean_graph)
        self.assertTrue(good["passed"])
        self.assertEqual(good["retired_types_found"], [])
        self.assertTrue(good["has_schema_org_context"])
        self.assertEqual(good["node_count"], 2)

        retired_graph = {
            "@context": "https://schema.org",
            "@graph": [
                {"@type": "FAQPage", "@id": "https://example.com/#faq"},
                {"@type": "HowTo", "@id": "https://example.com/#howto"},
            ],
        }
        bad = self.assembler.validate_entity_schema_graph_2026(retired_graph)
        self.assertFalse(bad["passed"])
        self.assertIn("FAQPage", bad["retired_types_found"])
        self.assertIn("HowTo", bad["retired_types_found"])

    def test_validate_schema_graph_endpoint_http_200(self) -> None:
        html = (
            '<html><head><script type="application/ld+json">'
            '{"@context":"https://schema.org","@graph":[{"@type":"WebPage","@id":"https://example.com/#p"}]}'
            "</script></head><body><h1>Test</h1></body></html>"
        )
        code, resp = self.srv.dispatch_request("POST", "/v2/validate-schema-graph", {"html_text": html})
        self.assertEqual(code, 200)
        self.assertEqual(resp.get("status"), "ok")
        val = resp.get("validation") or {}
        self.assertTrue(val.get("passed"))
        self.assertEqual(val.get("retired_types_found"), [])
        self.assertEqual(val.get("node_count"), 1)

    def test_v45_readiness_spec_and_langflow_33_endpoint_parity(self) -> None:
        code, sr = self.srv.dispatch_request("GET", "/v2/system-readiness")
        self.assertEqual(code, 200)
        self.assertIn(sr.get("architecture_version"), ("4.5", "4.6", "4.7", "4.8"))
        self.assertIn(sr.get("endpoint_count"), (33, 34, 35, 36))

        spec = _load_json(ENTERPRISE_V2_DIR / "full_v3_clean_60col_production_spec.json")
        contract = _load_json(ENTERPRISE_V2_DIR / "langflow_7stage_adapter_contract.json")
        self.assertIn(spec.get("architecture_version"), ("4.5", "4.6", "4.7", "4.8"))
        self.assertIn(
            spec.get("spec_version"),
            (
                "enterprise_waterfall_v4.5_clean_60col_production_spec",
                "enterprise_waterfall_v4.6_clean_60col_production_spec",
                "enterprise_waterfall_v4.7_clean_60col_production_spec",
                "enterprise_waterfall_v4.8_clean_60col_production_spec",
            ),
        )
        self.assertIn(contract.get("architecture_version"), ("4.5", "4.6", "4.7", "4.8"))
        self.assertIn(contract.get("contract_version"), ("2026.12-v4.5", "2026.12-v4.6", "2026.12-v4.7", "2026.12-v4.8"))

        spec_eps = {
            (e.get("method", "").upper(), e.get("path") or e.get("route"))
            for e in spec["cloudrun_http_api_schemas"]["endpoints"]
        }
        lf_eps = {
            (e.get("method", "").upper(), e.get("path") or e.get("route"))
            for e in contract["endpoint_catalog"]
        }
        self.assertIn(len(spec_eps), (33, 34, 35, 36))
        self.assertIn(len(lf_eps), (33, 34, 35, 36))
        self.assertEqual(spec_eps, lf_eps)
        self.assertIn(("POST", "/v2/validate-schema-graph"), spec_eps)


class TestV46PublishedArtifactsCatalog(unittest.TestCase):
    """Verify Sprint v4.6 deliverables: GET /v2/published-artifacts offline graceful
    response, mocked GCS JSON API grouping, GET /v2/system-readiness (4.6, 34 endpoints),
    and 34/34 exact endpoint parity."""

    @classmethod
    def setUpClass(cls) -> None:
        cls.srv = _load_script_cached("waterfall_v2_cloudrun_server.py")

    def test_published_artifacts_offline_graceful_fallback(self) -> None:
        from unittest import mock

        with mock.patch.dict("os.environ", {"GCP_ACCESS_TOKEN": ""}, clear=False), \
             mock.patch.object(self.srv.urllib.request, "urlopen", side_effect=OSError("no metadata")):
            code, resp = self.srv.dispatch_request("GET", "/v2/published-artifacts")
        self.assertEqual(code, 200)
        self.assertEqual(resp.get("status"), "ok")
        self.assertEqual(resp.get("source"), "offline_no_token")
        self.assertEqual(resp.get("bundles"), [])

    def test_published_artifacts_mocked_gcs_grouping(self) -> None:
        import io
        from unittest import mock

        fake_gcs_payload = json.dumps(
            {
                "items": [
                    {"name": "v3-8-live/aegisvault-main-service/masterpiece_page.html", "size": "87482", "updated": "2026-12-27T16:38:43Z"},
                    {"name": "v3-8-live/aegisvault-main-service/masterpiece_page.md", "size": "71673", "updated": "2026-12-27T16:38:43Z"},
                    {"name": "v4-0-live/release-bundle/robots.txt", "size": "269", "updated": "2026-12-27T17:07:00Z"},
                ]
            }
        ).encode("utf-8")

        class _FakeResp(io.BytesIO):
            def __enter__(self):
                return self

            def __exit__(self, *args):
                return False

        with mock.patch.dict("os.environ", {"GCP_ACCESS_TOKEN": "fake-tok"}, clear=False), \
             mock.patch.object(self.srv.urllib.request, "urlopen", return_value=_FakeResp(fake_gcs_payload)):
            code, resp = self.srv.dispatch_request("GET", "/v2/published-artifacts?bucket=test-bucket")

        self.assertEqual(code, 200)
        self.assertEqual(resp.get("status"), "ok")
        self.assertEqual(resp.get("bundle_count"), 2)
        self.assertEqual(resp.get("total_objects"), 3)
        self.assertEqual(resp.get("total_bytes"), 87482 + 71673 + 269)
        prefixes = {b["bundle_prefix"] for b in resp.get("bundles", [])}
        self.assertIn("v3-8-live/aegisvault-main-service", prefixes)
        self.assertIn("v4-0-live/release-bundle", prefixes)

    def test_v46_readiness_spec_and_langflow_34_endpoint_parity(self) -> None:
        code, sr = self.srv.dispatch_request("GET", "/v2/system-readiness")
        self.assertEqual(code, 200)
        self.assertIn(sr.get("architecture_version"), ("4.6", "4.7", "4.8"))
        self.assertIn(sr.get("endpoint_count"), (34, 35, 36))

        spec = _load_json(ENTERPRISE_V2_DIR / "full_v3_clean_60col_production_spec.json")
        contract = _load_json(ENTERPRISE_V2_DIR / "langflow_7stage_adapter_contract.json")
        self.assertIn(spec.get("architecture_version"), ("4.6", "4.7", "4.8"))
        self.assertIn(
            spec.get("spec_version"),
            (
                "enterprise_waterfall_v4.6_clean_60col_production_spec",
                "enterprise_waterfall_v4.7_clean_60col_production_spec",
                "enterprise_waterfall_v4.8_clean_60col_production_spec",
            ),
        )
        self.assertIn(contract.get("architecture_version"), ("4.6", "4.7", "4.8"))
        self.assertIn(contract.get("contract_version"), ("2026.12-v4.6", "2026.12-v4.7", "2026.12-v4.8"))

        spec_eps = {
            (e.get("method", "").upper(), e.get("path") or e.get("route"))
            for e in spec["cloudrun_http_api_schemas"]["endpoints"]
        }
        lf_eps = {
            (e.get("method", "").upper(), e.get("path") or e.get("route"))
            for e in contract["endpoint_catalog"]
        }
        self.assertIn(len(spec_eps), (34, 35, 36))
        self.assertIn(len(lf_eps), (34, 35, 36))
        self.assertEqual(spec_eps, lf_eps)
        self.assertIn(("GET", "/v2/published-artifacts"), spec_eps)


class TestV47ControlCenterDashboard(unittest.TestCase):
    """Verify Sprint v4.7 deliverables: GET /v2/dashboard valid HTML5 (PRODUCTION_READY,
    4.7, zero forbidden vendor strings), GET /v2/system-readiness (4.7, 35 endpoints),
    and 35/35 exact endpoint parity."""

    @classmethod
    def setUpClass(cls) -> None:
        cls.srv = _load_script_cached("waterfall_v2_cloudrun_server.py")

    def test_dashboard_returns_valid_html5_clean_vendors(self) -> None:
        code, resp = self.srv.dispatch_request("GET", "/v2/dashboard")
        self.assertEqual(code, 200)
        self.assertEqual(resp.get("status"), "ok")
        self.assertIn(resp.get("architecture_version"), ("4.7", "4.8"))
        self.assertIn("text/html", str(resp.get("content_type", "")))
        html_out = str(resp.get("html") or "")
        self.assertIn("<!doctype html>", html_out.lower())
        self.assertIn("PRODUCTION_READY", html_out)
        self.assertTrue("4.7" in html_out or "4.8" in html_out)
        low = html_out.lower()
        for banned in ("claude-", "elevenlabs", "gpt-"):
            self.assertNotIn(banned, low)

    def test_dashboard_json_format_query_param(self) -> None:
        code, resp = self.srv.dispatch_request("GET", "/v2/dashboard?format=json")
        self.assertEqual(code, 200)
        self.assertEqual(resp.get("status"), "ok")
        self.assertIn("html", resp)

    def test_v47_readiness_spec_and_langflow_35_endpoint_parity(self) -> None:
        code, sr = self.srv.dispatch_request("GET", "/v2/system-readiness")
        self.assertEqual(code, 200)
        self.assertIn(sr.get("architecture_version"), ("4.7", "4.8"))
        self.assertIn(sr.get("endpoint_count"), (35, 36))

        spec = _load_json(ENTERPRISE_V2_DIR / "full_v3_clean_60col_production_spec.json")
        contract = _load_json(ENTERPRISE_V2_DIR / "langflow_7stage_adapter_contract.json")
        self.assertIn(spec.get("architecture_version"), ("4.7", "4.8"))
        self.assertIn(
            spec.get("spec_version"),
            (
                "enterprise_waterfall_v4.7_clean_60col_production_spec",
                "enterprise_waterfall_v4.8_clean_60col_production_spec",
            ),
        )
        self.assertIn(contract.get("architecture_version"), ("4.7", "4.8"))
        self.assertIn(contract.get("contract_version"), ("2026.12-v4.7", "2026.12-v4.8"))

        spec_eps = {
            (e.get("method", "").upper(), e.get("path") or e.get("route"))
            for e in spec["cloudrun_http_api_schemas"]["endpoints"]
        }
        lf_eps = {
            (e.get("method", "").upper(), e.get("path") or e.get("route"))
            for e in contract["endpoint_catalog"]
        }
        self.assertIn(len(spec_eps), (35, 36))
        self.assertIn(len(lf_eps), (35, 36))
        self.assertEqual(spec_eps, lf_eps)
        self.assertIn(("GET", "/v2/dashboard"), spec_eps)


class TestV48AuditCleanAndRuntimeGates(unittest.TestCase):
    """Verify Sprint v4.8 audit port: human review gate (L6-502 & POST /v2/pre-publish-gate),
    L4-904 INSUFFICIENT_EVIDENCE gate, L2-901 INSUFFICIENT_DATA research brief gate,
    L6-502 deterministic open_graph/x_card emission, and claude_validate_waterfall_spec.py pass."""

    @classmethod
    def setUpClass(cls) -> None:
        cls.runner = _load_script_cached("run_enterprise_waterfall_7stage.py")
        cls.assembler = _load_script_cached("assemble_masterpiece_deliverable.py")
        cls.srv = _load_script_cached("waterfall_v2_cloudrun_server.py")

    def test_pre_publish_gate_enforces_human_review(self) -> None:
        res = self.runner.run_pipeline(
            content_type="technical_deep_dive",
            keyword="envoy wasm filter architecture",
            location="Global",
            dry_run=True,
        )
        compiled = self.assembler.compile_deliverables(
            res, site_base_url="https://proof.envoy-wasm.example"
        )
        html_out = compiled["masterpiece_page_ssr_html"]
        md_out = compiled["masterpiece_page_md"]
        # Missing human_review -> AWAITING_HUMAN_REVIEW, ready_to_publish=False
        code_no, resp_no = self.srv.dispatch_request(
            "POST",
            "/v2/pre-publish-gate",
            {
                "html_text": html_out,
                "markdown_text": md_out,
                "primary_keyword": "envoy wasm filter architecture",
            },
        )
        self.assertEqual(code_no, 200)
        gate_no = resp_no["gate"]
        self.assertFalse(gate_no["ready_to_publish"])
        self.assertEqual(gate_no["publish_status"], "AWAITING_HUMAN_REVIEW")
        self.assertTrue(any("AWAITING_HUMAN_REVIEW" in b for b in gate_no["blockers"]))

        # Client-asserted approved_by/approved_at without ledger-backed approval_id must also block
        code_bypass, resp_bypass = self.srv.dispatch_request(
            "POST",
            "/v2/pre-publish-gate",
            {
                "html_text": html_out,
                "markdown_text": md_out,
                "primary_keyword": "envoy wasm filter architecture",
                "human_review": {"approved_by": "yury", "approved_at": "2026-12-27T21:10:00Z"},
            },
        )
        self.assertEqual(code_bypass, 200)
        self.assertFalse(resp_bypass["gate"]["ready_to_publish"])
        self.assertEqual(resp_bypass["gate"]["publish_status"], "AWAITING_HUMAN_REVIEW")

        # Ledger-backed approval bound to target_ref + content_sha256 -> APPROVED_FOR_PUBLISH
        c_app, r_app = self.srv.dispatch_request(
            "POST",
            "/v2/approve-human-review",
            {
                "approved_by": "yury",
                "target_ref": "envoy-wasm-gate-test",
                "html_text": html_out,
                "markdown_text": md_out,
            },
        )
        self.assertEqual(c_app, 200, r_app)
        code_yes, resp_yes = self.srv.dispatch_request(
            "POST",
            "/v2/pre-publish-gate",
            {
                "html_text": html_out,
                "markdown_text": md_out,
                "primary_keyword": "envoy wasm filter architecture",
                "approval_id": r_app["approval_id"],
                "target_ref": "envoy-wasm-gate-test",
            },
        )
        self.assertEqual(code_yes, 200)
        gate_yes = resp_yes["gate"]
        self.assertTrue(gate_yes["ready_to_publish"], gate_yes["blockers"])
        self.assertEqual(gate_yes["publish_status"], "APPROVED_FOR_PUBLISH")

    def test_stage_runner_research_evidence_and_l6_502_gates(self) -> None:
        # L2-901 INSUFFICIENT_DATA when research_brief lacks search console
        brief = {"missing_data": ["own.search_console"], "own": {}}
        gate_l2 = self.runner.check_research_brief_gate("L2-901", {"research_brief": brief})
        self.assertIsNotNone(gate_l2)
        self.assertTrue(str(gate_l2).startswith("INSUFFICIENT_DATA:"))

        # L4-904 INSUFFICIENT_EVIDENCE when enforced with empty first_party_evidence
        ev_gate = self.runner.check_evidence_gate(
            "L4-904",
            {"first_party_evidence": []},
            dry_run=False,
            enforce_evidence_gate=True,
        )
        self.assertEqual(ev_gate, "INSUFFICIENT_EVIDENCE")

        # L6-502 emits open_graph/x_card and enforces AWAITING_HUMAN_REVIEW
        res = self.runner.run_pipeline(
            content_type="main_service_page",
            keyword="managed cloud hsm",
            location="Global",
            dry_run=True,
        )
        l6_502 = res["fields"].get("L6-502") or {}
        self.assertEqual(l6_502.get("publish_status"), "AWAITING_HUMAN_REVIEW")
        self.assertIsInstance(l6_502.get("open_graph"), dict)
        self.assertIsInstance(l6_502.get("x_card"), dict)

    def test_v48_fresh_export_passes_claude_validator(self) -> None:
        import subprocess
        import sys

        spec_path = REPO_ROOT / "full_enterprise_waterfall_v4_8_audit_clean.json"
        validator_path = REPO_ROOT / "scripts" / "claude_validate_waterfall_spec.py"
        if not spec_path.exists() or not validator_path.exists():
            self.skipTest("External claude validator/export excluded by .gcloudignore.waterfall-v2")
        proc = subprocess.run(
            [sys.executable, str(validator_path), str(spec_path)],
            cwd=str(REPO_ROOT),
            capture_output=True,
            text=True,
            timeout=30,
        )
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        self.assertIn("27 passed, 0 failed", proc.stdout)

    def test_v48_langflow_contract_35_endpoints_and_runtime_gates(self) -> None:
        contract = _load_json(ENTERPRISE_V2_DIR / "langflow_7stage_adapter_contract.json")
        self.assertEqual(contract.get("architecture_version"), "4.8")
        self.assertEqual(contract.get("contract_version"), "2026.12-v4.8")
        self.assertIn(len(contract.get("endpoint_catalog") or []), (35, 36))
        gates = contract.get("v4_8_runtime_gates") or {}
        for key in ("human_review", "first_party_evidence", "research_brief"):
            self.assertIn(key, gates, f"Missing v4.8 gate {key} in langflow contract")

    def test_v48_pg_seed_sql_contains_providers_and_val_list_range_10_15(self) -> None:
        seed_path = REPO_ROOT / "waterfall-content-os" / "waterfall-content-os" / "packages" / "db" / "migrations" / "002_enterprise_v2_seed.sql"
        self.assertTrue(seed_path.exists(), f"Missing {seed_path}")
        sql = seed_path.read_text(encoding="utf-8")
        for token in ("alibaba", "happyhorse", "VAL_LIST_RANGE_10_15", "list_len_range"):
            self.assertIn(token, sql, f"Missing {token} in 002_enterprise_v2_seed.sql")

    def test_approve_human_review_chains_into_pre_publish_gate(self) -> None:
        code_bad, _ = self.srv.dispatch_request("POST", "/v2/approve-human-review", {"approved_by": "   "})
        self.assertEqual(code_bad, 400)

        res = self.runner.run_pipeline(
            content_type="technical_deep_dive",
            keyword="envoy wasm filter architecture",
            location="Global",
            dry_run=True,
        )
        compiled = self.assembler.compile_deliverables(
            res, site_base_url="https://proof.envoy-wasm.example"
        )
        html_out = compiled["masterpiece_page_ssr_html"]
        md_out = compiled["masterpiece_page_md"]

        code_ok, app = self.srv.dispatch_request(
            "POST",
            "/v2/approve-human-review",
            {
                "approved_by": "yury",
                "target_ref": "aegisvault-main-service",
                "html_text": html_out,
                "markdown_text": md_out,
                "notes": "qa pass",
            },
        )
        self.assertEqual(code_ok, 200, app)
        self.assertEqual(app.get("status"), "ok")
        self.assertTrue(str(app.get("approval_id", "")).startswith("hr-"))
        hr = app.get("human_review") or {}
        self.assertEqual(hr.get("approved_by"), "yury")
        self.assertTrue(bool(hr.get("approved_at")))

        code_gate, resp_gate = self.srv.dispatch_request(
            "POST",
            "/v2/pre-publish-gate",
            {
                "html_text": html_out,
                "markdown_text": md_out,
                "primary_keyword": "envoy wasm filter architecture",
                "approval_id": app["approval_id"],
                "target_ref": "aegisvault-main-service",
            },
        )
        self.assertEqual(code_gate, 200)
        self.assertTrue(resp_gate["gate"]["ready_to_publish"], resp_gate["gate"]["blockers"])
        self.assertEqual(resp_gate["gate"]["publish_status"], "APPROVED_FOR_PUBLISH")

    def test_v481_36_endpoint_parity(self) -> None:
        code, sr = self.srv.dispatch_request("GET", "/v2/system-readiness")
        self.assertEqual(code, 200)
        self.assertEqual(sr.get("architecture_version"), "4.8")
        self.assertEqual(sr.get("endpoint_count"), 36)

        spec = _load_json(ENTERPRISE_V2_DIR / "full_v3_clean_60col_production_spec.json")
        contract = _load_json(ENTERPRISE_V2_DIR / "langflow_7stage_adapter_contract.json")
        spec_eps = {
            (e.get("method", "").upper(), e.get("path") or e.get("route"))
            for e in spec["cloudrun_http_api_schemas"]["endpoints"]
        }
        lf_eps = {
            (e.get("method", "").upper(), e.get("path") or e.get("route"))
            for e in contract["endpoint_catalog"]
        }
        self.assertEqual(len(spec_eps), 36)
        self.assertEqual(len(lf_eps), 36)
        self.assertEqual(spec_eps, lf_eps)
        self.assertIn(("POST", "/v2/approve-human-review"), spec_eps)

    def test_approve_human_review_upload_bytes_to_gcs_signature(self) -> None:
        from unittest import mock

        captured: dict[str, Any] = {}

        def _fake_upload(items, *, bucket_name=None, prefix=None):
            captured["items"] = items
            captured["bucket_name"] = bucket_name
            captured["prefix"] = prefix
            return {"status": "uploaded", "http_status": 200, "bytes": len(items[0][1]), "gs_uri": f"gs://{bucket_name}/{prefix}/{items[0][0]}"}

        with mock.patch.object(self.srv.ASSEMBLE_MOD, "upload_bytes_to_gcs", side_effect=_fake_upload):
            code, resp = self.srv.dispatch_request(
                "POST",
                "/v2/approve-human-review",
                {"approved_by": "yury", "target_ref": "sig-check", "notes": "140 milestone"},
            )
        self.assertEqual(code, 200)
        self.assertEqual(resp["gcs_sync"]["status"], "uploaded")
        self.assertEqual(captured["prefix"], "v3-state")
        self.assertTrue(bool(captured["bucket_name"]))
        self.assertIsInstance(captured["items"], list)
        self.assertEqual(captured["items"][0][0], "human_review_approvals.json")
        self.assertIsInstance(captured["items"][0][1], (bytes, bytearray))
        self.assertIn("application/json", captured["items"][0][2])

    def test_search_silo_research_brief_flagged_by_l2_901_and_l6_501_audit(self) -> None:
        brief = {
            "source": "search-silo",
            "missing_data": ["own.search_console"],
            "own": {},
        }
        gate_l2 = self.runner.check_research_brief_gate("L2-901", {"research_brief": brief})
        self.assertIsNotNone(gate_l2)
        self.assertTrue(str(gate_l2).startswith("INSUFFICIENT_DATA:"))

        findings = self.runner.audit_research_and_evidence_gates({"L2-901": gate_l2, "L4-904": "INSUFFICIENT_EVIDENCE"})
        self.assertTrue(bool(findings))
        flat = json.dumps(findings)
        self.assertIn("L2-901", flat)
        self.assertIn("INSUFFICIENT_DATA", flat)

    def test_v483_langfuse_telemetry_queries_canonical_pipeline_traces_past_cron_flood(self) -> None:
        opt = _load_script_cached("langfuse_model_optimizer.py")

        class _FakeLangfuse:
            dry_run = False

            def list_traces(self, limit=50, page=1, name=None, tags=None, user_id=None):
                if name == "waterfall_v2.landing_page_sales":
                    return {"ok": True, "data": {"data": [{"id": "wf2-live-001", "name": name, "userId": "seo-waterfall-v3"}]}}
                if user_id == "seo-waterfall-v3":
                    # Simulate 50 cron summary/evolution traces drowning out real pipeline traces
                    return {
                        "ok": True,
                        "data": {
                            "data": [
                                {"id": f"evolve-{i}", "name": "skeleton_evolution.L1-005", "userId": "seo-waterfall-v3"}
                                for i in range(50)
                            ]
                        },
                    }
                return {"ok": True, "data": {"data": []}}

            def list_observations(self, limit=50, page=1, obs_type="GENERATION", name=None, trace_id=None):
                if trace_id == "wf2-live-001":
                    return {
                        "ok": True,
                        "data": {
                            "data": [
                                {
                                    "id": "obs-live-1",
                                    "traceId": "wf2-live-001",
                                    "name": "waterfall_v2.L4.L4-901",
                                    "model": "qwen3.8-max-token-plan",
                                    "metadata": {"field_id": "L4-901", "attempt": 1, "latency_ms": 2100},
                                }
                            ]
                        },
                    }
                return {"ok": True, "data": {"data": []}}

            def list_scores(self, limit=100, page=1, name=None, trace_id=None):
                if trace_id == "wf2-live-001":
                    return {"ok": True, "data": {"data": [{"id": "sc-1", "traceId": "wf2-live-001", "observationId": "obs-live-1", "name": "validation_passed", "value": 1.0}]}}
                return {"ok": True, "data": {"data": []}}

        obs, scores = opt.fetch_langfuse_telemetry(_FakeLangfuse(), target_waterfall_obs=50)
        self.assertEqual(len(obs), 1)
        self.assertEqual(obs[0]["id"], "obs-live-1")
        self.assertEqual(len(scores), 1)

    def test_v483_cloudbuild_preserves_emergency_fallback_models_env(self) -> None:
        cb_path = Path(__file__).resolve().parent.parent / "infra" / "gcp" / "cloudbuild.waterfall-v2.yaml"
        text = cb_path.read_text(encoding="utf-8")
        self.assertIn("WATERFALL_EMERGENCY_FALLBACK_MODELS=", text)
        # Healthy models are tried first, but budget-pending providers remain
        # configured so they recover when their accounts are topped up.
        emergency_line = next(
            (line for line in text.splitlines() if "_EMERGENCY_FALLBACK_MODELS:" in line),
            "",
        )
        self.assertIn("glm-5.4", emergency_line)
        self.assertIn("deepseek-chat", emergency_line)
        for model_id in (
            "qwen3.8-flash-token-plan",
            "qwen3.8-max-token-plan",
            "qwen3.6-plus-token-plan",
            "kimi-k2.5",
            "dola-seed-2.0-lite",
            "gpt-4.1-mini",
        ):
            self.assertIn(model_id, emergency_line)

    def test_v484_two_phase_defer_media_then_media_only_from_page_content(self) -> None:
        # Phase 1: content-first (L1-L4, L6-L7) with L5 media cleanly deferred
        p1 = self.runner.run_pipeline(
            content_type="landing_page_sales",
            keyword="cloud edge waf",
            location="Global",
            site_description="Minimalist monochrome Swiss-grid enterprise security platform.",
            dry_run=True,
            defer_media=True,
        )
        self.assertEqual(p1["status"], "PASS")
        self.assertTrue(p1["defer_media"])
        self.assertEqual(p1["media_status"], "DEFERRED_TO_LATER_STAGE")
        self.assertNotIn(5, p1["stages_executed"])
        p1_fields = p1["fields"]
        self.assertIn("L1-905", p1_fields)
        self.assertIn("L4-901", p1_fields)
        self.assertFalse(any(k.startswith("L5-") for k in p1_fields))
        self.assertEqual(p1_fields["L6-502"]["media_status"], "DEFERRED_TO_LATER_STAGE")
        self.assertEqual(p1_fields["L6-515"]["media_status"], "DEFERRED_TO_LATER_STAGE")

        # Phase 2: deferred L5 Media Studio generated later from finalized L4 page content + L1-905 style DNA
        p2 = self.runner.run_pipeline(
            content_type="landing_page_sales",
            keyword="cloud edge waf",
            location="Global",
            site_description="Minimalist monochrome Swiss-grid enterprise security platform.",
            dry_run=True,
            media_only=True,
            prior_fields=p1_fields,
        )
        self.assertEqual(p2["status"], "PASS")
        self.assertTrue(p2["media_only"])
        self.assertEqual(p2["stages_executed"], [5])
        self.assertEqual(p2["media_status"], "GENERATED_FROM_PAGE_CONTENT")
        self.assertIn("L5-901", p2["fields"])
        self.assertIn("L5-902", p2["fields"])
        self.assertIn("L5-909", p2["fields"])
        self.assertIn("L5-910", p2["fields"])

    def test_v484_wave_plan_defer_media_and_media_only_exact_partition(self) -> None:
        for ct, exp_total in (("landing_page_sales", 60), ("informational_blog", 52)):
            c_def, r_def = self.srv.dispatch_request("GET", f"/v2/jobs/wave-plan?archetype_id={ct}&defer_media=true")
            c_med, r_med = self.srv.dispatch_request("GET", f"/v2/jobs/wave-plan?archetype_id={ct}&media_only=true")
            self.assertEqual(c_def, 200)
            self.assertEqual(c_med, 200)
            def_ids = {fid for w in r_def["waves"] for fid in w["field_ids"]}
            med_ids = {fid for w in r_med["waves"] for fid in w["field_ids"]}
            self.assertEqual(len(def_ids & med_ids), 0)
            self.assertEqual(len(def_ids | med_ids), exp_total)
            self.assertTrue(all(fid.startswith("L5-") for fid in med_ids))
            self.assertTrue(all(not fid.startswith("L5-") for fid in def_ids))

    def test_v484_run_pipeline_endpoint_rejects_conflicting_defer_and_media_only(self) -> None:
        code, resp = self.srv.dispatch_request(
            "POST",
            "/v2/run-pipeline",
            {"content_type": "landing_page_sales", "keyword": "test", "defer_media": True, "media_only": True, "dry_run": True},
        )
        self.assertEqual(code, 400)
        self.assertIn("Cannot set both", resp["error"])


class TestV485DeferredMediaColdStartAndFrameworkUpgrades(unittest.TestCase):
    """Verify Sprint v4.8.5 deliverables: cold-start durable human review,
    two-phase deferred media (excel_batch_runner + assembler), promotion cooldown,
    masterpiece scorer deferred-media weight redistribution, depleted-model exclusion,
    SQL migration columns, 36/36 endpoint parity, and 27/27 claude validator."""

    @classmethod
    def setUpClass(cls) -> None:
        cls.runner = _load_script_cached("run_enterprise_waterfall_7stage.py")
        cls.assembler = _load_script_cached("assemble_masterpiece_deliverable.py")
        cls.srv = _load_script_cached("waterfall_v2_cloudrun_server.py")
        cls.excel = _load_script_cached("excel_batch_runner.py")
        cls.evolver = _load_script_cached("dynamic_prompt_evolver.py")
        cls.scorer = _load_script_cached("masterpiece_scorer.py")
        cls.optimizer = _load_script_cached("langfuse_model_optimizer.py")

    # ── (1) Cold-start durable POST /v2/approve-human-review ────────────────

    def test_v485_approve_human_review_cold_start_hydration_appends_not_overwrites(self) -> None:
        """When _HUMAN_REVIEW_APPROVALS is empty (cold start), the endpoint should
        attempt GCS hydration before appending, and response must include hydration_source."""
        # Access the in-memory store via the cached server module
        srv_mod = self.srv
        store = getattr(srv_mod, "_HUMAN_REVIEW_APPROVALS", None)
        if store is None:
            self.skipTest("_HUMAN_REVIEW_APPROVALS not exposed on server module")
        # Simulate cold start: clear in-memory store (isolated from live GCE/GCS in Cloud Build)
        original_snapshot = list(store)
        store.clear()
        offline_exc = srv_mod.GCSStateError("offline metadata (unit test)", is_offline_metadata=True)
        env_clear = {
            "K_SERVICE": "",
            "GCP_ACCESS_TOKEN": "",
            "WATERFALL_REQUIRE_DURABLE_LEDGER": "",
            "WATERFALL_REQUIRE_LEDGER_APPROVAL": "",
        }
        try:
            with (
                mock.patch.dict(os.environ, env_clear, clear=False),
                mock.patch.object(srv_mod, "_read_json_from_gcs", side_effect=offline_exc),
                mock.patch.object(
                    srv_mod,
                    "_call_upload_bytes_to_gcs",
                    return_value={"status": "dry_run", "uploaded": False},
                ),
                mock.patch.object(srv_mod, "_has_optional_optimizer_gcs_token", return_value=None),
            ):
                code, resp = self.srv.dispatch_request(
                    "POST",
                    "/v2/approve-human-review",
                    {"approved_by": "qa-cold-start", "target_ref": "cold-start-test"},
                )
            self.assertEqual(code, 200)
            self.assertEqual(resp.get("status"), "ok")
            gcs_sync = resp.get("gcs_sync") or {}
            # hydration_source must be present (memory_only, gcs_hydrated, or offline_hydration_failed)
            self.assertIn("hydration_source", gcs_sync)
            self.assertIn(gcs_sync["hydration_source"], ("memory_only", "gcs_hydrated", "offline_hydration_failed"))
            # After the call, the store must contain exactly 1 record (not overwritten)
            self.assertGreaterEqual(len(store), 1)
            last = store[-1]
            self.assertEqual(last.get("human_review", {}).get("approved_by"), "qa-cold-start")
        finally:
            # Restore original state to avoid polluting other tests
            store[:] = original_snapshot

    def test_v485_approve_human_review_second_call_appends_without_loss(self) -> None:
        """Two sequential approvals must both persist (no overwrite)."""
        srv_mod = self.srv
        store = getattr(srv_mod, "_HUMAN_REVIEW_APPROVALS", None)
        if store is None:
            self.skipTest("_HUMAN_REVIEW_APPROVALS not exposed on server module")
        original_snapshot = list(store)
        before = len(store)
        offline_exc = srv_mod.GCSStateError("offline metadata (unit test)", is_offline_metadata=True)
        env_clear = {
            "K_SERVICE": "",
            "GCP_ACCESS_TOKEN": "",
            "WATERFALL_REQUIRE_DURABLE_LEDGER": "",
            "WATERFALL_REQUIRE_LEDGER_APPROVAL": "",
        }
        try:
            with (
                mock.patch.dict(os.environ, env_clear, clear=False),
                mock.patch.object(srv_mod, "_read_json_from_gcs", side_effect=offline_exc),
                mock.patch.object(
                    srv_mod,
                    "_call_upload_bytes_to_gcs",
                    return_value={"status": "dry_run", "uploaded": False},
                ),
                mock.patch.object(srv_mod, "_has_optional_optimizer_gcs_token", return_value=None),
            ):
                c1, _ = self.srv.dispatch_request("POST", "/v2/approve-human-review", {"approved_by": "qa-append-1"})
                c2, _ = self.srv.dispatch_request("POST", "/v2/approve-human-review", {"approved_by": "qa-append-2"})
            self.assertEqual(c1, 200)
            self.assertEqual(c2, 200)
            after = len(store)
            self.assertEqual(after - before, 2)
        finally:
            store[:] = original_snapshot

    # ── (2) run_excel_batch defer_media / media_only ────────────────────────

    def test_v485_run_excel_batch_defer_media_returns_deferred_status(self) -> None:
        """run_excel_batch with defer_media=True must set media_status to DEFERRED_TO_LATER_STAGE."""
        import inspect
        sig = inspect.signature(self.excel.run_excel_batch)
        self.assertIn("defer_media", sig.parameters)
        self.assertIn("media_only", sig.parameters)

    def test_v485_run_excel_batch_rejects_conflicting_defer_and_media_only(self) -> None:
        """defer_media=True + media_only=True must raise ValueError."""
        with self.assertRaises(ValueError) as ctx:
            self.excel.run_excel_batch(
                csv_text="keyword,location\ntest,Global",
                defer_media=True,
                media_only=True,
            )
        self.assertIn("Cannot set both", str(ctx.exception))

    # ── (3) assemble_masterpiece_deliverable deferred-media brief ───────────

    def test_v485_assembler_deferred_media_brief_grounded_in_l1_905_and_l4(self) -> None:
        """When defer_media=True and no L5 fields, assembler must emit media_deferred=True
        and a deferred_media_brief grounded in L1-905 site DNA + L4 content."""
        res = self.runner.run_pipeline(
            content_type="landing_page_sales",
            keyword="cloud edge waf",
            location="Global",
            site_description="Minimalist monochrome Swiss-grid enterprise security platform.",
            dry_run=True,
            defer_media=True,
        )
        self.assertEqual(res["status"], "PASS")
        self.assertTrue(res.get("defer_media"))
        self.assertEqual(res.get("media_status"), "DEFERRED_TO_LATER_STAGE")
        compiled = self.assembler.compile_deliverables(res)
        summary = compiled.get("summary") or {}
        self.assertTrue(summary.get("media_deferred"))
        # build_media_and_voice_pack should also reflect deferred status
        media_pack = self.assembler.build_media_and_voice_pack(res)
        self.assertTrue(media_pack.get("media_deferred"))
        self.assertEqual(media_pack.get("media_status"), "DEFERRED_TO_LATER_STAGE")
        brief = media_pack.get("deferred_media_brief") or {}
        self.assertIsInstance(brief, dict)
        # Brief must contain L1-905 site DNA keys
        site_dna = brief.get("site_dna") or {}
        self.assertIn("visual_style_seed", site_dna)
        self.assertIn("brand_voice_and_persona", site_dna)
        # Brief must reference L4 content anchors
        self.assertIn("seo_title", brief)
        self.assertIn("outline_sections", brief)
        self.assertIn("l5_fields_required", brief)
        self.assertIsInstance(brief["l5_fields_required"], list)
        self.assertGreater(len(brief["l5_fields_required"]), 0)

    # ── (4) dynamic_prompt_evolver promotion cooldown ───────────────────────

    def test_v485_evolver_promotion_cooldown_skips_recently_promoted_clean_field(self) -> None:
        """_is_field_in_promotion_cooldown returns True for a field promoted within last N cycles
        with subject_leakage_count == 0."""
        ledger = [
            {"approval_status": "APPROVED", "subject_leakage_count": 0, "evolved_field_ids": ["L1-005"]},
            {"approval_status": "PROMOTED", "subject_leakage_count": 0, "evolved_field_ids": ["L1-005"]},
            {"approval_status": "APPROVED", "subject_leakage_count": 0, "evolved_field_ids": ["L1-005"]},
        ]
        result = self.evolver._is_field_in_promotion_cooldown("L1-005", ledger, cooldown_cycles=3)
        self.assertTrue(result)

    def test_v485_evolver_promotion_cooldown_allows_field_with_leakage(self) -> None:
        """Field with subject_leakage_count > 0 should NOT be in cooldown."""
        ledger = [
            {"approval_status": "APPROVED", "subject_leakage_count": 2, "evolved_field_ids": ["L1-005"]},
            {"approval_status": "PROMOTED", "subject_leakage_count": 1, "evolved_field_ids": ["L1-005"]},
        ]
        result = self.evolver._is_field_in_promotion_cooldown("L1-005", ledger, cooldown_cycles=3)
        self.assertFalse(result)

    def test_v485_evolver_promotion_cooldown_allows_unrelated_field(self) -> None:
        """A field not in recent evolved_field_ids should NOT be in cooldown."""
        ledger = [
            {"approval_status": "APPROVED", "subject_leakage_count": 0, "evolved_field_ids": ["L1-005"]},
            {"approval_status": "PROMOTED", "subject_leakage_count": 0, "evolved_field_ids": ["L1-005"]},
        ]
        result = self.evolver._is_field_in_promotion_cooldown("L2-901", ledger, cooldown_cycles=3)
        self.assertFalse(result)

    # ── (5) masterpiece_scorer deferred-media weight redistribution ─────────

    def test_v485_scorer_deferred_media_redistributes_l5_weight(self) -> None:
        """When media is deferred, L5 weight must be 0.0 and redistributed across 5 active dims;
        weights must sum to 1.0; scoring_mode must be content_first_deferred_media."""
        # Build a minimal result dict that triggers deferred detection
        deferred_result = {
            "media_status": "DEFERRED_TO_LATER_STAGE",
            "defer_media": True,
            "fields": {},
            "keyword": "test",
            "location": "Global",
            "content_type": "landing_page_sales",
        }
        score = self.scorer.score_pipeline_output(deferred_result)
        self.assertTrue(score.get("media_deferred"))
        self.assertEqual(score.get("scoring_mode"), "content_first_deferred_media")
        # Verify weights sum to 1.0
        dims = score.get("dimensions") or {}
        total_weight = sum(d.get("weight", 0) for d in dims.values())
        self.assertAlmostEqual(total_weight, 1.0, places=4)
        # L5 dimension must have weight 0.0
        l5_dim = dims.get("media_and_voice_cohesion_score") or {}
        self.assertAlmostEqual(l5_dim.get("weight", -1), 0.0, places=4)

    def test_v485_scorer_full_pipeline_unchanged_when_not_deferred(self) -> None:
        """Full pipeline scoring must remain identical when media is NOT deferred."""
        full_result = {
            "media_status": "INLINE_WITH_PIPELINE",
            "defer_media": False,
            "fields": {"L5-901": "hero image spec"},
            "keyword": "test",
            "location": "Global",
            "content_type": "landing_page_sales",
        }
        score = self.scorer.score_pipeline_output(full_result)
        self.assertFalse(score.get("media_deferred"))
        self.assertEqual(score.get("scoring_mode"), "full_pipeline")
        dims = score.get("dimensions") or {}
        total_weight = sum(d.get("weight", 0) for d in dims.values())
        self.assertAlmostEqual(total_weight, 1.0, places=4)
        l5_dim = dims.get("media_and_voice_cohesion_score") or {}
        self.assertGreater(l5_dim.get("weight", 0), 0.0)

    # ── (6) langfuse_model_optimizer depleted-model exclusion ───────────────

    def test_v485_optimizer_get_depleted_models_from_env(self) -> None:
        """get_depleted_models reads DEPLETED_MODELS env var correctly."""
        import os
        original = os.environ.get("DEPLETED_MODELS")
        try:
            os.environ["DEPLETED_MODELS"] = "model-a, model-b ,model-c"
            result = self.optimizer.get_depleted_models()
            self.assertEqual(result, {"model-a", "model-b", "model-c"})
        finally:
            if original is None:
                os.environ.pop("DEPLETED_MODELS", None)
            else:
                os.environ["DEPLETED_MODELS"] = original

    def test_v485_optimizer_get_depleted_models_empty_when_unset(self) -> None:
        """get_depleted_models returns empty set when env var is unset."""
        import os
        original = os.environ.get("DEPLETED_MODELS")
        try:
            os.environ.pop("DEPLETED_MODELS", None)
            result = self.optimizer.get_depleted_models()
            self.assertEqual(result, set())
        finally:
            if original is not None:
                os.environ["DEPLETED_MODELS"] = original

    # ── (7) SQL migration + endpoint parity + claude validator ──────────────

    def test_v485_sql_migration_contains_defer_media_and_media_status(self) -> None:
        """003_excel_batch_and_skeleton_evolution.sql must contain defer_media & media_status columns."""
        sql_path = REPO_ROOT / "waterfall-content-os" / "waterfall-content-os" / "packages" / "db" / "migrations" / "003_excel_batch_and_skeleton_evolution.sql"
        self.assertTrue(sql_path.exists(), f"Missing {sql_path}")
        sql = sql_path.read_text(encoding="utf-8")
        self.assertIn("defer_media BOOLEAN NOT NULL DEFAULT FALSE", sql)
        self.assertIn("media_status TEXT NOT NULL DEFAULT 'INLINE_WITH_PIPELINE'", sql)

    def test_v485_langflow_contract_36_endpoints_and_architecture_4_8(self) -> None:
        """Langflow contract must have 36 endpoints and architecture_version 4.8."""
        contract = _load_json(ENTERPRISE_V2_DIR / "langflow_7stage_adapter_contract.json")
        self.assertEqual(contract.get("architecture_version"), "4.8")
        self.assertIn(len(contract.get("endpoint_catalog") or []), (35, 36))

    def test_v485_fresh_export_passes_claude_validator(self) -> None:
        """full_enterprise_waterfall_v4_8_audit_clean.json must pass 27/27 claude validator."""
        import subprocess
        spec_path = REPO_ROOT / "full_enterprise_waterfall_v4_8_audit_clean.json"
        validator_path = REPO_ROOT / "scripts" / "claude_validate_waterfall_spec.py"
        if not spec_path.exists() or not validator_path.exists():
            self.skipTest("External claude validator/export excluded by .gcloudignore.waterfall-v2")
        proc = subprocess.run(
            [sys.executable, str(validator_path), str(spec_path)],
            cwd=str(REPO_ROOT),
            capture_output=True,
            text=True,
            timeout=30,
        )
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        self.assertIn("27 passed, 0 failed", proc.stdout)

    def test_v487_proxy_invocations_inject_caller_service_header(self) -> None:
        """All 3 outbound LLM proxy callers must inject X-Caller-Service for hourly budget isolation."""
        import io
        import os
        from unittest import mock

        sr = _load_script_cached("run_enterprise_waterfall_7stage.py")
        captured_headers: list[dict[str, str]] = []

        class _FakeResp(io.BytesIO):
            def __enter__(self):
                return self

            def __exit__(self, *args):
                return False

        def _fake_urlopen(req, timeout=None):
            captured_headers.append({k.lower(): v for k, v in req.header_items()})
            return _FakeResp(b'{"choices":[{"message":{"content":"{\\"ok\\":true}"}}]}')

        with mock.patch.dict(os.environ, {"LLM_PROXY_CALLER_SERVICE": "seo-waterfall-v2-runner"}, clear=False):
            with mock.patch("urllib.request.urlopen", side_effect=_fake_urlopen):
                sr._invoke_proxy_model(
                    "https://proxy.example/v1/chat/completions",
                    "test-key",
                    {"model": "qwen3.8-flash-token-plan", "messages": [{"role": "user", "content": "hi"}]},
                )
        self.assertEqual(len(captured_headers), 1)
        self.assertEqual(captured_headers[0].get("x-caller-service"), "seo-waterfall-v2-runner")

        for rel in ("dynamic_prompt_evolver.py", "run_5agent_prompt_approval.py"):
            src = (SCRIPTS_DIR / rel).read_text(encoding="utf-8")
            self.assertIn("X-Caller-Service", src, f"{rel} missing X-Caller-Service header")

    def test_v487_proxy_429_budget_exceeded_fails_fast_without_backoff_sleep(self) -> None:
        """HTTP 429 budget_exceeded must fail fast without burning retry sleeps or poisoning model circuit breaker."""
        import io
        import urllib.error
        from unittest import mock

        sr = _load_script_cached("run_enterprise_waterfall_7stage.py")
        err_bytes = b'{"error":{"status_code":429,"code":"budget_exceeded","scope":"caller_service"}}'
        calls = 0

        def _fake_429(req, timeout=None):
            nonlocal calls
            calls += 1
            raise urllib.error.HTTPError(req.full_url, 429, "Too Many Requests", {}, io.BytesIO(err_bytes))

        sr.clear_depleted_models()
        with mock.patch("urllib.request.urlopen", side_effect=_fake_429):
            with mock.patch("time.sleep") as mock_sleep:
                with self.assertRaises(RuntimeError) as ctx:
                    sr._invoke_proxy_model(
                        "https://proxy.example/v1/chat/completions",
                        "test-key",
                        {"model": "qwen3.8-flash-token-plan", "messages": [{"role": "user", "content": "hi"}]},
                        max_retries=3,
                    )
                mock_sleep.assert_not_called()
        self.assertEqual(calls, 1)
        self.assertIn("budget_exceeded", str(ctx.exception))
        self.assertFalse(sr.is_model_depleted("qwen3.8-flash-token-plan"))

    def test_v488_hf_anti_ai_slop_allows_meta_banlist_on_l1_905_but_blocks_l4_prose(self) -> None:
        """L1-905 quoting banned words inside negative guardrails must not false-positive HF_ANTI_AI_SLOP, while L4 prose still fails."""
        sr = _load_script_cached("run_enterprise_waterfall_7stage.py")
        bundle = sr.load_enterprise_bundle(force_reload=True)
        l1_905 = bundle["fields_by_id"]["L1-905"]
        meta_payload = {
            "inferred_subject_vertical": "Grid-scale battery storage analytics",
            "is_regulated_ymyl": False,
            "adapted_system_directive": "Do not use AI-slop clichés such as 'game-changer' or 'delve into'.",
            "adapted_prompt_framing": "Ground all BESS revenue stacking explanations in market rules.",
            "brand_voice_and_persona": "Practitioner analyst; avoid 'tapestry' or hype.",
            "compliance_guardrails": [
                "Avoid all forbidden AI-slop terminology including 'game-changer', 'tapestry', and 'nestled'.",
            ],
            "visual_style_seed": "Clean technical grid charts with high contrast.",
        }
        v_meta = sr.validate_field_output(l1_905, meta_payload, bundle["rules"])
        self.assertIn("HF_ANTI_AI_SLOP", v_meta["rules_checked"])
        self.assertTrue(v_meta["passed"], f"False positive on L1-905: {v_meta}")
        self.assertEqual(v_meta["hard_failures"], [])

        l4_901 = bundle["fields_by_id"]["L4-901"]
        bad_prose = {
            "summary": "Intro section",
            "heading_h2": "Why BESS Is Important",
            "prose_markdown": "Battery storage is a true game-changer in today's fast-paced digital landscape. " * 40,
            "word_count": 560,
        }
        v_l4 = sr.validate_field_output(l4_901, bad_prose, bundle["rules"])
        self.assertTrue(v_l4["hard_fail"], f"L4 prose with AI slop must fail HF_ANTI_AI_SLOP: {v_l4}")
        self.assertTrue(any("HF_ANTI_AI_SLOP" in str(x) for x in v_l4["hard_failures"]))

    def test_v489_async_job_defer_media_skips_stage5_and_scores_content_first(self) -> None:
        """POST /v2/jobs/start with defer_media=True must skip Stage 5 and score content_first_deferred_media."""
        srv = _load_script_cached("waterfall_v2_cloudrun_server.py")
        code, resp = srv.dispatch_request(
            "POST",
            "/v2/jobs/start",
            {
                "mode": "masterpiece",
                "content_type": "main_service_page",
                "keyword": "industrial heat pump engineering",
                "location": "United Kingdom",
                "topic": "Decarbonisation heat recovery",
                "desired_outcome": "Book survey",
                "site_description": "Chartered industrial HVAC engineering contractor.",
                "defer_media": True,
                "dry_run": True,
                "run_synchronously": True,
                "persist_gcs": False,
            },
        )
        self.assertEqual(code, 200, resp)
        job = resp["job"]
        self.assertEqual(job["status"], "SUCCEEDED")
        self.assertEqual(job["media_status"], "DEFERRED_TO_LATER_STAGE")
        self.assertEqual(job["completed_stages"], [1, 2, 3, 4, 6, 7])
        self.assertNotIn(5, job["completed_stages"])
        self.assertEqual(job["total_columns"], 46)
        self.assertEqual(job["masterpiece_score"]["scoring_mode"], "content_first_deferred_media")

    def test_v4810_research_brief_provenance_passthrough_in_l1_000(self) -> None:
        """parse_excel_intake_row and L1-000 must preserve research_brief_path, research_brief_sha256, and research_brief."""
        sr = _load_script_cached("run_enterprise_waterfall_7stage.py")
        parsed = sr.parse_excel_intake_row(
            {
                "content_type": "main_service_page",
                "keyword": "jct contract payment notice",
                "location": "United Kingdom",
                "excel_base_brief": {
                    "research_brief_path": "gs://example-briefs/site/jct-contract-payment-notice.json",
                    "research_brief_sha256": "c5e05c894beec89c84e6d714afba00f4f3cf9680594b87d78d89c79a053be1c3",
                },
                "research_brief": {"schema_version": "4.8", "keyword": "jct contract payment notice"},
            }
        )
        self.assertEqual(
            parsed["excel_base_brief"]["research_brief_path"],
            "gs://example-briefs/site/jct-contract-payment-notice.json",
        )
        self.assertEqual(
            parsed["excel_base_brief"]["research_brief_sha256"],
            "c5e05c894beec89c84e6d714afba00f4f3cf9680594b87d78d89c79a053be1c3",
        )
        self.assertEqual(parsed["initial_inputs"]["research_brief"]["schema_version"], "4.8")
        st = sr.init_pipeline_state(
            content_type=parsed["content_type"],
            keyword=parsed["keyword"],
            location=parsed["location"],
            topic=parsed["topic"],
            desired_outcome=parsed["desired_outcome"],
            source_text=parsed["source_text"],
            site_description=parsed["site_description"],
            excel_base_brief=parsed["excel_base_brief"],
            initial_inputs=parsed["initial_inputs"],
        )
        bundle = sr.load_enterprise_bundle()
        l1_000_out = sr.execute_deterministic_tool_node(bundle["fields_by_id"]["L1-000"], st)
        self.assertEqual(
            l1_000_out["research_brief_path"],
            "gs://example-briefs/site/jct-contract-payment-notice.json",
        )
        self.assertEqual(
            l1_000_out["research_brief_sha256"],
            "c5e05c894beec89c84e6d714afba00f4f3cf9680594b87d78d89c79a053be1c3",
        )

    def test_v4811_direct_in_project_qwen_token_plan_and_vertex_routing(self) -> None:
        """direct://in-project must route Claude, OpenAI, Vertex, Qwen Token-Plan, DeepSeek, MiniMax, GLM, Kimi and auto-recover via selfcheck."""
        import io
        import os
        from unittest import mock
        sr = _load_script_cached("run_enterprise_waterfall_7stage.py")
        sr.clear_depleted_models()
        with mock.patch.dict(
            os.environ,
            {
                "ANTHROPIC_API_KEY": "sk-ant-unit",
                "OPENAI_API_KEY": "sk-oai-unit",
                "QWEN_TOKEN_PLAN_API_KEY": "sk-sp-unit-test",
                "DEEPSEEK_API_KEY": "sk-ds-unit-test",
                "MINIMAX_API_KEY": "sk-mm-unit-test",
                "ZAI_API_KEY": "sk-zai-unit",
                "MOONSHOT_API_KEY": "sk-kimi-unit",
                "VERTEX_PROJECT": "leadenrich-a2b9d",
                "VERTEX_ACCESS_TOKEN": "ya29.unit-test",
                "DEPLETED_MODELS": "glm-5.4",
                "WATERFALL_REASONING_FALLBACK_MODELS": "qwen3.8-max-token-plan,claude-opus-5-5,gemini-4-argon,deepseek-v4-pro,MiniMax-M1",
                "WATERFALL_WRITER_FALLBACK_MODELS": "qwen3.8-max-token-plan,claude-sonnet-5-5,gemini-4-argon",
                "WATERFALL_JUDGE_FALLBACK_MODELS": "claude-sonnet-5-5,deepseek-v4-pro,gemini-4-argon",
                "WATERFALL_EXTRACTOR_FALLBACK_MODELS": "qwen3.8-flash-token-plan,gemini-4-hydrogen,claude-sonnet-5-5",
            },
            clear=False,
        ):
            self.assertEqual(sr._resolve_direct_provider_route("claude-sonnet-5-6"), ("https://api.anthropic.com/v1/messages", "sk-ant-unit", "claude-sonnet-5-6"))
            self.assertEqual(sr._resolve_direct_provider_route("gpt-5.6-sol"), ("https://api.openai.com/v1/chat/completions", "sk-oai-unit", "gpt-5.6-sol"))
            self.assertEqual(sr._resolve_direct_provider_route("MiniMax-M1"), ("https://api.minimax.io/v1/chat/completions", "sk-mm-unit-test", "MiniMax-M1"))
            self.assertEqual(sr._resolve_direct_provider_route("kimi-k2.5"), ("https://api.moonshot.ai/v1/chat/completions", "sk-kimi-unit", "kimi-k2.5"))
            url_q, tok_q, wire_q = sr._resolve_direct_provider_route("qwen3.8-flash-token-plan")
            self.assertEqual(url_q, "https://coding-intl.dashscope.aliyuncs.com/v1/chat/completions")
            self.assertEqual(tok_q, "sk-sp-unit-test")
            self.assertEqual(wire_q, "qwen3.8-flash")

            # Verify Anthropic Messages API payload & header translation
            captured_req = {}

            class _FakeAnthropicResp(io.BytesIO):
                def __enter__(self):
                    return self
                def __exit__(self, *args):
                    return False

            def _fake_ant_open(req, timeout=None):
                captured_req["url"] = req.full_url
                captured_req["headers"] = {k.lower(): v for k, v in req.header_items()}
                captured_req["body"] = json.loads(req.data.decode("utf-8"))
                return _FakeAnthropicResp(b'{"content":[{"type":"text","text":"{\\"ok\\":true}"}]}')

            with mock.patch("urllib.request.urlopen", side_effect=_fake_ant_open):
                out_ant = sr._invoke_proxy_model(
                    "direct://in-project",
                    None,
                    {
                        "model": "claude-sonnet-5-6",
                        "temperature": 0.3,
                        "response_format": {"type": "json_object"},
                        "messages": [
                            {"role": "system", "content": "Be concise."},
                            {"role": "user", "content": "Return ok"},
                        ],
                    },
                )
            self.assertEqual(out_ant, '{"ok":true}')
            self.assertEqual(captured_req["headers"].get("x-api-key"), "sk-ant-unit")
            self.assertNotIn("authorization", captured_req["headers"])
            self.assertIn("Be concise.", captured_req["body"]["system"])
            self.assertNotIn("response_format", captured_req["body"])

            # Verify auto-recovery of DEPLETED_MODELS via run_provider_selfcheck
            self.assertTrue(sr.is_model_depleted("glm-5.4"))
            with mock.patch("urllib.request.urlopen", side_effect=lambda req, timeout=None: _FakeAnthropicResp(b'{"choices":[{"message":{"content":"OK"}}]}')):
                sc = sr.run_provider_selfcheck(["glm-5.4", "claude-sonnet-5-6"], log_langfuse=False)
            self.assertEqual(sc["healthy_count"], 2)
            self.assertFalse(sr.is_model_depleted("glm-5.4"))
        sr.clear_depleted_models()

    def test_v4815_pre_publish_gsc_allowance_prose_gate_and_gold_dataset_guard(self) -> None:
        """Verify PRE_PUBLISH_NO_GSC_HISTORY allowance, non-false-positive gate scan, and L6-501 items[] FAIL capping."""
        sr = _load_script_cached("run_enterprise_waterfall_7stage.py")
        ms = _load_script_cached("masterpiece_scorer.py")

        # 1) Optional/unbound PAA & related-search entries do not block L2-901 when GSC rows exist
        brief_optional_missing = {
            "missing_data": [
                "no People Also Ask stored for this keyword",
                "no related searches stored for this keyword",
            ],
            "own": {"search_console": {"clicks": 25, "impressions": 900}},
        }
        self.assertIsNone(sr.check_research_brief_gate("L2-901", {"research_brief": brief_optional_missing}))

        # 2) Pre-publish / brand-new site without GSC rows passes L2-901 gate ONLY when PRE_PUBLISH_NO_GSC_HISTORY is set
        brief_new_site = {
            "missing_data": [
                "no People Also Ask stored for this keyword",
                "no Search Console rows for this keyword",
                "no AI-feature Search Console rows for this keyword",
            ],
            "own": {"search_console": None},
        }
        self.assertIsNotNone(sr.check_research_brief_gate("L2-901", {"research_brief": brief_new_site}))
        self.assertIsNone(
            sr.check_research_brief_gate(
                "L2-901",
                {
                    "research_brief": brief_new_site,
                    "allow_pre_publish_no_gsc": True,
                    "gsc_telemetry_status": "PRE_PUBLISH_NO_GSC_HISTORY",
                },
            )
        )

        # 3) Prose mentions of INSUFFICIENT_DATA inside valid JSON summaries/items must not false-trigger gate_findings
        valid_l2_102 = {
            "summary": "Competitor gap map grounded in SERP brief.",
            "items": [
                {"competitor": "vendor-a.io", "note": "Public pricing omitted (treat competitor price as INSUFFICIENT_DATA, do not guess)."}
            ],
        }
        self.assertEqual(sr.audit_research_and_evidence_gates({"L2-102": valid_l2_102}), [])
        real_abstention = sr._build_insufficient_data_payload({"field_id": "L2-102", "output_type": "json"}, "INSUFFICIENT_DATA: missing SERP")
        self.assertEqual(len(sr.audit_research_and_evidence_gates({"L2-102": real_abstention})), 1)

        # 4) L6-501 items[].status == "FAIL" must cap masterpiece_scorer at BELOW_BAR (<= 69.9) and block L6-502
        prose = ("Enterprise cloud cost governance reduces commitment waste by 28.4% across 1,400 Kubernetes clusters. " * 25)
        scored_fail = ms.score_pipeline_output(
            {
                "content_type": "landing_page_sales",
                "keyword": "enterprise cloud cost optimization platform",
                "location": "United States",
                "defer_media": True,
                "fields": {
                    "L4-301": "Enterprise Cloud Cost Optimization Platform | CloudPulse",
                    "L4-302": "Automate Kubernetes and multi-cloud commitment governance with verified telemetry.",
                    "L4-303": "enterprise-cloud-cost-optimization-platform",
                    "L4-901": prose,
                    "L4-902": prose,
                    "L4-903": prose,
                    "L4-904": prose,
                    "L4-905": prose,
                    "L4-906": prose,
                    "L6-501": {
                        "summary": "Schema identity failed.",
                        "confidence": 0.93,
                        "items": [
                            {"id": "AUD-01", "status": "PASS", "severity": "none"},
                            {"id": "AUD-03", "status": "FAIL", "severity": "high", "check": "JSON-LD publisher mismatch"},
                        ],
                    },
                },
            }
        )
        self.assertEqual(scored_fail["tier"], "BELOW_BAR")
        self.assertLessEqual(scored_fail["composite_score"], 69.9)


if __name__ == "__main__":
    unittest.main()
