"""Tests for `scripts/local_run_offline_pipeline.py --handoff-file` (Cycle 7).

Verifies:
1. Valid HANDOFF case with empty `first_party_evidence: []` runs Stages 1-4 offline
   (`rc=0`), emits `pipeline_report.json` with `handoff_source`, copies `research_brief`
   cleanly into `handoff_case.json` + `brief.json`, preserves `first_party_evidence == []`,
   defaults `--site-url` to `user_input.site_url` or `https://{research_brief.own_domain}`,
   and passes Stage 4 bundle SHA-256 verification.
2. Valid HANDOFF case with real `owner_statement` items preserves them verbatim across
   Stage 1 (`handoff_case.json`) and Stage 2/3 (`article.md`, `article.html`).
3. Invalid inputs (missing keyword, non-finite `NaN`, path traversal `..`, missing
   file, invalid `first_party_evidence` / `raw_brief`, null bytes) exit cleanly with `2`.
4. Real read-only example `silo-app/imported/page-loft-conversion-leeds.json` (skipped if
   absent) executes Stages 1-4 cleanly without mutating the source file.

Zero GCP, zero external network, zero paid APIs.
"""

from __future__ import annotations

import copy
import hashlib
import json
import os
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
SCRIPT_PATH = REPO_ROOT / "scripts" / "local_run_offline_pipeline.py"
REAL_HANDOFF_EXAMPLE = REPO_ROOT / "silo-app" / "imported" / "page-loft-conversion-leeds.json"

CLOUD_AND_PAID_ENV_VARS: tuple[str, ...] = (
    "GCP_PROJECT",
    "GOOGLE_CLOUD_PROJECT",
    "PROJECT_ID",
    "VERTEX_PROJECT",
    "GOOGLE_APPLICATION_CREDENTIALS",
    "GCS_BRIEF_BUCKET",
    "GCS_BRIEF_UPLOAD",
    "WATERFALL_GCS_BUCKET",
    "OPENAI_API_KEY",
    "ANTHROPIC_API_KEY",
    "GEMINI_API_KEY",
    "SERPER_API_KEY",
    "SERPAPI_KEY",
    "LANGFUSE_SECRET_KEY",
    "LANGFUSE_PUBLIC_KEY",
    "STATELESS_LLM_PROXY_API_KEY",
    "STATELESS_LLM_PROXY_URL",
)


def _reject_non_finite_constant(token: str) -> Any:
    raise ValueError(f"Non-finite JSON constant: {token}")


def _strict_loads(text: str) -> Any:
    return json.loads(text, parse_constant=_reject_non_finite_constant)


def _offline_env() -> dict[str, str]:
    env = dict(os.environ)
    for var in CLOUD_AND_PAID_ENV_VARS:
        env.pop(var, None)
    env["SEO_LOCAL_OFFLINE"] = "1"
    env["WATERFALL_OFFLINE_LOCAL"] = "1"
    env["NO_PROXY"] = "127.0.0.1,localhost"
    return env


def _run_cli(*args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, str(SCRIPT_PATH), *args],
        cwd=str(REPO_ROOT),
        env=_offline_env(),
        capture_output=True,
        text=True,
        timeout=120,
    )


