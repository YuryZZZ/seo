"""Full 4-stage offline local PC pipeline end-to-end test (TASK-259).

Exercises the complete zero-GCP, zero-network local SEO/GEO workflow inside an
isolated `tmp_path` without mutating any repository state:

  Stage 1 — Search Silo offline brief creation & export (isolated temp SQLite DB)
  Stage 2 — Waterfall Content OS v2 local offline article generation (`--dry-run`)
  Stage 3 — Root SEO/GEO offline API validation (`TestClient` on `src.api.main:app`)
  Stage 4 — `scripts/local_export_bundle.py` packaging (`--brief`, `--article`,
            `--audit`, `--extra`, `--include-doctor`) + `--verify --json` SHA-256
            integrity check (and tamper detection)

Zero GCP, zero external network, zero paid APIs.
"""

from __future__ import annotations

import hashlib
import json
import os
import subprocess
import sys
from pathlib import Path
from typing import Any

from fastapi.testclient import TestClient

REPO_ROOT = Path(__file__).resolve().parents[1]
SEARCH_SILO_DIR = REPO_ROOT / "search-silo"
WATERFALL_GENERATE_CLI = (
    REPO_ROOT
    / "waterfall-content-os"
    / "waterfall-content-os"
    / "scripts"
    / "local_generate_article.py"
)
EXPORT_BUNDLE_CLI = REPO_ROOT / "scripts" / "local_export_bundle.py"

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
    raise ValueError(f"Non-finite JSON constant in pipeline output: {token}")


def _strict_loads(text: str) -> Any:
    return json.loads(text, parse_constant=_reject_non_finite_constant)


def _offline_subprocess_env() -> dict[str, str]:
    env = dict(os.environ)
    for var in CLOUD_AND_PAID_ENV_VARS:
        env.pop(var, None)
    env["SEO_LOCAL_OFFLINE"] = "1"
    env["WATERFALL_OFFLINE_LOCAL"] = "1"
    env["NO_PROXY"] = "127.0.0.1,localhost"
    return env


