#!/usr/bin/env python3
"""Stdlib-only adapter converting Search Silo handoff exports into langflow_seo_app briefs."""
from __future__ import annotations

import argparse
import datetime
import json
import re
import sys
import urllib.parse
import zipfile
from pathlib import Path, PurePosixPath
from typing import Any

OWNER_SOURCE = "entered by the site owner in Search Silo"

COUNTRY_NAMES: dict[str, str] = {
    "gb": "United Kingdom",
    "uk": "United Kingdom",
    "us": "United States",
    "usa": "United States",
    "ie": "Ireland",
    "es": "Spain",
    "au": "Australia",
    "ca": "Canada",
    "de": "Germany",
    "fr": "France",
    "nz": "New Zealand",
    "nl": "Netherlands",
    "in": "India",
    "sg": "Singapore",
    "global": "Global",
}

_MANIFEST_FILENAMES = frozenset({
    "handoff-map.json",
    "handoff_map.json",
    "content_map.json",
    "manifest.json",
})

_KNOWN_BRIEF_LABELS = (
    r"(?:Site|Page type|Main keyword|Topics|Cover what ranking pages miss|"
    r"Also answer these searches|Questions people search|"
    r"Link to these pages of the same site|Target outcome|Market):"
)

_DEFAULT_ENGAGEMENT_FLOW_RULE = (
    "All scope, pricing, and next steps must strictly reflect verified first-party "
    "brief details without fabricating fees, guarantees, or unstated offers."
)


def _is_zip_path(path: Path) -> bool:
    if path.suffix.lower() == ".zip":
        return True
    return zipfile.is_zipfile(path)


def _is_page_member(member_name: str) -> bool:
    if not member_name or member_name.endswith("/"):
        return False
    posix = PurePosixPath(member_name)
    if "__MACOSX" in posix.parts:
        return False
    base = posix.name
    lower = base.lower()
    if base.startswith(".") or lower in _MANIFEST_FILENAMES or not lower.endswith(".json"):
        return False
    return base.startswith("page-")


def _validate_handoff_case(case_dict: Any, *, source_name: str = "") -> dict[str, Any]:
    """Validate required Search Silo handoff case structure (_meta, user_input, research_brief)."""
    loc = f" in {source_name}" if source_name else ""
    if not isinstance(case_dict, dict):
        raise ValueError(f"Handoff case{loc} must be a JSON object.")

    missing_top = [k for k in ("_meta", "user_input", "research_brief") if k not in case_dict]
    if missing_top:
        raise ValueError(f"Handoff case{loc} is missing required keys: {', '.join(missing_top)}.")

    for k in ("_meta", "user_input", "research_brief"):
        if not isinstance(case_dict[k], dict):
            raise ValueError(f"Handoff case{loc} key '{k}' must be an object.")

    ui = case_dict["user_input"]
    rb = case_dict["research_brief"]

    if "raw_brief" not in ui or not isinstance(ui["raw_brief"], str):
        raise ValueError(f"Handoff case{loc} user_input.raw_brief must be a string.")
    if "first_party_evidence" in ui and not isinstance(ui["first_party_evidence"], list):
        raise ValueError(f"Handoff case{loc} user_input.first_party_evidence must be a list.")

    kw = rb.get("keyword")
    if not isinstance(kw, str) or not kw.strip():
        raise ValueError(f"Handoff case{loc} research_brief.keyword must be a non-empty string.")
    own_domain = rb.get("own_domain")
    if not isinstance(own_domain, str) or not own_domain.strip():
        raise ValueError(f"Handoff case{loc} research_brief.own_domain must be a non-empty string.")

    return case_dict


def _extract_page_id(member_name: str, case_dict: dict[str, Any]) -> str:
    meta = case_dict.get("_meta")
    if isinstance(meta, dict):
        map_page = str(meta.get("map_page") or "").strip()
        if map_page:
            return map_page
    base = PurePosixPath(member_name).name
    stem = base[:-5] if base.lower().endswith(".json") else base
    if stem.startswith("page-") and len(stem) > 5:
        return stem[5:]
    return stem or "page"


