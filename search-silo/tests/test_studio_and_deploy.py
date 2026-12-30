"""Static and functional verification tests for Studio HTML (S7, S14), deploy-leadenrich.ps1 (S6, S8, S11), and Langflow JSON (S12)."""
from __future__ import annotations

import ast
import json
import os
import re
import shutil
import subprocess
import tempfile
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from search_silo import api

ROOT = Path(__file__).resolve().parents[1]
STUDIO_HTML = ROOT / "search_silo" / "web" / "studio.html"
DEPLOY_PS1 = ROOT / "deploy-leadenrich.ps1"
FLOW_JSON = ROOT / "flows" / "search_silo_2027_content_flow.json"
SITES_EXAMPLE = ROOT / "sites.example.json"


def _run_deploy_dry_run(*args: str, env_overrides: dict[str, str] | None = None) -> subprocess.CompletedProcess[str]:
    ps_exe = shutil.which("pwsh") or shutil.which("powershell")
    if not ps_exe:
        pytest.skip("PowerShell executable not available on PATH")
    env = dict(os.environ)
    for var in (
        "GCP_PROJECT",
        "GCP_REGION",
        "CLOUD_SQL_INSTANCE",
        "VERTEX_PROJECT",
        "GCS_BRIEF_BUCKET",
        "LANGFLOW_URL",
        "STATELESS_LLM_PROXY_URL",
        "PUBLIC_BASE_URL",
        "DEFAULT_LANGFLOW_FLOW_ID",
        "VAULT_ENCRYPTION_KEY_SECRET",
        "ALLOWED_GOOGLE_EMAILS",
    ):
        env.pop(var, None)
    if env_overrides:
        env.update(env_overrides)
    env["POWERSHELL_UPDATECHECK"] = "Off"
    env["POWERSHELL_TELEMETRY_OPTOUT"] = "1"
    return subprocess.run(
        [ps_exe, "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-File", str(DEPLOY_PS1), *args],
        cwd=str(ROOT),
        env=env,
        stdin=subprocess.DEVNULL,
        capture_output=True,
        text=True,
        timeout=60,
    )


def test_studio_html_removes_inline_onclick_and_json_stringify_xss() -> None:
    html = STUDIO_HTML.read_text(encoding="utf-8")

    # S7: No inline event handlers anywhere, especially onclick='...JSON.stringify(...)'
    assert re.findall(r"\bon[a-z]+\s*=", html, flags=re.IGNORECASE) == []
    assert not re.search(r"onclick\s*=.*JSON\.stringify", html, flags=re.IGNORECASE)

    # Zero innerHTML / outerHTML / insertAdjacentHTML across studio.html (TASK-206)
    assert "innerHTML" not in html
    assert "outerHTML" not in html
    assert "insertAdjacentHTML" not in html

    # Delegated click listener + DOM dataset attributes for generate-page, export-brief, and connections actions
    assert '$("view-out").addEventListener("click"' in html
    assert 'action: "generate-page"' in html
    assert 'action: "export-brief"' in html
    assert "document.createElement" in html
    assert "replaceChildren" in html


def test_studio_html_uses_session_storage_and_preserves_controls() -> None:
    html = STUDIO_HTML.read_text(encoding="utf-8")

    # S14: Token storage uses sessionStorage (never localStorage.getItem / setItem) and clears on sign-out
    assert "localStorage.getItem" not in html
    assert "localStorage.setItem" not in html
    assert 'sessionStorage.getItem("silo_token")' in html
    assert 'sessionStorage.setItem("silo_token"' in html
    assert 'sessionStorage.removeItem("silo_token")' in html
    assert '$("logout-link").addEventListener("click"' in html

    # Required UI controls & model selector
    assert '<button id="btn-gmail-popup" class="sm ok-btn" type="button">Sign in with Google (Choose Any Email)</button>' in html
    assert "Sign in with Gmail (Popup)" not in html

    sel = re.search(r'<select\s+id="llm-model">(.*?)</select>', html, flags=re.DOTALL)
    assert sel is not None
    options = re.findall(r'<option\s+value="([^"]+)"', sel.group(1))
    assert options[0] == "gemini-4-carbon"
    assert "Top-Level Flagship Models" in sel.group(1)
    assert "Fast / Cheaper Flash &amp; Lite Models" in sel.group(1)
    assert "gemini-4-neon" in options
    assert "gemini-4-hydrogen" in options


