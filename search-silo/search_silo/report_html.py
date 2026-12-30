"""One self-contained HTML report for a site owner: inline CSS, no scripts, no external
requests, no web fonts. Every value that comes from the database is escaped before it
reaches the page. A section with no data shows one muted line naming the command that
fills it; nothing is filled with placeholder numbers."""
from __future__ import annotations

import datetime as _dt
import html
import math
from typing import Any

from . import ai_visibility, competitors
from .page_audit import domain_of
from .store import Store

LEADERBOARD_ROWS = 20
AI_DOMAIN_ROWS = 10
TOP_QUERIES = 10
GAP_LABELS = {"h2_count": "subheadings", "h3_count": "sub-subheadings", "images": "images",
              "internal_links": "internal links", "external_links": "external links",
              "tables": "tables", "lists": "lists", "videos": "videos"}

CSS = """
:root{--bg:#ffffff;--fg:#1b1f24;--muted:#4f5863;--card:#f5f6f8;--line:#d5dae1;--accent:#0b5cad;--hl:#fff1b8;--hlfg:#1b1f24}
@media (prefers-color-scheme: dark){:root{--bg:#121417;--fg:#e8ebef;--muted:#b4bcc7;--card:#1c2026;--line:#353d47;--accent:#7fbfff;--hl:#4a3f12;--hlfg:#f7f7f7}}
*{box-sizing:border-box}
body{margin:0;background:var(--bg);color:var(--fg);font-family:system-ui,-apple-system,"Segoe UI",Roboto,"Helvetica Neue",Arial,sans-serif;font-size:16px;line-height:1.5}
.wrap{max-width:1100px;margin:0 auto;padding:16px}
h1{font-size:1.6rem;margin:.2em 0 .3em}
h2{font-size:1.2rem;margin:0 0 .6em;padding-bottom:.25em;border-bottom:1px solid var(--line)}
h3{font-size:1rem;margin:1.1em 0 .4em}
section{background:var(--card);border:1px solid var(--line);border-radius:8px;padding:14px 16px;margin:16px 0}
p{margin:.4em 0}
ul{margin:.2em 0;padding-left:1.2em}
.meta,.muted,footer{color:var(--muted)}
footer{font-size:.9rem;margin:24px 0 8px}
.scroll{overflow-x:auto;-webkit-overflow-scrolling:touch;margin:.4em 0}
table{border-collapse:collapse;width:100%;min-width:460px;background:var(--bg)}
th,td{text-align:left;vertical-align:top;padding:6px 8px;border-bottom:1px solid var(--line)}
th{font-weight:600;color:var(--fg)}
.num{text-align:right;font-variant-numeric:tabular-nums;white-space:nowrap}
tr.own td{background:var(--hl);color:var(--hlfg);font-weight:600}
a{color:var(--accent)}
"""


def _e(value: Any) -> str:
    return html.escape("" if value is None else str(value), quote=True)


def _finite_float(value: Any) -> float | None:
    if value is None or isinstance(value, bool):
        return None
    try:
        f = float(value)
    except (TypeError, ValueError, OverflowError):
        return None
    return f if math.isfinite(f) else None


def _safe_domain_of(value: Any) -> str:
    if not isinstance(value, str) or not value.strip():
        return ""
    try:
        return domain_of(value.strip())
    except (ValueError, TypeError):
        return ""


def _num(value: Any) -> str:
    f = _finite_float(value)
    if f is None:
        return "&mdash;"
    try:
        return f"{round(f):,}"
    except (ValueError, OverflowError):
        return "&mdash;"


def _dec1(value: Any) -> str:
    f = _finite_float(value)
    return "&mdash;" if f is None else f"{f:.1f}"


def _vis(value: Any) -> str:
    f = _finite_float(value)
    return "&mdash;" if f is None else f"{f:.2f}"


def _share(value: Any) -> str:
    f = _finite_float(value)
    if f is None:
        return "&mdash;"
    pct = f * 100
    if not math.isfinite(pct):
        return "&mdash;"
    return f"{pct:.1f}%"