def _page_metadata(member_name: str, case_dict: dict[str, Any]) -> dict[str, Any]:
    meta = case_dict["_meta"]
    rb = case_dict["research_brief"]
    return {
        "member_name": member_name,
        "page_id": _extract_page_id(member_name, case_dict),
        "label": str(meta.get("label") or ""),
        "keyword": str(rb.get("keyword") or ""),
        "priority": str(meta.get("priority") or ""),
        "synthetic": bool(meta.get("synthetic", False)),
    }


def _read_json_bytes(raw: bytes, *, source_name: str) -> Any:
    try:
        return json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ValueError(f"Invalid JSON in {source_name}: {exc}") from exc


def list_handoff_pages(path: Path | str) -> list[dict[str, Any]]:
    """Return metadata for a single page-*.json or all page JSONs inside a handoff-bundle.zip."""
    p = Path(path)
    if not p.is_file():
        raise FileNotFoundError(f"Handoff input file not found: {p}")

    if _is_zip_path(p):
        pages: list[dict[str, Any]] = []
        try:
            with zipfile.ZipFile(p, "r") as zf:
                for info in sorted(zf.infolist(), key=lambda i: i.filename):
                    if info.is_dir() or not _is_page_member(info.filename):
                        continue
                    parsed = _read_json_bytes(zf.read(info.filename), source_name=f"{p.name}:{info.filename}")
                    case_dict = _validate_handoff_case(parsed, source_name=f"{p.name}:{info.filename}")
                    pages.append(_page_metadata(info.filename, case_dict))
        except zipfile.BadZipFile as exc:
            raise ValueError(f"Invalid handoff ZIP archive {p}: {exc}") from exc
        return pages

    parsed = _read_json_bytes(p.read_bytes(), source_name=p.name)
    case_dict = _validate_handoff_case(parsed, source_name=p.name)
    return [_page_metadata(p.name, case_dict)]


def load_silo_handoff(path: Path | str, page_id: str | None = None) -> dict[str, Any]:
    """Load a validated Search Silo handoff case from a page-*.json or handoff-bundle.zip."""
    p = Path(path)
    if not p.is_file():
        raise FileNotFoundError(f"Handoff input file not found: {p}")

    wanted = str(page_id).strip() if page_id is not None else ""
    wanted_id = wanted or None

    if _is_zip_path(p):
        entries: list[tuple[str, str, dict[str, Any]]] = []
        try:
            with zipfile.ZipFile(p, "r") as zf:
                for info in sorted(zf.infolist(), key=lambda i: i.filename):
                    if info.is_dir() or not _is_page_member(info.filename):
                        continue
                    parsed = _read_json_bytes(zf.read(info.filename), source_name=f"{p.name}:{info.filename}")
                    case_dict = _validate_handoff_case(parsed, source_name=f"{p.name}:{info.filename}")
                    pid = _extract_page_id(info.filename, case_dict)
                    entries.append((info.filename, pid, case_dict))
        except zipfile.BadZipFile as exc:
            raise ValueError(f"Invalid handoff ZIP archive {p}: {exc}") from exc

        if not entries:
            raise ValueError(f"No page-*.json handoff cases found in {p.name}.")

        if wanted_id is None:
            if len(entries) == 1:
                return entries[0][2]
            available = ", ".join(e[1] for e in entries)
            raise ValueError(
                f"Ambiguous handoff bundle {p.name} contains {len(entries)} pages ({available}); specify page_id."
            )

        for _member, pid, case_dict in entries:
            if pid == wanted_id:
                return case_dict
        available = ", ".join(e[1] for e in entries)
        raise ValueError(f"Page ID {wanted_id!r} not found in {p.name}. Available page_ids: {available}.")

    parsed = _read_json_bytes(p.read_bytes(), source_name=p.name)
    case_dict = _validate_handoff_case(parsed, source_name=p.name)
    actual_id = _extract_page_id(p.name, case_dict)
    if wanted_id is not None and actual_id != wanted_id:
        raise ValueError(f"Page ID {wanted_id!r} not found in {p.name} (found {actual_id!r}).")
    return case_dict


