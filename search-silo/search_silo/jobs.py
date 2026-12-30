"""Scheduled job runner. One JSON config serves any number of websites from one database.

    python -m search_silo.jobs --config sites.json [--only-domain example.com] [--steps research,ai_access]

Every step reports one honest status:
  ok              the step ran and produced data
  skipped         its input is missing (no keywords, no site id configured)
  not_configured  a provider has no credentials; nothing was fabricated
  error           anything else; the message is recorded and later steps still run

Steps always run in the order of STEP_ORDER, whatever order the config lists them in.

Note: all tenant tables (keywords, serp_snapshots, serp_features, ai_answers, keyword_volumes,
job_runs) are partitioned by site_domain so a shared PostgreSQL or SQLite database stays
isolated per site.
"""
from __future__ import annotations

import argparse
import json
import logging
import math
import os
import re
import sys
from collections import Counter
from datetime import date, timedelta
from typing import Any, Callable

from . import ai_visibility, cloud_vault, competitors, envfile, export_brief, site_audit
from .errors import NotConfigured
from .models import utcnow
from .page_audit import domain_of
from .registry import ENGINES, Registry
from .store import Store, resolve_db_target

STEP_ORDER = ["import_gsc", "import_bing", "site_audit", "research", "volumes", "serp_features", "backlinks",
              "ai_access", "ai_citations", "export_briefs"]
KEYWORD_STEPS = {"research", "volumes", "serp_features", "ai_citations", "export_briefs"}
DETAIL_MAX = 300
DEFAULT_ENGINES = ["google", "bing"]


def _safe_domain_of(value: Any) -> str:
    if not isinstance(value, str):
        return ""
    raw = value.strip()
    if not raw:
        return ""
    try:
        return domain_of(raw)
    except (ValueError, TypeError):
        return ""


def _safe_nonneg_int(value: Any, default: int = 0) -> int:
    if value is None or isinstance(value, bool) or value == "":
        return default
    if isinstance(value, float) and not math.isfinite(value):
        return default
    try:
        parsed = int(value)
    except (TypeError, ValueError, OverflowError):
        return default
    return parsed if parsed >= 0 else default


def _opt_str(site: dict[str, Any], key: str, label: str) -> str | None:
    value = site.get(key)
    if value is None:
        return None
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"site {label!r}: '{key}' must be a non-empty string")
    return value.strip()


def _int(site: dict[str, Any], key: str, default: int, minimum: int, label: str) -> int:
    value = site.get(key, default)
    if isinstance(value, bool) or not isinstance(value, int) or value < minimum:
        raise ValueError(f"site {label!r}: '{key}' must be an integer >= {minimum}")
    return value


_HOST_CHARS = re.compile(r"^[A-Za-z0-9][A-Za-z0-9.-]*$")


def _check_host_name(domain: str) -> None:
    """The domain becomes a directory name (briefs) and part of a database file name, so it must
    be a plain host name: no path separators, no leading dot or hyphen, no '..'."""
    if (len(domain) > 253 or not _HOST_CHARS.match(domain) or ".." in domain):
        raise ValueError(f"site {domain!r}: 'domain' must be a plain host name of letters, digits, dots and "
                         "hyphens (no leading dot or hyphen, no '..', at most 253 characters)")


