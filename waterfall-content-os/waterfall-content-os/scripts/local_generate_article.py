#!/usr/bin/env python3
"""
Turnkey Local PC Article & Excel/CSV Batch Generator CLI for Enterprise Waterfall v3.

Runs the full 60-column L1-L7 Waterfall pipeline directly on a local machine
(zero external dependencies, zero GCP/gcloud calls) for ANY subject:
  - Single keyword brief mode (`--keyword ...`)
  - Multi-row CSV / Excel batch mode (`--batch-csv <path>`)

Writes a clean, publish-ready deliverable folder to `--output-dir`:
  - article.html
  - article.md
  - seo_head.json
  - schema_graph.json
  - deliverable_bundle.json
  - audit_and_score.json
  - summary.json

Prints a clean JSON summary to stdout.
"""

from __future__ import annotations

import argparse
import base64
import hashlib
import importlib.util
import json
import os
import re
import sys
import time
import urllib.parse
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

CLI_VERSION = "1.1.0"
MIN_VERIFIED_EVIDENCE_ITEMS = 3

SCRIPT_DIR = Path(__file__).resolve().parent
WATERFALL_ROOT = SCRIPT_DIR.parent
DEFAULT_ARTICLES_ROOT = WATERFALL_ROOT / "data" / "local_articles"

SUPPORTED_ARCHETYPES: tuple[str, ...] = (
    "informational_blog",
    "landing_page_sales",
    "main_service_page",
    "technical_deep_dive",
)

CMS_TARGET_MAP: dict[str, tuple[str, ...]] = {
    "wordpress": ("wordpress_rest_v2",),
    "webflow": ("webflow_cms_v2",),
    "shopify": ("shopify_os2",),
    "nextjs": ("nextjs_app_router",),
    "all": (
        "wordpress_rest_v2",
        "webflow_cms_v2",
        "shopify_os2",
        "nextjs_app_router",
    ),
}

_MODULE_CACHE: dict[str, Any] = {}


def _load_sibling_module(module_name: str, filename: str) -> Any:
    """Lazy-load a sibling production script from `scripts/` without mutating sys.path."""
    if module_name in _MODULE_CACHE:
        return _MODULE_CACHE[module_name]
    path = SCRIPT_DIR / filename
    if not path.exists():
        raise FileNotFoundError(f"Required production script not found: {path}")
    spec = importlib.util.spec_from_file_location(module_name, str(path))
    if spec is None or spec.loader is None:
        raise RuntimeError(f"Unable to load module spec for {path}")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    _MODULE_CACHE[module_name] = mod
    return mod


def get_stage_runner() -> Any:
    return _load_sibling_module(
        "wf_local_stage_runner", "run_enterprise_waterfall_7stage.py"
    )


def get_deliverable_assembler() -> Any:
    return _load_sibling_module(
        "wf_local_deliverable_assembler", "assemble_masterpiece_deliverable.py"
    )


def get_masterpiece_scorer() -> Any:
    return _load_sibling_module(
        "wf_local_masterpiece_scorer", "masterpiece_scorer.py"
    )


def get_excel_batch_runner() -> Any:
    return _load_sibling_module(
        "wf_local_excel_batch_runner", "excel_batch_runner.py"
    )


def get_site_discovery() -> Any:
    return _load_sibling_module("wf_local_site_discovery", "site_discovery.py")


def slugify(text: str, fallback: str = "article") -> str:
    """Generate a deterministic URL/filesystem-safe slug."""
    cleaned = re.sub(r"[^a-z0-9]+", "-", (text or "").strip().lower()).strip("-")
    return cleaned[:72] or fallback


def parse_topics_outcome(raw: str) -> tuple[str, str]:
    """Split `--topics-outcome` into (topic, desired_outcome) cleanly."""
    text = (raw or "").strip()
    if not text:
        return "", ""
    # Explicit "Outcome:" marker
    m = re.search(r"\boutcome\s*:\s*", text, flags=re.IGNORECASE)
    if m:
        topic_part = text[: m.start()].strip(" |;->\t\n")
        outcome_part = text[m.end() :].strip(" |;->\t\n")
        return topic_part or text, outcome_part
    for sep in ("->", "|", ";"):
        if sep in text:
            left, right = text.split(sep, 1)
            return left.strip(), right.strip()
    return text, ""


def _write_text_tracked(
    out_dir: Path, name: str, content: str, written: list[dict[str, Any]]
) -> Path:
    path = out_dir / name
    payload = content.encode("utf-8")
    path.write_bytes(payload)
    written.append(
        {
            "name": name,
            "path": str(path),
            "bytes": len(payload),
            "sha256": hashlib.sha256(payload).hexdigest(),
        }
    )
    return path


def _reject_non_finite_constant(token: str) -> Any:
    raise ValueError(f"Non-finite JSON constant not allowed: {token!r}")


def _validate_path_str(raw: str | Path, label: str) -> Path:
    text = str(raw)
    if not text.strip() or "\x00" in text:
        raise ValueError(f"Invalid {label} path: {raw!r}")
    return Path(raw)


def _validate_evidence_file_path(raw: str | Path) -> Path:
    """Validate `--evidence-file` path against null bytes, control chars, and `..` traversal."""
    text = str(raw)
    if not text.strip() or any(ord(ch) < 32 or ord(ch) == 127 for ch in text):
        raise ValueError(f"Invalid evidence_file path: {raw!r}")
    path = Path(text)
    if ".." in path.parts:
        raise ValueError(f"evidence_file path must not contain parent traversal ('..'): {raw!r}")
    resolved = path.expanduser().resolve()
    if not resolved.exists() or not resolved.is_file():
        raise FileNotFoundError(f"Evidence file not found: {resolved}")
    return resolved