def _extract_brief_section(raw_brief: str, label: str) -> str:
    if not raw_brief:
        return ""
    pattern = rf"(?:^|\s){re.escape(label)}:\s*(.+?)(?:\.(?=\s+{_KNOWN_BRIEF_LABELS}|\s*$)|$)"
    match = re.search(pattern, raw_brief)
    if not match:
        fallback = rf"(?:^|\s){re.escape(label)}:\s*(.+?)(?:\.(?=\s+[A-Z]|\s*$)|$)"
        match = re.search(fallback, raw_brief)
    return re.sub(r"\s+", " ", match.group(1)).strip() if match else ""


def _derive_site_base_url(own_domain: str) -> str:
    raw = str(own_domain or "").strip()
    if not raw or any(ch.isspace() or ch in "<>\x00" for ch in raw):
        raise ValueError(f"Invalid research_brief.own_domain: {own_domain!r}")
    candidate = raw if raw.startswith(("http://", "https://")) else f"https://{raw.lstrip('/')}"
    try:
        parts = urllib.parse.urlsplit(candidate)
        hostname = parts.hostname
    except ValueError as exc:
        raise ValueError(f"Invalid research_brief.own_domain: {own_domain!r}") from exc
    if parts.scheme not in ("http", "https") or not parts.netloc or not hostname:
        raise ValueError(f"Invalid research_brief.own_domain: {own_domain!r}")
    return f"{parts.scheme.lower()}://{parts.netloc.lower()}"


def _derive_brand_name(brand_arg: str, site_base_url: str, site_desc: str) -> str:
    if brand_arg.strip():
        return brand_arg.strip()

    host = (urllib.parse.urlsplit(site_base_url).hostname or "").lower()
    bare_host = host[4:] if host.startswith("www.") else host

    if site_desc and bare_host:
        m = re.match(rf"^([^.:()\n]{{1,60}}?)\s*\((?:www\.)?{re.escape(bare_host)}\)", site_desc, re.IGNORECASE)
        if m and m.group(1).strip():
            return m.group(1).strip()

    primary_label = bare_host.split(".")[0] if bare_host else ""
    words = [w.capitalize() for w in re.split(r"[-_]+", primary_label) if w]
    return " ".join(words) or bare_host or "Brand"


def _map_country_to_location(country: Any) -> str:
    code = str(country or "").strip()
    if not code:
        return "Global"
    mapped = COUNTRY_NAMES.get(code.lower())
    if mapped:
        return mapped
    return code.upper() if len(code) <= 3 else code


def _parse_analysis_date(rb: dict[str, Any], meta: dict[str, Any]) -> str:
    for raw in (rb.get("generated_at"), meta.get("created_at")):
        if isinstance(raw, str):
            m = re.match(r"^\s*(\d{4}-\d{2}-\d{2})", raw)
            if m:
                try:
                    return datetime.date.fromisoformat(m.group(1)).isoformat()
                except ValueError:
                    continue
    return datetime.datetime.now(datetime.timezone.utc).date().isoformat()


def _format_gap_line(gap: Any) -> str:
    if not isinstance(gap, dict):
        return ""
    issue = str(gap.get("issue") or "").strip()
    if not issue:
        return ""
    detail = gap.get("detail")
    if isinstance(detail, list):
        items = [str(x).strip() for x in detail if str(x).strip()]
        return f"{issue}: {', '.join(items)}" if items else issue
    if isinstance(detail, str) and detail.strip():
        return f"{issue}: {detail.strip()}"
    if "own" in gap and "competitor_median" in gap:
        return f"{issue} (own={gap['own']}, competitor_median={gap['competitor_median']})"
    return issue


def _extract_verified_evidence(ui: dict[str, Any]) -> list[str]:
    statements: list[str] = []
    for item in ui.get("first_party_evidence") or []:
        if not isinstance(item, dict):
            continue
        if item.get("type") != "owner_statement":
            continue
        if item.get("source") != OWNER_SOURCE:
            continue
        stmt = item.get("statement")
        if isinstance(stmt, str) and stmt.strip():
            statements.append(re.sub(r"\s+", " ", stmt).strip())
    return statements


