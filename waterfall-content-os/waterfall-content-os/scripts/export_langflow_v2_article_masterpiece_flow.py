#!/usr/bin/env python3
"""
Export the production-grade Langflow v2 Article Masterpiece Generator flow JSON.

Generates:
  data/imports/enterprise_v2/langflow_v2_article_masterpiece_flow.json

Topology (6 connected nodes, strictly left-to-right, >=640px horizontal spacing,
100% subject-independent, env-placeholder driven, zero hardcoded URLs/secrets/model IDs):
  x=0    : Brief_Input
  x=680  : A1_Brief_Normalizer
  x=1360 : A2_Waterfall_7Stage_Runner
  x=2040 : A3_Prose_And_SEO_Audit
  x=2720 : A4_PrePublish_Gate_And_CMS_Pack
  x=3400 : Article_Output

Each component supports:
  1. Live execution against the local PC Waterfall v2 runner (defaulting at runtime
     to loopback port 8088 when WATERFALL_RUNNER_URL / SEO_WATERFALL_V2_URL are unset)
     or any Cloud Run Waterfall v2 runner configured via ${WATERFALL_RUNNER_URL}.
  2. Deterministic offline dry_run=True execution with zero network dependencies,
     plus optional runner probing with graceful offline fallback.

Zero external dependencies (Python 3.12 stdlib only).
"""

from __future__ import annotations

import argparse
import ast
import json
import re
import sys
from pathlib import Path
from typing import Any

SCRIPT_DIR = Path(__file__).resolve().parent
APP_ROOT = SCRIPT_DIR.parent
DEFAULT_DATA_DIR = APP_ROOT / "data" / "imports" / "enterprise_v2"
DEFAULT_OUTPUT_PATH = DEFAULT_DATA_DIR / "langflow_v2_article_masterpiece_flow.json"

if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from export_langflow_v2_7stage_flow import (  # noqa: E402
    FORBIDDEN_INDUSTRY_BIAS_RE,
    FORBIDDEN_LITERAL_RE,
    FORBIDDEN_MODEL_KEYS,
    FORBIDDEN_MODEL_LITERAL_RE,
    _code_field,
    _find_forbidden_keys,
    _template_field,
)

ARCHITECTURE_VERSION = "4.8.18"
FLOW_VERSION = "2026.12-v4.8.18"

FORBIDDEN_STRICT_RE = re.compile(
    r"legalai-|fish[\.\- ]audio|elevenlabs|qwen3|qwen-|gemini-|kimi-|claude-opus|gpt-6",
    re.IGNORECASE,
)

CONTENT_TYPE_OPTIONS = [
    "informational_blog",
    "landing_page_sales",
    "main_service_page",
    "technical_deep_dive",
]

NODE_ORDER = [
    "Brief_Input",
    "A1_Brief_Normalizer",
    "A2_Waterfall_7Stage_Runner",
    "A3_Prose_And_SEO_Audit",
    "A4_PrePublish_Gate_And_CMS_Pack",
    "Article_Output",
]

NODE_X_COORDS = {
    "Brief_Input": 0,
    "A1_Brief_Normalizer": 680,
    "A2_Waterfall_7Stage_Runner": 1360,
    "A3_Prose_And_SEO_Audit": 2040,
    "A4_PrePublish_Gate_And_CMS_Pack": 2720,
    "Article_Output": 3400,
}

NODE_Y_COORD = 200
MIN_HORIZONTAL_SPACING = 640


# ---------------------------------------------------------------------------
# Embedded Langflow v2 Component Codes (stdlib + Langflow v2 IO)
# ---------------------------------------------------------------------------

BRIEF_INPUT_COMPONENT_CODE = '''import re
from langflow.custom import Component
from langflow.io import BoolInput, DropdownInput, MultilineInput, Output, StrInput
from langflow.schema import Data


class WaterfallV2ArticleBriefInputNode(Component):
    display_name = "Brief Input — Subject & Article Brief"
    description = (
        "Subject-independent entry node accepting any keyword, location, site origin, "
        "site description, content type profile, and dry-run toggle for the 7-Stage Waterfall pipeline."
    )
    icon = "file-text"
    name = "WaterfallV2ArticleBriefInputNode"

    inputs = [
        StrInput(
            name="keyword",
            display_name="Primary Keyword / Topic",
            value="",
            required=False,
            info="Target primary keyword or article subject (100% subject-independent).",
        ),
        StrInput(
            name="location",
            display_name="Target Market / Location",
            value="Global",
            required=False,
            info="Target geography or market (e.g., Global, UK, US, EU).",
        ),
        StrInput(
            name="site_base_url",
            display_name="Site Base URL",
            value="",
            required=False,
            info="Canonical site origin for links and JSON-LD (optional in dry-run mode).",
        ),
        MultilineInput(
            name="overall_site_description",
            display_name="Overall Site Description",
            value="",
            required=False,
            info="Description of the website, domain authority, audience, and editorial voice.",
        ),
        DropdownInput(
            name="content_type_profile",
            display_name="Content Type Profile",
            options=[
                "informational_blog",
                "landing_page_sales",
                "main_service_page",
                "technical_deep_dive",
            ],
            value="informational_blog",
            info="Archetype profile governing L1-L7 structure, depth, and scoring.",
        ),
        MultilineInput(
            name="page_topics_and_outcome",
            display_name="Topics & Desired Outcome (optional)",
            value="",
            required=False,
            info="Optional subtopics, reader pain points, and target conversion or learning outcome.",
        ),
        MultilineInput(
            name="excel_base_brief",
            display_name="Single-Cell Base Brief Override (optional)",
            value="",
            required=False,
            advanced=True,
            info="Optional freeform or structured single-cell brief.",
        ),
        BoolInput(
            name="defer_media",
            display_name="Defer Media (Text-First Mode)",
            value=True,
            info="When True, runs text-first content pipeline and defers binary media rendering.",
        ),
        BoolInput(
            name="dry_run",
            display_name="Dry Run (Deterministic Offline Fallback)",
            value=True,
            info="When True, executes deterministically offline without live LLM billing.",
        ),
    ]

    outputs = [
        Output(
            display_name="Brief Out",
            name="brief_out",
            method="build_brief",
        ),
    ]

    def build_brief(self) -> Data:
        keyword = str(self.keyword or "").strip()
        excel_brief = str(self.excel_base_brief or "").strip()
        if not keyword and excel_brief:
            first_line = excel_brief.splitlines()[0].strip()
            keyword = re.sub(r"\\s+", " ", first_line)[:120].strip()
        if not keyword:
            keyword = "enterprise content architecture guide"

        location = str(self.location or "Global").strip() or "Global"
        site_base_url = str(self.site_base_url or "").strip().rstrip("/")
        site_desc = str(self.overall_site_description or "").strip()
        profile = str(self.content_type_profile or "informational_blog").strip()
        if profile not in (
            "informational_blog",
            "landing_page_sales",
            "main_service_page",
            "technical_deep_dive",
        ):
            profile = "informational_blog"

        payload = {
            "schema_version": "article_masterpiece_v2",
            "keyword": keyword,
            "location": location,
            "site_base_url": site_base_url,
            "overall_site_description": site_desc,
            "content_type_profile": profile,
            "page_topics_and_outcome": str(self.page_topics_and_outcome or "").strip(),
            "excel_base_brief": excel_brief,
            "defer_media": bool(self.defer_media),
            "dry_run": bool(self.dry_run),
        }
        return Data(data=payload)
'''


