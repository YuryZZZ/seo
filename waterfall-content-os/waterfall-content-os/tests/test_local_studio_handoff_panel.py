#!/usr/bin/env python3
"""Unit and JS behavioral tests for the Search Silo HANDOFF Map Browser panel in scripts/local_studio_ui.py."""

from __future__ import annotations

from html.parser import HTMLParser
import importlib.util
import json
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
import unittest

REPO_ROOT = Path(__file__).resolve().parent.parent
STUDIO_SCRIPT = REPO_ROOT / "scripts" / "local_studio_ui.py"

_SPEC = importlib.util.spec_from_file_location("local_studio_ui", str(STUDIO_SCRIPT))
assert _SPEC and _SPEC.loader
STUDIO_MOD = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(STUDIO_MOD)


class _HandoffPanelDOMInspector(HTMLParser):
    """Inspect rendered HTML5 for panel controls, table headers, and zero inline on*= handlers."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.ids: set[str] = set()
        self.select_options: dict[str, list[str]] = {}
        self._current_select: str | None = None
        self.inline_event_attrs: list[tuple[str, str]] = []
        self.buttons_missing_aria: list[str] = []
        self.button_aria_labels: dict[str, str] = {}
        self._in_handoff_table_head = False
        self._capture_th = False
        self._th_buf: list[str] = []
        self.handoff_table_headers: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        t = tag.lower()
        ad = {k.lower(): (v or "") for k, v in attrs}
        for attr_name in ad:
            if attr_name.startswith("on"):
                self.inline_event_attrs.append((t, attr_name))
        el_id = ad.get("id", "")
        if el_id:
            self.ids.add(el_id)
        if t == "button":
            aria = ad.get("aria-label", "").strip()
            if not aria:
                self.buttons_missing_aria.append(el_id or "button")
            elif el_id:
                self.button_aria_labels[el_id] = aria
        if t == "select":
            self._current_select = el_id or ad.get("name", "")
            if self._current_select:
                self.select_options.setdefault(self._current_select, [])
        elif t == "option" and self._current_select:
            self.select_options[self._current_select].append(ad.get("value", ""))
        elif t == "table" and el_id == "handoff_map_table":
            self._in_handoff_table_head = True
        elif t == "th" and self._in_handoff_table_head:
            self._capture_th = True
            self._th_buf = []

    def handle_data(self, data: str) -> None:
        if self._capture_th:
            self._th_buf.append(data)

    def handle_endtag(self, tag: str) -> None:
        t = tag.lower()
        if t == "select":
            self._current_select = None
        elif t == "th" and self._capture_th:
            self._capture_th = False
            self.handoff_table_headers.append("".join(self._th_buf).strip())
        elif t == "thead" and self._in_handoff_table_head:
            self._in_handoff_table_head = False


class TestLocalStudioHandoffPanel(unittest.TestCase):
    def setUp(self) -> None:
        self.html = STUDIO_MOD.render_studio_html()
        self.dom = _HandoffPanelDOMInspector()
        self.dom.feed(self.html)
        self.dom.close()

    def test_handoff_panel_controls_badges_and_table_headers(self) -> None:
        self.assertIn("Search Silo HANDOFF Map Browser", self.html)
        required_ids = (
            "handoff_map_panel",
            "handoff_status_badge",
            "btn_load_handoff_map",
            "btn_download_handoff_zip",
            "handoff_domain_input",
            "handoff_priority_filter",
            "handoff_summary_badges",
            "handoff_badge_total_pages",
            "handoff_badge_high",
            "handoff_badge_medium",
            "handoff_badge_low",
            "handoff_badge_valid_pages",
            "handoff_badge_problems_count",
            "handoff_evidence_notice",
            "handoff_map_table",
            "handoff_map_tbody",
        )
        for el_id in required_ids:
            self.assertIn(el_id, self.dom.ids, f"Missing Handoff panel element id={el_id!r}")

        self.assertEqual(
            self.dom.select_options.get("handoff_priority_filter"),
            ["all", "high", "medium", "low"],
        )
        self.assertEqual(
            self.dom.handoff_table_headers,
            ["page_id", "priority", "keyword", "serp_engines", "competitor_count", "valid", "Action"],
        )
        for label in ("Load Handoff Map", "Download All (ZIP)", "Load into Brief", "total_pages", "valid_pages", "handoff_problems_count"):
            self.assertIn(label, self.html, f"Missing Handoff panel label: {label!r}")
        self.assertEqual(
            self.dom.button_aria_labels.get("btn_download_handoff_zip"),
            "Download all Search Silo handoff files as a ZIP archive",
        )

    def test_handoff_routes_brief_mapping_and_empty_evidence_notice(self) -> None:
        for token in (
            "/v2/handoff/map?domain=",
            "/v2/handoff/page?domain=",
            "/v2/handoff/bundle.zip?domain=",
            "X-Handoff-Total-Pages",
            "URL.revokeObjectURL",
            "0 owner statements — proof left blank",
            "first_party_evidence",
            "researchBrief.keyword",
            "researchBrief.country",
            "userInput.site_url",
            "userInput.raw_brief",
            "if (!res.ok)",
        ):
            self.assertIn(token, self.html, f"Missing Handoff wiring token: {token!r}")

    def test_zero_inline_event_handlers_and_xss_safe_handoff_js(self) -> None:
        self.assertEqual(
            self.dom.inline_event_attrs,
            [],
            f"Found forbidden inline on*= attributes: {self.dom.inline_event_attrs}",
        )
        self.assertEqual(
            self.dom.buttons_missing_aria,
            [],
            f"Found buttons missing aria-label: {self.dom.buttons_missing_aria}",
        )
        for fn_name in (
            "function extractHandoffHost",
            "function syncHandoffDomainFromSiteUrl",
            "function resolveHandoffDomain",
            "function isHandoffPageValid",
            "function renderHandoffSummaryBadges",
            "function renderHandoffEvidenceNotice",
            "function formatSerpEngines",
            "function renderHandoffMapTable",
            "async function runLoadHandoffMap",
            "async function runLoadHandoffPage",
            "async function runDownloadHandoffZip",
        ):
            start = self.html.find(fn_name)
            self.assertNotEqual(start, -1, f"Missing Handoff JS function: {fn_name}")
            next_async = self.html.find("\n  async function ", start + len(fn_name))
            next_sync = self.html.find("\n  function ", start + len(fn_name))
            bounds = [i for i in (next_async, next_sync) if i != -1]
            end = min(bounds) if bounds else len(self.html)
            body = self.html[start:end]
            for forbidden in ("innerHTML", "insertAdjacentHTML", "document.write("):
                self.assertNotIn(forbidden, body, f"{fn_name} must never use {forbidden}")
            if fn_name in ("async function runLoadHandoffMap", "async function runLoadHandoffPage", "async function runDownloadHandoffZip"):
                self.assertIn("try {", body)
                self.assertIn("catch (err)", body)
                self.assertIn("finally {", body)
            if fn_name == "async function runDownloadHandoffZip":
                ok_idx = body.find("if (!res.ok)")
                blob_idx = body.find("res.blob()")
                finally_idx = body.find("finally {")
                revoke_idx = body.find("URL.revokeObjectURL")
                self.assertNotEqual(ok_idx, -1)
                self.assertNotEqual(blob_idx, -1)
                self.assertLess(ok_idx, blob_idx, "res.ok check must precede res.blob()")
                self.assertGreater(revoke_idx, finally_idx, "URL.revokeObjectURL cleanup must run in finally")

    def test_handoff_browser_js_execution_behavior(self) -> None:
        node_bin = shutil.which("node")
        if not node_bin:
            self.skipTest("node binary not available for behavioral JS smoke test")

        scripts = re.findall(r"<script\b[^>]*>(.*?)</script>", self.html, flags=re.DOTALL | re.IGNORECASE)
        self.assertGreaterEqual(len(scripts), 1)
        studio_js = "\n;\n".join(scripts)

        harness_js = """
