"""Live end-to-end validation of the deployed Cloud Run Search Silo service
and Cloud SQL PostgreSQL persistence in GCP project `redbuilt-websites`.

Fetches `seo-silo-api-token` in memory via gcloud Secret Manager (never printed).
"""
from __future__ import annotations

import argparse
import gzip
import io
import json
import os
import subprocess
import sys
import urllib.error
import urllib.parse
import urllib.request
import zipfile

DEFAULT_URL = "https://search-silo-api-236059093063.europe-west2.run.app"
DEFAULT_PROJECT = "redbuilt-websites"
DEFAULT_DOMAIN = "costsandcontracts.co.uk"


def _fetch_api_token(project: str) -> str:
    env = dict(os.environ)
    env["CLOUDSDK_METRICS_REQUEST_ATTRIBUTION"] = (
        "agent-skills/1.0 (skill:gcloud; plugin:google-cloud-developer)"
    )
    gcloud_exe = "gcloud.cmd" if os.name == "nt" else "gcloud"
    proc = subprocess.run(
        [
            gcloud_exe,
            "secrets",
            "versions",
            "access",
            "latest",
            "--secret=seo-silo-api-token",
            f"--project={project}",
            "--quiet",
        ],
        capture_output=True,
        text=True,
        env=env,
        check=True,
    )
    return proc.stdout.strip()


def _reject_non_finite_constant(token: str) -> object:
    raise ValueError(f"Non-finite JSON constant not allowed: {token!r}")


def _http_get_json(url: str, token: str | None = None, timeout: int = 120) -> tuple[int, dict]:
    headers = {"Accept": "application/json", "Accept-Encoding": "gzip"}
    if token:
        headers["X-Silo-Token"] = token
    req = urllib.request.Request(url, headers=headers, method="GET")
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        raw_bytes = resp.read()
        if (resp.headers.get("Content-Encoding") or "").lower() == "gzip":
            raw_bytes = gzip.decompress(raw_bytes)
        return resp.status, json.loads(raw_bytes.decode("utf-8"), parse_constant=_reject_non_finite_constant)


def _http_get_bytes(
    url: str,
    token: str | None = None,
    timeout: int = 120,
) -> tuple[int, dict[str, str], bytes]:
    headers = {"Accept": "application/zip"}
    if token:
        headers["X-Silo-Token"] = token
    req = urllib.request.Request(url, headers=headers, method="GET")
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        raw_bytes = resp.read()
        if (resp.headers.get("Content-Encoding") or "").lower() == "gzip":
            raw_bytes = gzip.decompress(raw_bytes)
        hdrs = {str(k).lower(): str(v) for k, v in resp.headers.items()}
        return resp.status, hdrs, raw_bytes


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Live end-to-end validation of the deployed Cloud Run Search Silo service."
    )
    parser.add_argument(
        "base_url",
        nargs="?",
        default=DEFAULT_URL,
        help=f"Search Silo service base URL (default: {DEFAULT_URL})",
    )
    parser.add_argument(
        "project",
        nargs="?",
        default=DEFAULT_PROJECT,
        help=f"GCP project ID (default: {DEFAULT_PROJECT})",
    )
    parser.add_argument(
        "domain",
        nargs="?",
        default=DEFAULT_DOMAIN,
        help=f"Site domain to validate (default: {DEFAULT_DOMAIN})",
    )
    parser.add_argument(
        "--check-handoff",
        action="store_true",
        default=False,
        help="Validate /silo/site/{domain}/handoff-map and /handoff-pages/{first_page_id}",
    )
    return parser.parse_args(argv)


def _extract_first_page_id(pages: object) -> str:
    if not isinstance(pages, list) or not pages:
        return ""
    first = pages[0]
    if isinstance(first, dict):
        return str(first.get("page_id") or first.get("id") or first.get("map_page") or "").strip()
    if isinstance(first, str):
        return first.strip()
    return ""


