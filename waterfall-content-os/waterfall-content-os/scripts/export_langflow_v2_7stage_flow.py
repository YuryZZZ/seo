#!/usr/bin/env python3
"""
Export turnkey Enterprise Waterfall v3.0 (60 active columns) Langflow v2 Flow JSON
and Adapter Contract directly from the enterprise_v2 JSON registries.

Generates:
  1. data/imports/enterprise_v2/langflow_7stage_adapter_contract.json
  2. data/imports/enterprise_v2/langflow_v2_7stage_flow.json

Topology (strictly left-to-right, 100% subject-independent, env-placeholder driven, 0 hardcoded model IDs):
  - L0_Excel_Base_Intake         (x=0)    -> POST ${SEO_WATERFALL_V2_URL}/v2/parse-excel-intake | /v2/run-excel-batch
  - A0_5Agent_Prompt_Approval    (x=420)  -> POST ${SEO_WATERFALL_V2_URL}/v2/approve-prompts
  - R0_Langfuse_Adaptive_Routing (x=420)  -> POST ${SEO_WATERFALL_V2_URL}/v2/optimize-routing
  - L1_Inputs_and_Content_Profile (x=840, 10 active cols incl. L1-000..L1-905 Site-DNA)
  - L2..L7 thin stage nodes      (x=1260..3360, total 60 active v3 columns) -> POST ${SEO_WATERFALL_V2_URL}/v2/run-stage

Zero external dependencies (Python 3.12 stdlib only). Zero hardcoded URLs, secrets, model IDs, or vertical bias.
"""

from __future__ import annotations

import argparse
import ast
import copy
import json
import re
from pathlib import Path
from typing import Any

SCRIPT_DIR = Path(__file__).resolve().parent
APP_ROOT = SCRIPT_DIR.parent
DEFAULT_DATA_DIR = APP_ROOT / "data" / "imports" / "enterprise_v2"

ARCHITECTURE_VERSION = "4.8"
CONTRACT_VERSION = "2026.12-v4.8"
SCHEMA_VERSION = "enterprise_waterfall_7stage_v2"

FORBIDDEN_LITERAL_RE = re.compile(
    r"https?://|localhost|127\.0\.0\.1|run\.app|sk-[a-zA-Z0-9]|pk-[a-zA-Z0-9]|AIza[0-9A-Za-z_-]{10}"
)
FORBIDDEN_INDUSTRY_BIAS_RE = re.compile(
    r"local-service publishing system|local-service conversion goal|emergency roof repair|commercial hvac|heat pump retrofit",
    re.IGNORECASE,
)
FORBIDDEN_MODEL_LITERAL_RE = re.compile(
    r"(?:claude-|elevenlabs-|gpt-|glm-|deepseek-|dola-seed|wan2\.7|wan3\.0|qwen-image|qwen-audio|qwen3-tts|happyhorse-|z-image|fish-audio|s2\.1-pro|drama-3)",
    re.IGNORECASE,
)
FORBIDDEN_MODEL_KEYS = frozenset({"model_id", "primary_model", "fallback_model", "synthesis_model"})

STAGE_DISPLAY_NAMES: dict[int, str] = {
    1: "L1 — Inputs, Excel Intake & Site-DNA Adapter",
    2: "L2 — Strategy, GEO & Research",
    3: "L3 — Planning, Outline & Offer",
    4: "L4 — Pro-Human Longform & Schema",
    5: "L5 — Media, Images, Video & Voice",
    6: "L6 — Audit, SSR, CWV & Governance",
    7: "L7 — Expansion & Repurposing",
}


# ---------------------------------------------------------------------------
# Embedded Langflow v2 Component templates (stdlib HTTP + Langflow v2 IO)
# ---------------------------------------------------------------------------
L0_EXCEL_INTAKE_COMPONENT_CODE = '''import json
import os
import urllib.request
from langflow.custom import Component
from langflow.io import BoolInput, DropdownInput, IntInput, MultilineInput, Output, SecretStrInput, StrInput
from langflow.schema import Data


class WaterfallV2ExcelBaseIntakeNode(Component):
    display_name = "L0 — Excel Base Intake (Col A or Cols A-G)"
    description = (
        "Leftmost subject-independent Excel/CSV intake node invoking "
        "POST ${SEO_WATERFALL_V2_URL}/v2/parse-excel-intake (single-row handoff to L1..L7) "
        "or POST ${SEO_WATERFALL_V2_URL}/v2/run-excel-batch (multi-row 60-column v3 batch export)."
    )
    icon = "file-spreadsheet"
    name = "WaterfallV2ExcelBaseIntakeNode"

    inputs = [
        StrInput(
            name="service_url",
            display_name="Waterfall v2 Service URL",
            value="${SEO_WATERFALL_V2_URL}",
            info="Env placeholder resolved from SEO_WATERFALL_V2_URL (no trailing slash).",
        ),
        SecretStrInput(
            name="auth_token",
            display_name="Auth Bearer / OIDC Token",
            value="${SEO_WATERFALL_V2_AUTH_TOKEN}",
            required=False,
            info="Optional Bearer/OIDC ID token resolved from SEO_WATERFALL_V2_AUTH_TOKEN.",
        ),
        DropdownInput(
            name="intake_mode",
            display_name="Intake Execution Mode",
            options=["parse_single_row", "run_excel_batch"],
            value="parse_single_row",
            info="parse_single_row calls /v2/parse-excel-intake -> feeds L1..L7; run_excel_batch calls /v2/run-excel-batch.",
        ),
        MultilineInput(
            name="excel_base_brief",
            display_name="Col A: Excel Base Brief (L1-000)",
            value="",
            required=False,
            info="Single-cell structured/freeform brief (Site Description, Page Type, Main Keyword, Topics, Desired Outcome, Target Market).",
        ),
        MultilineInput(
            name="overall_site_description",
            display_name="Col B: Overall Site Description (L1-903)",
            value="",
            required=False,
            info="Subject-independent description of the website, vertical, authority, and voice.",
        ),
        DropdownInput(
            name="content_type_profile",
            display_name="Col C: Content Type Profile (L1-901)",
            options=[
                "landing_page_sales",
                "main_service_page",
                "informational_blog",
                "technical_deep_dive",
            ],
            value="landing_page_sales",
        ),
        StrInput(
            name="keyword",
            display_name="Col D: Main Keyword (L1-001)",
            value="",
            required=False,
        ),
        MultilineInput(
            name="page_topics_and_outcome",
            display_name="Col E: Topics & Desired Outcome (L1-904)",
            value="",
            required=False,
        ),
        StrInput(
            name="location",
            display_name="Col F: Target Market / Location (L1-002)",
            value="Global",
            required=False,
        ),
        StrInput(
            name="site_base_url",
            display_name="Col G: Site Base URL (L1-007)",
            value="",
            required=False,
        ),
        MultilineInput(
            name="csv_text",
            display_name="Optional Multi-Row CSV Upload",
            value="",
            required=False,
            advanced=True,
        ),
        MultilineInput(
            name="xlsx_base64",
            display_name="Optional Base64 .xlsx Workbook Upload",
            value="",
            required=False,
            advanced=True,
        ),
        IntInput(
            name="max_rows",
            display_name="Batch Max Rows (optional)",
            value=25,
            advanced=True,
        ),
        BoolInput(
            name="dry_run",
            display_name="Dry Run",
            value=True,
        ),
    ]

    outputs = [
        Output(
            display_name="Normalized Intake Out",
            name="intake_out",
            method="run_excel_intake",
        ),
    ]

    def _resolve_env(self, raw_value: str, env_key: str) -> str:
        val = (raw_value or "").strip()
        if not val or val == ("${" + env_key + "}"):
            return os.getenv(env_key, "").strip()
        return val

    def run_excel_intake(self) -> Data:
        base_url = self._resolve_env(self.service_url, "SEO_WATERFALL_V2_URL").rstrip("/")
        if not base_url:
            raise ValueError("SEO_WATERFALL_V2_URL is not configured.")

        token = self._resolve_env(self.auth_token, "SEO_WATERFALL_V2_AUTH_TOKEN")
        headers = {"Content-Type": "application/json"}
        if token:
            headers["Authorization"] = f"Bearer {token}"

        if self.intake_mode == "run_excel_batch":
            endpoint = f"{base_url}/v2/run-excel-batch"
            payload = {
                "csv_text": self.csv_text or None,
                "xlsx_base64": self.xlsx_base64 or None,
                "dry_run": bool(self.dry_run),
                "start_stage": 1,
                "end_stage": 7,
                "max_rows": int(self.max_rows) if self.max_rows else None,
            }
            if not payload["csv_text"] and not payload["xlsx_base64"]:
                payload["rows"] = [
                    {
                        "excel_base_brief": self.excel_base_brief,
                        "overall_site_description": self.overall_site_description,
                        "content_type": self.content_type_profile,
                        "keyword": self.keyword,
                        "topic": self.page_topics_and_outcome,
                        "location": self.location or "Global",
                        "site_base_url": self.site_base_url,
                    }
                ]
        else:
            endpoint = f"{base_url}/v2/parse-excel-intake"
            if (self.csv_text or "").strip():
                payload = {"csv_text": self.csv_text}
            elif (self.excel_base_brief or "").strip():
                payload = {"excel_base_brief": self.excel_base_brief}
            else:
                payload = {
                    "overall_site_description": self.overall_site_description,
                    "content_type": self.content_type_profile,
                    "keyword": self.keyword,
                    "topic": self.page_topics_and_outcome,
                    "location": self.location or "Global",
                    "site_base_url": self.site_base_url,
                }

        req = urllib.request.Request(
            endpoint,
            data=json.dumps(payload).encode("utf-8"),
            headers=headers,
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=600) as resp:
            result = json.loads(resp.read().decode("utf-8"))
        return Data(data=result)
'''

APPROVAL_COMPONENT_CODE = '''import json
import os
import urllib.request
from langflow.custom import Component
from langflow.io import BoolInput, Output, SecretStrInput, StrInput
from langflow.schema import Data


class WaterfallV2PromptApprovalNode(Component):
    display_name = "A0 — 5-Agent Prompt Approval (A1 -> A5)"
    description = (
        "Optional pre-flight trigger invoking POST ${SEO_WATERFALL_V2_URL}/v2/approve-prompts "
        "for tier-routed 5-agent Langfuse prompt deliberation (A1 -> A5) across 60 active v3 columns before Stage L1."
    )
    icon = "shield-check"
    name = "WaterfallV2PromptApprovalNode"

    inputs = [
        StrInput(
            name="service_url",
            display_name="Waterfall v2 Service URL",
            value="${SEO_WATERFALL_V2_URL}",
            info="Env placeholder resolved from SEO_WATERFALL_V2_URL (no trailing slash).",
        ),
        SecretStrInput(
            name="auth_token",
            display_name="Auth Bearer / OIDC Token",
            value="${SEO_WATERFALL_V2_AUTH_TOKEN}",
            required=False,
            info="Optional Bearer/OIDC ID token resolved from SEO_WATERFALL_V2_AUTH_TOKEN.",
        ),
        BoolInput(
            name="run_approval",
            display_name="Run 5-Agent Prompt Approval",
            value=True,
            info="Set False to pass through directly to L1 without calling /v2/approve-prompts.",
        ),
        StrInput(
            name="stage_level",
            display_name="Stage Level Filter (optional)",
            value="",
            required=False,
            info="Optional integer 1..7 to restrict prompt approval to one stage.",
        ),
        StrInput(
            name="field_id",
            display_name="Field ID Filter (optional)",
            value="",
            required=False,
            info="Optional single field_id (e.g. L1-905 or L4-907).",
        ),
        StrInput(
            name="limit",
            display_name="Batch Limit (optional)",
            value="",
            required=False,
            info="Optional maximum number of columns to evaluate.",
        ),
        BoolInput(
            name="dry_run",
            display_name="Dry Run",
            value=True,
        ),
        BoolInput(
            name="fail_on_held_in_staging",
            display_name="Halt If Columns Held In Staging",
            value=False,
        ),
    ]

    outputs = [
        Output(
            display_name="Approval Gate Out",
            name="approval_gate_out",
            method="run_approval_gate",
        ),
    ]

    def _resolve_env(self, raw_value: str, env_key: str) -> str:
        val = (raw_value or "").strip()
        if not val or val == ("${" + env_key + "}"):
            return os.getenv(env_key, "").strip()
        return val

    def run_approval_gate(self) -> Data:
        if not self.run_approval:
            return Data(data={"status": "SKIPPED", "run_approval": False})

        base_url = self._resolve_env(self.service_url, "SEO_WATERFALL_V2_URL").rstrip("/")
        if not base_url:
            raise ValueError("SEO_WATERFALL_V2_URL is not configured.")

        token = self._resolve_env(self.auth_token, "SEO_WATERFALL_V2_AUTH_TOKEN")
        payload = {
            "field_id": self.field_id.strip() or None,
            "stage_level": int(self.stage_level) if str(self.stage_level).strip() else None,
            "limit": int(self.limit) if str(self.limit).strip() else None,
            "dry_run": bool(self.dry_run),
        }
        headers = {"Content-Type": "application/json"}
        if token:
            headers["Authorization"] = f"Bearer {token}"

        req = urllib.request.Request(
            f"{base_url}/v2/approve-prompts",
            data=json.dumps(payload).encode("utf-8"),
            headers=headers,
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=300) as resp:
            result = json.loads(resp.read().decode("utf-8"))

        if self.fail_on_held_in_staging and int(result.get("held_in_staging", 0)) > 0:
            raise RuntimeError(
                f"5-Agent Prompt Approval held {result.get('held_in_staging')} column(s) in staging."
            )
        return Data(data=result)
'''

