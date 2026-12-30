#!/usr/bin/env python3
"""
Turnkey Local CMS & Site Release Pack Exporter for Enterprise Waterfall v3.

Takes any generated local article directory (or multi-article batch folder produced
by `scripts/local_generate_article.py` or `scripts/local_smoke_demo.py`) and
compiles a complete, draft-safe, fail-closed local CMS & Site Release Pack:

  - wordpress_post.json      WordPress REST v2 draft payload (`status: "draft"`)
  - webflow_item.json        Webflow CMS v2 draft payload (`isDraft: true`)
  - shopify_article.json     Shopify OS 2.0 unpublished payload (`published: false`)
  - nextjs_page.mdx          Next.js App Router MDX page with YAML frontmatter (`draft: true`)
  - sitemap.xml              Valid XML sitemap covering all exported articles
  - robots.txt               Crawler directives + Sitemap declaration
  - llms.txt                 Structured AI-crawler index (llms.txt standard)
  - interlinking_graph.json  Hub-and-spoke internal linking graph across articles
  - release_manifest.json    SHA-256 checksums, audit scores & draft-safe guarantees

Zero external dependencies (Python 3 stdlib only). Zero auto-publish. Zero GCP spend.
"""

from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import re
import sys
import urllib.parse
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from xml.sax.saxutils import escape as xml_escape

EXPORTER_VERSION = "1.0.0"

SCRIPT_DIR = Path(__file__).resolve().parent

REQUIRED_ARTICLE_INPUT_FILES: tuple[str, ...] = (
    "article.html",
    "article.md",
    "seo_head.json",
    "schema_graph.json",
)

RELEASE_PACK_FILES: tuple[str, ...] = (
    "wordpress_post.json",
    "webflow_item.json",
    "shopify_article.json",
    "nextjs_page.mdx",
    "sitemap.xml",
    "robots.txt",
    "llms.txt",
    "interlinking_graph.json",
    "release_manifest.json",
)

_MOD_CACHE: dict[str, Any] = {}


class ReleasePackValidationError(ValueError):
    """Fail-closed validation error raised when input articles violate safety/quality gates."""


def _load_sibling(key: str, filename: str) -> Any:
    if key in _MOD_CACHE:
        return _MOD_CACHE[key]
    path = SCRIPT_DIR / filename
    if not path.exists():
        raise FileNotFoundError(f"Required production helper not found: {path}")
    spec = importlib.util.spec_from_file_location(key, str(path))
    if spec is None or spec.loader is None:
        raise RuntimeError(f"Unable to load module spec from {path}")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    _MOD_CACHE[key] = mod
    return mod


def get_assembler() -> Any:
    return _load_sibling("local_cms_exp_assembler", "assemble_masterpiece_deliverable.py")


def get_batch_runner() -> Any:
    return _load_sibling("local_cms_exp_batch_runner", "excel_batch_runner.py")


def _slugify(raw: str, fallback: str = "article") -> str:
    cleaned = re.sub(r"[^a-z0-9]+", "-", (raw or "").strip().lower()).strip("-")
    return cleaned[:72].strip("-") or fallback


def _origin_from_url(url: str) -> str:
    parsed = urllib.parse.urlsplit((url or "").strip())
    if parsed.scheme in ("http", "https") and parsed.netloc:
        return f"{parsed.scheme}://{parsed.netloc}"
    return ""


def _strip_leading_frontmatter(md_text: str) -> str:
    return re.sub(r"\A---\r?\n.*?\r?\n---\r?\n?", "", md_text or "", flags=re.DOTALL).lstrip()


def _extract_body_html(html_full: str) -> str:
    match = re.search(r"<body[^>]*>(.*)</body>", html_full or "", flags=re.DOTALL | re.IGNORECASE)
    return match.group(1).strip() if match else (html_full or "").strip()


def _read_json_file(path: Path) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception as exc:
        raise ReleasePackValidationError(f"Invalid JSON in {path}: {exc}") from exc


