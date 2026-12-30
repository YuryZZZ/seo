#!/usr/bin/env python3
"""
Turnkey 4-Archetype / 4-Domain Local Quality Benchmark for Enterprise Waterfall v3.

Executes all 4 supported content archetypes across 4 completely unrelated domains
in `--dry-run` mode through `scripts/local_generate_article.py` +
`scripts/local_cms_exporter.py`:

  1. `informational_blog`  — B2B SaaS FinOps
  2. `landing_page_sales`  — Healthcare Diagnostics
  3. `main_service_page`   — Renewable Energy Storage
  4. `technical_deep_dive` — Industrial Robotics

Verifies SEO audit, schema hygiene (zero retired FAQPage/HowTo), draft-safety
(zero auto-publish), distinct content hashes, and zero industry cross-contamination,
then writes `benchmark_scorecard.json` and `benchmark_scorecard.md`.

Zero external dependencies (Python 3 stdlib only). Zero GCP spend.
"""

from __future__ import annotations

import argparse
import importlib.util
import json
import math
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

BENCHMARK_VERSION = "1.0.0"

SCRIPT_DIR = Path(__file__).resolve().parent
WATERFALL_ROOT = SCRIPT_DIR.parent
DEFAULT_BENCHMARK_DIR = WATERFALL_ROOT / "data" / "local_articles" / "quality_benchmark"

BENCHMARK_SCENARIOS: tuple[dict[str, Any], ...] = (
    {
        "id": "01_informational_blog_finops",
        "domain": "B2B SaaS FinOps",
        "archetype": "informational_blog",
        "keyword": "kubernetes finops cost allocation",
        "location": "United States",
        "site_base_url": "https://finops.cloudledger.io",
        "site_description": (
            "CloudLedger is a B2B SaaS FinOps engineering platform helping platform teams "
            "cut Kubernetes cluster waste with namespace chargeback and GPU telemetry."
        ),
        "topics_outcome": (
            "Namespace chargeback, spot node autoscaling, GPU idle detection | "
            "Outcome: Book a 30-minute FinOps architecture review"
        ),
        "cms_target": "all",
        "signature_terms": ("kubernetes", "finops", "cloudledger"),
    },
    {
        "id": "02_landing_page_sales_healthcare",
        "domain": "Healthcare Diagnostics",
        "archetype": "landing_page_sales",
        "keyword": "point of care sepsis biomarker assay",
        "location": "United Kingdom",
        "site_base_url": "https://diagnostics.clincorehealth.org",
        "site_description": (
            "ClinCore Health develops rapid point-of-care immunoassay analyzers for hospital "
            "emergency departments requiring 15-minute triage turnaround."
        ),
        "topics_outcome": (
            "15-minute turnaround, procalcitonin sensitivity, CLIA-waived workflow | "
            "Outcome: Request a clinical validation kit"
        ),
        "cms_target": "all",
        "signature_terms": ("sepsis", "procalcitonin", "clincorehealth"),
    },
    {
        "id": "03_main_service_page_energy",
        "domain": "Renewable Energy Storage",
        "archetype": "main_service_page",
        "keyword": "utility scale battery energy storage systems",
        "location": "Germany",
        "site_base_url": "https://gridstorage.heliosvolt.io",
        "site_description": (
            "HeliosVolt engineers utility-scale lithium iron phosphate battery energy storage "
            "systems for grid frequency regulation and solar curtailment recovery."
        ),
        "topics_outcome": (
            "Grid-forming inverters, thermal runaway mitigation, ancillary revenue stacking | "
            "Outcome: Schedule a grid interconnection feasibility study"
        ),
        "cms_target": "all",
        "signature_terms": ("battery", "heliosvolt", "interconnection"),
    },
    {
        "id": "04_technical_deep_dive_robotics",
        "domain": "Industrial Robotics",
        "archetype": "technical_deep_dive",
        "keyword": "collaborative palletizing robot kinematics",
        "location": "Japan",
        "site_base_url": "https://robotics.kinetixfab.io",
        "site_description": (
            "KinetixFab builds ISO-10218 compliant collaborative palletizing arms with "
            "real-time torque sensing for high-mix warehouse fulfillment lines."
        ),
        "topics_outcome": (
            "Inverse kinematics solvers, ISO-10218 force limiting, end-of-arm vacuum tooling | "
            "Outcome: Download the kinematics SDK benchmark pack"
        ),
        "cms_target": "all",
        "signature_terms": ("palletizing", "kinematics", "kinetixfab"),
    },
)