const assert = require("node:assert/strict");
const elements = new Map();

function makeEl(tag, id) {
  const listeners = {};
  const attrs = {};
  const el = {
    tagName: String(tag || "div").toUpperCase(),
    id: id || "",
    value: "",
    checked: false,
    disabled: false,
    className: "",
    textContent: "",
    style: {},
    children: [],
    listeners,
    attrs,
    classList: {
      _set: new Set(),
      toggle(cls, force) {
        if (force === undefined) {
          if (this._set.has(cls)) this._set.delete(cls);
          else this._set.add(cls);
        } else if (force) {
          this._set.add(cls);
        } else {
          this._set.delete(cls);
        }
      }
    },
    setAttribute(k, v) {
      if (String(k).toLowerCase().startsWith("on")) {
        throw new Error("Forbidden inline handler attribute: " + k);
      }
      attrs[k] = String(v);
    },
    getAttribute(k) { return attrs[k] !== undefined ? attrs[k] : null; },
    addEventListener(ev, fn) {
      if (!listeners[ev]) listeners[ev] = [];
      listeners[ev].push(fn);
    },
    appendChild(child) {
      this.children.push(child);
      return child;
    },
    append(...nodes) {
      for (const n of nodes) this.children.push(n);
    },
    replaceChildren(...nodes) {
      this.children = nodes.slice();
      if (nodes.length === 1 && typeof nodes[0].textContent === "string" && nodes[0].tagName === "#TEXT") {
        this.textContent = nodes[0].textContent;
      } else {
        this.textContent = nodes.map((n) => n && n.textContent ? n.textContent : "").join("");
      }
    },
    remove() {},
    scrollIntoView() {},
    click() {
      if (el.tagName === "A") {
        downloadedAnchors.push({ href: el.href || "", download: el.download || "" });
      }
    }
  };
  if (id) elements.set(id, el);
  return el;
}