def _table(columns: list[tuple[str, bool]], rows: list[tuple[str, list[str]]]) -> str:
    """columns: (label, is_numeric). cells must already be escaped HTML."""
    head = "".join('<th scope="col"%s>%s</th>' % (' class="num"' if num else "", label)
                   for label, num in columns)
    body = []
    for css, cells in rows:
        tr = ' class="%s"' % css if css else ""
        tds = "".join("<td%s>%s</td>" % (' class="num"' if num else "", cell)
                      for (_, num), cell in zip(columns, cells))
        body.append("<tr%s>%s</tr>" % (tr, tds))
    return ('<div class="scroll"><table><thead><tr>%s</tr></thead><tbody>%s</tbody></table></div>'
            % (head, "".join(body)))


def _muted(text: str) -> str:
    return '<p class="muted">%s</p>' % _e(text)


def _section(sid: str, title: str, body: str) -> str:
    return ('<section id="%s" aria-labelledby="%s-h"><h2 id="%s-h">%s</h2>%s</section>'
            % (sid, sid, sid, _e(title), body))


def _gap_phrase(g: dict[str, Any], top_n: int) -> str:
    issue = g.get("issue")
    if issue == "not_ranking":
        return "not ranking in top %d" % top_n
    if issue == "word_count":
        return "page is shorter than rivals: %s vs %s words" % (_num(g.get("own")), _num(g.get("competitor_median")))
    if issue in GAP_LABELS:
        return "fewer %s than rivals: %s vs %s" % (GAP_LABELS[issue], _num(g.get("own")), _num(g.get("competitor_median")))
    if issue == "schema_types_missing":
        detail = g.get("detail")
        items = detail if isinstance(detail, (list, tuple)) else []
        return "missing schema types: " + ", ".join(str(t) for t in items)
    if issue == "no_author_markup":
        return "no author markup"
    return str(issue or "gap").replace("_", " ")


def _latest_engines_by_keyword(store: Store, country: str | None = None) -> dict[tuple[str, str], list[str]]:
    """(keyword, country) -> engines with a latest ok snapshot."""
    out: dict[tuple[str, str], set[str]] = {}
    for r in competitors._latest_results(store, country, site_domain=store.scope_domain()):
        out.setdefault((r["keyword"], r["country"]), set()).add(r["engine"])
    return {k: sorted(v) for k, v in out.items()}


def _where_you_stand(board: list[dict[str, Any]], own: str, top_n: int) -> str:
    if not board:
        return _muted("No ranking data yet. Run: python -m search_silo research --own-domain %s "
                      "--keywords-file keywords.txt" % own)
    rank = next((i for i, r in enumerate(board, 1) if r["domain"] == own), None)
    if rank is None:
        return '<p>Your site does not appear in the top %d for any tracked keyword.</p>' % top_n
    row = board[rank - 1]
    return ('<p>Your site ranks <strong>#%d</strong> of %s domains by visibility, a score that rises '
            'with higher positions across all tracked keywords.</p>'
            '<p>It appears in the top %d for %s keywords, holds %s top-3 positions, and has an average '
            'position of %s.</p>'
            % (rank, _num(len(board)), top_n, _num(row["keywords_ranked"]), _num(row["top3"]),
               _dec1(row["avg_position"])))


def _leaderboard(board: list[dict[str, Any]], own: str, top_n: int) -> str:
    if not board:
        return _muted("No ranking data yet. Run: python -m search_silo research --own-domain %s "
                      "--keywords-file keywords.txt" % own)
    cols = [("Rank", True), ("Domain", False), ("Keywords ranked", True), ("Top 3", True),
            ("Average position", True), ("Visibility", True), ("Open PageRank", True),
            ("Referring domains", True)]

    def row(rank: int, r: dict[str, Any]) -> tuple[str, list[str]]:
        name = _e(r["domain"]) + (" (your site)" if r["is_own"] else "")
        return ("own" if r["is_own"] else "", [
            _num(rank), name, _num(r["keywords_ranked"]), _num(r["top3"]), _dec1(r["avg_position"]),
            _vis(r["visibility"]), _dec1(r["open_pagerank"]), _num(r["referring_domains"])])

    rows = [row(i, r) for i, r in enumerate(board[:LEADERBOARD_ROWS], 1)]
    for i, r in enumerate(board[LEADERBOARD_ROWS:], LEADERBOARD_ROWS + 1):
        if r["is_own"]:
            rows.append(row(i, r))
    note = ('<p class="muted">Top %d domains by visibility across the tracked keywords (top %d positions). '
            'Visibility adds 1 divided by each position.</p>' % (min(LEADERBOARD_ROWS, len(board)), top_n))
    return note + _table(cols, rows)