ADAPTIVE_ROUTING_COMPONENT_CODE = '''import json
import os
import urllib.request
from langflow.custom import Component
from langflow.io import BoolInput, Output, SecretStrInput, StrInput
from langflow.schema import Data


class WaterfallV2LangfuseRoutingNode(Component):
    display_name = "R0 — Langfuse Adaptive Routing Optimizer"
    description = (
        "Optional pre-flight node invoking POST ${SEO_WATERFALL_V2_URL}/v2/optimize-routing "
        "to refresh trace-indexed Langfuse tier routing policies across all 60 active v3 columns "
        "(skipping deterministic_tool columns and escalating councils only when warranted)."
    )
    icon = "git-branch"
    name = "WaterfallV2LangfuseRoutingNode"

    inputs = [
        StrInput(
            name="service_url",
            display_name="Waterfall v2 Service URL",
            value="${SEO_WATERFALL_V2_URL}",
            info="Env placeholder resolved from SEO_WATERFALL_V2_URL (no trailing slash).",
        ),
        SecretStrInput(
            name="auth_token",
            display_name="Auth Bearer / OIDC Token",
            value="${SEO_WATERFALL_V2_AUTH_TOKEN}",
            required=False,
            info="Optional Bearer/OIDC ID token resolved from SEO_WATERFALL_V2_AUTH_TOKEN.",
        ),
        BoolInput(
            name="run_optimize_routing",
            display_name="Refresh Langfuse Routing Policy",
            value=True,
            info="Set False to pass through and let L1..L7 use cached external tier routing policy.",
        ),
        BoolInput(
            name="persist_policy",
            display_name="Persist Policy To Langfuse",
            value=False,
        ),
        BoolInput(
            name="dry_run",
            display_name="Dry Run",
            value=True,
        ),
    ]

    outputs = [
        Output(
            display_name="Adaptive Routing Policy Out",
            name="routing_policy_out",
            method="run_optimize",
        ),
    ]

    def _resolve_env(self, raw_value: str, env_key: str) -> str:
        val = (raw_value or "").strip()
        if not val or val == ("${" + env_key + "}"):
            return os.getenv(env_key, "").strip()
        return val

    def run_optimize(self) -> Data:
        if not self.run_optimize_routing:
            return Data(data={"status": "SKIPPED", "use_adaptive_routing": True})

        base_url = self._resolve_env(self.service_url, "SEO_WATERFALL_V2_URL").rstrip("/")
        if not base_url:
            raise ValueError("SEO_WATERFALL_V2_URL is not configured.")

        token = self._resolve_env(self.auth_token, "SEO_WATERFALL_V2_AUTH_TOKEN")
        payload = {
            "dry_run": bool(self.dry_run),
            "persist": bool(self.persist_policy),
        }
        headers = {"Content-Type": "application/json"}
        if token:
            headers["Authorization"] = f"Bearer {token}"

        req = urllib.request.Request(
            f"{base_url}/v2/optimize-routing",
            data=json.dumps(payload).encode("utf-8"),
            headers=headers,
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=300) as resp:
            result = json.loads(resp.read().decode("utf-8"))
        return Data(data=result)
'''

L1_STAGE_COMPONENT_CODE = '''import json
import os
import urllib.request
from langflow.custom import Component
from langflow.io import BoolInput, DataInput, DropdownInput, IntInput, MultilineInput, Output, SecretStrInput, StrInput
from langflow.schema import Data


class WaterfallV2Stage1Node(Component):
    display_name = "L1 — Inputs, Excel Intake & Site-DNA Adapter"
    description = (
        "Stage 1 (L1, 10 active v3 cols) calling POST ${SEO_WATERFALL_V2_URL}/v2/run-stage: "
        "runs deterministic intake normalization (L1-000..L1-902), executes L1-905 dynamic_site_dna_and_prompt_adapter "
        "(reasoning_tier), and builds audience_and_persona_profile (L1-005) to hydrate downstream L2..L7 skeletons."
    )
    icon = "layers"
    name = "WaterfallV2Stage1Node"

    inputs = [
        DataInput(
            name="excel_intake_in",
            display_name="Excel Base Intake In (from L0)",
            required=False,
            info="Connected from L0_Excel_Base_Intake.intake_out (normalized row or Col A brief).",
        ),
        DataInput(
            name="approval_gate_in",
            display_name="Prompt Approval Gate (optional)",
            required=False,
            info="Connected from A0_5Agent_Prompt_Approval.approval_gate_out.",
        ),
        DataInput(
            name="adaptive_routing_in",
            display_name="Langfuse Adaptive Routing (optional)",
            required=False,
            info="Connected from R0_Langfuse_Adaptive_Routing.routing_policy_out.",
        ),
        StrInput(
            name="service_url",
            display_name="Waterfall v2 Service URL",
            value="${SEO_WATERFALL_V2_URL}",
            info="Env placeholder resolved from SEO_WATERFALL_V2_URL (no trailing slash).",
        ),
        SecretStrInput(
            name="auth_token",
            display_name="Auth Bearer / OIDC Token",
            value="${SEO_WATERFALL_V2_AUTH_TOKEN}",
            required=False,
            info="Optional Bearer/OIDC ID token resolved from SEO_WATERFALL_V2_AUTH_TOKEN.",
        ),
        IntInput(
            name="stage_level",
            display_name="Stage Level",
            value=1,
            advanced=True,
        ),
        DropdownInput(
            name="content_type",
            display_name="Content Type Profile",
            options=[
                "landing_page_sales",
                "main_service_page",
                "informational_blog",
                "technical_deep_dive",
            ],
            value="landing_page_sales",
        ),
        StrInput(
            name="keyword",
            display_name="Main Keyword (override)",
            value="",
            required=False,
        ),
        StrInput(
            name="location",
            display_name="Target Market / Location",
            value="Global",
            required=False,
        ),
        MultilineInput(
            name="site_description",
            display_name="Overall Site Description (override)",
            value="",
            required=False,
        ),
        StrInput(
            name="analysis_date",
            display_name="Analysis Date (YYYY-MM-DD)",
            value="2026-12-24",
        ),
        BoolInput(
            name="use_adaptive_routing",
            display_name="Use Langfuse Adaptive Routing",
            value=True,
        ),
        BoolInput(
            name="dry_run",
            display_name="Dry Run",
            value=True,
        ),
        BoolInput(
            name="halt_on_hard_fail",
            display_name="Halt On HARD_FAIL",
            value=True,
        ),
    ]

    outputs = [
        Output(
            display_name="Checkpoint State Out",
            name="state_out",
            method="run_stage_node",
        ),
    ]

    def _resolve_env(self, raw_value: str, env_key: str) -> str:
        val = (raw_value or "").strip()
        if not val or val == ("${" + env_key + "}"):
            return os.getenv(env_key, "").strip()
        return val

    def _extract_intake_row(self) -> dict:
        raw = self.excel_intake_in.data if hasattr(self.excel_intake_in, "data") else self.excel_intake_in
        if not isinstance(raw, dict):
            return {}
        rows = raw.get("rows")
        if isinstance(rows, list) and rows and isinstance(rows[0], dict):
            return rows[0]
        return raw

    def run_stage_node(self) -> Data:
        base_url = self._resolve_env(self.service_url, "SEO_WATERFALL_V2_URL").rstrip("/")
        if not base_url:
            raise ValueError("SEO_WATERFALL_V2_URL is not configured.")

        intake_row = self._extract_intake_row()
        token = self._resolve_env(self.auth_token, "SEO_WATERFALL_V2_AUTH_TOKEN")
        payload = {
            "stage_level": int(self.stage_level),
            "content_type": str(intake_row.get("content_type") or self.content_type),
            "keyword": str(self.keyword or intake_row.get("keyword") or ""),
            "location": str(intake_row.get("location") or self.location or "Global"),
            "site_description": str(self.site_description or intake_row.get("site_description") or ""),
            "topic": str(intake_row.get("topic") or ""),
            "desired_outcome": str(intake_row.get("desired_outcome") or ""),
            "source_text": str(intake_row.get("source_text") or ""),
            "excel_base_brief": intake_row.get("excel_base_brief"),
            "initial_inputs": intake_row.get("initial_inputs") or {},
            "analysis_date": str(self.analysis_date),
            "use_adaptive_routing": bool(self.use_adaptive_routing),
            "dry_run": bool(self.dry_run),
            "state": None,
        }
        headers = {"Content-Type": "application/json"}
        if token:
            headers["Authorization"] = f"Bearer {token}"

        req = urllib.request.Request(
            f"{base_url}/v2/run-stage",
            data=json.dumps(payload).encode("utf-8"),
            headers=headers,
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=600) as resp:
            result = json.loads(resp.read().decode("utf-8"))

        if self.halt_on_hard_fail and result.get("status") == "HARD_FAIL":
            raise RuntimeError(
                f"Stage L{self.stage_level} halted on HARD_FAIL: {result.get('stage_report', {})}"
            )
        return Data(data=result)
'''

DOWNSTREAM_STAGE_COMPONENT_CODE_TEMPLATE = '''import json
import os
import urllib.request
from langflow.custom import Component
from langflow.io import BoolInput, DataInput, IntInput, Output, SecretStrInput, StrInput
from langflow.schema import Data


class WaterfallV2Stage{stage_level}Node(Component):
    display_name = "{display_name}"
    description = (
        "Stage {stage_level} (L{stage_level}, {field_count} active v3 cols) thin orchestrator node calling "
        "POST ${{SEO_WATERFALL_V2_URL}}/v2/run-stage with checkpoint state, L1-905 Site-DNA hydration, "
        "and tier-based Langfuse adaptive routing from L{prev_level}."
    )
    icon = "layers"
    name = "WaterfallV2Stage{stage_level}Node"

    inputs = [
        DataInput(
            name="state_in",
            display_name="Checkpoint State In (from L{prev_level})",
            required=True,
            info="Connected from L{prev_level}.state_out; forwards resumable checkpoint state to stage {stage_level}.",
        ),
        StrInput(
            name="service_url",
            display_name="Waterfall v2 Service URL",
            value="${{SEO_WATERFALL_V2_URL}}",
            info="Env placeholder resolved from SEO_WATERFALL_V2_URL (no trailing slash).",
        ),
        SecretStrInput(
            name="auth_token",
            display_name="Auth Bearer / OIDC Token",
            value="${{SEO_WATERFALL_V2_AUTH_TOKEN}}",
            required=False,
            info="Optional Bearer/OIDC ID token resolved from SEO_WATERFALL_V2_AUTH_TOKEN.",
        ),
        IntInput(
            name="stage_level",
            display_name="Stage Level",
            value={stage_level},
            advanced=True,
        ),
        BoolInput(
            name="use_adaptive_routing",
            display_name="Use Langfuse Adaptive Routing",
            value=True,
        ),
        BoolInput(
            name="dry_run",
            display_name="Dry Run",
            value=True,
        ),
        BoolInput(
            name="halt_on_hard_fail",
            display_name="Halt On HARD_FAIL",
            value=True,
        ),
    ]

    outputs = [
        Output(
            display_name="Checkpoint State Out",
            name="state_out",
            method="run_stage_node",
        ),
    ]

    def _resolve_env(self, raw_value: str, env_key: str) -> str:
        val = (raw_value or "").strip()
        if not val or val == ("${{" + env_key + "}}"):
            return os.getenv(env_key, "").strip()
        return val

    def run_stage_node(self) -> Data:
        base_url = self._resolve_env(self.service_url, "SEO_WATERFALL_V2_URL").rstrip("/")
        if not base_url:
            raise ValueError("SEO_WATERFALL_V2_URL is not configured.")

        upstream = self.state_in.data if hasattr(self.state_in, "data") else (self.state_in or {{}})
        checkpoint_state = upstream.get("state") if isinstance(upstream, dict) and "state" in upstream else upstream
        if not isinstance(checkpoint_state, dict):
            raise ValueError("Missing valid checkpoint state dict from upstream stage L{prev_level}.")

        token = self._resolve_env(self.auth_token, "SEO_WATERFALL_V2_AUTH_TOKEN")
        payload = {{
            "stage_level": int(self.stage_level),
            "content_type": str(checkpoint_state.get("content_type", "landing_page_sales")),
            "keyword": str(checkpoint_state.get("keyword", "")),
            "location": str(checkpoint_state.get("location", "Global")),
            "analysis_date": str(checkpoint_state.get("analysis_date", "")),
            "use_adaptive_routing": bool(self.use_adaptive_routing),
            "dry_run": bool(self.dry_run),
            "state": checkpoint_state,
        }}
        headers = {{"Content-Type": "application/json"}}
        if token:
            headers["Authorization"] = f"Bearer {{token}}"

        req = urllib.request.Request(
            f"{{base_url}}/v2/run-stage",
            data=json.dumps(payload).encode("utf-8"),
            headers=headers,
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=600) as resp:
            result = json.loads(resp.read().decode("utf-8"))

        if self.halt_on_hard_fail and result.get("status") == "HARD_FAIL":
            raise RuntimeError(
                f"Stage L{{self.stage_level}} halted on HARD_FAIL: {{result.get('stage_report', {{}})}}"
            )
        return Data(data=result)
'''


