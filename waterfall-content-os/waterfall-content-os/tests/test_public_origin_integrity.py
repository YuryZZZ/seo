"""TASK-128: honest public-origin handling in publish manifests and assembled deliverables."""
from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path
from typing import Any

WATERFALL_ROOT = Path(__file__).resolve().parents[1]
SCRIPTS_DIR = WATERFALL_ROOT / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))


def _load(filename: str, module_name: str) -> Any:
    path = SCRIPTS_DIR / filename
    spec = importlib.util.spec_from_file_location(module_name, str(path))
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


ASSEMBLER = _load("assemble_masterpiece_deliverable.py", "wf2_public_origin_assembler")
RUNNER = _load("run_enterprise_waterfall_7stage.py", "wf2_public_origin_runner")

VALID_ORIGIN = "https://acme-heat.co.uk"
VALID_CANONICAL = f"{VALID_ORIGIN}/industrial-heat-pumps-uk"


def _minimal_state(**extra: Any) -> dict[str, Any]:
    state: dict[str, Any] = {
        "content_type": "main_service_page",
        "keyword": "industrial heat pumps",
        "location": "United Kingdom",
        "fields": {
            "L4-301": "Industrial Heat Pumps UK",
            "L4-302": "Verified industrial heat pump installs across the UK.",
            "L4-303": "industrial-heat-pumps-uk",
            "L4-901": "## Part 01: Overview\n\nIndustrial heat pumps cut bills by 40% over 12 months.",
            "L4-904": "## Part 04: Proof\n\nCommissioned 17 systems in 2025 with 99.2% uptime.",
            "L4-907": {"items": [{"question": "How long?", "answer": "Two weeks."}]},
        },
    }
    state.update(extra)
    return state


def _l6_502_output(fields: dict[str, Any]) -> dict[str, Any]:
    state = {
        "keyword": "industrial heat pumps",
        "location": "United Kingdom",
        "content_type": "main_service_page",
        "fields": fields,
    }
    out = RUNNER.execute_deterministic_tool_node(
        {"field_id": "L6-502", "field_name": "unified_publish_manifest"}, state
    )
    assert isinstance(out, dict)
    return out


BASE_L6_502_FIELDS = {
    "L4-301": "Industrial Heat Pumps UK",
    "L4-302": "Verified installs.",
    "L4-303": "industrial-heat-pumps-uk",
}


def test_missing_origin_omits_canonical_and_warns(monkeypatch) -> None:
    monkeypatch.delenv("SITE_BASE_URL", raising=False)
    compiled = ASSEMBLER.compile_deliverables(_minimal_state())
    summary = compiled["summary"]
    html = compiled["masterpiece_page_ssr_html"]
    md = compiled["masterpiece_page_md"]

    assert summary["canonical_url"] == ""
    assert 'rel="canonical"' not in html
    assert 'property="og:url"' not in html
    assert "example.com" not in html
    assert "example.com" not in md
    assert 'canonical_url: ""' in md
    assert any("canonical/og:url were omitted" in w for w in summary["warnings"])


def test_placeholder_and_invalid_origins_are_never_used(monkeypatch) -> None:
    monkeypatch.delenv("SITE_BASE_URL", raising=False)
    for bad in (
        "https://example.com",
        "https://www.example.com",
        "https://blog.example.org",
        "https://example.net/path",
        "https://user:pass@acme-heat.co.uk",
        "https://acme-heat.co.uk/?x=1",
        "https://acme-heat.co.uk/#frag",
        "not-a-url",
    ):
        compiled = ASSEMBLER.compile_deliverables(_minimal_state(site_base_url=bad))
        assert compiled["summary"]["canonical_url"] == "", bad
        assert "example.com" not in compiled["masterpiece_page_ssr_html"], bad
        assert 'rel="canonical"' not in compiled["masterpiece_page_ssr_html"], bad
        assert any("omitted" in w for w in compiled["summary"]["warnings"]), bad


def test_valid_origin_round_trips_to_canonical_og_markdown_and_jsonld(monkeypatch) -> None:
    monkeypatch.delenv("SITE_BASE_URL", raising=False)
    compiled = ASSEMBLER.compile_deliverables(_minimal_state(site_base_url=VALID_ORIGIN))
    summary = compiled["summary"]
    html = compiled["masterpiece_page_ssr_html"]
    md = compiled["masterpiece_page_md"]

    assert summary["canonical_url"] == VALID_CANONICAL
    assert f'<link rel="canonical" href="{VALID_CANONICAL}">' in html
    assert f'<meta property="og:url" content="{VALID_CANONICAL}">' in html
    assert f'canonical_url: "{VALID_CANONICAL}"' in md
    assert f'"@id": "{VALID_CANONICAL}#webpage"' in html
    audit = ASSEMBLER.audit_rendered_html_seo(html)
    assert audit["passed"], audit["issues"]
    assert audit["has_canonical"] is True
    assert audit["canonical_url_problem"] == ""


