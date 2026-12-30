#!/usr/bin/env python3
"""
Turnkey Local PC Showcase Smoke Demo for Enterprise Waterfall v3.

Generates 2 complete, subject-independent showcase articles into a target
directory via `scripts/local_generate_article.py --dry-run`, verifies every
deliverable file and quality/audit gate, writes `smoke_demo_summary.json`,
and prints a verified JSON summary to stdout.

Zero external dependencies (Python 3 stdlib only). Zero GCP spend.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

SMOKE_DEMO_VERSION = "1.0.0"

SCRIPT_DIR = Path(__file__).resolve().parent
WATERFALL_ROOT = SCRIPT_DIR.parent
CLI_SCRIPT = SCRIPT_DIR / "local_generate_article.py"
DEFAULT_DEMO_OUTPUT_DIR = WATERFALL_ROOT / "data" / "local_articles" / "smoke_demo"

EXPECTED_DELIVERABLE_FILES: tuple[str, ...] = (
    "article.html",
    "article.md",
    "seo_head.json",
    "schema_graph.json",
    "deliverable_bundle.json",
    "audit_and_score.json",
    "summary.json",
)

SHOWCASE_BRIEFS: tuple[dict[str, Any], ...] = (
    {
        "id": "b2b_saas_finops",
        "domain_label": "B2B SaaS FinOps",
        "slug_dir": "01_b2b_saas_finops",
        "keyword": "kubernetes finops cost allocation",
        "location": "United States",
        "site_base_url": "https://finops.cloudledger.io",
        "site_description": (
            "CloudLedger is a B2B SaaS FinOps engineering platform helping platform teams "
            "cut Kubernetes cluster waste by 35% with namespace chargeback and GPU telemetry."
        ),
        "topics_outcome": (
            "Namespace chargeback, spot node autoscaling, GPU idle detection | "
            "Outcome: Book a 30-minute FinOps architecture review"
        ),
        "archetype": "technical_deep_dive",
        "cms_target": "nextjs",
        "forbidden_cross_domain_terms": ("sepsis", "procalcitonin", "immunoassay", "clincorehealth"),
    },
    {
        "id": "healthcare_diagnostics",
        "domain_label": "Healthcare Diagnostics",
        "slug_dir": "02_healthcare_diagnostics",
        "keyword": "point of care sepsis biomarker assay",
        "location": "United Kingdom",
        "site_base_url": "https://diagnostics.clincorehealth.org",
        "site_description": (
            "ClinCore Health builds rapid point-of-care immunoassay analyzers for hospital "
            "emergency departments requiring 15-minute triage turnaround."
        ),
        "topics_outcome": (
            "15-minute turnaround, procalcitonin sensitivity, CLIA-waived workflow | "
            "Outcome: Request a clinical validation kit"
        ),
        "archetype": "landing_page_sales",
        "cms_target": "all",
        "forbidden_cross_domain_terms": ("kubernetes", "finops", "cloudledger", "chargeback"),
    },
)


def _reject_non_finite_constant(token: str) -> Any:
    raise ValueError(f"Non-finite JSON constant not allowed: {token!r}")


def _load_json_dict_or_error(path: Path, errors: list[str]) -> dict[str, Any]:
    if not path.exists():
        return {}
    try:
        parsed = json.loads(
            path.read_text(encoding="utf-8"),
            parse_constant=_reject_non_finite_constant,
        )
    except (OSError, UnicodeDecodeError, ValueError, RecursionError) as exc:
        errors.append(f"{path.name} is not valid RFC-8259 JSON: {exc}")
        return {}
    if not isinstance(parsed, dict):
        errors.append(f"{path.name} must be a JSON object, got {type(parsed).__name__}")
        return {}
    return parsed


def verify_deliverable_dir(
    out_dir: Path,
    *,
    keyword: str,
    forbidden_terms: tuple[str, ...] = (),
) -> dict[str, Any]:
    """Verify all 7 deliverable files exist, parse cleanly, and remain subject-independent."""
    missing: list[str] = []
    empty: list[str] = []
    file_sizes: dict[str, int] = {}

    for fname in EXPECTED_DELIVERABLE_FILES:
        fpath = out_dir / fname
        if not fpath.exists():
            missing.append(fname)
            continue
        size = fpath.stat().st_size
        file_sizes[fname] = size
        if size <= 0:
            empty.append(fname)

    errors: list[str] = []
    if missing:
        errors.append(f"Missing files: {missing}")
    if empty:
        errors.append(f"Empty files: {empty}")

    html_text = (out_dir / "article.html").read_text(encoding="utf-8", errors="replace") if (out_dir / "article.html").exists() else ""
    md_text = (out_dir / "article.md").read_text(encoding="utf-8", errors="replace") if (out_dir / "article.md").exists() else ""
    seo_head = _load_json_dict_or_error(out_dir / "seo_head.json", errors)
    schema_graph = _load_json_dict_or_error(out_dir / "schema_graph.json", errors)
    audit = _load_json_dict_or_error(out_dir / "audit_and_score.json", errors)
    summary = _load_json_dict_or_error(out_dir / "summary.json", errors)

    if "<!DOCTYPE html>" not in html_text:
        errors.append("article.html missing <!DOCTYPE html>")
    if not md_text.startswith("---\n"):
        errors.append("article.md missing YAML frontmatter")
    if schema_graph.get("@context") != "https://schema.org":
        errors.append("schema_graph.json missing @context=https://schema.org")
    schema_dump = json.dumps(schema_graph, allow_nan=False)
    if '"FAQPage"' in schema_dump or '"HowTo"' in schema_dump:
        errors.append("schema_graph.json contains retired FAQPage/HowTo schema")

    combined_lower = (html_text + "\n" + md_text).lower()
    if keyword.lower() not in combined_lower:
        errors.append(f"Target keyword '{keyword}' not found in rendered HTML/Markdown")
    leaked = [term for term in forbidden_terms if term.lower() in combined_lower]
    if leaked:
        errors.append(f"Cross-domain leakage detected: {leaked}")

    html_audit = audit.get("html_seo_audit") or {}
    ms = audit.get("masterpiece_score") or {}
    computed_sha = hashlib.sha256((html_text + "\x00" + md_text).encode("utf-8")).hexdigest() if (html_text or md_text) else ""
    content_sha = (
        str(summary.get("content_sha256") or audit.get("content_sha256") or computed_sha).strip()
    )
    word_count = (
        summary.get("word_count")
        or html_audit.get("word_count")
        or (audit.get("deliverable_summary") or {}).get("markdown_words")
        or 0
    )
    ssr_parity = (
        summary.get("ssr_token_parity")
        if summary.get("ssr_token_parity") is not None
        else (
            audit.get("ssr_token_parity")
            if audit.get("ssr_token_parity") is not None
            else (audit.get("deliverable_summary") or {}).get("ssr_token_parity")
        )
    )

    return {
        "verified": len(errors) == 0,
        "errors": errors,
        "file_count": len(file_sizes),
        "file_sizes": file_sizes,
        "seo_title": seo_head.get("title", ""),
        "canonical_url": seo_head.get("canonical_url", ""),
        "html_seo_score": html_audit.get("score_0_100"),
        "html_seo_passed": bool(html_audit.get("passed")),
        "masterpiece_score": ms.get("composite_score"),
        "masterpiece_tier": ms.get("tier"),
        "word_count": word_count,
        "ssr_token_parity": ssr_parity,
        "content_sha256": content_sha,
    }


def run_smoke_demo(
    *,
    output_dir: str | Path | None = None,
    cms_target: str | None = None,
    defer_media: bool = True,
    timeout_seconds: int = 180,
) -> dict[str, Any]:
    """Run `local_generate_article.py --dry-run` on both showcase briefs and verify outputs."""
    if not CLI_SCRIPT.exists():
        raise FileNotFoundError(f"local_generate_article.py not found at {CLI_SCRIPT}")

    t0 = time.perf_counter()
    if output_dir is not None and "\x00" in str(output_dir):
        raise ValueError(f"Invalid output_dir path: {output_dir!r}")
    out_root = Path(output_dir) if output_dir else DEFAULT_DEMO_OUTPUT_DIR
    out_root.mkdir(parents=True, exist_ok=True)

    article_reports: list[dict[str, Any]] = []
    all_passed = True

    for brief in SHOWCASE_BRIEFS:
        article_dir = out_root / brief["slug_dir"]
        eff_cms = cms_target or brief["cms_target"]
        cmd = [
            sys.executable,
            str(CLI_SCRIPT),
            "--keyword", brief["keyword"],
            "--location", brief["location"],
            "--site-base-url", brief["site_base_url"],
            "--site-description", brief["site_description"],
            "--topics-outcome", brief["topics_outcome"],
            "--archetype", brief["archetype"],
            "--output-dir", str(article_dir),
            "--dry-run",
            "--defer-media" if defer_media else "--no-defer-media",
            "--cms-target", eff_cms,
        ]
        t_item = time.perf_counter()
        proc = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            check=False,
            timeout=timeout_seconds,
        )
        item_ms = round((time.perf_counter() - t_item) * 1000.0, 2)

        cli_summary: dict[str, Any] = {}
        if proc.stdout.strip():
            try:
                parsed_stdout = json.loads(proc.stdout, parse_constant=_reject_non_finite_constant)
                cli_summary = parsed_stdout if isinstance(parsed_stdout, dict) else {"raw_stdout": proc.stdout[:500]}
            except (json.JSONDecodeError, ValueError):
                cli_summary = {"raw_stdout": proc.stdout[:500]}

        verification = verify_deliverable_dir(
            article_dir,
            keyword=brief["keyword"],
            forbidden_terms=brief["forbidden_cross_domain_terms"],
        )
        item_ok = proc.returncode == 0 and verification["verified"] and cli_summary.get("status") == "PASS"
        if not item_ok:
            all_passed = False

        article_reports.append(
            {
                "id": brief["id"],
                "domain_label": brief["domain_label"],
                "keyword": brief["keyword"],
                "archetype": brief["archetype"],
                "cms_target": eff_cms,
                "output_dir": str(article_dir),
                "returncode": proc.returncode,
                "status": "PASS" if item_ok else "FAIL",
                "elapsed_ms": item_ms,
                "verification": verification,
                "stderr": proc.stderr.strip() if proc.returncode != 0 else "",
            }
        )

    hashes = [r["verification"].get("content_sha256") for r in article_reports if r["verification"].get("content_sha256")]
    distinct_outputs = len(set(hashes)) == len(article_reports) and len(article_reports) == 2
    if not distinct_outputs:
        all_passed = False

    summary: dict[str, Any] = {
        "smoke_demo_version": SMOKE_DEMO_VERSION,
        "status": "PASS" if all_passed else "FAIL",
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "output_dir": str(out_root),
        "article_count": len(article_reports),
        "passed_count": sum(1 for r in article_reports if r["status"] == "PASS"),
        "distinct_content_hashes": distinct_outputs,
        "defer_media": bool(defer_media),
        "elapsed_ms": round((time.perf_counter() - t0) * 1000.0, 2),
        "articles": article_reports,
    }
    summary_path = out_root / "smoke_demo_summary.json"
    summary_path.write_text(json.dumps(summary, ensure_ascii=False, indent=2, allow_nan=False) + "\n", encoding="utf-8")
    summary["summary_file"] = str(summary_path)
    return summary


def build_arg_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Generate 2 subject-independent showcase articles locally via local_generate_article.py --dry-run."
    )
    parser.add_argument(
        "--output-dir",
        default=None,
        help="Target directory for showcase articles (default: data/local_articles/smoke_demo).",
    )
    parser.add_argument(
        "--cms-target",
        choices=("wordpress", "webflow", "shopify", "nextjs", "all"),
        default=None,
        help="Optional override CMS target for both showcase articles (default: brief-specific).",
    )
    parser.add_argument(
        "--defer-media",
        action=argparse.BooleanOptionalAction,
        default=True,
        help="Defer Stage L5 media generation (default: True; pass --no-defer-media to include L5).",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_arg_parser()
    args = parser.parse_args(argv)
    try:
        summary = run_smoke_demo(
            output_dir=args.output_dir,
            cms_target=args.cms_target,
            defer_media=bool(args.defer_media),
        )
        print(json.dumps(summary, ensure_ascii=False, indent=2, allow_nan=False))
        return 0 if summary.get("status") == "PASS" else 1
    except Exception as exc:  # noqa: BLE001
        print(json.dumps({"status": "ERROR", "error": str(exc)}, ensure_ascii=False, indent=2, allow_nan=False), file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