_MOD_CACHE: dict[str, Any] = {}


def _load_sibling(key: str, filename: str) -> Any:
    if key in _MOD_CACHE:
        return _MOD_CACHE[key]
    path = SCRIPT_DIR / filename
    if not path.exists():
        raise FileNotFoundError(f"Required script not found: {path}")
    spec = importlib.util.spec_from_file_location(key, str(path))
    if spec is None or spec.loader is None:
        raise RuntimeError(f"Unable to load module spec from {path}")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    _MOD_CACHE[key] = mod
    return mod


def check_cross_contamination(
    rendered_text: str,
    *,
    scenario_id: str,
    all_scenarios: tuple[dict[str, Any], ...] = BENCHMARK_SCENARIOS,
) -> list[dict[str, Any]]:
    """Return any signature terms from OTHER scenarios that leaked into `rendered_text`."""
    lower = (rendered_text or "").lower()
    leaks: list[dict[str, Any]] = []
    for other in all_scenarios:
        if other["id"] == scenario_id:
            continue
        found = [term for term in other.get("signature_terms", ()) if term.lower() in lower]
        if found:
            leaks.append(
                {
                    "source_domain": other["domain"],
                    "source_id": other["id"],
                    "leaked_terms": found,
                }
            )
    return leaks


def render_scorecard_markdown(scorecard: dict[str, Any]) -> str:
    """Render a clean human-readable Markdown scorecard for the 4-archetype benchmark."""
    lines = [
        "# Waterfall Content OS — Local 4-Archetype Quality Benchmark Scorecard",
        "",
        f"- **Status:** `{scorecard['status']}`",
        f"- **Generated At:** `{scorecard['generated_at']}`",
        f"- **Archetypes Passed:** `{scorecard['passed_count']}/{scorecard['scenario_count']}`",
        f"- **Zero Cross-Contamination:** `{scorecard['zero_cross_contamination']}`",
        f"- **Distinct Content Hashes:** `{scorecard['distinct_content_hashes']}`",
        f"- **Draft-Safe & Zero Auto-Publish:** `{scorecard['all_draft_safe']}`",
        f"- **Average HTML SEO Score:** `{scorecard['avg_seo_audit_score']}`",
        f"- **Average Masterpiece Score:** `{scorecard['avg_masterpiece_score']}`",
        f"- **Total Elapsed:** `{scorecard['elapsed_ms']} ms`",
        "",
        "## Per-Archetype Results",
        "",
        "| Archetype | Domain | Keyword | Status | SEO Score | Masterpiece | Draft-Safe | Leaks | Release Files | Elapsed (ms) |",
        "|---|---|---|---|---:|---:|---|---:|---:|---:|",
    ]
    for r in scorecard.get("results", []):
        lines.append(
            f"| `{r['archetype']}` | {r['domain']} | {r['keyword']} | `{r['status']}` | "
            f"{r.get('seo_audit_score')} | {r.get('masterpiece_score')} ({r.get('masterpiece_tier')}) | "
            f"`{r.get('draft_safe_verified')}` | {len(r.get('cross_contamination_leaks') or [])} | "
            f"{r.get('release_file_count')} | {r.get('elapsed_ms')} |"
        )
    lines.append("")
    return "\n".join(lines)


