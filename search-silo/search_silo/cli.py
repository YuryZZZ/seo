"""Command line: python -m search_silo.cli <command>"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
import tempfile
from datetime import date, timedelta
from typing import Any

from . import ai_visibility, competitors, envfile, export_brief, handoff_export, log_analysis, report_html, site_audit, trends
from .errors import SiloError
from .jobs import db_path_for
from .page_audit import audit_url, domain_of
from .registry import ENGINES, Registry
from .store import Store, is_postgres_dsn

_HOST_RE = re.compile(r"^[a-z0-9][a-z0-9.-]*$")
_SAFE_OUT_FILE_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]*$")


def _keywords(args) -> list[str]:
    kws = list(args.keyword or [])
    if args.keywords_file:
        with open(args.keywords_file, encoding="utf-8") as fh:
            # strip first, so an indented comment line is a comment too
            kws += [s for s in (line.strip() for line in fh) if s and not s.startswith("#")]
    return list(dict.fromkeys(kws))


def main(argv: list[str] | None = None) -> int:
    env_report, argv = envfile.startup(argv)     # first: providers read the environment
    opened: list[Store] = []
    try:
        return _main(argv, opened, env_report)
    finally:
        for store in opened:
            store.close()


def _site_domain(raw: str) -> str:
    val = (raw or "").strip()
    if val.lower().startswith("sc-domain:"):
        val = val[len("sc-domain:"):].strip()
    if not val:
        raise SiloError("site domain must not be empty")
    if "://" not in val and ("/" in val or "\\" in val or " " in val):
        raise SiloError(f"invalid site domain: {raw!r}")
    dom = domain_of(val).split(":", 1)[0]
    if not dom or len(dom) > 253 or ".." in dom or dom.endswith((".", "-")) or not _HOST_RE.fullmatch(dom):
        raise SiloError(f"invalid site domain: {raw!r}")
    return dom


def _is_site_scoped_path(path: str, domain: str) -> bool:
    if is_postgres_dsn(path) or "{domain}" in path or path == ":memory:":
        return False
    base = os.path.basename(path)
    stem, _ = os.path.splitext(base)
    norm = path.replace("\\", "/")
    return stem == domain or stem.endswith("." + domain) or domain in norm.split("/")[:-1]


def _db_path(db: str | None, domain: str) -> str:
    effective = (
        (db or "").strip()
        or (os.getenv("SEARCH_SILO_DB") or "").strip()
        or (os.getenv("DATABASE_URL") or "").strip()
        or "search_silo.db"
    )
    if effective == ":memory:":
        return effective
    if is_postgres_dsn(effective):
        return db_path_for(effective, domain)
    if _is_site_scoped_path(effective, domain):
        return effective
    return db_path_for(effective, domain)


def _open(path: str | None, opened: list[Store], site_domain: str | None = None) -> Store:
    dom = _site_domain(site_domain) if site_domain else ""
    resolved = _db_path(path, dom) if dom else path
    store = Store(resolved, site_domain=dom)
    opened.append(store)
    return store


def _command_site_domain(args) -> str:
    if args.cmd in ("import-gsc", "import-bing"):
        return args.own_domain or args.site
    return args.own_domain


def _safe_out_path(out_root: str, filename: str) -> str:
    """Resolve `filename` inside `out_root`, rejecting traversal or unsafe names."""
    if (
        not isinstance(filename, str)
        or not filename
        or "/" in filename
        or "\\" in filename
        or "\x00" in filename
        or ".." in filename
        or os.path.basename(filename) != filename
        or not _SAFE_OUT_FILE_RE.fullmatch(filename)
    ):
        raise SiloError(f"unsafe output filename: {filename!r}")
    target = os.path.realpath(os.path.join(out_root, filename))
    if os.path.commonpath([out_root, target]) != out_root or target == out_root:
        raise SiloError(f"unsafe output path: {filename!r}")
    return target


def _atomic_write_json(target: str, payload: Any) -> None:
    """Write `payload` as strict RFC-8259 JSON atomically without deleting unrelated files."""
    parent = os.path.dirname(target)
    base = os.path.basename(target)
    fd, tmp_path = tempfile.mkstemp(prefix=f".{base}.", suffix=".tmp", dir=parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as fh:
            json.dump(payload, fh, ensure_ascii=False, indent=2, allow_nan=False)
            fh.write("\n")
        os.replace(tmp_path, target)
    except Exception:
        try:
            if os.path.exists(tmp_path):
                os.unlink(tmp_path)
        except OSError:
            pass
        raise


def _atomic_write_bytes(target: str, data: bytes) -> None:
    """Write `data` to `target` atomically via a temp file in the parent directory."""
    parent = os.path.dirname(target)
    base = os.path.basename(target)
    fd, tmp_path = tempfile.mkstemp(prefix=f".{base}.", suffix=".tmp", dir=parent)
    try:
        with os.fdopen(fd, "wb") as fh:
            fh.write(data)
        os.replace(tmp_path, target)
    except Exception:
        try:
            if os.path.exists(tmp_path):
                os.unlink(tmp_path)
        except OSError:
            pass
        raise


def _export_handoff_zip(
    store: Store,
    own_domain: str,
    zip_target: str,
    *,
    country: str | None = None,
) -> tuple[dict[str, Any], int]:
    """Export a deterministic HANDOFF.md ZIP archive atomically to `zip_target`."""
    if not isinstance(zip_target, str) or any(ord(c) < 32 or ord(c) == 127 for c in zip_target):
        raise SiloError("output zip path must not contain null or control characters")
    raw_zip = zip_target.strip()
    if not raw_zip or raw_zip.endswith(("/", "\\")):
        raise SiloError("output zip path must not be empty")
    if ".." in re.split(r"[/\\]+", raw_zip):
        raise SiloError(f"path traversal is not allowed in output zip path: {zip_target!r}")

    zip_path = os.path.realpath(raw_zip)
    if os.path.isdir(zip_path):
        raise SiloError(f"output zip path is a directory: {raw_zip}")

    dom = _site_domain(own_domain)
    zip_bytes, meta = handoff_export.build_handoff_zip_bytes(store, dom, country=country)

    parent = os.path.dirname(zip_path)
    if parent:
        if os.path.exists(parent) and not os.path.isdir(parent):
            raise SiloError(f"output parent path is not a directory: {parent}")
        os.makedirs(parent, exist_ok=True)
    _atomic_write_bytes(zip_path, zip_bytes)

    total_pages = int(meta.get("total_pages", 0))
    valid_pages = int(meta.get("valid_pages", 0))
    problems_count = int(meta.get("handoff_problems_count", 0))
    files_written = int(meta.get("files_count", 0))
    summary = {
        "own_domain": dom,
        "zip": str(zip_path),
        "bytes": len(zip_bytes),
        "total_pages": total_pages,
        "valid_pages": valid_pages,
        "handoff_problems_count": problems_count,
        "files_written": files_written,
    }
    return summary, (0 if problems_count == 0 else 1)


def _export_handoff(
    store: Store,
    own_domain: str,
    out_dir: str,
    country: str | None = None,
) -> tuple[dict[str, Any], int]:
    """Export HANDOFF.md content_map.json and page-<id>.json files into `out_dir`."""
    raw_out = (out_dir or "").strip()
    if not raw_out or "\x00" in raw_out:
        raise SiloError("output directory must not be empty")
    if os.path.exists(raw_out) and not os.path.isdir(raw_out):
        raise SiloError(f"output path is not a directory: {raw_out}")
    os.makedirs(raw_out, exist_ok=True)
    out_root = os.path.realpath(raw_out)

    bundle = handoff_export.build_handoff_bundle(store, own_domain, country=country)
    content_map = {k: v for k, v in bundle.items() if k != "cases"}
    _atomic_write_json(_safe_out_path(out_root, "content_map.json"), content_map)
    files_written = 1

    cases = bundle.get("cases") if isinstance(bundle.get("cases"), dict) else {}
    for page in bundle.get("pages") or []:
        page_id = str(page.get("page_id") or "").strip()
        if not page_id or page_id not in cases:
            raise SiloError(f"missing case payload for page_id: {page_id!r}")
        fname = f"page-{page_id}.json"
        _atomic_write_json(_safe_out_path(out_root, fname), cases[page_id])
        files_written += 1

    counts = bundle.get("counts") if isinstance(bundle.get("counts"), dict) else {}
    total_pages = int(counts.get("total_pages", 0))
    valid_pages = int(counts.get("valid_pages", 0))
    problems_count = int(counts.get("handoff_problems_count", 0))
    summary = {
        "own_domain": bundle.get("site_domain", own_domain),
        "out_dir": raw_out,
        "total_pages": total_pages,
        "valid_pages": valid_pages,
        "handoff_problems_count": problems_count,
        "files_written": files_written,
    }
    return summary, (0 if problems_count == 0 else 1)


def _main(argv: list[str] | None, opened: list[Store], env_report: dict | None = None) -> int:
    p = argparse.ArgumentParser(prog="search-silo", epilog=(
        "--env-file PATH (repeatable, before or after the command) reads KEY=VALUE lines from PATH "
        "instead of $SEARCH_SILO_ENV_FILE or ./.env. Variables already set in the environment win."))
    p.add_argument("--db", default=None, help="SQLite base path or PostgreSQL DSN (isolated per site; default: $SEARCH_SILO_DB or search_silo.db)")
    sub = p.add_subparsers(dest="cmd", required=True)
    sub.add_parser("status", help="which providers are configured")
    sc = sub.add_parser("selfcheck", help="one real call per configured provider; checks the live response shape")
    sc.add_argument("--only", default=""); sc.add_argument("--free-only", action="store_true")
    sc.add_argument("--json", action="store_true", help="print the full report as JSON")
    s = sub.add_parser("serp", help="one query across engines")
    s.add_argument("query"); s.add_argument("--engines", default="google,bing,duckduckgo,brave")
    s.add_argument("--country", default="gb"); s.add_argument("--save", action="store_true")
    s.add_argument("--own-domain", default=None, help="site domain for --save (required when --save is set)")
    r = sub.add_parser("research", help="SERPs + page audits for many keywords, saved to the DB")
    r.add_argument("--own-domain", required=True); r.add_argument("--keyword", action="append")
    r.add_argument("--keywords-file"); r.add_argument("--engines", default="google,bing")
    r.add_argument("--country", default="gb"); r.add_argument("--top", type=int, default=10)
    r.add_argument("--no-audit", action="store_true"); r.add_argument("--page-speed", action="store_true")
    rep = sub.add_parser("report", help="leaderboard and per-keyword gaps from the DB")
    rep.add_argument("--country", default=None, help="limit to one country (default: all in this DB)")
    rep.add_argument("--own-domain", required=True); rep.add_argument("--top", type=int, default=10)
    v = sub.add_parser("volumes", help="real monthly search volumes for keywords in the DB")
    v.add_argument("--own-domain", required=True)
    v.add_argument("--keyword", action="append"); v.add_argument("--keywords-file")
    v.add_argument("--country", default="gb"); v.add_argument("--language", default="en")
    bl = sub.add_parser("backlinks", help="real backlink totals for own site and top competitors")
    bl.add_argument("--own-domain", required=True); bl.add_argument("--top", type=int, default=20)
    lg = sub.add_parser("logs", help="which search and AI crawlers actually visit (server access log)")
    lg.add_argument("path")
    sf = sub.add_parser("serp-features", help="AI Overview, featured snippet and other result features per keyword")
    sf.add_argument("--own-domain", required=True); sf.add_argument("--keyword", action="append")
    sf.add_argument("--keywords-file"); sf.add_argument("--country", default="gb")
    tr = sub.add_parser("trends", help="what changed between snapshots: ranks, competitors, AI citations")
    tr.add_argument("--own-domain", required=True); tr.add_argument("--top", type=int, default=10)
    hr = sub.add_parser("html-report", help="one self-contained HTML dashboard for a site")
    hr.add_argument("--country", default=None, help="limit to one country (default: all in this DB)")
    hr.add_argument("--own-domain", required=True); hr.add_argument("--out", default="report.html")
    hr.add_argument("--top", type=int, default=10)
    eb = sub.add_parser("export-briefs", help="one research brief (JSON) per keyword, for a content pipeline")
    eb.add_argument("--country", default=None, help="limit to one country (default: all in this DB)")
    eb.add_argument("--own-domain", required=True); eb.add_argument("--out", default="briefs")
    eb.add_argument("--top", type=int, default=10)
    eh = sub.add_parser("export-handoff", help="HANDOFF.md-compliant content_map.json and page-<id>.json files")
    eh.add_argument("--own-domain", required=True)
    dest_group = eh.add_mutually_exclusive_group(required=True)
    dest_group.add_argument("--out", default=None, help="output directory")
    dest_group.add_argument("--zip", default=None, help="output .zip file path")
    eh.add_argument("--country", default=None, help="limit to one country (default: all in this DB)")
    g = sub.add_parser("import-gsc", help="pull Search Console data into the DB")
    g.add_argument("--site", required=True); g.add_argument("--own-domain", default=None)
    g.add_argument("--days", type=int, default=90)
    g.add_argument("--no-ai", action="store_true", help="skip the generative AI slice")
    g.add_argument("--country", default="gb", help="country the site's keywords belong to")
    b = sub.add_parser("import-bing", help="pull Bing Webmaster data into the DB")
    b.add_argument("--site", required=True); b.add_argument("--own-domain", default=None)
    a = sub.add_parser("audit", help="measure one page"); a.add_argument("url")
    sa = sub.add_parser("site-audit", help="audit every page in a site's sitemaps and list issues")
    sa.add_argument("site"); sa.add_argument("--limit", type=int, default=200)
    sa.add_argument("--save", action="store_true", help="store each page audit in the DB")
    sa.add_argument("--own-domain", default=None)
    x = sub.add_parser("ai-access", help="which AI crawlers robots.txt lets in"); x.add_argument("site")
    y = sub.add_parser("ai-ready", help="AI-search readiness checks for one page"); y.add_argument("url")
    z = sub.add_parser("ai-citations", help="ask AI answer engines and record who is cited")
    z.add_argument("--own-domain", required=True); z.add_argument("--keyword", action="append")
    z.add_argument("--keywords-file")
    w = sub.add_parser("ai-report", help="citation share and most-cited domains from the DB")
    w.add_argument("--own-domain", required=True)
    args = p.parse_args(argv)
    reg = Registry()
    exit_code = 0
    try:
        if args.cmd == "selfcheck":
            from . import selfcheck
            try:
                out = selfcheck.run_checks(reg, only=[x for x in args.only.split(",") if x] or None,
                                           include_paid=not args.free_only)
            except ValueError as exc:
                print(json.dumps({"status": "error", "detail": str(exc)}, indent=2, allow_nan=False))
                return 2
            if out["summary"]["fail"]:
                exit_code = 1
        elif args.cmd == "status":
            env_report = env_report or {"files_read": [], "loaded": []}
            out = {**reg.status(), "env_files_read": env_report["files_read"],
                   "env_keys_loaded": env_report["loaded"]}
        elif args.cmd == "audit":
            out = audit_url(args.url)
        elif args.cmd == "logs":
            out = log_analysis.analyse_file(args.path)
        elif args.cmd == "site-audit":
            store = _open(args.db, opened, args.own_domain or args.site) if args.save else None
            res = site_audit.audit_site(args.site, limit=args.limit, store=store)
            res.pop("results", None)
            out = res
        elif args.cmd == "ai-access":
            out = ai_visibility.ai_crawler_access(args.site)
        elif args.cmd == "ai-ready":
            out = ai_visibility.ai_readiness(args.url)
        elif args.cmd == "serp":
            if args.save and not args.own_domain:
                p.error("--own-domain is required when --save is set")
            store = _open(args.db, opened, args.own_domain) if args.save else None
            engines = [e for e in args.engines.split(",") if e]
            resps = reg.serp_multi(args.query, engines, country=args.country)
            if store is not None:
                for resp in resps:
                    store.save_serp(resp, args.country)
            out = [x.to_dict() for x in resps]
        else:
            store = _open(args.db, opened, _command_site_domain(args))
            if args.cmd == "research":
                kws = _keywords(args)
                if not kws:
                    p.error("give --keyword or --keywords-file")
                engines = [e for e in args.engines.split(",") if e in ENGINES]
                out = competitors.research(store, reg, kws, args.own_domain, engines, args.country,
                                           top_n=args.top, audit=not args.no_audit, page_speed=args.page_speed)
            elif args.cmd == "ai-citations":
                kws = _keywords(args)
                if not kws:
                    p.error("give --keyword or --keywords-file")
                out = ai_visibility.citation_check(store, reg, kws, args.own_domain)
            elif args.cmd == "ai-report":
                out = ai_visibility.citation_report(store, args.own_domain)
            elif args.cmd == "volumes":
                out = competitors.fetch_volumes(store, reg, _keywords(args) or None, args.country, args.language)
            elif args.cmd == "backlinks":
                out = competitors.fetch_backlinks(store, reg, args.own_domain, args.top)
            elif args.cmd == "serp-features":
                kws = _keywords(args) or store.all_keywords(args.country)
                out = competitors.fetch_serp_features(store, reg, kws, args.own_domain, args.country)
            elif args.cmd == "trends":
                out = trends.full_trends(store, args.own_domain, args.top)
            elif args.cmd == "html-report":
                out = report_html.write_report(store, args.own_domain, args.out, args.top, country=args.country)
            elif args.cmd == "export-briefs":
                out = export_brief.export_briefs(store, args.own_domain, args.out, args.top, country=args.country)
            elif args.cmd == "export-handoff":
                dom = store.site_domain or _site_domain(args.own_domain)
                if args.zip is not None:
                    out, exit_code = _export_handoff_zip(store, dom, args.zip, country=args.country)
                else:
                    out, exit_code = _export_handoff(store, dom, args.out, country=args.country)
            elif args.cmd == "report":
                out = competitors.full_report(store, args.own_domain, args.top, country=args.country)
            elif args.cmd == "import-gsc":
                end = date.today() - timedelta(days=2)
                start = end - timedelta(days=args.days)
                rows = reg.gsc.search_analytics(args.site, start.isoformat(), end.isoformat())
                out = {"gsc": store.save_owned(args.site, "gsc", rows, start.isoformat(), end.isoformat())}
                store.add_keywords([x.keys.get("query", "") for x in rows], args.country, "gsc")
                if not args.no_ai:
                    ai = reg.gsc.search_analytics(args.site, start.isoformat(), end.isoformat(), generative_ai=True)
                    out["gsc_generative_ai"] = store.save_owned(args.site, "gsc_ai", ai, start.isoformat(), end.isoformat())
            else:
                out = {"bing_queries": store.save_owned(args.site, "bing", reg.bing.query_stats(args.site)),
                       "bing_pages": store.save_owned(args.site, "bing_pages", reg.bing.page_stats(args.site))}
    except SiloError as exc:
        print(json.dumps({"status": "error", "detail": str(exc)}, indent=2, allow_nan=False))
        return 2
    print(json.dumps(out, indent=2, default=str, allow_nan=False))
    return exit_code


if __name__ == "__main__":
    sys.exit(main())
