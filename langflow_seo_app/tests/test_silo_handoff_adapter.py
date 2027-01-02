"""Unit & integration tests for langflow_seo_app/silo_handoff_adapter.py."""
from __future__ import annotations

import ast
import json
import re
import sys
import zipfile
from pathlib import Path
from typing import Any

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from langflow_seo_app import silo_handoff_adapter as adapter
from langflow_seo_app.run_flows import _shims, run_all_flows
from langflow_seo_app.run_remote_langflow_chain import DEFAULT_BRIEF_TWEAKS

ADAPTER_PATH = REPO_ROOT / "langflow_seo_app" / "silo_handoff_adapter.py"
FLOW_01_PATH = REPO_ROOT / "langflow_seo_app" / "flows" / "01_preparation_intake_and_dna.json"


def _make_handoff_case(
    *,
    page_id: str = "services-loft-conversions",
    label: str = "Loft Conversions Specialist Hub",
    priority: str = "high",
    synthetic: bool = False,
    keyword: str = "loft conversions uk",
    own_domain: str = "acme-lofts.co.uk",
    country: str = "gb",
    generated_at: str = "2027-01-02T10:15:00+00:00",
    created_at: str = "2027-01-01T09:00:00+00:00",
    raw_brief: str | None = None,
    first_party_evidence: list[dict[str, Any]] | None = None,
    gaps: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    if raw_brief is None:
        raw_brief = (
            f"Site: Acme Lofts ({own_domain}) website serving UK homeowners. "
            "Page type: main_service_page. "
            f"Main keyword: {keyword}. "
            "Topics: Loft conversion structural planning; Permitted development limits; Building regulations Part L. "
            "Cover what ranking pages miss: Detailed structural timeline. "
            "Target outcome: Book a site survey with Acme Lofts. "
            "Market: United Kingdom, en."
        )
    return {
        "_meta": {
            "label": label,
            "created_at": created_at,
            "map_page": page_id,
            "priority": priority,
            "synthetic": synthetic,
        },
        "user_input": {
            "raw_brief": raw_brief,
            "first_party_evidence": first_party_evidence if first_party_evidence is not None else [],
        },
        "research_brief": {
            "schema_version": "4.8",
            "keyword": keyword,
            "own_domain": own_domain,
            "country": country,
            "generated_at": generated_at,
            "data_completeness": {
                "serp": True,
                "competitor_pages": False,
                "owned_metrics": False,
                "ai_citations": False,
            },
            "serp": {"engines": {}, "people_also_ask": [], "related_searches": []},
            "own": {"positions": {}, "ranking_url": None, "search_console": None, "ai_feature_clicks": None},
            "competitors": [],
            "benchmark": {},
            "gaps": gaps if gaps is not None else [],
            "ai_citations": {},
            "missing_data": [],
        },
    }


def _write_bundle_zip(zip_path: Path, cases: dict[str, dict[str, Any]], *, include_manifests: bool = True) -> None:
    with zipfile.ZipFile(zip_path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        if include_manifests:
            zf.writestr("handoff-map.json", json.dumps({"pages": list(cases.keys())}))
            zf.writestr("content_map.json", json.dumps({"pages": list(cases.keys())}))
            zf.writestr("manifest.json", json.dumps({"version": 1}))
        for pid, payload in cases.items():
            zf.writestr(f"page-{pid}.json", json.dumps(payload, indent=2))


def test_silo_handoff_adapter_is_100_percent_stdlib_only() -> None:
    code = ADAPTER_PATH.read_text(encoding="utf-8")
    tree = ast.parse(code)
    stdlib = sys.stdlib_module_names
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                root = alias.name.split(".")[0]
                assert root in stdlib, f"Non-stdlib import {alias.name!r} found"
        elif isinstance(node, ast.ImportFrom):
            assert node.level == 0, "Relative imports are disallowed"
            if node.module:
                root = node.module.split(".")[0]
                assert root in stdlib, f"Non-stdlib import-from {node.module!r} found"


def test_single_page_json_load_and_convert_to_12_default_brief_tweaks(tmp_path: Path) -> None:
    case = _make_handoff_case(
        page_id="services-loft-conversions",
        own_domain="costsandcontracts.co.uk",
        country="uk",
        generated_at="2027-02-14T08:30:00Z",
    )
    page_file = tmp_path / "page-services-loft-conversions.json"
    page_file.write_text(json.dumps(case), encoding="utf-8")

    listed = adapter.list_handoff_pages(page_file)
    assert listed == [
        {
            "member_name": "page-services-loft-conversions.json",
            "page_id": "services-loft-conversions",
            "label": "Loft Conversions Specialist Hub",
            "keyword": "loft conversions uk",
            "priority": "high",
            "synthetic": False,
        }
    ]

    loaded = adapter.load_silo_handoff(page_file)
    brief = adapter.convert_handoff_to_brief(loaded)

    assert set(brief.keys()) == set(DEFAULT_BRIEF_TWEAKS.keys())
    assert brief["webpage_kind"] == "main_service_page"
    assert brief["keyword"] == "loft conversions uk"
    assert brief["location"] == "United Kingdom"
    assert brief["site_base_url"] == "https://costsandcontracts.co.uk"
    assert brief["brand_name"] == "Acme Lofts"
    assert brief["site_description"] == "Acme Lofts website serving UK homeowners"
    assert "Loft conversion structural planning" in brief["topic"]
    assert brief["desired_outcome"] == "Book a site survey with Acme Lofts"
    assert brief["analysis_date"] == "2027-02-14"
    assert brief["include_faq_schema"] is True
    assert "form_action_url" not in brief
    assert "asset_manifest_json" not in brief


def test_optional_form_action_and_asset_manifest_included_only_when_non_empty() -> None:
    case = _make_handoff_case(
        own_domain="https://pulsemetrics.io/",
        raw_brief="Site: PulseMetrics B2B analytics. Page type: landing_page_sales. Main keyword: b2b analytics. Topics: Cohort retention; SQL sync. Market: US, en.",
        country="us",
        generated_at="",
        created_at="2027-03-05T12:00:00+00:00",
    )
    manifest = json.dumps({"L5-902-hero": {"url": "https://cdn.pulsemetrics.io/hero.webp", "alt_text": "Hero"}})
    brief = adapter.convert_handoff_to_brief(
        case,
        webpage_kind="landing_page_sales",
        brand_name="PulseMetrics",
        engagement_flow_rule="Free 14-day sandbox before any paid plan.",
        desired_outcome="Start a guided product trial",
        form_action_url="https://pulsemetrics.io/api/demo",
        asset_manifest_json=manifest,
    )
    assert set(brief.keys()) == set(DEFAULT_BRIEF_TWEAKS.keys()) | {"form_action_url", "asset_manifest_json"}
    assert brief["site_base_url"] == "https://pulsemetrics.io"
    assert brief["location"] == "United States"
    assert brief["brand_name"] == "PulseMetrics"
    assert brief["analysis_date"] == "2027-03-05"
    assert brief["desired_outcome"] == "Start a guided product trial"
    assert brief["engagement_flow_rule"] == "Free 14-day sandbox before any paid plan."
    assert brief["form_action_url"] == "https://pulsemetrics.io/api/demo"
    assert brief["asset_manifest_json"] == manifest

    with pytest.raises(ValueError, match="Invalid JSON for asset_manifest_json"):
        adapter.convert_handoff_to_brief(case, asset_manifest_json="{not-json")


def test_zip_bundle_list_pages_skips_manifests_and_selects_or_errors_cleanly(tmp_path: Path) -> None:
    c1 = _make_handoff_case(page_id="hub-page", label="Hub Page", keyword="uk loft conversions", priority="high")
    c2 = _make_handoff_case(page_id="dormer-spoke", label="Dormer Spoke", keyword="dormer loft conversion", priority="medium", synthetic=True)

    multi_zip = tmp_path / "handoff-bundle.zip"
    _write_bundle_zip(multi_zip, {"hub-page": c1, "dormer-spoke": c2}, include_manifests=True)

    pages = adapter.list_handoff_pages(multi_zip)
    assert len(pages) == 2
    assert {p["page_id"] for p in pages} == {"hub-page", "dormer-spoke"}
    assert all(p["member_name"].startswith("page-") for p in pages)

    with pytest.raises(ValueError, match="Ambiguous handoff bundle"):
        adapter.load_silo_handoff(multi_zip)

    with pytest.raises(ValueError, match="not found"):
        adapter.load_silo_handoff(multi_zip, page_id="missing-id")

    selected = adapter.load_silo_handoff(multi_zip, page_id="dormer-spoke")
    assert selected["research_brief"]["keyword"] == "dormer loft conversion"
    assert selected["_meta"]["synthetic"] is True

    single_zip = tmp_path / "single-bundle.zip"
    _write_bundle_zip(single_zip, {"hub-page": c1}, include_manifests=True)
    auto_selected = adapter.load_silo_handoff(single_zip)
    assert auto_selected["_meta"]["map_page"] == "hub-page"


def test_first_party_evidence_preserved_and_zero_fabricated_prices_urls_or_stats() -> None:
    case = _make_handoff_case(
        own_domain="northstar-engineering.co.uk",
        raw_brief=(
            "Site: Northstar Engineering website. "
            "Page type: main_service_page. "
            "Main keyword: structural steel inspections. "
            "Topics: Weld ultrasonic testing; Load certification. "
            "Market: United Kingdom, en."
        ),
        first_party_evidence=[
            {
                "type": "owner_statement",
                "statement": "All inspections are performed by UKAS-accredited engineers.",
                "source": "entered by the site owner in Search Silo",
            },
            {
                "type": "unverified_note",
                "statement": "Should be ignored because type is not owner_statement.",
                "source": "entered by the site owner in Search Silo",
            },
            {
                "type": "owner_statement",
                "statement": "Should be ignored because source is unverified.",
                "source": "scraped",
            },
        ],
        gaps=[
            {"issue": "not_ranking", "detail": "own site absent from top 10 on every engine checked"},
            {"issue": "schema_types_missing", "detail": ["Service", "FAQPage"]},
        ],
    )
    brief = adapter.convert_handoff_to_brief(case)
    src = brief["source_text"]

    assert "All inspections are performed by UKAS-accredited engineers." in src
    assert "Should be ignored" not in src
    assert "Observed SEO gaps:" in src
    assert "schema_types_missing: Service, FAQPage" in src

    assert brief["brand_name"] == "Northstar Engineering"
    assert brief["site_base_url"] == "https://northstar-engineering.co.uk"

    # Zero fabricated currency amounts, unstated percentages, or invented URLs
    combined = json.dumps(brief, ensure_ascii=False)
    assert not re.search(r"[£$€]\s*\d", combined)
    urls = re.findall(r"https?://[^\s\"']+", combined)
    assert urls == ["https://northstar-engineering.co.uk"]


def test_brief_validates_against_brief_intake_node_and_full_dry_run_flow(tmp_path: Path) -> None:
    case = _make_handoff_case(
        own_domain="acme-lofts.co.uk",
        first_party_evidence=[
            {
                "type": "owner_statement",
                "statement": "Structural steelwork calculations are signed off by in-house chartered engineers.",
                "source": "entered by the site owner in Search Silo",
            }
        ],
    )
    brief = adapter.convert_handoff_to_brief(case, webpage_kind="Main Service & Pricing Page")

    # 1) Direct BriefIntakeNode validation from Flow 01 JSON
    flow01 = json.loads(FLOW_01_PATH.read_text(encoding="utf-8"))
    intake_node = next(n for n in flow01["data"]["nodes"] if n["data"]["type"] == "BriefIntakeNode")
    code = intake_node["data"]["node"]["template"]["code"]["value"]
    with _shims():
        ns: dict[str, Any] = {}
        exec(compile(code, "<BriefIntakeNode>", "exec"), ns)
        inst = ns["BriefIntakeNode"]()
        for k, v in brief.items():
            setattr(inst, k, v)
        inst.cta_url = ""
        inst.enquiry_email = ""
        inst.form_action_url = brief.get("form_action_url", "")
        inst.asset_manifest_json = brief.get("asset_manifest_json", "")
        inst.dry_run = True
        res = inst.build_context()

    out_brief = res.data["brief"]
    assert out_brief["content_type_profile"] == "main_service_page"
    assert out_brief["main_keyword"] == "loft conversions uk"
    assert out_brief["site_base_url"] == "https://acme-lofts.co.uk"
    assert len(out_brief["topics"]) == 3
    assert "chartered engineers" in out_brief["source_text"]

    # 2) Full 10-flow dry-run compatibility check
    summary = run_all_flows(brief, tmp_path / "run", live=False)
    assert summary["columns_filled"] == 60
    assert summary["empty_columns"] == []
    assert summary["l6_502"]["publish_status"] == "AWAITING_HUMAN_REVIEW"


@pytest.mark.parametrize(
    "mutator, expected_err",
    [
        (lambda c: c.pop("_meta"), "missing required keys: _meta"),
        (lambda c: c.pop("user_input"), "missing required keys: user_input"),
        (lambda c: c.pop("research_brief"), "missing required keys: research_brief"),
        (lambda c: c["research_brief"].update({"keyword": "  "}), "research_brief.keyword"),
        (lambda c: c["research_brief"].update({"own_domain": ""}), "research_brief.own_domain"),
        (lambda c: c["user_input"].pop("raw_brief"), "user_input.raw_brief"),
    ],
)
def test_missing_required_keys_fail_clearly(mutator: Any, expected_err: str) -> None:
    case = _make_handoff_case()
    mutator(case)
    with pytest.raises(ValueError, match=expected_err):
        adapter.convert_handoff_to_brief(case)


def test_cli_list_pages_and_convert_output(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    c1 = _make_handoff_case(page_id="hub-one", keyword="commercial hvac maintenance")
    c2 = _make_handoff_case(page_id="spoke-two", keyword="chiller plant servicing")
    bundle = tmp_path / "handoff-bundle.zip"
    _write_bundle_zip(bundle, {"hub-one": c1, "spoke-two": c2})

    rc_list = adapter.main(["--input", str(bundle), "--list-pages", "--json"])
    assert rc_list == 0
    listed = json.loads(capsys.readouterr().out)
    assert listed["count"] == 2
    assert {p["page_id"] for p in listed["pages"]} == {"hub-one", "spoke-two"}

    out_brief_path = tmp_path / "out" / "brief.json"
    rc_conv = adapter.main([
        "--input", str(bundle),
        "--page-id", "spoke-two",
        "--webpage-kind", "main_service_page",
        "--brand-name", "Apex Facilities",
        "--output", str(out_brief_path),
        "--json",
    ])
    assert rc_conv == 0
    cli_brief = json.loads(capsys.readouterr().out)
    assert out_brief_path.is_file()
    assert json.loads(out_brief_path.read_text(encoding="utf-8")) == cli_brief
    assert cli_brief["keyword"] == "chiller plant servicing"
    assert cli_brief["brand_name"] == "Apex Facilities"

    rc_err = adapter.main(["--input", str(bundle), "--json"])
    assert rc_err == 1
    err_payload = json.loads(capsys.readouterr().out)
    assert err_payload["status"] == "error"
    assert "Ambiguous" in err_payload["error"]