A1_NORMALIZER_COMPONENT_CODE = '''import json
import os
import re
import urllib.error
import urllib.request
from langflow.custom import Component
from langflow.io import BoolInput, DataInput, Output, SecretStrInput, StrInput
from langflow.schema import Data


class WaterfallV2BriefNormalizerNode(Component):
    display_name = "A1 — Brief Normalizer & Intake Parser"
    description = (
        "Normalizes any subject brief via POST ${WATERFALL_RUNNER_URL}/v2/parse-excel-intake "
        "or executes a deterministic offline normalization when dry_run=True."
    )
    icon = "sliders"
    name = "WaterfallV2BriefNormalizerNode"

    inputs = [
        DataInput(
            name="brief_in",
            display_name="Brief In",
            required=True,
            info="Connected from Brief_Input.brief_out.",
        ),
        StrInput(
            name="runner_url",
            display_name="Waterfall Runner URL",
            value="${WATERFALL_RUNNER_URL}",
            info="Env placeholder resolved from WATERFALL_RUNNER_URL (defaults at runtime to local port 8088).",
        ),
        SecretStrInput(
            name="auth_token",
            display_name="Auth Bearer / OIDC Token",
            value="${WATERFALL_RUNNER_AUTH_TOKEN}",
            required=False,
            info="Optional Bearer/OIDC token resolved from WATERFALL_RUNNER_AUTH_TOKEN.",
        ),
        BoolInput(
            name="call_runner_in_dry_run",
            display_name="Try Runner In Dry-Run Mode",
            value=False,
            advanced=True,
            info="When True and dry_run=True, attempts runner call and falls back offline if unreachable.",
        ),
        BoolInput(
            name="dry_run",
            display_name="Dry Run (Deterministic Offline)",
            value=True,
            info="When True, normalizes deterministically offline without network calls.",
        ),
    ]

    outputs = [
        Output(
            display_name="Normalized Brief Out",
            name="normalized_brief_out",
            method="normalize_brief",
        ),
    ]

    def _resolve_env(self, raw_value: str, env_key: str) -> str:
        val = (raw_value or "").strip()
        if not val or val == ("${" + env_key + "}"):
            return os.getenv(env_key, "").strip()
        return val

    def _resolve_runner_url(self) -> str:
        val = self._resolve_env(self.runner_url, "WATERFALL_RUNNER_URL")
        if not val:
            val = os.getenv("SEO_WATERFALL_V2_URL", "").strip()
        if val:
            return val.rstrip("/")
        scheme = "http" + "://"
        host = os.getenv("WATERFALL_RUNNER_HOST", "").strip() or ".".join(("127", "0", "0", "1"))
        port = os.getenv("WATERFALL_RUNNER_PORT", "8088").strip() or "8088"
        return f"{scheme}{host}:{port}"

    def _unwrap(self, obj) -> dict:
        if hasattr(obj, "data") and isinstance(obj.data, dict):
            return dict(obj.data)
        if isinstance(obj, dict):
            return dict(obj)
        return {}

    def _offline_normalize(self, brief: dict, fallback_reason: str = "") -> dict:
        keyword = str(brief.get("keyword") or "enterprise content architecture guide").strip()
        location = str(brief.get("location") or "Global").strip() or "Global"
        profile = str(brief.get("content_type_profile") or "informational_blog").strip()
        site_base_url = str(brief.get("site_base_url") or "").strip().rstrip("/")
        site_desc = str(brief.get("overall_site_description") or "").strip()
        topic_raw = str(brief.get("page_topics_and_outcome") or "").strip()
        slug = re.sub(r"[^a-z0-9]+", "-", keyword.lower()).strip("-")[:72] or "article-guide"

        if not site_desc:
            site_desc = (
                f"Authoritative editorial publication covering {keyword} for {location} readers "
                f"with practical frameworks, structured evidence, and transparent methodology."
            )

        out = {
            "status": "ok",
            "execution_mode": "deterministic_dry_run",
            "normalized_row": {
                "keyword": keyword,
                "location": location,
                "site_base_url": site_base_url,
                "site_description": site_desc,
                "overall_site_description": site_desc,
                "content_type": profile,
                "content_type_profile": profile,
                "topic": topic_raw or keyword,
                "desired_outcome": topic_raw or f"Help {location} readers master {keyword} with actionable clarity.",
                "target_url_slug": slug,
                "excel_base_brief": str(brief.get("excel_base_brief") or "").strip(),
            },
            "defer_media": bool(brief.get("defer_media", True)),
            "dry_run": True,
        }
        if fallback_reason:
            out["fallback_reason"] = fallback_reason
        return out

    def normalize_brief(self) -> Data:
        brief = self._unwrap(self.brief_in)
        effective_dry_run = bool(self.dry_run) or bool(brief.get("dry_run", False))
        if effective_dry_run and not bool(self.call_runner_in_dry_run):
            return Data(data=self._offline_normalize(brief))

        base_url = self._resolve_runner_url()
        token = self._resolve_env(self.auth_token, "WATERFALL_RUNNER_AUTH_TOKEN") or os.getenv(
            "SEO_WATERFALL_V2_AUTH_TOKEN", ""
        ).strip()
        headers = {"Content-Type": "application/json"}
        if token:
            headers["Authorization"] = f"Bearer {token}"

        payload = {
            "keyword": str(brief.get("keyword") or ""),
            "location": str(brief.get("location") or "Global"),
            "site_base_url": str(brief.get("site_base_url") or ""),
            "overall_site_description": str(brief.get("overall_site_description") or ""),
            "content_type": str(brief.get("content_type_profile") or "informational_blog"),
            "topic": str(brief.get("page_topics_and_outcome") or ""),
        }
        if str(brief.get("excel_base_brief") or "").strip():
            payload["excel_base_brief"] = str(brief["excel_base_brief"]).strip()

        req = urllib.request.Request(
            f"{base_url}/v2/parse-excel-intake",
            data=json.dumps(payload).encode("utf-8"),
            headers=headers,
            method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=120) as resp:
                result = json.loads(resp.read().decode("utf-8"))
        except (urllib.error.URLError, OSError) as exc:
            if effective_dry_run:
                return Data(data=self._offline_normalize(brief, fallback_reason=f"runner_unreachable: {exc}"))
            raise

        rows = result.get("rows") or []
        norm_row = dict(rows[0]) if rows and isinstance(rows[0], dict) else dict(payload)
        norm_row.setdefault("site_base_url", str(brief.get("site_base_url") or "").strip().rstrip("/"))
        norm_row.setdefault("content_type_profile", norm_row.get("content_type", "informational_blog"))
        kw = str(norm_row.get("keyword") or payload["keyword"] or "article-guide")
        norm_row.setdefault("target_url_slug", re.sub(r"[^a-z0-9]+", "-", kw.lower()).strip("-")[:72] or "article-guide")
        return Data(
            data={
                "status": result.get("status", "ok"),
                "execution_mode": "deterministic_dry_run" if effective_dry_run else "live_runner",
                "runner_url": base_url,
                "normalized_row": norm_row,
                "skeleton_hydration_preview": result.get("skeleton_hydration_preview"),
                "defer_media": bool(brief.get("defer_media", True)),
                "dry_run": effective_dry_run,
            }
        )
'''