def _validate_site(raw: dict[str, Any], index: int, base_dir: str | None) -> dict[str, Any]:
    domain = raw.get("domain")
    if not isinstance(domain, str) or not domain.strip():
        raise ValueError(f"sites[{index}] has no 'domain'")
    domain = domain.strip()
    if "/" in domain or " " in domain:
        raise ValueError(f"site {domain!r}: 'domain' must be a host name such as example.com, not a URL")
    _check_host_name(domain)
    site = dict(raw)
    site["domain"] = domain
    site["search_console_site"] = _opt_str(raw, "search_console_site", domain)
    site["bing_site"] = _opt_str(raw, "bing_site", domain)
    site["country"] = _opt_str(raw, "country", domain) or "gb"
    site["language"] = _opt_str(raw, "language", domain) or "en"

    engines = raw.get("engines", DEFAULT_ENGINES)
    if not isinstance(engines, list) or not all(isinstance(e, str) for e in engines):
        raise ValueError(f"site {domain!r}: 'engines' must be a list of names")
    unknown_engines = [e for e in engines if e not in ENGINES]
    if unknown_engines:
        raise ValueError(f"site {domain!r}: unknown engine(s) {unknown_engines}; allowed: {ENGINES}")
    site["engines"] = list(engines)

    keywords = raw.get("keywords", [])
    if not isinstance(keywords, list) or not all(isinstance(k, str) for k in keywords):
        raise ValueError(f"site {domain!r}: 'keywords' must be a list of strings")
    site["keywords"] = list(keywords)

    kw_file = _opt_str(raw, "keywords_file", domain)
    if kw_file and base_dir and not os.path.isabs(kw_file):
        kw_file = os.path.join(base_dir, kw_file)   # relative to the config file, not the working directory
    site["keywords_file"] = kw_file

    site["use_search_console_queries"] = _int(raw, "use_search_console_queries", 0, 0, domain)
    site["site_audit_limit"] = _int(raw, "site_audit_limit", 200, 1, domain)
    site["top_n"] = _int(raw, "top_n", 10, 1, domain)
    site["gsc_days"] = _int(raw, "gsc_days", 90, 1, domain)
    site["backlinks_top"] = _int(raw, "backlinks_top", 20, 1, domain)

    steps = raw.get("steps", list(STEP_ORDER))
    if not isinstance(steps, list) or not all(isinstance(s, str) for s in steps):
        raise ValueError(f"site {domain!r}: 'steps' must be a list of step names")
    if not steps:
        raise ValueError(f"site {domain!r}: 'steps' is empty; list at least one step or omit it")
    unknown = [s for s in steps if s not in STEP_ORDER]
    if unknown:
        raise ValueError(f"site {domain!r}: unknown step(s) {unknown}; allowed: {', '.join(STEP_ORDER)}")
    site["steps"] = list(steps)
    return site


def validate_config(data: Any, base_dir: str | None = None) -> dict[str, Any]:
    """Check a parsed config and return a normalised copy with defaults filled in.
    Raises ValueError with the first problem found."""
    if not isinstance(data, dict):
        raise ValueError("config must be a JSON object")
    sites = data.get("sites")
    if not isinstance(sites, list):
        raise ValueError("config must have a 'sites' list")
    briefs_dir = data.get("briefs_dir", "briefs")
    if not isinstance(briefs_dir, str) or not briefs_dir.strip():
        raise ValueError("'briefs_dir' must be a non-empty string")
    db = data.get("db")
    if db is not None and (not isinstance(db, str) or not db.strip()):
        raise ValueError("'db' must be a non-empty string when given")
    out: list[dict[str, Any]] = []
    seen: set[str] = set()
    for i, raw in enumerate(sites):
        if not isinstance(raw, dict):
            raise ValueError(f"sites[{i}] must be an object")
        site = _validate_site(raw, i, base_dir)
        key = _safe_domain_of(site["domain"])
        if not key:
            raise ValueError(f"site {site['domain']!r}: invalid domain")
        if key in seen:
            raise ValueError(f"duplicate domain {site['domain']!r} in 'sites'")
        seen.add(key)
        out.append(site)
    return {**data, "briefs_dir": briefs_dir.strip(), "db": db.strip() if db else None, "sites": out}


def load_config(path: str) -> dict[str, Any]:
    """Read and validate a sites JSON file. Relative keywords_file paths resolve next to the config."""
    with open(path, encoding="utf-8") as fh:
        data = json.load(fh)
    return validate_config(data, base_dir=os.path.dirname(os.path.abspath(path)))


