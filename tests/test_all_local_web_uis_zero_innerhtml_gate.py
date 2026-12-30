"""Cross-app 3-UI zero-innerHTML & JS syntax master regression gate (TASK-213).

Verifies across ALL 3 local web UIs in this repository:
  1. Root SEO/GEO Dashboard: `dashboard.html`
  2. Search Silo Studio:     `search-silo/search_silo/web/studio.html`
  3. Waterfall Local Studio: `waterfall-content-os/waterfall-content-os/scripts/local_studio_ui.py`

Invariants enforced:
  - Strictly zero `innerHTML`, `insertAdjacentHTML`, and `document.write(` across all 3 UIs.
  - Strictly zero `outerHTML` sink writes (`outerHTML =` / `outerHTML +=`) across all 3 UIs;
    zero `outerHTML` tokens at all in `dashboard.html` and `studio.html`, and in
    `local_studio_ui.py` only the single read-only `n.outerHTML` head-tag serializer fed
    into `.textContent`.
  - Safe DOM APIs (`createElement`, `textContent`, `replaceChildren`) are active in all 3 UIs.
  - Every inline `<script>` block extracted from all 3 rendered UIs passes `node --check` (exit 0).
  - Cross-app loopback navigation and handoff hooks (`8080` / `8081` / `8082`, Blueprint Builder,
    `/brief` JSON export, `STUDIO_VERSION`, `/v2/site-discovery`, `/v2/local-graphs`,
    `/v2/local-traces`, `/v2/published-artifacts/file`) remain intact.

Zero GCP, zero external network, zero paid APIs.
"""

from __future__ import annotations

import importlib.util
import re
import shutil
import subprocess
from pathlib import Path
from types import ModuleType

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
DASHBOARD_PATH = REPO_ROOT / "dashboard.html"
SEARCH_SILO_STUDIO_PATH = REPO_ROOT / "search-silo" / "search_silo" / "web" / "studio.html"
WATERFALL_STUDIO_PY_PATH = (
    REPO_ROOT
    / "waterfall-content-os"
    / "waterfall-content-os"
    / "scripts"
    / "local_studio_ui.py"
)

_SCRIPT_TAG_RE = re.compile(r"<script\b[^>]*>(.*?)</script>", flags=re.IGNORECASE | re.DOTALL)
_OUTER_HTML_ASSIGN_RE = re.compile(r"\bouterHTML\s*[+]?=")
_SEMVER_RE = re.compile(r"^\d+\.\d+\.\d+")


def _load_waterfall_studio_module() -> ModuleType:
    assert WATERFALL_STUDIO_PY_PATH.is_file(), f"Missing {WATERFALL_STUDIO_PY_PATH}"
    spec = importlib.util.spec_from_file_location("local_studio_ui_gate", WATERFALL_STUDIO_PY_PATH)
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _render_ui_surfaces() -> dict[str, str]:
    wf_mod = _load_waterfall_studio_module()
    wf_html = wf_mod.render_studio_html()
    assert isinstance(wf_html, str) and len(wf_html) > 10_000
    return {
        "dashboard.html": DASHBOARD_PATH.read_text(encoding="utf-8"),
        "search-silo/studio.html": SEARCH_SILO_STUDIO_PATH.read_text(encoding="utf-8"),
        "waterfall/local_studio_ui": wf_html,
    }


@pytest.fixture(scope="module")
def ui_surfaces() -> dict[str, str]:
    return _render_ui_surfaces()


@pytest.mark.parametrize(
    "ui_name",
    ["dashboard.html", "search-silo/studio.html", "waterfall/local_studio_ui"],
)
def test_zero_html_injection_sinks_across_all_three_local_uis(
    ui_surfaces: dict[str, str],
    ui_name: str,
) -> None:
    html = ui_surfaces[ui_name]

    for forbidden_sink in ("innerHTML", "insertAdjacentHTML", "document.write("):
        assert forbidden_sink not in html, f"Forbidden sink {forbidden_sink!r} found in {ui_name}"

    assert not _OUTER_HTML_ASSIGN_RE.search(html), f"Forbidden outerHTML write sink found in {ui_name}"

    if ui_name != "waterfall/local_studio_ui":
        assert "outerHTML" not in html, f"Unexpected outerHTML token found in {ui_name}"
    else:
        # Waterfall Studio source + rendered HTML must also have 0 forbidden sinks and at most
        # the single read-only head-node serializer fed into `.textContent`.
        wf_src = WATERFALL_STUDIO_PY_PATH.read_text(encoding="utf-8")
        for forbidden_sink in ("innerHTML", "insertAdjacentHTML", "document.write("):
            assert forbidden_sink not in wf_src, f"Forbidden sink {forbidden_sink!r} in local_studio_ui.py"
        assert not _OUTER_HTML_ASSIGN_RE.search(wf_src)

        outer_lines = [line.strip() for line in html.splitlines() if "outerHTML" in line]
        assert len(outer_lines) <= 1, f"Unexpected extra outerHTML occurrences: {outer_lines}"
        for line in outer_lines:
            assert ".textContent" in line and "n.outerHTML" in line, (
                f"outerHTML occurrence is not the read-only textContent serializer: {line}"
            )

    for safe_api in ("createElement", "textContent", "replaceChildren"):
        assert safe_api in html, f"Expected safe DOM API {safe_api!r} missing from {ui_name}"


