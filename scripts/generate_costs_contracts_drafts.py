"""Generate page draft markdown files from costs/contracts framework package."""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path, PureWindowsPath
import sys
from typing import Any, Dict, Optional, Sequence
from urllib.parse import urlparse

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.generate_costs_contracts_framework import generate_framework_artifacts

DEFAULT_BASE_URL = "http://localhost:3000"


def _default_base_url() -> str:
    env_url = os.environ.get("SEO_SITE_BASE_URL", "").strip()
    return env_url or DEFAULT_BASE_URL


def _validate_base_url(base_url: str) -> str:
    if not isinstance(base_url, str) or not base_url.strip():
        raise ValueError("base_url must be a non-empty http(s) URL")
    cleaned = base_url.strip()
    if any(ord(ch) < 32 or ord(ch) == 127 or ch.isspace() for ch in cleaned):
        raise ValueError(f"Invalid whitespace or control character in base_url: {base_url!r}")
    try:
        parsed = urlparse(cleaned)
        _ = parsed.port
    except ValueError as exc:
        raise ValueError(f"Malformed base_url: {base_url!r}") from exc
    if parsed.scheme not in ("http", "https") or not parsed.netloc or not parsed.hostname:
        raise ValueError(f"base_url must include http(s) scheme and host: {base_url!r}")
    return cleaned.rstrip("/")


def _yaml_scalar_str(value: Any, default: str = "") -> str:
    """Safely serialize a string as a single-line YAML double-quoted scalar."""
    text = default if value is None else str(value)
    text = text.replace("\x00", "")
    encoded = json.dumps(text, ensure_ascii=False)
    encoded = (
        encoded.replace("\x7f", "\\u007f")
        .replace("\u0085", "\\u0085")
        .replace("\u2028", "\\u2028")
        .replace("\u2029", "\\u2029")
    )
    return encoded


def _yaml_scalar_int(value: Any, default: int = 1500) -> int:
    """Safely serialize an integer frontmatter value, rejecting booleans and injected strings."""
    if isinstance(value, bool) or value is None:
        return default
    if isinstance(value, int):
        return value
    if isinstance(value, str):
        stripped = value.strip()
        if stripped and stripped.lstrip("+-").isdigit():
            try:
                return int(stripped)
            except ValueError:
                return default
    return default


def _sanitize_inline_heading(value: Any, default: str = "Untitled") -> str:
    text = default if value is None else str(value)
    cleaned = text.replace("\x00", "").replace("\r", " ").replace("\n", " ").strip()
    return cleaned or default


def _slug_to_output_path(slug: str, output_root: Path) -> Path:
    """Resolve a page slug to an output path strictly contained within output_root."""
    if not isinstance(slug, str):
        raise ValueError(f"Slug must be a string, got {type(slug).__name__}")
    if "\x00" in str(output_root):
        raise ValueError("Invalid null byte in output_root")
    if any(ord(ch) < 32 or ord(ch) == 127 for ch in slug):
        raise ValueError("Control characters are not allowed in slug")
    if "\\" in slug:
        raise ValueError(f"Backslashes are not allowed in slug: {slug!r}")
    if ":" in slug:
        raise ValueError(f"Drive letters or URI schemes are not allowed in slug: {slug!r}")
    if "//" in slug:
        raise ValueError(f"Double slashes are not allowed in slug: {slug!r}")

    resolved_root = output_root.resolve()
    clean = slug.strip("/")
    if not clean:
        candidate = (resolved_root / "index.md").resolve()
    else:
        parts = clean.split("/")
        for part in parts:
            if part in ("", ".", "..") or part.strip() != part:
                raise ValueError(f"Path traversal or invalid segment {part!r} in slug: {slug!r}")
            if Path(part).is_absolute() or PureWindowsPath(part).drive or PureWindowsPath(part).root:
                raise ValueError(f"Absolute path segment {part!r} in slug: {slug!r}")
        candidate = (resolved_root.joinpath(*parts) / "index.md").resolve()

    if not candidate.is_relative_to(resolved_root):
        raise ValueError(f"Slug escapes output_root: {slug!r} -> {candidate}")
    return candidate