def _validate_site_url(raw: str) -> str:
    """Validate optional `--site-url` / `--site-base-url` safely (guarded urlsplit + .port)."""
    cleaned = (raw or "").strip()
    if not cleaned:
        return ""
    if any(ord(ch) < 32 or ord(ch) == 127 for ch in cleaned):
        raise ValueError(f"Invalid site URL (control characters not allowed): {raw!r}")
    try:
        parsed = urllib.parse.urlsplit(cleaned)
        _ = parsed.port
    except ValueError as exc:
        raise ValueError(f"Malformed site URL {raw!r}: {exc}") from exc
    if parsed.scheme.lower() not in ("http", "https") or not parsed.hostname:
        raise ValueError(f"Site URL must use http(s) with a valid hostname: {raw!r}")
    return cleaned.rstrip("/")


def _extract_unverified_fingerprints(raw_payload: Any) -> set[str]:
    """Identify statements explicitly marked `verified=False` in raw evidence JSON."""
    unverified: set[str] = set()
    items: list[Any] = []
    if isinstance(raw_payload, list):
        items = raw_payload
    elif isinstance(raw_payload, dict):
        for key in ("first_party_evidence", "canonical_items", "evidence", "items", "entries", "records"):
            val = raw_payload.get(key)
            if isinstance(val, list):
                items = val
                break
        else:
            items = [raw_payload]

    for entry in items:
        if isinstance(entry, dict) and entry.get("verified") is False:
            for st_key in ("statement", "claim", "fact", "text", "detail", "description", "summary", "content"):
                val = entry.get(st_key)
                if isinstance(val, str) and val.strip():
                    unverified.add(val.strip().lower())
                    break
    return unverified


def load_and_normalize_evidence(
    *,
    evidence_file: str | Path | None = None,
    first_party_evidence: Any = None,
) -> dict[str, Any]:
    """Load strict RFC-8259 evidence JSON (if given) and normalize via `site_discovery`."""
    raw_payload: Any = first_party_evidence
    source_file_str = ""
    if evidence_file is not None:
        resolved = _validate_evidence_file_path(evidence_file)
        source_file_str = str(resolved)
        raw_text = resolved.read_text(encoding="utf-8")
        try:
            raw_payload = json.loads(raw_text, parse_constant=_reject_non_finite_constant)
        except (ValueError, RecursionError) as exc:
            raise ValueError(f"Invalid or non-finite JSON in evidence_file '{resolved}': {exc}") from exc
        if not isinstance(raw_payload, (dict, list)):
            raise ValueError("evidence_file root must be a JSON object or array.")

    sd = get_site_discovery()
    normalized = sd.normalize_first_party_evidence(raw_payload)
    canonical_items: list[dict[str, str]] = list(normalized.get("canonical_items") or [])
    rich_items: list[dict[str, Any]] = list(normalized.get("rich_items") or [])
    unverified_statements = _extract_unverified_fingerprints(raw_payload)

    verified_items: list[dict[str, str]] = []
    verified_categories: set[str] = set()
    verified_sources: set[str] = set()
    for idx, item in enumerate(canonical_items):
        stmt = (item.get("statement") or "").strip()
        src = (item.get("source") or "").strip()
        if not stmt or not src:
            continue
        if stmt.lower() in unverified_statements:
            continue
        verified_items.append(item)
        verified_sources.add(src)
        explicit_type = (item.get("type") or "").strip().lower()
        inferred_cat = (
            rich_items[idx].get("category")
            if idx < len(rich_items) and isinstance(rich_items[idx], dict)
            else ""
        )
        cat = explicit_type if (explicit_type and explicit_type != "other") else (inferred_cat or "other")
        verified_categories.add(str(cat))

    return {
        "evidence_file": source_file_str,
        "normalized": normalized,
        "canonical_items": canonical_items,
        "verified_items": verified_items,
        "verified_count": len(verified_items),
        "total_canonical_count": len(canonical_items),
        "verified_categories": sorted(verified_categories),
        "verified_sources": sorted(verified_sources),
    }


def render_first_party_evidence_block(
    items: list[dict[str, str]],
    *,
    keyword: str,
    site_url: str = "",
) -> str:
    """Render cited first-party evidence items as deterministic Markdown prose for L4-904."""
    if not items:
        return ""
    header_scope = f" for {site_url}" if site_url else ""
    lines: list[str] = [
        f"### Verified First-Party Proof, Case Evidence & Data{header_scope}",
        "",
        f"The following first-party evidence points substantiate our guidance on {keyword.strip() or 'this topic'} "
        "using verified internal records and cited primary sources:",
        "",
    ]
    for item in items:
        ev_type = (item.get("type") or "evidence").replace("_", " ").title()
        stmt = (item.get("statement") or "").strip()
        src = (item.get("source") or "").strip()
        if src:
            lines.append(f"- **{ev_type}:** {stmt} *(Source: {src})*")
        else:
            lines.append(f"- **{ev_type}:** {stmt}")
    lines.append("")
    return "\n".join(lines)