@pytest.mark.parametrize(
    "ui_name",
    ["dashboard.html", "search-silo/studio.html", "waterfall/local_studio_ui"],
)
def test_inline_scripts_pass_node_syntax_check(
    ui_surfaces: dict[str, str],
    ui_name: str,
    tmp_path: Path,
) -> None:
    node_exe = shutil.which("node")
    if not node_exe:
        pytest.skip("node executable not available on PATH")

    html = ui_surfaces[ui_name]
    scripts = [block for block in _SCRIPT_TAG_RE.findall(html) if block.strip()]
    assert len(scripts) >= 1, f"No inline <script> blocks found in {ui_name}"

    safe_prefix = re.sub(r"[^a-zA-Z0-9_]+", "_", ui_name)
    for idx, js_body in enumerate(scripts):
        js_file = tmp_path / f"{safe_prefix}_script_{idx}.js"
        js_file.write_text(js_body, encoding="utf-8")
        proc = subprocess.run(
            [node_exe, "--check", str(js_file)],
            cwd=str(REPO_ROOT),
            capture_output=True,
            text=True,
            timeout=30,
        )
        assert proc.returncode == 0, (
            f"node --check failed for {ui_name} script[{idx}]:\n"
            f"STDOUT: {proc.stdout}\nSTDERR: {proc.stderr}"
        )


def test_cross_app_loopback_handoff_and_feature_hooks(ui_surfaces: dict[str, str]) -> None:
    # 1. Root SEO/GEO Dashboard (127.0.0.1:8080) -> Search Silo (8081), Waterfall (8082), Profile & Blueprint Builder
    dashboard_html = ui_surfaces["dashboard.html"]
    for token in (
        'id="link-search-silo"',
        "http://127.0.0.1:8081/",
        'id="link-waterfall-studio"',
        "http://127.0.0.1:8082/v2/studio",
        'id="runtime-profile-card"',
        "/api/v1/profile",
        'id="blueprint-builder-card"',
        'id="blueprint-form"',
        "/api/v1/local/preload/costs-contracts",
        "/api/v1/local/preload/costs-contracts/blueprint",
    ):
        assert token in dashboard_html, f"Missing expected dashboard hook: {token}"

    # 2. Search Silo Studio (127.0.0.1:8081) -> GET /brief export & Waterfall Studio (8082) handoff
    silo_html = ui_surfaces["search-silo/studio.html"]
    for token in (
        'id="waterfall-studio-link"',
        'id="btn-open-waterfall"',
        'id="btn-open-evidence-interview"',
        "buildEvidenceInterviewUrl",
        "#evidence_interview_workflow",
        "http://127.0.0.1:8082/v2/studio",
        "WATERFALL_STUDIO_URL",
        'id="brief-keyword"',
        'id="btn-export-brief"',
        "exportBriefJson",
        "/brief?own_domain=",
    ):
        assert token in silo_html, f"Missing expected Search Silo Studio hook: {token}"

    # 3. Waterfall Local Studio (127.0.0.1:8082) -> STUDIO_VERSION + local endpoints
    wf_mod = _load_waterfall_studio_module()
    studio_version = getattr(wf_mod, "STUDIO_VERSION", "")
    assert isinstance(studio_version, str) and _SEMVER_RE.match(studio_version), (
        f"Invalid STUDIO_VERSION: {studio_version!r}"
    )

    wf_html = ui_surfaces["waterfall/local_studio_ui"]
    for token in (
        studio_version,
        "/v2/site-discovery",
        "/v2/local-graphs",
        "/v2/local-traces",
        "/v2/local/traces",
        "/v2/published-artifacts/file",
        'id="local_graphs_panel"',
        'id="evidence_interview_workflow"',
        "hydrateFromQueryParams",
        "window.location.search",
    ):
        assert token in wf_html, f"Missing expected Waterfall Studio hook: {token}"