# ---------------------------------------------------------------------------
# Registry loaders & contract synthesis
# ---------------------------------------------------------------------------
def _sanitize_upload_modes(modes: dict[str, Any]) -> dict[str, Any]:
    """Replace literal example URLs in intake metadata with env/slot placeholders."""
    cleaned = copy.deepcopy(modes)
    multi = cleaned.get("multi_column_left_intake_mode") or {}
    for col in multi.get("leftmost_columns") or []:
        if isinstance(col, dict) and isinstance(col.get("default"), str) and col["default"].startswith(("http://", "https://")):
            col["default"] = "<site_base_url>"
    return cleaned


def _load_registries(data_dir: Path) -> dict[str, Any]:
    fields: list[dict[str, Any]] = json.loads((data_dir / "field_library_v2.json").read_text(encoding="utf-8"))
    templates: list[dict[str, Any]] = json.loads((data_dir / "content_type_templates_v2.json").read_text(encoding="utf-8"))
    orchestrator_spec: dict[str, Any] = json.loads((data_dir / "thin_7stage_orchestrator_spec.json").read_text(encoding="utf-8"))
    excel_spec: dict[str, Any] = json.loads((data_dir / "excel_intake_template_spec_v2.json").read_text(encoding="utf-8"))
    approval_manifest: dict[str, Any] = json.loads(
        (data_dir / "langfuse_5agent_prompt_approval_manifest.json").read_text(encoding="utf-8")
    )
    routing_cfg: dict[str, Any] = json.loads((data_dir / "model_routing_config_v2.json").read_text(encoding="utf-8"))
    return {
        "fields": fields,
        "active_fields": [f for f in fields if f.get("is_active", True)],
        "retired_fields": [f for f in fields if not f.get("is_active", True)],
        "fields_by_id": {f["field_id"]: f for f in fields},
        "templates": templates,
        "orchestrator_spec": orchestrator_spec,
        "excel_spec": excel_spec,
        "approval_manifest": approval_manifest,
        "routing_cfg": routing_cfg,
    }


def _template_stage_counts(
    templates: list[dict[str, Any]], fields_by_id: dict[str, dict[str, Any]]
) -> dict[str, dict[str, Any]]:
    out: dict[str, dict[str, Any]] = {}
    for tpl in templates:
        key = tpl["template_key"]
        stage_counts = {f"L{lvl}": 0 for lvl in range(1, 8)}
        total = 0
        for fid in tpl.get("default_field_ids", []):
            f = fields_by_id.get(fid)
            if f and f.get("is_active", True):
                stage_counts[f"L{int(f['waterfall_level'])}"] += 1
                total += 1
        out[key] = {
            "total_active_fields": total,
            "stage_field_counts": stage_counts,
        }
    return out