def run_local_quality_benchmark(
    *,
    output_dir: str | Path | None = None,
    dry_run: bool = True,
    defer_media: bool = True,
    archetypes: list[str] | tuple[str, ...] | None = None,
) -> dict[str, Any]:
    """
    Execute the 4-archetype / 4-domain local benchmark through `local_generate_article`
    and `local_cms_exporter`, verify all gates, and write JSON + Markdown scorecards.
    """
    t0 = time.perf_counter()
    if output_dir is not None and "\x00" in str(output_dir):
        raise ValueError(f"Invalid output_dir path: {output_dir!r}")
    out_root = Path(output_dir) if output_dir else DEFAULT_BENCHMARK_DIR
    out_root.mkdir(parents=True, exist_ok=True)

    article_cli = _load_sibling("bench_local_generate_article", "local_generate_article.py")
    cms_exporter = _load_sibling("bench_local_cms_exporter", "local_cms_exporter.py")

    selected = list(BENCHMARK_SCENARIOS)
    if archetypes:
        wanted = set(archetypes)
        selected = [s for s in selected if s["archetype"] in wanted]
        if not selected:
            raise ValueError(f"No benchmark scenarios match archetypes={sorted(wanted)}")

    results: list[dict[str, Any]] = []
    hashes: list[str] = []

    for scenario in selected:
        t_item = time.perf_counter()
        article_dir = out_root / scenario["id"] / "article"
        release_dir = out_root / scenario["id"] / "release_pack"

        gen_res = article_cli.generate_single_article(
            keyword=scenario["keyword"],
            location=scenario["location"],
            site_base_url=scenario["site_base_url"],
            site_description=scenario["site_description"],
            topics_outcome=scenario["topics_outcome"],
            archetype=scenario["archetype"],
            output_dir=article_dir,
            dry_run=dry_run,
            defer_media=defer_media,
            cms_target=scenario["cms_target"],
        )
        gen_summary = gen_res["summary"] if isinstance(gen_res, dict) and "summary" in gen_res else gen_res

        release_manifest = cms_exporter.export_local_cms_release_pack(
            input_dir=article_dir,
            output_dir=release_dir,
            strict_seo_audit=True,
        )

        html_text = (article_dir / "article.html").read_text(encoding="utf-8")
        md_text = (article_dir / "article.md").read_text(encoding="utf-8")
        combined_text = html_text + "\n" + md_text

        leaks = check_cross_contamination(
            combined_text,
            scenario_id=scenario["id"],
            all_scenarios=BENCHMARK_SCENARIOS,
        )
        keyword_present = scenario["keyword"].lower() in combined_text.lower()

        art_meta = (release_manifest.get("articles") or [{}])[0]
        content_sha = str(art_meta.get("content_sha256") or "")
        if content_sha:
            hashes.append(content_sha)

        release_files_present = all(
            (release_dir / fname).is_file() and (release_dir / fname).stat().st_size > 0
            for fname in cms_exporter.RELEASE_PACK_FILES
        )
        item_ok = (
            gen_summary.get("status") == "PASS"
            and release_manifest.get("status") == "PASS"
            and release_manifest.get("auto_publish") is False
            and release_manifest.get("draft_safe_verified") is True
            and release_manifest.get("retired_schema_absent") is True
            and bool(art_meta.get("seo_audit_passed"))
            and release_files_present
            and keyword_present
            and len(leaks) == 0
        )

        results.append(
            {
                "id": scenario["id"],
                "domain": scenario["domain"],
                "archetype": scenario["archetype"],
                "keyword": scenario["keyword"],
                "status": "PASS" if item_ok else "FAIL",
                "article_dir": str(article_dir),
                "release_dir": str(release_dir),
                "seo_audit_score": art_meta.get("seo_audit_score"),
                "seo_audit_passed": bool(art_meta.get("seo_audit_passed")),
                "masterpiece_score": art_meta.get("masterpiece_score"),
                "masterpiece_tier": art_meta.get("masterpiece_tier"),
                "word_count": art_meta.get("word_count", 0),
                "content_sha256": content_sha,
                "draft_safe_verified": bool(release_manifest.get("draft_safe_verified")),
                "auto_publish": bool(release_manifest.get("auto_publish")),
                "retired_schema_absent": bool(release_manifest.get("retired_schema_absent")),
                "release_file_count": len(cms_exporter.RELEASE_PACK_FILES) if release_files_present else 0,
                "keyword_present": keyword_present,
                "cross_contamination_leaks": leaks,
                "elapsed_ms": round((time.perf_counter() - t_item) * 1000.0, 2),
            }
        )

    passed_count = sum(1 for r in results if r["status"] == "PASS")
    zero_leaks = all(len(r["cross_contamination_leaks"]) == 0 for r in results)
    all_draft_safe = all(r["draft_safe_verified"] and not r["auto_publish"] for r in results)
    distinct_hashes = len(set(hashes)) == len(results) and len(results) > 0

    seo_scores = [
        float(r["seo_audit_score"])
        for r in results
        if not isinstance(r.get("seo_audit_score"), bool)
        and isinstance(r.get("seo_audit_score"), (int, float))
        and math.isfinite(float(r["seo_audit_score"]))
    ]
    ms_scores = [
        float(r["masterpiece_score"])
        for r in results
        if not isinstance(r.get("masterpiece_score"), bool)
        and isinstance(r.get("masterpiece_score"), (int, float))
        and math.isfinite(float(r["masterpiece_score"]))
    ]

    overall_ok = (
        passed_count == len(results)
        and len(results) > 0
        and zero_leaks
        and all_draft_safe
        and distinct_hashes
    )

    scorecard: dict[str, Any] = {
        "benchmark_version": BENCHMARK_VERSION,
        "status": "PASS" if overall_ok else "FAIL",
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "output_dir": str(out_root),
        "dry_run": bool(dry_run),
        "defer_media": bool(defer_media),
        "scenario_count": len(results),
        "passed_count": passed_count,
        "failed_count": len(results) - passed_count,
        "zero_cross_contamination": zero_leaks,
        "all_draft_safe": all_draft_safe,
        "distinct_content_hashes": distinct_hashes,
        "avg_seo_audit_score": round(sum(seo_scores) / len(seo_scores), 2) if seo_scores else None,
        "avg_masterpiece_score": round(sum(ms_scores) / len(ms_scores), 2) if ms_scores else None,
        "elapsed_ms": round((time.perf_counter() - t0) * 1000.0, 2),
        "results": results,
    }

    json_path = out_root / "benchmark_scorecard.json"
    md_path = out_root / "benchmark_scorecard.md"
    json_path.write_text(json.dumps(scorecard, ensure_ascii=False, indent=2, allow_nan=False) + "\n", encoding="utf-8")
    md_path.write_text(render_scorecard_markdown(scorecard), encoding="utf-8")
    scorecard["scorecard_json"] = str(json_path)
    scorecard["scorecard_md"] = str(md_path)
    return scorecard