def test_contract_shaped_l1_007_value_is_used(monkeypatch) -> None:
    monkeypatch.delenv("SITE_BASE_URL", raising=False)
    state = _minimal_state()
    state["fields"]["L1-007"] = {
        "status": "OK",
        "missing": [],
        "value": "https://contract-site.co.uk",
    }
    resolved = ASSEMBLER.resolve_pipeline_state(state)
    assert resolved["site_base_url"] == "https://contract-site.co.uk"
    compiled = ASSEMBLER.compile_deliverables(state)
    assert compiled["summary"]["canonical_url"] == "https://contract-site.co.uk/industrial-heat-pumps-uk"


def test_audit_rejects_placeholder_canonical() -> None:
    html = (
        "<!doctype html><html><head><title>Heat Pumps</title>"
        '<meta name="description" content="Verified heat pump installs.">'
        '<link rel="canonical" href="https://example.com/heat-pumps">'
        '<meta property="og:title" content="Heat Pumps">'
        '<meta property="og:description" content="Verified heat pump installs.">'
        '<meta name="twitter:card" content="summary_large_image">'
        '<script type="application/ld+json">{"@context":"https://schema.org"}</script>'
        "</head><body><h1>Heat Pumps</h1><p>Verified installs.</p></body></html>"
    )
    audit = ASSEMBLER.audit_rendered_html_seo(html)
    assert audit["has_canonical"] is True
    assert audit["canonical_url_problem"] == "placeholder"
    assert audit["passed"] is False
    assert any("placeholder host" in issue for issue in audit["issues"])


def test_audit_rejects_missing_canonical() -> None:
    html = "<html><head><title>Heat Pumps</title></head><body><h1>Heat Pumps</h1></body></html>"
    audit = ASSEMBLER.audit_rendered_html_seo(html)
    assert audit["passed"] is False
    assert audit["has_canonical"] is False
    assert any("Missing <link rel='canonical'>" in issue for issue in audit["issues"])


def test_l6_502_manifest_omits_placeholder_origin() -> None:
    for extra in ({}, {"L1-007": "https://example.com"}, {"L1-007": "https://www.example.com"}):
        out = _l6_502_output({**BASE_L6_502_FIELDS, **extra})
        assert out["canonical_url"] == "", extra
        assert (out.get("open_graph") or {}).get("og:url", "") == "", extra
        assert "example.com" not in json.dumps(out), extra
        assert "unavailable public origin" in out["summary"], extra
        assert out["publish_status"] in ("AWAITING_HUMAN_REVIEW", "BLOCKED"), extra


def test_l6_502_manifest_emits_real_canonical() -> None:
    out = _l6_502_output({**BASE_L6_502_FIELDS, "L1-007": VALID_ORIGIN})
    assert out["canonical_url"] == VALID_CANONICAL
    assert (out.get("open_graph") or {}).get("og:url") == VALID_CANONICAL
    assert VALID_CANONICAL in out["summary"]

    shaped = _l6_502_output(
        {**BASE_L6_502_FIELDS, "L1-007": {"status": "OK", "missing": [], "value": VALID_ORIGIN}}
    )
    assert shaped["canonical_url"] == VALID_CANONICAL


def test_prepublish_summaries_do_not_insert_placeholder_origin() -> None:
    state = {
        "keyword": "industrial heat pumps",
        "location": "United Kingdom",
        "content_type": "main_service_page",
        "fields": {**BASE_L6_502_FIELDS},
    }
    for fid in ("L6-902", "L6-903"):
        out = RUNNER.execute_deterministic_tool_node({"field_id": fid, "field_name": fid}, state)
        assert "example.com" not in json.dumps(out), fid
        assert "site origin unavailable" in out["summary"], fid


def test_cms_import_pack_has_no_placeholder_jsonld_origin(monkeypatch) -> None:
    monkeypatch.delenv("SITE_BASE_URL", raising=False)
    pack = ASSEMBLER.compile_multi_cms_import_pack(_minimal_state())
    assert "example.com" not in json.dumps(pack)
    assert pack["payloads"]["nextjs_app_router"]["metadata"]["alternates"]["canonical"] == ""
