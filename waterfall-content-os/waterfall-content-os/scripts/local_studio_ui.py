#!/usr/bin/env python3
"""
Local PC Content Studio Web UI for Enterprise Waterfall v2.

Zero-dependency, single-page HTML5/CSS/JS studio served by the local Python
runner (`GET /v2/studio`) or exported as a standalone static HTML file via CLI.

Public API:
    render_studio_html(api_base: str = "") -> str

CLI:
    python scripts/local_studio_ui.py --write-html preview_studio.html [--api-base http://127.0.0.1:8088]
"""

from __future__ import annotations

import argparse
import html
import json
from pathlib import Path

STUDIO_VERSION = "2.5.0"

_REPO_ROOT = Path(__file__).resolve().parent.parent
_FIELD_LIBRARY_PATH = _REPO_ROOT / "data" / "imports" / "enterprise_v2" / "field_library_v2.json"


def _load_column_spec_catalog() -> list[dict[str, object]]:
    """Load compact active 60-column spec metadata (depends_on, capability_tier, required keys)."""
    if not _FIELD_LIBRARY_PATH.exists():
        return []
    try:
        raw = json.loads(_FIELD_LIBRARY_PATH.read_text(encoding="utf-8"))
    except Exception:
        return []
    fields = raw.get("fields") if isinstance(raw, dict) else (raw if isinstance(raw, list) else [])
    specs: list[dict[str, object]] = []
    for fdef in fields:
        if not isinstance(fdef, dict) or not fdef.get("is_active", True):
            continue
        ec = fdef.get("execution_config") if isinstance(fdef.get("execution_config"), dict) else {}
        schema = fdef.get("value_json_schema") if isinstance(fdef.get("value_json_schema"), dict) else {}
        req_keys = schema.get("required") if isinstance(schema.get("required"), list) else []
        prop_keys = list((schema.get("properties") or {}).keys()) if isinstance(schema.get("properties"), dict) else []
        specs.append(
            {
                "field_id": str(fdef.get("field_id") or ""),
                "field_name": str(fdef.get("field_name") or ""),
                "waterfall_level": int(fdef.get("waterfall_level") or 0),
                "capability_tier": str(ec.get("capability_tier") or ec.get("model_alias") or "extractor_tier"),
                "depends_on": [str(d) for d in (fdef.get("depends_on") or [])],
                "required_schema_keys": [str(k) for k in req_keys],
                "schema_property_keys": [str(k) for k in prop_keys[:24]],
            }
        )
    return specs

CONTENT_TYPE_PROFILES: tuple[tuple[str, str], ...] = (
    ("informational_blog", "Informational Blog"),
    ("landing_page_sales", "Landing Page / Sales"),
    ("main_service_page", "Main Service / Core Offering Page"),
    ("technical_deep_dive", "Technical Deep Dive"),
)