def _keyword_gaps(gaps: list[dict[str, Any]], engines_by_kc: dict[tuple[str, str], list[str]],
                  volumes: dict[tuple[str, str | None], Any], top_n: int, own: str) -> str:
    if not gaps:
        return _muted("No keyword gap data yet. Run: python -m search_silo research --own-domain %s "
                      "--keywords-file keywords.txt" % own)
    ordered = sorted(gaps, key=lambda g: (len(g["gaps"]) == 0, g["keyword"], g.get("country") or ""))
    countries_by_kw: dict[str, set[str]] = {}
    for g in gaps:
        countries_by_kw.setdefault(g["keyword"], set()).add(g.get("country") or "")
    cols = [("Keyword", False), ("Your position", False), ("Monthly searches", True), ("Gaps", False)]
    rows = []
    for g in ordered:
        kw = g["keyword"]
        ctry = g.get("country") or ""
        positions = []
        for eng in engines_by_kc.get((kw, ctry), []):
            pos = g["own_positions"].get(eng)
            pos_f = _finite_float(pos)
            if pos_f is not None and 0 < pos_f <= top_n:
                positions.append("%s: %s" % (_e(eng), _num(pos_f)))
            else:
                positions.append("%s: not in top %d" % (_e(eng), top_n))
        kw_cell = _e(kw)
        if len(countries_by_kw[kw]) > 1 and ctry:
            kw_cell += ' <span class="muted">(%s)</span>' % _e(ctry)
        if g.get("note"):
            kw_cell += '<br><span class="muted">%s</span>' % _e(g["note"])
        if g["gaps"]:
            gap_cell = "<ul>%s</ul>" % "".join("<li>%s</li>" % _e(_gap_phrase(x, top_n)) for x in g["gaps"])
        elif g.get("benchmark"):
            gap_cell = "No gaps against the rivals measured."
        else:
            gap_cell = '<span class="muted">Not measured yet.</span>'
        vol = volumes.get((kw, ctry), volumes.get((kw, None)))
        rows.append(("", [kw_cell, "<br>".join(positions) or "&mdash;", _num(vol), gap_cell]))
    return _table(cols, rows)


def _ai_answers(ai: dict[str, Any], own: str) -> str:
    if not ai["engines"]:
        return _muted("No AI answer data yet. Run: python -m search_silo ai-citations --own-domain %s "
                      "--keywords-file keywords.txt" % own)
    parts = []
    for engine, e in ai["engines"].items():
        parts.append("<h3>%s</h3>" % _e(engine))
        parts.append(_table([("Questions checked", True), ("Your site cited in", True), ("Citation share", True)],
                            [("", [_num(e["queries"]), _num(e["own_cited_in"]), _share(e["own_citation_share"])])]))
        missing = e["queries_without_own_citation"]
        if missing:
            parts.append("<p>Your site is not cited for these questions:</p><ul>%s</ul>"
                         % "".join("<li>%s</li>" % _e(q) for q in missing))
        else:
            parts.append("<p>Your site is cited for every question checked.</p>")
        top = e["most_cited_domains"][:AI_DOMAIN_ROWS]
        if top:
            rows = [("own" if d["is_own"] else "", [_e(d["domain"]) + (" (your site)" if d["is_own"] else ""),
                                                   _num(d["queries_cited_in"])]) for d in top]
            parts.append("<p>Most-cited domains:</p>" +
                         _table([("Domain", False), ("Questions cited in", True)], rows))
    return "".join(parts)


def _ai_overviews(rows: list[dict[str, Any]], own: str) -> str:
    if not rows:
        return _muted("No AI Overview data yet. Run: python -m search_silo serp-features --own-domain %s" % own)
    with_ai = [r for r in rows if r["ai_overview_present"] == 1]
    cited = sum(1 for r in with_ai if r["own_cited_in_ai_overview"] == 1)
    out = ["<p>AI Overviews appear for %s of %s keywords checked. Your site is cited in %s of them.</p>"
           % (_num(len(with_ai)), _num(len(rows)), _num(cited))]
    if with_ai:
        out.append(_table([("Keyword", False), ("Your site cited", False)],
                          [("", [_e(r["keyword"]), "Yes" if r["own_cited_in_ai_overview"] == 1 else "No"])
                           for r in with_ai]))
    return "".join(out)


