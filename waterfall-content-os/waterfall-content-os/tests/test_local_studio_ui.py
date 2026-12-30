#!/usr/bin/env python3
"""Unit tests for scripts/local_studio_ui.py (Local PC Content Studio Web UI)."""

from __future__ import annotations

from html.parser import HTMLParser
import importlib.util
from pathlib import Path
import re
import tempfile
import unittest

REPO_ROOT = Path(__file__).resolve().parent.parent
STUDIO_SCRIPT = REPO_ROOT / "scripts" / "local_studio_ui.py"

_SPEC = importlib.util.spec_from_file_location("local_studio_ui", str(STUDIO_SCRIPT))
assert _SPEC and _SPEC.loader
STUDIO_MOD = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(STUDIO_MOD)

# Mirrors the server's subject-independence hygiene check plus common vertical bias terms.
_VERTICAL_BIAS_RE = re.compile(
    r"\b(?:hvac|plumber|plumbing|roofing|electrician|service_area_section|"
    r"local_service_page|commercial\s+hvac|austin,\s*tx|dentist|chiropractor|"
    r"pest\s+control|lawn\s+care|real\s+estate\s+agent)\b",
    re.IGNORECASE,
)


class _StudioDOMInspector(HTMLParser):
    """Lightweight HTML5 inspector using Python stdlib only."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.tags: list[str] = []
        self.end_tags: list[str] = []
        self.ids: set[str] = set()
        self.input_types: dict[str, str] = {}
        self.select_options: dict[str, list[str]] = {}
        self._current_select: str | None = None
        self.external_script_srcs: list[str] = []
        self.external_link_hrefs: list[str] = []
        self.stage_pills: set[str] = set()
        self.cms_targets: set[str] = set()
        self.tabs: set[str] = set()
        self.buttons_missing_aria: list[str] = []
        self.button_count: int = 0

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        t = tag.lower()
        self.tags.append(t)
        ad = {k.lower(): (v or "") for k, v in attrs}
        el_id = ad.get("id", "")
        if el_id:
            self.ids.add(el_id)
        if t == "button":
            self.button_count += 1
            if not ad.get("aria-label", "").strip():
                self.buttons_missing_aria.append(el_id or ad.get("data-tab") or ad.get("data-stage") or ad.get("data-cms") or f"button#{self.button_count}")
        if t == "input":
            key = el_id or ad.get("name", "")
            if key:
                self.input_types[key] = ad.get("type", "text").lower()
        elif t == "select":
            self._current_select = el_id or ad.get("name", "")
            if self._current_select:
                self.select_options.setdefault(self._current_select, [])
        elif t == "option" and self._current_select:
            self.select_options[self._current_select].append(ad.get("value", ""))
        elif t == "script":
            src = ad.get("src", "").strip()
            if src:
                self.external_script_srcs.append(src)
        elif t == "link":
            href = ad.get("href", "").strip()
            if href:
                self.external_link_hrefs.append(href)
        if "data-stage" in ad:
            self.stage_pills.add(ad["data-stage"])
        if "data-cms" in ad:
            self.cms_targets.add(ad["data-cms"])
        if "data-tab" in ad:
            self.tabs.add(ad["data-tab"])

    def handle_endtag(self, tag: str) -> None:
        t = tag.lower()
        self.end_tags.append(t)
        if t == "select":
            self._current_select = None


class TestLocalStudioUI(unittest.TestCase):
    def setUp(self) -> None:
        self.html = STUDIO_MOD.render_studio_html()
        self.dom = _StudioDOMInspector()
        self.dom.feed(self.html)
        self.dom.close()

    def test_valid_html5_structure(self) -> None:
        self.assertTrue(self.html.lstrip().startswith("<!DOCTYPE html>"))
        for container in ("html", "head", "body", "style", "script", "form", "main", "aside"):
            self.assertIn(container, self.dom.tags, f"Missing <{container}> tag")
            self.assertIn(container, self.dom.end_tags, f"Missing </{container}> tag")
        self.assertIn("title", self.dom.tags)

    def test_required_brief_form_controls(self) -> None:
        required_ids = {
            "keyword",
            "location",
            "site_base_url",
            "overall_site_description",
            "page_topics_and_outcome",
            "content_type_profile",
            "dry_run",
            "defer_media",
        }
        for field_id in required_ids:
            self.assertIn(field_id, self.dom.ids, f"Missing form control id={field_id!r}")

        self.assertEqual(self.dom.input_types.get("dry_run"), "checkbox")
        self.assertEqual(self.dom.input_types.get("defer_media"), "checkbox")

        expected_profiles = [
            "informational_blog",
            "landing_page_sales",
            "main_service_page",
            "technical_deep_dive",
        ]
        self.assertEqual(
            self.dom.select_options.get("content_type_profile"),
            expected_profiles,
        )

    def test_required_api_endpoint_hooks(self) -> None:
        required_endpoints = (
            "/v2/generate-masterpiece",
            "/v2/pre-publish-gate",
            "/v2/compile-cms-pack",
            "/v2/column-wiring-audit",
            "/v2/system-readiness",
            "/v2/local-providers",
            "/v2/run-excel-batch",
            "/v2/published-artifacts",
            "/v2/approve-human-review",
            "/v2/local-config",
            "/v2/local-graphs",
            "/v2/local-graphs/run-article",
            "/v2/local-graphs/run-council",
            "/v2/site-discovery",
        )
        for ep in required_endpoints:
            self.assertIn(ep, self.html, f"Missing API endpoint hook: {ep}")

    def test_output_viewer_tabs_and_downloads(self) -> None:
        self.assertEqual(
            self.dom.tabs,
            {"preview", "waterfall", "seo", "gate", "cms", "batch", "library", "graphs"},
        )
        self.assertTrue({"L1", "L2", "L3", "L4", "L5", "L6", "L7"}.issubset(self.dom.stage_pills))
        self.assertEqual(
            self.dom.cms_targets,
            {"wordpress_rest_v2", "webflow_cms_v2", "shopify_os2", "nextjs_app_router"},
        )
        for dl_id in ("btn_dl_json", "btn_dl_html", "btn_dl_md"):
            self.assertIn(dl_id, self.dom.ids, f"Missing download button id={dl_id!r}")
        for label in (
            "Rendered Article Preview",
            "60-Column Waterfall Inspector",
            "SEO Head",
            "JSON-LD",
            "Pre-Publish Gate",
            "WordPress",
            "Webflow",
            "Shopify",
            "Next.js",
            "Download JSON",
            "Download HTML",
            "Download Markdown",
            "CSV / Excel Batch Runner",
            "Saved Local Articles Library",
        ):
            self.assertIn(label, self.html, f"Missing UI label: {label!r}")

    def test_live_provider_status_bar(self) -> None:
        for el_id in (
            "provider_status_bar",
            "provider_chips",
            "provider_bar_readiness",
            "btn_refresh_providers",
        ):
            self.assertIn(el_id, self.dom.ids, f"Missing Live Provider Status Bar element id={el_id!r}")
        self.assertIn("Live Provider Status", self.html)
        self.assertIn("/v2/local-providers", self.html)
        self.assertIn("/v2/system-readiness", self.html)

    def test_csv_excel_batch_runner_tab(self) -> None:
        for el_id in (
            "panel_batch",
            "batch_file_input",
            "batch_csv_text",
            "batch_dry_run",
            "batch_defer_media",
            "batch_max_rows",
            "btn_load_sample_csv",
            "btn_run_batch",
            "btn_dl_batch_csv",
            "btn_dl_batch_xlsx",
            "btn_dl_batch_json",
            "batch_result_json",
        ):
            self.assertIn(el_id, self.dom.ids, f"Missing Batch Runner element id={el_id!r}")
        self.assertEqual(self.dom.input_types.get("batch_file_input"), "file")
        self.assertEqual(self.dom.input_types.get("batch_dry_run"), "checkbox")
        self.assertEqual(self.dom.input_types.get("batch_defer_media"), "checkbox")
        self.assertIn("/v2/run-excel-batch", self.html)
        self.assertIn("Download 63-Col CSV", self.html)
        self.assertIn("Download 63-Col XLSX", self.html)

    def test_saved_library_and_human_review_approval(self) -> None:
        for el_id in (
            "panel_library",
            "btn_refresh_library",
            "library_source_badge",
            "library_bundles",
            "review_approved_by",
            "review_target_ref",
            "review_notes",
            "review_checklist_verified",
            "btn_approve_human_review",
            "approval_receipt_json",
        ):
            self.assertIn(el_id, self.dom.ids, f"Missing Library/Review element id={el_id!r}")
        self.assertEqual(self.dom.input_types.get("review_checklist_verified"), "checkbox")
        self.assertIn("/v2/published-artifacts", self.html)
        self.assertIn("/v2/approve-human-review", self.html)
        self.assertIn("Approve Human Review", self.html)

    def test_live_article_metrics_strip(self) -> None:
        self.assertEqual(STUDIO_MOD.STUDIO_VERSION, "2.4.0")
        for el_id in (
            "article_metrics_strip",
            "metric_word_count",
            "metric_reading_time",
            "metric_outline_check",
            "metric_jsonld_types",
        ):
            self.assertIn(el_id, self.dom.ids, f"Missing Article Metrics Strip element id={el_id!r}")
        for label in ("Word Count", "Reading Time", "H1 / H2 / H3 Outline Check", "JSON-LD Types"):
            self.assertIn(label, self.html, f"Missing Article Metrics Strip label {label!r}")

    def test_wave5_polish_shortcuts_release_pack_and_aria(self) -> None:
        self.assertIn("Ctrl+Enter", self.html)
        self.assertIn("ev.ctrlKey", self.html)
        self.assertIn('ev.key === "Enter"', self.html)
        for el_id in ("cms_release_pack_card", "cms_release_pack_badge", "cms_release_pack_list"):
            self.assertIn(el_id, self.dom.ids, f"Missing Release Pack Preview element id={el_id!r}")
        for fname in (
            "wordpress_post.json",
            "webflow_item.json",
            "shopify_article.json",
            "nextjs_page.mdx",
            "sitemap.xml",
            "robots.txt",
            "llms.txt",
        ):
            self.assertIn(fname, self.html, f"Missing Release Pack Preview artifact: {fname}")
        self.assertGreaterEqual(self.dom.button_count, 30)
        self.assertEqual(
            self.dom.buttons_missing_aria,
            [],
            f"Found buttons missing aria-label: {self.dom.buttons_missing_aria}",
        )

    def test_local_graphs_tab_and_local_config_header(self) -> None:
        for el_id in (
            "local_config_badge",
            "panel_graphs",
            "btn_list_local_graphs",
            "btn_run_article_graph",
            "btn_run_council_graph",
            "graph_council_field_id",
            "graph_dry_run",
            "graphs_inventory_grid",
            "graph_timings_table",
            "graph_timings_body",
            "graph_promotion_verdict",
            "graph_result_json",
        ):
            self.assertIn(el_id, self.dom.ids, f"Missing Local Graphs/Config element id={el_id!r}")
        self.assertEqual(self.dom.input_types.get("graph_dry_run"), "checkbox")
        self.assertIn("Local Graphs", self.html)
        self.assertIn("Per-Node Execution Timings", self.html)
        self.assertIn("Promotion Verdict", self.html)
        for ep in (
            "/v2/local-config",
            "/v2/local-graphs",
            "/v2/local-graphs/run-article",
            "/v2/local-graphs/run-council",
        ):
            self.assertIn(ep, self.html)

    def test_sixty_column_spec_explorer_drawer(self) -> None:
        for el_id in (
            "col_tier_filter",
            "spec_explorer_drawer",
            "spec_selected_title",
            "spec_capability_tier",
            "spec_depends_on",
            "spec_required_keys",
            "spec_detail_json",
            "btn_close_spec_drawer",
        ):
            self.assertIn(el_id, self.dom.ids, f"Missing Spec Explorer element id={el_id!r}")
        self.assertEqual(
            self.dom.select_options.get("col_tier_filter"),
            [
                "ALL",
                "reasoning_tier",
                "writer_tier",
                "extractor_tier",
                "judge_tier",
                "deterministic_tool_tier",
            ],
        )
        self.assertIn("60-Column Spec Explorer", self.html)
        catalog = STUDIO_MOD._load_column_spec_catalog()
        self.assertEqual(len(catalog), 60, f"Expected 60 active columns in spec catalog, got {len(catalog)}")
        sample = catalog[0]
        for key in ("field_id", "capability_tier", "depends_on", "required_schema_keys"):
            self.assertIn(key, sample)

    def test_zero_external_cdn_dependencies(self) -> None:
        self.assertEqual(self.dom.external_script_srcs, [], "Found external <script src=...>")
        self.assertEqual(self.dom.external_link_hrefs, [], "Found external <link href=...>")
        self.assertIsNone(
            re.search(r'<script\b[^>]*\bsrc\s*=\s*["\'](?:https?:)?//', self.html, re.IGNORECASE)
        )
        self.assertIsNone(
            re.search(r'<link\b[^>]*\bhref\s*=\s*["\'](?:https?:)?//', self.html, re.IGNORECASE)
        )

    def test_zero_hardcoded_vertical_or_industry_bias(self) -> None:
        hits = _VERTICAL_BIAS_RE.findall(self.html)
        self.assertEqual(hits, [], f"Detected hardcoded vertical/industry bias terms: {hits}")

    def test_api_base_injection_and_script_escape(self) -> None:
        html_with_base = STUDIO_MOD.render_studio_html("http://127.0.0.1:8088/")
        self.assertIn('"http://127.0.0.1:8088"', html_with_base)
        self.assertNotIn('"http://127.0.0.1:8088/"', html_with_base)

        adversarial = STUDIO_MOD.render_studio_html("http://127.0.0.1:8088/</script><img src=x>")
        self.assertNotIn("</script><img", adversarial)
        self.assertIn("<\\/script>", adversarial)

    def test_cli_write_html_exports_static_file(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            out_file = Path(tmpdir) / "studio_preview.html"
            rc = STUDIO_MOD.main(["--write-html", str(out_file), "--api-base", "http://127.0.0.1:8088"])
            self.assertEqual(rc, 0)
            self.assertTrue(out_file.exists())
            content = out_file.read_text(encoding="utf-8")
            self.assertTrue(content.startswith("<!DOCTYPE html>"))
            self.assertIn('"http://127.0.0.1:8088"', content)
            self.assertIn("/v2/generate-masterpiece", content)
            self.assertIn(f"v{STUDIO_MOD.STUDIO_VERSION}", content)

    def test_studio_version_rendered_in_header_badge(self) -> None:
        self.assertIn("studio_version_badge", self.dom.ids)
        self.assertIn(f"v{STUDIO_MOD.STUDIO_VERSION}", self.html)
        self.assertNotIn("__STUDIO_VERSION__", self.html)

    def test_site_discovery_panel_and_endpoint_wiring(self) -> None:
        for el_id in (
            "site_discovery_panel",
            "discovery_status_badge",
            "discovery_domain_input",
            "discovery_site_type",
            "discovery_evidence_notes",
            "btn_run_site_discovery",
            "btn_clear_site_discovery",
            "discovery_summary_grid",
            "discovery_questions_list",
            "discovery_prompt_block",
            "discovery_result_json",
        ):
            self.assertIn(el_id, self.dom.ids, f"Missing Site Discovery UI element id={el_id!r}")

        self.assertEqual(
            self.dom.select_options.get("discovery_site_type"),
            [
                "",
                "local_service",
                "b2b_saas",
                "professional_services",
                "ecommerce",
                "editorial_media",
                "general",
            ],
        )
        for token in (
            "/v2/site-discovery",
            "site_discovery_v1",
            "evidence_summary",
            "prompt_block",
            "discovery_questions",
        ):
            self.assertIn(token, self.html, f"Missing Site Discovery token: {token!r}")

        # Verify all Site Discovery JS renderers avoid innerHTML (XSS-safe DOM APIs only)
        for fn_name in (
            "function buildDiscoveryMetricCard",
            "function renderSiteDiscovery",
            "function clearSiteDiscovery",
            "async function runSiteDiscovery",
        ):
            start = self.html.find(fn_name)
            self.assertNotEqual(start, -1, f"Missing Site Discovery JS function: {fn_name}")
            next_async = self.html.find("\n  async function ", start + len(fn_name))
            next_sync = self.html.find("\n  function ", start + len(fn_name))
            next_bind = self.html.find('\n  $("brief_form")', start + len(fn_name))
            bounds = [i for i in (next_async, next_sync, next_bind) if i != -1]
            end = min(bounds) if bounds else len(self.html)
            body = self.html[start:end]
            self.assertNotIn("innerHTML", body, f"{fn_name} must never use innerHTML")

        # Verify payload shape sent by Studio JS is accepted by local POST /v2/site-discovery handler
        server_script = REPO_ROOT / "scripts" / "run_local_waterfall_server.py"
        spec = importlib.util.spec_from_file_location("wf_local_srv_studio_check", str(server_script))
        assert spec and spec.loader
        srv_mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(srv_mod)

        code, resp = srv_mod.handle_site_discovery_request(
            {
                "url": "https://acme-cloud.io",
                "site_type": "b2b_saas",
                "content_type": "technical_deep_dive",
                "site_description": "Enterprise B2B SaaS workflow automation platform.",
                "topic": "distributed workflow telemetry",
                "location": "Global",
                "first_party_evidence": [
                    "ISO 27001 certified security controls",
                    "99.98% measured API uptime across Q1 telemetry",
                ],
            }
        )
        self.assertEqual(code, 200)
        self.assertEqual(resp["schema_version"], "site_discovery_v1")
        self.assertEqual(resp["site_type"], "b2b_saas")
        self.assertEqual(resp["evidence_summary"]["canonical_count"], 2)
        self.assertTrue(resp["plan"]["discovery_questions"])
        self.assertIn("Site Type: b2b_saas", resp["prompt_block"])

    def test_local_graphs_status_panel_and_endpoint_wiring(self) -> None:
        for el_id in (
            "local_graphs_panel",
            "local_graphs_status_badge",
            "btn_refresh_local_graphs",
            "local_graphs_summary_grid",
            "local_graphs_cards_list",
        ):
            self.assertIn(el_id, self.dom.ids, f"Missing Local Graphs Status Panel element id={el_id!r}")

        self.assertIn("/v2/local-graphs", self.html)
        self.assertIn("refreshLocalGraphsPanel", self.html)

        # Verify all Local Graphs status panel JS helpers avoid innerHTML (XSS-safe DOM APIs only)
        for fn_name in (
            "function buildLocalGraphStatusCard",
            "function renderLocalGraphsPanel",
            "async function refreshLocalGraphsPanel",
        ):
            start = self.html.find(fn_name)
            self.assertNotEqual(start, -1, f"Missing Local Graphs JS function: {fn_name}")
            next_async = self.html.find("\n  async function ", start + len(fn_name))
            next_sync = self.html.find("\n  function ", start + len(fn_name))
            next_bind = self.html.find('\n  $("brief_form")', start + len(fn_name))
            bounds = [i for i in (next_async, next_sync, next_bind) if i != -1]
            end = min(bounds) if bounds else len(self.html)
            body = self.html[start:end]
            self.assertNotIn("innerHTML", body, f"{fn_name} must never use innerHTML")

        # Verify live compatibility with local_graph_endpoints GET /v2/local-graphs
        graphs_script = REPO_ROOT / "scripts" / "local_graph_endpoints.py"
        spec = importlib.util.spec_from_file_location("wf_local_graphs_studio_check", str(graphs_script))
        assert spec and spec.loader
        graphs_mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(graphs_mod)

        code, resp = graphs_mod.dispatch_local_graph_request("GET", "/v2/local-graphs", None)
        self.assertEqual(code, 200)
        self.assertEqual(resp["status"], "ok")
        self.assertTrue(resp["all_ready"])
        self.assertGreaterEqual(resp["graph_count"], 2)
        for graph in resp["graphs"]:
            self.assertTrue(graph.get("graph_id") or graph.get("id"))
            self.assertEqual(graph.get("status"), "ready")
            self.assertGreater(int(graph.get("node_count") or 0), 0)
            self.assertTrue(graph.get("name") or graph.get("summary"))

    def test_zero_innerhtml_across_entire_studio_ui_and_valid_js_syntax(self) -> None:
        """TASK-207: Entire Local Studio UI must use strictly XSS-safe DOM APIs (0 innerHTML)."""
        source_text = STUDIO_SCRIPT.read_text(encoding="utf-8")
        for forbidden in ("innerHTML", "insertAdjacentHTML", "document.write("):
            self.assertNotIn(
                forbidden,
                source_text,
                f"Found forbidden {forbidden!r} in {STUDIO_SCRIPT.name}",
            )
            self.assertNotIn(
                forbidden,
                self.html,
                f"Found forbidden {forbidden!r} in rendered Studio HTML",
            )

        # Verify inline <script> parses cleanly under node --check when node is available
        import shutil
        import subprocess

        node_bin = shutil.which("node")
        if node_bin:
            scripts = re.findall(r"<script\b[^>]*>(.*?)</script>", self.html, flags=re.DOTALL | re.IGNORECASE)
            self.assertGreaterEqual(len(scripts), 1)
            with tempfile.TemporaryDirectory() as tmpdir:
                js_path = Path(tmpdir) / "studio_inline.js"
                js_path.write_text("\n;\n".join(scripts), encoding="utf-8")
                proc = subprocess.run(
                    [node_bin, "--check", str(js_path)],
                    capture_output=True,
                    text=True,
                    timeout=15,
                )
                self.assertEqual(proc.returncode, 0, f"node --check failed:\n{proc.stderr}")

    def test_cross_app_loopback_navigation_header_links(self) -> None:
        """TASK-217: Topbar includes loopback nav links to Root Dashboard (:8080) and Search Silo (:8081)."""
        self.assertIn("nav_root_dashboard", self.dom.ids)
        self.assertIn("nav_search_silo_studio", self.dom.ids)
        self.assertIn('id="nav_root_dashboard"', self.html)
        self.assertIn('href="http://127.0.0.1:8080/dashboard"', self.html)
        self.assertIn('id="nav_search_silo_studio"', self.html)
        self.assertIn('href="http://127.0.0.1:8081/"', self.html)
        self.assertIn('rel="noopener noreferrer"', self.html)

    def test_interactive_evidence_intake_qa_and_vault_ui(self) -> None:
        """TASK-271: Interactive per-website evidence intake, Q&A interview & vault workflow inside #site_discovery_panel."""
        required_ids = (
            "evidence_interview_workflow",
            "ev_workflow_status_badge",
            "ev_site_url",
            "ev_keyword",
            "ev_local_paths",
            "ev_crawl_toggle",
            "use_vault_evidence_toggle",
            "btn_ev_ingest",
            "btn_ev_load_vault",
            "btn_ev_submit",
            "ev_blocked_banner",
            "ev_readiness_badges",
            "ev_badge_l4_904",
            "ev_badge_l6_501",
            "ev_badge_l6_502",
            "ev_actionable_gaps",
            "ev_extracted_list",
            "ev_questions_form",
            "ev_vault_list",
        )
        for el_id in required_ids:
            self.assertIn(el_id, self.dom.ids, f"Missing Evidence Intake/Vault element id={el_id!r}")

        self.assertEqual(self.dom.input_types.get("ev_crawl_toggle"), "checkbox")
        self.assertEqual(self.dom.input_types.get("use_vault_evidence_toggle"), "checkbox")

        # Verify evidence workflow lives inside #site_discovery_panel
        panel_start = self.html.find('id="site_discovery_panel"')
        panel_end = self.html.find('id="local_graphs_panel"')
        self.assertGreater(panel_start, 0)
        self.assertGreater(panel_end, panel_start)
        panel_slice = self.html[panel_start:panel_end]
        for marker in (
            'id="evidence_interview_workflow"',
            'id="use_vault_evidence_toggle"',
            'id="btn_ev_ingest"',
            'id="btn_ev_submit"',
            'id="btn_ev_load_vault"',
            'id="ev_blocked_banner"',
            'id="ev_extracted_list"',
            'id="ev_questions_form"',
        ):
            self.assertIn(marker, panel_slice, f"{marker} must be nested inside #site_discovery_panel")

        for token in (
            "/v2/evidence/ingest",
            "/v2/evidence/interview/submit",
            "/v2/evidence/vault",
            "use_vault_evidence",
            "L4-904",
            "L6-501",
            "L6-502",
            "READY_FOR_HUMAN_REVIEW",
            "INSUFFICIENT_EVIDENCE",
            "HTTP 403",
            "Ingest Site &amp; Generate Tailored Questions",
            "Compile &amp; Save to Site Evidence Vault",
            "Load Vault Evidence",
        ):
            self.assertIn(token, self.html, f"Missing Evidence Workflow token: {token!r}")

        for fn_name in (
            "function renderEvidenceBlockedBanner",
            "function renderEvidenceReadinessBadges",
            "function renderExtractedEvidenceList",
            "function renderTailoredQuestionsForm",
            "function renderEvidenceVaultList",
            "async function runEvidenceIngest",
            "async function runEvidenceInterviewSubmit",
            "async function runLoadEvidenceVault",
            "async function runDeleteVaultItem",
        ):
            start = self.html.find(fn_name)
            self.assertNotEqual(start, -1, f"Missing Evidence Workflow JS function: {fn_name}")
            next_async = self.html.find("\n  async function ", start + len(fn_name))
            next_sync = self.html.find("\n  function ", start + len(fn_name))
            next_bind = self.html.find('\n  $("brief_form")', start + len(fn_name))
            bounds = [i for i in (next_async, next_sync, next_bind) if i != -1]
            end = min(bounds) if bounds else len(self.html)
            body = self.html[start:end]
            self.assertNotIn("innerHTML", body, f"{fn_name} must never use innerHTML")

    def test_query_param_handoff_auto_populates_evidence_interview_inputs(self) -> None:
        self.assertIn("function hydrateFromQueryParams()", self.html)
        self.assertIn("hydrateFromQueryParams();", self.html)
        self.assertIn("window.location.search", self.html)
        self.assertIn('params.get("site_url")', self.html)
        self.assertIn('params.get("keyword")', self.html)
        self.assertIn("#evidence_interview_workflow", self.html)
        for target_id in ("ev_site_url", "ev_keyword", "site_base_url", "site_url", "keyword"):
            self.assertIn(f'$("{target_id}")', self.html)

        start = self.html.find("function hydrateFromQueryParams()")
        end = self.html.find("populateCouncilFieldOptions();", start)
        self.assertGreater(end, start)
        self.assertNotIn("innerHTML", self.html[start:end])


if __name__ == "__main__":
    unittest.main()