def _is_article_dir(path: Path) -> bool:
    return path.is_dir() and (path / "article.html").is_file() and (path / "article.md").is_file()


def discover_article_dirs(input_dir: Path) -> tuple[str, list[Path]]:
    """Return `(mode, article_dirs)` where mode is `'single'` or `'batch'`."""
    if not input_dir.exists() or not input_dir.is_dir():
        raise ReleasePackValidationError(f"Input directory does not exist: {input_dir}")

    if _is_article_dir(input_dir):
        return "single", [input_dir]

    children = sorted(
        p for p in input_dir.iterdir() if p.is_dir() and _is_article_dir(p)
    )
    if children:
        return "batch", children

    raise ReleasePackValidationError(
        f"No valid generated article directories (containing article.html + article.md) found in: {input_dir}"
    )


def _assert_draft_safe_payloads(payloads: dict[str, dict[str, Any]]) -> None:
    """Fail-closed enforcement ensuring zero auto-publish flags across all CMS targets."""
    wp = payloads.get("wordpress_rest_v2") or {}
    if wp.get("status") != "draft":
        raise ReleasePackValidationError(
            f"WordPress payload must be draft-safe (status='draft'), got {wp.get('status')!r}"
        )
    wf = payloads.get("webflow_cms_v2") or {}
    if wf.get("isDraft") is not True or wf.get("isArchived") is not False:
        raise ReleasePackValidationError(
            f"Webflow payload must have isDraft=True and isArchived=False, got isDraft={wf.get('isDraft')!r}"
        )
    sh = payloads.get("shopify_os2") or {}
    if sh.get("published") is not False:
        raise ReleasePackValidationError(
            f"Shopify payload must have published=False, got {sh.get('published')!r}"
        )