def evaluate_evidence_gates(
    evidence_info: dict[str, Any],
    *,
    l4_904_text: str,
) -> dict[str, Any]:
    """Compute deterministic L4-904, L6-501 evidence readiness, and L6-502 publish gate."""
    verified_items: list[dict[str, str]] = list(evidence_info.get("verified_items") or [])
    verified_count = len(verified_items)
    total_canonical = int(evidence_info.get("total_canonical_count") or 0)
    categories = list(evidence_info.get("verified_categories") or [])
    sources = list(evidence_info.get("verified_sources") or [])

    l4_lower = (l4_904_text or "").lower()
    grounded_count = 0
    for item in verified_items:
        stmt = (item.get("statement") or "").strip().lower()
        src = (item.get("source") or "").strip().lower()
        if stmt and stmt in l4_lower and (not src or src in l4_lower):
            grounded_count += 1

    grounded_in_l4_904 = verified_count > 0 and grounded_count == verified_count
    has_insufficient_marker = "insufficient_evidence" in l4_lower

    l4_904_status = (
        "PASS"
        if (verified_count >= MIN_VERIFIED_EVIDENCE_ITEMS and grounded_in_l4_904 and not has_insufficient_marker)
        else "INSUFFICIENT_EVIDENCE"
    )

    count_pts = min(verified_count, MIN_VERIFIED_EVIDENCE_ITEMS) / MIN_VERIFIED_EVIDENCE_ITEMS * 60.0
    diversity_pts = min(len(categories), 3) / 3.0 * 25.0
    grounding_pts = (grounded_count / verified_count * 15.0) if verified_count > 0 else 0.0
    readiness_score = round(count_pts + diversity_pts + grounding_pts, 2)
    l6_501_status = "PASS" if (l4_904_status == "PASS" and readiness_score >= 75.0) else "FAIL"
    # Never auto-publish: passing L4-904 + L6-501 yields READY_FOR_HUMAN_REVIEW, else BLOCKED.
    l6_502_publish_gate = (
        "READY_FOR_HUMAN_REVIEW"
        if (l4_904_status == "PASS" and l6_501_status == "PASS")
        else "BLOCKED"
    )

    return {
        "l4_904_status": l4_904_status,
        "evidence_items_used": verified_count if verified_count > 0 else total_canonical,
        "l6_501_evidence_readiness": {
            "status": l6_501_status,
            "score": readiness_score,
            "verified_count": verified_count,
            "total_canonical_count": total_canonical,
            "min_required": MIN_VERIFIED_EVIDENCE_ITEMS,
            "categories_covered": categories,
            "sources_count": len(sources),
            "grounded_count": grounded_count,
            "grounded_in_l4_904": grounded_in_l4_904,
        },
        "l6_502_publish_gate": l6_502_publish_gate,
    }


def _write_json_tracked(
    out_dir: Path, name: str, obj: Any, written: list[dict[str, Any]]
) -> Path:
    serialized = json.dumps(obj, ensure_ascii=False, indent=2, allow_nan=False) + "\n"
    return _write_text_tracked(out_dir, name, serialized, written)


def _extract_meta_description(fields: dict[str, Any], html_text: str) -> str:
    raw = fields.get("L4-302")
    if isinstance(raw, str) and raw.strip():
        return raw.strip()
    if isinstance(raw, dict):
        for k in ("meta_description", "description", "text", "value"):
            if isinstance(raw.get(k), str) and raw[k].strip():
                return raw[k].strip()
    m = re.search(
        r'<meta\s+name=["\']description["\']\s+content=["\']([^"\']*)["\']',
        html_text or "",
        flags=re.IGNORECASE,
    )
    return m.group(1).strip() if m else ""


def _extract_og_image(html_text: str) -> str:
    m = re.search(
        r'<meta\s+property=["\']og:image["\']\s+content=["\']([^"\']*)["\']',
        html_text or "",
        flags=re.IGNORECASE,
    )
    return m.group(1).strip() if m else ""