def _keywords(site: dict[str, Any], store: Store) -> list[str]:
    """Configured keywords, keywords file, then the top Search Console queries by impressions
    from the most recent stored window. Duplicates (ignoring case) are dropped."""
    raw_kws = site.get("keywords")
    kws: list[str] = [k for k in raw_kws if isinstance(k, str)] if isinstance(raw_kws, list) else []
    if site.get("keywords_file"):
        with open(site["keywords_file"], encoding="utf-8") as fh:
            for line in fh:
                line = line.strip()
                if line and not line.startswith("#"):
                    kws.append(line)
    top = _safe_nonneg_int(site.get("use_search_console_queries"), 0)
    gsc_site = site.get("search_console_site")
    if top > 0 and gsc_site:
        sdom = store.scope_domain()
        if sdom:
            latest = ("(SELECT {col} FROM owned_metrics WHERE site=? AND site_domain=? AND source='gsc' "
                      "ORDER BY pulled_at DESC, id DESC LIMIT 1)")
            rows = store.query(
                "SELECT query FROM owned_metrics WHERE site=? AND site_domain=? AND source='gsc' "
                "AND query IS NOT NULL AND query<>'' "
                f"AND start_date={latest.format(col='start_date')} AND end_date={latest.format(col='end_date')} "
                "GROUP BY query ORDER BY SUM(impressions) DESC LIMIT ?",
                (gsc_site, sdom, gsc_site, sdom, gsc_site, sdom, top))
        else:
            latest = ("(SELECT {col} FROM owned_metrics WHERE site=? AND source='gsc' "
                      "ORDER BY pulled_at DESC, id DESC LIMIT 1)")
            rows = store.query(
                "SELECT query FROM owned_metrics WHERE site=? AND source='gsc' "
                "AND query IS NOT NULL AND query<>'' "
                f"AND start_date={latest.format(col='start_date')} AND end_date={latest.format(col='end_date')} "
                "GROUP BY query ORDER BY SUM(impressions) DESC LIMIT ?",
                (gsc_site, gsc_site, gsc_site, top))
        kws += [r["query"] for r in rows]
    seen: set[str] = set()
    out: list[str] = []
    for kw in kws:
        kw = kw.strip()
        if kw and kw.lower() not in seen:
            seen.add(kw.lower())
            out.append(kw)
    return out


def _keywords_for(site: dict[str, Any], store: Store, ctx: dict[str, int]) -> list[str]:
    kws = _keywords(site, store)
    ctx["keywords_used"] = len(kws)
    return kws


StepResult = tuple[str, str, dict[str, Any]]


def _step_import_gsc(site: dict[str, Any], store: Store, reg: Registry, briefs_dir: str, ctx: dict[str, int]) -> StepResult:
    gsc_site = site.get("search_console_site")
    if not gsc_site:
        return "skipped", "no search_console_site configured", {}
    end = date.today() - timedelta(days=2)
    start = end - timedelta(days=site["gsc_days"])
    s, e = start.isoformat(), end.isoformat()
    rows = reg.gsc.search_analytics(gsc_site, s, e)
    saved = store.save_owned(gsc_site, "gsc", rows, s, e)
    store.add_keywords([r.keys.get("query", "") for r in rows], site["country"], "gsc",
                       site_domain=store.site_domain or None)
    ai_rows = reg.gsc.search_analytics(gsc_site, s, e, generative_ai=True)
    ai_saved = store.save_owned(gsc_site, "gsc_ai", ai_rows, s, e)
    return "ok", f"{saved} rows, {ai_saved} generative AI rows", \
        {"start_date": s, "end_date": e, "gsc": saved, "gsc_ai": ai_saved}


def _step_import_bing(site: dict[str, Any], store: Store, reg: Registry, briefs_dir: str, ctx: dict[str, int]) -> StepResult:
    bing_site = site.get("bing_site")
    if not bing_site:
        return "skipped", "no bing_site configured", {}
    queries = store.save_owned(bing_site, "bing", reg.bing.query_stats(bing_site))
    pages = store.save_owned(bing_site, "bing_pages", reg.bing.page_stats(bing_site))
    return "ok", f"{queries} query rows, {pages} page rows", {"bing_queries": queries, "bing_pages": pages}


def _step_site_audit(site: dict[str, Any], store: Store, reg: Registry, briefs_dir: str, ctx: dict[str, int]) -> StepResult:
    res = site_audit.audit_site(site["domain"], limit=site["site_audit_limit"], store=store)
    summary = res["summary"]
    result = {"audited": res["audited"], "truncated": res["truncated"], "sitemaps": len(res["sitemaps"]),
              "by_status": summary["by_status"], "issues": {k: v["count"] for k, v in summary["issues"].items() if v["count"]},
              "read_errors": len(res["errors"])}
    if res["audited"] == 0 and res["errors"]:
        return "error", res["errors"][0][:DETAIL_MAX], result
    return "ok", f"{res['audited']} pages audited", result