def _load_and_compile_article(
    article_dir: Path,
    *,
    assembler: Any,
    site_base_url_override: str = "",
    strict_seo_audit: bool = True,
) -> dict[str, Any]:
    """Load, validate (fail-closed), and compile draft-safe CMS payloads for one article directory."""
    missing = [
        fname
        for fname in REQUIRED_ARTICLE_INPUT_FILES
        if not (article_dir / fname).is_file() or (article_dir / fname).stat().st_size == 0
    ]
    if missing:
        raise ReleasePackValidationError(
            f"Article directory {article_dir} is missing required non-empty file(s): {missing}"
        )

    html_text = (article_dir / "article.html").read_text(encoding="utf-8")
    md_text = (article_dir / "article.md").read_text(encoding="utf-8")
    seo_head = _read_json_file(article_dir / "seo_head.json")
    schema_graph = _read_json_file(article_dir / "schema_graph.json")
    bundle = (
        _read_json_file(article_dir / "deliverable_bundle.json")
        if (article_dir / "deliverable_bundle.json").is_file()
        else {}
    )
    audit_file = (
        _read_json_file(article_dir / "audit_and_score.json")
        if (article_dir / "audit_and_score.json").is_file()
        else {}
    )
    summary_file = (
        _read_json_file(article_dir / "summary.json")
        if (article_dir / "summary.json").is_file()
        else {}
    )

    if not html_text.strip() or not md_text.strip():
        raise ReleasePackValidationError(f"Empty article.html or article.md in {article_dir}")

    # Fail-closed retired schema check
    schema_dump = json.dumps(schema_graph, ensure_ascii=False)
    for retired in assembler.RETIRED_SCHEMA_TYPES:
        if f'"{retired}"' in schema_dump:
            raise ReleasePackValidationError(
                f"Retired schema type '{retired}' detected in {article_dir / 'schema_graph.json'}"
            )

    html_audit = assembler.audit_rendered_html_seo(html_text)
    if strict_seo_audit and not html_audit.get("passed"):
        raise ReleasePackValidationError(
            f"HTML SEO audit failed for {article_dir}: {html_audit.get('issues')}"
        )

    input_brief = bundle.get("input_brief") or {}
    compiled_summary = bundle.get("summary") or {}
    keyword = str(
        summary_file.get("keyword")
        or input_brief.get("keyword")
        or compiled_summary.get("keyword")
        or article_dir.name
    ).strip()
    archetype = str(
        summary_file.get("archetype")
        or input_brief.get("archetype")
        or compiled_summary.get("content_type")
        or "informational_blog"
    ).strip()
    location = str(
        summary_file.get("location")
        or input_brief.get("location")
        or compiled_summary.get("location")
        or "Global"
    ).strip()
    title = str(
        seo_head.get("title")
        or summary_file.get("seo_title")
        or compiled_summary.get("seo_title")
        or keyword
    ).strip()
    description = str(seo_head.get("description") or "").strip()
    slug = _slugify(
        str(seo_head.get("slug") or summary_file.get("slug") or compiled_summary.get("slug") or keyword),
        fallback=_slugify(article_dir.name),
    )

    canonical_url = str(
        seo_head.get("canonical_url")
        or summary_file.get("canonical_url")
        or compiled_summary.get("canonical_url")
        or ""
    ).strip()
    clean_override = (site_base_url_override or "").strip().rstrip("/")
    if clean_override:
        canonical_url = f"{clean_override}/{slug}"

    # Build/compile CMS payloads using `assemble_masterpiece_deliverable.compile_multi_cms_import_pack`
    synthetic_state: dict[str, Any] = {
        "content_type": archetype,
        "keyword": keyword,
        "location": location,
        "fields": {
            "L4-301": title,
            "L4-302": description,
            "L4-303": slug,
            "L4-323": schema_graph,
        },
        "masterpiece_score": audit_file.get("masterpiece_score") or {},
    }
    assembled_stub: dict[str, Any] = {
        "masterpiece_page_md": md_text,
        "masterpiece_page_ssr_html": html_text,
        "summary": {
            "content_type": archetype,
            "keyword": keyword,
            "location": location,
            "slug": slug,
            "seo_title": title,
            "canonical_url": canonical_url,
            "masterpiece_composite_score": (audit_file.get("masterpiece_score") or {}).get("composite_score"),
        },
    }
    cms_pack = assembler.compile_multi_cms_import_pack(
        synthetic_state,
        assembled=assembled_stub,
        targets=list(assembler.CMS_TARGETS),
    )
    payloads = dict(cms_pack.get("payloads") or {})

    # Enforce draft-safe invariants explicitly
    payloads["wordpress_rest_v2"]["status"] = "draft"
    payloads["webflow_cms_v2"]["isDraft"] = True
    payloads["webflow_cms_v2"]["isArchived"] = False
    payloads["shopify_os2"]["published"] = False
    _assert_draft_safe_payloads(payloads)

    # Build clean MDX page
    body_md = _strip_leading_frontmatter(md_text)
    escaped_title = title.replace('"', '\\"')
    escaped_desc = description.replace('"', '\\"')
    mdx_text = (
        "---\n"
        f'title: "{escaped_title}"\n'
        f'description: "{escaped_desc}"\n'
        f'slug: "{slug}"\n'
        f'canonical: "{canonical_url}"\n'
        f'archetype: "{archetype}"\n'
        f'keyword: "{keyword.replace(chr(34), chr(92) + chr(34))}"\n'
        "draft: true\n"
        "---\n\n"
        f"{body_md.rstrip()}\n"
    )

    content_sha = assembler.compute_content_sha256(html_text, md_text)
    ms = audit_file.get("masterpiece_score") or {}

    return {
        "source_dir": str(article_dir),
        "slug": slug,
        "keyword": keyword,
        "archetype": archetype,
        "location": location,
        "title": title,
        "description": description,
        "canonical_url": canonical_url,
        "origin": _origin_from_url(canonical_url) or clean_override,
        "content_sha256": content_sha,
        "seo_audit_score": html_audit.get("score_0_100"),
        "seo_audit_passed": bool(html_audit.get("passed")),
        "word_count": html_audit.get("word_count", 0),
        "masterpiece_score": ms.get("composite_score"),
        "masterpiece_tier": ms.get("tier"),
        "payloads": payloads,
        "nextjs_mdx": mdx_text,
    }