def build_adapter_contract(data_dir: Path | None = None) -> dict[str, Any]:
    """Build the 60-column v3, subject-independent, tier-decoupled Langflow v2 adapter contract."""
    d_dir = data_dir or DEFAULT_DATA_DIR
    reg = _load_registries(d_dir)
    active_fields = reg["active_fields"]
    retired_fields = reg["retired_fields"]
    fields_by_id = reg["fields_by_id"]
    orchestrator_spec = reg["orchestrator_spec"]
    excel_spec = reg["excel_spec"]
    approval_manifest = reg["approval_manifest"]

    supported_content_types = _template_stage_counts(reg["templates"], fields_by_id)
    active_by_level: dict[int, list[dict[str, Any]]] = {lvl: [] for lvl in range(1, 8)}
    for f in active_fields:
        active_by_level[int(f["waterfall_level"])].append(f)

    stage_field_counts_all = {f"L{lvl}": len(active_by_level[lvl]) for lvl in range(1, 8)}

    l1_905 = fields_by_id.get("L1-905") or {}
    l1_905_ec = l1_905.get("execution_config") or {}
    l1_905_schema_req = (l1_905.get("json_schema") or {}).get("required") or []

    stages_spec = sorted(orchestrator_spec.get("stages", []), key=lambda s: int(s["stage_level"]))
    nodes_contract: list[dict[str, Any]] = []

    for s_spec in stages_spec:
        lvl = int(s_spec["stage_level"])
        lvl_fields = active_by_level[lvl]
        capability_tiers_used = sorted(
            {
                str((f.get("execution_config") or {}).get("capability_tier"))
                for f in lvl_fields
                if (f.get("execution_config") or {}).get("capability_tier")
            }
        )
        render_tiers_used = sorted(
            {
                str((f.get("execution_config") or {}).get("render_tier"))
                for f in lvl_fields
                if (f.get("execution_config") or {}).get("render_tier")
            }
        )
        deterministic_tool_fields = [
            f["field_id"]
            for f in lvl_fields
            if f.get("field_mode") == "deterministic_tool"
            or (f.get("execution_config") or {}).get("capability_tier") == "deterministic_tool_tier"
        ]
        escalation_council_fields = [
            f["field_id"]
            for f in lvl_fields
            if ((f.get("execution_config") or {}).get("council_deliberation") or {}).get("escalation_eligible")
            or ((f.get("execution_config") or {}).get("council_deliberation") or {}).get("enabled")
        ]
        hard_fail_gates = sorted(
            {rid for f in lvl_fields for rid in (f.get("hard_fail_rule_ids") or [])}
        )
        field_counts_by_ct = {
            ct_key: ct_val["stage_field_counts"][f"L{lvl}"]
            for ct_key, ct_val in supported_content_types.items()
        }
        field_ids = [f["field_id"] for f in lvl_fields]

        if lvl == 1:
            description = s_spec["description"]
            inputs = [
                {"name": "excel_intake_in", "type": "object", "required": False, "from_node": "L0_Excel_Base_Intake.intake_out"},
                {"name": "approval_gate_in", "type": "object", "required": False, "from_node": "A0_5Agent_Prompt_Approval.approval_gate_out"},
                {"name": "adaptive_routing_in", "type": "object", "required": False, "from_node": "R0_Langfuse_Adaptive_Routing.routing_policy_out"},
                {"name": "excel_base_brief", "type": "string", "required": False, "description": "Leftmost Col A (L1-000) single-cell brief"},
                {"name": "site_description", "type": "string", "required": False, "description": "Overall website/brand/vertical description (L1-903)"},
                {"name": "content_type", "type": "string", "required": True, "default": "landing_page_sales"},
                {"name": "keyword", "type": "string", "required": True, "description": "Primary target keyword (L1-001)"},
                {"name": "topic", "type": "string", "required": False, "description": "Page topics & subtopics (L1-904)"},
                {"name": "desired_outcome", "type": "string", "required": False, "description": "Desired reader or conversion outcome (L1-904)"},
                {"name": "location", "type": "string", "required": False, "default": "Global"},
                {"name": "site_base_url", "type": "string", "required": False, "description": "Canonical site root (L1-007)"},
                {"name": "analysis_date", "type": "string", "required": False, "description": "ISO YYYY-MM-DD date checked for Google rollout overlap (L1-902)"},
                {"name": "initial_inputs", "type": "object", "required": False, "description": "Optional overrides and real RUM/pixel telemetry payloads"},
                {"name": "use_adaptive_routing", "type": "boolean", "required": False, "default": True},
                {"name": "dry_run", "type": "boolean", "required": False, "default": True},
            ]
            reads = [
                "excel_base_brief",
                "site_description",
                "content_type",
                "keyword",
                "topic",
                "desired_outcome",
                "location",
                "site_base_url",
                "analysis_date",
                "initial_inputs",
            ]
            writes = [
                "google_update_window",
                "fields.L1-000",
                "fields.L1-903",
                "fields.L1-901",
                "fields.L1-001",
                "fields.L1-904",
                "fields.L1-002",
                "fields.L1-007",
                "fields.L1-902",
                "fields.L1-905",
                "fields.L1-005",
                "fields_by_name.*",
                "field_metadata.L1-*",
                "stage_reports.L1",
                "completed_stages",
                "current_stage",
                "validation_summary",
            ]
            http_body: dict[str, Any] = {
                "stage_level": 1,
                "excel_base_brief": "<L0_Excel_Base_Intake.intake_out.rows[0].excel_base_brief>",
                "site_description": "<L0_Excel_Base_Intake.intake_out.rows[0].site_description>",
                "content_type": "landing_page_sales",
                "keyword": "<primary_keyword>",
                "location": "Global",
                "analysis_date": "2026-12-24",
                "use_adaptive_routing": True,
                "dry_run": True,
                "state": None,
            }
            cli_cmd = (
                "python waterfall-content-os/waterfall-content-os/scripts/run_enterprise_waterfall_7stage.py "
                "--content-type landing_page_sales --keyword \"<primary_keyword>\" --location \"Global\" "
                "--date 2026-12-24 --start-stage 1 --end-stage 1 --dry-run --state-file tmp/run_state.json"
            )
            py_cmd = (
                "state = init_pipeline_state(content_type='landing_page_sales', keyword='<primary_keyword>', "
                "location='Global', site_description='<overall_site_description>', analysis_date='2026-12-24'); "
                "out = run_stage(1, state, dry_run=True, use_adaptive_routing=True, state_file='tmp/run_state.json')"
            )
        else:
            description = s_spec["description"]
            inputs = [
                {"name": "state_in", "type": "object", "required": True, "from_node": f"L{lvl - 1}.state_out"},
                {"name": "use_adaptive_routing", "type": "boolean", "required": False, "default": True},
                {"name": "dry_run", "type": "boolean", "required": False, "default": True},
            ]
            reads = [f"fields.L{k}-*" for k in range(1, lvl)] + [
                "fields.L1-905",
                "fields_by_name.*",
                "content_type",
                "google_update_window",
            ]
            writes = [
                f"fields.L{lvl}-*",
                "fields_by_name.*",
                f"field_metadata.L{lvl}-*",
                f"stage_reports.L{lvl}",
                "completed_stages",
                "current_stage",
                "validation_summary",
            ]
            if lvl == 7:
                writes.append("masterpiece_score")
            http_body = {
                "stage_level": lvl,
                "use_adaptive_routing": True,
                "dry_run": True,
                "state": f"<L{lvl - 1}.state_out.state>",
            }
            cli_cmd = (
                "python waterfall-content-os/waterfall-content-os/scripts/run_enterprise_waterfall_7stage.py "
                f"--content-type landing_page_sales --start-stage {lvl} --end-stage {lvl} "
                "--dry-run --state-file tmp/run_state.json"
            )
            py_cmd = (
                f"out = run_stage({lvl}, state, dry_run=True, use_adaptive_routing=True, state_file='tmp/run_state.json')"
            )

        response_keys = ["stage_level", "node_id", "node_name", "status", "stage_report", "stage_fields", "state"]
        if lvl == 7:
            response_keys.append("masterpiece_score")

        node_entry: dict[str, Any] = {
                "stage_level": lvl,
                "node_id": f"L{lvl}",
                "node_name": s_spec["node_name"],
                "description": description,
                "execution_mode": s_spec["execution_mode"],
                "active_field_count": len(lvl_fields),
                "active_field_ids": field_ids,
                "field_counts_by_content_type": field_counts_by_ct,
                "capability_tiers_used": capability_tiers_used,
                "render_tiers_used": render_tiers_used,
                "deterministic_tool_fields": deterministic_tool_fields,
                "council_trigger_mode": "escalation_only",
                "escalation_eligible_council_fields": escalation_council_fields,
                "hard_fail_gates": hard_fail_gates,
                "inputs": inputs,
                "outputs": [
                    {
                        "name": "state_out",
                        "type": "object",
                        "description": f"Resumable checkpoint JSON after L{lvl} completion"
                        + (" (includes masterpiece_score)" if lvl == 7 else ""),
                    },
                    {"name": "stage_report", "type": "object"},
                    {"name": "stage_fields", "type": "object", "description": f"{len(lvl_fields)} active L{lvl} columns"},
                    {"name": "status", "type": "string", "enum": ["PASS", "FAIL", "HARD_FAIL"]},
                ],
                "checkpoint_handoff_fields": {
                    "reads": reads,
                    "writes": writes,
                },
                "invocations": {
                    "python": py_cmd,
                    "cli": cli_cmd,
                    "http_cloudrun": {
                        "method": "POST",
                        "url": "${SEO_WATERFALL_V2_URL}/v2/run-stage",
                        "headers": {
                            "Content-Type": "application/json",
                            "Authorization": "Bearer ${SEO_WATERFALL_V2_AUTH_TOKEN}",
                        },
                        "request_body": http_body,
                        "response_keys": response_keys,
                    },
                },
            }
        if lvl in (4, 5):
            node_entry["wave_stepping_endpoint"] = "/v2/jobs/run-wave"
            node_entry["async_job_endpoint"] = "/v2/jobs/start"
            node_entry["timeout_mitigation"] = (
                "Supports stateless wave-stepping via POST ${SEO_WATERFALL_V2_URL}/v2/jobs/run-wave "
                "and async execution via POST ${SEO_WATERFALL_V2_URL}/v2/jobs/start to prevent HTTP 504 "
                "timeouts on long-running live generations."
            )
        nodes_contract.append(node_entry)

    contract: dict[str, Any] = {
        "architecture_version": ARCHITECTURE_VERSION,
        "contract_version": CONTRACT_VERSION,
        "subject_independent": True,
        "zero_hardcoded_model_ids": True,
        "orchestrator": "thin_7stage_runner",
        "total_fields_including_retired": len(reg["fields"]),
        "total_active_columns": len(active_fields),
        "total_retired_columns": len(retired_fields),
        "stage_field_counts": stage_field_counts_all,
        "external_routing_config_source": "waterfall-content-os/waterfall-content-os/data/imports/enterprise_v2/model_routing_config_v2.json",
        "spec_source": "waterfall-content-os/waterfall-content-os/data/imports/enterprise_v2/thin_7stage_orchestrator_spec.json",
        "excel_intake_spec_source": "waterfall-content-os/waterfall-content-os/data/imports/enterprise_v2/excel_intake_template_spec_v2.json",
        "exporter_script": "waterfall-content-os/waterfall-content-os/scripts/export_langflow_v2_7stage_flow.py",
        "flow_json_output": "waterfall-content-os/waterfall-content-os/data/imports/enterprise_v2/langflow_v2_7stage_flow.json",
        "runner_script": "waterfall-content-os/waterfall-content-os/scripts/run_enterprise_waterfall_7stage.py",
        "cloudrun_server_script": "waterfall-content-os/waterfall-content-os/scripts/waterfall_v2_cloudrun_server.py",
        "compatible_engines": ["langflow_v2", "langgraph", "cloud_workflows", "cloud_run_http", "cli"],
        "design_rule": (
            "Never embed column prompts or concrete model IDs inside Langflow nodes. Wire 1 leftmost Excel Base Intake node "
            "(L0_Excel_Base_Intake -> /v2/parse-excel-intake or /v2/run-excel-batch), optional pre-flight "
            "5-Agent Prompt Approval (A0) and Langfuse Adaptive Routing (R0) nodes, and 7 thin stage nodes "
            "(L1..L7 covering all 60 active v3 columns) invoking POST ${SEO_WATERFALL_V2_URL}/v2/run-stage with "
            "abstract capability_tier / render_tier resolution via external model_routing_config_v2.json."
        ),
        "env_placeholders": {
            "SEO_WATERFALL_V2_URL": "Base URL of Cloud Run service seo-waterfall-v2-runner (no trailing slash)",
            "SEO_WATERFALL_V2_AUTH_TOKEN": "Optional Bearer / OIDC ID token for authenticated Cloud Run invocation",
        },
        "abstract_tier_contract": {
            "capability_tiers": [
                "reasoning_tier",
                "writer_tier",
                "extractor_tier",
                "judge_tier",
                "deterministic_tool_tier",
            ],
            "render_tiers": [
                "image_render_tier",
                "video_render_tier",
                "tts_tier",
            ],
            "council_trigger_mode": "escalation_only",
            "resolution_source": "model_routing_config_v2.json (external runtime binding — zero concrete vendor model strings in flow/contract)",
        },
        "v4_8_runtime_gates": {
            "human_review": {
                "enforced_on": "POST ${SEO_WATERFALL_V2_URL}/v2/pre-publish-gate",
                "required_fields": ["approved_by", "approved_at"],
                "unapproved_status": "AWAITING_HUMAN_REVIEW",
                "approved_status": "APPROVED_FOR_PUBLISH",
            },
            "first_party_evidence": {
                "role": "E-E-A-T grounding input attached to L1-000/L1-905 and validated through drafting stages",
                "required_for_live_claims": True,
            },
            "research_brief": {
                "source": "search-silo",
                "fields": ["research_brief_path", "research_brief_sha256"],
                "purpose": "Verified external research brief binding for deterministic citation provenance",
            },
        },
        "leftmost_excel_intake": {
            "node_id": "L0_Excel_Base_Intake",
            "node_name": "L0_Excel_Base_Intake",
            "position": "leftmost (column index 1 / canvas x=0)",
            "parse_endpoint": "POST ${SEO_WATERFALL_V2_URL}/v2/parse-excel-intake",
            "batch_endpoint": "POST ${SEO_WATERFALL_V2_URL}/v2/run-excel-batch",
            "template_endpoint": "GET ${SEO_WATERFALL_V2_URL}/v2/excel-template",
            "supported_upload_modes": _sanitize_upload_modes(excel_spec.get("supported_upload_modes", {})),
            "total_columns_left_to_right": excel_spec.get("total_columns_left_to_right", len(active_fields)),
        },
        "dynamic_site_dna_adaptation": {
            "adapter_field_id": "L1-905",
            "adapter_field_name": l1_905.get("field_name", "dynamic_site_dna_and_prompt_adapter"),
            "stage_level": 1,
            "depends_on": l1_905.get("depends_on", ["L1-000", "L1-001", "L1-002", "L1-901", "L1-903", "L1-904"]),
            "capability_tier": l1_905_ec.get("capability_tier", "reasoning_tier"),
            "render_tier": l1_905_ec.get("render_tier"),
            "required_output_keys": l1_905_schema_req,
            "skeleton_version": "enterprise_v4_dynamic_skeleton_4.8",
            "downstream_hydration_slots": [
                "excel_base_brief",
                "overall_site_description",
                "content_type_profile",
                "main_keyword",
                "page_topics_and_outcome",
                "llm_adapted_site_dna",
            ],
            "self_reference_guard": (
                "L1-000..L1-905 never self-reference {{dynamic_site_dna_and_prompt_adapter}}; "
                "only strictly downstream columns (L1-005 and L2..L7) inject {{row.L1-905.dynamic_site_dna_and_prompt_adapter}}."
            ),
            "behavior": (
                "Executed per row inside Stage L1: infers exact domain vertical, regulated YMYL status, audience register, "
                "compliance guardrails, and visual aesthetic seed from Col A (L1-000) / Cols B-G, then dynamically hydrates "
                "system_instruction.dynamic_context_skeleton and dynamic_prompt across all downstream v3 columns."
            ),
            "skeleton_evolution_endpoint": "POST ${SEO_WATERFALL_V2_URL}/v2/evolve-skeletons",
        },
        "langfuse_adaptive_routing": {
            "node_id": "R0_Langfuse_Adaptive_Routing",
            "optimize_endpoint": "POST ${SEO_WATERFALL_V2_URL}/v2/optimize-routing",
            "leaderboard_endpoint": "GET ${SEO_WATERFALL_V2_URL}/v2/model-leaderboard",
            "column_wiring_audit_endpoint": "GET ${SEO_WATERFALL_V2_URL}/v2/column-wiring-audit",
            "prompt_approval_endpoint": "POST ${SEO_WATERFALL_V2_URL}/v2/approve-prompts",
            "media_validation_endpoint": "POST ${SEO_WATERFALL_V2_URL}/v2/validate-media-pack",
            "compile_render_jobs_endpoint": "POST ${SEO_WATERFALL_V2_URL}/v2/compile-render-jobs",
            "scheduled_self_improve_endpoint": "POST ${SEO_WATERFALL_V2_URL}/v2/scheduled-self-improve",
            "self_improve_ledger_endpoint": "GET ${SEO_WATERFALL_V2_URL}/v2/self-improve-ledger",
            "provider_circuit_status_endpoint": "GET ${SEO_WATERFALL_V2_URL}/v2/provider-circuit-status",
            "telemetry_strategy": "user_id_indexed_waterfall_filtering",
            "trace_user_id": "seo-waterfall-v3",
            "per_row_and_column_router": "langfuse_model_optimizer.resolve_row_and_column_routing(field_def, policy, site_dna, content_type)",
            "capabilities": [
                "Resolves abstract capability_tier and render_tier dynamically via external model_routing_config_v2.json",
                "Queries Langfuse traces via indexed userId=seo-waterfall-v3 for O(1) multi-tenant telemetry isolation",
                "Skips deterministic_tool columns (0 LLM calls; honest pre-publish tool states on L6-901..903, L4-909, L6-502, L6-515)",
                "Combines column telemetry policy with per-row L1-905 Site-DNA complexity & regulated YMYL escalation flags",
                "Triggers multi-model council deliberation strictly on escalation (first_pass_rate < 0.85, repair_rate > 0.25, YMYL, or force_council)",
                "Optimizes image_render_tier, video_render_tier, and tts_tier engines via Langfuse cohesion telemetry",
            ],
        },
        "endpoint_catalog": [
            {
                "method": "GET",
                "path": "/health",
                "url": "${SEO_WATERFALL_V2_URL}/health",
                "purpose": "Service readiness, active column count (60), validation rule count, and Langfuse connectivity mode.",
            },
            {
                "method": "GET",
                "path": "/v2/manifest",
                "url": "${SEO_WATERFALL_V2_URL}/v2/manifest",
                "purpose": "Inspect stage manifest, topological waves, capability_tier / render_tier bindings, and validation rules.",
            },
            {
                "method": "GET",
                "path": "/v2/column-wiring-audit",
                "url": "${SEO_WATERFALL_V2_URL}/v2/column-wiring-audit",
                "purpose": "Machine-verified audit of all 60 active v3 columns (tier decoupling, Langfuse tracing, dynamic skeletons, L->R refs, deterministic L6).",
            },
            {
                "method": "GET",
                "path": "/v2/excel-template",
                "url": "${SEO_WATERFALL_V2_URL}/v2/excel-template",
                "purpose": "Download subject-independent Excel intake template spec & CSV header skeleton (Cols A..G + 60 active columns).",
            },
            {
                "method": "POST",
                "path": "/v2/parse-excel-intake",
                "url": "${SEO_WATERFALL_V2_URL}/v2/parse-excel-intake",
                "purpose": "Parse single Col-A brief or multi-column Cols A..G intake into normalized row payloads + skeleton hydration preview.",
            },
            {
                "method": "POST",
                "path": "/v2/run-excel-batch",
                "url": "${SEO_WATERFALL_V2_URL}/v2/run-excel-batch",
                "purpose": "Execute multi-row .xlsx/.csv batch across all 60 active columns + 3 summary columns (63 cols) with optional per-row deliverable compilation. Supports v4.8.4 two-phase deferred media: defer_media=true skips L5 media columns in Phase 1, media_only=true runs only L5 in Phase 2.",
            },
            {
                "method": "POST",
                "path": "/v2/approve-prompts",
                "url": "${SEO_WATERFALL_V2_URL}/v2/approve-prompts",
                "purpose": "Run tier-routed 5-agent Langfuse prompt approval loop (A1 -> A5) with userId=seo-waterfall-v3 trace indexing.",
            },
            {
                "method": "POST",
                "path": "/v2/evolve-skeletons",
                "url": "${SEO_WATERFALL_V2_URL}/v2/evolve-skeletons",
                "purpose": "Run Langfuse-driven subject-independent skeleton evolution preserving all {{...}} slots.",
            },
            {
                "method": "GET",
                "path": "/v2/model-leaderboard",
                "url": "${SEO_WATERFALL_V2_URL}/v2/model-leaderboard",
                "purpose": "Inspect live Langfuse tier/model performance leaderboard and multimodal render routing.",
            },
            {
                "method": "POST",
                "path": "/v2/optimize-routing",
                "url": "${SEO_WATERFALL_V2_URL}/v2/optimize-routing",
                "purpose": "Refresh trace-indexed (userId=seo-waterfall-v3) Langfuse adaptive routing policy and optional Langfuse persistence.",
            },
            {
                "method": "POST",
                "path": "/v2/scheduled-self-improve",
                "url": "${SEO_WATERFALL_V2_URL}/v2/scheduled-self-improve",
                "purpose": "Atomic 15-minute autonomous self-improvement cycle: refresh Langfuse routing policy, diagnose weak/repaired columns, evolve subject-independent skeletons preserving {{...}} slots, and promote via 5-agent approval.",
            },
            {
                "method": "GET",
                "path": "/v2/self-improve-ledger",
                "url": "${SEO_WATERFALL_V2_URL}/v2/self-improve-ledger",
                "purpose": "Return durable GCS-synced skeleton evolution ledger summary and active routing override metadata.",
            },
            {
                "method": "GET",
                "path": "/v2/provider-circuit-status",
                "url": "${SEO_WATERFALL_V2_URL}/v2/provider-circuit-status",
                "purpose": "Return live depleted-model TTL circuit-breaker state and emergency cross-provider fallback models.",
            },
            {
                "method": "GET",
                "path": "/v2/system-readiness",
                "url": "${SEO_WATERFALL_V2_URL}/v2/system-readiness",
                "purpose": "Return unified production readiness scorecard (architecture version, column/schema coverage, wiring audit, circuit breaker, and self-improve ledger).",
            },
            {
                "method": "GET",
                "path": "/v2/published-artifacts",
                "url": "${SEO_WATERFALL_V2_URL}/v2/published-artifacts",
                "purpose": "List and group live GCS published artifact bundles via GCS JSON API with graceful offline fallback.",
            },
            {
                "method": "GET",
                "path": "/v2/dashboard",
                "url": "${SEO_WATERFALL_V2_URL}/v2/dashboard",
                "purpose": "Serve zero-dependency dark-mode HTML5 control center dashboard displaying live readiness, circuit-breaker, ledger, and published artifacts (supports ?format=json).",
            },
            {
                "method": "POST",
                "path": "/v2/jobs/start",
                "url": "${SEO_WATERFALL_V2_URL}/v2/jobs/start",
                "purpose": "Start async background masterpiece or excel_batch job returning job_id (HTTP 202) with per-stage GCS checkpointing.",
            },
            {
                "method": "GET",
                "path": "/v2/jobs/status",
                "url": "${SEO_WATERFALL_V2_URL}/v2/jobs/status",
                "purpose": "Poll live or GCS-persisted async job progress and final result by ?job_id=...",
            },
            {
                "method": "POST",
                "path": "/v2/jobs/run-wave",
                "url": "${SEO_WATERFALL_V2_URL}/v2/jobs/run-wave",
                "purpose": "Stateless bounded wave-stepping endpoint immune to 600s Cloud Run request limits and scale-to-zero.",
            },
            {
                "method": "GET",
                "path": "/v2/jobs/wave-plan",
                "url": "${SEO_WATERFALL_V2_URL}/v2/jobs/wave-plan",
                "purpose": "Return deterministic timeout-safe dependency-ordered wave schedule splitting heavy L4/L5 stages into sub-waves <= 4 LLM columns each. Supports v4.8.4 two-phase deferred media: ?defer_media=true skips L5 media columns in Phase 1 (content-first), ?media_only=true runs only L5 media columns in Phase 2 (deferred media studio).",
            },
            {
                "method": "POST",
                "path": "/v2/run-stage",
                "url": "${SEO_WATERFALL_V2_URL}/v2/run-stage",
                "purpose": "Execute a single thin stage pack (L1..L7) with resumable checkpoint state handoff.",
            },
            {
                "method": "POST",
                "path": "/v2/run-pipeline",
                "url": "${SEO_WATERFALL_V2_URL}/v2/run-pipeline",
                "purpose": "Execute contiguous stages (default L1 -> L7) across all active v3 columns and emit archetype-normalized masterpiece_score. Supports v4.8.4 two-phase deferred media: defer_media=true skips L5 media columns in Phase 1, media_only=true runs only L5 in Phase 2, prior_fields=dict hydrates from a previous content-first pass.",
            },
            {
                "method": "POST",
                "path": "/v2/validate-media-pack",
                "url": "${SEO_WATERFALL_V2_URL}/v2/validate-media-pack",
                "purpose": "Validate L5-901..L5-914 visual style lock, resolution floor, video continuity, SSML/prosody, -14.0 LUFS, and SRT monotonicity.",
            },
            {
                "method": "POST",
                "path": "/v2/compile-render-jobs",
                "url": "${SEO_WATERFALL_V2_URL}/v2/compile-render-jobs",
                "purpose": "Compile L5-902..L5-906 and L5-909..L5-914 into ready-to-submit TTS (tts_tier), image (image_render_tier), and scene video (video_render_tier) API render jobs.",
            },
            {
                "method": "POST",
                "path": "/v2/compile-cms-pack",
                "url": "${SEO_WATERFALL_V2_URL}/v2/compile-cms-pack",
                "purpose": "Compile draft-safe, subject-independent multi-CMS import payloads (wordpress_rest_v2, webflow_cms_v2, shopify_os2, nextjs_app_router) with HTML and @graph JSON-LD.",
            },
            {
                "method": "POST",
                "path": "/v2/build-interlinking-graph",
                "url": "${SEO_WATERFALL_V2_URL}/v2/build-interlinking-graph",
                "purpose": "Build connected hub-and-spoke cross-row sibling interlinking graph (nodes, directed_edges, pillar_slugs, orphan_slugs) from multi-row Excel/CSV intake.",
            },
            {
                "method": "POST",
                "path": "/v2/compile-site-cluster",
                "url": "${SEO_WATERFALL_V2_URL}/v2/compile-site-cluster",
                "purpose": "Compile multi-page site cluster package with valid sitemap.xml, 2026 GEO llms.txt, connected interlinking graph, and per-page internal link patches.",
            },
            {
                "method": "POST",
                "path": "/v2/compile-release-bundle",
                "url": "${SEO_WATERFALL_V2_URL}/v2/compile-release-bundle",
                "purpose": "Compile turnkey site release bundle wrapping site cluster (sitemap.xml, llms.txt, interlinking graph) with 2026 GEO robots.txt for search and AI retrieval bots.",
            },
            {
                "method": "POST",
                "path": "/v2/compile-seo-head",
                "url": "${SEO_WATERFALL_V2_URL}/v2/compile-seo-head",
                "purpose": "Compile HTML-escaped HTML5 head SEO/GEO tags (title, description, robots, canonical, OpenGraph, Twitter card, optional JSON-LD @graph).",
            },
            {
                "method": "POST",
                "path": "/v2/audit-html-seo",
                "url": "${SEO_WATERFALL_V2_URL}/v2/audit-html-seo",
                "purpose": "Run deterministic zero-LLM stdlib HTMLParser SEO/GEO audit on rendered HTML (title, meta, canonical, OG, Twitter, JSON-LD, headings, words, links, alt tags, 0-100 score).",
            },
            {
                "method": "POST",
                "path": "/v2/audit-prose-quality",
                "url": "${SEO_WATERFALL_V2_URL}/v2/audit-prose-quality",
                "purpose": "Run deterministic zero-LLM prose readability and anti-AI-slop audit (Flesch reading ease, sentence variance, banned clichés, keyword density, 0-100 score).",
            },
            {
                "method": "POST",
                "path": "/v2/pre-publish-gate",
                "url": "${SEO_WATERFALL_V2_URL}/v2/pre-publish-gate",
                "purpose": "Run unified deterministic one-shot pre-publish gate combining HTML SEO audit, prose readability/anti-slop audit, and media-pack readiness check.",
            },
            {
                "method": "POST",
                "path": "/v2/approve-human-review",
                "url": "${SEO_WATERFALL_V2_URL}/v2/approve-human-review",
                "purpose": "Record durable human-review approval (approved_by, approved_at, approval_id) synced to GCS for consumption by POST /v2/pre-publish-gate.",
            },
            {
                "method": "POST",
                "path": "/v2/validate-schema-graph",
                "url": "${SEO_WATERFALL_V2_URL}/v2/validate-schema-graph",
                "purpose": "Validate 2026 JSON-LD @graph entity schema from raw JSON-LD or HTML script tag, flagging retired FAQPage/HowTo types and missing @type/@id.",
            },
            {
                "method": "POST",
                "path": "/v2/assemble-deliverable",
                "url": "${SEO_WATERFALL_V2_URL}/v2/assemble-deliverable",
                "purpose": "Compile pipeline state into publication-ready Markdown, HTML, JSON-LD, Media/Voice pack, render job queue counts, and Site-DNA manifest.",
            },
            {
                "method": "POST",
                "path": "/v2/generate-masterpiece",
                "url": "${SEO_WATERFALL_V2_URL}/v2/generate-masterpiece",
                "purpose": "1-call turnkey endpoint: run L1..L7 pipeline, compute archetype-aware masterpiece_score, assemble deliverables, and optionally upload to GCS. Supports v4.8.4 two-phase deferred media: defer_media=true skips L5 in Phase 1, media_only=true runs only L5 in Phase 2, prior_fields=dict hydrates from a previous content-first pass.",
            },
        ],
        "python_entrypoint_api": {
            "module_path": "waterfall-content-os/waterfall-content-os/scripts/run_enterprise_waterfall_7stage.py",
            "functions": [
                {
                    "name": "get_stage_manifest",
                    "signature": "get_stage_manifest(content_type: str = 'landing_page_sales', stage_level: int | None = None) -> dict",
                    "purpose": "Inspect 60-column v3 stage counts, topological waves, capability_tier / render_tier bindings, and validation rules.",
                },
                {
                    "name": "parse_excel_intake_row",
                    "signature": "parse_excel_intake_row(raw_row: dict | str) -> dict",
                    "purpose": "Normalize single Col A (L1-000) brief or multi-column Cols A-G row into subject-independent intake dict.",
                },
                {
                    "name": "init_pipeline_state",
                    "signature": "init_pipeline_state(content_type: str, keyword: str, location: str = 'Global', ...) -> dict",
                    "purpose": "Create initial checkpoint JSON with Excel intake context, Site-DNA slots, and Google update window overlap tag.",
                },
                {
                    "name": "run_stage",
                    "signature": "run_stage(stage_level: int, state: dict, *, content_type: str | None = None, dry_run: bool = True, use_adaptive_routing: bool = True, ...) -> dict",
                    "purpose": "Execute one level pack (L1..L7) with deterministic_tool nodes, L1-905 Site-DNA hydration, self-healing validation, and escalation-only councils.",
                },
                {
                    "name": "run_pipeline",
                    "signature": "run_pipeline(*, content_type: str = 'landing_page_sales', keyword: str = '', location: str = 'Global', excel_base_brief: str | None = None, use_adaptive_routing: bool = True, ...) -> dict",
                    "purpose": "Execute contiguous stages (default L1 -> L7) across all active v3 columns and emit masterpiece_score.",
                },
            ],
        },
        "supported_content_types": supported_content_types,
        "checkpoint_handoff_schema": {
            "description": "Resumable JSON state object persisted to --state-file and passed between Langflow v2 / LangGraph / Cloud Workflows nodes via state_out -> state_in.",
            "required_fields": [
                "schema_version",
                "run_id",
                "content_type",
                "keyword",
                "location",
                "analysis_date",
                "google_update_window",
                "completed_stages",
                "current_stage",
                "fields",
                "fields_by_name",
                "field_metadata",
                "stage_reports",
                "validation_summary",
                "created_at",
                "updated_at",
            ],
            "field_contracts": {
                "schema_version": {"type": "string", "const": SCHEMA_VERSION},
                "run_id": {"type": "string", "example": "wf7-landing_page_sales-2026-12-24-1766534400"},
                "content_type": {"type": "string", "enum": sorted(supported_content_types.keys())},
                "keyword": {"type": "string"},
                "location": {"type": "string", "default": "Global"},
                "analysis_date": {"type": "string", "format": "date", "example": "2026-12-24"},
                "google_update_window": {"type": "object", "description": "Output of deterministic L1-902 update window check"},
                "completed_stages": {"type": "array", "items": {"type": "integer", "minimum": 1, "maximum": 7}},
                "current_stage": {"type": "integer", "minimum": 0, "maximum": 7},
                "fields": {"type": "object", "description": "Map of active v3 field_id (60 active columns incl. L1-905 Site-DNA) -> generated value"},
                "fields_by_name": {"type": "object", "description": "Map of field_name -> generated value for skeleton hydration"},
                "field_metadata": {"type": "object", "description": "Per-field tier resolution, Site-DNA routing overrides, dependencies, validation"},
                "stage_reports": {"type": "object", "description": "Per-stage execution summaries keyed by L1..L7"},
                "validation_summary": {"type": "object", "required": ["total_fields_executed", "passed_fields", "failed_fields", "hard_fail_fields"]},
                "masterpiece_score": {"type": "object", "description": "Emitted upon L7 completion (6-dimension composite + Site-DNA alignment)"},
            },
        },
        "intake_and_governance_nodes": [
            {
                "node_id": "L0_Excel_Base_Intake",
                "role": "leftmost_excel_base_intake",
                "endpoints": [
                    "POST ${SEO_WATERFALL_V2_URL}/v2/parse-excel-intake",
                    "POST ${SEO_WATERFALL_V2_URL}/v2/run-excel-batch",
                ],
                "outputs": ["intake_out"],
            },
            {
                "node_id": "A0_5Agent_Prompt_Approval",
                "role": "prompt_approval_trigger",
                "endpoints": ["POST ${SEO_WATERFALL_V2_URL}/v2/approve-prompts"],
                "min_agents_per_column": approval_manifest.get("min_agents_per_column_approval", 5),
                "outputs": ["approval_gate_out"],
            },
            {
                "node_id": "R0_Langfuse_Adaptive_Routing",
                "role": "langfuse_adaptive_routing_optimizer",
                "endpoints": [
                    "POST ${SEO_WATERFALL_V2_URL}/v2/optimize-routing",
                    "GET ${SEO_WATERFALL_V2_URL}/v2/model-leaderboard",
                ],
                "outputs": ["routing_policy_out"],
            },
        ],
        "nodes": nodes_contract,
        "edges": [
            {"from": "L0_Excel_Base_Intake", "to": "L1", "source_port": "intake_out", "target_port": "excel_intake_in", "halt_on_hard_fail": True},
            {"from": "A0_5Agent_Prompt_Approval", "to": "L1", "source_port": "approval_gate_out", "target_port": "approval_gate_in", "halt_on_hard_fail": True},
            {"from": "R0_Langfuse_Adaptive_Routing", "to": "L1", "source_port": "routing_policy_out", "target_port": "adaptive_routing_in", "halt_on_hard_fail": False},
            {"from": "L1", "to": "L2", "source_port": "state_out", "target_port": "state_in", "halt_on_hard_fail": True},
            {"from": "L2", "to": "L3", "source_port": "state_out", "target_port": "state_in", "halt_on_hard_fail": True},
            {"from": "L3", "to": "L4", "source_port": "state_out", "target_port": "state_in", "halt_on_hard_fail": True},
            {"from": "L4", "to": "L5", "source_port": "state_out", "target_port": "state_in", "halt_on_hard_fail": True},
            {"from": "L5", "to": "L6", "source_port": "state_out", "target_port": "state_in", "halt_on_hard_fail": True},
            {"from": "L6", "to": "L7", "source_port": "state_out", "target_port": "state_in", "halt_on_hard_fail": True},
        ],
        "full_pipeline_cli_examples": {
            "subject_independent_sales_dry_run": (
                "python waterfall-content-os/waterfall-content-os/scripts/run_enterprise_waterfall_7stage.py "
                "--content-type landing_page_sales --keyword \"<primary_keyword>\" --location \"Global\" "
                "--date 2026-12-24 --dry-run --state-file tmp/sales_state.json --output-json tmp/sales_output.json"
            ),
            "subject_independent_technical_deep_dive": (
                "python waterfall-content-os/waterfall-content-os/scripts/run_enterprise_waterfall_7stage.py "
                "--content-type technical_deep_dive --keyword \"<technical_topic_keyword>\" --location \"Global\" "
                "--date 2026-12-24 --dry-run --state-file tmp/deep_dive_state.json --output-json tmp/deep_dive_output.json"
            ),
            "resume_from_stage_4": (
                "python waterfall-content-os/waterfall-content-os/scripts/run_enterprise_waterfall_7stage.py "
                "--content-type landing_page_sales --start-stage 4 --end-stage 7 --dry-run "
                "--state-file tmp/sales_state.json --output-json tmp/sales_resumed.json"
            ),
        },
    }
    return contract