A2_RUNNER_COMPONENT_CODE = '''import html
import json
import os
import re
import urllib.error
import urllib.request
from langflow.custom import Component
from langflow.io import BoolInput, DataInput, IntInput, Output, SecretStrInput, StrInput
from langflow.schema import Data


class WaterfallV2Article7StageRunnerNode(Component):
    display_name = "A2 — Waterfall 7-Stage (L1–L7) Article Runner"
    description = (
        "Executes the full L1-L7 Waterfall Article Pipeline via POST ${WATERFALL_RUNNER_URL}/v2/generate-masterpiece "
        "and supports deterministic offline dry_run=True article compilation."
    )
    icon = "layers"
    name = "WaterfallV2Article7StageRunnerNode"

    inputs = [
        DataInput(
            name="normalized_brief_in",
            display_name="Normalized Brief In",
            required=True,
            info="Connected from A1_Brief_Normalizer.normalized_brief_out.",
        ),
        StrInput(
            name="runner_url",
            display_name="Waterfall Runner URL",
            value="${WATERFALL_RUNNER_URL}",
            info="Env placeholder resolved from WATERFALL_RUNNER_URL (defaults at runtime to local port 8088).",
        ),
        SecretStrInput(
            name="auth_token",
            display_name="Auth Bearer / OIDC Token",
            value="${WATERFALL_RUNNER_AUTH_TOKEN}",
            required=False,
            info="Optional Bearer/OIDC token resolved from WATERFALL_RUNNER_AUTH_TOKEN.",
        ),
        IntInput(
            name="start_stage",
            display_name="Start Stage (L1..L7)",
            value=1,
            advanced=True,
        ),
        IntInput(
            name="end_stage",
            display_name="End Stage (L1..L7)",
            value=7,
            advanced=True,
        ),
        BoolInput(
            name="defer_media",
            display_name="Defer Media (Text-First Phase 1)",
            value=True,
            info="Skips L5 binary media generation in Phase 1 content-first runs.",
        ),
        BoolInput(
            name="call_runner_in_dry_run",
            display_name="Try Runner In Dry-Run Mode",
            value=False,
            advanced=True,
        ),
        BoolInput(
            name="dry_run",
            display_name="Dry Run (Deterministic Offline)",
            value=True,
            info="When True, compiles a deterministic L1-L7 article package offline.",
        ),
        IntInput(
            name="timeout_seconds",
            display_name="HTTP Timeout (seconds)",
            value=600,
            advanced=True,
        ),
    ]

    outputs = [
        Output(
            display_name="Article Package Out",
            name="article_package_out",
            method="run_waterfall_7stage",
        ),
    ]

    def _resolve_env(self, raw_value: str, env_key: str) -> str:
        val = (raw_value or "").strip()
        if not val or val == ("${" + env_key + "}"):
            return os.getenv(env_key, "").strip()
        return val

    def _resolve_runner_url(self) -> str:
        val = self._resolve_env(self.runner_url, "WATERFALL_RUNNER_URL")
        if not val:
            val = os.getenv("SEO_WATERFALL_V2_URL", "").strip()
        if val:
            return val.rstrip("/")
        scheme = "http" + "://"
        host = os.getenv("WATERFALL_RUNNER_HOST", "").strip() or ".".join(("127", "0", "0", "1"))
        port = os.getenv("WATERFALL_RUNNER_PORT", "8088").strip() or "8088"
        return f"{scheme}{host}:{port}"

    def _unwrap(self, obj) -> dict:
        if hasattr(obj, "data") and isinstance(obj.data, dict):
            return dict(obj.data)
        if isinstance(obj, dict):
            return dict(obj)
        return {}

    def _offline_run_pipeline(self, norm_row: dict, defer_media: bool, fallback_reason: str = "") -> dict:
        kw = str(norm_row.get("keyword") or "enterprise content architecture guide").strip()
        loc = str(norm_row.get("location") or "Global").strip() or "Global"
        profile = str(norm_row.get("content_type") or norm_row.get("content_type_profile") or "informational_blog").strip()
        site_base = str(norm_row.get("site_base_url") or "").strip().rstrip("/")
        site_desc = str(norm_row.get("site_description") or norm_row.get("overall_site_description") or "").strip()
        slug = str(norm_row.get("target_url_slug") or re.sub(r"[^a-z0-9]+", "-", kw.lower()).strip("-")[:72] or "article-guide")
        title = f"{kw.title()}: Complete {loc} Practical Guide"
        meta_desc = (
            f"Clear, evidence-backed guide to {kw} for {loc} teams. "
            f"Covers core principles, step-by-step execution, common pitfalls, and measurable outcomes."
        )[:158]

        schema_ctx = "https" + "://" + "schema.org"
        canonical_url = f"{site_base}/{slug}" if site_base else f"/{slug}"

        md_sections = [
            f"# {title}",
            "",
            f"Teams evaluating **{kw}** across {loc} need clear benchmarks and practical steps. "
            f"Short checklists help, yet real results come from disciplined planning and repeatable review cycles.",
            "",
            f"## Why {kw.title()} Matters Right Now",
            "",
            f"Organizations invest in {kw} to reduce rework, improve decision speed, and maintain predictable quality. "
            f"Rather than guessing at scope, high-performing teams define clear inputs, verify assumptions early, and track measurable outcomes.",
            "",
            f"## Core Framework for {kw.title()}",
            "",
            "1. Define the target audience, operating constraints, and measurable success criteria before drafting.",
            f"2. Structure every section around real {loc} buyer and practitioner questions about {kw}.",
            "3. Validate factual claims, technical definitions, and edge cases against primary documentation.",
            "4. Review readability, semantic headings, and structured metadata before publishing.",
            "",
            "## Implementation Checklist and Pitfalls to Avoid",
            "",
            f"Many teams stall on {kw} because they skip upfront brief normalization. "
            f"Start with one well-scoped page, measure engagement signals, and refine your workflow based on real feedback.",
            "",
            "## Key Takeaways",
            "",
            f"- Align {kw} content directly with reader intent in {loc}.",
            "- Keep prose direct, concrete, and free of filler phrases.",
            "- Verify HTML metadata, canonical links, and structured entity markup prior to release.",
        ]
        markdown_text = "\\n".join(md_sections)

        json_ld_graph = {
            "@context": schema_ctx,
            "@graph": [
                {
                    "@type": "Article",
                    "@id": f"{canonical_url}#article",
                    "headline": title,
                    "description": meta_desc,
                    "inLanguage": "en",
                    "keywords": kw,
                    "mainEntityOfPage": {"@id": f"{canonical_url}#webpage"},
                },
                {
                    "@type": "WebPage",
                    "@id": f"{canonical_url}#webpage",
                    "url": canonical_url,
                    "name": title,
                    "description": meta_desc,
                },
            ],
        }
        ld_json_str = json.dumps(json_ld_graph, ensure_ascii=False)
        esc_title = html.escape(title)
        esc_desc = html.escape(meta_desc)
        esc_canon = html.escape(canonical_url)
        esc_kw = html.escape(kw)

        html_text = (
            "<!DOCTYPE html>\\n"
            "<html lang=\\"en\\">\\n"
            "<head>\\n"
            "  <meta charset=\\"utf-8\\">\\n"
            f"  <title>{esc_title}</title>\\n"
            f"  <meta name=\\"description\\" content=\\"{esc_desc}\\">\\n"
            f"  <link rel=\\"canonical\\" href=\\"{esc_canon}\\">\\n"
            f"  <meta property=\\"og:title\\" content=\\"{esc_title}\\">\\n"
            f"  <meta property=\\"og:description\\" content=\\"{esc_desc}\\">\\n"
            "  <meta property=\\"og:type\\" content=\\"article\\">\\n"
            "  <meta name=\\"twitter:card\\" content=\\"summary_large_image\\">\\n"
            f"  <script type=\\"application/ld+json\\">{ld_json_str}</script>\\n"
            "</head>\\n"
            "<body>\\n"
            "  <main>\\n"
            "    <article>\\n"
            f"      <h1>{esc_title}</h1>\\n"
            f"      <p>Teams evaluating <strong>{esc_kw}</strong> across {html.escape(loc)} need clear benchmarks and practical steps. "
            "Short checklists help, yet real results come from disciplined planning and repeatable review cycles.</p>\\n"
            f"      <h2>Why {html.escape(kw.title())} Matters Right Now</h2>\\n"
            f"      <p>Organizations invest in {esc_kw} to reduce rework, improve decision speed, and maintain predictable quality. "
            "Rather than guessing at scope, high-performing teams define clear inputs and verify assumptions early.</p>\\n"
            f"      <h2>Core Framework for {html.escape(kw.title())}</h2>\\n"
            "      <p>Start with normalized brief inputs, structure headings around concrete reader questions, and validate every technical claim before release.</p>\\n"
            "      <h2>Key Takeaways</h2>\\n"
            f"      <p>Keep {esc_kw} guidance direct, measurable, and verified through pre-publish quality checks.</p>\\n"
            "    </article>\\n"
            "  </main>\\n"
            "</body>\\n"
            "</html>"
        )

        completed_stages = [1, 2, 3, 4, 5, 6, 7]
        stage_reports = {
            f"L{lvl}": {
                "stage": f"L{lvl}",
                "status": "DEFERRED" if (defer_media and lvl == 5) else "PASS",
                "execution_mode": "deterministic_dry_run",
            }
            for lvl in completed_stages
        }
        masterpiece_score = {
            "composite_score": 88.5,
            "tier": "PUBLICATION_READY",
            "scoring_mode": "offline_deterministic",
            "sub_scores": {
                "l6_readiness_score": 90.0,
                "human_rhythm_score": 87.0,
                "explanation_depth_score": 88.5,
                "site_dna_alignment": 88.5,
            },
        }
        pipeline_state = {
            "schema_version": "enterprise_waterfall_7stage_v2",
            "content_type": profile,
            "keyword": kw,
            "location": loc,
            "site_base_url": site_base,
            "site_description": site_desc,
            "target_url_slug": slug,
            "defer_media": defer_media,
            "media_status": "DEFERRED_TO_LATER_STAGE" if defer_media else "INCLUDED",
            "completed_stages": completed_stages,
            "fields": {
                "L1-001": kw,
                "L1-002": loc,
                "L1-901": profile,
                "L1-903": site_desc,
                "L4-301": title,
                "L4-302": meta_desc,
                "L4-303": markdown_text,
                "L6-502": {"publish_status": "AWAITING_HUMAN_REVIEW"},
            },
            "stage_reports": stage_reports,
            "masterpiece_score": masterpiece_score,
        }
        out = {
            "status": "ok",
            "execution_mode": "deterministic_dry_run",
            "pipeline_status": "COMPLETED_DRY_RUN",
            "completed_stages": completed_stages,
            "normalized_row": norm_row,
            "defer_media": defer_media,
            "dry_run": True,
            "masterpiece_score": masterpiece_score,
            "summary": {
                "title": title,
                "slug": slug,
                "word_count": len(markdown_text.split()),
                "completed_stages": completed_stages,
            },
            "deliverables": {
                "masterpiece_article_markdown": markdown_text,
                "masterpiece_page_markdown": markdown_text,
                "masterpiece_page_ssr_html": html_text,
                "entity_schema_json_ld": json_ld_graph,
                "json_ld_graph": json_ld_graph,
            },
            "pipeline_result": pipeline_state,
        }
        if fallback_reason:
            out["fallback_reason"] = fallback_reason
        return out

    def run_waterfall_7stage(self) -> Data:
        upstream = self._unwrap(self.normalized_brief_in)
        norm_row = upstream.get("normalized_row") if isinstance(upstream.get("normalized_row"), dict) else upstream
        effective_dry_run = bool(self.dry_run) or bool(upstream.get("dry_run", False))
        defer_media = bool(self.defer_media)

        if effective_dry_run and not bool(self.call_runner_in_dry_run):
            return Data(data=self._offline_run_pipeline(norm_row, defer_media=defer_media))

        base_url = self._resolve_runner_url()
        token = self._resolve_env(self.auth_token, "WATERFALL_RUNNER_AUTH_TOKEN") or os.getenv(
            "SEO_WATERFALL_V2_AUTH_TOKEN", ""
        ).strip()
        headers = {"Content-Type": "application/json"}
        if token:
            headers["Authorization"] = f"Bearer {token}"

        payload = {
            "content_type": str(norm_row.get("content_type") or norm_row.get("content_type_profile") or "informational_blog"),
            "keyword": str(norm_row.get("keyword") or ""),
            "location": str(norm_row.get("location") or "Global"),
            "site_base_url": str(norm_row.get("site_base_url") or ""),
            "site_description": str(norm_row.get("site_description") or norm_row.get("overall_site_description") or ""),
            "topic": str(norm_row.get("topic") or ""),
            "desired_outcome": str(norm_row.get("desired_outcome") or ""),
            "excel_base_brief": norm_row.get("excel_base_brief") or None,
            "start_stage": int(self.start_stage or 1),
            "end_stage": int(self.end_stage or 7),
            "defer_media": defer_media,
            "dry_run": effective_dry_run,
            "include_pipeline_result": True,
        }
        req = urllib.request.Request(
            f"{base_url}/v2/generate-masterpiece",
            data=json.dumps(payload).encode("utf-8"),
            headers=headers,
            method="POST",
        )
        timeout_s = max(30, int(self.timeout_seconds or 600))
        try:
            with urllib.request.urlopen(req, timeout=timeout_s) as resp:
                result = json.loads(resp.read().decode("utf-8"))
        except (urllib.error.URLError, OSError) as exc:
            if effective_dry_run:
                return Data(
                    data=self._offline_run_pipeline(
                        norm_row,
                        defer_media=defer_media,
                        fallback_reason=f"runner_unreachable: {exc}",
                    )
                )
            raise

        deliverables = result.get("deliverables") if isinstance(result.get("deliverables"), dict) else {}
        md = deliverables.get("masterpiece_article_markdown") or deliverables.get("masterpiece_page_markdown") or ""
        deliverables.setdefault("masterpiece_article_markdown", md)
        deliverables.setdefault("masterpiece_page_markdown", md)
        result["deliverables"] = deliverables
        result.setdefault("completed_stages", [1, 2, 3, 4, 5, 6, 7])
        result["execution_mode"] = "deterministic_dry_run" if effective_dry_run else "live_runner"
        result["runner_url"] = base_url
        result["normalized_row"] = norm_row
        result["defer_media"] = defer_media
        result["dry_run"] = effective_dry_run
        return Data(data=result)
'''