def _run_handoff_check(base_url: str, domain: str, token: str) -> dict:
    encoded_domain = urllib.parse.quote(domain, safe="")
    map_status, handoff_map = _http_get_json(
        f"{base_url}/silo/site/{encoded_domain}/handoff-map",
        token=token,
        timeout=120,
    )
    assert map_status == 200, f"handoff-map status={map_status}"
    pages = handoff_map.get("pages") or []
    pages_count = len(pages) if isinstance(pages, list) else 0
    handoff_problems = handoff_map.get("handoff_problems") or {}
    handoff_problems_count = len(handoff_problems) if isinstance(handoff_problems, (dict, list)) else 0
    first_page_id = _extract_first_page_id(pages)

    handoff_page: dict = {}
    page_status: int | None = None
    if first_page_id:
        encoded_page_id = urllib.parse.quote(first_page_id, safe="")
        page_status, handoff_page = _http_get_json(
            f"{base_url}/silo/site/{encoded_domain}/handoff-pages/{encoded_page_id}",
            token=token,
            timeout=120,
        )
        assert page_status == 200, f"handoff-pages/{first_page_id} status={page_status}"

    user_input = handoff_page.get("user_input") if isinstance(handoff_page.get("user_input"), dict) else {}
    research_brief = (
        handoff_page.get("research_brief") if isinstance(handoff_page.get("research_brief"), dict) else {}
    )
    first_party_evidence = user_input.get("first_party_evidence")
    raw_brief = str(user_input.get("raw_brief") or "").strip()
    keyword = str(research_brief.get("keyword") or "").strip()

    zip_status, zip_hdrs, zip_bytes = _http_get_bytes(
        f"{base_url}/silo/site/{encoded_domain}/handoff-bundle.zip",
        token=token,
        timeout=180,
    )
    assert zip_status == 200, f"handoff-bundle.zip status={zip_status}"
    content_type = str(zip_hdrs.get("content-type") or "").lower()
    assert "application/zip" in content_type, f"Expected application/zip content-type, got {content_type!r}"

    problems_hdr_raw = zip_hdrs.get("x-handoff-problems-count")
    problems_hdr_int: int | None = None
    if problems_hdr_raw is not None and str(problems_hdr_raw).strip() != "":
        problems_hdr_int = int(str(problems_hdr_raw).strip())
        assert problems_hdr_int == 0, f"Expected X-Handoff-Problems-Count==0, got {problems_hdr_int}"

    total_pages_hdr_raw = zip_hdrs.get("x-handoff-total-pages")
    if total_pages_hdr_raw is not None and str(total_pages_hdr_raw).strip() != "":
        assert int(str(total_pages_hdr_raw).strip()) == pages_count, (
            f"X-Handoff-Total-Pages={total_pages_hdr_raw!r} != pages_count={pages_count}"
        )

    with zipfile.ZipFile(io.BytesIO(zip_bytes), "r") as zf:
        assert zf.testzip() is None, "Corrupt ZIP member detected in handoff-bundle.zip"
        namelist = zf.namelist()
        assert "content_map.json" in namelist, "Missing content_map.json in handoff-bundle.zip"
        zip_map = json.loads(
            zf.read("content_map.json").decode("utf-8"),
            parse_constant=_reject_non_finite_constant,
        )
        zip_map_pages = zip_map.get("pages") if isinstance(zip_map, dict) else None
        assert isinstance(zip_map_pages, list) and len(zip_map_pages) == pages_count, (
            f"ZIP content_map.json pages={len(zip_map_pages) if isinstance(zip_map_pages, list) else None} "
            f"!= pages_count={pages_count}"
        )
        page_entries = [n for n in namelist if n.startswith("page-") and n.endswith(".json") and "/" not in n]
        assert len(page_entries) == pages_count, (
            f"ZIP page-*.json count={len(page_entries)} != pages_count={pages_count}"
        )
        if first_page_id:
            first_member = f"page-{first_page_id}.json"
            assert first_member in namelist, f"Missing {first_member} in handoff-bundle.zip"
            zip_first_page = json.loads(
                zf.read(first_member).decode("utf-8"),
                parse_constant=_reject_non_finite_constant,
            )
            zip_ui = zip_first_page.get("user_input") if isinstance(zip_first_page, dict) else None
            zip_rb = zip_first_page.get("research_brief") if isinstance(zip_first_page, dict) else None
            assert isinstance(zip_ui, dict) and isinstance(zip_ui.get("first_party_evidence"), list), (
                "ZIP page entry missing valid user_input.first_party_evidence list"
            )
            assert isinstance(zip_rb, dict) and bool(str(zip_rb.get("keyword") or "").strip()), (
                "ZIP page entry missing valid research_brief.keyword"
            )

    return {
        "summary": {
            "handoff_map_http_status": map_status,
            "handoff_page_http_status": page_status,
            "handoff_zip_http_status": zip_status,
            "handoff_zip_bytes": len(zip_bytes),
            "handoff_zip_files_count": len(namelist),
            "handoff_zip_page_files_count": len(page_entries),
            "handoff_zip_problems_header": problems_hdr_int,
            "pages_count": pages_count,
            "handoff_problems_count": handoff_problems_count,
            "first_page_id": first_page_id,
            "first_party_evidence_is_empty_list": first_party_evidence == [],
            "raw_brief_non_empty": bool(raw_brief),
            "research_brief_keyword": keyword,
        },
        "assertions": {
            "pages_count": pages_count,
            "handoff_problems_count": handoff_problems_count,
            "handoff_problems": handoff_problems,
            "first_party_evidence": first_party_evidence,
            "raw_brief": raw_brief,
            "keyword": keyword,
            "handoff_zip_page_files_count": len(page_entries),
        },
    }


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    base_url = str(args.base_url or DEFAULT_URL).rstrip("/")
    project = str(args.project or DEFAULT_PROJECT)
    domain = str(args.domain or DEFAULT_DOMAIN)

    token = _fetch_api_token(project)
    if not token:
        print("ERROR: Could not retrieve API token from Secret Manager", file=sys.stderr)
        return 1

    # 1. Health
    health_status, health_body = _http_get_json(f"{base_url}/health", timeout=30)
    assert health_status == 200 and health_body.get("status") == "ok", f"Health failed: {health_body}"

    # 2. Full uncapped Content Pack from Cloud SQL PostgreSQL
    pack_status, pack = _http_get_json(
        f"{base_url}/silo/site/{urllib.parse.quote(domain)}/content-pack",
        token=token,
        timeout=180,
    )
    assert pack_status == 200, f"content-pack status={pack_status}"
    briefs = pack.get("content_briefs") or []
    leaderboard = pack.get("leaderboard") or []
    silo_summary = (pack.get("silo_map") or {}).get("summary") or {}
    ai_engines = (pack.get("ai_citation_report") or {}).get("engines") or {}
    google_ai_queries = (ai_engines.get("google_ai_search") or {}).get("queries", 0)

    # 3. Site Developments summary from Cloud SQL PostgreSQL
    dev_status, dev = _http_get_json(
        f"{base_url}/silo/site/{urllib.parse.quote(domain)}/developments",
        token=token,
        timeout=180,
    )
    assert dev_status == 200, f"developments status={dev_status}"
    dev_summary = dev.get("summary") or (dev.get("developments") or {}).get("summary") or {}

    # 4. Live DB-recording proof: run a live /audit and /serp, then inspect /silo/runs
    audit_status, audit_body = _http_get_json(
        f"{base_url}/audit?url={urllib.parse.quote('https://www.gov.uk/')}&own_domain={urllib.parse.quote(domain)}",
        token=token,
        timeout=60,
    )
    serp_status = None
    serp_error = None
    try:
        serp_status, _serp_body = _http_get_json(
            f"{base_url}/serp?q={urllib.parse.quote('jct payment notice uk')}&engines=brave&own_domain={urllib.parse.quote(domain)}",
            token=token,
            timeout=60,
        )
    except urllib.error.HTTPError as exc:
        serp_status = exc.code
        serp_error = exc.read().decode("utf-8", errors="replace")[:200].replace(token, "[REDACTED]")

    runs_status, runs_body = _http_get_json(
        f"{base_url}/silo/runs?own_domain={urllib.parse.quote(domain)}&limit=500",
        token=token,
        timeout=60,
    )
    assert runs_status == 200, f"silo/runs status={runs_status}"
    runs_list = runs_body.get("runs") or []
    recorded_steps: set[str] = set()
    for r in runs_list:
        if isinstance(r, dict):
            for s in (r.get("steps") or []):
                if s:
                    recorded_steps.add(str(s))
    recorded_jobs = sorted(recorded_steps)

    latest_runs_sample = [
        {"id": r.get("id"), "steps": r.get("steps"), "status": r.get("status"), "started_at": r.get("started_at")}
        for r in runs_list[:6]
        if isinstance(r, dict)
    ]

    handoff_check = _run_handoff_check(base_url, domain, token) if args.check_handoff else None

    report = {
        "cloud_run_url": base_url,
        "gcp_project": project,
        "domain": domain,
        "health": health_body,
        "content_pack": {
            "briefs_count": len(briefs),
            "leaderboard_domains_count": len(leaderboard),
            "total_keywords_mapped": silo_summary.get("total_keywords_mapped"),
            "google_ai_search_queries": google_ai_queries,
        },
        "developments_summary": dev_summary,
        "live_db_recording_test": {
            "live_audit_http_status": audit_status,
            "live_audit_url": audit_body.get("url"),
            "live_audit_status": audit_body.get("status"),
            "live_audit_status_code": audit_body.get("status_code"),
            "live_audit_word_count": audit_body.get("word_count"),
            "live_serp_http_status": serp_status,
            "live_serp_note": serp_error,
            "job_runs_count": len(runs_list),
            "recorded_steps": recorded_jobs,
            "latest_runs_sample": latest_runs_sample,
        },
    }
    if handoff_check is not None:
        report["handoff_validation"] = handoff_check["summary"]
    print(json.dumps(report, indent=2, allow_nan=False))

    # Strict assertions
    assert len(briefs) == 281, f"Expected 281 briefs, got {len(briefs)}"
    assert len(leaderboard) == 1522, f"Expected 1522 uncapped leaderboard domains, got {len(leaderboard)}"
    assert silo_summary.get("total_keywords_mapped") == 25000, f"Expected 25000 keywords, got {silo_summary.get('total_keywords_mapped')}"
    assert audit_status == 200, f"Expected live /audit HTTP 200, got {audit_status}"
    assert audit_body.get("status") == "ok", f"Expected live /audit status=='ok', got {audit_body.get('status')!r}"
    assert (audit_body.get("word_count") or 0) > 0, (
        f"Expected live /audit word_count > 0, got {audit_body.get('word_count')!r}"
    )
    assert "cloud_seed_ingest" in recorded_jobs, f"Missing cloud_seed_ingest in {recorded_jobs}"
    assert any("audit" in s for s in recorded_jobs), f"Missing audit step in {recorded_jobs}"
    assert any(
        "page_audit" in (r.get("steps") or []) and r.get("status") == "ok"
        for r in latest_runs_sample
    ), f"Expected page_audit run with status=='ok' in latest_runs_sample: {latest_runs_sample}"
    assert "serp" in recorded_jobs, f"Missing serp in {recorded_jobs}"
    if handoff_check is not None:
        ha = handoff_check["assertions"]
        assert ha["pages_count"] == 281, f"Expected 281 handoff pages, got {ha['pages_count']}"
        assert ha["handoff_problems_count"] == 0, (
            f"Expected 0 handoff problems, got {ha['handoff_problems_count']}: {ha['handoff_problems']}"
        )
        assert ha["first_party_evidence"] == [], (
            f"Expected first_party_evidence == [], got {ha['first_party_evidence']!r}"
        )
        assert bool(ha["raw_brief"]), "Expected non-empty user_input.raw_brief"
        assert bool(ha["keyword"]), "Expected non-empty research_brief.keyword"
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