def _make_valid_handoff_payload(
    *,
    keyword: str = "commercial roof inspection leeds",
    own_domain: str = "north-roofing.example.invalid",
    site_url: str | None = None,
    first_party_evidence: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    user_input: dict[str, Any] = {
        "raw_brief": (
            f"Site: Commercial flat roofing contractors in West Yorkshire. "
            f"Page type: main_service_page. Main keyword: {keyword}. "
            "Topics: Drone roof surveys; Thermal moisture diagnostics; Repair options. "
            "Target outcome: book a survey. Market: United Kingdom, en. Areas: Leeds."
        ),
        "first_party_evidence": copy.deepcopy(first_party_evidence) if first_party_evidence is not None else [],
    }
    if site_url is not None:
        user_input["site_url"] = site_url

    return {
        "_meta": {
            "label": keyword,
            "created_at": "2027-01-01T17:11:38+00:00",
            "map_page": "commercial-roof-inspection-leeds",
            "priority": "high",
            "synthetic": False,
        },
        "user_input": user_input,
        "research_brief": {
            "keyword": keyword,
            "own_domain": own_domain,
            "country": "gb",
            "generated_at": "2027-01-01T17:11:38+00:00",
            "data_completeness": {
                "serp": True,
                "competitor_pages": True,
                "owned_metrics": False,
                "ai_citations": False,
            },
            "serp": {
                "engines": {
                    "brave": [
                        {
                            "position": 1,
                            "url": "https://competitor.example.invalid/roof-survey",
                            "domain": "competitor.example.invalid",
                            "title": "Commercial Roof Surveys Leeds",
                        }
                    ]
                },
                "people_also_ask": ["How much does a commercial roof survey cost?"],
                "related_searches": ["industrial roof inspection leeds"],
            },
            "own": {
                "positions": {},
                "ranking_url": None,
                "search_console": None,
                "ai_feature_clicks": None,
            },
            "competitors": [
                {
                    "domain": "competitor.example.invalid",
                    "best_position": 1,
                    "url": "https://competitor.example.invalid/roof-survey",
                    "word_count": 1420,
                    "h2_count": 8,
                    "schema_types": ["Service", "WebPage"],
                    "has_author": False,
                    "date_modified": "",
                }
            ],
            "benchmark": {
                "word_count": 1420.0,
                "h2_count": 8.0,
                "h3_count": 4.0,
                "images": 6.0,
                "internal_links": 12.0,
                "external_links": 2.0,
                "tables": 1.0,
                "lists": 5.0,
                "videos": 0.0,
                "common_schema_types": ["Service", "WebPage"],
                "share_with_author": 0.0,
                "share_with_dates": 0.0,
            },
            "gaps": [
                {
                    "issue": "not_ranking",
                    "detail": "own site absent from top 10 on every engine checked",
                }
            ],
            "ai_citations": {},
            "missing_data": [
                "no Search Console rows for this keyword",
                "no AI-feature Search Console rows for this keyword",
            ],
        },
    }


def _assert_bundle_sha256_valid(bundle_dir: Path) -> dict[str, Any]:
    manifest = _strict_loads((bundle_dir / "bundle_manifest.json").read_text(encoding="utf-8"))
    for entry in manifest["artifacts"]:
        artifact_path = bundle_dir / entry["relative_path"]
        assert artifact_path.is_file(), f"Missing bundled artifact: {artifact_path}"
        actual_sha = hashlib.sha256(artifact_path.read_bytes()).hexdigest()
        assert actual_sha == entry["sha256"]
    return manifest


def test_handoff_file_empty_evidence_runs_all_stages_and_verifies_bundle(tmp_path: Path) -> None:
    payload = _make_valid_handoff_payload(first_party_evidence=[])
    handoff_path = tmp_path / "page-commercial-roof-inspection-leeds.json"
    handoff_path.write_text(
        json.dumps(payload, indent=2, ensure_ascii=False, allow_nan=False),
        encoding="utf-8",
    )
    out_dir = tmp_path / "pipeline_handoff_empty"

    proc = _run_cli(
        "--handoff-file",
        str(handoff_path),
        "--output-dir",
        str(out_dir),
        "--no-doctor",
        "--json",
    )
    assert proc.returncode == 0, f"CLI failed (rc={proc.returncode}):\nSTDOUT: {proc.stdout}\nSTDERR: {proc.stderr}"

    report = _strict_loads(proc.stdout)
    assert report["ok"] is True
    assert report["status"] == "ok"
    assert report["zero_gcp"] is True
    assert report["zero_network"] is True
    assert report["zero_paid_apis"] is True
    assert report["keyword"] == "commercial roof inspection leeds"
    assert report["own_domain"] == "north-roofing.example.invalid"

    report_on_disk = _strict_loads((out_dir / "pipeline_report.json").read_text(encoding="utf-8"))
    assert "handoff_source" in report_on_disk
    hs = report_on_disk["handoff_source"]
    assert hs["filename"] == handoff_path.name
    assert hs["sha256"] == hashlib.sha256(handoff_path.read_bytes()).hexdigest()
    assert hs["site_url"] == "https://north-roofing.example.invalid"
    assert hs["map_page"] == "commercial-roof-inspection-leeds"
    assert hs["first_party_evidence_count"] == 0

    s1 = report["stages"]["stage1_search_silo_brief"]
    assert s1["ok"] is True
    assert s1["mode"] == "handoff_file"
    handoff_case_path = Path(s1["handoff_case_path"])
    brief_path = Path(s1["brief_path"])
    assert handoff_case_path.name == "handoff_case.json"
    assert brief_path.name == "brief.json"

    handoff_case = _strict_loads(handoff_case_path.read_text(encoding="utf-8"))
    brief_data = _strict_loads(brief_path.read_text(encoding="utf-8"))
    assert handoff_case["user_input"]["first_party_evidence"] == []
    assert handoff_case["research_brief"] == payload["research_brief"]
    assert brief_data == payload["research_brief"]

    # Ensure no synthetic evidence was invented
    assert not (out_dir / "stage2_waterfall" / "resolved_first_party_evidence.json").exists()
    assert report["stages"]["stage3_quality_and_audit"]["evidence_gate"]["evidence_items_used"] == 0

    s4 = report["stages"]["stage4_handoff_bundle"]
    assert s4["ok"] is True
    assert s4["verify_ok"] is True
    assert s4["failed_count"] == 0
    assert s4["verified_count"] == s4["artifact_count"]
    manifest = _assert_bundle_sha256_valid(Path(s4["bundle_dir"]))
    assert any(a["relative_path"].endswith("handoff_case.json") for a in manifest["artifacts"])


def test_handoff_file_uses_user_input_site_url_when_omitted(tmp_path: Path) -> None:
    expected_site_url = "https://north-roofing.example.invalid/services/roof-inspection"
    payload = _make_valid_handoff_payload(
        site_url=expected_site_url,
        first_party_evidence=[],
    )
    handoff_path = tmp_path / "page-with-site-url.json"
    handoff_path.write_text(
        json.dumps(payload, indent=2, ensure_ascii=False, allow_nan=False),
        encoding="utf-8",
    )
    out_dir = tmp_path / "pipeline_handoff_site_url"

    proc = _run_cli(
        "--handoff-file",
        str(handoff_path),
        "--output-dir",
        str(out_dir),
        "--no-doctor",
        "--json",
    )
    assert proc.returncode == 0, f"CLI failed:\nSTDOUT: {proc.stdout}\nSTDERR: {proc.stderr}"
    report = _strict_loads(proc.stdout)
    assert report["handoff_source"]["site_url"] == expected_site_url
    wf_summary = _strict_loads(Path(report["stages"]["stage2_waterfall_article"]["summary_json_path"]).read_text(encoding="utf-8"))
    assert expected_site_url in wf_summary.get("canonical_url", "") or wf_summary.get("site_base_url") == "https://north-roofing.example.invalid"


def test_handoff_file_with_owner_statement_items_preserves_verbatim(tmp_path: Path) -> None:
    owner_items = [
        {
            "type": "owner_statement",
            "statement": "Founded in 1998 in Leeds with 450 completed commercial roof surveys across West Yorkshire.",
            "source": "entered by the site owner in Search Silo",
        },
        {
            "type": "owner_statement",
            "statement": "Fixed-fee drone and thermal moisture inspections start at £495 + VAT with 48-hour CAD defect reports.",
            "source": "entered by the site owner in Search Silo",
        },
        {
            "type": "owner_statement",
            "statement": "NFRC and SafeContractor accredited roofing engineers hold £10M public liability cover.",
            "source": "entered by the site owner in Search Silo",
        },
    ]
    payload = _make_valid_handoff_payload(first_party_evidence=owner_items)
    handoff_path = tmp_path / "page-with-owner-evidence.json"
    handoff_path.write_text(
        json.dumps(payload, indent=2, ensure_ascii=False, allow_nan=False),
        encoding="utf-8",
    )
    out_dir = tmp_path / "pipeline_handoff_owner_evidence"

    proc = _run_cli(
        "--handoff-file",
        str(handoff_path),
        "--output-dir",
        str(out_dir),
        "--no-doctor",
        "--json",
    )
    assert proc.returncode == 0, f"CLI failed:\nSTDOUT: {proc.stdout}\nSTDERR: {proc.stderr}"

    report = _strict_loads(proc.stdout)
    assert report["ok"] is True
    assert report["handoff_source"]["first_party_evidence_count"] == 3

    handoff_case = _strict_loads(
        Path(report["stages"]["stage1_search_silo_brief"]["handoff_case_path"]).read_text(encoding="utf-8")
    )
    assert handoff_case["user_input"]["first_party_evidence"] == owner_items
    assert handoff_case["research_brief"] == payload["research_brief"]

    s2 = report["stages"]["stage2_waterfall_article"]
    article_md = Path(s2["article_md_path"]).read_text(encoding="utf-8")
    article_html = Path(s2["article_html_path"]).read_text(encoding="utf-8")
    for item in owner_items:
        assert item["statement"] in article_md
        assert item["statement"] in article_html
        assert item["source"] in article_md

    s3 = report["stages"]["stage3_quality_and_audit"]
    assert s3["evidence_gate"]["evidence_items_used"] == 3
    assert report["stages"]["stage4_handoff_bundle"]["verify_ok"] is True
    _assert_bundle_sha256_valid(Path(report["stages"]["stage4_handoff_bundle"]["bundle_dir"]))


def test_handoff_file_rejects_invalid_cases_with_exit_2(tmp_path: Path) -> None:
    # 1. Missing / empty research_brief.keyword
    missing_kw_payload = _make_valid_handoff_payload()
    missing_kw_payload["research_brief"]["keyword"] = "   "
    missing_kw_path = tmp_path / "missing_keyword.json"
    missing_kw_path.write_text(json.dumps(missing_kw_payload, allow_nan=False), encoding="utf-8")

    # 2. Missing raw_brief
    missing_brief_payload = _make_valid_handoff_payload()
    missing_brief_payload["user_input"]["raw_brief"] = ""
    missing_brief_path = tmp_path / "missing_raw_brief.json"
    missing_brief_path.write_text(json.dumps(missing_brief_payload, allow_nan=False), encoding="utf-8")

    # 3. Non-list first_party_evidence
    bad_ev_payload = _make_valid_handoff_payload()
    bad_ev_payload["user_input"]["first_party_evidence"] = {"statement": "not a list"}
    bad_ev_path = tmp_path / "bad_evidence_type.json"
    bad_ev_path.write_text(json.dumps(bad_ev_payload, allow_nan=False), encoding="utf-8")

    # 4. Non-finite NaN inside research_brief
    nan_text = json.dumps(_make_valid_handoff_payload(), allow_nan=False).replace("1420.0", "NaN")
    nan_path = tmp_path / "nan_handoff.json"
    nan_path.write_text(nan_text, encoding="utf-8")

    invalid_inputs = [
        str(missing_kw_path),
        str(missing_brief_path),
        str(bad_ev_path),
        str(nan_path),
        "../escape_handoff.json",
        str(tmp_path / "does_not_exist_handoff.json"),
    ]
    for idx, bad_handoff in enumerate(invalid_inputs):
        out_dir = tmp_path / f"invalid_out_{idx}"
        proc = _run_cli(
            "--handoff-file",
            bad_handoff,
            "--output-dir",
            str(out_dir),
            "--json",
        )
        assert proc.returncode == 2, f"Expected exit 2 for {bad_handoff}, got {proc.returncode}: {proc.stdout} {proc.stderr}"
        err = _strict_loads(proc.stdout)
        assert err["ok"] is False
        assert err["zero_gcp"] is True
        assert not out_dir.exists()


def test_handoff_file_rejects_null_byte_in_process(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    scripts_dir = str(REPO_ROOT / "scripts")
    if scripts_dir not in sys.path:
        sys.path.insert(0, scripts_dir)
    import local_run_offline_pipeline as pipeline_mod  # noqa: E402

    rc = pipeline_mod.main(
        ["--handoff-file", f"{tmp_path}\x00evil.json", "--output-dir", str(tmp_path / "out"), "--json"]
    )
    captured = capsys.readouterr()
    assert rc == 2
    err = _strict_loads(captured.out)
    assert err["ok"] is False
    assert err["zero_gcp"] is True


def test_real_silo_app_imported_loft_conversion_leeds_runs_cleanly_readonly(tmp_path: Path) -> None:
    if not REAL_HANDOFF_EXAMPLE.is_file():
        pytest.skip(f"Real example not present: {REAL_HANDOFF_EXAMPLE}")

    before_sha256 = hashlib.sha256(REAL_HANDOFF_EXAMPLE.read_bytes()).hexdigest()
    original_payload = _strict_loads(REAL_HANDOFF_EXAMPLE.read_text(encoding="utf-8"))
    out_dir = tmp_path / "real_loft_conversion_leeds"

    proc = _run_cli(
        "--handoff-file",
        str(REAL_HANDOFF_EXAMPLE),
        "--output-dir",
        str(out_dir),
        "--no-doctor",
        "--json",
    )
    assert proc.returncode == 0, f"CLI failed (rc={proc.returncode}):\nSTDOUT: {proc.stdout}\nSTDERR: {proc.stderr}"

    report = _strict_loads(proc.stdout)
    assert report["ok"] is True
    assert report["status"] == "ok"
    assert report["zero_gcp"] is True
    assert report["zero_network"] is True
    assert report["zero_paid_apis"] is True
    assert report["keyword"] == "loft conversion leeds"
    assert report["own_domain"] == "example-loft-and-garage-conversions.project"
    assert report["handoff_source"]["site_url"] == "https://example-loft-and-garage-conversions.project"
    assert report["handoff_source"]["first_party_evidence_count"] == 0

    s1 = report["stages"]["stage1_search_silo_brief"]
    handoff_case = _strict_loads(Path(s1["handoff_case_path"]).read_text(encoding="utf-8"))
    brief_data = _strict_loads(Path(s1["brief_path"]).read_text(encoding="utf-8"))
    assert handoff_case["user_input"]["first_party_evidence"] == []
    assert handoff_case["research_brief"] == original_payload["research_brief"]
    assert brief_data == original_payload["research_brief"]

    assert report["stages"]["stage2_waterfall_article"]["ok"] is True
    assert report["stages"]["stage3_quality_and_audit"]["ok"] is True
    assert report["stages"]["stage3_quality_and_audit"]["evidence_gate"]["evidence_items_used"] == 0

    s4 = report["stages"]["stage4_handoff_bundle"]
    assert s4["ok"] is True
    assert s4["verify_ok"] is True
    assert s4["failed_count"] == 0
    _assert_bundle_sha256_valid(Path(s4["bundle_dir"]))

    # Prove source file in silo-app/imported/ was strictly read-only
    after_sha256 = hashlib.sha256(REAL_HANDOFF_EXAMPLE.read_bytes()).hexdigest()
    assert after_sha256 == before_sha256