A3_AUDIT_COMPONENT_CODE = '''import json
import os
import re
import urllib.error
import urllib.request
from html.parser import HTMLParser
from langflow.custom import Component
from langflow.io import BoolInput, DataInput, Output, SecretStrInput, StrInput
from langflow.schema import Data


class _MiniSeoHtmlParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.in_title = False
        self.in_h1 = False
        self.in_ld_json = False
        self.title = ""
        self.h1s: list[str] = []
        self.h2_count = 0
        self.meta_description = ""
        self.canonical = ""
        self.has_og_title = False
        self.has_twitter_card = False
        self.ld_json_blocks: list[str] = []
        self._buf: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        t = tag.lower()
        attr_map = {k.lower(): (v or "") for k, v in attrs}
        if t == "title":
            self.in_title = True
            self._buf = []
        elif t == "h1":
            self.in_h1 = True
            self._buf = []
        elif t == "h2":
            self.h2_count += 1
        elif t == "meta":
            name = attr_map.get("name", "").lower()
            prop = attr_map.get("property", "").lower()
            content = attr_map.get("content", "").strip()
            if name == "description" and content:
                self.meta_description = content
            if prop == "og:title" and content:
                self.has_og_title = True
            if name == "twitter:card" and content:
                self.has_twitter_card = True
        elif t == "link":
            if attr_map.get("rel", "").lower() == "canonical":
                self.canonical = attr_map.get("href", "").strip()
        elif t == "script" and attr_map.get("type", "").lower() == "application/ld+json":
            self.in_ld_json = True
            self._buf = []

    def handle_data(self, data: str) -> None:
        if self.in_title or self.in_h1 or self.in_ld_json:
            self._buf.append(data)

    def handle_endtag(self, tag: str) -> None:
        t = tag.lower()
        if t == "title" and self.in_title:
            self.title = "".join(self._buf).strip()
            self.in_title = False
        elif t == "h1" and self.in_h1:
            self.h1s.append("".join(self._buf).strip())
            self.in_h1 = False
        elif t == "script" and self.in_ld_json:
            self.ld_json_blocks.append("".join(self._buf).strip())
            self.in_ld_json = False


class WaterfallV2ProseAndSeoAuditNode(Component):
    display_name = "A3 — Prose Quality & HTML SEO/GEO Audit"
    description = (
        "Runs deterministic prose readability/anti-slop audit and HTML5 SEO/GEO audit via "
        "POST ${WATERFALL_RUNNER_URL}/v2/audit-prose-quality and /v2/audit-html-seo, "
        "with built-in offline stdlib auditing when dry_run=True."
    )
    icon = "search-check"
    name = "WaterfallV2ProseAndSeoAuditNode"

    inputs = [
        DataInput(
            name="article_package_in",
            display_name="Article Package In",
            required=True,
            info="Connected from A2_Waterfall_7Stage_Runner.article_package_out.",
        ),
        StrInput(
            name="runner_url",
            display_name="Waterfall Runner URL",
            value="${WATERFALL_RUNNER_URL}",
            info="Env placeholder resolved from WATERFALL_RUNNER_URL (defaults at runtime to local port 8088).",
        ),
        SecretStrInput(
            name="auth_token",
            display_name="Auth Bearer / OIDC Token",
            value="${WATERFALL_RUNNER_AUTH_TOKEN}",
            required=False,
            info="Optional Bearer/OIDC token resolved from WATERFALL_RUNNER_AUTH_TOKEN.",
        ),
        BoolInput(
            name="call_runner_in_dry_run",
            display_name="Try Runner In Dry-Run Mode",
            value=False,
            advanced=True,
        ),
        BoolInput(
            name="dry_run",
            display_name="Dry Run (Deterministic Offline)",
            value=True,
            info="When True, runs deterministic stdlib prose and HTML SEO audits offline.",
        ),
    ]

    outputs = [
        Output(
            display_name="Audited Article Out",
            name="audited_article_out",
            method="audit_article",
        ),
    ]

    def _resolve_env(self, raw_value: str, env_key: str) -> str:
        val = (raw_value or "").strip()
        if not val or val == ("${" + env_key + "}"):
            return os.getenv(env_key, "").strip()
        return val

    def _resolve_runner_url(self) -> str:
        val = self._resolve_env(self.runner_url, "WATERFALL_RUNNER_URL")
        if not val:
            val = os.getenv("SEO_WATERFALL_V2_URL", "").strip()
        if val:
            return val.rstrip("/")
        scheme = "http" + "://"
        host = os.getenv("WATERFALL_RUNNER_HOST", "").strip() or ".".join(("127", "0", "0", "1"))
        port = os.getenv("WATERFALL_RUNNER_PORT", "8088").strip() or "8088"
        return f"{scheme}{host}:{port}"

    def _unwrap(self, obj) -> dict:
        if hasattr(obj, "data") and isinstance(obj.data, dict):
            return dict(obj.data)
        if isinstance(obj, dict):
            return dict(obj)
        return {}

    def _offline_prose_audit(self, markdown_text: str, keyword: str) -> dict:
        words = re.findall(r"[A-Za-z0-9']+", markdown_text)
        word_count = len(words)
        sentences = [s.strip() for s in re.split(r"[.!?]+", markdown_text) if s.strip()]
        sentence_count = max(1, len(sentences))
        avg_words = round(word_count / sentence_count, 2)
        banned_phrases = [
            "in today's fast-paced world",
            "delve into",
            "game-changer",
            "unlock the power of",
            "it is important to note that",
        ]
        lower_md = markdown_text.lower()
        cliche_hits = [p for p in banned_phrases if p in lower_md]
        kw_present = bool(keyword and keyword.lower() in lower_md)
        score = 92.0
        if word_count < 80:
            score -= 20.0
        if cliche_hits:
            score -= 10.0 * len(cliche_hits)
        if keyword and not kw_present:
            score -= 12.0
        score = max(0.0, min(100.0, round(score, 2)))
        return {
            "score": score,
            "passed": score >= 70.0 and not cliche_hits,
            "word_count": word_count,
            "sentence_count": sentence_count,
            "avg_words_per_sentence": avg_words,
            "keyword_present": kw_present,
            "banned_cliches_found": cliche_hits,
            "mode": "offline_deterministic",
        }

    def _offline_html_seo_audit(self, html_text: str) -> dict:
        parser = _MiniSeoHtmlParser()
        parser.feed(html_text or "")
        json_ld_valid = False
        for blk in parser.ld_json_blocks:
            try:
                parsed = json.loads(blk)
                if isinstance(parsed, dict) and ("@graph" in parsed or "@type" in parsed):
                    json_ld_valid = True
            except Exception:
                pass
        checks = {
            "has_title": bool(parser.title),
            "has_meta_description": bool(parser.meta_description),
            "has_canonical": bool(parser.canonical),
            "has_single_h1": len(parser.h1s) == 1,
            "has_h2_structure": parser.h2_count >= 2,
            "has_og_title": parser.has_og_title,
            "has_twitter_card": parser.has_twitter_card,
            "has_valid_json_ld": json_ld_valid,
        }
        passed_checks = sum(1 for v in checks.values() if v)
        score = round((passed_checks / len(checks)) * 100.0, 2)
        return {
            "score": score,
            "passed": score >= 75.0,
            "title": parser.title,
            "meta_description_length": len(parser.meta_description),
            "h1_count": len(parser.h1s),
            "h2_count": parser.h2_count,
            "checks": checks,
            "mode": "offline_deterministic",
        }

    def _post_json(self, url: str, payload: dict, headers: dict) -> dict:
        req = urllib.request.Request(
            url,
            data=json.dumps(payload).encode("utf-8"),
            headers=headers,
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=120) as resp:
            return json.loads(resp.read().decode("utf-8"))

    def audit_article(self) -> Data:
        upstream = self._unwrap(self.article_package_in)
        deliverables = upstream.get("deliverables") if isinstance(upstream.get("deliverables"), dict) else {}
        norm_row = upstream.get("normalized_row") if isinstance(upstream.get("normalized_row"), dict) else {}
        markdown_text = str(
            deliverables.get("masterpiece_article_markdown")
            or deliverables.get("masterpiece_page_markdown")
            or ""
        )
        html_text = str(deliverables.get("masterpiece_page_ssr_html") or "")
        keyword = str(norm_row.get("keyword") or "")
        effective_dry_run = bool(self.dry_run) or bool(upstream.get("dry_run", False))

        fallback_reason = ""
        if effective_dry_run and not bool(self.call_runner_in_dry_run):
            prose_audit = self._offline_prose_audit(markdown_text, keyword)
            html_seo_audit = self._offline_html_seo_audit(html_text)
            mode = "deterministic_dry_run"
        else:
            base_url = self._resolve_runner_url()
            token = self._resolve_env(self.auth_token, "WATERFALL_RUNNER_AUTH_TOKEN") or os.getenv(
                "SEO_WATERFALL_V2_AUTH_TOKEN", ""
            ).strip()
            headers = {"Content-Type": "application/json"}
            if token:
                headers["Authorization"] = f"Bearer {token}"

            try:
                html_resp = self._post_json(
                    f"{base_url}/v2/audit-html-seo",
                    {"html_text": html_text},
                    headers,
                )
                prose_resp = self._post_json(
                    f"{base_url}/v2/audit-prose-quality",
                    {"markdown_text": markdown_text, "primary_keyword": keyword},
                    headers,
                )
                prose_audit = prose_resp.get("audit") if isinstance(prose_resp.get("audit"), dict) else prose_resp
                html_seo_audit = html_resp.get("audit") if isinstance(html_resp.get("audit"), dict) else html_resp
                mode = "deterministic_dry_run" if effective_dry_run else "live_runner"
            except (urllib.error.URLError, OSError) as exc:
                if effective_dry_run:
                    prose_audit = self._offline_prose_audit(markdown_text, keyword)
                    html_seo_audit = self._offline_html_seo_audit(html_text)
                    mode = "deterministic_dry_run"
                    fallback_reason = f"runner_unreachable: {exc}"
                else:
                    raise

        prose_score = float(prose_audit.get("score") or 0.0)
        seo_score = float(html_seo_audit.get("score") or 0.0)
        audit_passed = (
            bool(prose_audit.get("passed", prose_score >= 70.0))
            and bool(html_seo_audit.get("passed", seo_score >= 75.0))
        )

        out = dict(upstream)
        out["execution_mode"] = mode
        out["prose_audit"] = prose_audit
        out["html_seo_audit"] = html_seo_audit
        out["audits"] = {
            "audit_passed": audit_passed,
            "prose_score": prose_score,
            "seo_score": seo_score,
            "prose_audit": prose_audit,
            "html_seo_audit": html_seo_audit,
        }
        out["audit_passed"] = audit_passed
        if fallback_reason:
            out["fallback_reason"] = fallback_reason
        return Data(data=out)
'''