# ---------------------------------------------------------------------------
# Langflow v2 Flow JSON synthesis
# ---------------------------------------------------------------------------
def _template_field(
    *,
    field_type: str,
    name: str,
    display_name: str,
    value: Any,
    required: bool = True,
    advanced: bool = False,
    password: bool = False,
    multiline: bool = False,
    info: str = "",
    input_types: list[str] | None = None,
    options: list[str] | None = None,
) -> dict[str, Any]:
    spec: dict[str, Any] = {
        "type": field_type,
        "required": required,
        "placeholder": "",
        "list": False,
        "show": True,
        "readonly": False,
        "advanced": advanced,
        "password": password,
        "multiline": multiline,
        "name": name,
        "display_name": display_name,
        "value": value,
        "info": info,
    }
    if input_types is not None:
        spec["input_types"] = input_types
    if options is not None:
        spec["options"] = options
    return spec


def _code_field(code: str) -> dict[str, Any]:
    ast.parse(code)
    return {
        "type": "code",
        "required": True,
        "placeholder": "",
        "list": False,
        "show": True,
        "readonly": False,
        "advanced": True,
        "name": "code",
        "display_name": "Code",
        "value": code,
        "dynamic": True,
    }


def _build_l0_excel_intake_node(contract: dict[str, Any]) -> dict[str, Any]:
    node_id = "L0_Excel_Base_Intake"
    node_type = "WaterfallV2ExcelBaseIntakeNode"
    excel_cfg = contract["leftmost_excel_intake"]
    return {
        "id": node_id,
        "type": "genericNode",
        "position": {"x": 0, "y": 160},
        "data": {
            "id": node_id,
            "type": node_type,
            "node": {
                "display_name": "L0 — Excel Base Intake (Col A or Cols A-G)",
                "description": (
                    "Leftmost subject-independent Excel/CSV base intake node calling "
                    "POST ${SEO_WATERFALL_V2_URL}/v2/parse-excel-intake (single-row handoff to L1..L7) "
                    "or POST ${SEO_WATERFALL_V2_URL}/v2/run-excel-batch (multi-row 60-column v3 batch)."
                ),
                "icon": "file-spreadsheet",
                "base_classes": ["Data"],
                "outputs": [
                    {
                        "types": ["Data"],
                        "selected": "Data",
                        "name": "intake_out",
                        "display_name": "Normalized Intake Out",
                        "method": "run_excel_intake",
                    }
                ],
                "field_order": [
                    "service_url",
                    "auth_token",
                    "intake_mode",
                    "excel_base_brief",
                    "overall_site_description",
                    "content_type_profile",
                    "keyword",
                    "page_topics_and_outcome",
                    "location",
                    "site_base_url",
                    "csv_text",
                    "xlsx_base64",
                    "max_rows",
                    "dry_run",
                ],
                "template": {
                    "_type": "Component",
                    "code": _code_field(L0_EXCEL_INTAKE_COMPONENT_CODE),
                    "service_url": _template_field(
                        field_type="str",
                        name="service_url",
                        display_name="Waterfall v2 Service URL",
                        value="${SEO_WATERFALL_V2_URL}",
                        info="Env placeholder resolved from SEO_WATERFALL_V2_URL (no trailing slash).",
                    ),
                    "auth_token": _template_field(
                        field_type="str",
                        name="auth_token",
                        display_name="Auth Bearer / OIDC Token",
                        value="${SEO_WATERFALL_V2_AUTH_TOKEN}",
                        required=False,
                        password=True,
                        info="Optional Bearer/OIDC ID token resolved from SEO_WATERFALL_V2_AUTH_TOKEN.",
                    ),
                    "intake_mode": _template_field(
                        field_type="str",
                        name="intake_mode",
                        display_name="Intake Execution Mode",
                        value="parse_single_row",
                        options=["parse_single_row", "run_excel_batch"],
                    ),
                    "excel_base_brief": _template_field(
                        field_type="str",
                        name="excel_base_brief",
                        display_name="Col A: Excel Base Brief (L1-000)",
                        value="",
                        required=False,
                        multiline=True,
                    ),
                    "overall_site_description": _template_field(
                        field_type="str",
                        name="overall_site_description",
                        display_name="Col B: Overall Site Description (L1-903)",
                        value="",
                        required=False,
                        multiline=True,
                    ),
                    "content_type_profile": _template_field(
                        field_type="str",
                        name="content_type_profile",
                        display_name="Col C: Content Type Profile (L1-901)",
                        value="landing_page_sales",
                        options=sorted(contract["supported_content_types"].keys()),
                    ),
                    "keyword": _template_field(
                        field_type="str",
                        name="keyword",
                        display_name="Col D: Main Keyword (L1-001)",
                        value="",
                        required=False,
                    ),
                    "page_topics_and_outcome": _template_field(
                        field_type="str",
                        name="page_topics_and_outcome",
                        display_name="Col E: Topics & Desired Outcome (L1-904)",
                        value="",
                        required=False,
                        multiline=True,
                    ),
                    "location": _template_field(
                        field_type="str",
                        name="location",
                        display_name="Col F: Target Market / Location (L1-002)",
                        value="Global",
                        required=False,
                    ),
                    "site_base_url": _template_field(
                        field_type="str",
                        name="site_base_url",
                        display_name="Col G: Site Base URL (L1-007)",
                        value="",
                        required=False,
                    ),
                    "csv_text": _template_field(
                        field_type="str",
                        name="csv_text",
                        display_name="Optional Multi-Row CSV Upload",
                        value="",
                        required=False,
                        advanced=True,
                        multiline=True,
                    ),
                    "xlsx_base64": _template_field(
                        field_type="str",
                        name="xlsx_base64",
                        display_name="Optional Base64 .xlsx Workbook Upload",
                        value="",
                        required=False,
                        advanced=True,
                        multiline=True,
                    ),
                    "max_rows": _template_field(
                        field_type="int",
                        name="max_rows",
                        display_name="Batch Max Rows (optional)",
                        value=25,
                        required=False,
                        advanced=True,
                    ),
                    "dry_run": _template_field(
                        field_type="bool",
                        name="dry_run",
                        display_name="Dry Run",
                        value=True,
                    ),
                },
                "metadata": {
                    "role": "leftmost_excel_base_intake",
                    "subject_independent": True,
                    "total_columns_left_to_right": excel_cfg["total_columns_left_to_right"],
                    "supported_upload_modes": excel_cfg["supported_upload_modes"],
                    "http_config": {
                        "method": "POST",
                        "url": "${SEO_WATERFALL_V2_URL}/v2/parse-excel-intake",
                        "batch_url": "${SEO_WATERFALL_V2_URL}/v2/run-excel-batch",
                        "template_url": "${SEO_WATERFALL_V2_URL}/v2/excel-template",
                        "headers": {
                            "Content-Type": "application/json",
                            "Authorization": "Bearer ${SEO_WATERFALL_V2_AUTH_TOKEN}",
                        },
                        "request_body_template": {
                            "excel_base_brief": "<optional Col A brief>",
                            "overall_site_description": "<optional Col B site description>",
                            "content_type": "landing_page_sales",
                            "keyword": "<primary_keyword>",
                            "topic": "<topics_and_desired_outcome>",
                            "location": "Global",
                            "site_base_url": "<site_base_url>",
                        },
                        "batch_request_body_template": {
                            "csv_text": "<optional CSV text>",
                            "xlsx_base64": "<optional base64 .xlsx workbook>",
                            "dry_run": True,
                            "start_stage": 1,
                            "end_stage": 7,
                            "max_rows": 25,
                        },
                        "response_keys": ["status", "parsed_row_count", "rows", "skeleton_hydration_preview"],
                    },
                },
            },
        },
    }