def test_studio_html_served_over_http_and_valid_js_syntax() -> None:
    client = TestClient(api.app)
    resp = client.get("/")
    assert resp.status_code == 200
    assert 'id="btn-gmail-popup"' in resp.text
    assert 'id="llm-model"' in resp.text
    assert "onclick=" not in resp.text.lower()
    assert "localStorage.setItem" not in resp.text

    node_exe = shutil.which("node")
    if not node_exe:
        pytest.skip("Node.js not available on PATH")
    scripts = re.findall(r"<script>(.*?)</script>", resp.text, flags=re.DOTALL)
    assert len(scripts) == 1
    with tempfile.TemporaryDirectory() as tmp:
        js_file = Path(tmp) / "studio.js"
        js_file.write_text(scripts[0], encoding="utf-8")
        res = subprocess.run([node_exe, "--check", str(js_file)], capture_output=True, text=True)
        assert res.returncode == 0, res.stderr


def test_deploy_ps1_daily_sweep_queue_poll_and_vault_key() -> None:
    ps_text = DEPLOY_PS1.read_text(encoding="utf-8")

    # S11: Daily 06:00 UTC full sweep + separate 15-minute queue poll
    assert re.search(r'\[string\]\$Schedule\s*=\s*"0 6 \* \* \*"', ps_text)
    assert re.search(r'\[string\]\$QueuePollSchedule\s*=\s*"\*/15 \* \* \* \*"', ps_text)
    assert not re.search(r'\[string\]\$Schedule\s*=\s*"\*/15 \* \* \* \*"', ps_text)
    assert "search-silo-schedule" in ps_text
    assert "search-silo-queue-poll" in ps_text
    assert "--poll-queue" in ps_text

    # S6: VAULT_ENCRYPTION_KEY binds seo-silo-vault-key when present, separate from SESSION_SECRET_KEY / api-token
    assert "seo-silo-vault-key" in ps_text
    assert "VAULT_ENCRYPTION_KEY" in ps_text
    assert "SESSION_SECRET_KEY" in ps_text


def test_deploy_ps1_non_leadenrich_project_guard_functional() -> None:
    # Missing URLs/flow ID for a non-leadenrich project must fail fast (no silent fallback to leadenrich)
    fail_proc = _run_deploy_dry_run(
        "-Project", "isolated-seo-proj",
        "-SqlInstance", "isolated-pg",
        "-SitesConfig", str(SITES_EXAMPLE),
        "-DryRun",
    )
    assert fail_proc.returncode != 0
    combined = fail_proc.stdout + "\n" + fail_proc.stderr
    assert "isolated-seo-proj" in combined
    assert "-LangflowUrl" in combined

    # Explicit non-leadenrich URLs succeed and use isolated-seo-proj as VertexProject
    ok_proc = _run_deploy_dry_run(
        "-Project", "isolated-seo-proj",
        "-SqlInstance", "isolated-pg",
        "-SitesConfig", str(SITES_EXAMPLE),
        "-LangflowUrl", "https://langflow.isolated.example",
        "-FastapiLlmUrl", "https://llm.isolated.example/v1",
        "-PublicBaseUrl", "https://silo.isolated.example",
        "-DefaultLangflowFlowId", "aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee",
        "-DryRun",
    )
    assert ok_proc.returncode == 0, ok_proc.stderr
    assert "Vertex Project: isolated-seo-proj" in ok_proc.stdout
    assert "Schedule      : 0 6 * * *" in ok_proc.stdout
    assert "Queue Poll    : */15 * * * *" in ok_proc.stdout

    # leadenrich-a2b9d defaults VertexProject -> leadenrich-a2b9d (isolated from legalai-*)
    lead_proc = _run_deploy_dry_run(
        "-Project", "leadenrich-a2b9d",
        "-SqlInstance", "leadenrich-pg",
        "-SitesConfig", str(SITES_EXAMPLE),
        "-DryRun",
    )
    assert lead_proc.returncode == 0, lead_proc.stderr
    assert "Vertex Project: leadenrich-a2b9d" in lead_proc.stdout


def test_flow_json_valid_accurate_description_and_carbon_default() -> None:
    flow = json.loads(FLOW_JSON.read_text(encoding="utf-8"))
    assert flow["endpoint_name"] == "search-silo-2027-content"
    desc = flow["description"]
    assert "ChatInput" in desc
    assert "LanguageModelComponent" in desc
    assert "gemini-4-carbon" in desc
    assert "reads persisted site silo map" not in desc.lower()

    nodes = {n["id"]: n for n in flow["data"]["nodes"]}
    lm_tpl = nodes["LanguageModelComponent-FLeYF"]["data"]["node"]["template"]
    assert lm_tpl["model"]["value"][0]["name"] == "gemini-4-carbon"
    assert lm_tpl["model_name"]["value"] == "gemini-4-carbon"
    ast.parse(lm_tpl["code"]["value"])