const downloadedAnchors = [];
const createdObjectUrls = [];
const revokedObjectUrls = [];
globalThis.URL = class MockURL extends URL {
  static createObjectURL(blob) {
    const u = "blob:handoff-" + String(createdObjectUrls.length + 1) + "-" + String((blob && blob.size) || 0);
    createdObjectUrls.push(u);
    return u;
  }
  static revokeObjectURL(u) {
    revokedObjectUrls.push(u);
  }
};

const allIds = __ALL_IDS_JSON__;
for (const id of allIds) makeEl("div", id);
elements.get("content_type_profile").value = "informational_blog";
elements.get("handoff_priority_filter").value = "all";
elements.get("site_base_url").value = "https://www.example-site.org/services";

globalThis.window = { location: { search: "", hash: "" } };
globalThis.document = {
  body: makeEl("body", "__body"),
  getElementById(id) { return elements.get(id) || null; },
  querySelectorAll() { return []; },
  createElement(tag) { return makeEl(tag, ""); },
  createTextNode(txt) { return { tagName: "#TEXT", textContent: String(txt || "") }; },
  createDocumentFragment() {
    const frag = { children: [], appendChild(c) { this.children.push(c); return c; } };
    Object.defineProperty(frag, "textContent", {
      get() { return this.children.map((c) => c.textContent || "").join(""); }
    });
    return frag;
  }
};

const fetchCalls = [];
const blobCalls = [];
let mockFailNext = false;
const samplePagePayload = {
  _meta: { map_page: "page-alpha", priority: "high" },
  user_input: {
    site_url: "https://www.example-site.org/alpha-guide",
    raw_brief: "Site: Example Knowledge Hub. Main keyword: alpha telemetry setup. Topics: Setup; Checks.",
    first_party_evidence: []
  },
  research_brief: {
    keyword: "alpha telemetry setup",
    own_domain: "example-site.org",
    country: "gb"
  }
};

globalThis.fetch = async (url) => {
  fetchCalls.push(String(url));
  if (mockFailNext) {
    mockFailNext = false;
    return {
      ok: false,
      status: 502,
      async text() { return JSON.stringify({ status: "error", error: "Upstream unavailable" }); },
      async blob() {
        blobCalls.push(String(url));
        throw new Error("res.blob() must not be called when res.ok is false");
      }
    };
  }
  if (String(url).startsWith("/v2/handoff/bundle.zip")) {
    return {
      ok: true,
      status: 200,
      headers: {
        get(name) {
          return String(name || "").toLowerCase() === "x-handoff-total-pages" ? "12" : null;
        }
      },
      async blob() {
        blobCalls.push(String(url));
        return { size: 128, type: "application/zip" };
      }
    };
  }
  if (String(url).startsWith("/v2/handoff/map")) {
    return {
      ok: true,
      status: 200,
      async text() {
        return JSON.stringify({
          site: "www.example-site.org",
          total_pages: 2,
          valid_pages: 1,
          handoff_problems_count: 1,
          counts: { pages: 2, high: 1, medium: 1, low: 0 },
          pages: [
            {
              page_id: "page-alpha",
              priority: "high",
              keyword: "alpha telemetry setup",
              serp_engines: ["brave", "google"],
              competitor_count: 4,
              valid: true
            },
            {
              page_id: "page-beta",
              priority: "medium",
              keyword: "beta calibration",
              serp_engines: ["brave"],
              competitor_count: 2,
              valid: false
            }
          ],
          handoff_problems: { "page-beta": ["missing benchmark"] }
        });
      }
    };
  }
  if (String(url).startsWith("/v2/handoff/page")) {
    return {
      ok: true,
      status: 200,
      async text() { return JSON.stringify(samplePagePayload); }
    };
  }
  return { ok: true, status: 200, async text() { return JSON.stringify({}); } };
};

__STUDIO_JS__