def _build_sitemap_xml(articles: list[dict[str, Any]], lastmod: str) -> str:
    lines = [
        '<?xml version="1.0" encoding="UTF-8"?>',
        '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">',
    ]
    for art in articles:
        loc = art["canonical_url"] or f"https://localhost/{art['slug']}"
        priority = "0.9" if art["archetype"] in ("main_service_page", "landing_page_sales") else "0.7"
        lines.extend(
            [
                "  <url>",
                f"    <loc>{xml_escape(loc)}</loc>",
                f"    <lastmod>{xml_escape(lastmod)}</lastmod>",
                "    <changefreq>weekly</changefreq>",
                f"    <priority>{priority}</priority>",
                "  </url>",
            ]
        )
    lines.append("</urlset>")
    xml_text = "\n".join(lines) + "\n"
    # Fail-closed XML well-formedness check
    ET.fromstring(xml_text)
    return xml_text


def _build_robots_txt(site_origin: str) -> str:
    sitemap_url = f"{site_origin.rstrip('/')}/sitemap.xml" if site_origin else "/sitemap.xml"
    return (
        "# Generated by Enterprise Waterfall v3 Local CMS Exporter (draft-safe)\n"
        "User-agent: *\n"
        "Allow: /\n"
        "\n"
        f"Sitemap: {sitemap_url}\n"
    )


def _build_llms_txt(articles: list[dict[str, Any]], site_origin: str) -> str:
    header = site_origin or "Local Release Pack"
    lines = [
        f"# {header}",
        "",
        "> Machine-readable index of draft-safe, SEO/GEO-verified pages exported by Enterprise Waterfall v3.",
        "",
        "## Pages",
        "",
    ]
    for art in articles:
        url = art["canonical_url"] or f"/{art['slug']}"
        desc = art["description"] or f"{art['archetype']} covering {art['keyword']}"
        lines.append(f"- [{art['title']}]({url}): {desc}")
    lines.append("")
    return "\n".join(lines)


def _build_interlinking_graph(articles: list[dict[str, Any]], batch_runner: Any) -> dict[str, Any]:
    intake_rows = [
        {
            "keyword": a["keyword"],
            "content_type": a["archetype"],
            "location": a["location"],
            "initial_inputs": {"site_base_url": a["origin"]} if a["origin"] else {},
        }
        for a in articles
    ]
    base_graph = batch_runner.build_cross_row_sibling_link_index(intake_rows)
    nodes = [
        {
            "slug": a["slug"],
            "title": a["title"],
            "keyword": a["keyword"],
            "archetype": a["archetype"],
            "canonical_url": a["canonical_url"],
            "role": "pillar" if a["archetype"] in ("main_service_page", "landing_page_sales") else "spoke",
        }
        for a in articles
    ]
    edges: list[dict[str, Any]] = []
    for src in nodes:
        for dst in nodes:
            if src["slug"] == dst["slug"]:
                continue
            relation = (
                "spoke_to_pillar"
                if src["role"] == "spoke" and dst["role"] == "pillar"
                else ("pillar_to_spoke" if src["role"] == "pillar" and dst["role"] == "spoke" else "sibling_cross_link")
            )
            edges.append(
                {
                    "from_slug": src["slug"],
                    "to_slug": dst["slug"],
                    "to_url": dst["canonical_url"] or f"/{dst['slug']}",
                    "anchor_text": dst["title"],
                    "relation": relation,
                }
            )
    return {
        "graph_version": EXPORTER_VERSION,
        "node_count": len(nodes),
        "edge_count": len(edges),
        "nodes": nodes,
        "edges": edges,
        "batch_sibling_index": base_graph,
    }