def generate_single_article(
    *,
    keyword: str,
    location: str = "Global",
    site_base_url: str = "",
    site_url: str = "",
    site_description: str = "",
    topics_outcome: str = "",
    archetype: str = "informational_blog",
    output_dir: str | Path | None = None,
    dry_run: bool = False,
    defer_media: bool = True,
    cms_target: str = "all",
    analysis_date: str | None = None,
    executor: Callable[[dict[str, Any], dict[str, Any], str, dict[str, Any]], Any]
    | None = None,
    extra_initial_inputs: dict[str, Any] | None = None,
    source_text: str = "",
    excel_base_brief: Any = None,
    excel_row: Any = None,
    evidence_file: str | Path | None = None,
    first_party_evidence: Any = None,
    webpage_kind: str = "",
    fill_all_columns: bool = False,
    auto_crawl_site: bool = False,
    write_excel_export: bool | None = None,
) -> dict[str, Any]:
    """
    Execute the 7-stage Enterprise Waterfall pipeline for a single subject,
    compile publish-ready deliverables + CMS import pack + HTML SEO audit +
    Masterpiece score, and write all 7 structured files to `output_dir`
    (plus 63-column `webpage_63col.xlsx` + `webpage_63col.csv` when `fill_all_columns` or `write_excel_export` is enabled).
    """
    if cms_target not in CMS_TARGET_MAP:
        raise ValueError(
            f"Unsupported cms_target '{cms_target}'. Choose from: {tuple(CMS_TARGET_MAP.keys())}"
        )
    if not (keyword or "").strip() and not excel_base_brief and not excel_row:
        raise ValueError("A non-empty --keyword is required in single-article mode.")

    t0 = time.perf_counter()
    runner = get_stage_runner()
    assembler = get_deliverable_assembler()
    scorer = get_masterpiece_scorer()

    wp_profile = runner.resolve_webpage_profile(webpage_kind or archetype)
    resolved_archetype = wp_profile["canonical_archetype"]
    resolved_webpage_kind = wp_profile["webpage_kind"]
    eff_defer_media = False if (fill_all_columns and defer_media is None) else bool(defer_media)
    eff_write_excel = bool(fill_all_columns) if write_excel_export is None else bool(write_excel_export)

    topic, desired_outcome = parse_topics_outcome(topics_outcome)
    initial_inputs: dict[str, Any] = dict(extra_initial_inputs or {})

    validated_site_url = _validate_site_url(site_url) if (site_url or "").strip() else ""
    clean_base_url = (site_base_url or "").strip().rstrip("/") or validated_site_url
    effective_site_url = validated_site_url or clean_base_url
    if clean_base_url:
        initial_inputs["site_base_url"] = clean_base_url
        initial_inputs.setdefault("L1-007", clean_base_url)
    if effective_site_url:
        initial_inputs["site_url"] = effective_site_url
    if topics_outcome.strip():
        initial_inputs.setdefault("L1-904", topics_outcome.strip())

    # Load & normalize first-party evidence (from --evidence-file, programmatic arg, or initial_inputs)
    raw_fpe = (
        first_party_evidence
        if first_party_evidence is not None
        else initial_inputs.get("first_party_evidence")
    )
    evidence_info = load_and_normalize_evidence(
        evidence_file=evidence_file,
        first_party_evidence=raw_fpe,
    )
    canonical_evidence: list[dict[str, str]] = list(evidence_info.get("canonical_items") or [])
    if canonical_evidence:
        initial_inputs["first_party_evidence"] = canonical_evidence

    # Fetch stage manifest for traceability
    manifest = runner.get_stage_manifest(resolved_archetype)

    # 1. Execute 60-column L1-L7 Waterfall pipeline
    pipeline_result = runner.run_pipeline(
        content_type=resolved_archetype,
        keyword=keyword.strip(),
        location=(location or "Global").strip(),
        analysis_date=analysis_date,
        start_stage=1,
        end_stage=7,
        dry_run=dry_run,
        initial_inputs=initial_inputs or None,
        executor=executor,
        topic=topic,
        desired_outcome=desired_outcome,
        source_text=source_text,
        site_description=(site_description or "").strip(),
        excel_base_brief=excel_base_brief,
        excel_row=excel_row,
        defer_media=eff_defer_media,
        webpage_kind=resolved_webpage_kind,
        fill_all_columns=bool(fill_all_columns),
        auto_crawl_site=bool(auto_crawl_site),
    )

    # 1b. Deterministically inject normalized first-party evidence into L1-000 & L4-904
    #     so compiled article.md and article.html cite the real supplied proof points.
    fields = pipeline_result.get("fields")
    if not isinstance(fields, dict):
        fields = {}
        pipeline_result["fields"] = fields
    if isinstance(fields.get("L1-000"), dict):
        fields["L1-000"]["first_party_evidence"] = canonical_evidence
        if effective_site_url:
            fields["L1-000"].setdefault("site_url", effective_site_url)

    items_to_render = evidence_info["verified_items"] or canonical_evidence
    evidence_block = render_first_party_evidence_block(
        items_to_render,
        keyword=str(pipeline_result.get("keyword") or keyword),
        site_url=effective_site_url,
    )
    existing_l4_904 = str(fields.get("L4-904") or "").strip()
    if evidence_block:
        if not existing_l4_904 or "INSUFFICIENT_EVIDENCE" in existing_l4_904.upper():
            fields["L4-904"] = evidence_block.strip()
        elif not all(
            (item.get("statement") or "").strip().lower() in existing_l4_904.lower()
            for item in items_to_render
            if (item.get("statement") or "").strip()
        ):
            fields["L4-904"] = f"{evidence_block.strip()}\n\n{existing_l4_904}"

    evidence_gate_report = evaluate_evidence_gates(
        evidence_info,
        l4_904_text=str(fields.get("L4-904") or ""),
    )

    # 2. Score via production masterpiece_scorer (re-score when evidence modified L4-904)
    masterpiece_score = pipeline_result.get("masterpiece_score")
    if evidence_block or not isinstance(masterpiece_score, dict):
        masterpiece_score = scorer.score_pipeline_output(pipeline_result)
        pipeline_result["masterpiece_score"] = masterpiece_score

    # 3. Compile deliverables (Markdown, SSR HTML, Media/Voice pack, Commerce pack)
    compiled = assembler.compile_deliverables(
        pipeline_result, site_base_url=clean_base_url or None
    )
    compiled_summary = dict(compiled.get("summary") or {})
    html_text = str(compiled.get("masterpiece_page_ssr_html") or "")
    md_text = str(compiled.get("masterpiece_page_md") or "")
    fields = pipeline_result.get("fields") or {}

    resolved_slug = slugify(
        str(compiled_summary.get("slug") or pipeline_result.get("keyword") or keyword)
    )
    target_dir = (
        _validate_path_str(output_dir, "output_dir")
        if output_dir is not None
        else DEFAULT_ARTICLES_ROOT / resolved_slug
    )
    target_dir.mkdir(parents=True, exist_ok=True)

    # 4. Build SEO head metadata + clean JSON-LD @graph + CMS import pack + HTML SEO audit
    seo_title = str(
        compiled_summary.get("seo_title")
        or fields.get("L4-301")
        or pipeline_result.get("keyword")
        or keyword
    ).strip()
    meta_description = _extract_meta_description(fields, html_text)
    canonical_url = str(compiled_summary.get("canonical_url") or "").strip()
    og_image = _extract_og_image(html_text)

    json_ld_graph, stripped_schema_types, ld_source = assembler.build_json_ld(
        fields, seo_title, meta_description, canonical_url
    )

    content_sha256 = assembler.compute_content_sha256(html_text, md_text)
    seo_head_meta: dict[str, Any] = {
        "title": seo_title,
        "description": meta_description,
        "slug": resolved_slug,
        "canonical_url": canonical_url,
        "og_type": "article",
        "og_title": seo_title,
        "og_description": meta_description,
        "og_image": og_image,
        "robots": "index,follow,max-image-preview:large,max-snippet:-1",
        "content_sha256": content_sha256,
    }
    seo_head_meta["head_tags_html"] = assembler.compile_seo_head_tags(
        {**seo_head_meta, "json_ld_graph": json_ld_graph}
    )

    resolved_cms_targets = CMS_TARGET_MAP[cms_target]
    cms_import_pack = assembler.compile_multi_cms_import_pack(
        pipeline_result, assembled=compiled, targets=resolved_cms_targets
    )

    html_seo_audit = assembler.audit_rendered_html_seo(html_text)

    # 5. Assemble bundle & audit payloads
    deliverable_bundle: dict[str, Any] = {
        "cli_version": CLI_VERSION,
        "assembler_version": compiled_summary.get("assembler_version"),
        "content_type": pipeline_result.get("content_type", archetype),
        "keyword": pipeline_result.get("keyword", keyword),
        "location": pipeline_result.get("location", location),
        "slug": resolved_slug,
        "canonical_url": canonical_url,
        "dry_run": bool(dry_run),
        "defer_media": bool(defer_media),
        "cms_target_requested": cms_target,
        "cms_targets_resolved": list(resolved_cms_targets),
        "stage_manifest": {
            "orchestrator": manifest.get("orchestrator"),
            "content_type": manifest.get("content_type"),
            "stages": [
                {
                    "stage_level": s.get("stage_level"),
                    "node_id": s.get("node_id"),
                    "node_name": s.get("node_name"),
                    "active_field_count": s.get("active_field_count"),
                }
                for s in (manifest.get("stages") or [])
            ],
        },
        "cms_import_pack": cms_import_pack,
        "media_and_voice_production_pack": compiled.get(
            "media_and_voice_production_pack", {}
        ),
        "agentic_commerce_and_paid_pack": compiled.get(
            "agentic_commerce_and_paid_pack", {}
        ),
        "assembler_summary": compiled_summary,
        "fields_count": len(fields),
        "fields": fields,
    }

    audit_and_score: dict[str, Any] = {
        "cli_version": CLI_VERSION,
        "status": pipeline_result.get("status", "UNKNOWN"),
        "dry_run": bool(dry_run),
        "defer_media": bool(defer_media),
        "content_type": pipeline_result.get("content_type", archetype),
        "keyword": pipeline_result.get("keyword", keyword),
        "html_seo_audit": html_seo_audit,
        "masterpiece_score": masterpiece_score,
        "validation_summary": pipeline_result.get("validation_summary", {}),
        "stage_reports": pipeline_result.get("stage_reports", []),
        "ssr_token_parity": compiled_summary.get("ssr_token_parity"),
        "ssr_token_parity_ok": compiled_summary.get("ssr_token_parity_ok"),
        "json_ld_source": ld_source,
        "json_ld_graph_nodes": compiled_summary.get("json_ld_graph_nodes", 0),
        "retired_schema_types_stripped": sorted(set(stripped_schema_types)),
        "retired_schema_types_in_output": compiled_summary.get(
            "retired_schema_types_in_output", []
        ),
        "l4_904_status": evidence_gate_report["l4_904_status"],
        "evidence_items_used": evidence_gate_report["evidence_items_used"],
        "l6_501_evidence_readiness": evidence_gate_report["l6_501_evidence_readiness"],
        "l6_502_publish_gate": evidence_gate_report["l6_502_publish_gate"],
    }

    # 6. Write all deliverable files
    written_files: list[dict[str, Any]] = []
    _write_text_tracked(target_dir, "article.html", html_text, written_files)
    _write_text_tracked(target_dir, "article.md", md_text, written_files)
    _write_json_tracked(target_dir, "seo_head.json", seo_head_meta, written_files)
    _write_json_tracked(target_dir, "schema_graph.json", json_ld_graph, written_files)
    _write_json_tracked(
        target_dir, "deliverable_bundle.json", deliverable_bundle, written_files
    )
    _write_json_tracked(
        target_dir, "audit_and_score.json", audit_and_score, written_files
    )
    excel_fill_count: int | None = None
    if eff_write_excel:
        batch_runner = get_excel_batch_runner()
        excel_exp = batch_runner.build_single_row_excel_export(pipeline_result)
        excel_fill_count = int(excel_exp["filled_column_count"])
        _write_text_tracked(target_dir, "webpage_63col.csv", excel_exp["exported_csv"], written_files)
        xlsx_bytes = base64.b64decode(excel_exp["exported_xlsx_base64"].encode("ascii"))
        xlsx_path = target_dir / "webpage_63col.xlsx"
        xlsx_path.write_bytes(xlsx_bytes)
        written_files.append(
            {
                "name": "webpage_63col.xlsx",
                "path": str(xlsx_path),
                "bytes": len(xlsx_bytes),
                "sha256": hashlib.sha256(xlsx_bytes).hexdigest(),
            }
        )

    elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 2)
    summary_obj: dict[str, Any] = {
        "cli_version": CLI_VERSION,
        "mode": "single",
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "status": pipeline_result.get("status", "UNKNOWN"),
        "dry_run": bool(dry_run),
        "defer_media": bool(eff_defer_media),
        "fill_all_columns": bool(fill_all_columns),
        "webpage_kind": pipeline_result.get("webpage_kind", resolved_webpage_kind),
        "filled_column_count": excel_fill_count if excel_fill_count is not None else len(fields),
        "media_status": pipeline_result.get("media_status"),
        "archetype": pipeline_result.get("content_type", resolved_archetype),
        "keyword": pipeline_result.get("keyword", keyword),
        "location": pipeline_result.get("location", location),
        "site_base_url": clean_base_url,
        "slug": resolved_slug,
        "canonical_url": canonical_url,
        "seo_title": seo_title,
        "cms_target": cms_target,
        "cms_targets_resolved": list(resolved_cms_targets),
        "metrics": {
            "markdown_words": compiled_summary.get("markdown_words", 0),
            "markdown_chars": len(md_text),
            "html_chars": len(html_text),
            "html_word_count": html_seo_audit.get("word_count", 0),
            "ssr_token_parity": compiled_summary.get("ssr_token_parity"),
            "ssr_token_parity_ok": compiled_summary.get("ssr_token_parity_ok"),
            "json_ld_graph_nodes": compiled_summary.get("json_ld_graph_nodes", 0),
            "fields_generated": len(fields),
            "content_sha256": content_sha256,
        },
        "masterpiece_score": {
            "composite_score": masterpiece_score.get("composite_score"),
            "tier": masterpiece_score.get("tier"),
            "scoring_mode": masterpiece_score.get("scoring_mode"),
            "scores": masterpiece_score.get("scores", {}),
        },
        "html_seo_audit": {
            "score_0_100": html_seo_audit.get("score_0_100"),
            "passed": html_seo_audit.get("passed"),
            "h1_count": html_seo_audit.get("h1_count"),
            "h2_count": html_seo_audit.get("h2_count"),
            "has_json_ld": html_seo_audit.get("has_json_ld"),
            "issues": html_seo_audit.get("issues", []),
        },
        "validation_summary": pipeline_result.get("validation_summary", {}),
        "l4_904_status": evidence_gate_report["l4_904_status"],
        "evidence_items_used": evidence_gate_report["evidence_items_used"],
        "l6_501_evidence_readiness": evidence_gate_report["l6_501_evidence_readiness"],
        "l6_502_publish_gate": evidence_gate_report["l6_502_publish_gate"],
        "output_dir": str(target_dir),
        "files": list(written_files),
        "elapsed_ms": elapsed_ms,
    }
    _write_json_tracked(target_dir, "summary.json", summary_obj, written_files)
    # Record summary.json itself in the returned summary (file already written)
    summary_obj["files"] = written_files
    return summary_obj