def _latest_window(store: Store, own: str, source: str) -> dict[str, Any] | None:
    sdom = store.scope_domain()
    if sdom:
        rows = store.query(
            "SELECT site, start_date, end_date FROM owned_metrics WHERE source=? AND site_domain=? "
            "ORDER BY pulled_at DESC, id DESC",
            (source, sdom),
        )
    else:
        rows = store.query(
            "SELECT site, start_date, end_date FROM owned_metrics WHERE source=? ORDER BY pulled_at DESC, id DESC",
            (source,))
    for r in rows:                      # exact host match, never a substring
        site = (r["site"] or "").strip()
        if site.lower().startswith("sc-domain:"):
            site = site[len("sc-domain:"):]
        if _safe_domain_of(site) == own:
            return r
    return None


def _window_totals(store: Store, win: dict[str, Any], source: str) -> dict[str, Any]:
    sdom = store.scope_domain()
    if sdom:
        args = (win["site"], source, win["start_date"], win["end_date"], sdom)
        tot = store.query("SELECT COALESCE(SUM(clicks),0) AS clicks, COALESCE(SUM(impressions),0) AS impressions "
                          "FROM owned_metrics WHERE site=? AND source=? AND start_date=? AND end_date=? AND site_domain=?", args)[0]
    else:
        args = (win["site"], source, win["start_date"], win["end_date"])
        tot = store.query("SELECT COALESCE(SUM(clicks),0) AS clicks, COALESCE(SUM(impressions),0) AS impressions "
                          "FROM owned_metrics WHERE site=? AND source=? AND start_date=? AND end_date=?", args)[0]
    return {"clicks": tot["clicks"], "impressions": tot["impressions"]}


def _search_performance(store: Store, own: str) -> tuple[str, bool]:
    gsc = _latest_window(store, own, "gsc")
    ai = _latest_window(store, own, "gsc_ai")
    if gsc is None and ai is None:
        return (_muted("No Search Console data yet. Run: python -m search_silo import-gsc --site sc-domain:%s" % own),
                False)
    out = []
    if gsc is not None:
        t = _window_totals(store, gsc, "gsc")
        window = "%s to %s" % (gsc["start_date"], gsc["end_date"])
        out.append("<p>For %s: %s clicks and %s impressions.</p>"
                   % (_e(window), _num(t["clicks"]), _num(t["impressions"])))
        sdom = store.scope_domain()
        if sdom:
            top = store.query(
                "SELECT query, SUM(clicks) AS clicks, SUM(impressions) AS impressions FROM owned_metrics "
                "WHERE site=? AND source='gsc' AND start_date=? AND end_date=? AND site_domain=? "
                "AND query IS NOT NULL AND query<>'' "
                "GROUP BY query ORDER BY clicks DESC, impressions DESC LIMIT ?",
                (gsc["site"], gsc["start_date"], gsc["end_date"], sdom, TOP_QUERIES))
        else:
            top = store.query(
                "SELECT query, SUM(clicks) AS clicks, SUM(impressions) AS impressions FROM owned_metrics "
                "WHERE site=? AND source='gsc' AND start_date=? AND end_date=? AND query IS NOT NULL AND query<>'' "
                "GROUP BY query ORDER BY clicks DESC, impressions DESC LIMIT ?",
                (gsc["site"], gsc["start_date"], gsc["end_date"], TOP_QUERIES))
        if top:
            out.append("<p>Top queries by clicks:</p>" + _table(
                [("Query", False), ("Clicks", True), ("Impressions", True)],
                [("", [_e(r["query"]), _num(r["clicks"]), _num(r["impressions"])]) for r in top]))
    if ai is not None:
        t = _window_totals(store, ai, "gsc_ai")
        out.append("<p>AI features (AI Overviews and AI Mode): %s clicks in %s to %s.</p>"
                   % (_num(t["clicks"]), _e(ai["start_date"]), _e(ai["end_date"])))
    return "".join(out), True


