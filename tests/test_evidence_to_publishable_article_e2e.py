"""Two-Business End-to-End Proof: Site Evidence Discovery -> Tailored Q&A -> Vault -> L4-904/L6-501/L6-502 -> Publishable Article (TASK-274).

Exercises the complete offline first-party evidence pipeline across TWO completely
different businesses inside an isolated `tmp_path` (zero GCP, zero external network,
zero paid APIs):
  - Business A: UK Construction & Quantity Surveying Firm (`meridian-cost-advisory.example.com`)
    including simulated HTTP 403 / Cloudflare crawl fallback -> local file drop ingestion.
  - Business B: B2B Cloud FinOps SaaS Platform (`cloudledger-finops.example.io`)
    sharing the same `LocalStateStore` SQLite Evidence Vault to verify domain isolation.

Proves:
  1. Both websites receive distinct, business-specific tailored interview questions
     (never identical static boilerplate).
  2. BEFORE evidence: `l4_904_status == "INSUFFICIENT_EVIDENCE"`, `l6_501_score <= 69.9`,
     and `l6_502_status == "BLOCKED"` (both in `l4_904_evidence_gate` and `local_generate_article.py`).
  3. AFTER answering tailored questions & verifying extracted claims:
     `l4_904_status == "PASS"`, `l6_501_score >= 80.0`,
     `l6_502_status == "READY_FOR_HUMAN_REVIEW"` (never `"PUBLISHED"`),
     and both `article.md` and `article.html` render the real cited first-party proof points
     with zero cross-business contamination.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[1]
WATERFALL_SCRIPTS = REPO_ROOT / "waterfall-content-os" / "waterfall-content-os" / "scripts"
WATERFALL_GENERATE_CLI = WATERFALL_SCRIPTS / "local_generate_article.py"

if str(WATERFALL_SCRIPTS) not in sys.path:
    sys.path.insert(0, str(WATERFALL_SCRIPTS))

import evidence_interview_engine as eie  # noqa: E402
import l4_904_evidence_gate as evidence_gate  # noqa: E402
import local_state_store as lss  # noqa: E402
import site_evidence_crawler as crawler  # noqa: E402

CLOUD_AND_PAID_ENV_VARS: tuple[str, ...] = (
    "GCP_PROJECT",
    "GOOGLE_CLOUD_PROJECT",
    "PROJECT_ID",
    "VERTEX_PROJECT",
    "GOOGLE_APPLICATION_CREDENTIALS",
    "WATERFALL_GCS_BUCKET",
    "OPENAI_API_KEY",
    "ANTHROPIC_API_KEY",
    "GEMINI_API_KEY",
    "SERPER_API_KEY",
    "SERPAPI_KEY",
    "LANGFUSE_SECRET_KEY",
    "STATELESS_LLM_PROXY_API_KEY",
    "STATELESS_LLM_PROXY_URL",
)


def _reject_non_finite_constant(token: str) -> Any:
    raise ValueError(f"Non-finite JSON constant in output: {token}")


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


def _seed_business_a_local_pages(root: Path) -> Path:
    pages_dir = root / "meridian_pages"
    pages_dir.mkdir(parents=True, exist_ok=True)
    (pages_dir / "about.html").write_text(
        """<!doctype html>
<html lang="en">
<head>
  <title>About Meridian Cost Advisory — RICS Chartered Quantity Surveyors</title>
  <meta name="description" content="RICS regulated UK construction cost consultants specializing in JCT and NEC4 contract variations.">
</head>
<body>
  <h1>Meridian Cost Advisory — Chartered Quantity Surveyors</h1>
  <p>Meridian Cost Advisory is RICS Chartered and ISO 9001 certified for UK construction commercial management.</p>
  <p>Our senior partners hold 22 years of JCT Design &amp; Build and NEC4 contract administration experience in London and Birmingham.</p>
</body>
</html>
""",
        encoding="utf-8",
    )
    (pages_dir / "case-studies.md").write_text(
        """# Client Case Studies — Construction Variations

## Birmingham Hospital Expansion Variation Audit
We audited 148 JCT variation instructions on a £18.4M Birmingham NHS wing project, achieving a 96.4% agreed final account settlement within 28 days without formal adjudication.
""",
        encoding="utf-8",
    )
    return pages_dir


def _seed_business_b_local_pages(root: Path) -> Path:
    pages_dir = root / "cloudledger_pages"
    pages_dir.mkdir(parents=True, exist_ok=True)
    (pages_dir / "product.html").write_text(
        """<!doctype html>