def _render_page_markdown(brief: Dict[str, Any]) -> str:
    lines = []
    lines.append("---")
    lines.append(f"title: {_yaml_scalar_str(brief.get('title'), '')}")
    lines.append(f"slug: {_yaml_scalar_str(brief.get('slug'), '')}")
    lines.append(f"seo_title: {_yaml_scalar_str(brief.get('seo_title'), '')}")
    lines.append(f"meta_description: {_yaml_scalar_str(brief.get('meta_description'), '')}")
    lines.append(f"schema_type: {_yaml_scalar_str(brief.get('schema_type'), 'Article')}")
    lines.append(f"template: {_yaml_scalar_str(brief.get('template'), 'article')}")
    lines.append(f"target_word_count: {_yaml_scalar_int(brief.get('target_word_count'), 1500)}")
    lines.append(f"primary_keyword: {_yaml_scalar_str(brief.get('primary_keyword'), '')}")
    lines.append("---")
    lines.append("")
    lines.append(f"# {_sanitize_inline_heading(brief.get('title'), 'Untitled')}")
    lines.append("")
    lines.append("## Executive Summary")
    lines.append("Draft a concise summary of contract scope, cost drivers, and recommended action.")
    lines.append("")
    lines.append("## Pricing Breakdown")
    lines.append("Document fixed costs, variable costs, licensing tiers, and implementation costs.")
    lines.append("")
    lines.append("## Contract Risk Notes")
    lines.append("Cover liability, renewal terms, termination clauses, and compliance obligations.")
    lines.append("")
    lines.append("## Vendor Comparison or Checklist")
    lines.append("Provide decision criteria, scoring rubric, and due diligence checklist.")
    lines.append("")
    lines.append("## FAQ")
    for h2 in brief.get("h2_outline", []):
        lines.append(f"- {h2}")
    lines.append("")
    lines.append("## Internal Linking Plan")
    for link in brief.get("internal_links_from_this_page", []):
        lines.append(f"- Link to `{link.get('to')}` ({link.get('type')})")
    lines.append("")
    lines.append("## Recommended Anchors")
    for anchor in brief.get("recommended_anchors", []):
        lines.append(f"- {anchor}")
    lines.append("")
    lines.append("## CTA")
    lines.append(str(brief.get("cta", "Request a structured cost and contract assessment.")))
    lines.append("")
    return "\n".join(lines)


def generate_content_drafts(package: Dict[str, Any], output_root: Path) -> Dict[str, Any]:
    if "\x00" in str(output_root):
        raise ValueError("Invalid null byte in output_root")
    site = package.get("site_structure", {})
    briefs: Dict[str, Dict[str, Any]] = {}
    briefs.update(site.get("page_briefs", {}))
    briefs.update(site.get("coverage_page_briefs", {}))

    resolved_root = output_root.resolve()
    resolved_root.mkdir(parents=True, exist_ok=True)
    written = []
    for slug, brief in briefs.items():
        path = _slug_to_output_path(slug, resolved_root)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(_render_page_markdown(brief), encoding="utf-8")
        written.append(str(path))

    manifest = {
        "topic": package.get("topic"),
        "generated_at": package.get("generated_at"),
        "draft_count": len(written),
        "output_root": str(resolved_root),
        "files": written,
    }
    manifest_path = resolved_root / "_manifest.json"
    manifest_path.write_text(json.dumps(manifest, indent=2, allow_nan=False), encoding="utf-8")
    return manifest


def generate_drafts_from_package_file(
    package_json: Path,
    output_root: Path,
    base_url: Optional[str] = None,
    enable_live: bool = False,
    md_path: Optional[Path] = None,
) -> Dict[str, Any]:
    effective_base_url = _validate_base_url(base_url if base_url is not None else _default_base_url())
    if package_json.exists():
        package = json.loads(package_json.read_text(encoding="utf-8"))
    else:
        package_json.parent.mkdir(parents=True, exist_ok=True)
        effective_md_path = md_path if md_path is not None else package_json.with_suffix(".md")
        effective_md_path.parent.mkdir(parents=True, exist_ok=True)
        package = generate_framework_artifacts(
            base_url=effective_base_url,
            json_path=package_json,
            md_path=effective_md_path,
            enable_live=enable_live,
        )
    return generate_content_drafts(package=package, output_root=output_root)


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Generate page draft markdown files from a costs/contracts framework package (offline-first).",
    )
    parser.add_argument(
        "--offline",
        action="store_true",
        default=False,
        help="Force offline mode with zero live network API calls (default behavior unless --live is set)",
    )
    parser.add_argument(
        "--live",
        action="store_true",
        default=False,
        help="Allow live keyword/SERP API calls when generating a missing framework package",
    )
    parser.add_argument(
        "--base-url",
        type=str,
        default=None,
        help=f"Base URL for generated site links (default: $SEO_SITE_BASE_URL or {DEFAULT_BASE_URL})",
    )
    parser.add_argument(
        "--package-json",
        type=Path,
        default=ROOT / "output" / "costs_contracts_framework.json",
        help="Path to costs/contracts framework JSON package",
    )
    parser.add_argument(
        "--output-dir",
        type=Path,
        default=ROOT / "output" / "site",
        help="Directory where markdown drafts and _manifest.json will be written",
    )
    parser.add_argument(
        "--json",
        action="store_true",
        dest="as_json",
        help="Emit strict JSON manifest summary to stdout",
    )
    return parser


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = _build_parser()
    args = parser.parse_args(list(argv) if argv is not None else None)
    enable_live = bool(args.live and not args.offline)
    effective_base_url = _validate_base_url(args.base_url if args.base_url is not None else _default_base_url())

    manifest = generate_drafts_from_package_file(
        package_json=args.package_json,
        output_root=args.output_dir,
        base_url=effective_base_url,
        enable_live=enable_live,
    )
    result = {
        **manifest,
        "offline": not enable_live,
        "base_url": effective_base_url,
        "package_json": str(args.package_json),
        "manifest_path": str(Path(manifest["output_root"]) / "_manifest.json"),
    }
    if args.as_json:
        print(json.dumps(result, indent=2, allow_nan=False))
    else:
        print(f"Wrote {manifest['draft_count']} draft files into {manifest['output_root']}")
        print(f"Wrote manifest: {result['manifest_path']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