def _render(store: Store, own_domain: str, top_n: int, country: str | None = None) -> tuple[str, list[str]]:
    own = _safe_domain_of(own_domain)
    sdom = store.scope_domain()
    full = competitors.full_report(store, own, top_n, country, site_domain=sdom)
    board = competitors.leaderboard(store, own, top_n, country, site_domain=sdom)
    keywords_total = len(store.all_keywords(country, site_domain=sdom))
    competitor_domains = {r["domain"] for r in competitors._latest_results(store, country, site_domain=sdom)} - {own}
    pages = store.query("SELECT COUNT(DISTINCT url) AS n FROM page_audits WHERE status='ok'")[0]["n"]
    # Volumes: keyed by (keyword, country) and, as a fallback when no country is given, by keyword alone.
    volumes: dict[tuple[str, str | None], Any] = {}
    for r in store.get_volumes(country):
        volumes.setdefault((r["keyword"], r["country"]), r["avg_monthly_searches"])
        if country is None:
            volumes.setdefault((r["keyword"], None), r["avg_monthly_searches"])
    engines_by_kw = _latest_engines_by_keyword(store, country)
    ai = ai_visibility.citation_report(store, own)
    aio_rows = store.latest_serp_features(country)
    perf_html, perf_has = _search_performance(store, own)

    sections: list[str] = []
    names: list[str] = []
    if board:
        names.append("Where you stand")
    sections.append(_section("stand", "Where you stand", _where_you_stand(board, own, top_n)))
    if board:
        names.append("Competitor leaderboard")
    sections.append(_section("board", "Competitor leaderboard", _leaderboard(board, own, top_n)))
    if full["keyword_gaps"]:
        names.append("Keyword gaps")
    sections.append(_section("gaps", "Keyword gaps", _keyword_gaps(full["keyword_gaps"], engines_by_kw,
                                                                    volumes, top_n, own)))
    if ai["engines"]:
        names.append("AI answers")
    sections.append(_section("ai", "AI answers", _ai_answers(ai, own)))
    if aio_rows:
        names.append("Google AI Overviews")
    sections.append(_section("aio", "Google AI Overviews", _ai_overviews(aio_rows, own)))
    if perf_has:
        names.append("Your search performance")
    sections.append(_section("perf", "Your search performance", perf_html))

    generated = _dt.datetime.now(_dt.timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    scope = "" if country is None else " Country: %s." % _e(country)
    header = ('<header><h1>Search report: %s</h1><p class="meta">Generated %s.%s %s keywords tracked, '
              '%s competitor domains seen, %s pages measured.</p></header>'
              % (_e(own), _e(generated), scope, _num(keywords_total), _num(len(competitor_domains)), _num(pages)))
    footer = ('<footer><p>%s</p><p>AI answers vary between runs. Treat citation shares as samples and '
              're-run on a schedule.</p></footer>' % _e(full["data_caveat"]))
    body = ('<div class="wrap">%s%s%s</div>' % (header, "".join(sections), footer))
    doc = ('<!DOCTYPE html>\n<html lang="en">\n<head>\n<meta charset="utf-8">\n'
           '<meta name="viewport" content="width=device-width, initial-scale=1">\n'
           '<meta name="robots" content="noindex">\n'
           '<title>Search report: %s</title>\n<style>%s</style>\n</head>\n<body>\n%s\n</body>\n</html>\n'
           % (_e(own), CSS, body))
    return doc, names


def build_report(store: Store, own_domain: str, top_n: int = 10, country: str | None = None) -> str:
    """Return the report as one self-contained HTML string. With country given, every
    section uses only that country's snapshots and keyword volumes."""
    return _render(store, own_domain, top_n, country)[0]


def write_report(store: Store, own_domain: str, path: str, top_n: int = 10,
                 country: str | None = None) -> dict[str, Any]:
    """Write the report (UTF-8). Returns the path, byte count and the sections that had data."""
    text, names = _render(store, own_domain, top_n, country)
    data = text.encode("utf-8")
    with open(path, "wb") as fh:
        fh.write(data)
    return {"path": path, "bytes": len(data), "sections": names}