def _write_bytes_recorded(path: Path, data: bytes, base_dir: Path, records: list[dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
    rel = path.relative_to(base_dir).as_posix()
    records.append(
        {
            "name": rel,
            "path": str(path),
            "bytes": len(data),
            "sha256": hashlib.sha256(data).hexdigest(),
        }
    )


def export_local_cms_release_pack(
    *,
    input_dir: str | Path,
    output_dir: str | Path | None = None,
    site_base_url: str = "",
    strict_seo_audit: bool = True,
) -> dict[str, Any]:
    """
    Compile a complete, draft-safe, fail-closed CMS & Site Release Pack from a local
    article directory or multi-article batch folder.
    """
    in_path = Path(input_dir)
    mode, article_dirs = discover_article_dirs(in_path)
    out_path = Path(output_dir) if output_dir else (in_path / "release_pack")
    out_path.mkdir(parents=True, exist_ok=True)

    assembler = get_assembler()
    batch_runner = get_batch_runner()

    compiled_articles: list[dict[str, Any]] = [
        _load_and_compile_article(
            adir,
            assembler=assembler,
            site_base_url_override=site_base_url,
            strict_seo_audit=strict_seo_audit,
        )
        for adir in article_dirs
    ]

    site_origin = (
        _origin_from_url(site_base_url)
        or next((a["origin"] for a in compiled_articles if a["origin"]), "")
    )
    lastmod = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    written_files: list[dict[str, Any]] = []

    if mode == "single":
        art = compiled_articles[0]
        wp_payload = art["payloads"]["wordpress_rest_v2"]
        wf_payload = art["payloads"]["webflow_cms_v2"]
        sh_payload = art["payloads"]["shopify_os2"]
        mdx_payload = art["nextjs_mdx"]
    else:
        # Write per-article CMS files under articles/<slug>/ AND aggregate root files
        wp_items: list[dict[str, Any]] = []
        wf_items: list[dict[str, Any]] = []
        sh_items: list[dict[str, Any]] = []
        mdx_sections: list[str] = []
        for art in compiled_articles:
            sub = out_path / "articles" / art["slug"]
            wp = art["payloads"]["wordpress_rest_v2"]
            wf = art["payloads"]["webflow_cms_v2"]
            sh = art["payloads"]["shopify_os2"]
            _write_bytes_recorded(
                sub / "wordpress_post.json",
                (json.dumps(wp, ensure_ascii=False, indent=2) + "\n").encode("utf-8"),
                out_path,
                written_files,
            )
            _write_bytes_recorded(
                sub / "webflow_item.json",
                (json.dumps(wf, ensure_ascii=False, indent=2) + "\n").encode("utf-8"),
                out_path,
                written_files,
            )
            _write_bytes_recorded(
                sub / "shopify_article.json",
                (json.dumps(sh, ensure_ascii=False, indent=2) + "\n").encode("utf-8"),
                out_path,
                written_files,
            )
            _write_bytes_recorded(
                sub / "nextjs_page.mdx",
                art["nextjs_mdx"].encode("utf-8"),
                out_path,
                written_files,
            )
            wp_items.append(wp)
            wf_items.append(wf)
            sh_items.append(sh)
            mdx_sections.append(f"- [{art['title']}](./articles/{art['slug']}/nextjs_page.mdx)")

        wp_payload = {"mode": "batch", "status": "draft", "auto_publish": False, "items": wp_items}
        wf_payload = {"mode": "batch", "isDraft": True, "isArchived": False, "auto_publish": False, "items": wf_items}
        sh_payload = {"mode": "batch", "published": False, "auto_publish": False, "items": sh_items}
        mdx_payload = (
            "---\n"
            f'title: "Batch Release Index ({len(compiled_articles)} pages)"\n'
            "draft: true\n"
            "---\n\n"
            "# Batch Release Index\n\n"
            + "\n".join(mdx_sections)
            + "\n"
        )

    sitemap_xml = _build_sitemap_xml(compiled_articles, lastmod)
    robots_txt = _build_robots_txt(site_origin)
    llms_txt = _build_llms_txt(compiled_articles, site_origin)
    interlinking_graph = _build_interlinking_graph(compiled_articles, batch_runner)

    root_specs: list[tuple[str, bytes]] = [
        ("wordpress_post.json", (json.dumps(wp_payload, ensure_ascii=False, indent=2) + "\n").encode("utf-8")),
        ("webflow_item.json", (json.dumps(wf_payload, ensure_ascii=False, indent=2) + "\n").encode("utf-8")),
        ("shopify_article.json", (json.dumps(sh_payload, ensure_ascii=False, indent=2) + "\n").encode("utf-8")),
        ("nextjs_page.mdx", mdx_payload.encode("utf-8")),
        ("sitemap.xml", sitemap_xml.encode("utf-8")),
        ("robots.txt", robots_txt.encode("utf-8")),
        ("llms.txt", llms_txt.encode("utf-8")),
        ("interlinking_graph.json", (json.dumps(interlinking_graph, ensure_ascii=False, indent=2) + "\n").encode("utf-8")),
    ]
    for fname, raw in root_specs:
        _write_bytes_recorded(out_path / fname, raw, out_path, written_files)

    manifest: dict[str, Any] = {
        "exporter_version": EXPORTER_VERSION,
        "status": "PASS",
        "mode": mode,
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "input_dir": str(in_path),
        "output_dir": str(out_path),
        "site_origin": site_origin,
        "auto_publish": False,
        "draft_safe_verified": True,
        "retired_schema_absent": True,
        "article_count": len(compiled_articles),
        "articles": [
            {
                "slug": a["slug"],
                "keyword": a["keyword"],
                "archetype": a["archetype"],
                "title": a["title"],
                "canonical_url": a["canonical_url"],
                "seo_audit_score": a["seo_audit_score"],
                "seo_audit_passed": a["seo_audit_passed"],
                "masterpiece_score": a["masterpiece_score"],
                "masterpiece_tier": a["masterpiece_tier"],
                "word_count": a["word_count"],
                "content_sha256": a["content_sha256"],
            }
            for a in compiled_articles
        ],
        "files": written_files,
    }
    manifest_bytes = (json.dumps(manifest, ensure_ascii=False, indent=2) + "\n").encode("utf-8")
    (out_path / "release_manifest.json").write_bytes(manifest_bytes)
    manifest["manifest_file"] = str(out_path / "release_manifest.json")
    return manifest


def build_arg_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Compile a draft-safe, fail-closed local CMS & Site Release Pack from generated articles."
    )
    parser.add_argument(
        "--input-dir",
        required=True,
        help="Path to a single generated article directory or multi-article batch folder.",
    )
    parser.add_argument(
        "--output-dir",
        default=None,
        help="Output directory for the release pack (default: <input-dir>/release_pack).",
    )
    parser.add_argument(
        "--site-base-url",
        default="",
        help="Optional site base URL override for canonical URLs, sitemap.xml, and robots.txt.",
    )
    parser.add_argument(
        "--strict-seo-audit",
        action=argparse.BooleanOptionalAction,
        default=True,
        help="Fail closed if HTML SEO audit fails (default: True).",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_arg_parser()
    args = parser.parse_args(argv)
    try:
        manifest = export_local_cms_release_pack(
            input_dir=args.input_dir,
            output_dir=args.output_dir,
            site_base_url=args.site_base_url,
            strict_seo_audit=bool(args.strict_seo_audit),
        )
        print(json.dumps(manifest, ensure_ascii=False, indent=2))
        return 0
    except Exception as exc:  # noqa: BLE001
        print(
            json.dumps({"status": "ERROR", "error": str(exc)}, ensure_ascii=False, indent=2),
            file=sys.stderr,
        )
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