_HTML_TEMPLATE = """<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Waterfall v2 — Local PC Content Studio</title>
<style>
:root {
  --bg: #0b0f17;
  --bg-elev: #121826;
  --bg-card: #161e2e;
  --bg-input: #0e1420;
  --border: #253047;
  --border-focus: #4f8cff;
  --text: #e6edf7;
  --text-muted: #93a4bd;
  --text-dim: #6b7c97;
  --accent: #4f8cff;
  --accent-hover: #3b7bff;
  --accent-soft: rgba(79, 140, 255, 0.14);
  --ok: #22c55e;
  --ok-soft: rgba(34, 197, 94, 0.15);
  --warn: #f59e0b;
  --warn-soft: rgba(245, 158, 11, 0.15);
  --err: #ef4444;
  --err-soft: rgba(239, 68, 68, 0.15);
  --radius: 10px;
  --radius-sm: 6px;
  --mono: ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, "Liberation Mono", monospace;
  --sans: system-ui, -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif;
}
* { box-sizing: border-box; }
html, body {
  margin: 0;
  padding: 0;
  background: var(--bg);
  color: var(--text);
  font-family: var(--sans);
  font-size: 14px;
  line-height: 1.5;
  min-height: 100vh;
}
header.topbar {
  position: sticky;
  top: 0;
  z-index: 20;
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  padding: 12px 20px;
  background: rgba(11, 15, 23, 0.94);
  border-bottom: 1px solid var(--border);
  backdrop-filter: blur(8px);
}
.brand {
  display: flex;
  align-items: center;
  gap: 10px;
}
.brand-mark {
  width: 30px;
  height: 30px;
  border-radius: 8px;
  background: linear-gradient(135deg, #4f8cff, #7c3aed);
  display: grid;
  place-items: center;
  font-weight: 800;
  font-size: 13px;
  color: #fff;
  letter-spacing: 0.02em;
}
.brand h1 {
  margin: 0;
  font-size: 15px;
  font-weight: 700;
  letter-spacing: -0.01em;
}
.brand .sub {
  font-size: 12px;
  color: var(--text-muted);
}
.topbar-right {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px;
}
.topbar-nav {
  display: inline-flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 6px;
}
a.nav-link {
  text-decoration: none;
  color: var(--text);
}
a.nav-link:hover {
  border-color: var(--accent);
  color: #fff;
}
.pill {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  padding: 4px 10px;
  border-radius: 999px;
  font-size: 12px;
  font-weight: 600;
  border: 1px solid var(--border);
  background: var(--bg-elev);
  color: var(--text-muted);
}
.pill.ok { color: var(--ok); border-color: rgba(34, 197, 94, 0.35); background: var(--ok-soft); }
.pill.warn { color: var(--warn); border-color: rgba(245, 158, 11, 0.35); background: var(--warn-soft); }
.pill.err { color: var(--err); border-color: rgba(239, 68, 68, 0.35); background: var(--err-soft); }
.dot {
  width: 7px;
  height: 7px;
  border-radius: 50%;
  background: currentColor;
}
.api-base-wrap {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  background: var(--bg-input);
  border: 1px solid var(--border);
  border-radius: var(--radius-sm);
  padding: 3px 8px;
  font-size: 12px;
  color: var(--text-muted);
}
.api-base-wrap input {
  background: transparent;
  border: none;
  color: var(--text);
  font-family: var(--mono);
  font-size: 12px;
  width: 170px;
  outline: none;
}

.layout {
  display: grid;
  grid-template-columns: 370px minmax(0, 1fr);
  min-height: calc(100vh - 57px);
}
@media (max-width: 980px) {
  .layout { grid-template-columns: 1fr; }
}
aside.sidebar {
  background: var(--bg-elev);
  border-right: 1px solid var(--border);
  padding: 18px;
  display: flex;
  flex-direction: column;
  gap: 14px;
}
main.workspace {
  padding: 18px 22px 28px;
  display: flex;
  flex-direction: column;
  gap: 14px;
  min-width: 0;
}

.section-title {
  font-size: 11px;
  font-weight: 700;
  text-transform: uppercase;
  letter-spacing: 0.08em;
  color: var(--text-dim);
  margin: 0 0 6px;
}
.field {
  display: flex;
  flex-direction: column;
  gap: 5px;
  margin-bottom: 10px;
}
.field label {
  font-size: 12px;
  font-weight: 600;
  color: var(--text-muted);
}
.field input[type="text"],
.field input[type="url"],
.field select,
.field textarea {
  width: 100%;
  background: var(--bg-input);
  color: var(--text);
  border: 1px solid var(--border);
  border-radius: var(--radius-sm);
  padding: 8px 10px;
  font-family: inherit;
  font-size: 13px;
  outline: none;
  transition: border-color 0.15s ease;
}
.field textarea {
  resize: vertical;
  min-height: 68px;
}
.field input:focus,
.field select:focus,
.field textarea:focus {
  border-color: var(--border-focus);
}

.toggles {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 8px;
  margin: 4px 0 6px;
}
.toggle-box {
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 8px 10px;
  background: var(--bg-input);
  border: 1px solid var(--border);
  border-radius: var(--radius-sm);
  cursor: pointer;
  font-size: 12px;
  color: var(--text);
  user-select: none;
}
.toggle-box input {
  accent-color: var(--accent);
  width: 15px;
  height: 15px;
  cursor: pointer;
}

.btn-stack {
  display: flex;
  flex-direction: column;
  gap: 8px;
}
.btn-row {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 8px;
}
button.btn {
  appearance: none;
  border: 1px solid var(--border);
  background: var(--bg-card);
  color: var(--text);
  border-radius: var(--radius-sm);
  padding: 9px 12px;
  font-size: 13px;
  font-weight: 600;
  cursor: pointer;
  transition: background 0.15s ease, border-color 0.15s ease, opacity 0.15s ease;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  gap: 6px;
}
button.btn:hover:not(:disabled) {
  border-color: #3d4f73;
  background: #1c273b;
}
button.btn:disabled {
  opacity: 0.5;
  cursor: not-allowed;
}
button.btn.primary {
  background: var(--accent);
  border-color: var(--accent);
  color: #fff;
}
button.btn.primary:hover:not(:disabled) {
  background: var(--accent-hover);
  border-color: var(--accent-hover);
}
button.btn.sm {
  padding: 6px 10px;
  font-size: 12px;
}

.status-bar {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  padding: 10px 14px;
  background: var(--bg-card);
  border: 1px solid var(--border);
  border-radius: var(--radius);
}
.status-msg {
  font-size: 13px;
  color: var(--text-muted);
}
.status-msg strong { color: var(--text); }
.download-group {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
}

.tabs {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
  border-bottom: 1px solid var(--border);
  padding-bottom: 8px;
}
.tab-btn {
  appearance: none;
  background: transparent;
  color: var(--text-muted);
  border: 1px solid transparent;
  border-radius: var(--radius-sm);
  padding: 7px 12px;
  font-size: 13px;
  font-weight: 600;
  cursor: pointer;
}
.tab-btn:hover { color: var(--text); background: var(--bg-elev); }
.tab-btn.active {
  color: #fff;
  background: var(--accent-soft);
  border-color: rgba(79, 140, 255, 0.45);
}

.tab-panel { display: none; }
.tab-panel.active { display: block; }

.card {
  background: var(--bg-card);
  border: 1px solid var(--border);
  border-radius: var(--radius);
  padding: 14px;
  margin-bottom: 12px;
}
.card h3 {
  margin: 0 0 8px;
  font-size: 14px;
  font-weight: 700;
}
.metrics-grid {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(150px, 1fr));
  gap: 10px;
  margin-bottom: 12px;
}
.metric {
  background: var(--bg-elev);
  border: 1px solid var(--border);
  border-radius: var(--radius-sm);
  padding: 10px 12px;
}
.metric .k {
  font-size: 11px;
  text-transform: uppercase;
  letter-spacing: 0.06em;
  color: var(--text-dim);
}
.metric .v {
  font-size: 18px;
  font-weight: 700;
  margin-top: 3px;
}

.preview-toolbar {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  margin-bottom: 10px;
}
iframe.article-frame {
  width: 100%;
  min-height: 620px;
  border: 1px solid var(--border);
  border-radius: var(--radius);
  background: #ffffff;
}
pre.code-box {
  margin: 0;
  padding: 12px;
  background: var(--bg-input);
  border: 1px solid var(--border);
  border-radius: var(--radius-sm);
  color: #cfe0ff;
  font-family: var(--mono);
  font-size: 12px;
  line-height: 1.5;
  overflow: auto;
  max-height: 540px;
  white-space: pre-wrap;
  word-break: break-word;
}

.stage-pills {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 6px;
  margin-bottom: 12px;
}
.stage-pill {
  padding: 5px 10px;
  border-radius: 999px;
  border: 1px solid var(--border);
  background: var(--bg-elev);
  color: var(--text-muted);
  font-size: 12px;
  font-weight: 600;
  cursor: pointer;
}
.stage-pill.active {
  background: var(--accent-soft);
  color: #fff;
  border-color: var(--accent);
}
.search-input {
  margin-left: auto;
  background: var(--bg-input);
  color: var(--text);
  border: 1px solid var(--border);
  border-radius: var(--radius-sm);
  padding: 6px 10px;
  font-size: 12px;
  min-width: 210px;
  outline: none;
}
.col-list {
  display: flex;
  flex-direction: column;
  gap: 8px;
}
details.col-item {
  background: var(--bg-elev);
  border: 1px solid var(--border);
  border-radius: var(--radius-sm);
  padding: 8px 12px;
}
details.col-item summary {
  cursor: pointer;
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px;
  font-weight: 600;
  font-size: 13px;
}
.tag {
  display: inline-block;
  padding: 2px 7px;
  border-radius: 4px;
  font-family: var(--mono);
  font-size: 11px;
  background: var(--bg-card);
  border: 1px solid var(--border);
  color: var(--text-muted);
}
.tag.lvl { color: #93c5fd; border-color: rgba(79, 140, 255, 0.4); }

.score-bar-row {
  display: grid;
  grid-template-columns: 200px 1fr 56px;
  align-items: center;
  gap: 10px;
  margin-bottom: 8px;
  font-size: 12px;
}
.bar-track {
  height: 8px;
  background: var(--bg-input);
  border-radius: 999px;
  overflow: hidden;
  border: 1px solid var(--border);
}
.bar-fill {
  height: 100%;
  background: linear-gradient(90deg, #4f8cff, #22c55e);
  border-radius: 999px;
}

.cms-subtabs {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
  margin-bottom: 10px;
}
.empty-state {
  padding: 36px 20px;
  text-align: center;
  color: var(--text-muted);
  border: 1px dashed var(--border);
  border-radius: var(--radius);
  background: var(--bg-elev);
}
.provider-bar {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  padding: 8px 20px;
  background: var(--bg-elev);
  border-bottom: 1px solid var(--border);
  font-size: 12px;
}
.provider-bar-left {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px;
}
.provider-chips {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 6px;
}
.file-drop {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  padding: 12px 14px;
  border: 1px dashed var(--border);
  border-radius: var(--radius-sm);
  background: var(--bg-input);
  margin-bottom: 10px;
}
.inline-form-grid {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(190px, 1fr));
  gap: 10px;
  margin-bottom: 10px;
}
.bundle-row {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  padding: 10px 12px;
  background: var(--bg-elev);
  border: 1px solid var(--border);
  border-radius: var(--radius-sm);
}
.metrics-strip {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(175px, 1fr));
  gap: 8px;
  margin-bottom: 12px;
  padding: 10px 12px;
  background: var(--bg-elev);
  border: 1px solid var(--border);
  border-radius: var(--radius);
}
.metrics-strip .strip-item {
  display: flex;
  flex-direction: column;
  gap: 3px;
}
.metrics-strip .strip-k {
  font-size: 11px;
  text-transform: uppercase;
  letter-spacing: 0.06em;
  color: var(--text-dim);
}
.metrics-strip .strip-v {
  font-size: 13px;
  font-weight: 700;
  color: var(--text);
  display: flex;
  flex-wrap: wrap;
  gap: 4px;
  align-items: center;
}
.spec-drawer {
  background: var(--bg-card);
  border: 1px solid rgba(79, 140, 255, 0.45);
  border-radius: var(--radius);
  padding: 14px;
  margin-bottom: 12px;
}
.spec-drawer-head {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  margin-bottom: 10px;
}
.spec-chip-list {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
  margin-top: 4px;
}
.tier-select {
  background: var(--bg-input);
  color: var(--text);
  border: 1px solid var(--border);
  border-radius: var(--radius-sm);
  padding: 6px 10px;
  font-size: 12px;
  outline: none;
}
table.timing-table {
  width: 100%;
  border-collapse: collapse;
  background: var(--bg-input);
  border: 1px solid var(--border);
  border-radius: var(--radius-sm);
  overflow: hidden;
  font-size: 12px;
  margin-bottom: 10px;
}
table.timing-table th,
table.timing-table td {
  padding: 7px 10px;
  border-bottom: 1px solid var(--border);
  text-align: left;
}
table.timing-table th {
  color: var(--text-dim);
  text-transform: uppercase;
  font-size: 11px;
  letter-spacing: 0.05em;
  background: var(--bg-elev);
}
.artifact-actions {
  display: inline-flex;
  flex-wrap: wrap;
  gap: 6px;
  align-items: center;
}
a.artifact-link {
  display: inline-flex;
  align-items: center;
  padding: 3px 8px;
  border-radius: var(--radius-sm);
  border: 1px solid var(--border);
  background: var(--bg-card);
  color: var(--accent);
  text-decoration: none;
  font-size: 11px;
  font-weight: 600;
}
a.artifact-link:hover {
  border-color: var(--accent);
  background: var(--accent-soft);
}
.artifact-file-list {
  display: flex;
  flex-direction: column;
  gap: 6px;
  margin-top: 8px;
}
.artifact-file-row {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  padding: 6px 10px;
  border: 1px solid var(--border);
  border-radius: var(--radius-sm);
  background: var(--bg-input);
  font-family: var(--mono);
  font-size: 12px;
}
.trace-path-note {
  font-family: var(--mono);
  font-size: 11px;
  color: var(--text-dim);
  margin: 0 0 8px;
  word-break: break-all;
}
details.trace-payload-details summary {
  cursor: pointer;
  color: var(--text);
  font-family: var(--mono);
  font-size: 11px;
  word-break: break-word;
}
</style>
</head>
<body>
<header class="topbar">
  <div class="brand">
    <div class="brand-mark">W2</div>
    <div>
      <h1>Waterfall v2 — Local PC Content Studio <span id="studio_version_badge" class="pill" style="font-size:11px;padding:2px 8px;vertical-align:middle;">v__STUDIO_VERSION__</span></h1>
      <div class="sub">Zero-dependency 60-column article generator &amp; CMS pack compiler</div>
    </div>
  </div>
  <div class="topbar-right">
    <nav class="topbar-nav" aria-label="Local SEO Stack Navigation">
      <a id="nav_root_dashboard" class="btn sm nav-link" href="http://127.0.0.1:8080/dashboard" target="_blank" rel="noopener noreferrer" title="Open Root SEO/GEO Local Dashboard">Root Dashboard (:8080)</a>
      <a id="nav_search_silo_studio" class="btn sm nav-link" href="http://127.0.0.1:8081/" target="_blank" rel="noopener noreferrer" title="Open Search Silo Local Studio">Search Silo (:8081)</a>
    </nav>
    <label class="api-base-wrap" title="Optional base URL when opened as a static HTML file">
      <span>API</span>
      <input id="api_base_input" type="text" placeholder="(same origin)" aria-label="API Base URL">
    </label>
    <span id="local_config_badge" class="pill" title="Redacted local runtime config (GET /v2/local-config)"><span class="dot"></span>Config: idle</span>
    <span id="silo_header_badge" class="pill" title="Search Silo (:8081) bridge status (GET /v2/silo/status)"><span class="dot"></span>Silo (:8081): idle</span>
    <span id="readiness_badge" class="pill"><span class="dot"></span>Readiness: idle</span>
    <button type="button" class="btn sm" id="btn_system_readiness" aria-label="Check System Readiness">System Readiness</button>
    <button type="button" class="btn sm" id="btn_wiring_audit" aria-label="Run 60-Column Wiring Audit">Column Wiring Audit</button>
  </div>
</header>

<section id="provider_status_bar" class="provider-bar" aria-label="Live Provider Status Bar">
  <div class="provider-bar-left">
    <span class="section-title" style="margin:0;">Live Provider Status</span>
    <div id="provider_chips" class="provider-chips">
      <span class="pill">Checking local providers...</span>
    </div>
  </div>
  <div class="download-group">
    <span id="provider_bar_readiness" class="pill">System Readiness: pending</span>
    <button type="button" class="btn sm" id="btn_refresh_providers" aria-label="Refresh Local Providers and System Readiness">Refresh Providers</button>
  </div>
</section>

<div class="layout">
  <aside class="sidebar">
    <div>
      <div class="section-title">Article Brief (Subject-Independent)</div>
      <form id="brief_form">
        <div class="field">
          <label for="keyword">Primary Keyword *</label>
          <input id="keyword" name="keyword" type="text" required placeholder="e.g. distributed database sharding strategies">
        </div>
        <div class="field">
          <label for="location">Target Market / Location</label>
          <input id="location" name="location" type="text" placeholder="e.g. Global / United States">
        </div>
        <div class="field">
          <label for="site_base_url">Site Base URL</label>
          <input id="site_base_url" name="site_base_url" type="url" placeholder="https://www.yoursite.org">
        </div>
        <div class="field">
          <label for="content_type_profile">Content Type Profile</label>
          <select id="content_type_profile" name="content_type_profile">
__CONTENT_TYPE_OPTIONS__
          </select>
        </div>
        <div class="field">
          <label for="webpage_kind">Webpage Kind (Any Page Type)</label>
          <input id="webpage_kind" name="webpage_kind" type="text" placeholder="Any webpage kind (e.g. Pricing Page, Homepage, About Us, Product Page, Case Study, Comparison, Location Page)">
        </div>
        <div class="field" style="margin-bottom:6px;">
          <label class="toggle-box" for="fill_all_columns">
            <input id="fill_all_columns" name="fill_all_columns" type="checkbox" checked>
            <span>Fill all 60/60 formula columns</span>
          </label>
        </div>
        <div class="field">
          <label for="llm_model">FastAPI Frontier Model Set</label>
          <select id="llm_model" name="llm_model" aria-label="Select FastAPI Frontier Model">
            <option value="auto">Auto — Full FastAPI Frontier Failover Set</option>
          </select>
        </div>
        <div class="field">
          <label for="overall_site_description">Overall Site Description</label>
          <textarea id="overall_site_description" name="overall_site_description" placeholder="Describe your publication, brand authority, audience, and editorial positioning..."></textarea>
        </div>
        <div class="field">
          <label for="page_topics_and_outcome">Page Topics &amp; Desired Outcome</label>
          <textarea id="page_topics_and_outcome" name="page_topics_and_outcome" placeholder="Key subtopics, evidence/frameworks to cover, and desired reader action..."></textarea>
        </div>

        <div class="toggles">
          <label class="toggle-box" for="dry_run">
            <input id="dry_run" name="dry_run" type="checkbox" checked>
            <span>Dry Run (offline)</span>
          </label>
          <label class="toggle-box" for="defer_media">
            <input id="defer_media" name="defer_media" type="checkbox" checked>
            <span>Defer Media (L5)</span>
          </label>
        </div>

        <div class="btn-stack">
          <button type="submit" class="btn primary" id="btn_generate" aria-label="Generate Masterpiece Article (Ctrl+Enter)" title="Shortcut: Ctrl+Enter">Generate Masterpiece (Ctrl+Enter)</button>
          <div class="btn-row">
            <button type="button" class="btn" id="btn_pre_publish_gate" aria-label="Run Pre-Publish Gate">Pre-Publish Gate</button>
            <button type="button" class="btn" id="btn_compile_cms" aria-label="Compile CMS Export Pack">Compile CMS Pack</button>
          </div>
          <button type="button" class="btn" id="btn_fetch_silo_brief" aria-label="Fetch Live Research Brief from Search Silo :8081">Fetch Silo Brief (:8081)</button>
          <div class="muted" id="silo_brief_status" style="font-size:11px;">Search Silo (:8081): not attached</div>
        </div>
      </form>
    </div>

    <div class="card" style="margin-bottom:0;">
      <h3>Local Server Diagnostics</h3>
      <div id="readiness_summary" class="status-msg">Click <strong>System Readiness</strong> or <strong>Column Wiring Audit</strong> to inspect the local runner.</div>
    </div>
  </aside>

  <main class="workspace">
    <div class="status-bar">
      <div id="status_message" class="status-msg">Ready. Fill in any subject brief and click <strong>Generate Masterpiece</strong>.</div>
      <div class="download-group">
        <button type="button" class="btn sm" id="btn_dl_json" aria-label="Download Masterpiece JSON" disabled>Download JSON</button>
        <button type="button" class="btn sm" id="btn_dl_html" aria-label="Download Rendered SSR HTML" disabled>Download HTML</button>
        <button type="button" class="btn sm" id="btn_dl_md" aria-label="Download Article Markdown" disabled>Download Markdown</button>
      </div>
    </div>

    <nav class="tabs" role="tablist" aria-label="Studio Output Views">
      <button type="button" class="tab-btn active" data-tab="preview" role="tab" aria-selected="true" aria-label="Rendered Article Preview Tab">Rendered Article Preview</button>
      <button type="button" class="tab-btn" data-tab="waterfall" role="tab" aria-selected="false" aria-label="60-Column Waterfall Inspector Tab">60-Column Waterfall Inspector (L1–L7)</button>
      <button type="button" class="tab-btn" data-tab="seo" role="tab" aria-selected="false" aria-label="SEO Head and JSON-LD Tab">SEO Head &amp; JSON-LD</button>
      <button type="button" class="tab-btn" data-tab="gate" role="tab" aria-selected="false" aria-label="Pre-Publish Gate and Scores Tab">Pre-Publish Gate &amp; Scores</button>
      <button type="button" class="tab-btn" data-tab="cms" role="tab" aria-selected="false" aria-label="CMS Export Tab">CMS Export (WordPress / Webflow / Shopify / Next.js)</button>
      <button type="button" class="tab-btn" data-tab="batch" role="tab" aria-selected="false" aria-label="CSV and Excel Batch Runner Tab">CSV / Excel Batch Runner</button>
      <button type="button" class="tab-btn" data-tab="library" role="tab" aria-selected="false" aria-label="Saved Local Articles Library and Traces Tab">Saved Local Articles Library &amp; Traces</button>
      <button type="button" class="tab-btn" data-tab="graphs" role="tab" aria-selected="false" aria-label="Local Graphs Tab">Local Graphs</button>
      <button type="button" class="tab-btn" data-tab="silo" role="tab" aria-selected="false" aria-label="Search Silo Tools Tab">Search Silo Tools (:8081)</button>
    </nav>

    <section id="panel_preview" class="tab-panel active" role="tabpanel">
      <div class="preview-toolbar">
        <div class="download-group">
          <button type="button" class="btn sm primary" id="btn_mode_html" aria-label="Show Rendered SSR HTML">Rendered SSR HTML</button>
          <button type="button" class="btn sm" id="btn_mode_md" aria-label="Show Markdown Source">Markdown Source</button>
          <button type="button" class="btn sm" id="btn_mode_raw_html" aria-label="Show Raw HTML Source">Raw HTML Source</button>
        </div>
        <span id="preview_stats" class="pill">No article generated yet</span>
      </div>
      <div id="article_metrics_strip" class="metrics-strip" aria-label="Live Article Metrics Strip">
        <div class="strip-item">
          <span class="strip-k">Word Count</span>
          <span class="strip-v" id="metric_word_count">—</span>
        </div>
        <div class="strip-item">
          <span class="strip-k">Reading Time</span>
          <span class="strip-v" id="metric_reading_time">—</span>
        </div>
        <div class="strip-item">
          <span class="strip-k">H1 / H2 / H3 Outline Check</span>
          <span class="strip-v" id="metric_outline_check">—</span>
        </div>
        <div class="strip-item">
          <span class="strip-k">JSON-LD Types</span>
          <span class="strip-v" id="metric_jsonld_types"><span class="tag">None yet</span></span>
        </div>
      </div>
      <div id="preview_empty" class="empty-state">
        Run <strong>Generate Masterpiece</strong> to inspect the rendered SSR HTML article and Markdown deliverable.
      </div>
      <iframe id="article_iframe" class="article-frame" sandbox="allow-same-origin" title="Rendered Article Preview" style="display:none;"></iframe>
      <pre id="article_source" class="code-box" style="display:none;"></pre>
    </section>

    <section id="panel_waterfall" class="tab-panel" role="tabpanel">
      <div class="stage-pills" id="stage_filter_bar">
        <button type="button" class="stage-pill active" data-stage="ALL" aria-label="Show All Waterfall Stages">All Stages</button>
        <button type="button" class="stage-pill" data-stage="L1" aria-label="Filter Stage L1 Columns">L1</button>
        <button type="button" class="stage-pill" data-stage="L2" aria-label="Filter Stage L2 Columns">L2</button>
        <button type="button" class="stage-pill" data-stage="L3" aria-label="Filter Stage L3 Columns">L3</button>
        <button type="button" class="stage-pill" data-stage="L4" aria-label="Filter Stage L4 Columns">L4</button>
        <button type="button" class="stage-pill" data-stage="L5" aria-label="Filter Stage L5 Columns">L5</button>
        <button type="button" class="stage-pill" data-stage="L6" aria-label="Filter Stage L6 Columns">L6</button>
        <button type="button" class="stage-pill" data-stage="L7" aria-label="Filter Stage L7 Columns">L7</button>
        <select id="col_tier_filter" class="tier-select" aria-label="Filter by capability tier">
          <option value="ALL">All Capability Tiers</option>
          <option value="reasoning_tier">reasoning_tier</option>
          <option value="writer_tier">writer_tier</option>
          <option value="extractor_tier">extractor_tier</option>
          <option value="judge_tier">judge_tier</option>
          <option value="deterministic_tool_tier">deterministic_tool_tier</option>
        </select>
        <input id="col_search" class="search-input" type="text" placeholder="Filter by column ID, name, or schema key..." aria-label="Search 60 waterfall columns">
      </div>
      <div id="waterfall_summary" class="metrics-grid"></div>
      <div id="spec_explorer_drawer" class="spec-drawer" aria-label="60-Column Spec Explorer Detail Drawer">
        <div class="spec-drawer-head">
          <div>
            <span class="section-title" style="margin:0;">60-Column Spec Explorer</span>
            <div id="spec_selected_title" style="font-size:14px;font-weight:700;margin-top:2px;">Select any column below to inspect depends_on, capability_tier, and required JSON Schema keys.</div>
          </div>
          <button type="button" class="btn sm" id="btn_close_spec_drawer" aria-label="Clear Column Spec Selection">Clear Selection</button>
        </div>
        <div class="metrics-grid" style="margin-bottom:10px;">
          <div class="metric">
            <div class="k">Capability Tier</div>
            <div class="v" id="spec_capability_tier" style="font-size:13px;">—</div>
          </div>
          <div class="metric">
            <div class="k">Upstream Dependencies (depends_on)</div>
            <div id="spec_depends_on" class="spec-chip-list"><span class="tag">None</span></div>
          </div>
          <div class="metric">
            <div class="k">Required JSON Schema Keys</div>
            <div id="spec_required_keys" class="spec-chip-list"><span class="tag">None</span></div>
          </div>
        </div>
        <pre id="spec_detail_json" class="code-box" style="max-height:220px;">Click "Inspect Spec" on any L1–L7 column card to view its full contract and live output.</pre>
      </div>
      <div id="waterfall_columns" class="col-list">
        <div class="empty-state">Generate an article or run <strong>Column Wiring Audit</strong> to inspect all L1–L7 columns.</div>
      </div>
    </section>

    <section id="panel_seo" class="tab-panel" role="tabpanel">
      <div id="seo_meta_cards" class="metrics-grid"></div>
      <div class="card">
        <h3>Extracted &lt;head&gt; Meta &amp; Link Tags</h3>
        <pre id="seo_head_code" class="code-box">Generate an article to inspect SEO head tags.</pre>
      </div>
      <div class="card">
        <h3>Extracted JSON-LD @graph</h3>
        <pre id="seo_jsonld_code" class="code-box">Generate an article to inspect JSON-LD structured data.</pre>
      </div>
    </section>

    <section id="panel_gate" class="tab-panel" role="tabpanel">
      <div id="score_metrics" class="metrics-grid"></div>
      <div class="card">
        <h3>Masterpiece Sub-Scores</h3>
        <div id="score_bars" class="status-msg">Generate an article to view composite and sub-scores.</div>
      </div>
      <div class="card">
        <h3>Pre-Publish Gate Report</h3>
        <pre id="gate_json" class="code-box">Click "Pre-Publish Gate" after generating an article to run the full HTML/prose/schema publish gate.</pre>
      </div>
      <div class="card">
        <h3>Human Review Approval (POST /v2/approve-human-review)</h3>
        <div class="inline-form-grid">
          <div class="field" style="margin-bottom:0;">
            <label for="review_approved_by">Approved By *</label>
            <input id="review_approved_by" name="review_approved_by" type="text" placeholder="e.g. editorial-reviewer@domain.org">
          </div>
          <div class="field" style="margin-bottom:0;">
            <label for="review_target_ref">Target Reference (Slug / Bundle)</label>
            <input id="review_target_ref" name="review_target_ref" type="text" placeholder="Auto-filled from keyword or Saved Library">
          </div>
          <div class="field" style="margin-bottom:0;">
            <label for="review_notes">Review Notes</label>
            <input id="review_notes" name="review_notes" type="text" placeholder="Verified claims, links, and schema compliance">
          </div>
        </div>
        <div class="preview-toolbar" style="margin-top:8px;">
          <label class="toggle-box" for="review_checklist_verified">
            <input id="review_checklist_verified" name="review_checklist_verified" type="checkbox" checked>
            <span>Editorial checklist verified</span>
          </label>
          <button type="button" class="btn primary sm" id="btn_approve_human_review" aria-label="Approve Human Review">Approve Human Review</button>
        </div>
        <pre id="approval_receipt_json" class="code-box">No human review approval recorded in this session yet.</pre>
      </div>
    </section>

    <section id="panel_cms" class="tab-panel" role="tabpanel">
      <div class="card" id="cms_release_pack_card" aria-label="Release Pack Preview Summary">
        <div class="spec-drawer-head" style="margin-bottom:8px;">
          <h3 style="margin:0;">Release Pack Preview (Draft-Safe Local Artifacts)</h3>
          <span id="cms_release_pack_badge" class="pill">Draft-Safe • Zero Auto-Publish</span>
        </div>
        <div id="cms_release_pack_list" class="metrics-grid" style="margin-bottom:0;">
          <div class="metric"><div class="k">WordPress</div><div class="v" style="font-size:12px;">wordpress_post.json</div></div>
          <div class="metric"><div class="k">Webflow</div><div class="v" style="font-size:12px;">webflow_item.json</div></div>
          <div class="metric"><div class="k">Shopify</div><div class="v" style="font-size:12px;">shopify_article.json</div></div>
          <div class="metric"><div class="k">Next.js</div><div class="v" style="font-size:12px;">nextjs_page.mdx</div></div>
          <div class="metric"><div class="k">Sitemap</div><div class="v" style="font-size:12px;">sitemap.xml</div></div>
          <div class="metric"><div class="k">Robots</div><div class="v" style="font-size:12px;">robots.txt</div></div>
          <div class="metric"><div class="k">2026 GEO</div><div class="v" style="font-size:12px;">llms.txt</div></div>
        </div>
      </div>
      <div class="cms-subtabs" id="cms_target_tabs">
        <button type="button" class="stage-pill active" data-cms="wordpress_rest_v2" aria-label="Select WordPress CMS Payload">WordPress</button>
        <button type="button" class="stage-pill" data-cms="webflow_cms_v2" aria-label="Select Webflow CMS Payload">Webflow</button>
        <button type="button" class="stage-pill" data-cms="shopify_os2" aria-label="Select Shopify CMS Payload">Shopify</button>
        <button type="button" class="stage-pill" data-cms="nextjs_app_router" aria-label="Select Next.js CMS Payload">Next.js</button>
        <button type="button" class="btn sm" id="btn_copy_cms" aria-label="Copy Active CMS Payload" style="margin-left:auto;">Copy Active CMS Payload</button>
      </div>
      <pre id="cms_json" class="code-box">Click "Compile CMS Pack" after generating an article to compile draft-safe WordPress, Webflow, Shopify, and Next.js payloads.</pre>
      <div class="card" id="cms_push_card" style="margin-top:12px;" aria-label="Draft-Only CMS Push Connector">
        <div class="spec-drawer-head" style="margin-bottom:8px;">
          <h3 style="margin:0;">Draft-Only CMS Push Connector (POST /v2/push-cms-draft)</h3>
          <span id="cms_push_badge" class="pill ok">Draft-Locked • Dry-Run Default</span>
        </div>
        <div class="metrics-grid" style="margin-bottom:8px;">
          <div class="field" style="margin:0;">
            <label for="cms_push_endpoint">Target CMS Base URL (or Next.js Subfolder)</label>
            <input id="cms_push_endpoint" type="text" placeholder="https://your-site.com (or subfolder name for Next.js)">
          </div>
          <div class="field" style="margin:0;">
            <label for="cms_push_token">Auth Token / App Password (never stored)</label>
            <input id="cms_push_token" type="password" autocomplete="off" placeholder="Optional for Dry-Run Preview; required for live draft push">
          </div>
          <div class="field" style="margin:0;">
            <label for="cms_push_extra_id">WP Username / Webflow Collection ID / Shopify Blog ID</label>
            <input id="cms_push_extra_id" type="text" placeholder="Optional: WP user, collection_id, or blog_id">
          </div>
        </div>
        <div class="preview-toolbar" style="margin-bottom:8px;">
          <label class="toggle-box" for="cms_push_dry_run">
            <input id="cms_push_dry_run" type="checkbox" checked>
            <span>Dry-Run Preview (no remote push)</span>
          </label>
          <button type="button" class="btn primary sm" id="btn_push_cms_draft" aria-label="Preview or Push Draft to Active CMS">Preview / Push Draft to Active CMS</button>
        </div>
        <pre id="cms_push_result_json" class="code-box" style="max-height:220px;">Compile a CMS pack above, enter your target URL (or Next.js folder), and click "Preview / Push Draft to Active CMS".</pre>
      </div>
    </section>

    <section id="panel_batch" class="tab-panel" role="tabpanel">
      <div class="card">
        <h3>CSV / Excel (.xlsx) Batch Upload &amp; Runner</h3>
        <div class="file-drop">
          <div>
            <label for="batch_file_input" style="font-weight:600;display:block;margin-bottom:4px;">Upload .csv or .xlsx Workbook</label>
            <input id="batch_file_input" name="batch_file_input" type="file" accept=".csv,.xlsx">
            <span id="batch_file_status" class="status-msg" style="margin-left:8px;">No file selected (or paste CSV below).</span>
          </div>
          <button type="button" class="btn sm" id="btn_load_sample_csv" aria-label="Load Sample 2-Row CSV">Load Sample 2-Row CSV</button>
        </div>
        <div class="inline-form-grid" style="margin-bottom:10px;align-items:end;">
          <div class="field" style="margin-bottom:0;grid-column:span 2;">
            <label for="preloaded_batch_select">Preloaded Research Batch CSV</label>
            <select id="preloaded_batch_select" name="preloaded_batch_select" aria-label="Select Preloaded Research Batch CSV">
              <option value="">Loading preloaded batches...</option>
            </select>
          </div>
          <div class="download-group" style="margin-bottom:0;">
            <button type="button" class="btn sm" id="btn_load_preloaded_batch" aria-label="Load Selected Preloaded Batch CSV">Load Preloaded Batch</button>
            <button type="button" class="btn sm" id="btn_refresh_preloaded_batches" aria-label="Refresh Preloaded Research Batches">Refresh Batches</button>
          </div>
        </div>
        <div class="field">
          <label for="batch_csv_text">CSV Rows (optional if uploading .xlsx)</label>
          <textarea id="batch_csv_text" name="batch_csv_text" style="min-height:110px;font-family:var(--mono);font-size:12px;" placeholder="content_type_profile,keyword,location,site_base_url,overall_site_description,page_topics_and_outcome"></textarea>
        </div>
        <div class="preview-toolbar">
          <div class="download-group">
            <label class="toggle-box" for="batch_dry_run">
              <input id="batch_dry_run" name="batch_dry_run" type="checkbox" checked>
              <span>Batch Dry Run</span>
            </label>
            <label class="toggle-box" for="batch_defer_media">
              <input id="batch_defer_media" name="batch_defer_media" type="checkbox" checked>
              <span>Defer Media</span>
            </label>
            <label class="api-base-wrap" for="batch_max_rows">
              <span>Max Rows</span>
              <input id="batch_max_rows" name="batch_max_rows" type="text" value="25" style="width:48px;">
            </label>
          </div>
          <div class="download-group">
            <button type="button" class="btn primary sm" id="btn_run_batch" aria-label="Run CSV or Excel Batch">Run CSV / Excel Batch</button>
            <button type="button" class="btn sm" id="btn_dl_batch_csv" aria-label="Download 63-Column CSV Export" disabled>Download 63-Col CSV</button>
            <button type="button" class="btn sm" id="btn_dl_batch_xlsx" aria-label="Download 63-Column XLSX Export" disabled>Download 63-Col XLSX</button>
            <button type="button" class="btn sm" id="btn_dl_batch_json" aria-label="Download Batch Summary JSON" disabled>Download Batch JSON</button>
          </div>
        </div>
      </div>
      <div id="batch_metrics" class="metrics-grid"></div>
      <div class="card">
        <h3>Batch Execution Summary (63-Column Export)</h3>
        <pre id="batch_result_json" class="code-box">Upload a .csv or .xlsx file (or load the sample CSV) and click "Run CSV / Excel Batch".</pre>
      </div>
    </section>

    <section id="panel_library" class="tab-panel" role="tabpanel">
      <div class="preview-toolbar">
        <div class="download-group">
          <button type="button" class="btn primary sm" id="btn_refresh_library" aria-label="Refresh Saved Local Articles Library">Refresh Saved Local Library</button>
          <button type="button" class="btn sm" id="btn_library_open_review" aria-label="Open Human Review Approval Form">Open Human Review Approval</button>
        </div>
        <span id="library_source_badge" class="pill">Source: not loaded</span>
      </div>
      <div id="library_metrics" class="metrics-grid"></div>
      <div id="published_artifacts_card" class="card">
        <h3>Published Artifacts &amp; Local Traces — Published Artifacts (Preview &amp; Download)</h3>
        <div id="library_bundles" class="col-list" style="margin-bottom:12px;">
          <div class="empty-state">Click <strong>Refresh Saved Local Library</strong> to list saved local article bundles from <code>GET /v2/published-artifacts</code>.</div>
        </div>
        <table id="published_artifacts_table" class="timing-table" aria-label="Published Artifacts Table">
          <thead>
            <tr>
              <th>Artifact Path</th>
              <th>Kind / Bucket</th>
              <th>Size</th>
              <th>Actions</th>
            </tr>
          </thead>
          <tbody id="published_artifacts_body">
            <tr><td colspan="4" style="color:var(--text-muted);">Refresh Saved Local Library to inspect individual artifact Preview &amp; Download links from <code>GET /v2/published-artifacts</code>.</td></tr>
          </tbody>
        </table>
      </div>
      <div id="local_traces_card" class="card">
        <div class="preview-toolbar">
          <div class="download-group">
            <h3 style="margin:0;margin-right:8px;align-self:center;">Offline Langfuse Traces (Local Traces)</h3>
            <button type="button" class="btn primary sm" id="btn_refresh_local_traces" aria-label="Refresh Offline Langfuse Traces">Refresh Local Traces</button>
            <label class="api-base-wrap" for="local_traces_limit">
              <span>Limit</span>
              <select id="local_traces_limit" name="local_traces_limit" class="tier-select" style="border:none;padding:2px 4px;" aria-label="Local Traces Limit">
                <option value="20">20</option>
                <option value="50" selected>50</option>
                <option value="100">100</option>
                <option value="200">200</option>
              </select>
            </label>
          </div>
          <span id="local_traces_badge" class="pill">Traces: not loaded</span>
        </div>
        <div id="local_traces_path" class="trace-path-note">Trace file: (not loaded yet)</div>
        <table id="local_traces_table" class="timing-table" aria-label="Offline Langfuse Traces Table">
          <thead>
            <tr>
              <th>Timestamp</th>
              <th>Path / Event Type</th>
              <th>Payload Summary</th>
            </tr>
          </thead>
          <tbody id="local_traces_body">
            <tr><td colspan="3" style="color:var(--text-muted);">Click <strong>Refresh Local Traces</strong> to inspect persisted offline traces from <code>GET /v2/local/traces?limit=50</code>.</td></tr>
          </tbody>
        </table>
      </div>
    </section>

    <section id="panel_graphs" class="tab-panel" role="tabpanel">
      <div class="card">
        <h3>Local Langflow DAG Runner (Zero-Cloud In-Process Execution)</h3>
        <div class="preview-toolbar">
          <div class="download-group">
            <button type="button" class="btn sm" id="btn_list_local_graphs" aria-label="Refresh Local Langflow Graphs">Refresh Local Graphs</button>
            <button type="button" class="btn primary sm" id="btn_run_article_graph" aria-label="Run 6-Node Article Masterpiece Graph">Run Article Graph (6-Node DAG)</button>
          </div>
          <span id="graph_promotion_verdict" class="pill">Promotion Verdict: not run</span>
        </div>
        <div class="inline-form-grid" style="margin-top:8px;">
          <div class="field" style="margin-bottom:0;">
            <label for="graph_council_field_id">Council Target Field ID</label>
            <select id="graph_council_field_id" name="graph_council_field_id">
              <option value="L2-101" selected>L2-101</option>
            </select>
          </div>
          <div class="field" style="margin-bottom:0;justify-content:flex-end;">
            <label class="toggle-box" for="graph_dry_run">
              <input id="graph_dry_run" name="graph_dry_run" type="checkbox" checked>
              <span>Graph Dry Run (offline)</span>
            </label>
          </div>
          <div class="field" style="margin-bottom:0;justify-content:flex-end;">
            <button type="button" class="btn primary sm" id="btn_run_council_graph" aria-label="Run 5-Model Council Graph">Run 5-Model Council Graph</button>
          </div>
        </div>
      </div>

      <div id="graphs_inventory_grid" class="metrics-grid"></div>

      <div class="card">
        <h3>Per-Node Execution Timings</h3>
        <table id="graph_timings_table" class="timing-table">
          <thead>
            <tr>
              <th>Node ID</th>
              <th>Status</th>
              <th>Elapsed (ms)</th>
            </tr>
          </thead>
          <tbody id="graph_timings_body">
            <tr><td colspan="3" style="color:var(--text-muted);">Run the Article Graph or 5-Model Council Graph to view per-node timings.</td></tr>
          </tbody>
        </table>
      </div>

      <div class="card">
        <h3>Local Graph Result Payload</h3>
        <pre id="graph_result_json" class="code-box">Click "Refresh Local Graphs", "Run Article Graph", or "Run 5-Model Council Graph".</pre>
      </div>
    </section>

    <section id="panel_silo" class="tab-panel" role="tabpanel">
      <div class="card">
        <div class="preview-toolbar">
          <div>
            <span class="section-title" style="margin:0;">Search Silo (:8081) Live Intelligence Suite</span>
            <h3 style="margin:2px 0 0;">SERP, Research Brief, Site Audit, GEO 2027 &amp; Content Pack</h3>
          </div>
          <div class="download-group">
            <span id="silo_panel_status_badge" class="pill"><span class="dot"></span>Silo (:8081): idle</span>
            <button type="button" class="btn sm" id="btn_silo_status" aria-label="Check Search Silo Status">Check Silo Status</button>
          </div>
        </div>
        <div class="inline-form-grid" style="margin-top:10px;">
          <div class="field" style="margin-bottom:0;">
            <label for="silo_domain_input">Target Domain / Site URL</label>
            <input id="silo_domain_input" name="silo_domain_input" type="text" placeholder="Uses Site Base URL from Brief if blank">
          </div>
          <div class="field" style="margin-bottom:0;">
            <label for="silo_keyword_input">Keyword / Search Query</label>
            <input id="silo_keyword_input" name="silo_keyword_input" type="text" placeholder="Uses Primary Keyword from Brief if blank">
          </div>
          <div class="field" style="margin-bottom:0;">
            <label for="silo_country_input">Country Code</label>
            <input id="silo_country_input" name="silo_country_input" type="text" value="gb" placeholder="gb">
          </div>
          <div class="field" style="margin-bottom:0;">
            <label for="silo_top_n_input">Top N Competitors / URLs</label>
            <input id="silo_top_n_input" name="silo_top_n_input" type="number" min="1" max="50" value="10">
          </div>
        </div>
        <div class="download-group" style="margin-top:12px;">
          <button type="button" class="btn primary sm" id="btn_silo_brief" aria-label="Fetch Research Brief from Search Silo">Fetch Research Brief</button>
          <button type="button" class="btn sm" id="btn_silo_serp" aria-label="Run Live SERP Snapshot">Live SERP Snapshot</button>
          <button type="button" class="btn sm" id="btn_silo_site_audit" aria-label="Run Search Silo Site Audit">Site Audit</button>
          <button type="button" class="btn sm" id="btn_silo_geo2027" aria-label="Run GEO 2027 and AI Citations Check">GEO 2027 &amp; AI Citations</button>
          <button type="button" class="btn sm" id="btn_silo_content_pack" aria-label="Fetch Site Content Pack">Site Content Pack</button>
          <button type="button" class="btn sm" id="btn_silo_attach_brief" aria-label="Attach Search Silo Brief to Article Brief Form" disabled>Attach Brief to Article Form</button>
        </div>
        <div class="inline-form-grid" style="margin-top:12px;align-items:end;">
          <div class="field" style="margin-bottom:0;grid-column:span 3;">
            <label for="silo_preloaded_brief_select">Preloaded Saved Research Brief</label>
            <select id="silo_preloaded_brief_select" name="silo_preloaded_brief_select" aria-label="Select Preloaded Research Brief">
              <option value="">Loading preloaded briefs...</option>
            </select>
          </div>
          <div class="download-group" style="margin-bottom:0;">
            <button type="button" class="btn sm" id="btn_load_preloaded_brief" aria-label="Load Selected Preloaded Brief">Load Selected Brief</button>
          </div>
        </div>
      </div>

      <div id="silo_summary_grid" class="metrics-grid"></div>

      <div class="card">
        <h3>Search Silo Tool Output</h3>
        <pre id="silo_result_json" class="code-box">Run any Search Silo (:8081) tool above to inspect live SERP, Site Audit, GEO 2027, or Content Pack JSON.</pre>
      </div>
    </section>

    <section id="site_discovery_panel" class="card" aria-label="Site Discovery Panel" style="margin-top:4px;">
      <div class="preview-toolbar" style="margin-bottom:10px;">
        <div>
          <span class="section-title" style="margin:0;">Autonomous Site Discovery (POST /v2/site-discovery)</span>
          <h3 style="margin:2px 0 0;">Per-Site Discovery Plan &amp; First-Party Evidence Normalizer</h3>
        </div>
        <div class="download-group">
          <span id="discovery_status_badge" class="pill">Site Discovery: idle</span>
          <button type="button" class="btn primary sm" id="btn_run_site_discovery" aria-label="Run Site Discovery Plan">Run Site Discovery</button>
          <button type="button" class="btn sm" id="btn_clear_site_discovery" aria-label="Clear Site Discovery Results">Clear</button>
        </div>
      </div>

      <div class="inline-form-grid" style="margin-bottom:10px;">
        <div class="field" style="margin-bottom:0;">
          <label for="discovery_domain_input">Target Domain or Site URL</label>
          <input id="discovery_domain_input" name="discovery_domain" type="text" placeholder="e.g. https://acme-cloud.io or acme-cloud.io" aria-label="Site Discovery Domain or URL">
        </div>
        <div class="field" style="margin-bottom:0;">
          <label for="discovery_site_type">Site Type (optional override)</label>
          <select id="discovery_site_type" name="discovery_site_type" aria-label="Site Discovery Site Type">
            <option value="">Auto-detect from profile signals</option>
            <option value="local_service">Local Service</option>
            <option value="b2b_saas">B2B SaaS</option>
            <option value="professional_services">Professional Services</option>
            <option value="ecommerce">E-Commerce</option>
            <option value="editorial_media">Editorial / Media</option>
            <option value="general">General</option>
          </select>
        </div>
      </div>

      <div class="field" style="margin-bottom:10px;">
        <label for="discovery_evidence_notes">Optional First-Party Evidence Notes (one statement per line, or JSON array)</label>
        <textarea id="discovery_evidence_notes" name="discovery_evidence_notes" placeholder="e.g. ISO 27001 certified security controls&#10;99.98% measured API uptime across Q1 telemetry" aria-label="Site Discovery Optional Evidence Notes"></textarea>
      </div>

      <div id="discovery_summary_grid" class="metrics-grid" style="margin-bottom:10px;"></div>

      <div class="card" style="margin-bottom:10px;">
        <h3>Discovery Questions (site_discovery_v1)</h3>
        <div id="discovery_questions_list" class="status-msg">Enter a domain or site brief signals and click <strong>Run Site Discovery</strong>.</div>
      </div>

      <div class="card" style="margin-bottom:10px;">
        <h3>Metadata-Only Discovery Prompt Block</h3>
        <pre id="discovery_prompt_block" class="code-box">Run Site Discovery to preview the metadata-only prompt block (never leaks raw evidence statements or sources).</pre>
      </div>

      <details>
        <summary style="cursor:pointer;color:var(--text-muted);font-size:12px;font-weight:600;">Full site_discovery_v1 JSON Payload</summary>
        <pre id="discovery_result_json" class="code-box" style="margin-top:8px;">Run Site Discovery to inspect the deterministic site_discovery_v1 response.</pre>
      </details>

      <div id="evidence_interview_workflow" class="card" style="margin-top:12px;">
        <div class="preview-toolbar" style="margin-bottom:10px;">
          <div>
            <span class="section-title" style="margin:0;">Interactive Per-Website Evidence Intake &amp; Q&amp;A Vault (/v2/evidence/*)</span>
            <h3 style="margin:2px 0 0;">Site Evidence Discovery, Verification &amp; L4-904 / L6-501 Readiness</h3>
          </div>
          <div class="download-group">
            <span id="ev_workflow_status_badge" class="pill">Evidence Vault: idle</span>
            <button type="button" class="btn primary sm" id="btn_ev_ingest" aria-label="Ingest Site and Generate Tailored Questions">Ingest Site &amp; Generate Tailored Questions</button>
            <button type="button" class="btn sm" id="btn_ev_load_vault" aria-label="Load Vault Evidence">Load Vault Evidence</button>
          </div>
        </div>

        <div class="inline-form-grid" style="margin-bottom:10px;">
          <div class="field" style="margin-bottom:0;">
            <label for="ev_site_url">Site URL (Evidence Vault Key)</label>
            <input id="ev_site_url" name="ev_site_url" type="url" placeholder="https://acme-cloud.io" aria-label="Evidence Intake Site URL">
          </div>
          <div class="field" style="margin-bottom:0;">
            <label for="ev_keyword">Target Keyword (Tailored Q&amp;A Context)</label>
            <input id="ev_keyword" name="ev_keyword" type="text" placeholder="e.g. enterprise workflow automation audit" aria-label="Evidence Intake Target Keyword">
          </div>
        </div>

        <div class="field" style="margin-bottom:10px;">
          <label for="ev_local_paths">Optional Local Paths (HTML / Markdown / TXT files or folder drop for HTTP 403 / offline fallback — one path per line)</label>
          <textarea id="ev_local_paths" name="ev_local_paths" placeholder="e.g. C:/site-exports/about.html&#10;C:/site-exports/case-studies.md" aria-label="Optional Local File or Folder Paths for Evidence Ingest"></textarea>
        </div>

        <div class="toggles" style="margin-bottom:10px;">
          <label class="toggle-box" for="ev_crawl_toggle">
            <input id="ev_crawl_toggle" name="ev_crawl_toggle" type="checkbox" checked>
            <span>Polite site crawl (auto-falls back on HTTP 403)</span>
          </label>
          <label class="toggle-box" for="use_vault_evidence_toggle">
            <input id="use_vault_evidence_toggle" name="use_vault_evidence_toggle" type="checkbox" checked>
            <span>Use Vault Evidence in Article Generation (use_vault_evidence)</span>
          </label>
        </div>

        <div id="ev_blocked_banner" class="card" role="alert" style="display:none;margin-bottom:10px;border-color:rgba(245, 158, 11, 0.55);background:var(--warn-soft);"></div>

        <div id="ev_readiness_badges" class="download-group" style="margin-bottom:10px;flex-wrap:wrap;">
          <span id="ev_badge_l4_904" class="pill">L4-904: not evaluated</span>
          <span id="ev_badge_l6_501" class="pill">L6-501: —</span>
          <span id="ev_badge_l6_502" class="pill">L6-502: BLOCKED</span>
        </div>

        <div id="ev_actionable_gaps" class="status-msg" style="margin-bottom:10px;">Ingest a site or load its Evidence Vault to evaluate L4-904 / L6-501 / L6-502 readiness.</div>

        <div class="card" style="margin-bottom:10px;">
          <h3>1. Extracted Evidence Candidates (Check Verified Claims)</h3>
          <div id="ev_extracted_list" class="status-msg">Click <strong>Ingest Site &amp; Generate Tailored Questions</strong> to extract candidate claims from the site or dropped local files.</div>
        </div>

        <div class="card" style="margin-bottom:10px;">
          <h3>2. Tailored Per-Website Q&amp;A Interview</h3>
          <div id="ev_questions_form" class="status-msg">Tailored site-specific and keyword-specific questions will appear here after ingestion.</div>
          <div class="preview-toolbar" style="margin-top:10px;">
            <span class="status-msg">Answers and checked claims are normalized into canonical first-party evidence and saved to the per-site SQLite vault.</span>
            <button type="button" class="btn primary sm" id="btn_ev_submit" aria-label="Compile and Save to Site Evidence Vault">Compile &amp; Save to Site Evidence Vault</button>
          </div>
        </div>

        <div class="card">
          <h3>3. Stored Site Evidence Vault</h3>
          <div id="ev_vault_list" class="status-msg">Click <strong>Load Vault Evidence</strong> or save interview answers to view persisted per-site evidence.</div>
        </div>
      </div>
    </section>

    <section id="local_graphs_panel" class="card" aria-label="Local Graphs Status Panel" style="margin-top:4px;">
      <div class="preview-toolbar" style="margin-bottom:10px;">
        <div>
          <span class="section-title" style="margin:0;">Local Graphs Inventory (GET /v2/local-graphs)</span>
          <h3 style="margin:2px 0 0;">Offline Graph Readiness &amp; Node Summary</h3>
        </div>
        <div class="download-group">
          <span id="local_graphs_status_badge" class="pill">Local Graphs: idle</span>
          <button type="button" class="btn primary sm" id="btn_refresh_local_graphs" aria-label="Refresh Local Graphs Status">Refresh Local Graphs</button>
        </div>
      </div>

      <div id="local_graphs_summary_grid" class="metrics-grid" style="margin-bottom:10px;"></div>

      <div id="local_graphs_cards_list" class="status-msg">Click <strong>Refresh Local Graphs</strong> to inspect local graph readiness, node counts, and run endpoints.</div>
    </section>

    <section id="handoff_map_panel" class="card" aria-label="Search Silo HANDOFF Map Browser" style="margin-top:4px;">
      <div class="preview-toolbar" style="margin-bottom:10px;">
        <div>
          <span class="section-title" style="margin:0;">Search Silo HANDOFF Map Browser (GET /v2/handoff/map, /v2/handoff/page &amp; /v2/handoff/bundle.zip)</span>
          <h3 style="margin:2px 0 0;">Browse Ordered Silo Pages &amp; Load Verbatim Briefs</h3>
        </div>
        <div class="download-group">
          <span id="handoff_status_badge" class="pill">Handoff Map: idle</span>
          <button type="button" class="btn primary sm" id="btn_load_handoff_map" aria-label="Load Handoff Map">Load Handoff Map</button>
          <button type="button" class="btn sm" id="btn_download_handoff_zip" aria-label="Download all Search Silo handoff files as a ZIP archive">Download All (ZIP)</button>
        </div>
      </div>

      <div class="inline-form-grid" style="margin-bottom:10px;">
        <div class="field" style="margin-bottom:0;grid-column:span 2;">
          <label for="handoff_domain_input">Domain (defaults to Site Base URL host)</label>
          <input id="handoff_domain_input" name="handoff_domain_input" type="text" placeholder="e.g. example.com (defaults to Site Base URL host)" aria-label="Handoff Map Domain">
        </div>
        <div class="field" style="margin-bottom:0;">
          <label for="handoff_priority_filter">Priority Filter</label>
          <select id="handoff_priority_filter" name="handoff_priority_filter" aria-label="Handoff Priority Filter">
            <option value="all" selected>all</option>
            <option value="high">high</option>
            <option value="medium">medium</option>
            <option value="low">low</option>
          </select>
        </div>
      </div>

      <div id="handoff_summary_badges" class="download-group" style="margin-bottom:10px;flex-wrap:wrap;" aria-label="Handoff Map Summary Badges">
        <span id="handoff_badge_total_pages" class="pill">total_pages: —</span>
        <span id="handoff_badge_high" class="pill">high: —</span>
        <span id="handoff_badge_medium" class="pill">medium: —</span>
        <span id="handoff_badge_low" class="pill">low: —</span>
        <span id="handoff_badge_valid_pages" class="pill">valid_pages: —</span>
        <span id="handoff_badge_problems_count" class="pill">handoff_problems_count: —</span>
      </div>

      <div id="handoff_evidence_notice" class="card" role="status" style="display:none;margin-bottom:10px;"></div>

      <div style="overflow-x:auto;">
        <table id="handoff_map_table" class="timing-table" aria-label="Search Silo Handoff Map Results">
          <thead>
            <tr>
              <th>page_id</th>
              <th>priority</th>
              <th>keyword</th>
              <th>serp_engines</th>
              <th>competitor_count</th>
              <th>valid</th>
              <th>Action</th>
            </tr>
          </thead>
          <tbody id="handoff_map_tbody">
            <tr><td colspan="7" style="color:var(--text-muted);">Enter a domain (or fill Site Base URL) and click <strong>Load Handoff Map</strong> to browse Search Silo handoff pages.</td></tr>
          </tbody>
        </table>
      </div>
    </section>
  </main>
</div>

<script>
(function () {
  "use strict";

  const DEFAULT_API_BASE = __API_BASE_JSON__;
  const COLUMN_SPEC_CATALOG = __COLUMN_SPECS_JSON__;
  const SPEC_BY_ID = {};
  (Array.isArray(COLUMN_SPEC_CATALOG) ? COLUMN_SPEC_CATALOG : []).forEach((s) => {
    if (s && s.field_id) SPEC_BY_ID[s.field_id] = s;
  });

  const state = {
    lastMasterpiece: null,
    lastGate: null,
    lastCmsPack: null,
    lastWiringAudit: null,
    lastReadiness: null,
    lastLocalProviders: null,
    lastBatchResult: null,
    batchXlsxBase64: "",
    batchFilename: "",
    lastLibrary: null,
    lastLocalTraces: null,
    lastApproval: null,
    lastSiteDiscovery: null,
    lastEvidenceIngest: null,
    lastEvidenceSubmit: null,
    lastEvidenceVault: null,
    lastHandoffMap: null,
    lastHandoffPage: null,
    extractedEvidenceItems: [],
    tailoredQuestions: [],
    previewMode: "html",
    activeStage: "ALL",
    activeTier: "ALL",
    selectedSpecCol: "",
    activeCmsTarget: "wordpress_rest_v2"
  };

  const $ = (id) => document.getElementById(id);
  const apiBaseInput = $("api_base_input");
  apiBaseInput.value = DEFAULT_API_BASE;

  function apiUrl(path) {
    const base = (apiBaseInput.value || "").trim().replace(/\\/+$/, "");
    return base ? base + path : path;
  }

  function decodeBasicEntities(str) {
    return String(str == null ? "" : str)
      .replace(/&quot;/g, '"')
      .replace(/&gt;/g, ">")
      .replace(/&lt;/g, "<")
      .replace(/&amp;/g, "&");
  }

  function makeSpan(cls, text) {
    const el = document.createElement("span");
    if (cls) el.className = cls;
    el.textContent = String(text == null ? "" : text);
    return el;
  }

  function setDotPill(el, cls, text) {
    if (!el) return;
    if (cls != null) el.className = cls;
    const dot = document.createElement("span");
    dot.className = "dot";
    el.replaceChildren(dot, document.createTextNode(String(text == null ? "" : text)));
  }

  function makeMetricCard(label, value, valueStyle) {
    const card = document.createElement("div");
    card.className = "metric";
    const kEl = document.createElement("div");
    kEl.className = "k";
    kEl.textContent = String(label == null ? "" : label);
    const vEl = document.createElement("div");
    vEl.className = "v";
    if (valueStyle) vEl.setAttribute("style", valueStyle);
    vEl.textContent = String(value == null ? "" : value);
    card.appendChild(kEl);
    card.appendChild(vEl);
    return card;
  }

  function setStatus(msg) {
    const el = $("status_message");
    if (!el) return;
    const raw = String(msg == null ? "" : msg);
    const frag = document.createDocumentFragment();
    const re = /<strong>([\\s\\S]*?)<\\/strong>/gi;
    let last = 0;
    let m;
    while ((m = re.exec(raw)) !== null) {
      if (m.index > last) {
        frag.appendChild(document.createTextNode(decodeBasicEntities(raw.slice(last, m.index))));
      }
      const strong = document.createElement("strong");
      strong.textContent = decodeBasicEntities(m[1]);
      frag.appendChild(strong);
      last = re.lastIndex;
    }
    if (last < raw.length) {
      frag.appendChild(document.createTextNode(decodeBasicEntities(raw.slice(last))));
    }
    el.replaceChildren(frag);
  }

  function escHtml(str) {
    return String(str == null ? "" : str)
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;");
  }

  async function apiFetch(path, options) {
    const res = await fetch(apiUrl(path), options);
    const text = await res.text();
    let data = {};
    try { data = text ? JSON.parse(text) : {}; } catch (_) { data = { raw_text: text }; }
    if (!res.ok) {
      const errMsg = data.error || data.message || ("HTTP " + res.status);
      throw new Error(errMsg);
    }
    return data;
  }

  function collectBriefPayload() {
    const profile = $("content_type_profile").value;
    const modelEl = $("llm_model");
    const chosenModel = modelEl ? String(modelEl.value || "auto").trim() : "auto";
    const wpKindEl = $("webpage_kind");
    const fillAllEl = $("fill_all_columns");
    const payload = {
      keyword: $("keyword").value.trim(),
      location: $("location").value.trim(),
      site_base_url: $("site_base_url").value.trim(),
      overall_site_description: $("overall_site_description").value.trim(),
      page_topics_and_outcome: $("page_topics_and_outcome").value.trim(),
      content_type_profile: profile,
      content_type: profile,
      webpage_kind: wpKindEl ? wpKindEl.value.trim() : "",
      fill_all_columns: fillAllEl ? fillAllEl.checked : true,
      include_excel_export: true,
      dry_run: $("dry_run").checked,
      defer_media: $("defer_media").checked,
      include_pipeline_result: true
    };
    if (chosenModel && chosenModel.toLowerCase() !== "auto") {
      payload.llm_model = chosenModel;
    }
    if (state.lastSiloBrief && state.lastSiloBrief.research_brief_path) {
      payload.research_brief_path = state.lastSiloBrief.research_brief_path;
      if (state.lastSiloBrief.research_brief_sha256) {
        payload.research_brief_sha256 = state.lastSiloBrief.research_brief_sha256;
      }
    }
    const vaultToggle = $("use_vault_evidence_toggle");
    if (vaultToggle && vaultToggle.checked) {
      payload.use_vault_evidence = true;
      if (!payload.site_base_url) {
        const evUrlEl = $("ev_site_url");
        const discUrlEl = $("discovery_domain_input");
        const fallbackUrl = ((evUrlEl && evUrlEl.value) || (discUrlEl && discUrlEl.value) || "").trim();
        if (fallbackUrl) payload.site_base_url = fallbackUrl;
      }
    }
    return payload;
  }

  function slugify(str) {
    return (str || "article").toLowerCase().replace(/[^a-z0-9]+/g, "-").replace(/^-+|-+$/g, "").slice(0, 64) || "article";
  }

  function triggerDownload(filename, content, mimeType) {
    const blob = new Blob([content], { type: mimeType });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = filename;
    document.body.appendChild(a);
    a.click();
    a.remove();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
  }

  // Tab switching
  document.querySelectorAll(".tab-btn").forEach((btn) => {
    btn.addEventListener("click", () => {
      const target = btn.getAttribute("data-tab");
      document.querySelectorAll(".tab-btn").forEach((b) => {
        const active = b === btn;
        b.classList.toggle("active", active);
        b.setAttribute("aria-selected", active ? "true" : "false");
      });
      document.querySelectorAll(".tab-panel").forEach((p) => {
        p.classList.toggle("active", p.id === "panel_" + target);
      });
      if (target === "library") {
        if (!state.lastLibrary) runLoadLibrary();
        if (!state.lastLocalTraces) runLoadLocalTraces(true);
      }
    });
  });

  function collectJsonLdTypes(node, acc) {
    if (!node || typeof node !== "object") return;
    if (Array.isArray(node)) {
      node.forEach((item) => collectJsonLdTypes(item, acc));
      return;
    }
    if (node["@type"]) {
      const t = node["@type"];
      if (Array.isArray(t)) {
        t.forEach((x) => { if (x) acc.add(String(x)); });
      } else {
        acc.add(String(t));
      }
    }
    if (Array.isArray(node["@graph"])) {
      node["@graph"].forEach((item) => collectJsonLdTypes(item, acc));
    }
  }

  function renderArticleMetricsStrip(htmlStr, mdStr) {
    const words = mdStr
      ? mdStr.trim().split(/\\s+/).filter(Boolean).length
      : (htmlStr ? htmlStr.replace(/<[^>]+>/g, " ").trim().split(/\\s+/).filter(Boolean).length : 0);
    const readMins = words ? Math.max(1, Math.ceil(words / 220)) : 0;

    $("metric_word_count").textContent = words ? words.toLocaleString() + " words" : "—";
    $("metric_reading_time").textContent = readMins ? readMins + " min read" : "—";

    if (!htmlStr) {
      $("metric_outline_check").textContent = "—";
      $("metric_jsonld_types").replaceChildren(makeSpan("tag", "None yet"));
      return;
    }

    const parser = new DOMParser();
    const doc = parser.parseFromString(htmlStr, "text/html");
    const h1Count = doc.querySelectorAll("h1").length;
    const h2Count = doc.querySelectorAll("h2").length;
    const h3Count = doc.querySelectorAll("h3").length;
    const outlineOk = h1Count === 1 && h2Count >= 1;
    const outlineCls = outlineOk ? "ok" : "warn";
    $("metric_outline_check").replaceChildren(
      makeSpan("pill " + outlineCls, "H1: " + h1Count + " • H2: " + h2Count + " • H3: " + h3Count + (outlineOk ? " (OK)" : " (Check)"))
    );

    const typeSet = new Set();
    Array.from(doc.querySelectorAll('script[type="application/ld+json"]')).forEach((s) => {
      try {
        collectJsonLdTypes(JSON.parse(s.textContent || "{}"), typeSet);
      } catch (_) {}
    });
    const types = Array.from(typeSet);
    const jsonldEl = $("metric_jsonld_types");
    if (types.length) {
      const frag = document.createDocumentFragment();
      types.forEach((t) => frag.appendChild(makeSpan("pill ok", t)));
      jsonldEl.replaceChildren(frag);
    } else {
      jsonldEl.replaceChildren(makeSpan("pill warn", "No JSON-LD @type"));
    }
  }

  // Preview mode switching
  function renderPreview() {
    const mp = state.lastMasterpiece;
    const deliv = (mp && mp.deliverables) || {};
    const htmlStr = deliv.masterpiece_page_ssr_html || "";
    const mdStr = deliv.masterpiece_page_md || "";
    const hasData = Boolean(htmlStr || mdStr);

    $("preview_empty").style.display = hasData ? "none" : "block";
    $("btn_dl_json").disabled = !mp;
    $("btn_dl_html").disabled = !htmlStr;
    $("btn_dl_md").disabled = !mdStr;

    renderArticleMetricsStrip(htmlStr, mdStr);

    if (!hasData) {
      $("article_iframe").style.display = "none";
      $("article_source").style.display = "none";
      return;
    }

    const words = mdStr ? mdStr.trim().split(/\\s+/).filter(Boolean).length : 0;
    $("preview_stats").textContent = words + " words | HTML " + htmlStr.length + " chars";

    $("btn_mode_html").classList.toggle("primary", state.previewMode === "html");
    $("btn_mode_md").classList.toggle("primary", state.previewMode === "md");
    $("btn_mode_raw_html").classList.toggle("primary", state.previewMode === "raw_html");

    if (state.previewMode === "html") {
      $("article_iframe").style.display = "block";
      $("article_source").style.display = "none";
      $("article_iframe").srcdoc = htmlStr;
    } else {
      $("article_iframe").style.display = "none";
      $("article_source").style.display = "block";
      $("article_source").textContent = state.previewMode === "md" ? mdStr : htmlStr;
    }
  }

  $("btn_mode_html").addEventListener("click", () => { state.previewMode = "html"; renderPreview(); });
  $("btn_mode_md").addEventListener("click", () => { state.previewMode = "md"; renderPreview(); });
  $("btn_mode_raw_html").addEventListener("click", () => { state.previewMode = "raw_html"; renderPreview(); });

  // SEO Head & JSON-LD extractor
  function renderSeoTab() {
    const htmlStr = (state.lastMasterpiece && state.lastMasterpiece.deliverables && state.lastMasterpiece.deliverables.masterpiece_page_ssr_html) || "";
    if (!htmlStr) return;

    const parser = new DOMParser();
    const doc = parser.parseFromString(htmlStr, "text/html");
    const title = (doc.querySelector("title") && doc.querySelector("title").textContent) || "(none)";
    const desc = (doc.querySelector('meta[name="description"]') && doc.querySelector('meta[name="description"]').getAttribute("content")) || "(none)";
    const canonical = (doc.querySelector('link[rel="canonical"]') && doc.querySelector('link[rel="canonical"]').getAttribute("href")) || "(none)";
    const ldScripts = Array.from(doc.querySelectorAll('script[type="application/ld+json"]'));

    const seoCardsFrag = document.createDocumentFragment();
    [
      { k: "Title", v: title },
      { k: "Canonical", v: canonical },
      { k: "JSON-LD Scripts", v: String(ldScripts.length) },
      { k: "Meta Description Len", v: String(desc === "(none)" ? 0 : desc.length) + " chars" }
    ].forEach((m) => {
      seoCardsFrag.appendChild(makeMetricCard(m.k, m.v, "font-size:13px;word-break:break-word;"));
    });
    $("seo_meta_cards").replaceChildren(seoCardsFrag);

    const headNodes = Array.from(doc.head.querySelectorAll("title, meta, link"));
    $("seo_head_code").textContent = headNodes.map((n) => n.outerHTML).join("\\n") || "(no head tags found)";

    const parsedLd = ldScripts.map((s) => {
      try { return JSON.parse(s.textContent || "{}"); }
      catch (_) { return { raw: s.textContent || "" }; }
    });
    $("seo_jsonld_code").textContent = parsedLd.length
      ? JSON.stringify(parsedLd.length === 1 ? parsedLd[0] : parsedLd, null, 2)
      : "(no application/ld+json blocks found)";
  }

  // 60-Column Waterfall Inspector (L1-L7) & Spec Explorer Drawer
  function getMergedColumnMeta(fid, auditMap) {
    const spec = SPEC_BY_ID[fid] || {};
    const audit = (auditMap && auditMap[fid]) || {};
    return {
      field_id: fid,
      field_name: audit.field_name || spec.field_name || "",
      waterfall_level: audit.waterfall_level || spec.waterfall_level || 0,
      capability_tier: audit.capability_tier || spec.capability_tier || "",
      depends_on: Array.isArray(spec.depends_on) ? spec.depends_on : (Array.isArray(audit.depends_on) ? audit.depends_on : []),
      required_schema_keys: Array.isArray(spec.required_schema_keys) ? spec.required_schema_keys : [],
      schema_property_keys: Array.isArray(spec.schema_property_keys) ? spec.schema_property_keys : [],
      audit: audit
    };
  }

  function renderSpecDrawer(fid) {
    state.selectedSpecCol = fid || "";
    if (!fid) {
      $("spec_selected_title").textContent = "Select any column below to inspect depends_on, capability_tier, and required JSON Schema keys.";
      $("spec_capability_tier").textContent = "—";
      $("spec_depends_on").replaceChildren(makeSpan("tag", "None"));
      $("spec_required_keys").replaceChildren(makeSpan("tag", "None"));
      $("spec_detail_json").textContent = 'Click "Inspect Spec" on any L1–L7 column card to view its full contract and live output.';
      return;
    }
    const fields = (state.lastMasterpiece && state.lastMasterpiece.pipeline_result && state.lastMasterpiece.pipeline_result.fields) || {};
    const auditCols = (state.lastWiringAudit && state.lastWiringAudit.columns) || [];
    const auditMap = {};
    auditCols.forEach((c) => { if (c && c.field_id) auditMap[c.field_id] = c; });
    const meta = getMergedColumnMeta(fid, auditMap);

    $("spec_selected_title").textContent = fid + (meta.field_name ? " — " + meta.field_name : "");
    const tierEl = $("spec_capability_tier");
    if (meta.capability_tier) {
      tierEl.replaceChildren(makeSpan("pill ok", meta.capability_tier));
    } else {
      tierEl.textContent = "—";
    }

    const deps = meta.depends_on || [];
    const depsEl = $("spec_depends_on");
    if (deps.length) {
      const depsFrag = document.createDocumentFragment();
      deps.forEach((d) => {
        const btn = document.createElement("button");
        btn.type = "button";
        btn.className = "stage-pill";
        btn.setAttribute("data-jump-col", String(d));
        btn.setAttribute("aria-label", "Inspect dependency " + String(d));
        btn.textContent = String(d);
        btn.addEventListener("click", () => renderSpecDrawer(String(d)));
        depsFrag.appendChild(btn);
      });
      depsEl.replaceChildren(depsFrag);
    } else {
      depsEl.replaceChildren(makeSpan("tag", "Wave 0 / Root (no upstream depends_on)"));
    }

    const reqKeys = meta.required_schema_keys || [];
    const reqEl = $("spec_required_keys");
    if (reqKeys.length) {
      const reqFrag = document.createDocumentFragment();
      reqKeys.forEach((k) => reqFrag.appendChild(makeSpan("tag lvl", k)));
      reqEl.replaceChildren(reqFrag);
    } else {
      reqEl.replaceChildren(makeSpan("tag", "No required keys declared"));
    }

    const detailObj = {
      field_id: fid,
      field_name: meta.field_name,
      capability_tier: meta.capability_tier,
      depends_on: deps,
      required_schema_keys: reqKeys,
      schema_property_keys: meta.schema_property_keys,
      live_output: fields[fid] !== undefined ? fields[fid] : null
    };
    $("spec_detail_json").textContent = JSON.stringify(detailObj, null, 2);
  }

  function renderWaterfallTab() {
    const fields = (state.lastMasterpiece && state.lastMasterpiece.pipeline_result && state.lastMasterpiece.pipeline_result.fields) || {};
    const auditCols = (state.lastWiringAudit && state.lastWiringAudit.columns) || [];
    const auditMap = {};
    auditCols.forEach((c) => { if (c && c.field_id) auditMap[c.field_id] = c; });

    const allIds = Array.from(new Set(
      Object.keys(SPEC_BY_ID).concat(Object.keys(fields)).concat(Object.keys(auditMap))
    )).sort();
    const stageCounts = { L1: 0, L2: 0, L3: 0, L4: 0, L5: 0, L6: 0, L7: 0 };
    allIds.forEach((fid) => {
      const m = /^L([1-7])/.exec(fid);
      if (m) stageCounts["L" + m[1]] += 1;
    });

    const wfSummaryFrag = document.createDocumentFragment();
    Object.keys(stageCounts).forEach((lvl) => {
      wfSummaryFrag.appendChild(makeMetricCard("Stage " + lvl, String(stageCounts[lvl])));
    });
    $("waterfall_summary").replaceChildren(wfSummaryFrag);

    const q = ($("col_search").value || "").trim().toLowerCase();
    const filtered = allIds.filter((fid) => {
      if (state.activeStage !== "ALL" && !fid.startsWith(state.activeStage + "-")) return false;
      const meta = getMergedColumnMeta(fid, auditMap);
      if (state.activeTier !== "ALL" && meta.capability_tier !== state.activeTier) return false;
      if (!q) return true;
      const hay = [
        fid,
        meta.field_name,
        meta.capability_tier,
        (meta.depends_on || []).join(" "),
        (meta.required_schema_keys || []).join(" ")
      ].join(" ").toLowerCase();
      return hay.includes(q);
    });

    const wfColsEl = $("waterfall_columns");
    if (!filtered.length) {
      const empty = document.createElement("div");
      empty.className = "empty-state";
      empty.textContent = "No columns match the current stage/tier/search filter.";
      wfColsEl.replaceChildren(empty);
      return;
    }

    const wfColsFrag = document.createDocumentFragment();
    filtered.forEach((fid) => {
      const val = fields[fid];
      const meta = getMergedColumnMeta(fid, auditMap);
      const lvl = fid.split("-")[0] || "L?";
      const name = meta.field_name || "";
      const tier = meta.capability_tier || "";
      const depCount = (meta.depends_on || []).length;
      const reqCount = (meta.required_schema_keys || []).length;
      const bodyObj = val !== undefined ? val : meta;
      const bodyStr = typeof bodyObj === "string" ? bodyObj : JSON.stringify(bodyObj, null, 2);

      const details = document.createElement("details");
      details.className = "col-item";

      const summary = document.createElement("summary");
      summary.appendChild(makeSpan("tag lvl", lvl));
      summary.appendChild(makeSpan("tag", fid));
      summary.appendChild(makeSpan("", name || (val !== undefined ? "Generated Output" : "Column Spec")));
      summary.appendChild(makeSpan("tag", "deps: " + depCount));
      summary.appendChild(makeSpan("tag", "req: " + reqCount));
      if (tier) {
        summary.appendChild(makeSpan("tag", tier));
      }

      const inspectBtn = document.createElement("button");
      inspectBtn.type = "button";
      inspectBtn.className = "btn sm";
      inspectBtn.setAttribute("data-inspect-col", fid);
      inspectBtn.setAttribute("aria-label", "Inspect spec for " + fid);
      inspectBtn.style.marginLeft = "auto";
      inspectBtn.textContent = "Inspect Spec";
      inspectBtn.addEventListener("click", (ev) => {
        ev.preventDefault();
        ev.stopPropagation();
        renderSpecDrawer(fid);
      });
      summary.appendChild(inspectBtn);

      const pre = document.createElement("pre");
      pre.className = "code-box";
      pre.style.marginTop = "8px";
      pre.textContent = bodyStr;

      details.appendChild(summary);
      details.appendChild(pre);
      wfColsFrag.appendChild(details);
    });
    wfColsEl.replaceChildren(wfColsFrag);

    if (state.selectedSpecCol) {
      renderSpecDrawer(state.selectedSpecCol);
    }
  }

  document.querySelectorAll("#stage_filter_bar .stage-pill").forEach((pill) => {
    pill.addEventListener("click", () => {
      state.activeStage = pill.getAttribute("data-stage") || "ALL";
      document.querySelectorAll("#stage_filter_bar .stage-pill").forEach((p) => p.classList.toggle("active", p === pill));
      renderWaterfallTab();
    });
  });
  $("col_tier_filter").addEventListener("change", () => {
    state.activeTier = $("col_tier_filter").value || "ALL";
    renderWaterfallTab();
  });
  $("col_search").addEventListener("input", renderWaterfallTab);
  $("btn_close_spec_drawer").addEventListener("click", () => renderSpecDrawer(""));

  // Pre-Publish Gate & Scores
  function renderScoresAndGate() {
    const ms = (state.lastMasterpiece && state.lastMasterpiece.masterpiece_score) || null;
    if (ms) {
      const comp = ms.composite_score != null ? Number(ms.composite_score).toFixed(1) : "—";
      const tier = ms.tier || "—";
      const missing = Array.isArray(ms.missing_required_fields) ? ms.missing_required_fields.length : 0;
      const g = (state.lastGate && (state.lastGate.gate || state.lastGate)) || null;
      let gateVerdict = "Not run";
      if (g && (g.publish_verdict || g.publish_status || g.gate_band || g.status)) {
        const label = g.publish_verdict || g.publish_status || g.gate_band || g.status;
        gateVerdict = g.composite_gate_score != null ? String(label) + " (" + g.composite_gate_score + ")" : String(label);
      }
      const scoreMetricsFrag = document.createDocumentFragment();
      [
        { k: "Composite Score", v: comp },
        { k: "Masterpiece Tier", v: tier },
        { k: "Missing Required", v: String(missing) },
        { k: "Pre-Publish Gate", v: String(gateVerdict) }
      ].forEach((m) => scoreMetricsFrag.appendChild(makeMetricCard(m.k, m.v)));
      $("score_metrics").replaceChildren(scoreMetricsFrag);

      const subs = ms.sub_scores || {};
      const keys = Object.keys(subs);
      const barsEl = $("score_bars");
      if (keys.length) {
        const barsFrag = document.createDocumentFragment();
        keys.forEach((k) => {
          const num = Math.max(0, Math.min(100, Number(subs[k]) || 0));
          const row = document.createElement("div");
          row.className = "score-bar-row";
          row.appendChild(makeSpan("", k));
          const track = document.createElement("div");
          track.className = "bar-track";
          const fill = document.createElement("div");
          fill.className = "bar-fill";
          fill.style.width = num + "%";
          track.appendChild(fill);
          row.appendChild(track);
          const valSpan = makeSpan("", num.toFixed(1));
          valSpan.style.textAlign = "right";
          valSpan.style.fontFamily = "var(--mono)";
          row.appendChild(valSpan);
          barsFrag.appendChild(row);
        });
        barsEl.replaceChildren(barsFrag);
      } else {
        barsEl.textContent = "No sub-scores reported.";
      }
    }
    if (state.lastGate) {
      $("gate_json").textContent = JSON.stringify(state.lastGate, null, 2);
    }
  }

  // CMS Export tab
  function getActiveCmsPayload() {
    if (!state.lastCmsPack) return null;
    const pack = state.lastCmsPack.cms_import_pack || state.lastCmsPack;
    if (pack.payloads && pack.payloads[state.activeCmsTarget]) return pack.payloads[state.activeCmsTarget];
    if (pack[state.activeCmsTarget]) return pack[state.activeCmsTarget];
    return pack;
  }

  function renderCmsTab() {
    const payload = getActiveCmsPayload();
    if (!payload) return;
    $("cms_json").textContent = JSON.stringify(payload, null, 2);
    const badge = $("cms_release_pack_badge");
    if (badge) {
      setDotPill(badge, "pill ok", "Compiled • Draft-Safe • 7 Release Files Ready");
    }
  }

  document.querySelectorAll("#cms_target_tabs .stage-pill").forEach((pill) => {
    pill.addEventListener("click", () => {
      state.activeCmsTarget = pill.getAttribute("data-cms") || "wordpress_rest_v2";
      document.querySelectorAll("#cms_target_tabs .stage-pill").forEach((p) => p.classList.toggle("active", p === pill));
      renderCmsTab();
    });
  });

  $("btn_copy_cms").addEventListener("click", async () => {
    const text = $("cms_json").textContent || "";
    try {
      await navigator.clipboard.writeText(text);
      setStatus("Copied <strong>" + escHtml(state.activeCmsTarget) + "</strong> CMS payload to clipboard.");
    } catch (_) {
      setStatus("Clipboard copy unavailable in this browser context; select and copy from the JSON box.");
    }
  });

  // Downloads
  $("btn_dl_json").addEventListener("click", () => {
    if (!state.lastMasterpiece) return;
    const slug = slugify($("keyword").value);
    triggerDownload(slug + "-masterpiece.json", JSON.stringify(state.lastMasterpiece, null, 2), "application/json;charset=utf-8");
  });
  $("btn_dl_html").addEventListener("click", () => {
    const htmlStr = (state.lastMasterpiece && state.lastMasterpiece.deliverables && state.lastMasterpiece.deliverables.masterpiece_page_ssr_html) || "";
    if (!htmlStr) return;
    triggerDownload(slugify($("keyword").value) + ".html", htmlStr, "text/html;charset=utf-8");
  });
  $("btn_dl_md").addEventListener("click", () => {
    const mdStr = (state.lastMasterpiece && state.lastMasterpiece.deliverables && state.lastMasterpiece.deliverables.masterpiece_page_md) || "";
    if (!mdStr) return;
    triggerDownload(slugify($("keyword").value) + ".md", mdStr, "text/markdown;charset=utf-8");
  });

  function activateTab(target) {
    document.querySelectorAll(".tab-btn").forEach((b) => {
      const active = b.getAttribute("data-tab") === target;
      b.classList.toggle("active", active);
      b.setAttribute("aria-selected", active ? "true" : "false");
    });
    document.querySelectorAll(".tab-panel").forEach((p) => {
      p.classList.toggle("active", p.id === "panel_" + target);
    });
  }

  function triggerBase64Download(filename, b64Data, mimeType) {
    const bin = atob(b64Data);
    const bytes = new Uint8Array(bin.length);
    for (let i = 0; i < bin.length; i += 1) {
      bytes[i] = bin.charCodeAt(i);
    }
    const blob = new Blob([bytes], { type: mimeType });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = filename;
    document.body.appendChild(a);
    a.click();
    a.remove();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
  }

  function renderLocalProviders(data) {
    const chipsEl = $("provider_chips");
    if (!data || typeof data !== "object") {
      chipsEl.replaceChildren(makeSpan("pill warn", "Providers unavailable"));
      return;
    }
    const rawList = Array.isArray(data.providers)
      ? data.providers
      : (data.providers && typeof data.providers === "object"
          ? Object.keys(data.providers).map((name) => Object.assign({ name }, data.providers[name]))
          : (Array.isArray(data.configured_providers)
              ? data.configured_providers.map((name) => ({ name, configured: true }))
              : []));
    if (!rawList.length) {
      chipsEl.replaceChildren(makeSpan("pill warn", "Offline / Dry-Run Only (0 external LLM keys)"));
      return;
    }
    const frag = document.createDocumentFragment();
    rawList.forEach((p) => {
      const name = typeof p === "string" ? p : (p.name || p.provider || p.id || "provider");
      const configured = typeof p === "string" ? true : Boolean(p.configured !== false && p.available !== false && p.enabled !== false);
      const circuitOpen = Boolean(p && p.circuit_open);
      const cls = circuitOpen ? "err" : (configured ? "ok" : "");
      const suffix = circuitOpen ? " (cooldown)" : (configured ? " ready" : " unset");
      const modelSuffix = (p && typeof p.model_count === "number" && p.model_count > 0) ? (" (" + p.model_count + " models)") : "";
      const pill = document.createElement("span");
      setDotPill(pill, cls ? ("pill " + cls) : "pill", name + suffix + modelSuffix);
      frag.appendChild(pill);
    });
    chipsEl.replaceChildren(frag);
  }

  // API Actions
  async function runLocalProviders(silent) {
    try {
      const data = await apiFetch("/v2/local-providers", { method: "GET" });
      state.lastLocalProviders = data;
      renderLocalProviders(data);
      if (!silent) {
        setStatus("Local provider status refreshed via <strong>GET /v2/local-providers</strong>.");
      }
    } catch (err) {
      $("provider_chips").replaceChildren(makeSpan("pill warn", "Local providers endpoint unavailable"));
      if (!silent) {
        setStatus("Local providers check failed: <strong>" + escHtml(err.message) + "</strong>");
      }
    }
  }

  async function runSystemReadiness(silent) {
    if (!silent) setStatus("Checking <strong>GET /v2/system-readiness</strong>...");
    try {
      const data = await apiFetch("/v2/system-readiness", { method: "GET" });
      state.lastReadiness = data;
      const band = data.readiness_band || "UNKNOWN";
      const badgeCls = "pill " + (band === "PRODUCTION_READY" ? "ok" : "warn");
      setDotPill($("readiness_badge"), badgeCls, band + " (" + String(data.active_columns || 0) + " cols)");
      setDotPill($("provider_bar_readiness"), badgeCls, "Readiness: " + band + " • " + String(data.active_columns || 0) + " cols");
      const summaryFrag = document.createDocumentFragment();
      const verStrong = document.createElement("strong");
      verStrong.textContent = "v" + String(data.architecture_version || "4.8");
      const wiringStrong = document.createElement("strong");
      wiringStrong.textContent = data.wiring_audit_passed ? "PASS" : "CHECK";
      summaryFrag.appendChild(verStrong);
      summaryFrag.appendChild(document.createTextNode(
        " | " + String(data.active_columns || 0) + " active cols | " +
        String(data.endpoint_count || 0) + " endpoints | Wiring: "
      ));
      summaryFrag.appendChild(wiringStrong);
      $("readiness_summary").replaceChildren(summaryFrag);
      if (!silent) setStatus("System readiness loaded: <strong>" + escHtml(band) + "</strong>.");
    } catch (err) {
      setDotPill($("readiness_badge"), "pill err", "Offline");
      setDotPill($("provider_bar_readiness"), "pill err", "Readiness: Offline");
      if (!silent) setStatus("System readiness error: <strong>" + escHtml(err.message) + "</strong>");
    }
  }

  function renderLocalModels(data) {
    const sel = $("llm_model");
    if (!sel || !data || typeof data !== "object" || !Array.isArray(data.models)) {
      return;
    }
    const prevVal = sel.value || "auto";
    const frag = document.createDocumentFragment();
    const autoOpt = document.createElement("option");
    autoOpt.value = "auto";
    const readyCnt = Number(data.ready_models || 0);
    const totalCnt = Number(data.total_models || data.models.length);
    autoOpt.textContent = "Auto — Full FastAPI Frontier Set (" + readyCnt + "/" + totalCnt + " ready)";
    frag.appendChild(autoOpt);

    const byProvider = {};
    data.models.forEach((m) => {
      const grp = String(m.provider_label || m.provider || "Other");
      if (!byProvider[grp]) byProvider[grp] = [];
      byProvider[grp].push(m);
    });
    Object.keys(byProvider).forEach((grpName) => {
      const optgroup = document.createElement("optgroup");
      optgroup.label = grpName;
      byProvider[grpName].forEach((m) => {
        const opt = document.createElement("option");
        opt.value = String(m.id || "");
        const tag = m.available ? ("ready via " + String(m.route_via || m.provider)) : "unset";
        const outK = m.native_max_output ? (Math.round(Number(m.native_max_output) / 1000) + "k out") : "";
        opt.textContent = String(m.id || "") + " (" + tag + (outK ? ", " + outK : "") + ")";
        optgroup.appendChild(opt);
      });
      frag.appendChild(optgroup);
    });
    sel.replaceChildren(frag);
    if (Array.from(sel.options).some((o) => o.value === prevVal)) {
      sel.value = prevVal;
    }
  }

  async function runLocalModels(silent) {
    try {
      const data = await apiFetch("/v2/local-models", { method: "GET" });
      state.lastLocalModels = data;
      renderLocalModels(data);
    } catch (err) {
      if (!silent) {
        setStatus("Local FastAPI model catalog check failed: <strong>" + escHtml(err.message) + "</strong>");
      }
    }
  }

  async function refreshProviderStatusBar(silent) {
    await Promise.all([runLocalProviders(silent), runLocalModels(silent), runSystemReadiness(silent)]);
  }

  async function runWiringAudit() {
    setStatus("Running <strong>GET /v2/column-wiring-audit</strong>...");
    try {
      const data = await apiFetch("/v2/column-wiring-audit", { method: "GET" });
      state.lastWiringAudit = data;
      renderWaterfallTab();
      const count = Array.isArray(data.columns) ? data.columns.length : (data.active_columns || 0);
      setStatus("Column wiring audit complete: <strong>" + count + " columns</strong> inspected (passed=" + Boolean(data.audit_passed) + ").");
    } catch (err) {
      setStatus("Column wiring audit failed: <strong>" + escHtml(err.message) + "</strong>");
    }
  }

  async function runGenerateMasterpiece(ev) {
    if (ev) ev.preventDefault();
    const payload = collectBriefPayload();
    if (!payload.keyword) {
      setStatus("Please enter a <strong>Primary Keyword</strong> before generating.");
      return;
    }
    $("btn_generate").disabled = true;
    setStatus("Running <strong>POST /v2/generate-masterpiece</strong> (" + (payload.dry_run ? "dry_run" : "live") + ")...");
    try {
      const data = await apiFetch("/v2/generate-masterpiece", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload)
      });
      state.lastMasterpiece = data;
      if (!$("review_target_ref").value.trim()) {
        $("review_target_ref").value = slugify(payload.keyword);
      }
      renderPreview();
      renderWaterfallTab();
      renderSeoTab();
      renderScoresAndGate();
      const score = data.masterpiece_score && data.masterpiece_score.composite_score != null
        ? Number(data.masterpiece_score.composite_score).toFixed(1)
        : "n/a";
      setStatus("Masterpiece generated: status=<strong>" + escHtml(data.pipeline_status || data.status) + "</strong>, score=<strong>" + escHtml(score) + "</strong>.");
    } catch (err) {
      setStatus("Generation failed: <strong>" + escHtml(err.message) + "</strong>");
    } finally {
      $("btn_generate").disabled = false;
    }
  }

  async function runPrePublishGate() {
    const deliv = state.lastMasterpiece && state.lastMasterpiece.deliverables;
    if (!deliv || !deliv.masterpiece_page_ssr_html || !deliv.masterpiece_page_md) {
      setStatus("Generate an article first before running <strong>POST /v2/pre-publish-gate</strong>.");
      return;
    }
    $("btn_pre_publish_gate").disabled = true;
    setStatus("Running <strong>POST /v2/pre-publish-gate</strong>...");
    try {
      const gateBody = {
        html_text: deliv.masterpiece_page_ssr_html,
        markdown_text: deliv.masterpiece_page_md,
        primary_keyword: $("keyword").value.trim(),
        media_pack: deliv.media_and_voice_production_pack || null
      };
      if (state.lastApproval && state.lastApproval.approval_id) {
        gateBody.approval_id = state.lastApproval.approval_id;
        gateBody.target_ref = state.lastApproval.target_ref || $("review_target_ref").value.trim();
        if (state.lastApproval.content_sha256) {
          gateBody.content_sha256 = state.lastApproval.content_sha256;
        }
        if (state.lastApproval.human_review) {
          gateBody.human_review = state.lastApproval.human_review;
        }
      }
      const data = await apiFetch("/v2/pre-publish-gate", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(gateBody)
      });
      state.lastGate = data;
      renderScoresAndGate();
      setStatus("Pre-publish gate completed.");
    } catch (err) {
      setStatus("Pre-publish gate failed: <strong>" + escHtml(err.message) + "</strong>");
    } finally {
      $("btn_pre_publish_gate").disabled = false;
    }
  }

  async function runApproveHumanReview() {
    const approvedBy = ($("review_approved_by").value || "").trim();
    if (!approvedBy) {
      setStatus("Enter an <strong>Approved By</strong> reviewer name before approving.");
      activateTab("gate");
      $("review_approved_by").focus();
      return;
    }
    const deliv = (state.lastMasterpiece && state.lastMasterpiece.deliverables) || {};
    const targetRef = ($("review_target_ref").value || "").trim() || slugify($("keyword").value);
    const body = {
      approved_by: approvedBy,
      target_ref: targetRef,
      notes: ($("review_notes").value || "").trim(),
      checklist_verified: Boolean($("review_checklist_verified").checked)
    };
    if (deliv.masterpiece_page_ssr_html || deliv.masterpiece_page_md) {
      body.html_text = deliv.masterpiece_page_ssr_html || "";
      body.markdown_text = deliv.masterpiece_page_md || "";
    }
    $("btn_approve_human_review").disabled = true;
    setStatus("Recording approval via <strong>POST /v2/approve-human-review</strong>...");
    try {
      const data = await apiFetch("/v2/approve-human-review", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(body)
      });
      state.lastApproval = data;
      $("approval_receipt_json").textContent = JSON.stringify(data, null, 2);
      setStatus("Human review approved: id=<strong>" + escHtml(data.approval_id || "recorded") + "</strong>.");
    } catch (err) {
      setStatus("Human review approval failed: <strong>" + escHtml(err.message) + "</strong>");
    } finally {
      $("btn_approve_human_review").disabled = false;
    }
  }

  async function runFetchSiloBrief() {
    const keyword = $("keyword").value.trim();
    const siteBaseUrl = $("site_base_url").value.trim();
    if (!keyword || !siteBaseUrl) {
      setStatus("Enter both <strong>Primary Keyword</strong> and <strong>Site Base URL</strong> to query Search Silo (:8081).");
      return;
    }
    $("btn_fetch_silo_brief").disabled = true;
    $("silo_brief_status").textContent = "Search Silo (:8081): fetching brief...";
    setStatus("Querying Search Silo (:8081) via <strong>POST /v2/silo/brief</strong>...");
    try {
      const data = await apiFetch("/v2/silo/brief", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ own_domain: siteBaseUrl, keyword: keyword, top_n: 10 })
      });
      state.lastSiloBrief = data;
      const comps = data.competitor_count != null ? data.competitor_count : 0;
      const shaShort = String(data.research_brief_sha256 || "").slice(0, 12);
      $("silo_brief_status").textContent = "Search Silo (:8081): attached (" + comps + " competitors, sha=" + shaShort + ")";
      if ($("btn_silo_attach_brief")) $("btn_silo_attach_brief").disabled = false;
      setStatus("Search Silo brief attached: <strong>" + escHtml(data.own_domain || siteBaseUrl) + "</strong> (" + comps + " competitors).");
    } catch (err) {
      $("silo_brief_status").textContent = "Search Silo (:8081): error (" + err.message + ")";
      setStatus("Search Silo brief failed: <strong>" + escHtml(err.message) + "</strong>");
    } finally {
      $("btn_fetch_silo_brief").disabled = false;
    }
  }

  function renderSiloSummaryCards(items) {
    const grid = $("silo_summary_grid");
    if (!grid) return;
    if (!Array.isArray(items) || !items.length) {
      grid.replaceChildren();
      return;
    }
    const frag = document.createDocumentFragment();
    items.forEach((item) => {
      const card = document.createElement("div");
      card.className = "metric-card";
      const k = document.createElement("div");
      k.className = "k";
      k.textContent = String(item.label || "");
      const v = document.createElement("div");
      v.className = "v";
      v.style.fontSize = "14px";
      v.textContent = String(item.value == null ? "—" : item.value);
      card.appendChild(k);
      card.appendChild(v);
      frag.appendChild(card);
    });
    grid.replaceChildren(frag);
  }

  function getSiloInputs() {
    const ownDomain = (($("silo_domain_input") && $("silo_domain_input").value) || $("site_base_url").value || "").trim();
    const keyword = (($("silo_keyword_input") && $("silo_keyword_input").value) || $("keyword").value || "").trim();
    const country = (($("silo_country_input") && $("silo_country_input").value) || "gb").trim() || "gb";
    const rawTopN = Number(($("silo_top_n_input") && $("silo_top_n_input").value) || 10);
    const topN = Math.max(1, Math.min(50, Number.isFinite(rawTopN) ? Math.round(rawTopN) : 10));
    return { ownDomain, keyword, country, topN };
  }

  function attachSiloBriefToForm(data) {
    if (!data || typeof data !== "object") return;
    state.lastSiloBrief = data;
    const comps = data.competitor_count != null ? data.competitor_count : 0;
    const shaShort = String(data.research_brief_sha256 || "").slice(0, 12);
    if ($("silo_brief_status")) {
      $("silo_brief_status").textContent = "Search Silo (:8081): attached (" + comps + " competitors, sha=" + shaShort + ")";
    }
    if ($("btn_silo_attach_brief")) {
      $("btn_silo_attach_brief").disabled = false;
    }
    if (data.own_domain && !$("site_base_url").value.trim()) {
      $("site_base_url").value = /^https?:\\/\\//i.test(data.own_domain) ? data.own_domain : ("https://" + data.own_domain);
    }
    if (data.keyword && !$("keyword").value.trim()) {
      $("keyword").value = data.keyword;
    }
  }

  async function runSiloStatus(silent) {
    if (!silent) setStatus("Checking Search Silo (:8081) via <strong>GET /v2/silo/status</strong>...");
    try {
      const data = await apiFetch("/v2/silo/status", { method: "GET" });
      state.lastSiloStatus = data;
      const online = Boolean(data && (data.reachable || data.status === "ok"));
      const cls = online ? "pill ok" : "pill warn";
      const label = online ? "Silo (:8081): online" : "Silo (:8081): offline";
      if ($("silo_header_badge")) setDotPill($("silo_header_badge"), cls, label);
      if ($("silo_panel_status_badge")) setDotPill($("silo_panel_status_badge"), cls, label);
      if (!silent) {
        $("silo_result_json").textContent = JSON.stringify(data, null, 2);
        renderSiloSummaryCards([
          { label: "Status", value: online ? "online" : "offline" },
          { label: "Silo URL", value: data.silo_url || "http://127.0.0.1:8081" },
          { label: "Providers Status", value: data.providers_status != null ? String(data.providers_status) : "—" }
        ]);
        setStatus("Search Silo (:8081) status: <strong>" + (online ? "online" : "offline") + "</strong>.");
      }
    } catch (err) {
      if ($("silo_header_badge")) setDotPill($("silo_header_badge"), "pill warn", "Silo (:8081): offline");
      if ($("silo_panel_status_badge")) setDotPill($("silo_panel_status_badge"), "pill warn", "Silo (:8081): offline");
      if (!silent) {
        $("silo_result_json").textContent = JSON.stringify({ status: "offline", error: err.message }, null, 2);
        setStatus("Search Silo (:8081) status check failed: <strong>" + escHtml(err.message) + "</strong>");
      }
    }
  }

  async function runSiloTool(endpoint, buttonId, label, payload, summarizeFn) {
    const btn = $(buttonId);
    if (btn) btn.disabled = true;
    setStatus("Running <strong>POST " + escHtml(endpoint) + "</strong> (" + escHtml(label) + ")...");
    try {
      const data = await apiFetch(endpoint, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload)
      });
      state.lastSiloToolResult = data;
      $("silo_result_json").textContent = JSON.stringify(data, null, 2);
      if (typeof summarizeFn === "function") {
        renderSiloSummaryCards(summarizeFn(data));
      }
      setStatus("Search Silo <strong>" + escHtml(label) + "</strong> completed.");
      return data;
    } catch (err) {
      $("silo_result_json").textContent = JSON.stringify({ endpoint: endpoint, error: err.message }, null, 2);
      setStatus("Search Silo " + escHtml(label) + " failed: <strong>" + escHtml(err.message) + "</strong>");
      return null;
    } finally {
      if (btn) btn.disabled = false;
    }
  }

  async function runSiloTabBrief() {
    const { ownDomain, keyword, topN } = getSiloInputs();
    if (!ownDomain || !keyword) {
      setStatus("Enter both <strong>Target Domain</strong> and <strong>Keyword</strong> (or fill them in the Article Brief) for Research Brief.");
      return;
    }
    const data = await runSiloTool(
      "/v2/silo/brief",
      "btn_silo_brief",
      "Research Brief",
      { own_domain: ownDomain, keyword: keyword, top_n: topN },
      (d) => [
        { label: "Domain", value: d.own_domain || ownDomain },
        { label: "Keyword", value: d.keyword || keyword },
        { label: "Competitors", value: d.competitor_count != null ? d.competitor_count : 0 },
        { label: "SHA-256", value: String(d.research_brief_sha256 || "").slice(0, 12) || "—" }
      ]
    );
    if (data && data.research_brief_path) {
      attachSiloBriefToForm(data);
    }
  }

  async function runSiloSerp() {
    const { ownDomain, keyword, country } = getSiloInputs();
    if (!keyword) {
      setStatus("Enter a <strong>Keyword / Search Query</strong> (or fill Primary Keyword in the Article Brief) for Live SERP.");
      return;
    }
    await runSiloTool(
      "/v2/silo/serp",
      "btn_silo_serp",
      "Live SERP Snapshot",
      { q: keyword, keyword: keyword, country: country, own_domain: ownDomain },
      (d) => {
        const serp = d.serp && typeof d.serp === "object" ? d.serp : d;
        const results = Array.isArray(serp.results) ? serp.results : (Array.isArray(serp.organic) ? serp.organic : []);
        return [
          { label: "Query", value: d.query || keyword },
          { label: "Country", value: country },
          { label: "Results", value: results.length }
        ];
      }
    );
  }

  async function runSiloSiteAudit() {
    const { ownDomain, topN } = getSiloInputs();
    if (!ownDomain) {
      setStatus("Enter a <strong>Target Domain / Site URL</strong> (or fill Site Base URL in the Article Brief) for Site Audit.");
      return;
    }
    await runSiloTool(
      "/v2/silo/site-audit",
      "btn_silo_site_audit",
      "Site Audit",
      { site: ownDomain, own_domain: ownDomain, limit: topN },
      (d) => [
        { label: "Site", value: d.own_domain || d.site || ownDomain },
        { label: "Status", value: d.status || "ok" }
      ]
    );
  }

  async function runSiloGeo2027() {
    const { ownDomain, keyword, country, topN } = getSiloInputs();
    if (!ownDomain || !keyword) {
      setStatus("Enter both <strong>Target Domain</strong> and <strong>Keyword</strong> for GEO 2027 & AI Citations.");
      return;
    }
    await runSiloTool(
      "/v2/silo/geo2027",
      "btn_silo_geo2027",
      "GEO 2027 & AI Citations",
      { own_domain: ownDomain, keyword: keyword, country: country, top_n: topN },
      (d) => [
        { label: "Domain", value: d.own_domain || ownDomain },
        { label: "Keyword", value: d.keyword || keyword },
        { label: "Status", value: d.status || "ok" }
      ]
    );
  }

  async function runSiloContentPack() {
    const { ownDomain } = getSiloInputs();
    if (!ownDomain) {
      setStatus("Enter a <strong>Target Domain / Site URL</strong> for Site Content Pack.");
      return;
    }
    await runSiloTool(
      "/v2/silo/content-pack",
      "btn_silo_content_pack",
      "Site Content Pack",
      { own_domain: ownDomain },
      (d) => [
        { label: "Domain", value: d.own_domain || ownDomain },
        { label: "Status", value: d.status || "ok" }
      ]
    );
  }

  async function refreshPreloadedPacks(silent) {
    const batchSel = $("preloaded_batch_select");
    const briefSel = $("silo_preloaded_brief_select");
    try {
      const data = await apiFetch("/v2/silo/preloaded-packs", { method: "GET" });
      const batches = Array.isArray(data && data.batches) ? data.batches : [];
      const briefs = Array.isArray(data && data.briefs) ? data.briefs : [];
      if (batchSel) {
        const opts = [];
        if (!batches.length) {
          const emptyOpt = document.createElement("option");
          emptyOpt.value = "";
          emptyOpt.textContent = "No preloaded CSV batches found";
          opts.push(emptyOpt);
        } else {
          batches.forEach((b) => {
            const opt = document.createElement("option");
            opt.value = String(b.filename || "");
            opt.textContent = String(b.filename || "") + " (" + String(b.row_count != null ? b.row_count : 0) + " rows)";
            opts.push(opt);
          });
        }
        batchSel.replaceChildren.apply(batchSel, opts);
      }
      if (briefSel) {
        const bOpts = [];
        if (!briefs.length) {
          const emptyB = document.createElement("option");
          emptyB.value = "";
          emptyB.textContent = "No preloaded research briefs found";
          bOpts.push(emptyB);
        } else {
          briefs.forEach((br) => {
            const opt = document.createElement("option");
            opt.value = String(br.filename || "");
            opt.textContent = String(br.label || br.filename || "");
            bOpts.push(opt);
          });
        }
        briefSel.replaceChildren.apply(briefSel, bOpts);
      }
      if (!silent) {
        setStatus("Preloaded packs refreshed: <strong>" + escHtml(batches.length) + " batches</strong>, <strong>" + escHtml(briefs.length) + " briefs</strong>.");
      }
    } catch (err) {
      if (!silent) {
        setStatus("Failed to load preloaded packs: <strong>" + escHtml(err.message) + "</strong>");
      }
    }
  }

  async function loadSelectedPreloadedBatch() {
    const batchSel = $("preloaded_batch_select");
    const fname = batchSel ? String(batchSel.value || "").trim() : "";
    if (!fname) {
      setStatus("Select a preloaded CSV batch first.");
      return;
    }
    try {
      const data = await apiFetch("/v2/silo/preloaded-packs?batch=" + encodeURIComponent(fname), { method: "GET" });
      if ($("batch_csv_text")) $("batch_csv_text").value = String(data.csv_text || "");
      if ($("batch_file_status")) {
        $("batch_file_status").textContent = "Loaded preloaded batch: " + fname + " (" + String(data.row_count || 0) + " rows)";
      }
      setStatus("Loaded preloaded batch <strong>" + escHtml(fname) + "</strong> (" + escHtml(data.row_count || 0) + " rows).");
    } catch (err) {
      setStatus("Failed to load preloaded batch: <strong>" + escHtml(err.message) + "</strong>");
    }
  }

  async function loadSelectedPreloadedBrief() {
    const briefSel = $("silo_preloaded_brief_select");
    const fname = briefSel ? String(briefSel.value || "").trim() : "";
    if (!fname) {
      setStatus("Select a preloaded research brief first.");
      return;
    }
    try {
      const data = await apiFetch("/v2/silo/preloaded-packs?brief=" + encodeURIComponent(fname), { method: "GET" });
      state.lastSiloBrief = data;
      attachSiloBriefToForm(data);
      if ($("silo_domain_input") && data.own_domain) $("silo_domain_input").value = String(data.own_domain);
      if ($("silo_keyword_input") && data.keyword) $("silo_keyword_input").value = String(data.keyword);
      if ($("silo_result_json")) $("silo_result_json").textContent = JSON.stringify(data.brief || data, null, 2);
      renderSiloSummaryCards([
        { label: "Keyword", value: data.keyword || "—" },
        { label: "Domain", value: data.own_domain || "—" },
        { label: "Competitors", value: data.competitor_count != null ? String(data.competitor_count) : "0" }
      ]);
      setStatus("Loaded preloaded brief for <strong>" + escHtml(data.keyword || fname) + "</strong>.");
    } catch (err) {
      setStatus("Failed to load preloaded brief: <strong>" + escHtml(err.message) + "</strong>");
    }
  }

  function extractHandoffHost(rawValue) {
    const raw = String(rawValue == null ? "" : rawValue).trim();
    if (!raw) return "";
    const candidate = /^https?:\\/\\//i.test(raw) ? raw : ("https://" + raw);
    try {
      const parsed = new URL(candidate);
      return String(parsed.hostname || "").trim();
    } catch (_err) {
      return raw.replace(/^https?:\\/\\//i, "").split("/")[0].split("?")[0].split("#")[0].trim();
    }
  }

  function syncHandoffDomainFromSiteUrl() {
    const domainInput = $("handoff_domain_input");
    const siteInput = $("site_base_url");
    if (!domainInput || !siteInput) return "";
    const current = domainInput.value.trim();
    if (current) return current;
    const host = extractHandoffHost(siteInput.value);
    if (host) domainInput.value = host;
    return host;
  }

  function resolveHandoffDomain() {
    const domainInput = $("handoff_domain_input");
    const raw = domainInput ? domainInput.value.trim() : "";
    if (raw) return extractHandoffHost(raw) || raw;
    return syncHandoffDomainFromSiteUrl();
  }

  function isHandoffPageValid(page) {
    if (!page || typeof page !== "object") return false;
    if (typeof page.valid === "boolean") return page.valid;
    if (typeof page.has_problems === "boolean") return !page.has_problems;
    if (Array.isArray(page.handoff_problems)) return page.handoff_problems.length === 0;
    return true;
  }

  function renderHandoffSummaryBadges(data, pages) {
    const counts = (data && data.counts && typeof data.counts === "object") ? data.counts : {};
    const list = Array.isArray(pages) ? pages : [];
    const totalPages = data && data.total_pages != null
      ? Number(data.total_pages)
      : (counts.total_pages != null ? Number(counts.total_pages) : (counts.pages != null ? Number(counts.pages) : list.length));
    const countByPriority = (prio) => list.filter((p) => String((p && p.priority) || "").trim().toLowerCase() === prio).length;
    const highCount = counts.high != null ? Number(counts.high) : countByPriority("high");
    const mediumCount = counts.medium != null ? Number(counts.medium) : countByPriority("medium");
    const lowCount = counts.low != null ? Number(counts.low) : countByPriority("low");
    const validPages = data && data.valid_pages != null
      ? Number(data.valid_pages)
      : (counts.valid_pages != null ? Number(counts.valid_pages) : list.filter(isHandoffPageValid).length);

    let problemsCount = 0;
    if (data && data.handoff_problems_count != null) {
      problemsCount = Number(data.handoff_problems_count);
    } else if (counts.handoff_problems_count != null) {
      problemsCount = Number(counts.handoff_problems_count);
    } else if (Array.isArray(data && data.handoff_problems)) {
      problemsCount = data.handoff_problems.length;
    } else if (data && data.handoff_problems && typeof data.handoff_problems === "object") {
      problemsCount = Object.keys(data.handoff_problems).length;
    }

    const setBadge = (id, label, cls) => {
      const el = $(id);
      if (!el) return;
      if (cls) el.className = cls;
      el.textContent = label;
    };
    setBadge("handoff_badge_total_pages", "total_pages: " + String(Number.isFinite(totalPages) ? totalPages : 0), "pill");
    setBadge("handoff_badge_high", "high: " + String(Number.isFinite(highCount) ? highCount : 0), highCount > 0 ? "pill warn" : "pill");
    setBadge("handoff_badge_medium", "medium: " + String(Number.isFinite(mediumCount) ? mediumCount : 0), "pill");
    setBadge("handoff_badge_low", "low: " + String(Number.isFinite(lowCount) ? lowCount : 0), "pill");
    setBadge("handoff_badge_valid_pages", "valid_pages: " + String(Number.isFinite(validPages) ? validPages : 0), validPages > 0 ? "pill ok" : "pill");
    setBadge("handoff_badge_problems_count", "handoff_problems_count: " + String(Number.isFinite(problemsCount) ? problemsCount : 0), problemsCount > 0 ? "pill warn" : "pill ok");
  }

  function renderHandoffEvidenceNotice(pageId, userInput) {
    const noticeEl = $("handoff_evidence_notice");
    if (!noticeEl) return;
    const fpe = (userInput && Array.isArray(userInput.first_party_evidence)) ? userInput.first_party_evidence : [];
    noticeEl.style.display = "block";
    if (fpe.length === 0) {
      noticeEl.style.borderColor = "rgba(245, 158, 11, 0.55)";
      noticeEl.style.background = "var(--warn-soft)";
      const titleEl = document.createElement("strong");
      titleEl.textContent = "0 owner statements — proof left blank";
      const detailEl = document.createTextNode(
        " (Page '" + String(pageId || "") + "' returned first_party_evidence: []; left empty without inventing proof.)"
      );
      noticeEl.replaceChildren(titleEl, detailEl);
    } else {
      noticeEl.style.borderColor = "rgba(34, 197, 94, 0.45)";
      noticeEl.style.background = "var(--ok-soft)";
      const titleEl = document.createElement("strong");
      titleEl.textContent = String(fpe.length) + " owner statement(s) present";
      const detailEl = document.createTextNode(" (first_party_evidence preserved verbatim from Search Silo.)");
      noticeEl.replaceChildren(titleEl, detailEl);
    }
  }

  function formatSerpEngines(rawEngines) {
    if (Array.isArray(rawEngines)) return rawEngines.map((e) => String(e)).filter(Boolean).join(", ") || "—";
    if (rawEngines && typeof rawEngines === "object") {
      const keys = Object.keys(rawEngines).filter(Boolean);
      return keys.length ? keys.join(", ") : "—";
    }
    if (rawEngines != null && String(rawEngines).trim()) return String(rawEngines).trim();
    return "—";
  }

  function renderHandoffMapTable(domain, data) {
    const tbody = $("handoff_map_tbody");
    if (!tbody) return;
    const pages = (data && Array.isArray(data.pages)) ? data.pages : [];
    renderHandoffSummaryBadges(data, pages);

    if (!pages.length) {
      const tr = document.createElement("tr");
      const td = document.createElement("td");
      td.colSpan = 7;
      td.style.color = "var(--text-muted)";
      td.textContent = "No handoff pages matched for '" + String(domain || "") + "'.";
      tr.appendChild(td);
      tbody.replaceChildren(tr);
      return;
    }

    const rows = pages.map((page) => {
      const p = (page && typeof page === "object") ? page : {};
      const pageId = String(p.page_id || p.id || "").trim();
      const priority = String(p.priority || "—").trim();
      const keyword = String(p.keyword || p.primary_keyword || p.label || p.topic || "—");
      const serpEngines = formatSerpEngines(p.serp_engines);
      const compCount = p.competitor_count != null ? String(p.competitor_count) : "—";
      const valid = isHandoffPageValid(p);

      const tr = document.createElement("tr");

      const tdId = document.createElement("td");
      const codeId = document.createElement("code");
      codeId.textContent = pageId || "—";
      tdId.appendChild(codeId);

      const tdPrio = document.createElement("td");
      const prioSpan = document.createElement("span");
      prioSpan.className = priority.toLowerCase() === "high" ? "pill warn" : "pill";
      prioSpan.textContent = priority;
      tdPrio.appendChild(prioSpan);

      const tdKw = document.createElement("td");
      tdKw.textContent = keyword;

      const tdEngines = document.createElement("td");
      tdEngines.textContent = serpEngines;

      const tdComps = document.createElement("td");
      tdComps.textContent = compCount;

      const tdValid = document.createElement("td");
      const validSpan = document.createElement("span");
      validSpan.className = valid ? "pill ok" : "pill warn";
      validSpan.textContent = valid ? "valid" : "invalid";
      tdValid.appendChild(validSpan);

      const tdAction = document.createElement("td");
      const loadBtn = document.createElement("button");
      loadBtn.type = "button";
      loadBtn.className = "btn sm primary";
      loadBtn.textContent = "Load into Brief";
      loadBtn.setAttribute("aria-label", "Load " + (pageId || "page") + " into Brief");
      loadBtn.disabled = !pageId;
      loadBtn.addEventListener("click", () => runLoadHandoffPage(domain, pageId, loadBtn));
      tdAction.appendChild(loadBtn);

      tr.append(tdId, tdPrio, tdKw, tdEngines, tdComps, tdValid, tdAction);
      return tr;
    });
    tbody.replaceChildren.apply(tbody, rows);
  }

  async function runLoadHandoffMap() {
    const btn = $("btn_load_handoff_map");
    const badge = $("handoff_status_badge");
    const domain = resolveHandoffDomain();
    if (!domain) {
      if (badge) {
        badge.className = "pill warn";
        badge.textContent = "Handoff Map: missing domain";
      }
      setStatus("Enter a <strong>Domain</strong> (or fill <strong>Site Base URL</strong>) before loading the Handoff Map.");
      return;
    }

    const priorityEl = $("handoff_priority_filter");
    const priority = priorityEl ? String(priorityEl.value || "all").trim().toLowerCase() : "all";
    let path = "/v2/handoff/map?domain=" + encodeURIComponent(domain);
    if (priority === "high" || priority === "medium" || priority === "low") {
      path += "&priority=" + encodeURIComponent(priority);
    }

    if (btn) btn.disabled = true;
    if (badge) {
      badge.className = "pill";
      badge.textContent = "Handoff Map: loading...";
    }
    setStatus("Loading Search Silo handoff map via <strong>GET " + escHtml(path) + "</strong>...");
    try {
      const data = await apiFetch(path, { method: "GET" });
      state.lastHandoffMap = data;
      renderHandoffMapTable(domain, data);
      const shownCount = Array.isArray(data && data.pages) ? data.pages.length : 0;
      if (badge) {
        badge.className = "pill ok";
        badge.textContent = "Handoff Map: " + String(shownCount) + " page(s)";
      }
      setStatus("Loaded Search Silo handoff map for <strong>" + escHtml(domain) + "</strong> (" + escHtml(shownCount) + " page(s)).");
    } catch (err) {
      const errMsg = err && err.message ? err.message : String(err);
      if (badge) {
        badge.className = "pill err";
        badge.textContent = "Handoff Map: error";
      }
      const tbody = $("handoff_map_tbody");
      if (tbody) {
        const tr = document.createElement("tr");
        const td = document.createElement("td");
        td.colSpan = 7;
        td.style.color = "var(--err)";
        td.textContent = "Failed to load handoff map: " + errMsg;
        tr.appendChild(td);
        tbody.replaceChildren(tr);
      }
      setStatus("Handoff Map load failed: <strong>" + escHtml(errMsg) + "</strong>");
    } finally {
      if (btn) btn.disabled = false;
    }
  }

  async function runLoadHandoffPage(domain, pageId, rowBtn) {
    const cleanDomain = String(domain || resolveHandoffDomain() || "").trim();
    const cleanPageId = String(pageId || "").trim();
    if (!cleanDomain || !cleanPageId) {
      setStatus("Both <strong>domain</strong> and <strong>page_id</strong> are required to load a handoff page.");
      return;
    }
    const path = "/v2/handoff/page?domain=" + encodeURIComponent(cleanDomain) + "&page_id=" + encodeURIComponent(cleanPageId);
    if (rowBtn) rowBtn.disabled = true;
    setStatus("Loading handoff page via <strong>GET " + escHtml(path) + "</strong>...");
    try {
      const data = await apiFetch(path, { method: "GET" });
      state.lastHandoffPage = data;
      const userInput = (data && data.user_input && typeof data.user_input === "object") ? data.user_input : {};
      const researchBrief = (data && data.research_brief && typeof data.research_brief === "object") ? data.research_brief : {};

      if ($("keyword") && researchBrief.keyword != null && String(researchBrief.keyword).trim()) {
        $("keyword").value = String(researchBrief.keyword).trim();
      }
      if ($("location") && researchBrief.country != null && String(researchBrief.country).trim()) {
        $("location").value = String(researchBrief.country).trim();
      }
      if ($("site_base_url") && userInput.site_url != null && String(userInput.site_url).trim()) {
        $("site_base_url").value = String(userInput.site_url).trim();
      }
      if ($("page_topics_and_outcome") && userInput.raw_brief != null) {
        $("page_topics_and_outcome").value = String(userInput.raw_brief);
      }

      renderHandoffEvidenceNotice(cleanPageId, userInput);
      const badge = $("handoff_status_badge");
      if (badge) {
        badge.className = "pill ok";
        badge.textContent = "Loaded page: " + cleanPageId;
      }
      setStatus("Loaded handoff page <strong>" + escHtml(cleanPageId) + "</strong> into the Article Brief form.");
    } catch (err) {
      const errMsg = err && err.message ? err.message : String(err);
      setStatus("Failed to load handoff page <strong>" + escHtml(cleanPageId) + "</strong>: <strong>" + escHtml(errMsg) + "</strong>");
    } finally {
      if (rowBtn) rowBtn.disabled = false;
    }
  }

  async function runDownloadHandoffZip() {
    const btn = $("btn_download_handoff_zip");
    const badge = $("handoff_status_badge");
    const domain = resolveHandoffDomain();
    if (!domain) {
      if (badge) {
        badge.className = "pill warn";
        badge.textContent = "Handoff ZIP: missing domain";
      }
      setStatus("Enter a <strong>Domain</strong> (or fill <strong>Site Base URL</strong>) before downloading the Handoff ZIP.");
      return;
    }

    const safeDom = domain.replace(/[^a-zA-Z0-9._-]+/g, "-").replace(/^-+|-+$/g, "") || "site";
    const path = "/v2/handoff/bundle.zip?domain=" + encodeURIComponent(domain);
    const filename = "handoff-" + safeDom + ".zip";
    let objectUrl = "";

    if (btn) btn.disabled = true;
    if (badge) {
      badge.className = "pill";
      badge.textContent = "Handoff ZIP: downloading...";
    }
    setStatus("Downloading Search Silo handoff archive via <strong>GET " + escHtml(path) + "</strong>...");
    try {
      const res = await fetch(apiUrl(path), { method: "GET" });
      if (!res.ok) {
        const text = await res.text();
        let errData = {};
        try { errData = text ? JSON.parse(text) : {}; } catch (_) { errData = {}; }
        const errMsg = errData.error || errData.message || ("HTTP " + res.status);
        throw new Error(errMsg);
      }
      const totalHeader = res.headers && typeof res.headers.get === "function"
        ? res.headers.get("X-Handoff-Total-Pages")
        : null;
      const blob = await res.blob();
      objectUrl = URL.createObjectURL(blob);
      const a = document.createElement("a");
      a.href = objectUrl;
      a.download = filename;
      document.body.appendChild(a);
      a.click();
      a.remove();

      const totalPages = totalHeader != null && String(totalHeader).trim() !== ""
        ? String(totalHeader).trim()
        : null;
      if (badge) {
        badge.className = "pill ok";
        badge.textContent = totalPages !== null
          ? ("Handoff ZIP: downloaded (" + totalPages + " pages)")
          : "Handoff ZIP: downloaded";
      }
      setStatus(
        "Downloaded <strong>" + escHtml(filename) + "</strong>" +
        (totalPages !== null ? (" (" + escHtml(totalPages) + " page(s))") : "") + "."
      );
    } catch (err) {
      const errMsg = err && err.message ? err.message : String(err);
      if (badge) {
        badge.className = "pill err";
        badge.textContent = "Handoff ZIP: error (" + errMsg.slice(0, 80) + ")";
      }
      setStatus("Handoff ZIP download failed: <strong>" + escHtml(errMsg) + "</strong>");
    } finally {
      if (objectUrl) {
        URL.revokeObjectURL(objectUrl);
      }
      if (btn) btn.disabled = false;
    }
  }

  async function runCompileCmsPack() {
    const pr = state.lastMasterpiece && state.lastMasterpiece.pipeline_result;
    if (!pr) {
      setStatus("Generate an article first before running <strong>POST /v2/compile-cms-pack</strong>.");
      return;
    }
    $("btn_compile_cms").disabled = true;
    setStatus("Compiling CMS pack via <strong>POST /v2/compile-cms-pack</strong>...");
    try {
      const data = await apiFetch("/v2/compile-cms-pack", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          row_context: pr,
          site_base_url: $("site_base_url").value.trim() || undefined,
          targets: ["wordpress_rest_v2", "webflow_cms_v2", "shopify_os2", "nextjs_app_router"]
        })
      });
      state.lastCmsPack = data;
      renderCmsTab();
      setStatus("CMS export pack compiled for WordPress, Webflow, Shopify, and Next.js.");
    } catch (err) {
      setStatus("CMS pack compilation failed: <strong>" + escHtml(err.message) + "</strong>");
    } finally {
      $("btn_compile_cms").disabled = false;
    }
  }

  async function runPushCmsDraft() {
    const activePayload = getActiveCmsPayload();
    if (!activePayload) {
      setStatus("Compile a CMS pack first before running <strong>POST /v2/push-cms-draft</strong>.");
      return;
    }
    const target = state.activeCmsTarget || "wordpress_rest_v2";
    const endpointInput = ($("cms_push_endpoint").value || "").trim();
    const tokenInput = ($("cms_push_token").value || "").trim();
    const extraId = ($("cms_push_extra_id").value || "").trim();
    const dryRun = Boolean($("cms_push_dry_run").checked);
    const reqBody = {
      target: target,
      payload: activePayload,
      dry_run: dryRun,
      slug: (state.lastCmsPack && state.lastCmsPack.cms_import_pack && state.lastCmsPack.cms_import_pack.slug) || slugify($("keyword").value)
    };
    if (target === "nextjs_app_router") {
      if (endpointInput) reqBody.output_dir = endpointInput;
    } else {
      reqBody.endpoint_url = endpointInput || ($("site_base_url").value || "").trim();
      if (tokenInput) reqBody.auth_token = tokenInput;
      if (target === "wordpress_rest_v2" && extraId) reqBody.auth_username = extraId;
      if (target === "webflow_cms_v2" && extraId) reqBody.collection_id = extraId;
      if (target === "shopify_os2" && extraId) reqBody.blog_id = extraId;
    }
    $("btn_push_cms_draft").disabled = true;
    setStatus("Running <strong>POST /v2/push-cms-draft</strong> (" + escHtml(target) + ", dry_run=" + String(dryRun) + ")...");
    try {
      const data = await apiFetch("/v2/push-cms-draft", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(reqBody)
      });
      $("cms_push_result_json").textContent = JSON.stringify(data, null, 2);
      setStatus("CMS draft push (" + escHtml(data.mode || "ok") + ") succeeded for <strong>" + escHtml(target) + "</strong> (draft_locked=true).");
    } catch (err) {
      $("cms_push_result_json").textContent = JSON.stringify({ status: "error", error: err.message }, null, 2);
      setStatus("CMS draft push failed: <strong>" + escHtml(err.message) + "</strong>");
    } finally {
      $("btn_push_cms_draft").disabled = false;
    }
  }
  if ($("btn_push_cms_draft")) {
    $("btn_push_cms_draft").addEventListener("click", runPushCmsDraft);
  }

  // CSV / Excel Batch Upload & Runner
  $("batch_file_input").addEventListener("change", (ev) => {
    const file = ev.target.files && ev.target.files[0];
    state.batchXlsxBase64 = "";
    state.batchFilename = file ? file.name : "";
    if (!file) {
      $("batch_file_status").textContent = "No file selected (or paste CSV below).";
      return;
    }
    const lower = file.name.toLowerCase();
    const reader = new FileReader();
    if (lower.endsWith(".xlsx")) {
      reader.onload = () => {
        const result = String(reader.result || "");
        const commaIdx = result.indexOf(",");
        state.batchXlsxBase64 = commaIdx >= 0 ? result.slice(commaIdx + 1) : result;
        $("batch_file_status").textContent = "Loaded XLSX workbook: " + file.name + " (" + file.size + " bytes)";
      };
      reader.readAsDataURL(file);
    } else {
      reader.onload = () => {
        $("batch_csv_text").value = String(reader.result || "");
        $("batch_file_status").textContent = "Loaded CSV file: " + file.name + " (" + file.size + " bytes)";
      };
      reader.readAsText(file, "utf-8");
    }
  });

  $("btn_load_sample_csv").addEventListener("click", () => {
    state.batchXlsxBase64 = "";
    state.batchFilename = "sample_batch.csv";
    $("batch_csv_text").value = [
      "content_type_profile,keyword,location,site_base_url,overall_site_description,page_topics_and_outcome",
      "informational_blog,distributed consensus algorithms,Global,https://www.editorial-platform.org,Independent systems engineering publication,Compare Raft and Paxos trade-offs for engineering leaders",
      "technical_deep_dive,zero-trust network architecture,Global,https://www.editorial-platform.org,Independent systems engineering publication,Detail identity-aware micro-segmentation and rollout milestones"
    ].join("\\n");
    $("batch_file_status").textContent = "Loaded subject-independent 2-row sample CSV.";
  });

  async function runExcelBatch() {
    const csvText = ($("batch_csv_text").value || "").trim();
    const xlsxB64 = (state.batchXlsxBase64 || "").trim();
    if (!csvText && !xlsxB64) {
      setStatus("Upload a .csv/.xlsx file or paste CSV rows before running <strong>POST /v2/run-excel-batch</strong>.");
      return;
    }
    $("btn_run_batch").disabled = true;
    setStatus("Running <strong>POST /v2/run-excel-batch</strong>...");
    try {
      const reqBody = {
        dry_run: Boolean($("batch_dry_run").checked),
        defer_media: Boolean($("batch_defer_media").checked),
        max_rows: Math.max(1, parseInt($("batch_max_rows").value || "25", 10) || 25),
        compile_deliverables_per_row: true
      };
      if (xlsxB64) {
        reqBody.xlsx_base64 = xlsxB64;
      } else {
        reqBody.csv_text = csvText;
      }
      const data = await apiFetch("/v2/run-excel-batch", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(reqBody)
      });
      state.lastBatchResult = data;
      const colCount = data.column_count || 63;
      const batchMetricsFrag = document.createDocumentFragment();
      [
        { k: "Rows Processed", v: String(data.row_count || 0) },
        { k: "Passed Rows", v: String(data.passed_row_count || 0) },
        { k: "Failed Rows", v: String(data.failed_row_count || 0) },
        { k: "Export Columns", v: String(colCount) }
      ].forEach((m) => batchMetricsFrag.appendChild(makeMetricCard(m.k, m.v)));
      $("batch_metrics").replaceChildren(batchMetricsFrag);

      $("btn_dl_batch_csv").disabled = !data.exported_csv;
      $("btn_dl_batch_xlsx").disabled = !data.exported_xlsx_base64;
      $("btn_dl_batch_json").disabled = false;

      const summaryCopy = Object.assign({}, data);
      if (summaryCopy.exported_xlsx_base64) {
        summaryCopy.exported_xlsx_base64 = "[" + summaryCopy.exported_xlsx_base64.length + " base64 chars — click Download 63-Col XLSX]";
      }
      if (summaryCopy.exported_csv && summaryCopy.exported_csv.length > 2400) {
        summaryCopy.exported_csv = summaryCopy.exported_csv.slice(0, 2400) + "\\n... [truncated preview — click Download 63-Col CSV]";
      }
      $("batch_result_json").textContent = JSON.stringify(summaryCopy, null, 2);
      setStatus("Batch completed: <strong>" + escHtml(data.row_count || 0) + " rows</strong> exported across <strong>" + escHtml(colCount) + " columns</strong>.");
    } catch (err) {
      setStatus("CSV / Excel batch failed: <strong>" + escHtml(err.message) + "</strong>");
    } finally {
      $("btn_run_batch").disabled = false;
    }
  }

  $("btn_dl_batch_csv").addEventListener("click", () => {
    const csvOut = state.lastBatchResult && state.lastBatchResult.exported_csv;
    if (!csvOut) return;
    const cols = (state.lastBatchResult && state.lastBatchResult.column_count) || 63;
    triggerDownload("waterfall_batch_" + cols + "col.csv", csvOut, "text/csv;charset=utf-8");
  });

  $("btn_dl_batch_xlsx").addEventListener("click", () => {
    const b64 = state.lastBatchResult && state.lastBatchResult.exported_xlsx_base64;
    if (!b64) return;
    const cols = (state.lastBatchResult && state.lastBatchResult.column_count) || 63;
    triggerBase64Download(
      "waterfall_batch_" + cols + "col.xlsx",
      b64,
      "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    );
  });

  $("btn_dl_batch_json").addEventListener("click", () => {
    if (!state.lastBatchResult) return;
    triggerDownload("waterfall_batch_summary.json", JSON.stringify(state.lastBatchResult, null, 2), "application/json;charset=utf-8");
  });

  // Saved Local Articles Library & Published Artifacts Browser (GET /v2/published-artifacts + /v2/published-artifacts/file)
  function buildArtifactFileUrl(name, bucket, download) {
    let url = "/v2/published-artifacts/file?name=" + encodeURIComponent(String(name || ""));
    if (bucket && bucket !== "local-output") {
      url += "&bucket=" + encodeURIComponent(String(bucket));
    }
    if (download) {
      url += "&download=1";
    }
    return apiUrl(url);
  }

  function createArtifactActionLinks(name, bucket) {
    const wrap = document.createElement("span");
    wrap.className = "artifact-actions";

    const previewLink = document.createElement("a");
    previewLink.className = "artifact-link";
    previewLink.href = buildArtifactFileUrl(name, bucket, false);
    previewLink.target = "_blank";
    previewLink.rel = "noopener noreferrer";
    previewLink.textContent = "Preview";

    const downloadLink = document.createElement("a");
    downloadLink.className = "artifact-link";
    downloadLink.href = buildArtifactFileUrl(name, bucket, true);
    downloadLink.setAttribute("download", "");
    downloadLink.rel = "noopener noreferrer";
    downloadLink.textContent = "Download";

    wrap.appendChild(previewLink);
    wrap.appendChild(downloadLink);
    return wrap;
  }

  function renderPublishedArtifactsTable(data) {
    const tbody = $("published_artifacts_body");
    if (!tbody) return;
    tbody.textContent = "";

    let artifacts = Array.isArray(data && data.artifacts) ? data.artifacts : [];
    if (!artifacts.length && Array.isArray(data && data.bundles)) {
      const derived = [];
      data.bundles.forEach((b) => {
        const prefix = String((b && b.bundle_prefix) || "");
        const files = Array.isArray(b && b.files) ? b.files : [];
        files.forEach((fname) => {
          const fullName = prefix && prefix !== "(root)" ? (prefix + "/" + fname) : String(fname);
          derived.push({ name: fullName, bucket: (data && data.bucket) || "", kind: "artifact", size: "" });
        });
      });
      artifacts = derived;
    }

    if (!artifacts.length) {
      const tr = document.createElement("tr");
      const td = document.createElement("td");
      td.colSpan = 4;
      td.style.color = "var(--text-muted)";
      td.textContent = "No published artifacts found yet. Generate an article or run a batch, then refresh.";
      tr.appendChild(td);
      tbody.appendChild(tr);
      return;
    }

    artifacts.forEach((item) => {
      const name = String((item && item.name) || "");
      const bucket = String((item && item.bucket) || "");
      const kind = String((item && item.kind) || "artifact");
      const sizeText = item && item.size !== undefined && item.size !== "" ? (String(item.size) + " B") : "—";

      const tr = document.createElement("tr");

      const tdName = document.createElement("td");
      tdName.style.fontFamily = "var(--mono)";
      tdName.style.wordBreak = "break-all";
      tdName.textContent = name;

      const tdKind = document.createElement("td");
      tdKind.textContent = bucket ? (kind + " (" + bucket + ")") : kind;

      const tdSize = document.createElement("td");
      tdSize.style.fontFamily = "var(--mono)";
      tdSize.textContent = sizeText;

      const tdActions = document.createElement("td");
      if (name) {
        tdActions.appendChild(createArtifactActionLinks(name, bucket));
      } else {
        tdActions.textContent = "—";
      }

      tr.appendChild(tdName);
      tr.appendChild(tdKind);
      tr.appendChild(tdSize);
      tr.appendChild(tdActions);
      tbody.appendChild(tr);
    });
  }

  function renderLibrary(data) {
    const bundles = Array.isArray(data && data.bundles) ? data.bundles : [];
    const artifacts = Array.isArray(data && data.artifacts) ? data.artifacts : [];
    const artifactBucketByName = {};
    artifacts.forEach((item) => {
      if (item && item.name) {
        artifactBucketByName[String(item.name)] = String(item.bucket || "");
      }
    });
    const source = String((data && data.source) || "local");
    $("library_source_badge").textContent = "Source: " + source;

    const metricsEl = $("library_metrics");
    metricsEl.textContent = "";
    [
      { k: "Saved Bundles", v: String((data && data.bundle_count) != null ? data.bundle_count : bundles.length) },
      { k: "Total Objects", v: String((data && data.total_objects) || 0) },
      { k: "Total Bytes", v: String((data && data.total_bytes) || 0) },
      { k: "Storage Source", v: source }
    ].forEach((m) => {
      const card = document.createElement("div");
      card.className = "metric";
      const kEl = document.createElement("div");
      kEl.className = "k";
      kEl.textContent = m.k;
      const vEl = document.createElement("div");
      vEl.className = "v";
      vEl.style.fontSize = "15px";
      vEl.textContent = m.v;
      card.appendChild(kEl);
      card.appendChild(vEl);
      metricsEl.appendChild(card);
    });

    const bundlesEl = $("library_bundles");
    bundlesEl.textContent = "";
    if (!bundles.length) {
      const empty = document.createElement("div");
      empty.className = "empty-state";
      empty.textContent = "No saved local article bundles found yet. Generate an article or run a batch, then refresh.";
      bundlesEl.appendChild(empty);
      renderPublishedArtifactsTable(data);
      return;
    }

    bundles.forEach((b) => {
      const prefix = String((b && b.bundle_prefix) || "(root)");
      const files = Array.isArray(b && b.files) ? b.files : [];

      const details = document.createElement("details");
      details.className = "col-item";

      const summary = document.createElement("summary");

      const countTag = document.createElement("span");
      countTag.className = "tag lvl";
      countTag.textContent = String((b && b.object_count) || files.length) + " files";

      const prefixSpan = document.createElement("span");
      prefixSpan.textContent = prefix;

      const bytesTag = document.createElement("span");
      bytesTag.className = "tag";
      bytesTag.textContent = String((b && b.total_bytes) || 0) + " bytes";

      const selectBtn = document.createElement("button");
      selectBtn.type = "button";
      selectBtn.className = "btn sm";
      selectBtn.style.marginLeft = "auto";
      selectBtn.setAttribute("data-select-bundle", prefix);
      selectBtn.setAttribute("aria-label", "Select bundle " + prefix + " for Human Review");
      selectBtn.textContent = "Select for Human Review";
      selectBtn.addEventListener("click", (ev) => {
        ev.preventDefault();
        ev.stopPropagation();
        $("review_target_ref").value = prefix;
        activateTab("gate");
        setStatus("Selected saved bundle <strong>" + escHtml(prefix) + "</strong> for human review approval.");
      });

      summary.appendChild(countTag);
      summary.appendChild(prefixSpan);
      summary.appendChild(bytesTag);
      summary.appendChild(selectBtn);
      details.appendChild(summary);

      const fileList = document.createElement("div");
      fileList.className = "artifact-file-list";
      if (!files.length) {
        const emptyRow = document.createElement("div");
        emptyRow.className = "artifact-file-row";
        emptyRow.textContent = "(no file entries)";
        fileList.appendChild(emptyRow);
      } else {
        files.forEach((fname) => {
          const fnameStr = String(fname || "");
          const fullName = prefix && prefix !== "(root)" ? (prefix + "/" + fnameStr) : fnameStr;
          const bucket = artifactBucketByName[fullName] || "";

          const row = document.createElement("div");
          row.className = "artifact-file-row";

          const nameSpan = document.createElement("span");
          nameSpan.style.wordBreak = "break-all";
          nameSpan.textContent = fnameStr;

          row.appendChild(nameSpan);
          row.appendChild(createArtifactActionLinks(fullName, bucket));
          fileList.appendChild(row);
        });
      }
      details.appendChild(fileList);
      bundlesEl.appendChild(details);
    });

    renderPublishedArtifactsTable(data);
  }

  async function runLoadLibrary() {
    $("btn_refresh_library").disabled = true;
    setStatus("Loading saved local articles via <strong>GET /v2/published-artifacts</strong>...");
    try {
      const data = await apiFetch("/v2/published-artifacts", { method: "GET" });
      state.lastLibrary = data;
      renderLibrary(data);
      setStatus("Saved local articles library loaded (" + escHtml(data.bundle_count || 0) + " bundles).");
    } catch (err) {
      setStatus("Saved articles library failed: <strong>" + escHtml(err.message) + "</strong>");
    } finally {
      $("btn_refresh_library").disabled = false;
    }
  }

  // Offline Langfuse Traces Viewer (GET /v2/local/traces?limit=50)
  function extractTraceEventType(ev) {
    const path = String((ev && ev.path) || "");
    const payload = (ev && ev.payload && typeof ev.payload === "object") ? ev.payload : null;
    if (payload && Array.isArray(payload.batch) && payload.batch.length) {
      const types = payload.batch
        .map((item) => (item && item.type ? String(item.type) : ""))
        .filter(Boolean);
      const uniqueTypes = Array.from(new Set(types));
      if (uniqueTypes.length) {
        return (path ? path + " • " : "") + uniqueTypes.join(", ");
      }
    }
    if (path === "/api/public/scores" && payload && payload.name) {
      return path + " • score";
    }
    return path || String((ev && ev.mode) || "event");
  }

  function summarizeTracePayload(ev) {
    const payload = ev && ev.payload;
    if (!payload || typeof payload !== "object") {
      return payload == null ? "(empty payload)" : String(payload).slice(0, 180);
    }
    if (Array.isArray(payload.batch) && payload.batch.length) {
      const parts = payload.batch.slice(0, 3).map((item) => {
        const b = (item && item.body && typeof item.body === "object") ? item.body : {};
        const typ = String((item && item.type) || "event");
        const nm = b.name ? String(b.name) : (b.id ? String(b.id) : "");
        const mdl = b.model ? " [" + String(b.model) + "]" : "";
        return typ + (nm ? ": " + nm : "") + mdl;
      });
      if (payload.batch.length > 3) {
        parts.push("+" + (payload.batch.length - 3) + " more");
      }
      return parts.join(" | ").slice(0, 200);
    }
    if (ev && ev.path === "/api/public/scores") {
      const scoreName = payload.name != null ? String(payload.name) : "score";
      const scoreVal = payload.value != null ? String(payload.value) : "n/a";
      const comment = payload.comment ? " — " + String(payload.comment) : "";
      return (scoreName + "=" + scoreVal + comment).slice(0, 200);
    }
    try {
      const compact = JSON.stringify(payload);
      return compact.length > 180 ? compact.slice(0, 177) + "..." : compact;
    } catch (_) {
      return "(unserializable payload)";
    }
  }

  function renderLocalTraces(data) {
    const badge = $("local_traces_badge");
    const pathEl = $("local_traces_path");
    const tbody = $("local_traces_body");
    if (!tbody) return;

    const traces = Array.isArray(data && data.events)
      ? data.events
      : (Array.isArray(data && data.traces) ? data.traces : []);
    const tracePath = String((data && (data.trace_file || data.trace_path)) || "(none)");
    const count = (data && data.total_returned != null)
      ? Number(data.total_returned)
      : ((data && data.count != null) ? Number(data.count) : traces.length);
    const exists = (data && data.exists != null) ? Boolean(data.exists) : (count > 0);

    if (badge) {
      badge.className = "pill " + (count > 0 ? "ok" : (exists ? "warn" : ""));
      badge.textContent = "Traces: " + count + (exists ? " (local_jsonl)" : " (no file yet)");
    }
    if (pathEl) {
      pathEl.textContent = "Trace file: " + tracePath;
    }

    tbody.textContent = "";
    if (!traces.length) {
      const tr = document.createElement("tr");
      const td = document.createElement("td");
      td.colSpan = 3;
      td.style.color = "var(--text-muted)";
      td.textContent = exists
        ? "Trace file exists but contains 0 events."
        : "No offline trace file found yet. Run Generate Masterpiece (dry_run) and refresh.";
      tr.appendChild(td);
      tbody.appendChild(tr);
      return;
    }

    traces.slice().reverse().forEach((ev) => {
      const tr = document.createElement("tr");

      const tdTime = document.createElement("td");
      tdTime.style.fontFamily = "var(--mono)";
      tdTime.style.whiteSpace = "nowrap";
      tdTime.textContent = String((ev && ev.timestamp) || "—");

      const tdType = document.createElement("td");
      tdType.style.fontFamily = "var(--mono)";
      tdType.textContent = extractTraceEventType(ev);

      const tdPayload = document.createElement("td");
      const details = document.createElement("details");
      details.className = "trace-payload-details";

      const summary = document.createElement("summary");
      summary.textContent = summarizeTracePayload(ev);

      const pre = document.createElement("pre");
      pre.className = "code-box";
      pre.style.marginTop = "6px";
      pre.style.maxHeight = "220px";
      try {
        pre.textContent = JSON.stringify(ev, null, 2);
      } catch (_) {
        pre.textContent = String(ev);
      }

      details.appendChild(summary);
      details.appendChild(pre);
      tdPayload.appendChild(details);

      tr.appendChild(tdTime);
      tr.appendChild(tdType);
      tr.appendChild(tdPayload);
      tbody.appendChild(tr);
    });
  }

  async function runLoadLocalTraces(silent) {
    const btn = $("btn_refresh_local_traces");
    if (btn) btn.disabled = true;
    const limitSel = $("local_traces_limit");
    const parsedLimit = limitSel ? parseInt(limitSel.value || "50", 10) : 50;
    const limit = Number.isFinite(parsedLimit) && parsedLimit >= 1 && parsedLimit <= 200 ? parsedLimit : 50;
    const endpoint = limit === 50
      ? "/v2/local/traces?limit=50"
      : ("/v2/local/traces?limit=" + encodeURIComponent(String(limit)));
    const fallbackEndpoint = limit === 50
      ? "/v2/local-traces?limit=50"
      : ("/v2/local-traces?limit=" + encodeURIComponent(String(limit)));
    if (!silent) {
      setStatus("Loading offline Langfuse traces via <strong>GET " + escHtml(endpoint) + "</strong>...");
    }
    try {
      let data;
      try {
        data = await apiFetch(endpoint, { method: "GET" });
      } catch (_primaryErr) {
        data = await apiFetch(fallbackEndpoint, { method: "GET" });
      }
      state.lastLocalTraces = data;
      renderLocalTraces(data);
      const loadedCount = data.total_returned != null ? data.total_returned : (data.count || 0);
      if (!silent) {
        setStatus("Offline Langfuse traces loaded (" + escHtml(loadedCount) + " events).");
      }
    } catch (err) {
      const badge = $("local_traces_badge");
      if (badge) {
        badge.className = "pill err";
        badge.textContent = "Traces: error";
      }
      if (!silent) {
        setStatus("Offline traces load failed: <strong>" + escHtml(err.message) + "</strong>");
      }
    } finally {
      if (btn) btn.disabled = false;
    }
  }

  // Local Runtime Config (GET /v2/local-config)
  async function runLocalConfig(silent) {
    const badge = $("local_config_badge");
    try {
      const data = await apiFetch("/v2/local-config", { method: "GET" });
      const port = data.port || data.WATERFALL_LOCAL_PORT || (data.runtime && data.runtime.port) || "";
      const envFiles = Array.isArray(data.loaded_env_files) ? data.loaded_env_files.length : 0;
      const configuredProviders = data.configured_provider_count != null
        ? data.configured_provider_count
        : (data.providers && data.providers.configured_count != null ? data.providers.configured_count : null);
      const parts = [];
      if (port) parts.push(":" + port);
      if (configuredProviders != null) parts.push(configuredProviders + " keys");
      if (envFiles) parts.push(envFiles + " .env");
      setDotPill(badge, "pill ok", "Local Config" + (parts.length ? " (" + parts.join(" • ") + ")" : ": ready"));
      if (!silent) {
        setStatus("Local runtime config loaded via <strong>GET /v2/local-config</strong>.");
      }
    } catch (_err) {
      setDotPill(badge, "pill", "Config: local");
    }
  }

  // Local Graphs Tab (GET /v2/local-graphs, POST /v2/local-graphs/run-article, POST /v2/local-graphs/run-council)
  function populateCouncilFieldOptions() {
    const sel = $("graph_council_field_id");
    if (!sel || !Array.isArray(COLUMN_SPEC_CATALOG) || !COLUMN_SPEC_CATALOG.length) return;
    const prev = sel.value || "L2-101";
    const frag = document.createDocumentFragment();
    COLUMN_SPEC_CATALOG.forEach((col) => {
      const fid = String(col.field_id || "");
      const name = String(col.field_name || "");
      const opt = document.createElement("option");
      opt.value = fid;
      opt.selected = fid === prev;
      opt.textContent = fid + (name ? " — " + name : "");
      frag.appendChild(opt);
    });
    sel.replaceChildren(frag);
  }

  function renderGraphInventory(data) {
    const grid = $("graphs_inventory_grid");
    const graphsRaw = (data && data.graphs) || data || [];
    const list = Array.isArray(graphsRaw)
      ? graphsRaw
      : (typeof graphsRaw === "object"
          ? Object.keys(graphsRaw).map((k) => Object.assign({ graph_id: k }, graphsRaw[k]))
          : []);
    if (!list.length) {
      grid.replaceChildren(makeMetricCard("Local Graphs", "None discovered", "font-size:14px;"));
      return;
    }
    const frag = document.createDocumentFragment();
    list.forEach((g) => {
      const title = g.name || g.graph_id || g.id || "Graph";
      const nodes = g.node_count != null ? g.node_count : (Array.isArray(g.nodes) ? g.nodes.length : "—");
      const edges = g.edge_count != null ? g.edge_count : (Array.isArray(g.edges) ? g.edges.length : "—");
      const status = g.exists === false ? "MISSING" : (g.status || "READY");
      frag.appendChild(makeMetricCard(String(title), String(nodes) + " nodes • " + String(edges) + " edges (" + String(status) + ")", "font-size:14px;"));
    });
    grid.replaceChildren(frag);
  }

  function renderGraphTimings(data) {
    const tbody = $("graph_timings_body");
    const rawTimings =
      (data && (data.node_timings || data.timings || data.nodes || (data.execution_report && data.execution_report.nodes))) || [];
    const rows = Array.isArray(rawTimings)
      ? rawTimings
      : (rawTimings && typeof rawTimings === "object"
          ? Object.keys(rawTimings).map((k) => Object.assign({ node_id: k }, typeof rawTimings[k] === "object" ? rawTimings[k] : { elapsed_ms: rawTimings[k] }))
          : []);
    if (!rows.length) {
      const tr = document.createElement("tr");
      const td = document.createElement("td");
      td.colSpan = 3;
      td.style.color = "var(--text-muted)";
      td.textContent = "No per-node timings returned.";
      tr.appendChild(td);
      tbody.replaceChildren(tr);
    } else {
      const frag = document.createDocumentFragment();
      rows.forEach((r) => {
        const nid = r.node_id || r.id || r.name || "node";
        const st = r.status || (r.ok === false ? "ERROR" : "OK");
        const ms = r.elapsed_ms != null ? Number(r.elapsed_ms).toFixed(2) : (r.duration_ms != null ? Number(r.duration_ms).toFixed(2) : "—");
        const tr = document.createElement("tr");
        const tdNode = document.createElement("td");
        tdNode.style.fontFamily = "var(--mono)";
        tdNode.textContent = String(nid);
        const tdSt = document.createElement("td");
        tdSt.textContent = String(st);
        const tdMs = document.createElement("td");
        tdMs.style.fontFamily = "var(--mono)";
        tdMs.textContent = String(ms);
        tr.appendChild(tdNode);
        tr.appendChild(tdSt);
        tr.appendChild(tdMs);
        frag.appendChild(tr);
      });
      tbody.replaceChildren(frag);
    }

    const verdictObj = (data && (data.promotion_verdict || (data.result && data.result.promotion_verdict))) || null;
    const verdictBadge = $("graph_promotion_verdict");
    if (verdictObj && typeof verdictObj === "object") {
      const promoted = Boolean(verdictObj.promoted);
      const label = verdictObj.promotion_label || (promoted ? "PROMOTED" : "HELD");
      const score = verdictObj.selfcheck_score != null ? " • score " + verdictObj.selfcheck_score : "";
      setDotPill(verdictBadge, "pill " + (promoted ? "ok" : "warn"), "Verdict: " + String(label) + score);
    } else if (data && data.status) {
      setDotPill(verdictBadge, "pill ok", "Run Status: " + String(data.status));
    }
  }

  async function runListLocalGraphs(silent) {
    if (!silent) setStatus("Loading local Langflow graphs via <strong>GET /v2/local-graphs</strong>...");
    try {
      const data = await apiFetch("/v2/local-graphs", { method: "GET" });
      renderGraphInventory(data);
      $("graph_result_json").textContent = JSON.stringify(data, null, 2);
      if (!silent) setStatus("Local Langflow graphs inventory loaded.");
    } catch (err) {
      if (!silent) setStatus("Local graphs list failed: <strong>" + escHtml(err.message) + "</strong>");
    }
  }

  async function runArticleGraph() {
    const brief = collectBriefPayload();
    if (!brief.keyword) {
      setStatus("Enter a <strong>Primary Keyword</strong> in the Article Brief before running the Article Graph.");
      return;
    }
    $("btn_run_article_graph").disabled = true;
    setStatus("Running 6-node Article Graph via <strong>POST /v2/local-graphs/run-article</strong>...");
    try {
      const body = Object.assign({}, brief, { dry_run: Boolean($("graph_dry_run").checked) });
      const data = await apiFetch("/v2/local-graphs/run-article", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(body)
      });
      renderGraphTimings(data);
      $("graph_result_json").textContent = JSON.stringify(data, null, 2);
      setStatus("Article Graph completed via <strong>POST /v2/local-graphs/run-article</strong>.");
    } catch (err) {
      setStatus("Article Graph run failed: <strong>" + escHtml(err.message) + "</strong>");
    } finally {
      $("btn_run_article_graph").disabled = false;
    }
  }

  async function runCouncilGraph() {
    const fieldId = ($("graph_council_field_id").value || "L2-101").trim();
    $("btn_run_council_graph").disabled = true;
    setStatus("Running 5-Model Council Graph for <strong>" + escHtml(fieldId) + "</strong> via <strong>POST /v2/local-graphs/run-council</strong>...");
    try {
      const data = await apiFetch("/v2/local-graphs/run-council", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          field_id: fieldId,
          dry_run: Boolean($("graph_dry_run").checked)
        })
      });
      renderGraphTimings(data);
      $("graph_result_json").textContent = JSON.stringify(data, null, 2);
      setStatus("Council Graph completed for <strong>" + escHtml(fieldId) + "</strong>.");
    } catch (err) {
      setStatus("Council Graph run failed: <strong>" + escHtml(err.message) + "</strong>");
    } finally {
      $("btn_run_council_graph").disabled = false;
    }
  }

  function buildDiscoveryMetricCard(label, value, subtext) {
    const card = document.createElement("div");
    card.className = "metric";
    const k = document.createElement("div");
    k.className = "k";
    k.textContent = String(label || "");
    const v = document.createElement("div");
    v.className = "v";
    v.style.fontSize = "13px";
    v.textContent = String(value == null ? "—" : value);
    card.appendChild(k);
    card.appendChild(v);
    if (subtext) {
      const sub = document.createElement("div");
      sub.style.fontSize = "11px";
      sub.style.color = "var(--text-muted)";
      sub.style.marginTop = "4px";
      sub.textContent = String(subtext);
      card.appendChild(sub);
    }
    return card;
  }

  function renderSiteDiscovery(data) {
    const badge = $("discovery_status_badge");
    const grid = $("discovery_summary_grid");
    const qHost = $("discovery_questions_list");
    const promptPre = $("discovery_prompt_block");
    const jsonPre = $("discovery_result_json");

    if (!data || typeof data !== "object") {
      badge.className = "pill";
      badge.textContent = "Site Discovery: idle";
      grid.replaceChildren();
      const emptyMsg = document.createElement("span");
      emptyMsg.textContent = "Enter a domain or site brief signals and click Run Site Discovery.";
      qHost.replaceChildren(emptyMsg);
      promptPre.textContent = "Run Site Discovery to preview the metadata-only prompt block (never leaks raw evidence statements or sources).";
      jsonPre.textContent = "Run Site Discovery to inspect the deterministic site_discovery_v1 response.";
      return;
    }

    const plan = (data.plan && typeof data.plan === "object") ? data.plan : {};
    const evSummary = (data.evidence_summary && typeof data.evidence_summary === "object") ? data.evidence_summary : {};
    const siteType = String(data.site_type || plan.site_type || "general");
    const confidence = Number(data.site_type_confidence != null ? data.site_type_confidence : (plan.site_type_confidence || 0));
    const canonicalCount = Number(evSummary.canonical_count || 0);
    const coverageRatio = Number(evSummary.coverage_ratio || 0);
    const isSufficient = Boolean(evSummary.is_sufficient_for_claims);
    const suppliedCats = Array.isArray(evSummary.supplied_categories) ? evSummary.supplied_categories : [];
    const missingCats = Array.isArray(evSummary.missing_categories) ? evSummary.missing_categories : [];
    const questions = Array.isArray(plan.discovery_questions) ? plan.discovery_questions : [];

    badge.className = "pill " + (isSufficient ? "ok" : "warn");
    badge.textContent = "Site Discovery: " + siteType + " (" + confidence.toFixed(2) + ")";

    grid.replaceChildren(
      buildDiscoveryMetricCard("Site Type & Confidence", siteType, "confidence " + confidence.toFixed(2) + " | " + String(data.schema_version || "site_discovery_v1")),
      buildDiscoveryMetricCard("Evidence Summary", canonicalCount + " item(s)", "coverage " + Math.round(coverageRatio * 100) + "% | " + (isSufficient ? "sufficient" : "gaps open")),
      buildDiscoveryMetricCard("Supplied Categories", suppliedCats.length ? suppliedCats.join(", ") : "none", ""),
      buildDiscoveryMetricCard("Missing Required Categories", missingCats.length ? missingCats.join(", ") : "none", "")
    );

    if (questions.length) {
      const ol = document.createElement("ol");
      ol.style.margin = "0";
      ol.style.paddingLeft = "18px";
      questions.forEach((q) => {
        if (!q || typeof q !== "object") return;
        const li = document.createElement("li");
        li.style.marginBottom = "6px";
        const tag = document.createElement("span");
        tag.className = "tag";
        tag.style.marginRight = "6px";
        tag.textContent = "[P" + String(q.priority != null ? q.priority : "?") + "] " + String(q.id || "") + " (" + String(q.category || q.evidence_category || "other") + ")";
        const qText = document.createElement("span");
        qText.textContent = String(q.question || "");
        li.appendChild(tag);
        li.appendChild(qText);
        ol.appendChild(li);
      });
      qHost.replaceChildren(ol);
    } else {
      const noQ = document.createElement("span");
      noQ.textContent = "No discovery questions returned.";
      qHost.replaceChildren(noQ);
    }

    promptPre.textContent = String(data.prompt_block || "");
    jsonPre.textContent = JSON.stringify(data, null, 2);
  }

  function clearSiteDiscovery() {
    state.lastSiteDiscovery = null;
    $("discovery_domain_input").value = "";
    $("discovery_site_type").value = "";
    $("discovery_evidence_notes").value = "";
    renderSiteDiscovery(null);
  }

  async function runSiteDiscovery() {
    const rawTarget = ($("discovery_domain_input").value || $("site_base_url").value || "").trim();
    const siteType = ($("discovery_site_type").value || "").trim();
    const rawNotes = ($("discovery_evidence_notes").value || "").trim();
    const siteDesc = ($("overall_site_description").value || "").trim();
    const keyword = ($("keyword").value || "").trim();
    const locationVal = ($("location").value || "").trim();
    const contentType = ($("content_type_profile").value || "").trim();

    const payload = {};
    if (rawTarget) {
      if (rawTarget.indexOf("://") !== -1) {
        payload.url = rawTarget;
      } else {
        payload.domain = rawTarget;
      }
    }
    if (siteType) payload.site_type = siteType;
    if (contentType) payload.content_type = contentType;
    if (siteDesc) payload.site_description = siteDesc;
    if (keyword) payload.topic = keyword;
    if (locationVal) payload.location = locationVal;
    if (rawNotes) {
      if (rawNotes.charAt(0) === "[" || rawNotes.charAt(0) === "{") {
        try {
          payload.first_party_evidence = JSON.parse(rawNotes);
        } catch (_) {
          payload.first_party_evidence = rawNotes.split(/\\r?\\n/).map((s) => s.trim()).filter(Boolean);
        }
      } else {
        payload.first_party_evidence = rawNotes.split(/\\r?\\n/).map((s) => s.trim()).filter(Boolean);
      }
    }

    $("btn_run_site_discovery").disabled = true;
    $("discovery_status_badge").className = "pill warn";
    $("discovery_status_badge").textContent = "Site Discovery: running...";
    setStatus("Running <strong>POST /v2/site-discovery</strong>...");
    try {
      const data = await apiFetch("/v2/site-discovery", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload)
      });
      state.lastSiteDiscovery = data;
      renderSiteDiscovery(data);
      setStatus("Site Discovery completed (<strong>" + escHtml(data.site_type || "general") + "</strong>, schema " + escHtml(data.schema_version || "site_discovery_v1") + ").");
    } catch (err) {
      $("discovery_status_badge").className = "pill err";
      $("discovery_status_badge").textContent = "Site Discovery: error";
      $("discovery_result_json").textContent = String(err && err.message ? err.message : err);
      setStatus("Site Discovery failed: <strong>" + escHtml(err && err.message ? err.message : err) + "</strong>");
    } finally {
      $("btn_run_site_discovery").disabled = false;
    }
  }

  function resolveEvidenceSiteUrl() {
    const evEl = $("ev_site_url");
    const discEl = $("discovery_domain_input");
    const briefEl = $("site_base_url");
    return String(
      (evEl && evEl.value) || (discEl && discEl.value) || (briefEl && briefEl.value) || ""
    ).trim();
  }

  function resolveEvidenceKeyword() {
    const evKw = $("ev_keyword");
    const briefKw = $("keyword");
    return String((evKw && evKw.value) || (briefKw && briefKw.value) || "").trim();
  }

  function parseEvidenceLocalPaths() {
    const el = $("ev_local_paths");
    const raw = el ? String(el.value || "") : "";
    return raw
      .split(/\\r?\\n/)
      .map((s) => s.trim())
      .filter(Boolean);
  }

  function renderEvidenceBlockedBanner(blocked, reason, hint) {
    const banner = $("ev_blocked_banner");
    if (!banner) return;
    if (!blocked) {
      banner.style.display = "none";
      banner.replaceChildren();
      return;
    }
    banner.style.display = "block";
    const title = document.createElement("strong");
    title.style.color = "var(--warn)";
    title.textContent = "Live Crawl Blocked (HTTP 403 / Bot Protection Fallback)";
    const detail = document.createElement("div");
    detail.style.fontSize = "12px";
    detail.style.marginTop = "4px";
    detail.textContent =
      (reason ? "Reason: " + String(reason) + ". " : "") +
      (hint ? String(hint) : "Drop local HTML, Markdown, or TXT files in Local Paths above and re-run Ingest.");
    banner.replaceChildren(title, detail);
  }

  function renderEvidenceReadinessBadges(data) {
    const b4 = $("ev_badge_l4_904");
    const b5 = $("ev_badge_l6_501");
    const b6 = $("ev_badge_l6_502");
    const gapsHost = $("ev_actionable_gaps");
    if (!b4 || !b5 || !b6 || !gapsHost) return;

    const d = data && typeof data === "object" ? data : {};
    const readiness = d.readiness && typeof d.readiness === "object" ? d.readiness : d;
    const l4 = String(d.l4_904_status || readiness.l4_904_status || (readiness.l4_904_ready ? "PASS" : "INSUFFICIENT_EVIDENCE"));
    const l6Status = String(d.l6_501_status || readiness.l6_501_status || (l4 === "PASS" ? "PASS" : "FAIL"));
    const l6ScoreRaw = d.l6_501_score != null ? d.l6_501_score : readiness.l6_501_score;
    const l6Score = typeof l6ScoreRaw === "number" ? l6ScoreRaw.toFixed(1) : "—";
    const l6Publish = String(d.l6_502_status || readiness.l6_502_status || (l4 === "PASS" ? "READY_FOR_HUMAN_REVIEW" : "BLOCKED"));

    b4.className = "pill " + (l4 === "PASS" ? "ok" : "warn");
    b4.textContent = "L4-904: " + l4;

    b5.className = "pill " + (l6Status === "PASS" ? "ok" : "warn");
    b5.textContent = "L6-501: " + l6Score + " (" + l6Status + ")";

    b6.className = "pill " + (l6Publish === "READY_FOR_HUMAN_REVIEW" ? "ok" : "err");
    b6.textContent = "L6-502: " + l6Publish;

    const gaps = Array.isArray(d.actionable_gaps)
      ? d.actionable_gaps
      : (Array.isArray(readiness.actionable_gaps) ? readiness.actionable_gaps : []);
    if (!gaps.length) {
      const okMsg = document.createElement("span");
      okMsg.textContent =
        l4 === "PASS"
          ? "Verified first-party evidence meets L4-904 & L6-501 thresholds (L6-502 ready for human review)."
          : "No structured actionable gaps returned yet.";
      gapsHost.replaceChildren(okMsg);
      return;
    }

    const ul = document.createElement("ul");
    ul.style.margin = "0";
    ul.style.paddingLeft = "18px";
    gaps.forEach((gap) => {
      const li = document.createElement("li");
      li.style.marginBottom = "4px";
      if (gap && typeof gap === "object") {
        const cat = String(gap.category || gap.code || "gap");
        const prompt = String(gap.prompt || gap.message || gap.reason || JSON.stringify(gap));
        li.appendChild(makeSpan("tag", cat));
        li.appendChild(document.createTextNode(" " + prompt));
      } else {
        li.textContent = String(gap);
      }
      ul.appendChild(li);
    });
    gapsHost.replaceChildren(ul);
  }

  function renderExtractedEvidenceList(items) {
    const host = $("ev_extracted_list");
    if (!host) return;
    const list = Array.isArray(items) ? items : [];
    state.extractedEvidenceItems = list;
    if (!list.length) {
      const empty = document.createElement("div");
      empty.className = "status-msg";
      empty.textContent = "No extracted candidate claims yet. Add local files or answer the tailored Q&A below.";
      host.replaceChildren(empty);
      return;
    }
    const frag = document.createDocumentFragment();
    list.forEach((item, idx) => {
      if (!item || typeof item !== "object") return;
      const row = document.createElement("label");
      row.className = "toggle-box";
      row.style.marginBottom = "6px";
      row.style.alignItems = "flex-start";
      const cb = document.createElement("input");
      cb.type = "checkbox";
      cb.className = "ev-extracted-check";
      cb.setAttribute("data-ev-idx", String(idx));
      cb.checked = Boolean(item.verified);
      const body = document.createElement("div");
      body.style.flex = "1";
      const head = document.createElement("div");
      head.appendChild(makeSpan("tag", String(item.type || item.category || "other")));
      if (item.origin) {
        head.appendChild(document.createTextNode(" "));
        head.appendChild(makeSpan("tag", String(item.origin)));
      }
      const stmt = document.createElement("div");
      stmt.style.marginTop = "4px";
      stmt.textContent = String(item.statement || "");
      const src = document.createElement("div");
      src.style.fontSize = "11px";
      src.style.color = "var(--text-muted)";
      src.style.marginTop = "2px";
      src.textContent = "Source: " + String(item.source || "(unattributed)");
      body.appendChild(head);
      body.appendChild(stmt);
      body.appendChild(src);
      row.appendChild(cb);
      row.appendChild(body);
      frag.appendChild(row);
    });
    host.replaceChildren(frag);
  }

  function renderTailoredQuestionsForm(questions) {
    const host = $("ev_questions_form");
    if (!host) return;
    const list = Array.isArray(questions) ? questions : [];
    state.tailoredQuestions = list;
    if (!list.length) {
      const empty = document.createElement("div");
      empty.className = "status-msg";
      empty.textContent = "No open tailored interview questions returned.";
      host.replaceChildren(empty);
      return;
    }
    const frag = document.createDocumentFragment();
    list.forEach((q, idx) => {
      if (!q || typeof q !== "object") return;
      const card = document.createElement("div");
      card.className = "card";
      card.style.marginBottom = "8px";

      const meta = document.createElement("div");
      meta.style.marginBottom = "6px";
      const qId = String(q.id || ("q_" + String(idx + 1)));
      const qCat = String(q.category || q.evidence_category || "other");
      meta.appendChild(makeSpan("tag", qCat));
      meta.appendChild(document.createTextNode(" "));
      const qLabel = document.createElement("strong");
      qLabel.textContent = String(q.question || "");
      meta.appendChild(qLabel);

      const ansField = document.createElement("div");
      ansField.className = "field";
      ansField.style.marginBottom = "6px";
      const ansLbl = document.createElement("label");
      const ansId = "ev_qa_answer_" + String(idx);
      ansLbl.setAttribute("for", ansId);
      ansLbl.textContent = "Verified First-Party Answer";
      const ta = document.createElement("textarea");
      ta.id = ansId;
      ta.className = "ev-answer-input";
      ta.setAttribute("data-q-idx", String(idx));
      ta.setAttribute("data-q-id", qId);
      ta.setAttribute("data-q-cat", qCat);
      ta.placeholder = "Provide specific, verifiable first-party evidence (metrics, credentials, named processes, quotes)...";
      ta.value = String(q.answer || "");
      ansField.appendChild(ansLbl);
      ansField.appendChild(ta);

      const srcField = document.createElement("div");
      srcField.className = "field";
      srcField.style.marginBottom = "0";
      const srcLbl = document.createElement("label");
      const srcId = "ev_qa_source_" + String(idx);
      srcLbl.setAttribute("for", srcId);
      srcLbl.textContent = "Source Citation / Proof URL";
      const inp = document.createElement("input");
      inp.id = srcId;
      inp.type = "text";
      inp.className = "ev-source-input";
      inp.setAttribute("data-q-idx", String(idx));
      inp.placeholder = "e.g. https://acme-cloud.io/security or Internal Q2 Audit Report";
      inp.value = String(q.source || resolveEvidenceSiteUrl());
      srcField.appendChild(srcLbl);
      srcField.appendChild(inp);

      card.appendChild(meta);
      card.appendChild(ansField);
      card.appendChild(srcField);
      frag.appendChild(card);
    });
    host.replaceChildren(frag);
  }

  function renderEvidenceVaultList(vaultData) {
    const host = $("ev_vault_list");
    if (!host) return;
    const d = vaultData && typeof vaultData === "object" ? vaultData : {};
    const items = Array.isArray(d.items)
      ? d.items
      : (Array.isArray(d.first_party_evidence) ? d.first_party_evidence : []);
    const siteUrl = String(d.site_url || resolveEvidenceSiteUrl());
    if (!items.length) {
      const empty = document.createElement("div");
      empty.className = "status-msg";
      empty.textContent = "No evidence items stored in the vault for this site yet.";
      host.replaceChildren(empty);
      return;
    }
    const frag = document.createDocumentFragment();
    items.forEach((item) => {
      if (!item || typeof item !== "object") return;
      const row = document.createElement("div");
      row.className = "card";
      row.style.marginBottom = "6px";

      const top = document.createElement("div");
      top.className = "preview-toolbar";
      top.style.marginBottom = "4px";
      const left = document.createElement("div");
      left.className = "download-group";
      left.appendChild(makeSpan("tag", String(item.type || "other")));
      left.appendChild(makeSpan("pill " + (item.verified === false ? "warn" : "ok"), item.verified === false ? "unverified" : "verified"));
      top.appendChild(left);

      if (item.fingerprint && siteUrl) {
        const delBtn = document.createElement("button");
        delBtn.type = "button";
        delBtn.className = "btn sm";
        delBtn.setAttribute("aria-label", "Delete Vault Evidence Item " + String(item.fingerprint));
        delBtn.textContent = "Delete";
        delBtn.addEventListener("click", () => runDeleteVaultItem(siteUrl, String(item.fingerprint)));
        top.appendChild(delBtn);
      }

      const stmt = document.createElement("div");
      stmt.textContent = String(item.statement || "");
      const src = document.createElement("div");
      src.style.fontSize = "11px";
      src.style.color = "var(--text-muted)";
      src.style.marginTop = "2px";
      src.textContent = "Source: " + String(item.source || "(unattributed)");

      row.appendChild(top);
      row.appendChild(stmt);
      row.appendChild(src);
      frag.appendChild(row);
    });
    host.replaceChildren(frag);
  }

  async function runEvidenceIngest() {
    const siteUrl = resolveEvidenceSiteUrl();
    const keyword = resolveEvidenceKeyword();
    const localPaths = parseEvidenceLocalPaths();
    const crawlEl = $("ev_crawl_toggle");
    const crawl = crawlEl ? Boolean(crawlEl.checked) : true;

    if (!siteUrl) {
      $("ev_workflow_status_badge").className = "pill err";
      $("ev_workflow_status_badge").textContent = "Evidence Vault: site_url required";
      setStatus("Enter a <strong>Site URL</strong> before running Evidence Ingest.");
      return;
    }

    const payload = { site_url: siteUrl, crawl: crawl };
    if (keyword) payload.keyword = keyword;
    if (localPaths.length) payload.local_paths = localPaths;

    $("btn_ev_ingest").disabled = true;
    $("ev_workflow_status_badge").className = "pill warn";
    $("ev_workflow_status_badge").textContent = "Evidence Vault: ingesting...";
    setStatus("Running <strong>POST /v2/evidence/ingest</strong>...");
    try {
      const data = await apiFetch("/v2/evidence/ingest", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload)
      });
      state.lastEvidenceIngest = data;
      renderEvidenceBlockedBanner(Boolean(data.blocked), data.blocked_reason, data.fallback_hint);
      renderExtractedEvidenceList(data.extracted_evidence || []);
      renderTailoredQuestionsForm(data.questions || []);
      renderEvidenceReadinessBadges(data);
      if (Array.isArray(data.existing_evidence) && data.existing_evidence.length) {
        renderEvidenceVaultList({ site_url: data.site_url || siteUrl, items: data.existing_evidence });
      }
      const qCount = Array.isArray(data.questions) ? data.questions.length : 0;
      const exCount = Array.isArray(data.extracted_evidence) ? data.extracted_evidence.length : 0;
      $("ev_workflow_status_badge").className = data.blocked ? "pill warn" : "pill ok";
      $("ev_workflow_status_badge").textContent =
        "Evidence Vault: " + String(exCount) + " extracted, " + String(qCount) + " questions";
      setStatus("Ingested site evidence (<strong>" + escHtml(String(exCount)) + "</strong> candidates, <strong>" + escHtml(String(qCount)) + "</strong> tailored questions).");
    } catch (err) {
      $("ev_workflow_status_badge").className = "pill err";
      $("ev_workflow_status_badge").textContent = "Evidence Vault: ingest error";
      setStatus("Evidence ingest failed: <strong>" + escHtml(err && err.message ? err.message : err) + "</strong>");
    } finally {
      $("btn_ev_ingest").disabled = false;
    }
  }

  async function runEvidenceInterviewSubmit() {
    const siteUrl = resolveEvidenceSiteUrl();
    const keyword = resolveEvidenceKeyword();
    const siteType = ($("discovery_site_type") && $("discovery_site_type").value) || "";
    if (!siteUrl) {
      $("ev_workflow_status_badge").className = "pill err";
      $("ev_workflow_status_badge").textContent = "Evidence Vault: site_url required";
      setStatus("Enter a <strong>Site URL</strong> before saving to the Site Evidence Vault.");
      return;
    }

    const verifiedExtracted = [];
    document.querySelectorAll("#ev_extracted_list input.ev-extracted-check").forEach((cb) => {
      if (!cb.checked) return;
      const idx = Number(cb.getAttribute("data-ev-idx"));
      const item = state.extractedEvidenceItems[idx];
      if (item && typeof item === "object") {
        verifiedExtracted.push({
          type: String(item.type || item.category || "other"),
          statement: String(item.statement || ""),
          source: String(item.source || siteUrl),
          verified: true,
          origin: String(item.origin || "extracted")
        });
      }
    });

    const qaPairs = [];
    document.querySelectorAll("#ev_questions_form textarea.ev-answer-input").forEach((ta) => {
      const ans = String(ta.value || "").trim();
      if (!ans) return;
      const idx = Number(ta.getAttribute("data-q-idx"));
      const srcEl = document.querySelector('#ev_questions_form input.ev-source-input[data-q-idx="' + String(idx) + '"]');
      const qObj = state.tailoredQuestions[idx] || {};
      qaPairs.push({
        id: String(ta.getAttribute("data-q-id") || qObj.id || ("q_" + String(idx + 1))),
        category: String(ta.getAttribute("data-q-cat") || qObj.category || "other"),
        question: String(qObj.question || ""),
        answer: ans,
        source: String((srcEl && srcEl.value) || siteUrl).trim()
      });
    });

    const payload = {
      site_url: siteUrl,
      qa_pairs: qaPairs,
      verified_extracted: verifiedExtracted
    };
    if (keyword) payload.keyword = keyword;
    if (siteType) payload.site_type = siteType;

    $("btn_ev_submit").disabled = true;
    $("ev_workflow_status_badge").className = "pill warn";
    $("ev_workflow_status_badge").textContent = "Evidence Vault: saving...";
    setStatus("Submitting verified evidence via <strong>POST /v2/evidence/interview/submit</strong>...");
    try {
      const data = await apiFetch("/v2/evidence/interview/submit", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload)
      });
      state.lastEvidenceSubmit = data;
      renderEvidenceReadinessBadges(data);
      const savedItems = Array.isArray(data.first_party_evidence) ? data.first_party_evidence : [];
      renderEvidenceVaultList({ site_url: data.site_url || siteUrl, items: savedItems });
      $("ev_workflow_status_badge").className = data.l4_904_status === "PASS" ? "pill ok" : "pill warn";
      $("ev_workflow_status_badge").textContent =
        "Evidence Vault: " + String(data.evidence_count != null ? data.evidence_count : savedItems.length) + " saved (" + String(data.l4_904_status || "evaluated") + ")";
      setStatus("Saved site evidence to vault (<strong>L4-904: " + escHtml(String(data.l4_904_status || "evaluated")) + "</strong>, L6-502: " + escHtml(String(data.l6_502_status || "BLOCKED")) + ").");
    } catch (err) {
      $("ev_workflow_status_badge").className = "pill err";
      $("ev_workflow_status_badge").textContent = "Evidence Vault: submit error";
      setStatus("Evidence submit failed: <strong>" + escHtml(err && err.message ? err.message : err) + "</strong>");
    } finally {
      $("btn_ev_submit").disabled = false;
    }
  }

  async function runLoadEvidenceVault() {
    const siteUrl = resolveEvidenceSiteUrl();
    const qs = siteUrl ? "?site_url=" + encodeURIComponent(siteUrl) : "";
    $("btn_ev_load_vault").disabled = true;
    $("ev_workflow_status_badge").className = "pill warn";
    $("ev_workflow_status_badge").textContent = "Evidence Vault: loading...";
    setStatus("Loading vault via <strong>GET /v2/evidence/vault</strong>...");
    try {
      const data = await apiFetch("/v2/evidence/vault" + qs);
      state.lastEvidenceVault = data;
      renderEvidenceVaultList(data);
      renderEvidenceReadinessBadges(data);
      const count = Array.isArray(data.items)
        ? data.items.length
        : (Array.isArray(data.first_party_evidence) ? data.first_party_evidence.length : 0);
      $("ev_workflow_status_badge").className = count > 0 ? "pill ok" : "pill";
      $("ev_workflow_status_badge").textContent = "Evidence Vault: " + String(count) + " item(s) loaded";
      setStatus("Loaded <strong>" + escHtml(String(count)) + "</strong> item(s) from Site Evidence Vault.");
    } catch (err) {
      $("ev_workflow_status_badge").className = "pill err";
      $("ev_workflow_status_badge").textContent = "Evidence Vault: load error";
      setStatus("Failed to load Evidence Vault: <strong>" + escHtml(err && err.message ? err.message : err) + "</strong>");
    } finally {
      $("btn_ev_load_vault").disabled = false;
    }
  }

  async function runDeleteVaultItem(siteUrl, fingerprint) {
    const qs = "?site_url=" + encodeURIComponent(siteUrl) + "&fingerprint=" + encodeURIComponent(fingerprint);
    setStatus("Deleting vault item via <strong>DELETE /v2/evidence/vault</strong>...");
    try {
      await apiFetch("/v2/evidence/vault" + qs, { method: "DELETE" });
      await runLoadEvidenceVault();
    } catch (err) {
      setStatus("Failed to delete vault item: <strong>" + escHtml(err && err.message ? err.message : err) + "</strong>");
    }
  }

  function buildLocalGraphStatusCard(graph) {
    const g = graph && typeof graph === "object" ? graph : {};
    const graphId = String(g.graph_id || g.id || "unknown");
    const isReady = g.ready === true || String(g.status || "").toLowerCase() === "ready";
    const nodeCount = typeof g.node_count === "number" ? g.node_count : (Array.isArray(g.nodes) ? g.nodes.length : 0);
    const edgeCount = typeof g.edge_count === "number" ? g.edge_count : 0;
    const summaryText = String(g.summary || g.name || g.flow_id || "Local offline graph");
    const runEndpoint = String(g.run_endpoint || "");

    const card = document.createElement("div");
    card.className = "card";
    card.style.marginBottom = "8px";

    const header = document.createElement("div");
    header.className = "preview-toolbar";
    header.style.marginBottom = "6px";

    const titleEl = document.createElement("strong");
    titleEl.textContent = graphId;
    header.appendChild(titleEl);

    const badge = document.createElement("span");
    badge.className = isReady ? "pill ok" : "pill err";
    badge.textContent = isReady ? "ready" : String(g.status || "not_ready");
    header.appendChild(badge);
    card.appendChild(header);

    const descEl = document.createElement("div");
    descEl.className = "muted";
    descEl.style.fontSize = "12px";
    descEl.style.marginBottom = "6px";
    descEl.textContent = summaryText;
    card.appendChild(descEl);

    const metaEl = document.createElement("div");
    metaEl.style.fontSize = "12px";
    metaEl.textContent =
      "Nodes: " + String(nodeCount) +
      " | Edges: " + String(edgeCount) +
      (runEndpoint ? " | Endpoint: " + runEndpoint : "");
    card.appendChild(metaEl);

    if (Array.isArray(g.nodes) && g.nodes.length > 0) {
      const nodesEl = document.createElement("div");
      nodesEl.className = "muted";
      nodesEl.style.fontSize = "11px";
      nodesEl.style.marginTop = "4px";
      nodesEl.textContent = "Pipeline: " + g.nodes.map((n) => String(n)).join(" -> ");
      card.appendChild(nodesEl);
    }
    return card;
  }

  function renderLocalGraphsPanel(data) {
    const d = data && typeof data === "object" ? data : {};
    const graphs = Array.isArray(d.graphs) ? d.graphs : [];
    const graphCount = typeof d.graph_count === "number" ? d.graph_count : graphs.length;
    const readyCount = graphs.filter(
      (g) => g && (g.ready === true || String(g.status || "").toLowerCase() === "ready")
    ).length;
    const allReady = d.all_ready === true && graphCount > 0;

    const badge = $("local_graphs_status_badge");
    badge.className = allReady ? "pill ok" : (graphCount > 0 ? "pill warn" : "pill err");
    badge.textContent = "Local Graphs: " + String(readyCount) + "/" + String(graphCount) + " ready";

    const summaryGrid = $("local_graphs_summary_grid");
    summaryGrid.replaceChildren(
      buildDiscoveryMetricCard("Graphs Registered", String(graphCount)),
      buildDiscoveryMetricCard("All Ready", allReady ? "yes" : "no"),
      buildDiscoveryMetricCard("Total Nodes", String(graphs.reduce((acc, g) => acc + (g && typeof g.node_count === "number" ? g.node_count : 0), 0))),
      buildDiscoveryMetricCard("Access Mode", d.read_only === false ? "read-write" : "read-only / offline")
    );

    const listEl = $("local_graphs_cards_list");
    if (graphs.length === 0) {
      const emptyEl = document.createElement("div");
      emptyEl.className = "status-msg";
      emptyEl.textContent = "No local graphs reported by GET /v2/local-graphs.";
      listEl.replaceChildren(emptyEl);
      return;
    }
    const frag = document.createDocumentFragment();
    graphs.forEach((g) => {
      frag.appendChild(buildLocalGraphStatusCard(g));
    });
    listEl.replaceChildren(frag);
  }

  async function refreshLocalGraphsPanel(silent) {
    const btn = $("btn_refresh_local_graphs");
    const badge = $("local_graphs_status_badge");
    if (btn) btn.disabled = true;
    badge.className = "pill warn";
    badge.textContent = "Local Graphs: loading...";
    try {
      const data = await apiFetch("/v2/local-graphs");
      state.lastLocalGraphsPanel = data;
      renderLocalGraphsPanel(data);
      if (!silent) {
        setStatus("Refreshed <strong>GET /v2/local-graphs</strong> (" + escHtml(String(data.graph_count || 0)) + " graphs).");
      }
    } catch (err) {
      badge.className = "pill err";
      badge.textContent = "Local Graphs: error";
      const errEl = document.createElement("div");
      errEl.className = "status-msg";
      errEl.textContent = "Failed to load GET /v2/local-graphs: " + String(err && err.message ? err.message : err);
      $("local_graphs_cards_list").replaceChildren(errEl);
      if (!silent) {
        setStatus("Local Graphs refresh failed: <strong>" + escHtml(err && err.message ? err.message : err) + "</strong>");
      }
    } finally {
      if (btn) btn.disabled = false;
    }
  }

  $("brief_form").addEventListener("submit", runGenerateMasterpiece);
  $("brief_form").addEventListener("keydown", (ev) => {
    if ((ev.ctrlKey || ev.metaKey) && ev.key === "Enter") {
      ev.preventDefault();
      runGenerateMasterpiece(ev);
    }
  });
  $("btn_system_readiness").addEventListener("click", () => runSystemReadiness(false));
  $("btn_refresh_providers").addEventListener("click", () => { refreshProviderStatusBar(false); runLocalConfig(false); });
  $("btn_wiring_audit").addEventListener("click", runWiringAudit);
  $("btn_pre_publish_gate").addEventListener("click", runPrePublishGate);
  $("btn_fetch_silo_brief").addEventListener("click", runFetchSiloBrief);
  $("btn_approve_human_review").addEventListener("click", runApproveHumanReview);
  $("btn_compile_cms").addEventListener("click", runCompileCmsPack);
  $("btn_run_batch").addEventListener("click", runExcelBatch);
  $("btn_refresh_library").addEventListener("click", runLoadLibrary);
  $("btn_library_open_review").addEventListener("click", () => activateTab("gate"));
  $("btn_refresh_local_traces").addEventListener("click", () => runLoadLocalTraces(false));
  $("local_traces_limit").addEventListener("change", () => runLoadLocalTraces(false));
  $("btn_list_local_graphs").addEventListener("click", () => runListLocalGraphs(false));
  $("btn_run_article_graph").addEventListener("click", runArticleGraph);
  $("btn_run_council_graph").addEventListener("click", runCouncilGraph);
  $("btn_run_site_discovery").addEventListener("click", runSiteDiscovery);
  $("btn_clear_site_discovery").addEventListener("click", clearSiteDiscovery);
  $("btn_ev_ingest").addEventListener("click", runEvidenceIngest);
  $("btn_ev_submit").addEventListener("click", runEvidenceInterviewSubmit);
  $("btn_ev_load_vault").addEventListener("click", runLoadEvidenceVault);
  $("btn_refresh_local_graphs").addEventListener("click", () => refreshLocalGraphsPanel(false));
  $("btn_silo_status").addEventListener("click", () => runSiloStatus(false));
  $("btn_silo_brief").addEventListener("click", runSiloTabBrief);
  $("btn_silo_serp").addEventListener("click", runSiloSerp);
  $("btn_silo_site_audit").addEventListener("click", runSiloSiteAudit);
  $("btn_silo_geo2027").addEventListener("click", runSiloGeo2027);
  $("btn_silo_content_pack").addEventListener("click", runSiloContentPack);
  $("btn_load_preloaded_batch").addEventListener("click", loadSelectedPreloadedBatch);
  $("btn_refresh_preloaded_batches").addEventListener("click", () => refreshPreloadedPacks(false));
  $("btn_load_preloaded_brief").addEventListener("click", loadSelectedPreloadedBrief);
  $("btn_load_handoff_map").addEventListener("click", runLoadHandoffMap);
  $("btn_download_handoff_zip").addEventListener("click", runDownloadHandoffZip);
  $("handoff_priority_filter").addEventListener("change", () => {
    if (state.lastHandoffMap) runLoadHandoffMap();
  });
  $("site_base_url").addEventListener("change", syncHandoffDomainFromSiteUrl);
  $("btn_silo_attach_brief").addEventListener("click", () => {
    if (state.lastSiloBrief && state.lastSiloBrief.research_brief_path) {
      attachSiloBriefToForm(state.lastSiloBrief);
      setStatus("Attached Search Silo research brief to the Article Brief form.");
    }
  });

  function hydrateFromQueryParams() {
    try {
      const search = (typeof window !== "undefined" && window.location && window.location.search) ? window.location.search : "";
      const hash = (typeof window !== "undefined" && window.location && window.location.hash) ? window.location.hash : "";
      if (!search && hash !== "#evidence_interview_workflow") return;
      const params = new URLSearchParams(search);
      const rawSiteUrl = String(params.get("site_url") || "").trim();
      const rawKeyword = String(params.get("keyword") || "").trim();

      let cleanSiteUrl = "";
      if (rawSiteUrl && !/[\\x00-\\x1f\\x7f]/.test(rawSiteUrl)) {
        const candidate = /^https?:\\/\\//i.test(rawSiteUrl) ? rawSiteUrl : ("https://" + rawSiteUrl);
        try {
          const parsed = new URL(candidate);
          if (parsed.protocol === "http:" || parsed.protocol === "https:") {
            cleanSiteUrl = parsed.href.replace(/\\/+$/, "");
          }
        } catch (_err) {
          cleanSiteUrl = "";
        }
      }

      if (cleanSiteUrl) {
        if ($("ev_site_url")) $("ev_site_url").value = cleanSiteUrl;
        if ($("site_base_url")) $("site_base_url").value = cleanSiteUrl;
        if ($("site_url")) $("site_url").value = cleanSiteUrl;
        if ($("discovery_domain_input")) $("discovery_domain_input").value = cleanSiteUrl;
      }
      if (rawKeyword && !/[\\x00-\\x1f\\x7f]/.test(rawKeyword)) {
        if ($("ev_keyword")) $("ev_keyword").value = rawKeyword;
        if ($("keyword")) $("keyword").value = rawKeyword;
      }

      if (cleanSiteUrl || rawKeyword || hash === "#evidence_interview_workflow") {
        const wfEl = $("evidence_interview_workflow");
        if (wfEl && typeof wfEl.scrollIntoView === "function") {
          wfEl.scrollIntoView({ behavior: "smooth", block: "start" });
        }
        if (cleanSiteUrl) {
          setStatus(
            "Pre-filled Evidence Interview from handoff query params (" +
            escHtml(cleanSiteUrl) +
            (rawKeyword ? " — " + escHtml(rawKeyword) : "") +
            ")."
          );
        }
      }
    } catch (_err) {
      // Non-fatal query param hydration fallback
    }
  }

  // Auto-populate Live Provider Status Bar, Local Config, Council Field Selector & 60-Column Spec Explorer
  populateCouncilFieldOptions();
  hydrateFromQueryParams();
  syncHandoffDomainFromSiteUrl();
  renderWaterfallTab();
  refreshProviderStatusBar(true);
  runLocalConfig(true);
  refreshLocalGraphsPanel(true);
  runSiloStatus(true);
  refreshPreloadedPacks(true);
})();
</script>
</body>
</html>
"""


