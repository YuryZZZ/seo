"""UI, XSS-safety, inline JS syntax, and endpoint-hook tests for dashboard.html (TASK-204).

Verifies:
1. `dashboard.html` contains strictly ZERO `innerHTML` (and zero `outerHTML` /
   `insertAdjacentHTML` / `document.write`) and renders dynamic content strictly
   with `createElement` / `textContent` / `replaceChildren`.
2. Inline `<script>` block passes `node --check` cleanly.
3. Blueprint Builder DOM IDs and endpoint hooks (`/api/v1/local/preload/costs-contracts`,
   `/api/v1/local/preload/costs-contracts/blueprint`, `/v2/generate-masterpiece`)
   and Live Runtime Profile card DOM IDs (`/api/v1/profile`) are present.
4. Both `src.main:app` and `src.api.main:app` serve `dashboard.html` with HTTP 200,
   preserved CSP & security headers, and live JSON schemas matching what the UI consumes.

Strictly offline/local (zero GCP, zero external network, zero paid APIs).
"""

from __future__ import annotations

import re
import shutil
import subprocess
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from src.api.main import app as api_app
from src.main import app as cli_app
from src.middleware_security import RateLimitingMiddleware

REPO_ROOT = Path(__file__).resolve().parents[1]
DASHBOARD_PATH = REPO_ROOT / "dashboard.html"

BOTH_APPS = [
    pytest.param(cli_app, id="src.main:app"),
    pytest.param(api_app, id="src.api.main:app"),
]


def _reset_rate_limiter(app: Any) -> None:
    cur = getattr(app, "middleware_stack", None)
    visited: set[int] = set()
    while cur is not None and id(cur) not in visited:
        visited.add(id(cur))
        if isinstance(cur, RateLimitingMiddleware):
            cur.clients.clear()
            return
        cur = getattr(cur, "app", None)


@pytest.fixture(autouse=True)
def _clean_rate_limit_buckets() -> Any:
    _reset_rate_limiter(cli_app)
    _reset_rate_limiter(api_app)
    yield
    _reset_rate_limiter(cli_app)
    _reset_rate_limiter(api_app)


class TestDashboardSafetyAndSyntax:
    def test_zero_unsafe_dom_sinks_and_safe_dom_apis_present(self) -> None:
        html = DASHBOARD_PATH.read_text(encoding="utf-8")
        assert "innerHTML" not in html
        assert "outerHTML" not in html
        assert "insertAdjacentHTML" not in html
        assert "document.write" not in html

        assert "document.createElement" in html
        assert "textContent" in html
        assert "replaceChildren" in html

    def test_inline_script_passes_node_syntax_check(self, tmp_path: Path) -> None:
        node_bin = shutil.which("node")
        assert node_bin is not None, "node binary is required to verify inline JS syntax"

        html = DASHBOARD_PATH.read_text(encoding="utf-8")
        scripts = re.findall(r"<script\b[^>]*>(.*?)</script>", html, flags=re.S | re.I)
        assert len(scripts) == 1, f"Expected 1 inline <script> block, found {len(scripts)}"

        js_file = tmp_path / "dashboard_inline.js"
        js_file.write_text(scripts[0], encoding="utf-8")
        proc = subprocess.run(
            [node_bin, "--check", str(js_file)],
            capture_output=True,
            text=True,
            timeout=15,
        )
        assert proc.returncode == 0, f"node --check failed:\n{proc.stderr}"


class TestDashboardBlueprintAndProfileHooks:
    def test_blueprint_builder_and_runtime_profile_dom_ids_and_endpoints(self) -> None:
        html = DASHBOARD_PATH.read_text(encoding="utf-8")

        # Live Runtime Profile card DOM IDs + endpoint
        for expected in (
            'id="runtime-profile-card"',
            'id="profile-status"',
            'id="btn-refresh-profile"',
            'id="cpu-val"',
            'id="mem-val"',
            'id="vms-val"',
            'id="thread-val"',
            'id="pid-val"',
            'id="psutil-val"',
            "/api/v1/profile",
        ):
            assert expected in html, f"Missing runtime profile hook: {expected}"

        # Costs & Contracts Blueprint Builder DOM IDs + endpoints
        for expected in (
            'id="blueprint-builder-card"',
            'id="bp-matrix-badge"',
            'id="bp-preload-status"',
            'id="blueprint-form"',
            'id="bp-clause-family"',
            'id="bp-page-type"',
            'id="bp-location"',
            'id="bp-own-domain"',
            'id="bp-generate-btn"',
            'id="bp-copy-payload-btn"',
            'id="bp-status"',
            'id="bp-result"',
            'id="bp-out-title"',
            'id="bp-out-h1"',
            'id="bp-out-keyword"',
            'id="bp-out-canonical"',
            'id="bp-out-word-count"',
            'id="bp-out-meta"',
            'id="bp-out-schemas"',
            'id="bp-out-sections"',
            'id="bp-out-links"',
            'id="bp-out-waterfall-payload"',
            "/api/v1/local/preload/costs-contracts",
            "/api/v1/local/preload/costs-contracts/blueprint",
            "/v2/generate-masterpiece",
        ):
            assert expected in html, f"Missing blueprint builder hook: {expected}"

    @pytest.mark.parametrize("target_app", BOTH_APPS)
    @pytest.mark.parametrize("path", ["/dashboard", "/dashboard.html"])
    def test_both_apps_serve_upgraded_dashboard_with_headers_and_live_data(
        self, target_app: Any, path: str
    ) -> None:
        with TestClient(target_app) as client:
            resp = client.get(path)
            assert resp.status_code == 200
            assert "text/html" in resp.headers.get("content-type", "")
            assert resp.headers.get("x-content-type-options") == "nosniff"
            assert resp.headers.get("x-frame-options") == "DENY"
            assert (
                "script-src 'self' 'unsafe-inline' https://cdn.jsdelivr.net"
                in resp.headers.get("content-security-policy", "")
            )
            assert 'id="blueprint-builder-card"' in resp.text
            assert 'id="runtime-profile-card"' in resp.text
            assert "innerHTML" not in resp.text

            # Live runtime profile schema matches dashboard JS expectations
            prof = client.get("/api/v1/profile")
            assert prof.status_code == 200
            prof_json = prof.json()
            for key in ("cpu_percent", "memory_rss_mb", "memory_vms_mb", "threads", "pid", "psutil_available"):
                assert key in prof_json

            # Preload + Blueprint round-trip matches dashboard JS expectations
            preload = client.get("/api/v1/local/preload/costs-contracts")
            assert preload.status_code == 200
            preload_json = preload.json()
            first_family = preload_json["clause_families"][0]["id"]
            first_page_type = preload_json["service_child_page_types"][0]

            bp = client.post(
                "/api/v1/local/preload/costs-contracts/blueprint",
                json={
                    "clause_family": first_family,
                    "page_type": first_page_type,
                    "location": "United Kingdom",
                    "own_domain": "local.example.co.uk",
                },
            )
            assert bp.status_code == 200
            bp_json = bp.json()
            assert bp_json["own_domain"] == "local.example.co.uk"
            for key in (
                "title",
                "h1",
                "target_keyword",
                "canonical_url",
                "target_word_count",
                "meta_description",
                "recommended_schema_types",
                "required_sections",
                "internal_links",
                "waterfall_payload_template",
            ):
                assert key in bp_json
            assert bp_json["waterfall_payload_template"]["endpoint"] == "/v2/generate-masterpiece"
