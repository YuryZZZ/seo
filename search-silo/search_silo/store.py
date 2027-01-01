"""Dual-backend store: SQLite (default, stdlib only) or PostgreSQL (Cloud SQL).

Pass a file path (default ``$SEARCH_SILO_DB`` or ``search_silo.db``) for SQLite,
or a ``postgresql://`` / ``postgres://`` DSN for PostgreSQL (requires ``psycopg``
or ``psycopg2``). All queries and return shapes are identical across backends."""
from __future__ import annotations

import json
import math
import os
import re
import sqlite3
import threading
from datetime import datetime, timedelta, timezone
from typing import Any, Iterable

from .models import MetricRow, SerpResponse, utcnow
from .page_audit import domain_of

_PG_SCHEMES = ("postgres://", "postgresql://")
_DEFAULT_GLOBAL_DAILY_CAP = 10000
_DEFAULT_GLOBAL_MONTHLY_CAP = 100000
GLOBAL_BUDGET_SITE = "__global__"
GLOBAL_USD_PROVIDER = "__usd__"
DEFAULT_CALL_COST_USD = 0.01
PROVIDER_COST_USD: dict[str, float] = {
    "brave": 0.005,
    "serper": 0.001,
    "serpapi": 0.01,
    "gemini_vertex": 0.005,
    "gemini": 0.005,
    "fastapi_council": 0.02,
    "perplexity": 0.01,
    "openai": 0.02,
    "google_kg": 0.001,
    "google_pagespeed": 0.001,
    "volume": 0.01,
    "dataforseo_keywords": 0.01,
    "google_ads_keyword_planner": 0.001,
    "open_pagerank": 0.001,
    "dataforseo_backlinks": 0.02,
}


def _env_cap(name: str, default: int) -> int:
    raw = (os.getenv(name) or "").strip()
    if not raw:
        return default
    try:
        return max(0, int(raw))
    except ValueError:
        return default


def _global_daily_call_cap() -> int:
    for name in ("SEARCH_SILO_GLOBAL_DAILY_BUDGET", "SEARCH_SILO_GLOBAL_DAILY_CAP"):
        raw = (os.getenv(name) or "").strip()
        if raw:
            try:
                return max(0, int(raw))
            except ValueError:
                return _DEFAULT_GLOBAL_DAILY_CAP
    return _DEFAULT_GLOBAL_DAILY_CAP


def _safe_nonneg_int(raw: Any, default: int = 0) -> int:
    if isinstance(raw, bool) or raw is None:
        return default
    try:
        if isinstance(raw, int):
            return max(0, raw)
        num = float(raw)
        if not math.isfinite(num):
            return default
        return max(0, int(num))
    except (TypeError, ValueError, OverflowError):
        return default


def _safe_finite_float(raw: Any, default: float = 0.0) -> float:
    if isinstance(raw, bool) or raw is None:
        return default
    try:
        num = float(raw)
    except (TypeError, ValueError, OverflowError):
        return default
    if not math.isfinite(num):
        return default
    return max(0.0, num)


def _safe_domain(value: Any, default: str = "") -> str:
    if not isinstance(value, str) or not value.strip():
        return default
    try:
        return domain_of(value)
    except (ValueError, TypeError):
        return default


def _safe_json_dict(raw: Any) -> dict[str, Any] | None:
    if isinstance(raw, dict):
        return dict(raw)
    if not isinstance(raw, str) or not raw.strip():
        return None
    try:
        parsed = json.loads(raw)
    except (TypeError, ValueError):
        return None
    return parsed if isinstance(parsed, dict) else None


def _global_daily_budget_usd() -> float | None:
    raw = (
        os.getenv("SEARCH_SILO_GLOBAL_DAILY_BUDGET_USD")
        or os.getenv("GLOBAL_DAILY_BUDGET_USD")
        or ""
    ).strip()
    if not raw:
        return None
    try:
        val = float(raw)
    except (TypeError, ValueError, OverflowError):
        return 0.0
    if not math.isfinite(val):
        return 0.0
    return max(0.0, val)


def _call_cost_micro_usd(provider: str, calls: int, cost_usd: float | None = None) -> int:
    if cost_usd is not None:
        safe_cost = _safe_finite_float(cost_usd, 0.0)
        return max(0, int(round(safe_cost * 1_000_000)))
    unit = PROVIDER_COST_USD.get((provider or "").strip().lower(), DEFAULT_CALL_COST_USD)
    return max(0, int(round(unit * 1_000_000))) * _safe_nonneg_int(calls, 0)


def is_postgres_dsn(path: str | None) -> bool:
    return bool(path and path.strip().lower().startswith(_PG_SCHEMES))


def resolve_db_target(path: str | None = None) -> str:
    """Resolve an explicit path/DSN, else $SEARCH_SILO_DB, else $DATABASE_URL, else search_silo.db."""
    return (
        (path or "").strip()
        or (os.getenv("SEARCH_SILO_DB") or "").strip()
        or (os.getenv("DATABASE_URL") or "").strip()
        or "search_silo.db"
    )


def _qmark_to_pyformat(sql: str) -> str:
    """Replace SQLite ``?`` placeholders with ``%s``, skipping single-quoted literals."""
    out: list[str] = []
    in_quote = False
    i = 0
    while i < len(sql):
        ch = sql[i]
        if ch == "'":
            out.append(ch)
            if in_quote and i + 1 < len(sql) and sql[i + 1] == "'":
                out.append("'")
                i += 2
                continue
            in_quote = not in_quote
        elif ch == "?" and not in_quote:
            out.append("%s")
        else:
            out.append(ch)
        i += 1
    return "".join(out)


def _connect_postgres(dsn: str):
    try:
        import psycopg  # type: ignore
        from psycopg.rows import dict_row  # type: ignore
        return psycopg.connect(dsn, row_factory=dict_row), "psycopg"
    except ImportError:
        pass
    try:
        import psycopg2  # type: ignore
        import psycopg2.extras  # type: ignore
        return psycopg2.connect(dsn, cursor_factory=psycopg2.extras.RealDictCursor), "psycopg2"
    except ImportError as exc:
        raise RuntimeError(
            "PostgreSQL DSN configured, but neither 'psycopg' nor 'psycopg2' is installed. "
            "Install psycopg[binary] or psycopg2-binary."
        ) from exc