def _build_source_text(raw_brief: str, gaps: Any, evidence_statements: list[str]) -> str:
    sections: list[str] = []
    if raw_brief.strip():
        sections.append(raw_brief.strip())

    gap_lines = [_format_gap_line(g) for g in (gaps if isinstance(gaps, list) else [])]
    gap_lines = [line for line in gap_lines if line]
    if gap_lines:
        sections.append("Observed SEO gaps:\n" + "\n".join(f"- {line}" for line in gap_lines))

    if evidence_statements:
        sections.append(
            "Verified first-party evidence:\n" + "\n".join(f"- {stmt}" for stmt in evidence_statements)
        )

    return "\n\n".join(sections)


def convert_handoff_to_brief(
    case_dict: dict[str, Any],
    *,
    webpage_kind: str = "main_service_page",
    brand_name: str = "",
    engagement_flow_rule: str = "",
    desired_outcome: str = "",
    form_action_url: str = "",
    asset_manifest_json: str = "",
) -> dict[str, Any]:
    """Convert a validated Search Silo handoff case into langflow_seo_app's 12-key brief contract."""
    validated = _validate_handoff_case(case_dict)
    meta = validated["_meta"]
    ui = validated["user_input"]
    rb = validated["research_brief"]

    raw_brief = ui["raw_brief"].strip()
    keyword = rb["keyword"].strip()
    site_base_url = _derive_site_base_url(rb["own_domain"])
    host = urllib.parse.urlsplit(site_base_url).hostname or rb["own_domain"].strip()

    site_desc = _extract_brief_section(raw_brief, "Site")
    resolved_brand = _derive_brand_name(brand_name, site_base_url, site_desc)
    bare_host = host[4:] if host.lower().startswith("www.") else host
    if site_desc and bare_host:
        site_desc = re.sub(
            rf"\s*\((?:www\.)?{re.escape(bare_host)}\)",
            "",
            site_desc,
            flags=re.IGNORECASE,
        ).strip()
        if site_desc.lower().startswith(bare_host.lower()):
            site_desc = f"{resolved_brand}{site_desc[len(bare_host):]}".strip()
    if not site_desc:
        label = str(meta.get("label") or "").strip()
        site_desc = f"{label} — {resolved_brand}" if label else resolved_brand

    topics_raw = _extract_brief_section(raw_brief, "Topics")
    if topics_raw:
        topic_items = [t.strip() for t in topics_raw.split(";") if t.strip()]
        topic = ", ".join(topic_items) if topic_items else keyword
    else:
        label = str(meta.get("label") or "").strip()
        topic = label or keyword

    resolved_outcome = desired_outcome.strip() or _extract_brief_section(raw_brief, "Target outcome")
    if not resolved_outcome:
        resolved_outcome = f"Request further information or an enquiry regarding {keyword}"

    resolved_rule = engagement_flow_rule.strip() or _DEFAULT_ENGAGEMENT_FLOW_RULE
    evidence_statements = _extract_verified_evidence(ui)
    source_text = _build_source_text(raw_brief, rb.get("gaps"), evidence_statements)
    if not source_text:
        source_text = f"Main keyword: {keyword}. Brand: {resolved_brand}."

    brief: dict[str, Any] = {
        "webpage_kind": webpage_kind.strip() or "main_service_page",
        "keyword": keyword,
        "location": _map_country_to_location(rb.get("country")),
        "site_base_url": site_base_url,
        "brand_name": resolved_brand,
        "site_description": site_desc,
        "topic": topic,
        "desired_outcome": resolved_outcome,
        "source_text": source_text,
        "engagement_flow_rule": resolved_rule,
        "analysis_date": _parse_analysis_date(rb, meta),
        "include_faq_schema": True,
    }

    if form_action_url.strip():
        brief["form_action_url"] = form_action_url.strip()

    if asset_manifest_json.strip():
        try:
            parsed_manifest = json.loads(asset_manifest_json)
        except json.JSONDecodeError as exc:
            raise ValueError(f"Invalid JSON for asset_manifest_json: {exc}") from exc
        if not isinstance(parsed_manifest, dict):
            raise ValueError("asset_manifest_json must decode to a JSON object.")
        brief["asset_manifest_json"] = asset_manifest_json.strip()

    return brief