def build_arg_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Run the 4-archetype / 4-domain local quality benchmark through local_generate_article + local_cms_exporter."
    )
    parser.add_argument(
        "--output-dir",
        default=None,
        help="Output directory for benchmark artifacts and scorecards.",
    )
    parser.add_argument(
        "--dry-run",
        action=argparse.BooleanOptionalAction,
        default=True,
        help="Execute deterministic offline dry-run mode (default: True).",
    )
    parser.add_argument(
        "--defer-media",
        action=argparse.BooleanOptionalAction,
        default=True,
        help="Defer Stage L5 media generation (default: True).",
    )
    parser.add_argument(
        "--archetypes",
        nargs="+",
        choices=("informational_blog", "landing_page_sales", "main_service_page", "technical_deep_dive"),
        default=None,
        help="Optional subset of archetypes to run (default: all 4).",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_arg_parser()
    args = parser.parse_args(argv)
    try:
        scorecard = run_local_quality_benchmark(
            output_dir=args.output_dir,
            dry_run=bool(args.dry_run),
            defer_media=bool(args.defer_media),
            archetypes=args.archetypes,
        )
        print(json.dumps(scorecard, ensure_ascii=False, indent=2, allow_nan=False))
        return 0 if scorecard.get("status") == "PASS" else 1
    except Exception as exc:  # noqa: BLE001
        print(
            json.dumps({"status": "ERROR", "error": str(exc)}, ensure_ascii=False, indent=2, allow_nan=False),
            file=sys.stderr,
        )
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