SCHEMA = """
CREATE TABLE IF NOT EXISTS keywords (
  keyword TEXT NOT NULL, country TEXT NOT NULL DEFAULT 'gb', source TEXT NOT NULL,
  added_at TEXT NOT NULL, site_domain TEXT NOT NULL DEFAULT '',
  PRIMARY KEY (keyword, country, site_domain));
CREATE TABLE IF NOT EXISTS serp_snapshots (
  id INTEGER PRIMARY KEY AUTOINCREMENT, keyword TEXT NOT NULL, country TEXT NOT NULL,
  engine TEXT NOT NULL, provider TEXT NOT NULL, status TEXT NOT NULL, detail TEXT,
  extras_json TEXT, fetched_at TEXT NOT NULL, site_domain TEXT NOT NULL DEFAULT '');
CREATE TABLE IF NOT EXISTS serp_results (
  snapshot_id INTEGER NOT NULL REFERENCES serp_snapshots(id), position INTEGER NOT NULL,
  url TEXT NOT NULL, domain TEXT NOT NULL, title TEXT, snippet TEXT,
  PRIMARY KEY (snapshot_id, position));
CREATE INDEX IF NOT EXISTS ix_serp_results_domain ON serp_results(domain);
CREATE TABLE IF NOT EXISTS page_audits (
  id INTEGER PRIMARY KEY AUTOINCREMENT, url TEXT NOT NULL, domain TEXT NOT NULL,
  status TEXT NOT NULL, status_code INTEGER, word_count INTEGER, title_length INTEGER,
  meta_description_length INTEGER, h2_count INTEGER, h3_count INTEGER, images INTEGER,
  images_missing_alt INTEGER, internal_links INTEGER, external_links INTEGER,
  tables INTEGER, lists INTEGER, videos INTEGER, has_author INTEGER, has_open_graph INTEGER,
  schema_types_json TEXT, date_published TEXT, date_modified TEXT, data_json TEXT NOT NULL,
  fetched_at TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS ix_page_audits_url ON page_audits(url);
CREATE TABLE IF NOT EXISTS page_speed (
  id INTEGER PRIMARY KEY AUTOINCREMENT, url TEXT NOT NULL, strategy TEXT NOT NULL,
  lab_performance_score INTEGER, field_data_available INTEGER, field_p75_json TEXT,
  fetched_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS domain_metrics (
  domain TEXT NOT NULL, source TEXT NOT NULL, metric TEXT NOT NULL, value REAL,
  fetched_at TEXT NOT NULL, PRIMARY KEY (domain, source, metric, fetched_at));
CREATE TABLE IF NOT EXISTS owned_metrics (
  id INTEGER PRIMARY KEY AUTOINCREMENT, site TEXT NOT NULL, source TEXT NOT NULL,
  start_date TEXT, end_date TEXT, query TEXT, page TEXT, date TEXT,
  clicks REAL, impressions REAL, ctr REAL, position REAL, pulled_at TEXT NOT NULL,
  site_domain TEXT NOT NULL DEFAULT '');
CREATE INDEX IF NOT EXISTS ix_owned_metrics ON owned_metrics(site, source, query);
CREATE TABLE IF NOT EXISTS keyword_volumes (
  keyword TEXT NOT NULL, country TEXT NOT NULL, source TEXT NOT NULL, avg_monthly_searches INTEGER,
  competition TEXT, cpc REAL, monthly_json TEXT, fetched_at TEXT NOT NULL,
  site_domain TEXT NOT NULL DEFAULT '',
  PRIMARY KEY (keyword, country, source, site_domain));
CREATE TABLE IF NOT EXISTS serp_features (
  id INTEGER PRIMARY KEY AUTOINCREMENT, keyword TEXT NOT NULL, country TEXT NOT NULL,
  ai_overview_present INTEGER, own_cited_in_ai_overview INTEGER, featured_snippet_domain TEXT,
  organic_own_position INTEGER, data_json TEXT NOT NULL, fetched_at TEXT NOT NULL,
  site_domain TEXT NOT NULL DEFAULT '');
CREATE TABLE IF NOT EXISTS ai_answers (
  id INTEGER PRIMARY KEY AUTOINCREMENT, query TEXT NOT NULL, engine TEXT NOT NULL,
  provider TEXT NOT NULL, status TEXT NOT NULL, answer TEXT, fetched_at TEXT NOT NULL,
  site_domain TEXT NOT NULL DEFAULT '');
CREATE TABLE IF NOT EXISTS ai_citations (
  answer_id INTEGER NOT NULL REFERENCES ai_answers(id), position INTEGER NOT NULL,
  url TEXT NOT NULL, domain TEXT NOT NULL, is_own INTEGER NOT NULL,
  PRIMARY KEY (answer_id, position));
CREATE INDEX IF NOT EXISTS ix_ai_citations_domain ON ai_citations(domain);
CREATE TABLE IF NOT EXISTS job_runs (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  site_domain TEXT NOT NULL DEFAULT '',
  steps_json TEXT NOT NULL DEFAULT '[]',
  status TEXT NOT NULL DEFAULT 'queued',
  detail TEXT,
  created_at TEXT NOT NULL,
  started_at TEXT,
  finished_at TEXT);
CREATE INDEX IF NOT EXISTS ix_job_runs_status ON job_runs(status, site_domain);
CREATE TABLE IF NOT EXISTS site_silo_maps (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  site_domain TEXT NOT NULL,
  brand_name TEXT,
  country TEXT NOT NULL DEFAULT 'gb',
  schema_version TEXT NOT NULL,
  services_json TEXT NOT NULL,
  silo_map_json TEXT NOT NULL,
  created_at TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS ix_site_silo_maps_domain ON site_silo_maps(site_domain, created_at);
CREATE TABLE IF NOT EXISTS site_content_briefs (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  site_domain TEXT NOT NULL,
  keyword TEXT NOT NULL,
  country TEXT NOT NULL DEFAULT 'gb',
  slug TEXT NOT NULL,
  brief_json TEXT NOT NULL,
  geo_2027_json TEXT NOT NULL,
  updated_at TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS ix_site_content_briefs_lookup ON site_content_briefs(site_domain, keyword, country);
CREATE TABLE IF NOT EXISTS cloud_credentials (
  section TEXT NOT NULL,
  name TEXT NOT NULL,
  cipher_text TEXT NOT NULL,
  updated_at TEXT NOT NULL,
  PRIMARY KEY (section, name));
CREATE TABLE IF NOT EXISTS site_api_budgets (
  site_domain TEXT NOT NULL,
  provider TEXT NOT NULL,
  day_utc TEXT NOT NULL,
  calls_used INTEGER NOT NULL DEFAULT 0,
  daily_cap INTEGER NOT NULL DEFAULT 500,
  updated_at TEXT NOT NULL,
  PRIMARY KEY (site_domain, provider, day_utc));
CREATE TABLE IF NOT EXISTS site_generated_pages (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  site_domain TEXT NOT NULL,
  slug TEXT NOT NULL,
  keyword TEXT NOT NULL,
  title TEXT NOT NULL,
  markdown_body TEXT NOT NULL,
  jsonld_json TEXT NOT NULL,
  flow_id TEXT,
  langfuse_trace_id TEXT,
  created_at TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS ix_site_generated_pages_domain ON site_generated_pages(site_domain, slug);
"""

AUDIT_COLS = ["word_count", "title_length", "meta_description_length", "h2_count", "h3_count",
              "images", "images_missing_alt", "internal_links", "external_links", "tables",
              "lists", "videos"]

_SITE_INDEXES = (
    "CREATE INDEX IF NOT EXISTS ix_keywords_site ON keywords(site_domain, country)",
    "CREATE INDEX IF NOT EXISTS ix_serp_snapshots_site ON serp_snapshots(site_domain, keyword, country, engine)",
    "CREATE INDEX IF NOT EXISTS ix_serp_features_site ON serp_features(site_domain, keyword, country)",
    "CREATE INDEX IF NOT EXISTS ix_ai_answers_site ON ai_answers(site_domain, query, engine)",
    "CREATE INDEX IF NOT EXISTS ix_owned_metrics_site ON owned_metrics(site_domain, site, source)",
    "CREATE INDEX IF NOT EXISTS ix_keyword_volumes_site ON keyword_volumes(site_domain, country, keyword)",
)


SCHEMA_POSTGRES = re.sub(
    r"\bINTEGER PRIMARY KEY AUTOINCREMENT\b", "BIGSERIAL PRIMARY KEY", SCHEMA
).replace(" REAL,", " DOUBLE PRECISION,")


