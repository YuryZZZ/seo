#!/usr/bin/env python3
"""CLI interface for SEO/GEO Framework."""

import argparse
import html
import os
from pathlib import Path
import re
import sys
from urllib.parse import urlsplit

sys.path.insert(0, os.path.abspath(os.path.dirname(__file__)))

def parse_args():
    parser = argparse.ArgumentParser(description="SEO/GEO Framework CLI")
    subparsers = parser.add_subparsers(dest="command", help="Commands")
    
    # Audit command
    audit_parser = subparsers.add_parser("audit", help="Run SEO audit on a site")
    audit_parser.add_argument("url", help="Target URL to audit")
    audit_parser.add_argument("--max-pages", type=int, default=50, help="Max pages to crawl")
    
    # Sitemap command
    sitemap_parser = subparsers.add_parser("sitemap", help="Generate sitemap")
    sitemap_parser.add_argument("url", help="Base URL")
    sitemap_parser.add_argument("--output", "-o", help="Optional output file path for generated XML")
    
    # Serve command
    serve_parser = subparsers.add_parser("serve", help="Run the API server locally")
    serve_parser.add_argument(
        "--host",
        default="127.0.0.1",
        help="Host interface to bind (default: 127.0.0.1)",
    )
    serve_parser.add_argument("--port", type=int, default=8080, help="Port to run on")

    # pSEO command
    pseo_parser = subparsers.add_parser("pseo", help="Bulk generate programmatic SEO pages")
    pseo_parser.add_argument("--data", required=True, help="Path to CSV or JSON dataset")
    pseo_parser.add_argument("--title-tmpl", required=True, help="Jinja2 template for page title")
    pseo_parser.add_argument("--meta-tmpl", required=True, help="Jinja2 template for meta description")
    pseo_parser.add_argument("--h1-tmpl", required=True, help="Jinja2 template for H1")
    pseo_parser.add_argument("--body-tmpl", required=True, help="Jinja2 template for page body")
    pseo_parser.add_argument("--out-dir", default="output/pseo_pages", help="Output directory to save pages")
    pseo_parser.add_argument("--no-spin", dest="spin", action="store_false", help="Disable synonym spin-text")
    pseo_parser.set_defaults(spin=True)
    pseo_parser.add_argument("--seed-key", help="Column/field name to seed spin-text generator")
    
    return parser.parse_args()

def _validate_http_url(url: str) -> str:
    """Validate an http(s) URL without crashing on malformed IPv6/port inputs."""
    if not isinstance(url, str):
        raise ValueError("URL must be a non-empty http(s) URL string")
    cleaned = url.strip()
    if not cleaned or any(ord(ch) < 32 or ch == "\x7f" for ch in cleaned):
        raise ValueError(f"Invalid URL: {url!r}")
    try:
        parsed = urlsplit(cleaned)
        _ = parsed.port
    except ValueError as exc:
        raise ValueError(f"Invalid URL: {url!r}") from exc
    if parsed.scheme.lower() not in ("http", "https") or not parsed.hostname:
        raise ValueError(f"URL must use http:// or https:// with a valid host: {url!r}")
    return cleaned


def run_audit(url: str, max_pages: int):
    safe_url = _validate_http_url(url)
    if isinstance(max_pages, bool) or not isinstance(max_pages, int) or max_pages < 1:
        raise ValueError(f"max_pages must be a positive integer, got {max_pages!r}")
    print(f"Auditing {safe_url}...")
    try:
        from src.auditor import SEOAuditor
        import json
        auditor = SEOAuditor(safe_url, max_pages=max_pages)
        report = auditor.crawl_and_audit()
        print(json.dumps(report, indent=2))
    except ImportError:
        print("Error: Could not import auditor. Make sure you are in the project root.")
        sys.exit(1)

def run_sitemap(url: str, output: str = None):
    from datetime import datetime, timezone
    from src.sitemap_generator import SitemapGenerator

    safe_url = _validate_http_url(url)
    xml_output = SitemapGenerator.generate([
        {
            "loc": safe_url,
            "lastmod": datetime.now(timezone.utc).strftime("%Y-%m-%d"),
            "changefreq": "weekly",
            "priority": "1.0",
        }
    ])
    if output is not None:
        if not isinstance(output, str) or not output.strip() or "\x00" in output:
            raise ValueError(f"Invalid sitemap output path: {output!r}")
        out_dir = os.path.dirname(os.path.abspath(output))
        if out_dir:
            os.makedirs(out_dir, exist_ok=True)
        with open(output, "w", encoding="utf-8") as f:
            f.write(xml_output)
        print(f"Sitemap written to {output}")
    else:
        print(xml_output)


def run_serve(port: int, host: str = "127.0.0.1"):
    if isinstance(port, bool) or not isinstance(port, int) or not (1 <= port <= 65535):
        raise ValueError(f"port must be an integer between 1 and 65535, got {port!r}")
    if not isinstance(host, str) or not host.strip() or "\x00" in host:
        raise ValueError(f"Invalid host: {host!r}")
    print(f"Starting server on {host}:{port}...")
    import uvicorn
    from src.main import app
    uvicorn.run(app, host=host, port=port)