def _build_approval_node(five_agents: list[dict[str, Any]], total_active: int) -> dict[str, Any]:
    node_id = "A0_5Agent_Prompt_Approval"
    node_type = "WaterfallV2PromptApprovalNode"
    return {
        "id": node_id,
        "type": "genericNode",
        "position": {"x": 420, "y": -180},
        "data": {
            "id": node_id,
            "type": node_type,
            "node": {
                "display_name": "A0 — 5-Agent Prompt Approval (A1 -> A5)",
                "description": (
                    f"Optional trigger node calling POST ${{SEO_WATERFALL_V2_URL}}/v2/approve-prompts to run "
                    f"tier-routed 5-agent Langfuse prompt approval (A1..A5) across {total_active} active v3 columns before Stage L1."
                ),
                "icon": "shield-check",
                "base_classes": ["Data"],
                "outputs": [
                    {
                        "types": ["Data"],
                        "selected": "Data",
                        "name": "approval_gate_out",
                        "display_name": "Approval Gate Out",
                        "method": "run_approval_gate",
                    }
                ],
                "field_order": [
                    "service_url",
                    "auth_token",
                    "run_approval",
                    "stage_level",
                    "field_id",
                    "limit",
                    "dry_run",
                    "fail_on_held_in_staging",
                ],
                "template": {
                    "_type": "Component",
                    "code": _code_field(APPROVAL_COMPONENT_CODE),
                    "service_url": _template_field(
                        field_type="str",
                        name="service_url",
                        display_name="Waterfall v2 Service URL",
                        value="${SEO_WATERFALL_V2_URL}",
                        info="Env placeholder resolved from SEO_WATERFALL_V2_URL (no trailing slash).",
                    ),
                    "auth_token": _template_field(
                        field_type="str",
                        name="auth_token",
                        display_name="Auth Bearer / OIDC Token",
                        value="${SEO_WATERFALL_V2_AUTH_TOKEN}",
                        required=False,
                        password=True,
                    ),
                    "run_approval": _template_field(
                        field_type="bool",
                        name="run_approval",
                        display_name="Run 5-Agent Prompt Approval",
                        value=True,
                    ),
                    "stage_level": _template_field(
                        field_type="str",
                        name="stage_level",
                        display_name="Stage Level Filter (optional)",
                        value="",
                        required=False,
                    ),
                    "field_id": _template_field(
                        field_type="str",
                        name="field_id",
                        display_name="Field ID Filter (optional)",
                        value="",
                        required=False,
                    ),
                    "limit": _template_field(
                        field_type="str",
                        name="limit",
                        display_name="Batch Limit (optional)",
                        value="",
                        required=False,
                    ),
                    "dry_run": _template_field(
                        field_type="bool",
                        name="dry_run",
                        display_name="Dry Run",
                        value=True,
                    ),
                    "fail_on_held_in_staging": _template_field(
                        field_type="bool",
                        name="fail_on_held_in_staging",
                        display_name="Halt If Columns Held In Staging",
                        value=False,
                    ),
                },
                "metadata": {
                    "role": "prompt_approval_trigger",
                    "total_active_columns": total_active,
                    "min_approval_score": 0.9,
                    "http_config": {
                        "method": "POST",
                        "url": "${SEO_WATERFALL_V2_URL}/v2/approve-prompts",
                        "headers": {
                            "Content-Type": "application/json",
                            "Authorization": "Bearer ${SEO_WATERFALL_V2_AUTH_TOKEN}",
                        },
                        "request_body_template": {
                            "field_id": None,
                            "stage_level": None,
                            "limit": None,
                            "dry_run": True,
                        },
                        "response_keys": [
                            "status",
                            "dry_run",
                            "min_agents_per_column",
                            "columns_evaluated",
                            "promoted_to_production",
                            "held_in_staging",
                            "langfuse_events_logged",
                            "results",
                        ],
                    },
                    "five_agents": [
                        {
                            "step": a["step"],
                            "agent_id": a["agent_id"],
                            "role": a["role"],
                            "capability_tier": a["capability_tier"],
                        }
                        for a in five_agents
                    ],
                },
            },
        },
    }