def render_studio_html(api_base: str = "") -> str:
    """Render the zero-dependency Local PC Content Studio single-page HTML5 app.

    Args:
        api_base: Optional API origin prefix (e.g. ``"http://127.0.0.1:8088"``).
            When empty (default), API calls target the same origin serving ``/v2/studio``.

    Returns:
        Complete, self-contained dark-mode HTML5 document string with zero
        external CDN dependencies.
    """
    clean_base = (api_base or "").strip().rstrip("/")
    # Escape "</" so arbitrary strings can never break out of <script>.
    api_base_json = json.dumps(clean_base, allow_nan=False).replace("</", "<\\/")
    column_specs_json = json.dumps(_load_column_spec_catalog(), ensure_ascii=False, allow_nan=False).replace("</", "<\\/")
    options_html = "\n".join(
        f'            <option value="{value}">{label}</option>'
        for value, label in CONTENT_TYPE_PROFILES
    )
    safe_version = html.escape(STUDIO_VERSION, quote=True)
    return (
        _HTML_TEMPLATE.replace("__STUDIO_VERSION__", safe_version)
        .replace("__CONTENT_TYPE_OPTIONS__", options_html)
        .replace("__API_BASE_JSON__", api_base_json)
        .replace("__COLUMN_SPECS_JSON__", column_specs_json)
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Render or export the Local PC Content Studio HTML5 UI."
    )
    parser.add_argument(
        "--write-html",
        type=str,
        default="",
        help="Write the standalone studio HTML file to this path for offline inspection.",
    )
    parser.add_argument(
        "--api-base",
        type=str,
        default="",
        help="Optional API base URL to bake into the exported HTML (e.g. http://127.0.0.1:8088).",
    )
    args = parser.parse_args(argv)
    html_doc = render_studio_html(api_base=args.api_base)
    if args.write_html:
        out_path = Path(args.write_html)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(html_doc, encoding="utf-8")
        print(f"Wrote {len(html_doc)} bytes to {out_path}")
        return 0
    print(html_doc)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