def _step_research(site: dict[str, Any], store: Store, reg: Registry, briefs_dir: str, ctx: dict[str, int]) -> StepResult:
    kws = _keywords_for(site, store, ctx)
    if not kws:
        return "skipped", "no keywords", {}
    engines = [e for e in site["engines"] if e in ENGINES]
    res = competitors.research(store, reg, kws, site["domain"], engines, country=site["country"],
                               lang=site["language"], top_n=site["top_n"],
                               site_domain=store.site_domain or None)
    # serp_status keys look like "google:ok"; count each status across engines and keywords.
    counts: Counter[str] = Counter()
    for key, n in res["serp_status"].items():
        counts[key.rsplit(":", 1)[-1]] += n
    if not counts:
        return "skipped", "no SERP engines selected", res
    if counts["ok"]:
        if set(counts) == {"ok"}:
            return "ok", f"{res['urls_found']} URLs found for {len(kws)} keywords", res
        return "ok", (f"{res['urls_found']} URLs found for {len(kws)} keywords; "
                      f"SERP status counts: {_status_counts(counts)}"), res
    if set(counts) == {"not_configured"}:
        return "not_configured", ("no SERP provider configured for " + ", ".join(engines) +
                                  "; set SERPER_API_KEY, SERPAPI_KEY or BRAVE_SEARCH_API_KEY"), {}
    return "error", f"no SERP request succeeded; SERP status counts: {_status_counts(counts)}", res


def _status_counts(counts: Counter[str]) -> str:
    return ", ".join(f"{name}={n}" for name, n in sorted(counts.items()))


def _from_status(res: dict[str, Any], ok_detail: str) -> StepResult:
    """Map a competitors.* return value with a "status" key onto a step status."""
    status = res.get("status")
    if status == "ok":
        return "ok", ok_detail, res
    if status in ("not_configured", "skipped"):
        return status, str(res.get("detail") or status), res
    detail = res.get("last_error") or res.get("detail") or f"unexpected status {status!r}"
    return "error", str(detail), res


def _step_volumes(site: dict[str, Any], store: Store, reg: Registry, briefs_dir: str, ctx: dict[str, int]) -> StepResult:
    kws = _keywords_for(site, store, ctx)
    if not kws:
        return "skipped", "no keywords", {}
    res = competitors.fetch_volumes(store, reg, kws, country=site["country"], language=site["language"],
                                    site_domain=store.site_domain or None)
    return _from_status(res, f"volumes for {res.get('returned')} of {res.get('requested')} keywords "
                             f"from {res.get('source')}")


def _step_serp_features(site: dict[str, Any], store: Store, reg: Registry, briefs_dir: str, ctx: dict[str, int]) -> StepResult:
    kws = _keywords_for(site, store, ctx)
    if not kws:
        return "skipped", "no keywords", {}
    res = competitors.fetch_serp_features(store, reg, kws, site["domain"], country=site["country"],
                                          lang=site["language"], site_domain=store.site_domain or None)
    detail = (f"{res.get('checked')} keywords checked, {res.get('with_ai_overview')} with an AI Overview, "
              f"{res.get('own_cited_in_ai_overview')} citing {site['domain']}")
    if res.get("errors") and res.get("status") == "ok":
        detail += f", {res['errors']} failed"
    return _from_status(res, detail)


def _step_backlinks(site: dict[str, Any], store: Store, reg: Registry, briefs_dir: str, ctx: dict[str, int]) -> StepResult:
    # Runs after research: the competing domains come from the SERP leaderboard that research builds.
    res = competitors.fetch_backlinks(store, reg, site["domain"], top=site.get("backlinks_top", 20),
                                      site_domain=store.site_domain or None)
    if res["domains_requested"] and res["saved"] == 0 and res["failed"]:
        return "error", str(res["failed"][0].get("error") or "every backlink request failed")[:DETAIL_MAX], res
    return "ok", f"backlink totals for {res['saved']} of {res['domains_requested']} domains", res