<html lang="en">
<head>
  <title>CloudLedger FinOps — Real-Time Kubernetes Cost Allocation SaaS</title>
  <meta name="description" content="Enterprise Kubernetes FinOps telemetry platform for namespace chargeback and spot node autoscaling.">
</head>
<body>
  <h1>CloudLedger Kubernetes FinOps Platform</h1>
  <p>CloudLedger is SOC 2 Type II and ISO 27001 certified for multi-tenant cloud telemetry ingestion.</p>
  <p>Our telemetry collector delivers 99.98% uptime SLA across 14,500 production Kubernetes clusters with sub-120ms p95 query latency.</p>
</body>
</html>
""",
        encoding="utf-8",
    )
    (pages_dir / "case-studies.md").write_text(
        """# Customer Deployments — Kubernetes FinOps

## FinTech Multi-Cluster Rollout
Following a 6-week CloudLedger rollout across 42 EKS clusters, NorthStar Payments cut idle Kubernetes compute waste by 38.2% ($410,000 annual savings).
""",
        encoding="utf-8",
    )
    return pages_dir


def _extract_l4_904_section(article_md: str) -> str:
    """Extract the injected `## Part 04: Verified First-Party Proof...` section from article.md."""
    lines = article_md.splitlines()
    start_idx: int | None = None
    for idx, line in enumerate(lines):
        if line.startswith("## Part 04: Verified First-Party Proof"):
            start_idx = idx
            break
    assert start_idx is not None, "Injected L4-904 '## Part 04: Verified First-Party Proof' section missing from article.md"
    collected: list[str] = [lines[start_idx]]
    for line in lines[start_idx + 1 :]:
        if line.startswith("## "):
            break
        collected.append(line)
    return "\n".join(collected).strip()


def _run_waterfall_cli(
    *,
    keyword: str,
    location: str,
    site_base_url: str,
    site_description: str,
    topics_outcome: str,
    archetype: str,
    output_dir: Path,
    evidence_file: Path | None = None,
) -> dict[str, Any]:
    cmd = [
        sys.executable,
        str(WATERFALL_GENERATE_CLI),
        "--keyword",
        keyword,
        "--location",
        location,
        "--site-base-url",
        site_base_url,
        "--site-description",
        site_description,
        "--topics-outcome",
        topics_outcome,
        "--archetype",
        archetype,
        "--cms-target",
        "nextjs",
        "--output-dir",
        str(output_dir),
        "--dry-run",
    ]
    if evidence_file is not None:
        cmd.extend(["--evidence-file", str(evidence_file), "--site-url", site_base_url])

    proc = subprocess.run(
        cmd,
        cwd=str(REPO_ROOT),
        env=_offline_env(),
        capture_output=True,
        text=True,
        timeout=120,
    )
    assert proc.returncode == 0, (
        f"local_generate_article.py failed (rc={proc.returncode}):\n"
        f"STDOUT: {proc.stdout}\nSTDERR: {proc.stderr}"
    )
    summary_path = output_dir / "summary.json"
    assert summary_path.is_file()
    return _strict_loads(summary_path.read_text(encoding="utf-8"))


def test_two_business_evidence_to_publishable_article_end_to_end(tmp_path: Path) -> None:
    vault = lss.LocalStateStore(tmp_path / "shared_vault")

    # ==================================================================
    # BUSINESS A: UK Construction & Quantity Surveying Firm
    # ==================================================================
    site_a = "https://meridian-cost-advisory.example.com"
    keyword_a = "JCT construction contract variations"

    # 1a. Simulated HTTP 403 / Cloudflare block on live crawl -> graceful fallback hint
    def _mock_403_fetcher(url: str, timeout: float) -> tuple[int, dict[str, str], str]:
        return (
            403,
            {"content-type": "text/html", "server": "cloudflare"},
            "<html><title>Attention Required! | Cloudflare</title><body>Access denied</body></html>",
        )

    crawl_a = crawler.crawl_site_pages(site_a, max_pages=4, fetcher=_mock_403_fetcher)
    assert crawl_a["blocked"] is True
    assert crawl_a["blocked_reason"]
    assert "ingest_local_site_files" in crawl_a["fallback_hint"]

    # 1b. Local file drop fallback ingestion
    pages_a_dir = _seed_business_a_local_pages(tmp_path)
    ingest_a = crawler.ingest_local_site_files([pages_a_dir], site_url=site_a)
    assert ingest_a["page_count"] == 2
    assert len(ingest_a["pages"]) == 2

    # 1c. Extract candidate evidence & generate tailored questions for Business A
    extracted_a = eie.extract_evidence_from_site_content(ingest_a["pages"], site_url=site_a)
    site_type_a = extracted_a["site_profile"]["site_type"]
    questions_a_pack = eie.generate_tailored_questions(
        site_url=site_a,
        keyword=keyword_a,
        site_profile=extracted_a["site_profile"],
        extracted_evidence=extracted_a["extracted_evidence"],
        existing_evidence=[],
    )
    questions_a = questions_a_pack["questions"]
    assert len(questions_a) >= 2

    # 1d. BEFORE evidence: gate & generator must block L4-904 / L6-501 / L6-502
    before_gate_a = evidence_gate.evaluate_evidence_readiness([], site_type=site_type_a)
    assert before_gate_a["l4_904_status"] == "INSUFFICIENT_EVIDENCE"
    assert before_gate_a["l6_501_status"] == "FAIL"
    assert before_gate_a["l6_501_score"] <= 69.9
    assert before_gate_a["l6_502_status"] == "BLOCKED"

    before_gen_a = _run_waterfall_cli(
        keyword=keyword_a,
        location="United Kingdom",
        site_base_url=site_a,
        site_description="Meridian Cost Advisory is a RICS chartered construction quantity surveying consultancy.",
        topics_outcome="JCT variation valuation, time-bar notice compliance | Outcome: Book variation audit",
        archetype="main_service_page",
        output_dir=tmp_path / "out_a_before",
    )
    assert before_gen_a["l4_904_status"] == "INSUFFICIENT_EVIDENCE"
    assert before_gen_a["l6_502_publish_gate"] == "BLOCKED"
    assert before_gen_a["l6_502_publish_gate"] != "PUBLISHED"

    # 1e. Answer Business A's tailored questions & verify extracted claims -> compile -> save to Vault
    qa_pairs_a = [
        {
            "question_id": questions_a[0]["id"],
            "category": "credential",
            "question": questions_a[0]["question"],
            "answer": "Meridian Cost Advisory is RICS Chartered (Firm Reg 084219) and ISO 9001 certified across all UK offices.",
            "source": f"{site_a}/about/rics-accreditation",
        },
        {
            "question_id": questions_a[1]["id"],
            "category": "case_study",
            "question": questions_a[1]["question"],
            "answer": "Audited 148 JCT variation instructions on a £18.4M Birmingham NHS hospital project with 96.4% agreed settlement in 28 days.",
            "source": f"{site_a}/case-studies/birmingham-nhs-variations",
        },
        {
            "question_id": "q_a_testimonial",
            "category": "testimonial",
            "question": "Which verified client reviews can be cited?",
            "answer": "Rated 4.9 stars across 74 UK Tier-1 contractor directors on Trustpilot for final account dispute resolution.",
            "source": "https://uk.trustpilot.com/review/meridian-cost-advisory.example.com",
        },
    ]
    verified_extracted_a = [
        {**item, "verified": True}
        for item in extracted_a["extracted_evidence"][:2]
    ]
    compiled_a = eie.compile_interview_answers_to_evidence(
        site_url=site_a,
        qa_pairs=qa_pairs_a,
        verified_extracted=verified_extracted_a,
        site_type=site_type_a,
    )
    assert len(compiled_a["first_party_evidence"]) >= 3

    vault.save_site_evidence(site_a, compiled_a["verified_items"])
    vault.save_interview_session(site_a, keyword_a, questions_a, qa_pairs_a, status="completed")
    vault_a = vault.get_site_evidence(site_a, verified_only=True)
    assert vault_a["count"] >= 3
    latest_session_a = vault.get_latest_interview_session(site_a, keyword_a)
    assert latest_session_a is not None and latest_session_a["status"] == "completed"

    ev_file_a = tmp_path / "business_a_evidence.json"
    ev_file_a.write_text(
        json.dumps({"first_party_evidence": vault_a["first_party_evidence"]}, indent=2, allow_nan=False) + "\n",
        encoding="utf-8",
    )

    # 1f. Generate publishable article with injected verified evidence & run L4-904 grounding gate
    out_a_after = tmp_path / "out_a_after"
    after_gen_a = _run_waterfall_cli(
        keyword=keyword_a,
        location="United Kingdom",
        site_base_url=site_a,
        site_description="Meridian Cost Advisory is a RICS chartered construction quantity surveying consultancy.",
        topics_outcome="JCT variation valuation, time-bar notice compliance | Outcome: Book variation audit",
        archetype="main_service_page",
        output_dir=out_a_after,
        evidence_file=ev_file_a,
    )
    article_md_a = (out_a_after / "article.md").read_text(encoding="utf-8")
    article_html_a = (out_a_after / "article.html").read_text(encoding="utf-8")

    assert after_gen_a["l4_904_status"] == "PASS"
    assert after_gen_a["evidence_items_used"] >= 3
    assert after_gen_a["l6_501_evidence_readiness"]["status"] == "PASS"
    assert after_gen_a["l6_501_evidence_readiness"]["score"] >= 80.0
    assert after_gen_a["l6_501_evidence_readiness"]["grounded_in_l4_904"] is True
    assert after_gen_a["l6_502_publish_gate"] == "READY_FOR_HUMAN_REVIEW"
    assert after_gen_a["l6_502_publish_gate"] != "PUBLISHED"

    l4_904_section_a = _extract_l4_904_section(article_md_a)
    after_gate_a = evidence_gate.evaluate_evidence_readiness(
        vault_a["first_party_evidence"],
        site_type=site_type_a,
        draft_text=l4_904_section_a,
    )
    assert after_gate_a["l4_904_status"] == "PASS"
    assert after_gate_a["l6_501_status"] == "PASS"
    assert after_gate_a["l6_501_score"] >= 80.0
    assert after_gate_a["l6_502_status"] == "READY_FOR_HUMAN_REVIEW"
    assert after_gate_a["l6_502_status"] != "PUBLISHED"
    assert after_gate_a["draft_grounding"]["grounding_ratio"] == 1.0

    # Real cited first-party proof points appear in BOTH article.md and article.html
    for proof_marker in ("RICS Chartered", "18.4M", "96.4%"):
        assert proof_marker in article_md_a, f"Missing Business A proof marker {proof_marker!r} in article.md"
        assert proof_marker in article_html_a, f"Missing Business A proof marker {proof_marker!r} in article.html"

    # ==================================================================
    # BUSINESS B: B2B Cloud FinOps SaaS Platform
    # ==================================================================
    site_b = "https://cloudledger-finops.example.io"
    keyword_b = "kubernetes finops cost allocation"

    pages_b_dir = _seed_business_b_local_pages(tmp_path)
    ingest_b = crawler.ingest_local_site_files([pages_b_dir], site_url=site_b)
    assert ingest_b["page_count"] == 2

    extracted_b = eie.extract_evidence_from_site_content(ingest_b["pages"], site_url=site_b)
    site_type_b = extracted_b["site_profile"]["site_type"]
    questions_b_pack = eie.generate_tailored_questions(
        site_url=site_b,
        keyword=keyword_b,
        site_profile=extracted_b["site_profile"],
        extracted_evidence=extracted_b["extracted_evidence"],
        existing_evidence=[],
    )
    questions_b = questions_b_pack["questions"]
    assert len(questions_b) >= 2

    # PROOF 1: Distinct, business-specific tailored questions (NOT identical boilerplate)
    q_texts_a = [q["question"] for q in questions_a]
    q_texts_b = [q["question"] for q in questions_b]
    assert q_texts_a != q_texts_b
    assert set(q_texts_a) != set(q_texts_b)
    joined_a = " ".join(q_texts_a).lower()
    joined_b = " ".join(q_texts_b).lower()
    assert any(tok in joined_a for tok in ("jct", "variation", "meridian", "construction"))
    assert any(tok in joined_b for tok in ("kubernetes", "finops", "cloudledger", "cost allocation"))

    # PROOF 2: BEFORE evidence for Business B -> BLOCKED & <= 69.9
    before_gate_b = evidence_gate.evaluate_evidence_readiness([], site_type=site_type_b)
    assert before_gate_b["l4_904_status"] == "INSUFFICIENT_EVIDENCE"
    assert before_gate_b["l6_501_status"] == "FAIL"
    assert before_gate_b["l6_501_score"] <= 69.9
    assert before_gate_b["l6_502_status"] == "BLOCKED"

    # Answer Business B's tailored questions -> compile -> save to SAME shared SQLite Vault
    qa_pairs_b = [
        {
            "question_id": questions_b[0]["id"],
            "category": "measurement",
            "question": questions_b[0]["question"],
            "answer": "CloudLedger telemetry maintains 99.98% uptime SLA across 14,500 Kubernetes clusters with 118ms p95 query latency.",
            "source": f"{site_b}/status/sla-telemetry-2025",
        },
        {
            "question_id": questions_b[1]["id"],
            "category": "case_study",
            "question": questions_b[1]["question"],
            "answer": "NorthStar Payments cut idle EKS Kubernetes compute waste by 38.2% ($410,000 annual savings) in 6 weeks.",
            "source": f"{site_b}/case-studies/northstar-payments",
        },
        {
            "question_id": "q_b_credential",
            "category": "credential",
            "question": "Which security certifications are active?",
            "answer": "CloudLedger holds active SOC 2 Type II and ISO 27001 security certifications audited annually by Schellman.",
            "source": f"{site_b}/security/trust-center",
        },
    ]
    compiled_b = eie.compile_interview_answers_to_evidence(
        site_url=site_b,
        qa_pairs=qa_pairs_b,
        verified_extracted=[],
        site_type=site_type_b,
    )
    vault.save_site_evidence(site_b, compiled_b["verified_items"])
    vault.save_interview_session(site_b, keyword_b, questions_b, qa_pairs_b, status="completed")

    # Verify strict multi-tenant vault isolation across both sites
    listed = vault.list_evidence_sites()
    sites_list = listed["sites"] if isinstance(listed, dict) else listed
    domains = {s["domain"] for s in sites_list}
    assert "meridian-cost-advisory.example.com" in domains
    assert "cloudledger-finops.example.io" in domains
    vault_b = vault.get_site_evidence(site_b, verified_only=True)
    assert vault_b["count"] >= 3
    assert all("RICS" not in item["statement"] for item in vault_b["first_party_evidence"])

    ev_file_b = tmp_path / "business_b_evidence.json"
    ev_file_b.write_text(
        json.dumps({"first_party_evidence": vault_b["first_party_evidence"]}, indent=2, allow_nan=False) + "\n",
        encoding="utf-8",
    )

    out_b_after = tmp_path / "out_b_after"
    after_gen_b = _run_waterfall_cli(
        keyword=keyword_b,
        location="United States",
        site_base_url=site_b,
        site_description="CloudLedger is a B2B SaaS Kubernetes FinOps platform for cloud platform engineering teams.",
        topics_outcome="Namespace chargeback, spot node autoscaling | Outcome: Start a free cluster audit",
        archetype="technical_deep_dive",
        output_dir=out_b_after,
        evidence_file=ev_file_b,
    )
    article_md_b = (out_b_after / "article.md").read_text(encoding="utf-8")
    article_html_b = (out_b_after / "article.html").read_text(encoding="utf-8")

    # PROOF 3: AFTER evidence for Business B -> PASS, >= 80, READY_FOR_HUMAN_REVIEW, zero cross-contamination
    assert after_gen_b["l4_904_status"] == "PASS"
    assert after_gen_b["evidence_items_used"] >= 3
    assert after_gen_b["l6_501_evidence_readiness"]["status"] == "PASS"
    assert after_gen_b["l6_501_evidence_readiness"]["score"] >= 80.0
    assert after_gen_b["l6_501_evidence_readiness"]["grounded_in_l4_904"] is True
    assert after_gen_b["l6_502_publish_gate"] == "READY_FOR_HUMAN_REVIEW"
    assert after_gen_b["l6_502_publish_gate"] != "PUBLISHED"

    l4_904_section_b = _extract_l4_904_section(article_md_b)
    after_gate_b = evidence_gate.evaluate_evidence_readiness(
        vault_b["first_party_evidence"],
        site_type=site_type_b,
        draft_text=l4_904_section_b,
    )
    assert after_gate_b["l4_904_status"] == "PASS"
    assert after_gate_b["l6_501_status"] == "PASS"
    assert after_gate_b["l6_501_score"] >= 80.0
    assert after_gate_b["l6_502_status"] == "READY_FOR_HUMAN_REVIEW"
    assert after_gate_b["l6_502_status"] != "PUBLISHED"
    assert after_gate_b["draft_grounding"]["grounding_ratio"] == 1.0

    for proof_marker in ("SOC 2 Type II", "38.2%", "99.98%"):
        assert proof_marker in article_md_b, f"Missing Business B proof marker {proof_marker!r} in article.md"
        assert proof_marker in article_html_b, f"Missing Business B proof marker {proof_marker!r} in article.html"

    # Zero cross-business contamination between Business A and Business B articles
    assert "SOC 2 Type II" not in article_md_a
    assert "38.2%" not in article_md_a
    assert "RICS Chartered" not in article_md_b
    assert "18.4M" not in article_md_b