def _build_adaptive_routing_node(contract: dict[str, Any]) -> dict[str, Any]:
    node_id = "R0_Langfuse_Adaptive_Routing"
    node_type = "WaterfallV2LangfuseRoutingNode"
    routing_meta = contract["langfuse_adaptive_routing"]
    return {
        "id": node_id,
        "type": "genericNode",
        "position": {"x": 420, "y": 500},
        "data": {
            "id": node_id,
            "type": node_type,
            "node": {
                "display_name": "R0 — Langfuse Adaptive Routing Optimizer",
                "description": (
                    "Optional pre-flight node calling POST ${SEO_WATERFALL_V2_URL}/v2/optimize-routing "
                    "to refresh trace-indexed Langfuse tier & multimodal routing policies across 60 active v3 columns."
                ),
                "icon": "git-branch",
                "base_classes": ["Data"],
                "outputs": [
                    {
                        "types": ["Data"],
                        "selected": "Data",
                        "name": "routing_policy_out",
                        "display_name": "Adaptive Routing Policy Out",
                        "method": "run_optimize",
                    }
                ],
                "field_order": [
                    "service_url",
                    "auth_token",
                    "run_optimize_routing",
                    "persist_policy",
                    "dry_run",
                ],
                "template": {
                    "_type": "Component",
                    "code": _code_field(ADAPTIVE_ROUTING_COMPONENT_CODE),
                    "service_url": _template_field(
                        field_type="str",
                        name="service_url",
                        display_name="Waterfall v2 Service URL",
                        value="${SEO_WATERFALL_V2_URL}",
                        info="Env placeholder resolved from SEO_WATERFALL_V2_URL (no trailing slash).",
                    ),
                    "auth_token": _template_field(
                        field_type="str",
                        name="auth_token",
                        display_name="Auth Bearer / OIDC Token",
                        value="${SEO_WATERFALL_V2_AUTH_TOKEN}",
                        required=False,
                        password=True,
                    ),
                    "run_optimize_routing": _template_field(
                        field_type="bool",
                        name="run_optimize_routing",
                        display_name="Refresh Langfuse Routing Policy",
                        value=True,
                    ),
                    "persist_policy": _template_field(
                        field_type="bool",
                        name="persist_policy",
                        display_name="Persist Policy To Langfuse",
                        value=False,
                    ),
                    "dry_run": _template_field(
                        field_type="bool",
                        name="dry_run",
                        display_name="Dry Run",
                        value=True,
                    ),
                },
                "metadata": {
                    "role": "langfuse_adaptive_routing_optimizer",
                    "total_active_columns": contract["total_active_columns"],
                    "telemetry_strategy": routing_meta["telemetry_strategy"],
                    "per_row_and_column_router": routing_meta["per_row_and_column_router"],
                    "external_routing_config_source": contract["external_routing_config_source"],
                    "http_config": {
                        "method": "POST",
                        "url": "${SEO_WATERFALL_V2_URL}/v2/optimize-routing",
                        "leaderboard_url": "${SEO_WATERFALL_V2_URL}/v2/model-leaderboard",
                        "scheduled_self_improve_url": "${SEO_WATERFALL_V2_URL}/v2/scheduled-self-improve",
                        "headers": {
                            "Content-Type": "application/json",
                            "Authorization": "Bearer ${SEO_WATERFALL_V2_AUTH_TOKEN}",
                        },
                        "request_body_template": {
                            "dry_run": True,
                            "persist": False,
                        },
                        "response_keys": [
                            "status",
                            "policy_version",
                            "generated_at",
                            "telemetry_window",
                            "model_leaderboard",
                            "media_and_video_routing",
                            "langfuse_policy_persisted",
                            "sample_field_overrides",
                        ],
                    },
                },
            },
        },
    }


def _build_stage_node(contract_node: dict[str, Any], contract: dict[str, Any], x_pos: int) -> dict[str, Any]:
    lvl = int(contract_node["stage_level"])
    node_id = contract_node["node_name"]
    node_type = f"WaterfallV2Stage{lvl}Node"
    display_name = STAGE_DISPLAY_NAMES[lvl]
    active_count = int(contract_node["active_field_count"])

    if lvl == 1:
        code = L1_STAGE_COMPONENT_CODE
        field_order = [
            "excel_intake_in",
            "approval_gate_in",
            "adaptive_routing_in",
            "service_url",
            "auth_token",
            "content_type",
            "keyword",
            "location",
            "site_description",
            "analysis_date",
            "use_adaptive_routing",
            "dry_run",
            "halt_on_hard_fail",
            "stage_level",
        ]
        template: dict[str, Any] = {
            "_type": "Component",
            "code": _code_field(code),
            "excel_intake_in": _template_field(
                field_type="Data",
                name="excel_intake_in",
                display_name="Excel Base Intake In (from L0)",
                value=None,
                required=False,
                input_types=["Data"],
                info="Connected from L0_Excel_Base_Intake.intake_out.",
            ),
            "approval_gate_in": _template_field(
                field_type="Data",
                name="approval_gate_in",
                display_name="Prompt Approval Gate (optional)",
                value=None,
                required=False,
                input_types=["Data"],
                info="Connected from A0_5Agent_Prompt_Approval.approval_gate_out.",
            ),
            "adaptive_routing_in": _template_field(
                field_type="Data",
                name="adaptive_routing_in",
                display_name="Langfuse Adaptive Routing (optional)",
                value=None,
                required=False,
                input_types=["Data"],
                info="Connected from R0_Langfuse_Adaptive_Routing.routing_policy_out.",
            ),
            "service_url": _template_field(
                field_type="str",
                name="service_url",
                display_name="Waterfall v2 Service URL",
                value="${SEO_WATERFALL_V2_URL}",
                info="Env placeholder resolved from SEO_WATERFALL_V2_URL (no trailing slash).",
            ),
            "auth_token": _template_field(
                field_type="str",
                name="auth_token",
                display_name="Auth Bearer / OIDC Token",
                value="${SEO_WATERFALL_V2_AUTH_TOKEN}",
                required=False,
                password=True,
            ),
            "stage_level": _template_field(
                field_type="int",
                name="stage_level",
                display_name="Stage Level",
                value=1,
                advanced=True,
            ),
            "content_type": _template_field(
                field_type="str",
                name="content_type",
                display_name="Content Type Profile",
                value="landing_page_sales",
                options=sorted(contract["supported_content_types"].keys()),
            ),
            "keyword": _template_field(
                field_type="str",
                name="keyword",
                display_name="Main Keyword (override)",
                value="",
                required=False,
            ),
            "location": _template_field(
                field_type="str",
                name="location",
                display_name="Target Market / Location",
                value="Global",
                required=False,
            ),
            "site_description": _template_field(
                field_type="str",
                name="site_description",
                display_name="Overall Site Description (override)",
                value="",
                required=False,
                multiline=True,
            ),
            "analysis_date": _template_field(
                field_type="str",
                name="analysis_date",
                display_name="Analysis Date (YYYY-MM-DD)",
                value="2026-12-24",
            ),
            "use_adaptive_routing": _template_field(
                field_type="bool",
                name="use_adaptive_routing",
                display_name="Use Langfuse Adaptive Routing",
                value=True,
            ),
            "dry_run": _template_field(
                field_type="bool",
                name="dry_run",
                display_name="Dry Run",
                value=True,
            ),
            "halt_on_hard_fail": _template_field(
                field_type="bool",
                name="halt_on_hard_fail",
                display_name="Halt On HARD_FAIL",
                value=True,
            ),
        }
    else:
        prev_lvl = lvl - 1
        code = DOWNSTREAM_STAGE_COMPONENT_CODE_TEMPLATE.format(
            stage_level=lvl,
            prev_level=prev_lvl,
            display_name=display_name,
            field_count=active_count,
        )
        field_order = [
            "state_in",
            "service_url",
            "auth_token",
            "use_adaptive_routing",
            "dry_run",
            "halt_on_hard_fail",
            "stage_level",
        ]
        template = {
            "_type": "Component",
            "code": _code_field(code),
            "state_in": _template_field(
                field_type="Data",
                name="state_in",
                display_name=f"Checkpoint State In (from L{prev_lvl})",
                value=None,
                required=True,
                input_types=["Data"],
                info=f"Receives resumable checkpoint state from L{prev_lvl}.state_out.",
            ),
            "service_url": _template_field(
                field_type="str",
                name="service_url",
                display_name="Waterfall v2 Service URL",
                value="${SEO_WATERFALL_V2_URL}",
                info="Env placeholder resolved from SEO_WATERFALL_V2_URL (no trailing slash).",
            ),
            "auth_token": _template_field(
                field_type="str",
                name="auth_token",
                display_name="Auth Bearer / OIDC Token",
                value="${SEO_WATERFALL_V2_AUTH_TOKEN}",
                required=False,
                password=True,
            ),
            "stage_level": _template_field(
                field_type="int",
                name="stage_level",
                display_name="Stage Level",
                value=lvl,
                advanced=True,
            ),
            "use_adaptive_routing": _template_field(
                field_type="bool",
                name="use_adaptive_routing",
                display_name="Use Langfuse Adaptive Routing",
                value=True,
            ),
            "dry_run": _template_field(
                field_type="bool",
                name="dry_run",
                display_name="Dry Run",
                value=True,
            ),
            "halt_on_hard_fail": _template_field(
                field_type="bool",
                name="halt_on_hard_fail",
                display_name="Halt On HARD_FAIL",
                value=True,
            ),
        }

    node_meta: dict[str, Any] = {
        "role": "waterfall_stage",
        "stage_level": lvl,
        "stage_id": contract_node["node_id"],
        "active_field_count": active_count,
        "active_field_ids": contract_node["active_field_ids"],
        "execution_mode": contract_node["execution_mode"],
        "field_counts_by_content_type": contract_node["field_counts_by_content_type"],
        "capability_tiers_used": contract_node["capability_tiers_used"],
        "render_tiers_used": contract_node["render_tiers_used"],
        "deterministic_tool_fields": contract_node["deterministic_tool_fields"],
        "council_trigger_mode": contract_node["council_trigger_mode"],
        "escalation_eligible_council_fields": contract_node["escalation_eligible_council_fields"],
        "hard_fail_gates": contract_node["hard_fail_gates"],
        "checkpoint_handoff_fields": contract_node["checkpoint_handoff_fields"],
        "site_dna_hydration_source": "L1-905 (dynamic_site_dna_and_prompt_adapter)",
        "langfuse_adaptive_routing_enabled": True,
        "http_config": contract_node["invocations"]["http_cloudrun"],
    }
    if lvl == 1:
        node_meta["dynamic_site_dna_adaptation"] = contract["dynamic_site_dna_adaptation"]
    if lvl in (4, 5):
        node_meta["wave_stepping_endpoint"] = contract_node["wave_stepping_endpoint"]
        node_meta["async_job_endpoint"] = contract_node["async_job_endpoint"]
        node_meta["timeout_mitigation"] = contract_node["timeout_mitigation"]

    return {
        "id": node_id,
        "type": "genericNode",
        "position": {"x": x_pos, "y": 160},
        "data": {
            "id": node_id,
            "type": node_type,
            "node": {
                "display_name": display_name,
                "description": contract_node["description"],
                "icon": "layers",
                "base_classes": ["Data"],
                "outputs": [
                    {
                        "types": ["Data"],
                        "selected": "Data",
                        "name": "state_out",
                        "display_name": "Checkpoint State Out",
                        "method": "run_stage_node",
                    }
                ],
                "field_order": field_order,
                "template": template,
                "metadata": node_meta,
            },
        },
    }