def generate_batch_articles(
    *,
    batch_path: str | Path,
    output_dir: str | Path | None = None,
    site_base_url: str = "",
    site_url: str = "",
    dry_run: bool = False,
    defer_media: bool = True,
    cms_target: str = "all",
    analysis_date: str | None = None,
    max_rows: int = 25,
    executor: Callable[[dict[str, Any], dict[str, Any], str, dict[str, Any]], Any]
    | None = None,
    evidence_file: str | Path | None = None,
) -> dict[str, Any]:
    """
    Execute the 7-stage Waterfall pipeline across every row in a CSV or XLSX batch file,
    writing per-row deliverable folders plus a top-level batch `summary.json` and
    63-column `batch_export.csv` / `batch_export.xlsx`.
    """
    t0 = time.perf_counter()
    batch_file = _validate_path_str(batch_path, "batch_path")
    if not batch_file.exists():
        raise FileNotFoundError(f"Batch file not found: {batch_file}")

    batch_runner = get_excel_batch_runner()
    runner = get_stage_runner()
    bundle = runner.load_enterprise_bundle()
    active_fields, headers = batch_runner.get_active_export_columns(bundle)

    if batch_file.suffix.lower() == ".xlsx":
        xlsx_b64 = base64.b64encode(batch_file.read_bytes()).decode("ascii")
        parsed_rows = batch_runner.parse_uploaded_excel_payload(xlsx_base64=xlsx_b64)
    else:
        csv_text = batch_file.read_text(encoding="utf-8-sig")
        parsed_rows = batch_runner.parse_uploaded_excel_payload(csv_text=csv_text)

    effective_max_rows = max(0, int(max_rows))
    selected_rows = parsed_rows[:effective_max_rows]
    cross_row_graph = batch_runner.build_cross_row_sibling_link_index(selected_rows)
    sibling_nodes = cross_row_graph.get("nodes") or []

    batch_dir = (
        _validate_path_str(output_dir, "output_dir")
        if output_dir is not None
        else DEFAULT_ARTICLES_ROOT / f"batch-{slugify(batch_file.stem, 'batch')}"
    )
    batch_dir.mkdir(parents=True, exist_ok=True)

    output_table: list[list[Any]] = [headers]
    row_summaries: list[dict[str, Any]] = []
    passed_count = 0

    for idx, intake in enumerate(selected_rows, start=1):
        row_node = sibling_nodes[idx - 1] if idx - 1 < len(sibling_nodes) else None
        row_siblings = [
            n
            for n in sibling_nodes
            if row_node is None or n.get("slug") != row_node.get("slug")
        ]
        row_initial_inputs = dict(intake.get("initial_inputs") or {})
        if row_siblings:
            row_initial_inputs["batch_sibling_pages"] = row_siblings

        eff_site_url = (
            str(row_initial_inputs.get("site_base_url") or "").strip()
            or (site_base_url or "").strip()
        )
        is_single_col = intake.get("intake_mode") == "single_first_column_excel"
        row_excel_brief = intake.get("excel_base_brief") if is_single_col else None
        row_excel_multi: dict[str, Any] | None = None
        if not is_single_col:
            row_excel_multi = {
                "L1-903": intake.get("site_description", ""),
                "L1-901": intake.get("content_type", "informational_blog"),
                "L1-001": intake.get("keyword", ""),
                "L1-904": intake.get("page_topics_and_outcome", ""),
                "L1-002": intake.get("location", "Global"),
                "source_text": intake.get("source_text", ""),
            }
            if eff_site_url:
                row_excel_multi["L1-007"] = eff_site_url

        row_slug = slugify(intake.get("keyword") or f"row-{idx}", f"row-{idx}")
        row_out_dir = batch_dir / f"{idx:02d}-{row_slug}"

        try:
            row_summary = generate_single_article(
                keyword=str(intake.get("keyword") or ""),
                location=str(intake.get("location") or "Global"),
                site_base_url=eff_site_url,
                site_url=site_url,
                site_description=str(intake.get("site_description") or ""),
                topics_outcome=str(intake.get("page_topics_and_outcome") or ""),
                archetype=str(intake.get("content_type") or "informational_blog"),
                output_dir=row_out_dir,
                dry_run=dry_run,
                defer_media=defer_media,
                cms_target=cms_target,
                analysis_date=analysis_date,
                executor=executor,
                extra_initial_inputs=row_initial_inputs,
                source_text=str(intake.get("source_text") or ""),
                excel_base_brief=row_excel_brief,
                excel_row=row_excel_multi,
                evidence_file=evidence_file,
            )
            row_summary["row_index"] = idx
            row_summaries.append(row_summary)
            if row_summary.get("status") == "PASS":
                passed_count += 1

            # Reload bundle fields for the 63-column export row
            bundle_json = json.loads(
                (row_out_dir / "deliverable_bundle.json").read_text(encoding="utf-8"),
                parse_constant=_reject_non_finite_constant,
            )
            audit_json = json.loads(
                (row_out_dir / "audit_and_score.json").read_text(encoding="utf-8"),
                parse_constant=_reject_non_finite_constant,
            )
            pseudo_res = {
                "status": row_summary.get("status", "PASS"),
                "content_type": row_summary.get("archetype"),
                "keyword": row_summary.get("keyword"),
                "location": row_summary.get("location"),
                "fields": bundle_json.get("fields", {}),
                "masterpiece_score": audit_json.get("masterpiece_score"),
            }
            output_table.append(
                batch_runner._build_export_row(pseudo_res, active_fields, intake=intake)
            )
        except Exception as exc:  # noqa: BLE001
            row_summaries.append(
                {
                    "row_index": idx,
                    "status": "ERROR",
                    "keyword": intake.get("keyword", ""),
                    "archetype": intake.get("content_type", ""),
                    "output_dir": str(row_out_dir),
                    "error": str(exc),
                }
            )
            output_table.append(
                batch_runner._build_export_row(
                    None, active_fields, intake=intake, error=str(exc)
                )
            )

    # Write batch-level 63-column CSV and XLSX exports
    batch_written: list[dict[str, Any]] = []
    exported_csv = batch_runner.write_csv_text(output_table, include_bom=True)
    _write_text_tracked(batch_dir, "batch_export.csv", exported_csv, batch_written)
    xlsx_bytes = batch_runner.write_xlsx_workbook(output_table, sheet_name="Waterfall_v3")
    xlsx_path = batch_dir / "batch_export.xlsx"
    xlsx_path.write_bytes(xlsx_bytes)
    batch_written.append(
        {
            "name": "batch_export.xlsx",
            "path": str(xlsx_path),
            "bytes": len(xlsx_bytes),
            "sha256": hashlib.sha256(xlsx_bytes).hexdigest(),
        }
    )

    row_count = len(selected_rows)
    batch_status = "PASS" if (row_count > 0 and passed_count == row_count) else "PARTIAL"
    elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 2)

    batch_summary: dict[str, Any] = {
        "cli_version": CLI_VERSION,
        "mode": "batch",
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "status": batch_status,
        "dry_run": bool(dry_run),
        "defer_media": bool(defer_media),
        "cms_target": cms_target,
        "batch_input": str(batch_file),
        "row_count": row_count,
        "passed_row_count": passed_count,
        "failed_row_count": row_count - passed_count,
        "truncated_row_count": max(0, len(parsed_rows) - row_count),
        "column_count": len(headers),
        "cross_row_interlinking_graph": cross_row_graph,
        "output_dir": str(batch_dir),
        "batch_files": list(batch_written),
        "rows": row_summaries,
        "elapsed_ms": elapsed_ms,
    }
    _write_json_tracked(batch_dir, "summary.json", batch_summary, batch_written)
    batch_summary["batch_files"] = batch_written
    return batch_summary