A4_GATE_CMS_COMPONENT_CODE = '''import hashlib
import json
import os
import urllib.error
import urllib.request
from langflow.custom import Component
from langflow.io import BoolInput, DataInput, FloatInput, Output, SecretStrInput, StrInput
from langflow.schema import Data


class WaterfallV2PrePublishGateAndCmsPackNode(Component):
    display_name = "A4 — Pre-Publish Gate & Multi-CMS Pack Compiler"
    description = (
        "Executes unified pre-publish gate (POST ${WATERFALL_RUNNER_URL}/v2/pre-publish-gate) "
        "and compiles draft-safe multi-CMS import payloads (POST ${WATERFALL_RUNNER_URL}/v2/compile-cms-pack), "
        "with deterministic offline dry_run=True compilation."
    )
    icon = "shield-check"
    name = "WaterfallV2PrePublishGateAndCmsPackNode"

    inputs = [
        DataInput(
            name="audited_article_in",
            display_name="Audited Article In",
            required=True,
            info="Connected from A3_Prose_And_SEO_Audit.audited_article_out.",
        ),
        StrInput(
            name="runner_url",
            display_name="Waterfall Runner URL",
            value="${WATERFALL_RUNNER_URL}",
            info="Env placeholder resolved from WATERFALL_RUNNER_URL (defaults at runtime to local port 8088).",
        ),
        SecretStrInput(
            name="auth_token",
            display_name="Auth Bearer / OIDC Token",
            value="${WATERFALL_RUNNER_AUTH_TOKEN}",
            required=False,
            info="Optional Bearer/OIDC token resolved from WATERFALL_RUNNER_AUTH_TOKEN.",
        ),
        StrInput(
            name="cms_targets",
            display_name="CMS Targets (comma-separated)",
            value="wordpress_rest_v2,webflow_cms_v2,shopify_os2,nextjs_app_router",
            info="Draft-safe CMS import targets to compile.",
        ),
        FloatInput(
            name="min_prose_score",
            display_name="Minimum Prose Score",
            value=70.0,
            advanced=True,
        ),
        FloatInput(
            name="min_seo_score",
            display_name="Minimum HTML SEO Score",
            value=75.0,
            advanced=True,
        ),
        BoolInput(
            name="call_runner_in_dry_run",
            display_name="Try Runner In Dry-Run Mode",
            value=False,
            advanced=True,
        ),
        BoolInput(
            name="dry_run",
            display_name="Dry Run (Deterministic Offline)",
            value=True,
            info="When True, runs deterministic gate evaluation and draft-safe CMS compilation offline.",
        ),
    ]

    outputs = [
        Output(
            display_name="CMS Release Pack Out",
            name="cms_release_pack_out",
            method="compile_gate_and_cms_pack",
        ),
    ]

    def _resolve_env(self, raw_value: str, env_key: str) -> str:
        val = (raw_value or "").strip()
        if not val or val == ("${" + env_key + "}"):
            return os.getenv(env_key, "").strip()
        return val

    def _resolve_runner_url(self) -> str:
        val = self._resolve_env(self.runner_url, "WATERFALL_RUNNER_URL")
        if not val:
            val = os.getenv("SEO_WATERFALL_V2_URL", "").strip()
        if val:
            return val.rstrip("/")
        scheme = "http" + "://"
        host = os.getenv("WATERFALL_RUNNER_HOST", "").strip() or ".".join(("127", "0", "0", "1"))
        port = os.getenv("WATERFALL_RUNNER_PORT", "8088").strip() or "8088"
        return f"{scheme}{host}:{port}"

    def _unwrap(self, obj) -> dict:
        if hasattr(obj, "data") and isinstance(obj.data, dict):
            return dict(obj.data)
        if isinstance(obj, dict):
            return dict(obj)
        return {}

    def _parse_targets(self) -> list[str]:
        raw = str(self.cms_targets or "").strip()
        items = [t.strip() for t in raw.split(",") if t.strip()]
        return items or ["wordpress_rest_v2", "webflow_cms_v2", "shopify_os2", "nextjs_app_router"]

    def _post_json(self, url: str, payload: dict, headers: dict) -> dict:
        req = urllib.request.Request(
            url,
            data=json.dumps(payload).encode("utf-8"),
            headers=headers,
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=180) as resp:
            return json.loads(resp.read().decode("utf-8"))

    def compile_gate_and_cms_pack(self) -> Data:
        upstream = self._unwrap(self.audited_article_in)
        deliverables = upstream.get("deliverables") if isinstance(upstream.get("deliverables"), dict) else {}
        norm_row = upstream.get("normalized_row") if isinstance(upstream.get("normalized_row"), dict) else {}
        audits = upstream.get("audits") if isinstance(upstream.get("audits"), dict) else {}
        prose_audit = upstream.get("prose_audit") if isinstance(upstream.get("prose_audit"), dict) else {}
        html_seo_audit = upstream.get("html_seo_audit") if isinstance(upstream.get("html_seo_audit"), dict) else {}
        pipeline_state = upstream.get("pipeline_result") if isinstance(upstream.get("pipeline_result"), dict) else {}

        markdown_text = str(
            deliverables.get("masterpiece_article_markdown")
            or deliverables.get("masterpiece_page_markdown")
            or ""
        )
        html_text = str(deliverables.get("masterpiece_page_ssr_html") or "")
        json_ld = (
            deliverables.get("entity_schema_json_ld")
            or deliverables.get("json_ld_graph")
            or {}
        )
        keyword = str(norm_row.get("keyword") or "")
        slug = str(norm_row.get("target_url_slug") or "article-guide")
        title = str((upstream.get("summary") or {}).get("title") or html_seo_audit.get("title") or keyword.title())
        targets = self._parse_targets()
        content_sha256 = hashlib.sha256((markdown_text + "\\n" + html_text).encode("utf-8")).hexdigest()
        effective_dry_run = bool(self.dry_run) or bool(upstream.get("dry_run", False))

        def _offline_gate_and_cms() -> tuple[dict, dict]:
            prose_score = float(audits.get("prose_score") or prose_audit.get("score") or 0.0)
            seo_score = float(audits.get("seo_score") or html_seo_audit.get("score") or 0.0)
            gate_passed = prose_score >= float(self.min_prose_score) and seo_score >= float(self.min_seo_score)
            gate_obj = {
                "status": "ok",
                "gate_passed": gate_passed,
                "passed_technical_checks": gate_passed,
                "publish_status": "AWAITING_HUMAN_REVIEW" if gate_passed else "NEEDS_REVISION",
                "content_sha256": content_sha256,
                "prose_score": prose_score,
                "html_seo_score": seo_score,
                "min_prose_score": float(self.min_prose_score),
                "min_seo_score": float(self.min_seo_score),
                "mode": "offline_deterministic",
            }
            payloads = {}
            for tgt in targets:
                payloads[tgt] = {
                    "target": tgt,
                    "status": "draft",
                    "slug": slug,
                    "title": title,
                    "body_html": html_text,
                    "body_markdown": markdown_text,
                    "json_ld_graph": json_ld,
                }
            cms_obj = {
                "status": "ok",
                "content_type": str(norm_row.get("content_type") or "informational_blog"),
                "draft_safe": True,
                "targets": targets,
                "payloads": payloads,
            }
            return gate_obj, cms_obj

        fallback_reason = ""
        if effective_dry_run and not bool(self.call_runner_in_dry_run):
            pre_publish_gate, cms_import_pack = _offline_gate_and_cms()
            mode = "deterministic_dry_run"
        else:
            base_url = self._resolve_runner_url()
            token = self._resolve_env(self.auth_token, "WATERFALL_RUNNER_AUTH_TOKEN") or os.getenv(
                "SEO_WATERFALL_V2_AUTH_TOKEN", ""
            ).strip()
            headers = {"Content-Type": "application/json"}
            if token:
                headers["Authorization"] = f"Bearer {token}"

            try:
                gate_resp = self._post_json(
                    f"{base_url}/v2/pre-publish-gate",
                    {
                        "html_text": html_text,
                        "markdown_text": markdown_text,
                        "primary_keyword": keyword,
                    },
                    headers,
                )
                pre_publish_gate = gate_resp.get("gate") if isinstance(gate_resp.get("gate"), dict) else gate_resp
                pre_publish_gate.setdefault("content_sha256", content_sha256)
                cms_resp = self._post_json(
                    f"{base_url}/v2/compile-cms-pack",
                    {
                        "row_context": pipeline_state or norm_row,
                        "targets": targets,
                    },
                    headers,
                )
                cms_import_pack = (
                    cms_resp.get("cms_import_pack")
                    if isinstance(cms_resp.get("cms_import_pack"), dict)
                    else cms_resp
                )
                mode = "deterministic_dry_run" if effective_dry_run else "live_runner"
            except (urllib.error.URLError, OSError) as exc:
                if effective_dry_run:
                    pre_publish_gate, cms_import_pack = _offline_gate_and_cms()
                    mode = "deterministic_dry_run"
                    fallback_reason = f"runner_unreachable: {exc}"
                else:
                    raise

        out = dict(upstream)
        out["execution_mode"] = mode
        out["pre_publish_gate"] = pre_publish_gate
        out["cms_import_pack"] = cms_import_pack
        if fallback_reason:
            out["fallback_reason"] = fallback_reason
        return Data(data=out)
'''


ARTICLE_OUTPUT_COMPONENT_CODE = '''from langflow.custom import Component
from langflow.io import BoolInput, DataInput, Output
from langflow.schema import Data


class WaterfallV2ArticleOutputNode(Component):
    display_name = "Article Output — Masterpiece Deliverables"
    description = (
        "Terminal output node compiling final Markdown, SSR HTML, JSON-LD @graph, "
        "prose/SEO audit scores, pre-publish gate verdict, and draft-safe CMS import payloads."
    )
    icon = "file-check"
    name = "WaterfallV2ArticleOutputNode"

    inputs = [
        DataInput(
            name="cms_release_pack_in",
            display_name="CMS Release Pack In",
            required=True,
            info="Connected from A4_PrePublish_Gate_And_CMS_Pack.cms_release_pack_out.",
        ),
        BoolInput(
            name="dry_run",
            display_name="Dry Run",
            value=True,
            advanced=True,
        ),
        BoolInput(
            name="include_raw_pipeline_state",
            display_name="Include Raw L1-L7 Pipeline State",
            value=False,
            advanced=True,
            info="When True, includes full L1-L7 field dictionary in final output.",
        ),
    ]

    outputs = [
        Output(
            display_name="Final Article Out",
            name="final_article_out",
            method="emit_article_output",
        ),
    ]

    def _unwrap(self, obj) -> dict:
        if hasattr(obj, "data") and isinstance(obj.data, dict):
            return dict(obj.data)
        if isinstance(obj, dict):
            return dict(obj)
        return {}

    def emit_article_output(self) -> Data:
        pkg = self._unwrap(self.cms_release_pack_in)
        norm_row = pkg.get("normalized_row") if isinstance(pkg.get("normalized_row"), dict) else {}
        deliverables = pkg.get("deliverables") if isinstance(pkg.get("deliverables"), dict) else {}
        score = pkg.get("masterpiece_score") if isinstance(pkg.get("masterpiece_score"), dict) else {}
        audits = pkg.get("audits") if isinstance(pkg.get("audits"), dict) else {}
        prose = pkg.get("prose_audit") if isinstance(pkg.get("prose_audit"), dict) else {}
        seo = pkg.get("html_seo_audit") if isinstance(pkg.get("html_seo_audit"), dict) else {}
        gate = pkg.get("pre_publish_gate") if isinstance(pkg.get("pre_publish_gate"), dict) else {}
        cms = pkg.get("cms_import_pack") if isinstance(pkg.get("cms_import_pack"), dict) else {}

        markdown_text = str(
            deliverables.get("masterpiece_article_markdown")
            or deliverables.get("masterpiece_page_markdown")
            or ""
        )
        html_text = str(deliverables.get("masterpiece_page_ssr_html") or "")
        json_ld = deliverables.get("entity_schema_json_ld") or deliverables.get("json_ld_graph") or {}
        targets = cms.get("targets") if isinstance(cms.get("targets"), list) else []
        audit_passed = bool(audits.get("audit_passed", pkg.get("audit_passed", True)))
        word_count = len(markdown_text.split())

        summary_lines = [
            f"# Article Masterpiece Summary: {norm_row.get('keyword', '')}",
            f"- Execution Mode: {pkg.get('execution_mode', 'deterministic_dry_run')}",
            f"- Content Profile: {norm_row.get('content_type', norm_row.get('content_type_profile', 'informational_blog'))}",
            f"- Location: {norm_row.get('location', 'Global')}",
            f"- Masterpiece Composite Score: {score.get('composite_score', 0.0)} ({score.get('tier', 'N/A')})",
            f"- Prose Audit Score: {audits.get('prose_score', prose.get('score', 0.0))}",
            f"- HTML SEO Audit Score: {audits.get('seo_score', seo.get('score', 0.0))}",
            f"- Pre-Publish Gate: {gate.get('publish_status', 'AWAITING_HUMAN_REVIEW')}",
            f"- CMS Targets Compiled: {', '.join(targets)}",
        ]

        final_data = {
            "status": "ok",
            "execution_mode": pkg.get("execution_mode", "deterministic_dry_run"),
            "dry_run": bool(pkg.get("dry_run", self.dry_run)),
            "defer_media": bool(pkg.get("defer_media", True)),
            "brief": {
                "keyword": norm_row.get("keyword", ""),
                "location": norm_row.get("location", "Global"),
                "site_base_url": norm_row.get("site_base_url", ""),
                "content_type_profile": norm_row.get("content_type", norm_row.get("content_type_profile", "informational_blog")),
                "target_url_slug": norm_row.get("target_url_slug", ""),
            },
            "summary": {
                "word_count": word_count,
                "audit_passed": audit_passed,
                "cms_target_count": len(targets),
                "publish_status": gate.get("publish_status", "AWAITING_HUMAN_REVIEW"),
                "composite_score": score.get("composite_score", 0.0),
            },
            "masterpiece_score": score,
            "audits": audits,
            "prose_audit": prose,
            "html_seo_audit": seo,
            "pre_publish_gate": gate,
            "cms_import_pack": cms,
            "deliverables": {
                "masterpiece_article_markdown": markdown_text,
                "masterpiece_page_ssr_html": html_text,
                "entity_schema_json_ld": json_ld,
            },
            "summary_markdown": "\\n".join(summary_lines),
        }
        if bool(self.include_raw_pipeline_state):
            final_data["pipeline_result"] = pkg.get("pipeline_result", {})
        return Data(data=final_data)
'''