def _step_ai_access(site: dict[str, Any], store: Store, reg: Registry, briefs_dir: str, ctx: dict[str, int]) -> StepResult:
    res = ai_visibility.ai_crawler_access(site["domain"])
    status = res.get("status")
    if status in ("fetch_error", "http_error"):
        detail = res.get("detail") or f"robots.txt returned HTTP {res.get('status_code')}"
        return "error", str(detail)[:DETAIL_MAX], {"robots_status": status}
    return "ok", f"robots.txt status: {status}", {
        "robots_status": status, "blocked_search": res.get("blocked_search", []),
        "blocked_user": res.get("blocked_user", []), "blocked_training": res.get("blocked_training", [])}


def _step_ai_citations(site: dict[str, Any], store: Store, reg: Registry, briefs_dir: str, ctx: dict[str, int]) -> StepResult:
    kws = _keywords_for(site, store, ctx)
    if not kws:
        return "skipped", "no keywords", {}
    res = ai_visibility.citation_check(store, reg, kws, site["domain"])
    if res["status"] == "not_configured":
        return "not_configured", res["detail"], {}
    engines = res["engines"]
    answered = sum(e["queries_answered"] for e in engines.values())
    failed = sum(e["errors"] for e in engines.values())
    result = {"queries": len(kws), "engines": engines}
    if answered == 0:
        return "error", f"all {failed} answer requests failed", result
    return "ok", f"{answered} answers recorded, {failed} failed", result


def _step_export_briefs(site: dict[str, Any], store: Store, reg: Registry, briefs_dir: str, ctx: dict[str, int]) -> StepResult:
    kws = _keywords_for(site, store, ctx)
    if not kws:
        return "skipped", "no keywords", {}
    out_dir = os.path.join(briefs_dir, site["domain"])
    res = export_brief.export_briefs(store, site["domain"], out_dir, site["top_n"],
                                     site_domain=store.site_domain or None)
    result = {"out_dir": out_dir, "briefs": res["briefs"], "complete": res["complete"]}
    if res["briefs"] == 0:
        return "skipped", "no SERP snapshots in the database yet; run research first", result
    return "ok", f"{res['briefs']} briefs written, {res['complete']} with complete data", result


_STEP_FUNCS: dict[str, Callable[..., StepResult]] = {
    "import_gsc": _step_import_gsc,
    "import_bing": _step_import_bing,
    "site_audit": _step_site_audit,
    "research": _step_research,
    "volumes": _step_volumes,
    "serp_features": _step_serp_features,
    "backlinks": _step_backlinks,
    "ai_access": _step_ai_access,
    "ai_citations": _step_ai_citations,
    "export_briefs": _step_export_briefs,
}


def run_site(site_cfg: dict[str, Any], store: Store, reg: Registry, briefs_dir: str = "briefs") -> dict[str, Any]:
    """Run the site's listed steps in STEP_ORDER. A failing step is recorded and never stops the others."""
    site = validate_config({"sites": [site_cfg]})["sites"][0]
    wanted = set(site["steps"])
    ctx: dict[str, int] = {"keywords_used": 0}
    started = utcnow()
    steps: dict[str, dict[str, Any]] = {}
    for name in STEP_ORDER:
        if name not in wanted:
            continue
        try:
            status, detail, result = _STEP_FUNCS[name](site, store, reg, briefs_dir, ctx)
        except NotConfigured as exc:
            status, detail, result = "not_configured", str(exc), {}
        except Exception as exc:   # recorded, never swallowed silently
            status, detail, result = "error", str(exc) or type(exc).__name__, {}
        steps[name] = {"status": status, "detail": str(detail)[:DETAIL_MAX], "result": result}
    return {"domain": site["domain"], "started_at": started, "finished_at": utcnow(),
            "keywords_used": ctx["keywords_used"], "steps": steps}