def test_full_four_stage_offline_local_pipeline_end_to_end(
    tmp_path: Path,
    monkeypatch: Any,
) -> None:
    # Ensure zero cloud/paid env vars leak into in-process stages either.
    for var in CLOUD_AND_PAID_ENV_VARS:
        monkeypatch.delenv(var, raising=False)

    if str(SEARCH_SILO_DIR) not in sys.path:
        sys.path.insert(0, str(SEARCH_SILO_DIR))

    from search_silo.export_brief import export_briefs
    from search_silo.models import SerpItem, SerpResponse
    from search_silo.store import Store
    from src.api.main import app as api_app

    own_domain = "example.invalid"
    target_keyword = "construction contract variations"

    # ------------------------------------------------------------------
    # Stage 1: Search Silo offline brief creation & export (temp SQLite)
    # ------------------------------------------------------------------
    silo_dir = tmp_path / "stage1_search_silo"
    silo_dir.mkdir(parents=True, exist_ok=True)
    db_path = silo_dir / "silo.db"
    briefs_dir = silo_dir / "briefs"

    store = Store(str(db_path))
    try:
        store.save_serp(
            SerpResponse(
                engine="google",
                provider="synthetic_offline",
                query=target_keyword,
                status="ok",
                items=[
                    SerpItem(
                        position=1,
                        title="JCT & NEC Construction Contract Variations Guide",
                        url="https://rival-law.example.invalid/contract-variations",
                        snippet="Practical guide to valuing contract variations and notice clauses.",
                    ),
                    SerpItem(
                        position=2,
                        title="How to Manage Construction Variations Without Disputes",
                        url=f"https://{own_domain}/construction-contract-variations",
                        snippet="Step-by-step variation valuation, time-bar notices, and record keeping.",
                    ),
                ],
                extras={
                    "synthetic_demo": True,
                    "people_also_ask": [
                        "What is a variation under a JCT construction contract?",
                        "How are NEC4 compensation events valued?",
                    ],
                },
            ),
            country="gb",
            site_domain=own_domain,
        )
        export_result = export_briefs(
            store,
            own_domain=own_domain,
            out_dir=str(briefs_dir),
            country="gb",
            site_domain=own_domain,
        )
    finally:
        store.close()

    assert export_result["briefs"] == 1
    brief_path = briefs_dir / "construction-contract-variations.json"
    index_path = briefs_dir / "index.json"
    assert brief_path.is_file()
    assert index_path.is_file()

    brief_data = _strict_loads(brief_path.read_text(encoding="utf-8"))
    index_data = _strict_loads(index_path.read_text(encoding="utf-8"))
    assert brief_data["keyword"] == target_keyword
    assert brief_data["data_completeness"]["serp"] is True
    assert index_data[0]["gcs_uploaded"] is False

    # ------------------------------------------------------------------
    # Stage 2: Waterfall local offline article generation (--dry-run)
    # ------------------------------------------------------------------
    wf_out_dir = tmp_path / "stage2_waterfall_article"
    wf_proc = subprocess.run(
        [
            sys.executable,
            str(WATERFALL_GENERATE_CLI),
            "--keyword",
            brief_data["keyword"],
            "--location",
            "United Kingdom",
            "--site-base-url",
            f"https://{own_domain}",
            "--site-description",
            "Offline commercial quantity surveying & contract advisory test site.",
            "--topics-outcome",
            "JCT variations, NEC4 compensation events | Outcome: Request a variation audit",
            "--archetype",
            "informational_blog",
            "--cms-target",
            "nextjs",
            "--output-dir",
            str(wf_out_dir),
            "--dry-run",
        ],
        cwd=str(REPO_ROOT),
        env=_offline_subprocess_env(),
        capture_output=True,
        text=True,
        timeout=90,
    )
    assert wf_proc.returncode == 0, (
        f"Waterfall local_generate_article failed (rc={wf_proc.returncode}):\n"
        f"STDOUT: {wf_proc.stdout}\nSTDERR: {wf_proc.stderr}"
    )

    article_md_path = wf_out_dir / "article.md"
    article_html_path = wf_out_dir / "article.html"
    wf_summary_path = wf_out_dir / "summary.json"
    wf_audit_path = wf_out_dir / "audit_and_score.json"

    for expected_file in (
        article_md_path,
        article_html_path,
        wf_summary_path,
        wf_audit_path,
        wf_out_dir / "seo_head.json",
        wf_out_dir / "schema_graph.json",
        wf_out_dir / "deliverable_bundle.json",
    ):
        assert expected_file.is_file(), f"Missing Waterfall deliverable: {expected_file}"

    article_md = article_md_path.read_text(encoding="utf-8")
    article_html = article_html_path.read_text(encoding="utf-8")
    wf_summary = _strict_loads(wf_summary_path.read_text(encoding="utf-8"))
    assert len(article_md.split()) >= 100
    assert "<html" in article_html.lower()
    assert wf_summary.get("status") == "PASS"
    assert wf_summary.get("dry_run") is True
    assert wf_summary["metrics"]["markdown_words"] > 0
    assert wf_summary["metrics"]["html_word_count"] > 0
    assert wf_summary["metrics"]["fields_generated"] >= 30

    # ------------------------------------------------------------------
    # Stage 3: Root SEO/GEO offline API validation (TestClient)
    # ------------------------------------------------------------------
    with TestClient(api_app, raise_server_exceptions=False) as client:
        r_val = client.post(
            "/api/v1/validation/audit",
            json={
                "content": article_html,
                "target_url": f"https://{own_domain}/construction-contract-variations",
                "canonical_url": f"https://{own_domain}/construction-contract-variations",
                "focus_keyword": target_keyword,
                "title": f"{target_keyword.title()} Guide",
                "meta_description": "Practical offline guide to construction contract variations and valuation.",
            },
        )
        assert r_val.status_code == 200, r_val.text[:300]
        val_json = _strict_loads(r_val.text)
        assert val_json["total_gates_evaluated"] >= 10
        assert val_json["seo_quality_score"] > 0

        r_geo = client.post(
            "/api/v1/geo-optimizer/audit",
            json={
                "content": article_md,
                "target_query": target_keyword,
                "url": f"https://{own_domain}/construction-contract-variations",
            },
        )
        assert r_geo.status_code == 200, r_geo.text[:300]
        geo_json = _strict_loads(r_geo.text)
        assert geo_json["composite_geo_score"] >= 0
        assert geo_json["total_word_count"] > 0

        r_aud = client.post(
            "/api/v1/audit/content",
            json={
                "content": article_md,
                "focus_keyword": target_keyword,
                "topic": target_keyword,
                "canonical_url": f"https://{own_domain}/construction-contract-variations",
            },
        )
        assert r_aud.status_code == 200, r_aud.text[:300]
        aud_json = _strict_loads(r_aud.text)
        assert aud_json["word_count"] > 0

    root_audit_dir = tmp_path / "stage3_root_audit"
    root_audit_dir.mkdir(parents=True, exist_ok=True)
    root_audit_path = root_audit_dir / "root_seo_audit.json"
    combined_audit = {
        "status": "ok",
        "zero_gcp": True,
        "domain": own_domain,
        "keyword": target_keyword,
        "validation_audit": {
            "seo_quality_score": val_json["seo_quality_score"],
            "publish_readiness": val_json["publish_readiness"],
            "total_gates_evaluated": val_json["total_gates_evaluated"],
        },
        "geo_optimizer_audit": {
            "composite_geo_score": geo_json["composite_geo_score"],
            "total_word_count": geo_json["total_word_count"],
        },
        "content_audit": {
            "overall_score": aud_json["scores"]["overall_score"],
            "word_count": aud_json["word_count"],
        },
    }
    root_audit_path.write_text(
        json.dumps(combined_audit, indent=2, ensure_ascii=False, allow_nan=False) + "\n",
        encoding="utf-8",
    )

    # ------------------------------------------------------------------
    # Stage 4: Package & verify offline handoff bundle via CLI
    # ------------------------------------------------------------------
    bundle_dir = tmp_path / "stage4_handoff_bundle"
    pkg_proc = subprocess.run(
        [
            sys.executable,
            str(EXPORT_BUNDLE_CLI),
            "--output-dir",
            str(bundle_dir),
            "--brief",
            str(brief_path),
            "--article",
            str(article_md_path),
            "--audit",
            str(root_audit_path),
            "--extra",
            str(article_html_path),
            "--include-doctor",
            "--name",
            "Offline 4-Stage Pipeline E2E",
            "--json",
        ],
        cwd=str(REPO_ROOT),
        env=_offline_subprocess_env(),
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert pkg_proc.returncode == 0, f"Package failed:\nSTDOUT: {pkg_proc.stdout}\nSTDERR: {pkg_proc.stderr}"
    pkg_report = _strict_loads(pkg_proc.stdout)
    assert pkg_report["ok"] is True
    assert pkg_report["zero_gcp"] is True
    assert pkg_report["zero_network"] is True
    assert pkg_report["zero_paid_apis"] is True
    assert pkg_report["artifact_count"] == 5

    manifest = _strict_loads((bundle_dir / "bundle_manifest.json").read_text(encoding="utf-8"))
    summary_md = (bundle_dir / "HANDOFF_SUMMARY.md").read_text(encoding="utf-8")
    assert {a["role"] for a in manifest["artifacts"]} == {"brief", "article", "audit", "doctor", "extra"}
    assert "file:///" not in summary_md.lower()
    for item in manifest["artifacts"]:
        f = bundle_dir / item["relative_path"]
        assert f.is_file()
        assert hashlib.sha256(f.read_bytes()).hexdigest() == item["sha256"]

    # Verify intact bundle via CLI --verify --json
    ver_proc = subprocess.run(
        [sys.executable, str(EXPORT_BUNDLE_CLI), "--verify", str(bundle_dir), "--json"],
        cwd=str(REPO_ROOT),
        env=_offline_subprocess_env(),
        capture_output=True,
        text=True,
        timeout=45,
    )
    assert ver_proc.returncode == 0, f"Verify failed:\nSTDOUT: {ver_proc.stdout}\nSTDERR: {ver_proc.stderr}"
    ver_report = _strict_loads(ver_proc.stdout)
    assert ver_report["ok"] is True
    assert ver_report["status"] == "ok"
    assert ver_report["zero_gcp"] is True
    assert ver_report["zero_network"] is True
    assert ver_report["zero_paid_apis"] is True
    assert ver_report["verified_count"] == 5
    assert ver_report["failed_count"] == 0
    assert ver_report["errors"] == []

    # Tamper detection end-to-end proof
    audit_entry = next(a for a in manifest["artifacts"] if a["role"] == "audit")
    (bundle_dir / audit_entry["relative_path"]).write_text('{"tampered": true}\n', encoding="utf-8")
    tamper_proc = subprocess.run(
        [sys.executable, str(EXPORT_BUNDLE_CLI), "--verify", str(bundle_dir), "--json"],
        cwd=str(REPO_ROOT),
        env=_offline_subprocess_env(),
        capture_output=True,
        text=True,
        timeout=45,
    )
    assert tamper_proc.returncode == 1
    tamper_report = _strict_loads(tamper_proc.stdout)
    assert tamper_report["ok"] is False
    assert tamper_report["failed_count"] == 1
    assert tamper_report["checksum_mismatches"][0]["relative_path"] == audit_entry["relative_path"]