class Store:
    def __init__(self, path: str | None = None, site_domain: str = ""):
        self.path = resolve_db_target(path)
        self.site_domain = domain_of(site_domain) if site_domain else ""
        self.is_postgres = is_postgres_dsn(self.path)
        self._pg_driver = ""
        self._lock = threading.RLock()
        if self.is_postgres:
            self.db, self._pg_driver = _connect_postgres(self.path)
            self._init_postgres_schema()
        else:
            if self.path != ":memory:":
                folder = os.path.dirname(os.path.abspath(self.path))
                os.makedirs(folder, exist_ok=True)
            self.db = sqlite3.connect(self.path, timeout=30.0, check_same_thread=False)
            self.db.row_factory = sqlite3.Row
            self.db.execute("PRAGMA busy_timeout=30000")
            self.db.executescript("BEGIN;\n" + SCHEMA + "\nCOMMIT;")
            self._init_sqlite_migrations()

    def scope_domain(self, site_domain: str | None = None) -> str:
        """Normalized tenant domain when explicitly given or configured on the Store; '' when unscoped."""
        return domain_of(site_domain) if site_domain else self.site_domain

    def _init_postgres_schema(self) -> None:
        with self.db.cursor() as cur:
            for stmt in SCHEMA_POSTGRES.split(";"):
                s = stmt.strip()
                if s:
                    cur.execute(s)
            for tbl in ("keywords", "serp_snapshots", "serp_features", "ai_answers", "owned_metrics", "keyword_volumes"):
                cur.execute(f"ALTER TABLE {tbl} ADD COLUMN IF NOT EXISTS site_domain TEXT NOT NULL DEFAULT ''")
            cur.execute("ALTER TABLE job_runs ADD COLUMN IF NOT EXISTS steps_json TEXT NOT NULL DEFAULT '[]'")
            cur.execute("ALTER TABLE job_runs ADD COLUMN IF NOT EXISTS started_at TEXT")
            cur.execute("ALTER TABLE job_runs ADD COLUMN IF NOT EXISTS finished_at TEXT")
            for tbl, pk_cols in (
                ("keywords", "keyword, country, site_domain"),
                ("keyword_volumes", "keyword, country, source, site_domain"),
            ):
                cur.execute(
                    "SELECT a.attname FROM pg_index i "
                    "JOIN pg_attribute a ON a.attrelid = i.indrelid AND a.attnum = ANY(i.indkey) "
                    f"WHERE i.indrelid = '{tbl}'::regclass AND i.indisprimary"
                )
                pk = {r["attname"] if isinstance(r, dict) else r[0] for r in cur.fetchall()}
                if pk and "site_domain" not in pk:
                    cur.execute(
                        "SELECT conname FROM pg_constraint "
                        f"WHERE conrelid = '{tbl}'::regclass AND contype = 'p'"
                    )
                    con_row = cur.fetchone()
                    con_name = (
                        (con_row["conname"] if isinstance(con_row, dict) else con_row[0])
                        if con_row
                        else f"{tbl}_pkey"
                    )
                    cur.execute(f"ALTER TABLE {tbl} DROP CONSTRAINT IF EXISTS {con_name}")
                    cur.execute(f"ALTER TABLE {tbl} ADD PRIMARY KEY ({pk_cols})")
            for idx_sql in _SITE_INDEXES:
                cur.execute(idx_sql)
        self.db.commit()

    def _init_sqlite_migrations(self) -> None:
        kw_info = self.db.execute("PRAGMA table_info(keywords)").fetchall()
        kw_cols = {r["name"] for r in kw_info}
        kw_pk = {r["name"] for r in kw_info if r["pk"] > 0}
        if "site_domain" not in kw_cols or "site_domain" not in kw_pk:
            src_sdom = "COALESCE(site_domain, '')" if "site_domain" in kw_cols else "''"
            self.db.executescript(
                "BEGIN;"
                "CREATE TABLE keywords_new ("
                "  keyword TEXT NOT NULL, country TEXT NOT NULL DEFAULT 'gb', source TEXT NOT NULL,"
                "  added_at TEXT NOT NULL, site_domain TEXT NOT NULL DEFAULT '',"
                "  PRIMARY KEY (keyword, country, site_domain));"
                "INSERT OR IGNORE INTO keywords_new (keyword, country, source, added_at, site_domain)"
                f"  SELECT keyword, country, source, added_at, {src_sdom} FROM keywords;"
                "DROP TABLE keywords;"
                "ALTER TABLE keywords_new RENAME TO keywords;"
                "COMMIT;"
            )
        kv_info = self.db.execute("PRAGMA table_info(keyword_volumes)").fetchall()
        kv_cols = {r["name"] for r in kv_info}
        kv_pk = {r["name"] for r in kv_info if r["pk"] > 0}
        if "site_domain" not in kv_cols or "site_domain" not in kv_pk:
            src_sdom = "COALESCE(site_domain, '')" if "site_domain" in kv_cols else "''"
            self.db.executescript(
                "BEGIN;"
                "CREATE TABLE keyword_volumes_new ("
                "  keyword TEXT NOT NULL, country TEXT NOT NULL, source TEXT NOT NULL, avg_monthly_searches INTEGER,"
                "  competition TEXT, cpc REAL, monthly_json TEXT, fetched_at TEXT NOT NULL,"
                "  site_domain TEXT NOT NULL DEFAULT '',"
                "  PRIMARY KEY (keyword, country, source, site_domain));"
                "INSERT OR IGNORE INTO keyword_volumes_new (keyword, country, source, avg_monthly_searches, competition, cpc, monthly_json, fetched_at, site_domain)"
                f"  SELECT keyword, country, source, avg_monthly_searches, competition, cpc, monthly_json, fetched_at, {src_sdom} FROM keyword_volumes;"
                "DROP TABLE keyword_volumes;"
                "ALTER TABLE keyword_volumes_new RENAME TO keyword_volumes;"
                "COMMIT;"
            )
        changed = False
        for tbl in ("serp_snapshots", "serp_features", "ai_answers", "owned_metrics"):
            cols = {r["name"] for r in self.db.execute(f"PRAGMA table_info({tbl})").fetchall()}
            if "site_domain" not in cols:
                self.db.execute(f"ALTER TABLE {tbl} ADD COLUMN site_domain TEXT NOT NULL DEFAULT ''")
                changed = True
        existing_idx = {
            r[0] for r in self.db.execute("SELECT name FROM sqlite_master WHERE type='index'").fetchall()
        }
        for idx_sql in _SITE_INDEXES:
            idx_name = idx_sql.split("EXISTS ", 1)[1].split(" ON ", 1)[0].strip()
            if idx_name not in existing_idx:
                self.db.execute(idx_sql)
                changed = True
        if changed:
            self.db.commit()

    def _exec(self, sql: str, params: tuple | list = ()):
        with self._lock:
            if self.is_postgres:
                cur = self.db.cursor()
                cur.execute(_qmark_to_pyformat(sql), tuple(params))
                return cur
            return self.db.execute(sql, params)

    def _execmany(self, sql: str, rows: list[tuple]) -> None:
        if not rows:
            return
        with self._lock:
            if self.is_postgres:
                with self.db.cursor() as cur:
                    cur.executemany(_qmark_to_pyformat(sql), rows)
            else:
                self.db.executemany(sql, rows)

    def close(self) -> None:
        with self._lock:
            self.db.close()

    def add_keywords(self, keywords: Iterable[str], country: str, source: str,
                     site_domain: str | None = None) -> None:
        sdom = self.scope_domain(site_domain)
        rows = [(k.strip().lower(), country, source, utcnow(), sdom) for k in keywords if k.strip()]
        sql = ("INSERT INTO keywords (keyword,country,source,added_at,site_domain) VALUES (?,?,?,?,?) "
               "ON CONFLICT (keyword, country, site_domain) DO NOTHING"
               if self.is_postgres else
               "INSERT OR IGNORE INTO keywords (keyword,country,source,added_at,site_domain) VALUES (?,?,?,?,?)")
        self._execmany(sql, rows)
        self.db.commit()

    def save_serp(self, resp: SerpResponse, country: str, site_domain: str | None = None) -> int:
        sdom = domain_of(site_domain) if site_domain else self.site_domain
        base_sql = ("INSERT INTO serp_snapshots (keyword,country,engine,provider,status,detail,extras_json,fetched_at,site_domain)"
                    " VALUES (?,?,?,?,?,?,?,?,?)")
        params = (resp.query.lower(), country, resp.engine, resp.provider, resp.status, resp.detail,
                  json.dumps(resp.extras, allow_nan=False), resp.fetched_at, sdom)
        if self.is_postgres:
            cur = self._exec(base_sql + " RETURNING id", params)
            sid = int(cur.fetchone()["id"])
            cur.close()
        else:
            cur = self._exec(base_sql, params)
            sid = int(cur.lastrowid)
        seen: set[int] = set()
        for it in resp.items:
            if it.position in seen or not it.url:
                continue
            seen.add(it.position)
            self._exec("INSERT INTO serp_results VALUES (?,?,?,?,?,?)",
                       (sid, it.position, it.url, _safe_domain(it.url), it.title, it.snippet))
        self.db.commit()
        return sid

    def save_audit(self, a: dict[str, Any]) -> None:
        cols = ["url", "domain", "status", "status_code", *AUDIT_COLS, "has_author", "has_open_graph",
                "schema_types_json", "date_published", "date_modified", "data_json", "fetched_at"]
        vals = [a.get("url"), a.get("domain"), a.get("status"), a.get("status_code"),
                *[a.get(c) for c in AUDIT_COLS],
                None if "has_author" not in a else int(bool(a["has_author"])),
                None if "has_open_graph" not in a else int(bool(a["has_open_graph"])),
                json.dumps(a.get("schema_types", []), allow_nan=False), a.get("date_published"), a.get("date_modified"),
                json.dumps(a, allow_nan=False), utcnow()]
        self._exec(f"INSERT INTO page_audits ({','.join(cols)}) VALUES ({','.join('?' * len(cols))})", vals)
        self.db.commit()

    def save_page_speed(self, r: dict[str, Any]) -> None:
        self._exec("INSERT INTO page_speed (url,strategy,lab_performance_score,field_data_available,"
                   "field_p75_json,fetched_at) VALUES (?,?,?,?,?,?)",
                   (r["url"], r["strategy"], r.get("lab_performance_score"),
                    int(bool(r.get("field_data_available"))), json.dumps(r.get("field_p75", {}), allow_nan=False), utcnow()))
        self.db.commit()

    def save_domain_metric(self, domain: str, source: str, metric: str, value: float | None) -> None:
        sql = ("INSERT INTO domain_metrics VALUES (?,?,?,?,?) "
               "ON CONFLICT (domain, source, metric, fetched_at) DO UPDATE SET value = EXCLUDED.value"
               if self.is_postgres else "INSERT OR REPLACE INTO domain_metrics VALUES (?,?,?,?,?)")
        self._exec(sql, (domain, source, metric, value, utcnow()))
        self.db.commit()

    def save_owned(self, site: str, source: str, rows: list[MetricRow], start: str = "", end: str = "",
                   site_domain: str | None = None) -> int:
        sdom = self.scope_domain(site_domain)
        now = utcnow()
        # Re-pulling the same window replaces it, so totals are never double counted.
        with self._lock:
            self._exec("DELETE FROM owned_metrics WHERE site=? AND source=? AND start_date=? AND end_date=? AND site_domain=?",
                       (site, source, start, end, sdom))
            self._execmany(
                "INSERT INTO owned_metrics (site,source,start_date,end_date,query,page,date,clicks,impressions,"
                "ctr,position,pulled_at,site_domain) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
                [(site, source, start, end, r.keys.get("query"), r.keys.get("page"), r.keys.get("date"),
                  r.clicks, r.impressions, r.ctr, r.position, now, sdom) for r in rows])
            self.db.commit()
        return len(rows)

    def get_owned_metrics(self, source: str | None = None, site_domain: str | None = None) -> list[dict[str, Any]]:
        sdom = self.scope_domain(site_domain)
        clauses: list[str] = []
        params: list[Any] = []
        if sdom:
            clauses.append("site_domain=?")
            params.append(sdom)
        if source:
            clauses.append("source=?")
            params.append(source)
        where = ("WHERE " + " AND ".join(clauses)) if clauses else ""
        return self.query(f"SELECT * FROM owned_metrics {where} ORDER BY id", tuple(params))

    def save_volumes(self, rows: list[dict[str, Any]], country: str, site_domain: str | None = None) -> int:
        sdom = self.scope_domain(site_domain)
        now = utcnow()
        sql = ("INSERT INTO keyword_volumes (keyword,country,source,avg_monthly_searches,competition,cpc,monthly_json,fetched_at,site_domain) "
               "VALUES (?,?,?,?,?,?,?,?,?) "
               "ON CONFLICT (keyword, country, source, site_domain) DO UPDATE SET "
               "avg_monthly_searches = EXCLUDED.avg_monthly_searches, competition = EXCLUDED.competition, "
               "cpc = EXCLUDED.cpc, monthly_json = EXCLUDED.monthly_json, fetched_at = EXCLUDED.fetched_at"
               if self.is_postgres else
               "INSERT OR REPLACE INTO keyword_volumes (keyword,country,source,avg_monthly_searches,competition,cpc,monthly_json,fetched_at,site_domain) "
               "VALUES (?,?,?,?,?,?,?,?,?)")
        self._execmany(
            sql,
            [(r["keyword"].strip().lower(), country, r.get("source", ""), r.get("avg_monthly_searches"),
              None if r.get("competition") is None else str(r["competition"]), r.get("cpc"),
              json.dumps(r.get("monthly", []), allow_nan=False), now, sdom) for r in rows])
        self.db.commit()
        return len(rows)

    def get_volumes(self, country: str | None = None, site_domain: str | None = None) -> list[dict[str, Any]]:
        sdom = self.scope_domain(site_domain)
        clauses: list[str] = []
        params: list[Any] = []
        if sdom:
            clauses.append("site_domain=?")
            params.append(sdom)
        if country:
            clauses.append("country=?")
            params.append(country)
        where = ("WHERE " + " AND ".join(clauses)) if clauses else ""
        return self.query(
            f"SELECT keyword, country, source, avg_monthly_searches, competition, cpc, monthly_json, fetched_at "
            f"FROM keyword_volumes {where} ORDER BY fetched_at DESC",
            tuple(params),
        )

    def all_keywords(self, country: str | None = None, site_domain: str | None = None) -> list[str]:
        sdom = self.scope_domain(site_domain)
        if sdom:
            if country:
                return [r["keyword"] for r in self.query(
                    "SELECT keyword FROM keywords WHERE site_domain=? AND country=? ORDER BY keyword", (sdom, country))]
            return [r["keyword"] for r in self.query(
                "SELECT DISTINCT keyword FROM keywords WHERE site_domain=? ORDER BY keyword", (sdom,))]
        if country:
            return [r["keyword"] for r in self.query("SELECT keyword FROM keywords WHERE country=? ORDER BY keyword", (country,))]
        return [r["keyword"] for r in self.query("SELECT DISTINCT keyword FROM keywords ORDER BY keyword")]

    def save_serp_features(self, f: dict[str, Any], country: str, site_domain: str | None = None) -> None:
        sdom = domain_of(site_domain) if site_domain else self.site_domain
        ai = f.get("ai_overview", {})
        own = ai.get("own_cited")
        self._exec(
            "INSERT INTO serp_features (keyword,country,ai_overview_present,own_cited_in_ai_overview,"
            "featured_snippet_domain,organic_own_position,data_json,fetched_at,site_domain) VALUES (?,?,?,?,?,?,?,?,?)",
            (f["query"].strip().lower(), country, int(bool(ai.get("present"))), None if own is None else int(own),
             (f.get("featured_snippet") or {}).get("domain"), f.get("organic_own_position"),
             json.dumps(f, default=str, allow_nan=False), utcnow(), sdom))
        self.db.commit()

    def latest_serp_features(self, country: str | None = None, site_domain: str | None = None) -> list[dict[str, Any]]:
        sdom = self.scope_domain(site_domain)
        clauses: list[str] = []
        params: list[Any] = []
        if sdom:
            clauses.append("site_domain=?")
            params.append(sdom)
        if country:
            clauses.append("country=?")
            params.append(country)
        where = ("WHERE " + " AND ".join(clauses)) if clauses else ""
        group = "keyword" if country else "keyword, country"
        return self.query(
            f"SELECT keyword, country, ai_overview_present, own_cited_in_ai_overview, "
            f"featured_snippet_domain, organic_own_position, data_json, fetched_at "
            f"FROM serp_features WHERE id IN (SELECT MAX(id) FROM serp_features {where} GROUP BY {group}) "
            f"ORDER BY keyword",
            tuple(params),
        )

    def save_ai_answer(self, query: str, engine: str, provider: str, status: str, answer: str,
                       citations: list[str], own_domain: str, domains: list[str] | None = None,
                       site_domain: str | None = None) -> int:
        sdom = domain_of(site_domain) if site_domain else (self.site_domain or (domain_of(own_domain) if own_domain else ""))
        own_dom = domain_of(own_domain) if own_domain else sdom
        base_sql = "INSERT INTO ai_answers (query,engine,provider,status,answer,fetched_at,site_domain) VALUES (?,?,?,?,?,?,?)"
        params = (query.lower(), engine, provider, status, answer, utcnow(), sdom)
        with self._lock:
            if self.is_postgres:
                cur = self._exec(base_sql + " RETURNING id", params)
                aid = int(cur.fetchone()["id"])
                cur.close()
            else:
                cur = self._exec(base_sql, params)
                aid = int(cur.lastrowid)
            for i, url in enumerate(citations, 1):
                d = domains[i - 1] if domains and len(domains) >= i and domains[i - 1] else _safe_domain(url)
                self._exec("INSERT INTO ai_citations VALUES (?,?,?,?,?)", (aid, i, url, d, int(d == own_dom)))
            self.db.commit()
        return aid

    def query(self, sql: str, params: tuple = ()) -> list[dict[str, Any]]:
        with self._lock:
            if self.is_postgres:
                with self.db.cursor() as cur:
                    cur.execute(_qmark_to_pyformat(sql), tuple(params))
                    return [dict(r) for r in cur.fetchall()]
            return [dict(r) for r in self.db.execute(sql, params).fetchall()]

    def latest_snapshot_ids(self, site_domain: str | None = None, country: str | None = None) -> list[int]:
        sdom = self.scope_domain(site_domain)
        clauses = ["status='ok'"]
        params: list[Any] = []
        if sdom:
            clauses.append("site_domain=?")
            params.append(sdom)
        if country is not None:
            clauses.append("country=?")
            params.append(country)
        where = " AND ".join(clauses)
        rows = self.query(
            f"SELECT MAX(id) AS id FROM serp_snapshots WHERE {where} GROUP BY keyword, country, engine",
            tuple(params),
        )
        return [r["id"] for r in rows]

    def enqueue_job(self, site_domain: str = "", steps: list[str] | None = None) -> int:
        sdom = self.scope_domain(site_domain)
        base_sql = "INSERT INTO job_runs (site_domain, steps_json, status, created_at) VALUES (?,?,?,?)"
        params = (sdom, json.dumps(list(steps or []), allow_nan=False), "queued", utcnow())
        if self.is_postgres:
            cur = self._exec(base_sql + " RETURNING id", params)
            jid = int(cur.fetchone()["id"])
            cur.close()
        else:
            cur = self._exec(base_sql, params)
            jid = int(cur.lastrowid)
        self.db.commit()
        return jid

    def queued_jobs(self, site_domain: str | None = None, limit: int = 10) -> list[dict[str, Any]]:
        sdom = self.scope_domain(site_domain)
        if sdom:
            return self.query(
                "SELECT id, site_domain, steps_json, status, created_at FROM job_runs "
                "WHERE status='queued' AND site_domain=? ORDER BY id ASC LIMIT ?",
                (sdom, int(limit)),
            )
        return self.query(
            "SELECT id, site_domain, steps_json, status, created_at FROM job_runs "
            "WHERE status='queued' ORDER BY id ASC LIMIT ?",
            (int(limit),),
        )

    def record_run(
        self,
        step: str,
        detail: dict[str, Any] | str | None = None,
        *,
        status: str = "ok",
        site_domain: str | None = None,
        started_at: str | None = None,
    ) -> int:
        """Record any search, audit, or pipeline run in job_runs (SQLite & Cloud SQL Postgres)."""
        sdom = self.scope_domain(site_domain)
        now = utcnow()
        started = started_at or now
        if isinstance(detail, dict):
            detail_str = json.dumps(detail, default=str, allow_nan=False)[:8000]
        elif detail is None:
            detail_str = ""
        else:
            detail_str = str(detail)[:8000]
        base_sql = (
            "INSERT INTO job_runs (site_domain, steps_json, status, detail, created_at, started_at, finished_at) "
            "VALUES (?,?,?,?,?,?,?)"
        )
        params = (
            sdom,
            json.dumps([str(step or "run")], allow_nan=False),
            str(status or "ok")[:40],
            detail_str,
            now,
            started,
            now,
        )
        if self.is_postgres:
            cur = self._exec(base_sql + " RETURNING id", params)
            rid = int(cur.fetchone()["id"])
            cur.close()
        else:
            cur = self._exec(base_sql, params)
            rid = int(cur.lastrowid)
        self.db.commit()
        return rid

    def list_runs(self, site_domain: str | None = None, limit: int = 50) -> list[dict[str, Any]]:
        """Return recent recorded searches and runs from job_runs, newest first."""
        sdom = self.scope_domain(site_domain)
        lim = max(1, min(int(limit), 500))
        if sdom:
            rows = self.query(
                "SELECT id, site_domain, steps_json, status, detail, created_at, started_at, finished_at "
                "FROM job_runs WHERE site_domain=? ORDER BY id DESC LIMIT ?",
                (sdom, lim),
            )
        else:
            rows = self.query(
                "SELECT id, site_domain, steps_json, status, detail, created_at, started_at, finished_at "
                "FROM job_runs ORDER BY id DESC LIMIT ?",
                (lim,),
            )
        out: list[dict[str, Any]] = []
        for r in rows:
            steps_raw = r.get("steps_json")
            try:
                steps = json.loads(steps_raw) if isinstance(steps_raw, str) else (steps_raw or [])
            except (TypeError, ValueError):
                steps = []
            det_raw = r.get("detail")
            det_parsed: Any = det_raw
            if isinstance(det_raw, str) and det_raw.startswith("{"):
                try:
                    det_parsed = json.loads(det_raw)
                except ValueError:
                    det_parsed = det_raw
            out.append({
                "id": r.get("id"),
                "site_domain": r.get("site_domain"),
                "steps": steps,
                "status": r.get("status"),
                "detail": det_parsed,
                "created_at": r.get("created_at"),
                "started_at": r.get("started_at"),
                "finished_at": r.get("finished_at"),
            })
        return out

    def audited_recently(self, url: str, days: int = 7) -> bool:
        """True when `url` has an audit newer than `days` days. fetched_at is written by utcnow()
        as ISO-8601 with a 'T' and an offset; the cutoff is built in Python in that same format,
        so the text comparison orders correctly (SQLite's datetime() uses a space and would not)."""
        cutoff = (datetime.now(timezone.utc) - timedelta(days=days)).isoformat(timespec="seconds")
        return bool(self.query("SELECT 1 FROM page_audits WHERE url=? AND fetched_at >= ? LIMIT 1",
                               (url, cutoff)))

    def save_silo_map(self, site_domain: str, brand_name: str, country: str,
                      silo_map: dict[str, Any]) -> int:
        """Persist a full 2027 Silo Map Schema for a site so content pipelines can reuse it."""
        dom = domain_of(site_domain) if site_domain else "default"
        services = [s.get("service", "") for s in silo_map.get("silos") or []]
        base_sql = (
            "INSERT INTO site_silo_maps (site_domain,brand_name,country,schema_version,"
            "services_json,silo_map_json,created_at) VALUES (?,?,?,?,?,?,?)"
        )
        params = (
            dom, brand_name or dom, country, silo_map.get("schema_version", "silo-map-2027.1"),
            json.dumps(services, allow_nan=False), json.dumps(silo_map, default=str, allow_nan=False), utcnow(),
        )
        if self.is_postgres:
            cur = self._exec(base_sql + " RETURNING id", params)
            mid = int(cur.fetchone()["id"])
            cur.close()
        else:
            cur = self._exec(base_sql, params)
            mid = int(cur.lastrowid)
        self.db.commit()
        return mid

    def latest_silo_map(self, site_domain: str) -> dict[str, Any] | None:
        dom = domain_of(site_domain) if site_domain else "default"
        rows = self.query(
            "SELECT id, site_domain, brand_name, country, schema_version, silo_map_json, created_at "
            "FROM site_silo_maps WHERE site_domain=? ORDER BY id DESC LIMIT 1",
            (dom,),
        )
        if not rows:
            return None
        row = rows[0]
        data = _safe_json_dict(row["silo_map_json"])
        if data is None:
            return None
        data["db_id"] = row["id"]
        return data

    def save_content_brief(self, site_domain: str, keyword: str, country: str, slug_val: str,
                           brief: dict[str, Any], geo_2027: dict[str, Any]) -> None:
        """Upsert a site-scoped research brief + 2027 GEO packet into site_content_briefs."""
        dom = domain_of(site_domain)
        kw = keyword.strip().lower()
        ctry = (country or "gb").lower()
        self._exec("DELETE FROM site_content_briefs WHERE site_domain=? AND keyword=? AND country=?",
                   (dom, kw, ctry))
        self._exec(
            "INSERT INTO site_content_briefs (site_domain,keyword,country,slug,brief_json,geo_2027_json,updated_at) "
            "VALUES (?,?,?,?,?,?,?)",
            (dom, kw, ctry, slug_val, json.dumps(brief, default=str, allow_nan=False), json.dumps(geo_2027, default=str, allow_nan=False), utcnow()),
        )
        self.db.commit()

    def list_content_briefs(self, site_domain: str, country: str | None = None) -> list[dict[str, Any]]:
        dom = domain_of(site_domain)
        if country:
            rows = self.query(
                "SELECT keyword, country, slug, brief_json, geo_2027_json, updated_at "
                "FROM site_content_briefs WHERE site_domain=? AND country=? ORDER BY keyword",
                (dom, country.lower()),
            )
        else:
            rows = self.query(
                "SELECT keyword, country, slug, brief_json, geo_2027_json, updated_at "
                "FROM site_content_briefs WHERE site_domain=? ORDER BY keyword",
                (dom,),
            )
        return [
            {
                "keyword": r["keyword"],
                "country": r["country"],
                "slug": r["slug"],
                "updated_at": r["updated_at"],
                "brief": _safe_json_dict(r["brief_json"]) or {},
                "geo_2027": _safe_json_dict(r["geo_2027_json"]) or {},
            }
            for r in rows
        ]

    # ---- Cloud SQL encrypted credentials & daily API budget guardrails
    def put_cloud_credential(self, section: str, name: str, cipher_text: str) -> None:
        now = utcnow()
        sql = (
            "INSERT INTO cloud_credentials (section,name,cipher_text,updated_at) VALUES (?,?,?,?) "
            "ON CONFLICT (section, name) DO UPDATE SET cipher_text = EXCLUDED.cipher_text, updated_at = EXCLUDED.updated_at"
            if self.is_postgres
            else "INSERT OR REPLACE INTO cloud_credentials (section,name,cipher_text,updated_at) VALUES (?,?,?,?)"
        )
        self._exec(sql, (section, name, cipher_text, now))
        self.db.commit()

    def get_cloud_credential(self, section: str, name: str) -> str | None:
        rows = self.query("SELECT cipher_text FROM cloud_credentials WHERE section=? AND name=?", (section, name))
        return rows[0]["cipher_text"] if rows else None

    def list_cloud_credentials(self, section: str) -> dict[str, str]:
        rows = self.query("SELECT name, cipher_text FROM cloud_credentials WHERE section=? ORDER BY name", (section,))
        return {r["name"]: r["cipher_text"] for r in rows}

    def delete_cloud_credential(self, section: str, name: str) -> None:
        self._exec("DELETE FROM cloud_credentials WHERE section=? AND name=?", (section, name))
        self.db.commit()

    def check_and_consume_budget(self, provider: str, calls: int = 1,
                                 site_domain: str = "", default_cap: int = 500,
                                 cost_usd: float | None = None) -> tuple[bool, dict[str, Any]]:
        """Atomically enforce per-site daily cap, global daily/monthly caps, and GLOBAL_DAILY_BUDGET_USD."""
        if calls < 0:
            raise ValueError("calls must be >= 0")
        sdom = domain_of(site_domain) if site_domain else (self.site_domain or "_global")
        now_dt = datetime.now(timezone.utc)
        day = now_dt.strftime("%Y-%m-%d")
        month = now_dt.strftime("%Y-%m")
        now = utcnow()
        global_daily_cap = _global_daily_call_cap()
        global_monthly_cap = _env_cap("SEARCH_SILO_GLOBAL_MONTHLY_CAP", _DEFAULT_GLOBAL_MONTHLY_CAP)
        global_usd_cap = _global_daily_budget_usd()

        with self._lock:
            if self.is_postgres:
                return self._consume_budget_postgres(
                    sdom, provider, day, month, int(calls), int(default_cap),
                    global_daily_cap, global_monthly_cap, global_usd_cap, cost_usd, now,
                )
            return self._consume_budget_sqlite(
                sdom, provider, day, month, int(calls), int(default_cap),
                global_daily_cap, global_monthly_cap, global_usd_cap, cost_usd, now,
            )

    def _consume_budget_sqlite(
        self, sdom: str, provider: str, day: str, month: str, calls: int, default_cap: int,
        global_daily_cap: int, global_monthly_cap: int,
        global_usd_cap: float | None, cost_usd: float | None, now: str,
    ) -> tuple[bool, dict[str, Any]]:
        if self.db.in_transaction:
            self.db.commit()
        self.db.execute("BEGIN IMMEDIATE")
        try:
            self.db.execute(
                "INSERT OR IGNORE INTO site_api_budgets (site_domain,provider,day_utc,calls_used,daily_cap,updated_at) "
                "VALUES (?,?,?,0,?,?)",
                (sdom, provider, day, default_cap, now),
            )
            cur = self.db.execute(
                "UPDATE site_api_budgets SET calls_used = calls_used + ?, updated_at = ? "
                "WHERE site_domain = ? AND provider = ? AND day_utc = ? AND calls_used + ? <= daily_cap",
                (calls, now, sdom, provider, day, calls),
            )
            row = self.db.execute(
                "SELECT calls_used, daily_cap FROM site_api_budgets WHERE site_domain=? AND provider=? AND day_utc=?",
                (sdom, provider, day),
            ).fetchone()
            site_used, site_cap = int(row["calls_used"]), int(row["daily_cap"])
            if cur.rowcount != 1:
                self.db.rollback()
                return False, {"site_domain": sdom, "provider": provider, "day_utc": day,
                               "calls_used": site_used, "daily_cap": site_cap}

            if sdom != GLOBAL_BUDGET_SITE:
                for gp_name in ("_all", provider):
                    gp_row = self.db.execute(
                        "SELECT calls_used, daily_cap FROM site_api_budgets "
                        "WHERE site_domain=? AND provider=? AND day_utc=?",
                        (GLOBAL_BUDGET_SITE, gp_name, day),
                    ).fetchone()
                    if gp_row is not None:
                        gp_cur = self.db.execute(
                            "UPDATE site_api_budgets SET calls_used = calls_used + ?, updated_at = ? "
                            "WHERE site_domain = ? AND provider = ? AND day_utc = ? AND calls_used + ? <= daily_cap",
                            (calls, now, GLOBAL_BUDGET_SITE, gp_name, day, calls),
                        )
                        if gp_cur.rowcount != 1:
                            self.db.rollback()
                            return False, {
                                "site_domain": sdom, "provider": provider, "day_utc": day,
                                "calls_used": site_used - calls, "daily_cap": site_cap,
                                "global_cap_exceeded": "all" if gp_name == "_all" else "provider",
                                "global_calls_used": int(gp_row["calls_used"]),
                                "global_cap": int(gp_row["daily_cap"]),
                            }

            global_usd_info: dict[str, Any] = {}
            if global_usd_cap is not None or sdom != GLOBAL_BUDGET_SITE:
                if global_usd_cap is not None:
                    cap_micro = max(0, int(round(global_usd_cap * 1_000_000)))
                    self.db.execute(
                        "INSERT INTO site_api_budgets (site_domain,provider,day_utc,calls_used,daily_cap,updated_at) "
                        "VALUES (?,?,?,0,?,?) "
                        "ON CONFLICT (site_domain, provider, day_utc) DO UPDATE SET "
                        "daily_cap = EXCLUDED.daily_cap, updated_at = EXCLUDED.updated_at",
                        (GLOBAL_BUDGET_SITE, GLOBAL_USD_PROVIDER, day, cap_micro, now),
                    )
                    enforce_usd = True
                else:
                    enforce_usd = self.db.execute(
                        "SELECT 1 FROM site_api_budgets WHERE site_domain=? AND provider=? AND day_utc=?",
                        (GLOBAL_BUDGET_SITE, GLOBAL_USD_PROVIDER, day),
                    ).fetchone() is not None
                if enforce_usd:
                    cost_micro = _call_cost_micro_usd(provider, calls, cost_usd)
                    usd_cur = self.db.execute(
                        "UPDATE site_api_budgets SET calls_used = calls_used + ?, updated_at = ? "
                        "WHERE site_domain = ? AND provider = ? AND day_utc = ? AND calls_used + ? <= daily_cap",
                        (cost_micro, now, GLOBAL_BUDGET_SITE, GLOBAL_USD_PROVIDER, day, cost_micro),
                    )
                    usd_row = self.db.execute(
                        "SELECT calls_used, daily_cap FROM site_api_budgets "
                        "WHERE site_domain=? AND provider=? AND day_utc=?",
                        (GLOBAL_BUDGET_SITE, GLOBAL_USD_PROVIDER, day),
                    ).fetchone()
                    usd_used = int(usd_row["calls_used"])
                    usd_cap = int(usd_row["daily_cap"])
                    if usd_cur.rowcount != 1:
                        self.db.rollback()
                        return False, {
                            "site_domain": sdom, "provider": provider, "day_utc": day,
                            "calls_used": site_used - calls, "daily_cap": site_cap,
                            "global_cap_exceeded": "usd",
                            "global_spend_usd": round(usd_used / 1_000_000, 6),
                            "global_daily_budget_usd": round(usd_cap / 1_000_000, 6),
                        }
                    global_usd_info["global_spend_usd"] = round(usd_used / 1_000_000, 6)
                    global_usd_info["global_daily_budget_usd"] = round(usd_cap / 1_000_000, 6)

            global_daily_used: int | None = None
            if global_daily_cap > 0:
                self.db.execute(
                    "INSERT OR IGNORE INTO site_api_budgets (site_domain,provider,day_utc,calls_used,daily_cap,updated_at) "
                    "VALUES ('_global','_all',?,0,?,?)",
                    (day, global_daily_cap, now),
                )
                gcur = self.db.execute(
                    "UPDATE site_api_budgets SET calls_used = calls_used + ?, daily_cap = ?, updated_at = ? "
                    "WHERE site_domain = '_global' AND provider = '_all' AND day_utc = ? AND calls_used + ? <= ?",
                    (calls, global_daily_cap, now, day, calls, global_daily_cap),
                )
                grow = self.db.execute(
                    "SELECT calls_used FROM site_api_budgets WHERE site_domain='_global' AND provider='_all' AND day_utc=?",
                    (day,),
                ).fetchone()
                global_daily_used = int(grow["calls_used"])
                if gcur.rowcount != 1:
                    self.db.rollback()
                    return False, {
                        "site_domain": sdom, "provider": provider, "day_utc": day,
                        "calls_used": site_used - calls, "daily_cap": site_cap,
                        "global_cap_exceeded": "daily", "global_calls_used": global_daily_used,
                        "global_cap": global_daily_cap,
                    }

            global_monthly_used: int | None = None
            if global_monthly_cap > 0:
                self.db.execute(
                    "INSERT OR IGNORE INTO site_api_budgets (site_domain,provider,day_utc,calls_used,daily_cap,updated_at) "
                    "VALUES ('_global','_all_monthly',?,0,?,?)",
                    (month, global_monthly_cap, now),
                )
                mcur = self.db.execute(
                    "UPDATE site_api_budgets SET calls_used = calls_used + ?, daily_cap = ?, updated_at = ? "
                    "WHERE site_domain = '_global' AND provider = '_all_monthly' AND day_utc = ? AND calls_used + ? <= ?",
                    (calls, global_monthly_cap, now, month, calls, global_monthly_cap),
                )
                mrow = self.db.execute(
                    "SELECT calls_used FROM site_api_budgets WHERE site_domain='_global' AND provider='_all_monthly' AND day_utc=?",
                    (month,),
                ).fetchone()
                global_monthly_used = int(mrow["calls_used"])
                if mcur.rowcount != 1:
                    self.db.rollback()
                    return False, {
                        "site_domain": sdom, "provider": provider, "day_utc": day,
                        "calls_used": site_used - calls, "daily_cap": site_cap,
                        "global_cap_exceeded": "monthly", "global_calls_used": global_monthly_used,
                        "global_cap": global_monthly_cap,
                    }

            self.db.commit()
            info: dict[str, Any] = {"site_domain": sdom, "provider": provider, "day_utc": day,
                                    "calls_used": site_used, "daily_cap": site_cap, **global_usd_info}
            if global_daily_used is not None:
                info["global_daily_used"] = global_daily_used
                info["global_daily_cap"] = global_daily_cap
            if global_monthly_used is not None:
                info["global_monthly_used"] = global_monthly_used
                info["global_monthly_cap"] = global_monthly_cap
            return True, info
        except Exception:
            if self.db.in_transaction:
                self.db.rollback()
            raise

    def _consume_budget_postgres(
        self, sdom: str, provider: str, day: str, month: str, calls: int, default_cap: int,
        global_daily_cap: int, global_monthly_cap: int,
        global_usd_cap: float | None, cost_usd: float | None, now: str,
    ) -> tuple[bool, dict[str, Any]]:
        try:
            with self.db.cursor() as cur:
                cur.execute(
                    "INSERT INTO site_api_budgets (site_domain,provider,day_utc,calls_used,daily_cap,updated_at) "
                    "VALUES (%s,%s,%s,0,%s,%s) ON CONFLICT (site_domain, provider, day_utc) DO NOTHING",
                    (sdom, provider, day, default_cap, now),
                )
                cur.execute(
                    "UPDATE site_api_budgets SET calls_used = calls_used + %s, updated_at = %s "
                    "WHERE site_domain = %s AND provider = %s AND day_utc = %s AND calls_used + %s <= daily_cap "
                    "RETURNING calls_used, daily_cap",
                    (calls, now, sdom, provider, day, calls),
                )
                updated = cur.fetchone()
                if not updated:
                    cur.execute(
                        "SELECT calls_used, daily_cap FROM site_api_budgets WHERE site_domain=%s AND provider=%s AND day_utc=%s",
                        (sdom, provider, day),
                    )
                    cur_row = cur.fetchone()
                    self.db.rollback()
                    return False, {
                        "site_domain": sdom, "provider": provider, "day_utc": day,
                        "calls_used": int(cur_row["calls_used"]), "daily_cap": int(cur_row["daily_cap"]),
                    }
                site_used, site_cap = int(updated["calls_used"]), int(updated["daily_cap"])

                if sdom != GLOBAL_BUDGET_SITE:
                    for gp_name in ("_all", provider):
                        cur.execute(
                            "SELECT calls_used, daily_cap FROM site_api_budgets "
                            "WHERE site_domain=%s AND provider=%s AND day_utc=%s FOR UPDATE",
                            (GLOBAL_BUDGET_SITE, gp_name, day),
                        )
                        gp_row = cur.fetchone()
                        if gp_row is not None:
                            cur.execute(
                                "UPDATE site_api_budgets SET calls_used = calls_used + %s, updated_at = %s "
                                "WHERE site_domain = %s AND provider = %s AND day_utc = %s AND calls_used + %s <= daily_cap "
                                "RETURNING calls_used",
                                (calls, now, GLOBAL_BUDGET_SITE, gp_name, day, calls),
                            )
                            if not cur.fetchone():
                                self.db.rollback()
                                return False, {
                                    "site_domain": sdom, "provider": provider, "day_utc": day,
                                    "calls_used": site_used - calls, "daily_cap": site_cap,
                                    "global_cap_exceeded": "all" if gp_name == "_all" else "provider",
                                    "global_calls_used": int(gp_row["calls_used"]),
                                    "global_cap": int(gp_row["daily_cap"]),
                                }

                global_usd_info: dict[str, Any] = {}
                if global_usd_cap is not None or sdom != GLOBAL_BUDGET_SITE:
                    if global_usd_cap is not None:
                        cap_micro = max(0, int(round(global_usd_cap * 1_000_000)))
                        cur.execute(
                            "INSERT INTO site_api_budgets (site_domain,provider,day_utc,calls_used,daily_cap,updated_at) "
                            "VALUES (%s,%s,%s,0,%s,%s) "
                            "ON CONFLICT (site_domain, provider, day_utc) DO UPDATE SET "
                            "daily_cap = EXCLUDED.daily_cap, updated_at = EXCLUDED.updated_at",
                            (GLOBAL_BUDGET_SITE, GLOBAL_USD_PROVIDER, day, cap_micro, now),
                        )
                        enforce_usd = True
                    else:
                        cur.execute(
                            "SELECT 1 FROM site_api_budgets WHERE site_domain=%s AND provider=%s AND day_utc=%s FOR UPDATE",
                            (GLOBAL_BUDGET_SITE, GLOBAL_USD_PROVIDER, day),
                        )
                        enforce_usd = cur.fetchone() is not None
                        cap_micro = 0
                    if enforce_usd:
                        cost_micro = _call_cost_micro_usd(provider, calls, cost_usd)
                        cur.execute(
                            "UPDATE site_api_budgets SET calls_used = calls_used + %s, updated_at = %s "
                            "WHERE site_domain = %s AND provider = %s AND day_utc = %s AND calls_used + %s <= daily_cap "
                            "RETURNING calls_used, daily_cap",
                            (cost_micro, now, GLOBAL_BUDGET_SITE, GLOBAL_USD_PROVIDER, day, cost_micro),
                        )
                        usd_upd = cur.fetchone()
                        if not usd_upd:
                            cur.execute(
                                "SELECT calls_used, daily_cap FROM site_api_budgets "
                                "WHERE site_domain=%s AND provider=%s AND day_utc=%s",
                                (GLOBAL_BUDGET_SITE, GLOBAL_USD_PROVIDER, day),
                            )
                            usd_row = cur.fetchone()
                            self.db.rollback()
                            return False, {
                                "site_domain": sdom, "provider": provider, "day_utc": day,
                                "calls_used": site_used - calls, "daily_cap": site_cap,
                                "global_cap_exceeded": "usd",
                                "global_spend_usd": round(int(usd_row["calls_used"]) / 1_000_000, 6) if usd_row else 0.0,
                                "global_daily_budget_usd": round(int(usd_row["daily_cap"]) / 1_000_000, 6) if usd_row else round(cap_micro / 1_000_000, 6),
                            }
                        global_usd_info["global_spend_usd"] = round(int(usd_upd["calls_used"]) / 1_000_000, 6)
                        global_usd_info["global_daily_budget_usd"] = round(int(usd_upd["daily_cap"]) / 1_000_000, 6)

                global_daily_used: int | None = None
                if global_daily_cap > 0:
                    cur.execute(
                        "INSERT INTO site_api_budgets (site_domain,provider,day_utc,calls_used,daily_cap,updated_at) "
                        "VALUES ('_global','_all',%s,0,%s,%s) ON CONFLICT (site_domain, provider, day_utc) DO NOTHING",
                        (day, global_daily_cap, now),
                    )
                    cur.execute(
                        "UPDATE site_api_budgets SET calls_used = calls_used + %s, daily_cap = %s, updated_at = %s "
                        "WHERE site_domain = '_global' AND provider = '_all' AND day_utc = %s AND calls_used + %s <= %s "
                        "RETURNING calls_used",
                        (calls, global_daily_cap, now, day, calls, global_daily_cap),
                    )
                    g_upd = cur.fetchone()
                    if not g_upd:
                        cur.execute(
                            "SELECT calls_used FROM site_api_budgets WHERE site_domain='_global' AND provider='_all' AND day_utc=%s",
                            (day,),
                        )
                        g_cur = cur.fetchone()
                        self.db.rollback()
                        return False, {
                            "site_domain": sdom, "provider": provider, "day_utc": day,
                            "calls_used": site_used - calls, "daily_cap": site_cap,
                            "global_cap_exceeded": "daily", "global_calls_used": int(g_cur["calls_used"]),
                            "global_cap": global_daily_cap,
                        }
                    global_daily_used = int(g_upd["calls_used"])

                global_monthly_used: int | None = None
                if global_monthly_cap > 0:
                    cur.execute(
                        "INSERT INTO site_api_budgets (site_domain,provider,day_utc,calls_used,daily_cap,updated_at) "
                        "VALUES ('_global','_all_monthly',%s,0,%s,%s) ON CONFLICT (site_domain, provider, day_utc) DO NOTHING",
                        (month, global_monthly_cap, now),
                    )
                    cur.execute(
                        "UPDATE site_api_budgets SET calls_used = calls_used + %s, daily_cap = %s, updated_at = %s "
                        "WHERE site_domain = '_global' AND provider = '_all_monthly' AND day_utc = %s AND calls_used + %s <= %s "
                        "RETURNING calls_used",
                        (calls, global_monthly_cap, now, month, calls, global_monthly_cap),
                    )
                    m_upd = cur.fetchone()
                    if not m_upd:
                        cur.execute(
                            "SELECT calls_used FROM site_api_budgets WHERE site_domain='_global' AND provider='_all_monthly' AND day_utc=%s",
                            (month,),
                        )
                        m_cur = cur.fetchone()
                        self.db.rollback()
                        return False, {
                            "site_domain": sdom, "provider": provider, "day_utc": day,
                            "calls_used": site_used - calls, "daily_cap": site_cap,
                            "global_cap_exceeded": "monthly", "global_calls_used": int(m_cur["calls_used"]),
                            "global_cap": global_monthly_cap,
                        }
                    global_monthly_used = int(m_upd["calls_used"])

            self.db.commit()
            info: dict[str, Any] = {"site_domain": sdom, "provider": provider, "day_utc": day,
                                    "calls_used": site_used, "daily_cap": site_cap, **global_usd_info}
            if global_daily_used is not None:
                info["global_daily_used"] = global_daily_used
                info["global_daily_cap"] = global_daily_cap
            if global_monthly_used is not None:
                info["global_monthly_used"] = global_monthly_used
                info["global_monthly_cap"] = global_monthly_cap
            return True, info
        except Exception:
            self.db.rollback()
            raise

    def set_daily_budget_cap(self, provider: str, daily_cap: int, site_domain: str = "") -> dict[str, Any]:
        sdom = domain_of(site_domain) if site_domain else (self.site_domain or "_global")
        day = datetime.now(timezone.utc).strftime("%Y-%m-%d")
        now = utcnow()
        sql = (
            "INSERT INTO site_api_budgets (site_domain,provider,day_utc,calls_used,daily_cap,updated_at) VALUES (?,?,?,0,?,?) "
            "ON CONFLICT (site_domain, provider, day_utc) DO UPDATE SET daily_cap = EXCLUDED.daily_cap, updated_at = EXCLUDED.updated_at"
        )
        with self._lock:
            self._exec(sql, (sdom, provider, day, int(daily_cap), now))
            self.db.commit()
            rows = self.query(
                "SELECT calls_used FROM site_api_budgets WHERE site_domain=? AND provider=? AND day_utc=?",
                (sdom, provider, day),
            )
        used = int(rows[0]["calls_used"]) if rows else 0
        return {"site_domain": sdom, "provider": provider, "day_utc": day, "calls_used": used, "daily_cap": int(daily_cap)}

    def list_budgets_today(self, site_domain: str = "") -> list[dict[str, Any]]:
        day = datetime.now(timezone.utc).strftime("%Y-%m-%d")
        if site_domain:
            sdom = domain_of(site_domain)
            return self.query(
                "SELECT site_domain, provider, day_utc, calls_used, daily_cap, updated_at "
                "FROM site_api_budgets WHERE day_utc=? AND site_domain IN (?, '_global', ?) ORDER BY site_domain, provider",
                (day, sdom, GLOBAL_BUDGET_SITE),
            )
        return self.query(
            "SELECT site_domain, provider, day_utc, calls_used, daily_cap, updated_at "
            "FROM site_api_budgets WHERE day_utc=? ORDER BY site_domain, provider",
            (day,),
        )

    def save_generated_page(self, site_domain: str, slug_val: str, keyword: str, title: str,
                            markdown_body: str, jsonld: dict[str, Any],
                            flow_id: str | None = None, trace_id: str | None = None) -> int:
        dom = domain_of(site_domain)
        base_sql = (
            "INSERT INTO site_generated_pages (site_domain,slug,keyword,title,markdown_body,"
            "jsonld_json,flow_id,langfuse_trace_id,created_at) VALUES (?,?,?,?,?,?,?,?,?)"
        )
        params = (dom, slug_val, keyword.strip().lower(), title, markdown_body,
                  json.dumps(jsonld, default=str, allow_nan=False), flow_id, trace_id, utcnow())
        if self.is_postgres:
            cur = self._exec(base_sql + " RETURNING id", params)
            pid = int(cur.fetchone()["id"])
            cur.close()
        else:
            cur = self._exec(base_sql, params)
            pid = int(cur.lastrowid)
        self.db.commit()
        return pid

    def list_generated_pages(self, site_domain: str) -> list[dict[str, Any]]:
        dom = domain_of(site_domain)
        rows = self.query(
            "SELECT id, site_domain, slug, keyword, title, markdown_body, jsonld_json, "
            "flow_id, langfuse_trace_id, created_at FROM site_generated_pages "
            "WHERE site_domain=? ORDER BY id DESC LIMIT 50",
            (dom,),
        )
        for r in rows:
            r["jsonld"] = _safe_json_dict(r.pop("jsonld_json")) or {}
        return rows