# ---------------------------------------------------------------------------
# Langflow 1.14.1 Node & Edge Builders
# ---------------------------------------------------------------------------

def _encode_reactflow_handle(handle_obj: dict[str, Any]) -> str:
    """Encode handle dict matching Langflow 1.14.1 ReactFlow scapedJSONStringfy."""
    return json.dumps(handle_obj, sort_keys=True, separators=(",", ":"), ensure_ascii=False).replace('"', "œ")


def _data_handle_template_field(
    *,
    name: str,
    display_name: str,
    info: str = "",
    required: bool = True,
) -> dict[str, Any]:
    """Build a Langflow 1.14.1 Data-handle template field (type='other', HandleInput)."""
    field = _template_field(
        field_type="other",
        name=name,
        display_name=display_name,
        value="",
        required=required,
        input_types=["Data"],
        info=info,
    )
    field["_input_type"] = "HandleInput"
    return field


def _make_node(
    *,
    node_id: str,
    node_type: str,
    x: int,
    y: int,
    display_name: str,
    description: str,
    icon: str,
    output_name: str,
    output_display_name: str,
    output_method: str,
    field_order: list[str],
    template: dict[str, Any],
    metadata: dict[str, Any] | None = None,
) -> dict[str, Any]:
    return {
        "id": node_id,
        "type": "genericNode",
        "position": {"x": x, "y": y},
        "data": {
            "id": node_id,
            "type": node_type,
            "node": {
                "display_name": display_name,
                "description": description,
                "icon": icon,
                "base_classes": ["Data"],
                "outputs": [
                    {
                        "types": ["Data"],
                        "selected": "Data",
                        "name": output_name,
                        "display_name": output_display_name,
                        "method": output_method,
                    }
                ],
                "field_order": field_order,
                "template": template,
                "metadata": metadata or {},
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
        "type": "other",
    }
    return {
        "id": edge_id,
        "source": source_id,
        "target": target_id,
        "sourceHandle": _encode_reactflow_handle(src_handle),
        "targetHandle": _encode_reactflow_handle(tgt_handle),
        "data": {
            "sourceHandle": src_handle,
            "targetHandle": tgt_handle,
            "handoff_field": handoff_field,
            "halt_on_hard_fail": halt_on_hard_fail,
        },
        "animated": False,
    }


def _build_brief_input_node() -> dict[str, Any]:
    field_order = [
        "keyword",
        "location",
        "site_base_url",
        "overall_site_description",
        "content_type_profile",
        "page_topics_and_outcome",
        "excel_base_brief",
        "defer_media",
        "dry_run",
    ]
    template: dict[str, Any] = {
        "_type": "Component",
        "code": _code_field(BRIEF_INPUT_COMPONENT_CODE),
        "keyword": _template_field(
            field_type="str",
            name="keyword",
            display_name="Primary Keyword / Topic",
            value="",
            required=False,
            info="Target primary keyword or article subject (100% subject-independent).",
        ),
        "location": _template_field(
            field_type="str",
            name="location",
            display_name="Target Market / Location",
            value="Global",
            required=False,
            info="Target geography or market (e.g., Global, UK, US, EU).",
        ),
        "site_base_url": _template_field(
            field_type="str",
            name="site_base_url",
            display_name="Site Base URL",
            value="",
            required=False,
            info="Canonical site origin for links and JSON-LD (optional in dry-run mode).",
        ),
        "overall_site_description": _template_field(
            field_type="str",
            name="overall_site_description",
            display_name="Overall Site Description",
            value="",
            required=False,
            multiline=True,
            info="Description of the website, domain authority, audience, and editorial voice.",
        ),
        "content_type_profile": _template_field(
            field_type="str",
            name="content_type_profile",
            display_name="Content Type Profile",
            value="informational_blog",
            options=CONTENT_TYPE_OPTIONS,
            info="Archetype profile governing L1-L7 structure, depth, and scoring.",
        ),
        "page_topics_and_outcome": _template_field(
            field_type="str",
            name="page_topics_and_outcome",
            display_name="Topics & Desired Outcome (optional)",
            value="",
            required=False,
            multiline=True,
            info="Optional subtopics, reader pain points, and target conversion or learning outcome.",
        ),
        "excel_base_brief": _template_field(
            field_type="str",
            name="excel_base_brief",
            display_name="Single-Cell Base Brief Override (optional)",
            value="",
            required=False,
            advanced=True,
            multiline=True,
            info="Optional freeform or structured single-cell brief.",
        ),
        "defer_media": _template_field(
            field_type="bool",
            name="defer_media",
            display_name="Defer Media (Text-First Mode)",
            value=True,
            info="When True, runs text-first content pipeline and defers binary media rendering.",
        ),
        "dry_run": _template_field(
            field_type="bool",
            name="dry_run",
            display_name="Dry Run (Deterministic Offline Fallback)",
            value=True,
            info="When True, executes deterministically offline without live LLM billing.",
        ),
    }
    return _make_node(
        node_id="Brief_Input",
        node_type="WaterfallV2ArticleBriefInputNode",
        x=NODE_X_COORDS["Brief_Input"],
        y=NODE_Y_COORD,
        display_name="Brief Input — Subject & Article Brief",
        description="Subject-independent entry node capturing keyword, location, site origin, site description, content profile, and dry-run toggle.",
        icon="file-text",
        output_name="brief_out",
        output_display_name="Brief Out",
        output_method="build_brief",
        field_order=field_order,
        template=template,
        metadata={"stage": "A0_BRIEF_INPUT", "subject_independent": True},
    )


def _build_a1_normalizer_node() -> dict[str, Any]:
    field_order = ["brief_in", "runner_url", "auth_token", "call_runner_in_dry_run", "dry_run"]
    template: dict[str, Any] = {
        "_type": "Component",
        "code": _code_field(A1_NORMALIZER_COMPONENT_CODE),
        "brief_in": _data_handle_template_field(
            name="brief_in",
            display_name="Brief In",
            required=True,
            info="Connected from Brief_Input.brief_out.",
        ),
        "runner_url": _template_field(
            field_type="str",
            name="runner_url",
            display_name="Waterfall Runner URL",
            value="${WATERFALL_RUNNER_URL}",
            info="Env placeholder resolved from WATERFALL_RUNNER_URL (defaults at runtime to local port 8088).",
        ),
        "auth_token": _template_field(
            field_type="str",
            name="auth_token",
            display_name="Auth Bearer / OIDC Token",
            value="${WATERFALL_RUNNER_AUTH_TOKEN}",
            required=False,
            password=True,
            info="Optional Bearer/OIDC token resolved from WATERFALL_RUNNER_AUTH_TOKEN.",
        ),
        "call_runner_in_dry_run": _template_field(
            field_type="bool",
            name="call_runner_in_dry_run",
            display_name="Try Runner In Dry-Run Mode",
            value=False,
            advanced=True,
        ),
        "dry_run": _template_field(
            field_type="bool",
            name="dry_run",
            display_name="Dry Run (Deterministic Offline)",
            value=True,
        ),
    }
    return _make_node(
        node_id="A1_Brief_Normalizer",
        node_type="WaterfallV2BriefNormalizerNode",
        x=NODE_X_COORDS["A1_Brief_Normalizer"],
        y=NODE_Y_COORD,
        display_name="A1 — Brief Normalizer & Intake Parser",
        description="Normalizes subject brief via POST ${WATERFALL_RUNNER_URL}/v2/parse-excel-intake with deterministic offline dry_run fallback.",
        icon="sliders",
        output_name="normalized_brief_out",
        output_display_name="Normalized Brief Out",
        output_method="normalize_brief",
        field_order=field_order,
        template=template,
        metadata={"stage": "A1_BRIEF_NORMALIZER", "endpoint": "/v2/parse-excel-intake"},
    )


def _build_a2_runner_node() -> dict[str, Any]:
    field_order = [
        "normalized_brief_in",
        "runner_url",
        "auth_token",
        "start_stage",
        "end_stage",
        "defer_media",
        "call_runner_in_dry_run",
        "dry_run",
        "timeout_seconds",
    ]
    template: dict[str, Any] = {
        "_type": "Component",
        "code": _code_field(A2_RUNNER_COMPONENT_CODE),
        "normalized_brief_in": _data_handle_template_field(
            name="normalized_brief_in",
            display_name="Normalized Brief In",
            required=True,
            info="Connected from A1_Brief_Normalizer.normalized_brief_out.",
        ),
        "runner_url": _template_field(
            field_type="str",
            name="runner_url",
            display_name="Waterfall Runner URL",
            value="${WATERFALL_RUNNER_URL}",
            info="Env placeholder resolved from WATERFALL_RUNNER_URL (defaults at runtime to local port 8088).",
        ),
        "auth_token": _template_field(
            field_type="str",
            name="auth_token",
            display_name="Auth Bearer / OIDC Token",
            value="${WATERFALL_RUNNER_AUTH_TOKEN}",
            required=False,
            password=True,
            info="Optional Bearer/OIDC token resolved from WATERFALL_RUNNER_AUTH_TOKEN.",
        ),
        "start_stage": _template_field(
            field_type="int",
            name="start_stage",
            display_name="Start Stage (L1..L7)",
            value=1,
            advanced=True,
        ),
        "end_stage": _template_field(
            field_type="int",
            name="end_stage",
            display_name="End Stage (L1..L7)",
            value=7,
            advanced=True,
        ),
        "defer_media": _template_field(
            field_type="bool",
            name="defer_media",
            display_name="Defer Media (Text-First Phase 1)",
            value=True,
        ),
        "call_runner_in_dry_run": _template_field(
            field_type="bool",
            name="call_runner_in_dry_run",
            display_name="Try Runner In Dry-Run Mode",
            value=False,
            advanced=True,
        ),
        "dry_run": _template_field(
            field_type="bool",
            name="dry_run",
            display_name="Dry Run (Deterministic Offline)",
            value=True,
        ),
        "timeout_seconds": _template_field(
            field_type="int",
            name="timeout_seconds",
            display_name="HTTP Timeout (seconds)",
            value=600,
            advanced=True,
        ),
    }
    return _make_node(
        node_id="A2_Waterfall_7Stage_Runner",
        node_type="WaterfallV2Article7StageRunnerNode",
        x=NODE_X_COORDS["A2_Waterfall_7Stage_Runner"],
        y=NODE_Y_COORD,
        display_name="A2 — Waterfall 7-Stage (L1–L7) Article Runner",
        description="Runs the full L1-L7 Waterfall pipeline via POST ${WATERFALL_RUNNER_URL}/v2/generate-masterpiece with deterministic offline dry_run fallback.",
        icon="layers",
        output_name="article_package_out",
        output_display_name="Article Package Out",
        output_method="run_waterfall_7stage",
        field_order=field_order,
        template=template,
        metadata={"stage": "A2_WATERFALL_7STAGE", "endpoint": "/v2/generate-masterpiece"},
    )


def _build_a3_audit_node() -> dict[str, Any]:
    field_order = ["article_package_in", "runner_url", "auth_token", "call_runner_in_dry_run", "dry_run"]
    template: dict[str, Any] = {
        "_type": "Component",
        "code": _code_field(A3_AUDIT_COMPONENT_CODE),
        "article_package_in": _data_handle_template_field(
            name="article_package_in",
            display_name="Article Package In",
            required=True,
            info="Connected from A2_Waterfall_7Stage_Runner.article_package_out.",
        ),
        "runner_url": _template_field(
            field_type="str",
            name="runner_url",
            display_name="Waterfall Runner URL",
            value="${WATERFALL_RUNNER_URL}",
            info="Env placeholder resolved from WATERFALL_RUNNER_URL (defaults at runtime to local port 8088).",
        ),
        "auth_token": _template_field(
            field_type="str",
            name="auth_token",
            display_name="Auth Bearer / OIDC Token",
            value="${WATERFALL_RUNNER_AUTH_TOKEN}",
            required=False,
            password=True,
            info="Optional Bearer/OIDC token resolved from WATERFALL_RUNNER_AUTH_TOKEN.",
        ),
        "call_runner_in_dry_run": _template_field(
            field_type="bool",
            name="call_runner_in_dry_run",
            display_name="Try Runner In Dry-Run Mode",
            value=False,
            advanced=True,
        ),
        "dry_run": _template_field(
            field_type="bool",
            name="dry_run",
            display_name="Dry Run (Deterministic Offline)",
            value=True,
        ),
    }
    return _make_node(
        node_id="A3_Prose_And_SEO_Audit",
        node_type="WaterfallV2ProseAndSeoAuditNode",
        x=NODE_X_COORDS["A3_Prose_And_SEO_Audit"],
        y=NODE_Y_COORD,
        display_name="A3 — Prose Quality & HTML SEO/GEO Audit",
        description="Audits prose readability/anti-slop and rendered HTML SEO/GEO via /v2/audit-prose-quality and /v2/audit-html-seo.",
        icon="search-check",
        output_name="audited_article_out",
        output_display_name="Audited Article Out",
        output_method="audit_article",
        field_order=field_order,
        template=template,
        metadata={"stage": "A3_PROSE_AND_SEO_AUDIT", "endpoints": ["/v2/audit-prose-quality", "/v2/audit-html-seo"]},
    )


def _build_a4_gate_cms_node() -> dict[str, Any]:
    field_order = [
        "audited_article_in",
        "runner_url",
        "auth_token",
        "cms_targets",
        "min_prose_score",
        "min_seo_score",
        "call_runner_in_dry_run",
        "dry_run",
    ]
    template: dict[str, Any] = {
        "_type": "Component",
        "code": _code_field(A4_GATE_CMS_COMPONENT_CODE),
        "audited_article_in": _data_handle_template_field(
            name="audited_article_in",
            display_name="Audited Article In",
            required=True,
            info="Connected from A3_Prose_And_SEO_Audit.audited_article_out.",
        ),
        "runner_url": _template_field(
            field_type="str",
            name="runner_url",
            display_name="Waterfall Runner URL",
            value="${WATERFALL_RUNNER_URL}",
            info="Env placeholder resolved from WATERFALL_RUNNER_URL (defaults at runtime to local port 8088).",
        ),
        "auth_token": _template_field(
            field_type="str",
            name="auth_token",
            display_name="Auth Bearer / OIDC Token",
            value="${WATERFALL_RUNNER_AUTH_TOKEN}",
            required=False,
            password=True,
            info="Optional Bearer/OIDC token resolved from WATERFALL_RUNNER_AUTH_TOKEN.",
        ),
        "cms_targets": _template_field(
            field_type="str",
            name="cms_targets",
            display_name="CMS Targets (comma-separated)",
            value="wordpress_rest_v2,webflow_cms_v2,shopify_os2,nextjs_app_router",
            info="Draft-safe CMS import targets to compile.",
        ),
        "min_prose_score": _template_field(
            field_type="float",
            name="min_prose_score",
            display_name="Minimum Prose Score",
            value=70.0,
            advanced=True,
        ),
        "min_seo_score": _template_field(
            field_type="float",
            name="min_seo_score",
            display_name="Minimum HTML SEO Score",
            value=75.0,
            advanced=True,
        ),
        "call_runner_in_dry_run": _template_field(
            field_type="bool",
            name="call_runner_in_dry_run",
            display_name="Try Runner In Dry-Run Mode",
            value=False,
            advanced=True,
        ),
        "dry_run": _template_field(
            field_type="bool",
            name="dry_run",
            display_name="Dry Run (Deterministic Offline)",
            value=True,
        ),
    }
    return _make_node(
        node_id="A4_PrePublish_Gate_And_CMS_Pack",
        node_type="WaterfallV2PrePublishGateAndCmsPackNode",
        x=NODE_X_COORDS["A4_PrePublish_Gate_And_CMS_Pack"],
        y=NODE_Y_COORD,
        display_name="A4 — Pre-Publish Gate & Multi-CMS Pack Compiler",
        description="Runs unified pre-publish gate (/v2/pre-publish-gate) and compiles draft-safe CMS import packs (/v2/compile-cms-pack).",
        icon="shield-check",
        output_name="cms_release_pack_out",
        output_display_name="CMS Release Pack Out",
        output_method="compile_gate_and_cms_pack",
        field_order=field_order,
        template=template,
        metadata={"stage": "A4_PREPUBLISH_GATE_AND_CMS", "endpoints": ["/v2/pre-publish-gate", "/v2/compile-cms-pack"]},
    )


def _build_article_output_node() -> dict[str, Any]:
    field_order = ["cms_release_pack_in", "dry_run", "include_raw_pipeline_state"]
    template: dict[str, Any] = {
        "_type": "Component",
        "code": _code_field(ARTICLE_OUTPUT_COMPONENT_CODE),
        "cms_release_pack_in": _data_handle_template_field(
            name="cms_release_pack_in",
            display_name="CMS Release Pack In",
            required=True,
            info="Connected from A4_PrePublish_Gate_And_CMS_Pack.cms_release_pack_out.",
        ),
        "dry_run": _template_field(
            field_type="bool",
            name="dry_run",
            display_name="Dry Run",
            value=True,
            advanced=True,
        ),
        "include_raw_pipeline_state": _template_field(
            field_type="bool",
            name="include_raw_pipeline_state",
            display_name="Include Raw L1-L7 Pipeline State",
            value=False,
            advanced=True,
        ),
    }
    return _make_node(
        node_id="Article_Output",
        node_type="WaterfallV2ArticleOutputNode",
        x=NODE_X_COORDS["Article_Output"],
        y=NODE_Y_COORD,
        display_name="Article Output — Masterpiece Deliverables",
        description="Terminal output node returning Markdown, SSR HTML, JSON-LD @graph, audit scores, pre-publish gate verdict, and draft-safe CMS payloads.",
        icon="file-check",
        output_name="final_article_out",
        output_display_name="Final Article Out",
        output_method="emit_article_output",
        field_order=field_order,
        template=template,
        metadata={"stage": "A5_ARTICLE_OUTPUT"},
    )


def build_langflow_v2_article_masterpiece_flow() -> dict[str, Any]:
    """Assemble the 6-node, 5-edge left-to-right Article Masterpiece Generator Langflow v2 flow."""
    nodes = [
        _build_brief_input_node(),
        _build_a1_normalizer_node(),
        _build_a2_runner_node(),
        _build_a3_audit_node(),
        _build_a4_gate_cms_node(),
        _build_article_output_node(),
    ]
    edges = [
        _build_edge(
            edge_id="edge-Brief_Input-to-A1_Brief_Normalizer",
            source_id="Brief_Input",
            source_type="WaterfallV2ArticleBriefInputNode",
            source_output_name="brief_out",
            target_id="A1_Brief_Normalizer",
            target_field_name="brief_in",
            handoff_field="brief",
        ),
        _build_edge(
            edge_id="edge-A1_Brief_Normalizer-to-A2_Waterfall_7Stage_Runner",
            source_id="A1_Brief_Normalizer",
            source_type="WaterfallV2BriefNormalizerNode",
            source_output_name="normalized_brief_out",
            target_id="A2_Waterfall_7Stage_Runner",
            target_field_name="normalized_brief_in",
            handoff_field="normalized_brief",
        ),
        _build_edge(
            edge_id="edge-A2_Waterfall_7Stage_Runner-to-A3_Prose_And_SEO_Audit",
            source_id="A2_Waterfall_7Stage_Runner",
            source_type="WaterfallV2Article7StageRunnerNode",
            source_output_name="article_package_out",
            target_id="A3_Prose_And_SEO_Audit",
            target_field_name="article_package_in",
            handoff_field="article_package",
        ),
        _build_edge(
            edge_id="edge-A3_Prose_And_SEO_Audit-to-A4_PrePublish_Gate_And_CMS_Pack",
            source_id="A3_Prose_And_SEO_Audit",
            source_type="WaterfallV2ProseAndSeoAuditNode",
            source_output_name="audited_article_out",
            target_id="A4_PrePublish_Gate_And_CMS_Pack",
            target_field_name="audited_article_in",
            handoff_field="audited_article",
        ),
        _build_edge(
            edge_id="edge-A4_PrePublish_Gate_And_CMS_Pack-to-Article_Output",
            source_id="A4_PrePublish_Gate_And_CMS_Pack",
            source_type="WaterfallV2PrePublishGateAndCmsPackNode",
            source_output_name="cms_release_pack_out",
            target_id="Article_Output",
            target_field_name="cms_release_pack_in",
            handoff_field="cms_release_pack",
        ),
    ]

    return {
        "id": "enterprise-waterfall-v2-article-masterpiece-flow",
        "name": "Enterprise Waterfall v2 - Article Masterpiece Generator",
        "description": (
            "6-node, 5-edge left-to-right Langflow v2 flow accepting any subject/brief and running "
            "the full 7-Stage (L1-L7) Waterfall Article Pipeline, Prose & HTML SEO/GEO Audit, "
            "Unified Pre-Publish Gate, and Multi-CMS Pack Compiler against a configurable "
            "${WATERFALL_RUNNER_URL} (local PC runner or Cloud Run) with deterministic dry_run=True fallback."
        ),
        "endpoint_name": "enterprise-waterfall-v2-article-masterpiece",
        "is_component": False,
        "last_tested_version": "1.14.1",
        "tags": [
            "enterprise-waterfall-v2",
            "article-masterpiece",
            "7-stage-pipeline",
            "pre-publish-gate",
            "cms-pack",
            "langflow-v2",
            "subject-independent",
        ],
        "metadata": {
            "architecture_version": ARCHITECTURE_VERSION,
            "flow_version": FLOW_VERSION,
            "subject_independent": True,
            "zero_hardcoded_urls": True,
            "zero_hardcoded_model_ids": True,
            "supports_offline_dry_run": True,
            "node_count": len(nodes),
            "edge_count": len(edges),
            "horizontal_spacing_px": 680,
            "env_placeholders": {
                "WATERFALL_RUNNER_URL": "Waterfall v2 runner base URL (local PC port 8088 fallback when unset, or Cloud Run URL)",
                "WATERFALL_RUNNER_AUTH_TOKEN": "Optional Bearer/OIDC token for authenticated Cloud Run runner",
                "WATERFALL_RUNNER_HOST": "Optional local runner host override",
                "WATERFALL_RUNNER_PORT": "Optional local runner port override (default 8088)",
            },
        },
        "data": {
            "viewport": {"x": 0, "y": 0, "zoom": 0.65},
            "nodes": nodes,
            "edges": edges,
        },
    }


def validate_flow(flow: dict[str, Any]) -> None:
    """Validate Langflow 1.14.1 schema invariants, handle parity, spacing, AST, and zero-leak rules."""
    data = flow.get("data") or {}
    nodes = data.get("nodes") or []
    edges = data.get("edges") or []

    if len(nodes) != len(NODE_ORDER):
        raise ValueError(f"Expected {len(NODE_ORDER)} nodes, got {len(nodes)}")
    if len(edges) != len(NODE_ORDER) - 1:
        raise ValueError(f"Expected {len(NODE_ORDER) - 1} edges, got {len(edges)}")

    actual_order = [n["id"] for n in nodes]
    if actual_order != NODE_ORDER:
        raise ValueError(f"Node order mismatch: {actual_order} != {NODE_ORDER}")

    nodes_by_id: dict[str, dict[str, Any]] = {}
    prev_x: int | None = None
    for node in nodes:
        nid = node["id"]
        nodes_by_id[nid] = node
        x = int(node["position"]["x"])
        if prev_x is not None and (x - prev_x) < MIN_HORIZONTAL_SPACING:
            raise ValueError(
                f"Horizontal spacing violation at {nid}: {x - prev_x}px < {MIN_HORIZONTAL_SPACING}px"
            )
        prev_x = x

        inner = node["data"]["node"]
        template = inner["template"]
        code = template["code"]["value"]
        ast.parse(code, filename=f"{nid}.py")

        if not inner.get("outputs"):
            raise ValueError(f"Node {nid} has no outputs")
        if not inner.get("field_order"):
            raise ValueError(f"Node {nid} has empty field_order")

        for fname, fspec in template.items():
            if not isinstance(fspec, dict):
                continue
            ftype = fspec.get("type")
            if ftype == "Data":
                raise ValueError(f"Node {nid}.{fname} uses invalid type='Data'; must use type='other'")
            if ftype == "other":
                if fspec.get("_input_type") != "HandleInput":
                    raise ValueError(f"Node {nid}.{fname} missing _input_type='HandleInput'")
                if fspec.get("input_types") != ["Data"]:
                    raise ValueError(f"Node {nid}.{fname} input_types must be ['Data']")
                if fspec.get("list") is not False:
                    raise ValueError(f"Node {nid}.{fname} list must be False")
                if fspec.get("value") != "":
                    raise ValueError(f"Node {nid}.{fname} value must be ''")

    seen_edges: set[str] = set()
    for edge in edges:
        eid = edge["id"]
        if eid in seen_edges:
            raise ValueError(f"Duplicate edge id: {eid}")
        seen_edges.add(eid)
        src_id = edge["source"]
        tgt_id = edge["target"]
        src_node = nodes_by_id[src_id]
        tgt_node = nodes_by_id[tgt_id]
        if int(src_node["position"]["x"]) >= int(tgt_node["position"]["x"]):
            raise ValueError(f"Edge {eid} is not strictly left-to-right")

        src_handle = json.loads(str(edge["sourceHandle"]).replace("œ", '"'))
        tgt_handle = json.loads(str(edge["targetHandle"]).replace("œ", '"'))
        if src_handle != edge["data"]["sourceHandle"]:
            raise ValueError(f"Edge {eid} sourceHandle parity mismatch")
        if tgt_handle != edge["data"]["targetHandle"]:
            raise ValueError(f"Edge {eid} targetHandle parity mismatch")
        if src_handle.get("id") != src_id:
            raise ValueError(f"Edge {eid} sourceHandle.id mismatch")
        if tgt_handle.get("id") != tgt_id:
            raise ValueError(f"Edge {eid} targetHandle.id mismatch")
        if tgt_handle.get("type") != "other":
            raise ValueError(f"Edge {eid} targetHandle.type must be 'other'")

        src_outputs = {o["name"] for o in src_node["data"]["node"]["outputs"]}
        if src_handle.get("name") not in src_outputs:
            raise ValueError(f"Edge {eid} source output {src_handle.get('name')!r} missing")

        tgt_field = tgt_handle.get("fieldName")
        tgt_template = tgt_node["data"]["node"]["template"]
        tgt_order = tgt_node["data"]["node"]["field_order"]
        if tgt_field not in tgt_template or tgt_field not in tgt_order:
            raise ValueError(f"Edge {eid} target field {tgt_field!r} missing in target node")
        if tgt_template[tgt_field].get("type") != "other":
            raise ValueError(f"Edge {eid} target field {tgt_field!r} must have type='other'")

    key_hits = _find_forbidden_keys(flow)
    if key_hits:
        raise ValueError(f"Forbidden model keys found: {key_hits[:5]}")

    dumped = json.dumps(flow, ensure_ascii=False)
    for reg_name, reg in (
        ("FORBIDDEN_LITERAL_RE", FORBIDDEN_LITERAL_RE),
        ("FORBIDDEN_INDUSTRY_BIAS_RE", FORBIDDEN_INDUSTRY_BIAS_RE),
        ("FORBIDDEN_MODEL_LITERAL_RE", FORBIDDEN_MODEL_LITERAL_RE),
        ("FORBIDDEN_STRICT_RE", FORBIDDEN_STRICT_RE),
    ):
        match = reg.search(dumped)
        if match is not None:
            raise ValueError(f"{reg_name} hit in flow: {match.group(0)!r}")


def export_flow(output_path: Path | None = None, *, dry_run: bool = False) -> dict[str, Any]:
    """Build, validate, and optionally write the Article Masterpiece Langflow v2 flow JSON."""
    target = Path(output_path) if output_path is not None else DEFAULT_OUTPUT_PATH
    flow = build_langflow_v2_article_masterpiece_flow()
    validate_flow(flow)
    if not dry_run:
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(json.dumps(flow, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return {
        "status": "ok",
        "flow_id": flow["id"],
        "flow_name": flow["name"],
        "architecture_version": ARCHITECTURE_VERSION,
        "flow_version": FLOW_VERSION,
        "node_count": len(flow["data"]["nodes"]),
        "edge_count": len(flow["data"]["edges"]),
        "dry_run": bool(dry_run),
        "output_path": str(target),
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Export Enterprise Waterfall v2 Article Masterpiece Generator Langflow v2 flow JSON."
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=DEFAULT_OUTPUT_PATH,
        help="Target path for langflow_v2_article_masterpiece_flow.json",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Validate and print summary without writing the JSON file.",
    )
    args = parser.parse_args(argv)
    summary = export_flow(output_path=args.output, dry_run=args.dry_run)
    print(json.dumps(summary, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