def _format_pages_markdown(pages: list[dict[str, Any]]) -> str:
    if not pages:
        return "No handoff pages found."
    lines = [
        "| page_id | priority | keyword | label | member_name | synthetic |",
        "| --- | --- | --- | --- | --- | --- |",
    ]
    for p in pages:
        lines.append(
            f"| `{p['page_id']}` | {p['priority']} | {p['keyword']} | {p['label']} | `{p['member_name']}` | {p['synthetic']} |"
        )
    return "\n".join(lines)


def _format_brief_markdown(brief: dict[str, Any]) -> str:
    lines = [
        "### Converted Langflow Brief",
        f"- **webpage_kind**: `{brief['webpage_kind']}`",
        f"- **keyword**: {brief['keyword']}",
        f"- **location**: {brief['location']}",
        f"- **site_base_url**: `{brief['site_base_url']}`",
        f"- **brand_name**: {brief['brand_name']}",
        f"- **analysis_date**: `{brief['analysis_date']}`",
        f"- **include_faq_schema**: `{brief['include_faq_schema']}`",
    ]
    if "form_action_url" in brief:
        lines.append(f"- **form_action_url**: `{brief['form_action_url']}`")
    if "asset_manifest_json" in brief:
        lines.append("- **asset_manifest_json**: present")
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Convert Search Silo handoff exports (page-*.json or handoff-bundle.zip) to langflow_seo_app briefs."
    )
    parser.add_argument("--input", required=True, help="Path to Search Silo page-<id>.json or handoff-bundle.zip.")
    parser.add_argument("--list-pages", action="store_true", help="List available page entries and metadata.")
    parser.add_argument("--page-id", default="", help="Page ID to extract from handoff-bundle.zip.")
    parser.add_argument("--webpage-kind", default="main_service_page", help="Target Langflow BriefIntakeNode webpage_kind.")
    parser.add_argument("--brand-name", default="", help="Override brand_name (defaults to formatted domain).")
    parser.add_argument("--desired-outcome", default="", help="Override desired_outcome CTA goal.")
    parser.add_argument("--engagement-flow-rule", default="", help="Override engagement_flow_rule.")
    parser.add_argument("--form-action-url", default="", help="Optional POST form_action_url.")
    parser.add_argument("--asset-manifest-json", default="", help="Optional asset_manifest_json string.")
    parser.add_argument("--output", default="", help="Optional output JSON file path.")
    parser.add_argument("--json", action="store_true", help="Emit deterministic JSON to stdout.")
    args = parser.parse_args(argv)

    try:
        if args.list_pages:
            pages = list_handoff_pages(args.input)
            payload: Any = {"input": str(args.input), "count": len(pages), "pages": pages}
            if args.output:
                out_path = Path(args.output)
                out_path.parent.mkdir(parents=True, exist_ok=True)
                out_path.write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
            if args.json:
                print(json.dumps(payload, indent=2, ensure_ascii=False))
            else:
                print(_format_pages_markdown(pages))
            return 0

        case_dict = load_silo_handoff(args.input, page_id=args.page_id or None)
        brief = convert_handoff_to_brief(
            case_dict,
            webpage_kind=args.webpage_kind,
            brand_name=args.brand_name,
            engagement_flow_rule=args.engagement_flow_rule,
            desired_outcome=args.desired_outcome,
            form_action_url=args.form_action_url,
            asset_manifest_json=args.asset_manifest_json,
        )
        if args.output:
            out_path = Path(args.output)
            out_path.parent.mkdir(parents=True, exist_ok=True)
            out_path.write_text(json.dumps(brief, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        if args.json or not args.output:
            print(json.dumps(brief, indent=2, ensure_ascii=False))
        else:
            print(_format_brief_markdown(brief))
        return 0
    except Exception as exc:
        err = {"status": "error", "error": f"{type(exc).__name__}: {exc}"}
        if args.json:
            print(json.dumps(err, indent=2, ensure_ascii=False))
        else:
            print(f"ERROR: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