def _build_edge(
    *,
    edge_id: str,
    source_id: str,
    source_type: str,
    source_output_name: str,
    target_id: str,
    target_field_name: str,
    handoff_field: str,
    halt_on_hard_fail: bool = True,
) -> dict[str, Any]:
    src_handle = {
        "dataType": source_type,
        "id": source_id,
        "name": source_output_name,
        "output_types": ["Data"],
    }
    tgt_handle = {
        "fieldName": target_field_name,
        "id": target_id,
        "inputTypes": ["Data"],
        "type": "Data",
    }
    return {
        "id": edge_id,
        "source": source_id,
        "target": target_id,
        "sourceHandle": json.dumps(src_handle, separators=(",", ":")),
        "targetHandle": json.dumps(tgt_handle, separators=(",", ":")),
        "data": {
            "sourceHandle": src_handle,
            "targetHandle": tgt_handle,
            "handoff_field": handoff_field,
            "halt_on_hard_fail": halt_on_hard_fail,
        },
        "animated": True,
    }


def build_langflow_v2_flow(
    contract: dict[str, Any], data_dir: Path | None = None
) -> dict[str, Any]:
    """Build the importable 10-node (L0 + A0 + R0 + L1..L7) Langflow v2 flow JSON for v3.0 (60 active cols)."""
    d_dir = data_dir or DEFAULT_DATA_DIR
    approval_manifest = json.loads(
        (d_dir / "langfuse_5agent_prompt_approval_manifest.json").read_text(encoding="utf-8")
    )

    stage_nodes_contract = sorted(contract["nodes"], key=lambda n: int(n["stage_level"]))
    l1_name = stage_nodes_contract[0]["node_name"]

    nodes: list[dict[str, Any]] = [
        _build_l0_excel_intake_node(contract),
        _build_approval_node(
            approval_manifest["five_agent_approval_flow"],
            int(contract["total_active_columns"]),
        ),
        _build_adaptive_routing_node(contract),
    ]

    for idx, cnode in enumerate(stage_nodes_contract):
        nodes.append(_build_stage_node(cnode, contract, x_pos=840 + idx * 420))

    edges: list[dict[str, Any]] = [
        _build_edge(
            edge_id="edge-L0-to-L1",
            source_id="L0_Excel_Base_Intake",
            source_type="WaterfallV2ExcelBaseIntakeNode",
            source_output_name="intake_out",
            target_id=l1_name,
            target_field_name="excel_intake_in",
            handoff_field="excel_intake",
            halt_on_hard_fail=True,
        ),
        _build_edge(
            edge_id="edge-A0-to-L1",
            source_id="A0_5Agent_Prompt_Approval",
            source_type="WaterfallV2PromptApprovalNode",
            source_output_name="approval_gate_out",
            target_id=l1_name,
            target_field_name="approval_gate_in",
            handoff_field="approval_gate",
            halt_on_hard_fail=True,
        ),
        _build_edge(
            edge_id="edge-R0-to-L1",
            source_id="R0_Langfuse_Adaptive_Routing",
            source_type="WaterfallV2LangfuseRoutingNode",
            source_output_name="routing_policy_out",
            target_id=l1_name,
            target_field_name="adaptive_routing_in",
            handoff_field="routing_policy",
            halt_on_hard_fail=False,
        ),
    ]

    for idx in range(len(stage_nodes_contract) - 1):
        src = stage_nodes_contract[idx]
        tgt = stage_nodes_contract[idx + 1]
        src_lvl = int(src["stage_level"])
        tgt_lvl = int(tgt["stage_level"])
        edges.append(
            _build_edge(
                edge_id=f"edge-L{src_lvl}-to-L{tgt_lvl}",
                source_id=src["node_name"],
                source_type=f"WaterfallV2Stage{src_lvl}Node",
                source_output_name="state_out",
                target_id=tgt["node_name"],
                target_field_name="state_in",
                handoff_field="state",
                halt_on_hard_fail=True,
            )
        )

    return {
        "id": "enterprise-waterfall-v2-7stage-flow",
        "name": "Enterprise Waterfall v4.8 (60 Active Cols) — Excel Intake + Site-DNA + 7-Stage Pipeline",
        "description": (
            "Turnkey subject-independent, tier-decoupled Langflow v2 flow for rolewf-langflow orchestrating "
            "L0_Excel_Base_Intake (/v2/parse-excel-intake or /v2/run-excel-batch), optional "
            "5-Agent Prompt Approval (A0) and Langfuse Adaptive Routing (R0), and 7 thin stage "
            "nodes (L1..L7 covering all 60 active v3 columns with per-row L1-905 Site-DNA adaptation, "
            "deterministic L6 tool checks, and escalation-only councils) over ${SEO_WATERFALL_V2_URL} "
            "with zero hardcoded URLs, secrets, or model IDs."
        ),
        "endpoint_name": "enterprise-waterfall-v2-7stage",
        "is_component": False,
        "last_tested_version": "2.0.0",
        "tags": [
            "enterprise-waterfall-v3",
            "60-columns",
            "tier-decoupled",
            "subject-independent",
            "excel-intake",
            "site-dna",
            "langfuse-adaptive-routing",
            "langflow-v2",
            "7-stage",
            "cloud-run",
        ],
        "metadata": {
            "architecture_version": contract["architecture_version"],
            "contract_version": contract["contract_version"],
            "subject_independent": True,
            "zero_hardcoded_model_ids": True,
            "total_active_columns": contract["total_active_columns"],
            "total_retired_columns": contract["total_retired_columns"],
            "stage_field_counts": contract["stage_field_counts"],
            "orchestrator": contract["orchestrator"],
            "contract_source": "waterfall-content-os/waterfall-content-os/data/imports/enterprise_v2/langflow_7stage_adapter_contract.json",
            "external_routing_config_source": contract["external_routing_config_source"],
            "target_service": "seo-waterfall-v2-runner",
            "design_rule": contract["design_rule"],
            "env_placeholders": contract["env_placeholders"],
            "abstract_tier_contract": contract["abstract_tier_contract"],
            "v4_8_runtime_gates": contract["v4_8_runtime_gates"],
            "leftmost_excel_intake": contract["leftmost_excel_intake"],
            "dynamic_site_dna_adaptation": contract["dynamic_site_dna_adaptation"],
            "langfuse_adaptive_routing": contract["langfuse_adaptive_routing"],
            "endpoint_catalog": contract["endpoint_catalog"],
            "supported_content_types": contract["supported_content_types"],
            "checkpoint_handoff_required_fields": contract["checkpoint_handoff_schema"]["required_fields"],
        },
        "data": {
            "viewport": {"x": 0, "y": 0, "zoom": 0.65},
            "nodes": nodes,
            "edges": edges,
        },
    }


def _find_forbidden_keys(obj: Any, path: str = "$") -> list[str]:
    hits: list[str] = []
    if isinstance(obj, dict):
        for k, v in obj.items():
            if k in FORBIDDEN_MODEL_KEYS:
                hits.append(f"{path}.{k}")
            hits.extend(_find_forbidden_keys(v, f"{path}.{k}"))
    elif isinstance(obj, list):
        for idx, item in enumerate(obj):
            hits.extend(_find_forbidden_keys(item, f"{path}[{idx}]"))
    return hits


def validate_artifacts(contract: dict[str, Any], flow: dict[str, Any]) -> None:
    """Self-verify 60-col counts, left-to-right wiring, Python AST, zero URLs/secrets/model IDs/subject bias."""
    assert contract["total_active_columns"] == 60, contract["total_active_columns"]
    assert contract["total_retired_columns"] == 176, contract["total_retired_columns"]
    assert contract["stage_field_counts"] == {
        "L1": 10,
        "L2": 6,
        "L3": 5,
        "L4": 14,
        "L5": 14,
        "L6": 7,
        "L7": 4,
    }, contract["stage_field_counts"]
    assert sum(contract["stage_field_counts"].values()) == 60
    catalog_paths = {(ep["method"], ep["path"]) for ep in contract.get("endpoint_catalog", [])}
    assert len(contract.get("endpoint_catalog", [])) == 36, f"Expected 36 catalog endpoints, got {len(contract.get('endpoint_catalog', []))}"
    for req_ep in (
        ("POST", "/v2/compile-render-jobs"),
        ("POST", "/v2/compile-cms-pack"),
        ("POST", "/v2/build-interlinking-graph"),
        ("POST", "/v2/compile-site-cluster"),
        ("POST", "/v2/compile-release-bundle"),
        ("POST", "/v2/compile-seo-head"),
        ("POST", "/v2/audit-html-seo"),
        ("POST", "/v2/audit-prose-quality"),
        ("POST", "/v2/pre-publish-gate"),
        ("POST", "/v2/approve-human-review"),
        ("POST", "/v2/validate-schema-graph"),
        ("GET", "/v2/published-artifacts"),
        ("GET", "/v2/dashboard"),
        ("POST", "/v2/scheduled-self-improve"),
        ("GET", "/v2/self-improve-ledger"),
        ("GET", "/v2/provider-circuit-status"),
        ("GET", "/v2/system-readiness"),
        ("POST", "/v2/jobs/start"),
        ("GET", "/v2/jobs/status"),
        ("POST", "/v2/jobs/run-wave"),
        ("GET", "/v2/jobs/wave-plan"),
    ):
        assert req_ep in catalog_paths, f"Missing {req_ep} in endpoint_catalog"

    nodes = flow["data"]["nodes"]
    edges = flow["data"]["edges"]
    assert len(nodes) == 10, f"Expected 10 nodes (L0 + A0 + R0 + L1..L7), got {len(nodes)}"
    assert len(edges) == 9, f"Expected 9 edges, got {len(edges)}"
    assert nodes[0]["id"] == "L0_Excel_Base_Intake"

    node_by_id = {n["id"]: n for n in nodes}
    for n in nodes:
        code = n["data"]["node"]["template"]["code"]["value"]
        ast.parse(code)
        assert n["data"]["node"]["template"]["service_url"]["value"] == "${SEO_WATERFALL_V2_URL}"
        assert n["data"]["node"]["template"]["auth_token"]["value"] == "${SEO_WATERFALL_V2_AUTH_TOKEN}"

    for e in edges:
        src = node_by_id[e["source"]]
        tgt = node_by_id[e["target"]]
        assert src["position"]["x"] < tgt["position"]["x"], f"Edge {e['id']} not left-to-right"
        assert json.loads(e["sourceHandle"])["id"] == e["source"]
        assert json.loads(e["targetHandle"])["id"] == e["target"]

    for label, obj in (("contract", contract), ("flow", flow)):
        key_hits = _find_forbidden_keys(obj)
        assert not key_hits, f"Forbidden concrete model key(s) in {label}: {key_hits[:5]}"
        dumped = json.dumps(obj, ensure_ascii=False)
        m_url = FORBIDDEN_LITERAL_RE.search(dumped)
        assert m_url is None, f"Forbidden literal {m_url.group(0)!r} found in {label}"
        m_bias = FORBIDDEN_INDUSTRY_BIAS_RE.search(dumped)
        assert m_bias is None, f"Forbidden industry-bias term {m_bias.group(0)!r} found in {label}"
        m_model = FORBIDDEN_MODEL_LITERAL_RE.search(dumped)
        assert m_model is None, f"Forbidden hardcoded model string {m_model.group(0)!r} found in {label}"


def export_all(data_dir: Path | None = None, *, dry_run: bool = False) -> dict[str, Any]:
    """Generate, validate, and optionally write both Langflow v2 JSON artifacts."""
    d_dir = data_dir or DEFAULT_DATA_DIR
    contract = build_adapter_contract(d_dir)
    flow = build_langflow_v2_flow(contract, d_dir)
    validate_artifacts(contract, flow)

    contract_path = d_dir / "langflow_7stage_adapter_contract.json"
    flow_path = d_dir / "langflow_v2_7stage_flow.json"

    if not dry_run:
        contract_path.write_text(
            json.dumps(contract, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
        )
        flow_path.write_text(
            json.dumps(flow, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
        )

    return {
        "status": "ok",
        "architecture_version": ARCHITECTURE_VERSION,
        "dry_run": dry_run,
        "total_active_columns": contract["total_active_columns"],
        "total_retired_columns": contract["total_retired_columns"],
        "stage_field_counts": contract["stage_field_counts"],
        "flow_node_count": len(flow["data"]["nodes"]),
        "flow_edge_count": len(flow["data"]["edges"]),
        "zero_hardcoded_model_ids": True,
        "contract_path": str(contract_path),
        "flow_path": str(flow_path),
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Export 60-column v3.0 Enterprise Waterfall Langflow v2 Flow JSON & Adapter Contract"
    )
    parser.add_argument(
        "--data-dir",
        type=Path,
        default=DEFAULT_DATA_DIR,
        help="Path to enterprise_v2 JSON registry directory.",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Build and validate in memory without writing output JSON files.",
    )
    args = parser.parse_args(argv)
    summary = export_all(data_dir=args.data_dir, dry_run=args.dry_run)
    print(json.dumps(summary, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