(async () => {
  // 1. Domain defaulted from Site Base URL host on startup
  assert.equal(elements.get("handoff_domain_input").value, "www.example-site.org");

  // 2. Load Handoff Map
  const loadMapBtn = elements.get("btn_load_handoff_map");
  await loadMapBtn.listeners.click[0]();
  assert.ok(fetchCalls.includes("/v2/handoff/map?domain=www.example-site.org"));
  assert.equal(elements.get("handoff_badge_total_pages").textContent, "total_pages: 2");
  assert.equal(elements.get("handoff_badge_high").textContent, "high: 1");
  assert.equal(elements.get("handoff_badge_medium").textContent, "medium: 1");
  assert.equal(elements.get("handoff_badge_low").textContent, "low: 0");
  assert.equal(elements.get("handoff_badge_valid_pages").textContent, "valid_pages: 1");
  assert.equal(elements.get("handoff_badge_problems_count").textContent, "handoff_problems_count: 1");

  const rows = elements.get("handoff_map_tbody").children;
  assert.equal(rows.length, 2);
  const firstRowBtn = rows[0].children[6].children[0];
  assert.equal(firstRowBtn.textContent, "Load into Brief");
  assert.equal(firstRowBtn.getAttribute("aria-label"), "Load page-alpha into Brief");

  // 3. Priority filter sends ?priority=high
  elements.get("handoff_priority_filter").value = "high";
  await elements.get("handoff_priority_filter").listeners.change[0]();
  assert.ok(fetchCalls.includes("/v2/handoff/map?domain=www.example-site.org&priority=high"));

  // 4. Per-row Load into Brief fetches /v2/handoff/page and populates brief inputs
  await firstRowBtn.listeners.click[0]();
  assert.ok(fetchCalls.includes("/v2/handoff/page?domain=www.example-site.org&page_id=page-alpha"));
  assert.equal(elements.get("keyword").value, "alpha telemetry setup");
  assert.equal(elements.get("location").value, "gb");
  assert.equal(elements.get("site_base_url").value, "https://www.example-site.org/alpha-guide");
  assert.equal(
    elements.get("page_topics_and_outcome").value,
    "Site: Example Knowledge Hub. Main keyword: alpha telemetry setup. Topics: Setup; Checks."
  );
  assert.deepEqual(samplePagePayload.user_input.first_party_evidence, []);
  assert.ok(elements.get("handoff_evidence_notice").textContent.includes("0 owner statements — proof left blank"));
  assert.equal(firstRowBtn.disabled, false);

  // 5. Non-200 res.ok check surfaces error and re-enables button in finally
  mockFailNext = true;
  await loadMapBtn.listeners.click[0]();
  assert.equal(loadMapBtn.disabled, false);
  assert.equal(elements.get("handoff_status_badge").textContent, "Handoff Map: error");

  // 6. Download All (ZIP) fetches /v2/handoff/bundle.zip, reads X-Handoff-Total-Pages, downloads & revokes URL
  const dlZipBtn = elements.get("btn_download_handoff_zip");
  await dlZipBtn.listeners.click[0]();
  assert.ok(fetchCalls.includes("/v2/handoff/bundle.zip?domain=www.example-site.org"));
  assert.equal(blobCalls.length, 1);
  assert.equal(downloadedAnchors.length, 1);
  assert.equal(downloadedAnchors[0].download, "handoff-www.example-site.org.zip");
  assert.deepEqual(revokedObjectUrls, createdObjectUrls);
  assert.equal(elements.get("handoff_status_badge").textContent, "Handoff ZIP: downloaded (12 pages)");
  assert.equal(dlZipBtn.disabled, false);

  // 7. Download All (ZIP) checks res.ok before res.blob() on error and reports via textContent
  mockFailNext = true;
  await dlZipBtn.listeners.click[0]();
  assert.equal(blobCalls.length, 1);
  assert.equal(dlZipBtn.disabled, false);
  assert.ok(elements.get("handoff_status_badge").textContent.includes("Handoff ZIP: error (Upstream unavailable)"));
})();
"""
        full_script = (
            harness_js.replace("__ALL_IDS_JSON__", json.dumps(sorted(self.dom.ids)))
            .replace("__STUDIO_JS__", studio_js)
        )
        with tempfile.TemporaryDirectory() as tmpdir:
            js_file = Path(tmpdir) / "handoff_panel_test.js"
            js_file.write_text(full_script, encoding="utf-8")
            proc = subprocess.run(
                [node_bin, str(js_file)],
                capture_output=True,
                text=True,
                timeout=15,
            )
            self.assertEqual(
                proc.returncode,
                0,
                f"Node behavioral test failed:\nSTDOUT:\n{proc.stdout}\nSTDERR:\n{proc.stderr}",
            )


if __name__ == "__main__":
    unittest.main()