def build_arg_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description=(
            "Turnkey Local PC Article & CSV/Excel Batch Generator for Enterprise Waterfall v3 "
            "(60-column L1-L7 pipeline -> publish-ready HTML/MD/JSON deliverables)."
        )
    )
    parser.add_argument(
        "--keyword",
        default="",
        help="Primary target keyword (required unless --batch-csv is provided).",
    )
    parser.add_argument(
        "--location",
        default="Global",
        help="Primary target market or location (default: Global).",
    )
    parser.add_argument(
        "--site-base-url",
        default="",
        help="Site base URL used for canonical links and Site-DNA (e.g. https://acme.io).",
    )
    parser.add_argument(
        "--site-url",
        default="",
        help="Optional target site URL (e.g. https://acme.io) for evidence attribution & canonicals.",
    )
    parser.add_argument(
        "--evidence-file",
        default=None,
        help="Optional path to a strict RFC-8259 JSON file of first-party evidence items to inject into L1-000 & L4-904.",
    )
    parser.add_argument(
        "--site-description",
        default="",
        help="Overall site/brand/domain description (populates L1-903).",
    )
    parser.add_argument(
        "--topics-outcome",
        default="",
        help="Page topics and desired outcome (e.g. 'Cloud cost governance | Outcome: book FinOps audit').",
    )
    parser.add_argument(
        "--archetype",
        default="informational_blog",
        help="Any webpage kind or content archetype profile (default: informational_blog).",
    )
    parser.add_argument(
        "--webpage-kind",
        default="",
        help="Explicit webpage kind (e.g. homepage, pricing_page, about_page, product_page, comparison_page, or freeform).",
    )
    parser.add_argument(
        "--fill-all-columns",
        action="store_true",
        default=False,
        help="Fill all 60/60 active formula columns regardless of webpage kind and export webpage_63col.xlsx/.csv.",
    )
    parser.add_argument(
        "--auto-crawl-site",
        action="store_true",
        default=False,
        help="Attempt polite 403-resilient crawl of --site-url to supplement provided brief facts.",
    )
    parser.add_argument(
        "--write-excel-export",
        action=argparse.BooleanOptionalAction,
        default=None,
        help="Write webpage_63col.xlsx and webpage_63col.csv alongside HTML/MD deliverables (defaults to True when --fill-all-columns is set).",
    )
    parser.add_argument(
        "--batch-csv",
        default=None,
        help="Optional path to a multi-row CSV (or .xlsx) batch file.",
    )
    parser.add_argument(
        "--output-dir",
        default=None,
        help="Target deliverable directory (default: data/local_articles/<slug>).",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        default=False,
        help="Run deterministic offline mode with zero external API calls.",
    )
    parser.add_argument(
        "--defer-media",
        action=argparse.BooleanOptionalAction,
        default=True,
        help="Defer Stage L5 media generation (default: True; pass --no-defer-media to include L5).",
    )
    parser.add_argument(
        "--cms-target",
        choices=tuple(CMS_TARGET_MAP.keys()),
        default="all",
        help="CMS import payload target (wordpress | webflow | shopify | nextjs | all; default: all).",
    )
    parser.add_argument(
        "--llm-endpoint",
        default=None,
        help="Optional HTTP LLM proxy URL for live (non-dry-run) mode (falls back to LLM_PROXY_URL).",
    )
    parser.add_argument(
        "--analysis-date",
        default=None,
        help="Optional YYYY-MM-DD analysis date for Google update window checks.",
    )
    parser.add_argument(
        "--max-rows",
        type=int,
        default=25,
        help="Maximum rows to process in --batch-csv mode (default: 25).",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_arg_parser()
    args = parser.parse_args(argv)

    if not args.batch_csv and not (args.keyword or "").strip():
        print(
            "ERROR: Provide --keyword for single-article mode or --batch-csv <path> for batch mode.",
            file=sys.stderr,
        )
        return 2

    executor = None
    if not args.dry_run:
        endpoint = (args.llm_endpoint or os.environ.get("LLM_PROXY_URL", "")).strip()
        if not endpoint:
            print(
                "ERROR: Pass --dry-run for deterministic offline local execution, "
                "or provide --llm-endpoint / set LLM_PROXY_URL for live LLM execution.",
                file=sys.stderr,
            )
            return 2
        runner = get_stage_runner()
        api_key = os.environ.get("LLM_PROXY_API_KEY") or os.environ.get(
            "WATERFALL_LLM_API_KEY"
        )
        executor = runner.make_http_llm_executor(endpoint, api_key=api_key)

    try:
        if args.batch_csv:
            summary = generate_batch_articles(
                batch_path=args.batch_csv,
                output_dir=args.output_dir,
                site_base_url=args.site_base_url,
                site_url=args.site_url,
                dry_run=args.dry_run,
                defer_media=args.defer_media,
                cms_target=args.cms_target,
                analysis_date=args.analysis_date,
                max_rows=args.max_rows,
                executor=executor,
                evidence_file=args.evidence_file,
            )
        else:
            summary = generate_single_article(
                keyword=args.keyword,
                location=args.location,
                site_base_url=args.site_base_url,
                site_url=args.site_url,
                site_description=args.site_description,
                topics_outcome=args.topics_outcome,
                archetype=args.archetype,
                output_dir=args.output_dir,
                dry_run=args.dry_run,
                defer_media=(False if (args.fill_all_columns and "--defer-media" not in (argv if argv is not None else sys.argv[1:])) else args.defer_media),
                cms_target=args.cms_target,
                analysis_date=args.analysis_date,
                executor=executor,
                evidence_file=args.evidence_file,
                webpage_kind=args.webpage_kind,
                fill_all_columns=args.fill_all_columns,
                auto_crawl_site=args.auto_crawl_site,
                write_excel_export=args.write_excel_export,
            )
    except (OSError, ValueError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2

    print(json.dumps(summary, ensure_ascii=False, indent=2, allow_nan=False))
    return 0 if summary.get("status") == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