def db_path_for(db: str | None, domain: str) -> str:
    """One database file per site, so one site's keywords and results never mix with another's.
    "data/silo.db" becomes "data/silo.example.com.db"; a "{domain}" placeholder is also honoured.
    PostgreSQL DSNs (postgresql:// / postgres://) are returned unchanged unless "{domain}" is present."""
    base = resolve_db_target(db)
    if base == ":memory:":
        return base
    if base.lower().startswith(("postgres://", "postgresql://")):
        return base.replace("{domain}", domain) if "{domain}" in base else base
    if "{domain}" in base:
        return base.replace("{domain}", domain)
    root, ext = os.path.splitext(base)
    return f"{root}.{domain}{ext or '.db'}"


def _safe_db_label(path: str) -> str:
    if path.strip().lower().startswith(("postgres://", "postgresql://")):
        return re.sub(r"://([^:@/]+):[^@/]*@", r"://\1:***@", path)
    return path


def run_all(config: dict[str, Any]) -> dict[str, Any]:
    """Run every site in the config, each against its own database file, with one Registry."""
    cfg = validate_config(config)
    started = utcnow()
    reg = Registry()
    sites = []
    for site_cfg in cfg["sites"]:
        store = Store(db_path_for(cfg["db"], site_cfg["domain"]), site_domain=site_cfg["domain"])
        try:
            cloud_vault.sync_cloud_credentials_to_env(store)
            result = run_site(site_cfg, store, reg, cfg["briefs_dir"])
        finally:
            store.close()
        result["db"] = _safe_db_label(store.path)
        sites.append(result)
    summary = {"sites": len(sites), "steps_ok": 0, "steps_error": 0, "steps_not_configured": 0, "steps_skipped": 0}
    for site in sites:
        for step in site["steps"].values():
            summary["steps_" + step["status"]] += 1
    return {"started_at": started, "finished_at": utcnow(), "sites": sites, "summary": summary}


def _norm_domain(value: str) -> str:
    return _safe_domain_of(value)


def ensure_job_runs_table(store: Store) -> None:
    """Ensure the job_runs queue table and its status/site_domain index exist on SQLite or PostgreSQL."""
    if store.is_postgres:
        store._exec(
            "CREATE TABLE IF NOT EXISTS job_runs ("
            "id BIGSERIAL PRIMARY KEY, "
            "site_domain TEXT NOT NULL DEFAULT '', "
            "steps_json TEXT NOT NULL DEFAULT '[]', "
            "status TEXT NOT NULL DEFAULT 'queued', "
            "detail TEXT, "
            "created_at TIMESTAMPTZ NOT NULL DEFAULT now(), "
            "started_at TIMESTAMPTZ, "
            "finished_at TIMESTAMPTZ)"
        )
        store._exec("ALTER TABLE job_runs ADD COLUMN IF NOT EXISTS site_domain TEXT NOT NULL DEFAULT ''")
        store._exec("ALTER TABLE job_runs ADD COLUMN IF NOT EXISTS steps_json TEXT NOT NULL DEFAULT '[]'")
    else:
        store._exec(
            "CREATE TABLE IF NOT EXISTS job_runs ("
            "id INTEGER PRIMARY KEY AUTOINCREMENT, "
            "site_domain TEXT NOT NULL DEFAULT '', "
            "steps_json TEXT NOT NULL DEFAULT '[]', "
            "status TEXT NOT NULL DEFAULT 'queued', "
            "detail TEXT, "
            "created_at TEXT NOT NULL DEFAULT (datetime('now')), "
            "started_at TEXT, "
            "finished_at TEXT)"
        )
        cols = {r["name"] for r in store.query("PRAGMA table_info(job_runs)")}
        if "site_domain" not in cols:
            store._exec("ALTER TABLE job_runs ADD COLUMN site_domain TEXT NOT NULL DEFAULT ''")
        if "steps_json" not in cols:
            store._exec("ALTER TABLE job_runs ADD COLUMN steps_json TEXT NOT NULL DEFAULT '[]'")
    store._exec("CREATE INDEX IF NOT EXISTS ix_job_runs_status ON job_runs(status, site_domain)")
    store.db.commit()