def _sanitize_filename_stem(raw_value: str, fallback: str, *, lowercase: bool = False) -> str:
    """Sanitize a filename stem to alphanumeric, dash, and underscore characters only."""
    if raw_value is None:
        return fallback
    text = str(raw_value).strip().replace(" ", "-")
    if lowercase:
        text = text.lower()
    sanitized = re.sub(r"[^A-Za-z0-9_-]+", "-", text).strip("-_")
    return sanitized or fallback


def _resolve_safe_output_path(out_dir: Path, filename: str) -> Path:
    """Ensure the resolved output file path stays strictly inside out_dir."""
    if (
        not isinstance(filename, str)
        or not filename
        or "\x00" in filename
        or "/" in filename
        or "\\" in filename
        or filename in (".", "..")
    ):
        raise ValueError(f"Refusing to write outside output directory: {filename!r}")
    out_root = Path(out_dir).resolve()
    candidate = (out_root / filename).resolve()
    if not candidate.is_relative_to(out_root) or candidate == out_root or candidate.parent != out_root:
        raise ValueError(f"Refusing to write outside output directory: {filename!r}")
    return candidate


def run_pseo(data_path: str, title_tmpl: str, meta_tmpl: str, h1_tmpl: str, body_tmpl: str, out_dir: str, spin: bool, seed_key: str):
    if not isinstance(data_path, str) or not data_path.strip() or "\x00" in data_path:
        raise ValueError("Invalid data_path")
    if not isinstance(out_dir, str) or not out_dir.strip() or "\x00" in out_dir:
        raise ValueError("Invalid out_dir")
    try:
        from src.pseo_engine import PSEODataParser, PSEOEngine
    except ImportError:
        from pseo_engine import PSEODataParser, PSEOEngine

    # Resolve input data format (case-insensitive extension)
    suffix = Path(data_path).suffix.lower()
    if suffix == ".csv":
        dataset = PSEODataParser.parse_csv(data_path)
    elif suffix == ".json":
        dataset = PSEODataParser.parse_json(data_path)
    else:
        raise ValueError("Unsupported data source format. Must be .csv or .json")

    engine = PSEOEngine(
        title_template=title_tmpl,
        meta_desc_template=meta_tmpl,
        h1_template=h1_tmpl,
        body_template=body_tmpl
    )

    results = engine.bulk_render(dataset, spin=spin, seed_key=seed_key)

    # Write output to out_dir
    out_root = Path(out_dir).resolve()
    out_root.mkdir(parents=True, exist_ok=True)
    for r in results:
        idx = r["row_index"]
        rendered = r["rendered"]

        # Use sanitized slug/seed_key or index as filename
        fallback_stem = f"page-{idx}"
        if seed_key and seed_key in r["data"]:
            stem = _sanitize_filename_stem(r["data"][seed_key], fallback_stem, lowercase=True)
        elif "slug" in r["data"]:
            stem = _sanitize_filename_stem(r["data"]["slug"], fallback_stem, lowercase=False)
        else:
            stem = fallback_stem

        filename = f"{stem}.html"
        file_path = _resolve_safe_output_path(out_root, filename)

        safe_title = html.escape(str(rendered["title"]), quote=True)
        safe_meta = html.escape(str(rendered["meta_description"]), quote=True)
        safe_h1 = html.escape(str(rendered["h1"]), quote=True)
        body_lines = str(rendered["body"]).replace("\r\n", "\n").split("\n")
        body_html = "<br>".join(html.escape(line, quote=True) for line in body_lines)

        html_content = f"""<!DOCTYPE html>
<html>
<head>
    <title>{safe_title}</title>
    <meta name="description" content="{safe_meta}">
</head>
<body>
    <h1>{safe_h1}</h1>
    <div>
        {body_html}
    </div>
</body>
</html>"""

        with open(file_path, "w", encoding="utf-8") as f:
            f.write(html_content)

    print(f"Generated {len(results)} pages in {out_dir}")

def main():
    args = parse_args()
    
    if args.command == "audit":
        run_audit(args.url, args.max_pages)
    elif args.command == "sitemap":
        run_sitemap(args.url, getattr(args, "output", None))
    elif args.command == "serve":
        run_serve(args.port, host=args.host)
    elif args.command == "pseo":
        run_pseo(
            data_path=args.data,
            title_tmpl=args.title_tmpl,
            meta_tmpl=args.meta_tmpl,
            h1_tmpl=args.h1_tmpl,
            body_tmpl=args.body_tmpl,
            out_dir=args.out_dir,
            spin=args.spin,
            seed_key=args.seed_key
        )
    else:
        print("Please specify a command. Use --help for options.")
        sys.exit(1)

if __name__ == "__main__":
    main()