def poll_queue(config: dict[str, Any], only_domain: str | None = None) -> dict[str, Any]:
    """Poll Cloud SQL / SQLite job_runs for queued jobs with 0 external API calls."""
    cfg = validate_config(config)
    sites = cfg["sites"]
    if only_domain:
        target = _norm_domain(only_domain)
        sites = [s for s in sites if _norm_domain(s["domain"]) == target]
        if not sites:
            raise ValueError(f"no site with domain {only_domain!r}")

    queued = 0
    seen_ids: set[tuple[str, Any]] = set()
    errors: list[dict[str, str]] = []
    for site_cfg in sites:
        dom = _norm_domain(site_cfg["domain"])
        db_target = db_path_for(cfg["db"], site_cfg["domain"])
        store: Store | None = None
        try:
            store = Store(db_target, site_domain=dom)
            ensure_job_runs_table(store)
            rows = store.queued_jobs(limit=10)
            for row in rows:
                key = (db_target, row["id"])
                if key not in seen_ids:
                    seen_ids.add(key)
                    queued += 1
        except Exception as exc:
            logging.getLogger(__name__).exception("poll-queue DB error for %s: %s", dom, exc)
            errors.append({
                "domain": dom,
                "detail": (str(exc) or type(exc).__name__)[:DETAIL_MAX],
            })
        finally:
            if store is not None:
                try:
                    store.close()
                except Exception:
                    pass

    if errors:
        return {
            "status": "error",
            "queued_jobs": queued,
            "external_api_calls": 0,
            "sites_checked": len(sites),
            "detail": errors[0]["detail"],
            "errors": errors,
        }
    return {
        "status": "idle" if queued == 0 else "queued",
        "queued_jobs": queued,
        "external_api_calls": 0,
        "sites_checked": len(sites),
    }


def main(argv: list[str] | None = None) -> int:
    _, argv = envfile.startup(argv)     # first: providers read the environment
    p = argparse.ArgumentParser(prog="search-silo-jobs", description="Run the SEO data jobs from a sites config.",
                                epilog="--env-file PATH (repeatable) reads KEY=VALUE lines from PATH instead of "
                                       "$SEARCH_SILO_ENV_FILE or ./.env. Variables already set in the environment win.")
    p.add_argument("--config", required=True, help="path to the sites JSON file")
    p.add_argument("--only-domain", help="run only the site with this domain")
    p.add_argument("--steps", help=f"comma-separated subset of: {', '.join(STEP_ORDER)}")
    p.add_argument("--poll-queue", action="store_true",
                   help="poll Cloud SQL/Store for queued on-demand jobs only (0 external API calls when idle)")
    args = p.parse_args(argv)

    if args.poll_queue:
        try:
            config = load_config(args.config)
            res = poll_queue(config, only_domain=args.only_domain)
        except (OSError, ValueError) as exc:
            print(json.dumps({"status": "error", "queued_jobs": 0, "external_api_calls": 0, "detail": str(exc)}, indent=2, allow_nan=False))
            return 2
        print(json.dumps(res, indent=2, allow_nan=False))
        return 1 if res["status"] == "error" else 0

    steps: list[str] | None = None
    if args.steps is not None:
        steps = [s.strip() for s in args.steps.split(",") if s.strip()]
        bad = [s for s in steps if s not in STEP_ORDER]
        if bad or not steps:
            p.error(f"unknown or empty step list {bad or args.steps!r}; allowed: {', '.join(STEP_ORDER)}")

    try:
        config = load_config(args.config)
        sites = config["sites"]
        if args.only_domain:
            sites = [s for s in sites if _norm_domain(s["domain"]) == _norm_domain(args.only_domain)]
            if not sites:
                raise ValueError(f"no site with domain {args.only_domain!r} in {args.config}")
        if steps is not None:
            sites = [dict(s, steps=list(steps)) for s in sites]
        out = run_all(dict(config, sites=sites))
    except (OSError, ValueError) as exc:
        print(json.dumps({"status": "error", "detail": str(exc)}, indent=2, allow_nan=False))
        return 2
    print(json.dumps(out, indent=2, default=str, allow_nan=False))
    return 1 if out["summary"]["steps_error"] else 0


if __name__ == "__main__":
    sys.exit(main())
