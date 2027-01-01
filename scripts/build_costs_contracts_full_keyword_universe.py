#!/usr/bin/env python3
"""Build the complete, clean, UK-only Costs & Contracts keyword universe (15,000–25,000+
unique keywords) mapped deterministically across all 281 canonical URLs (1 keyword -> 1
target URL, zero cannibalization).

Sources combined honestly:
  - primary                    (281 shard primary keywords)
  - secondary                  (shard secondary keywords)
  - ai_fanout                  (shard AI query fan-out sub-questions)
  - google_uk_autocomplete_live (live Google.co.uk Autocomplete HTTP suggestions)
  - competitor_serp_title_h1   (clean phrases from audited UK competitor HTML titles/H1s)
  - uk_contract_clause_matrix  (silo-matched JCT 2024 / NEC4 / HGCRA / RICS / BSA / CDM)
  - uk_buyer_intent_matrix     (services, fees, templates, checklists, buyer personas)
  - uk_regional_commercial_matrix (UK cities/regions for commercial/money/sector pages)

Outputs:
  - docs/costs_contracts_silo_research/full_keyword_universe.json
  - docs/costs_contracts_silo_research/costs_contracts_full_keyword_universe.csv
"""

from __future__ import annotations

import argparse
import csv
import json
import re
import time
import urllib.parse
import urllib.request
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[1]
RESEARCH_DIR = REPO_ROOT / "docs" / "costs_contracts_silo_research"
SHARDS_DIR = RESEARCH_DIR / "shards"
COMPETITOR_MASTER_PATH = RESEARCH_DIR / "live_competitor_serps_and_audits.json"
OUT_JSON_PATH = RESEARCH_DIR / "full_keyword_universe.json"
OUT_CSV_PATH = RESEARCH_DIR / "costs_contracts_full_keyword_universe.csv"

BASE_ORIGIN = "https://www.costsandcontracts.co.uk"

STOPWORDS = {
    "the", "and", "for", "with", "that", "this", "from", "your", "what", "when", "where",
    "how", "why", "are", "you", "can", "will", "not", "but", "into", "about", "more", "than",
    "have", "has", "was", "were", "does", "should", "could", "would", "guide", "overview",
    "services", "service", "uk", "united", "kingdom", "construction", "contract", "contracts",
    "cost", "costs", "management", "advice", "support", "help", "best", "new", "vs", "under",
    "free", "online", "near", "me", "pdf", "template", "example", "checklist", "process",
    "fees", "rates", "pricing", "price", "consultant", "consultants", "specialist", "specialists",
}

ALLOWED_LONG_NUMBERS = {
    "1974", "1981", "1984", "1996", "1998", "1999", "2000", "2002", "2005", "2006", "2007",
    "2010", "2011", "2012", "2013", "2014", "2015", "2016", "2017", "2018", "2019", "2020",
    "2021", "2022", "2023", "2024", "2025", "2026", "2027",
    "5975", "8000", "9001", "14001", "19650", "31000", "45001",
    "168", "108", "109", "110", "111", "112", "113", "61", "62", "63", "64",
}

SILO_SHORT_AUTOCOMPLETE_SEEDS: dict[str, list[str]] = {
    "dispute-resolution": [
        "construction adjudication", "smash and grab adjudication", "pay less notice",
        "payment notice construction", "true value adjudication", "extension of time claim",
        "loss and expense claim", "liquidated damages construction", "construction mediation",
        "construction arbitration uk", "adjudication enforcement tcc", "construction claims",
    ],
    "contract-management": [
        "jct 2024", "jct design and build", "jct minor works", "jct intermediate contract",
        "jct standard building contract", "jct subcontract", "nec4 contract", "nec4 option a",
        "nec4 option c", "nec4 compensation event", "nec4 early warning", "collateral warranty",
    ],
    "quantity-surveying": [
        "quantity surveyor", "quantity surveying", "bill of quantities", "interim valuation",
        "final account construction", "rics nrm2", "construction variations", "subcontractor valuation",
        "commercial manager construction", "retention construction", "cost value reconciliation",
    ],
    "cost-advice": [
        "construction cost plan", "order of cost estimate", "rics nrm1", "bcis building cost",
        "value engineering construction", "whole life costing", "building cost estimate uk",
        "feasibility study construction", "pre tender estimate", "riba stage cost plan",
    ],
    "project-management": [
        "employers agent", "contract administrator", "construction project manager",
        "riba plan of work", "practical completion", "defects liability period",
        "construction programme", "tender evaluation construction", "pre construction services agreement",
    ],
    "project-management-for-builders": [
        "small builder contract", "jct homeowner contract", "fmb contract", "cis reverse charge",
        "builder payment schedule", "builder estimating service", "snagging checklist uk",
        "domestic building contract", "subcontractor agreement uk", "builder cash flow",
    ],
    "quality-control": [
        "building safety act 2022", "building safety act gateway 2", "building safety act gateway 3",
        "golden thread construction", "clerk of works", "higher risk building",
        "construction quality assurance", "iso 19650 bim", "building control approval",
    ],
    "risk-management": [
        "construction risk register", "delay analysis construction", "concurrent delay construction",
        "contractor insolvency jct", "performance bond construction", "parent company guarantee",
        "construction insurance jct", "scl delay protocol", "time impact analysis",
    ],
    "health-and-safety-management": [
        "cdm 2015", "cdm principal designer", "construction phase plan", "pre construction information",
        "temporary works coordinator", "bs 5975", "asbestos survey construction",
        "riddor construction", "ssip accreditation", "chas accreditation", "rams construction",
    ],
    "guides-tools-core": [
        "jct vs nec4", "construction act 1996", "hgcra 1996", "scheme for construction contracts",
        "retention calculator construction", "liquidated damages calculator", "pay less notice deadline",
        "construction consultancy uk", "uk construction contract guide",
    ],
}

BANNED_SUBSTRINGS = (
    "set-", "_", "api_key", "apikey", "dbpedia", "groq", "openai", "youtube", "dataframe",
    "postgres", "oauth", "json", "yaml", "http", "https", "www.", ".com", ".co.uk", ".org",
    "localhost", "python", "javascript", "langchain", "tavily", "perplexity", "serpapi",
    "south africa", "australia", "australian", "nsw", "queensland", "victoria ", "sydney",
    "melbourne", "brisbane", "perth", "california", "texas", "florida", "new york", "ontario",
    "toronto", "canada", "canadian", "india", "indian", "mumbai", "delhi", "malaysia",
    "singapore", "dubai", "uae", "qatar", "saudi", "new zealand", "auckland", "philippines",
    "nigeria", "kenya", "usa", "u.s.", "american", "state bar", "mechanics lien",
    "miller act", "aia contract", "aia a201", "davis-bacon", "osha", "fema", " irs ",
    "course", "degree", "salary", "jobs", "vacancy", "vacancies", "career", "apprenticeship",
    "internship", "university", "msc ", "bsc ", "textbook", "reddit", "quora", "wikipedia",
    "amazon", "ebay", "login", "sign in", "cookie", "privacy policy", "terms of use",
    "contact us", "about us", "home page", "skip to content", "404", "error", "free download",
    "pdf free", "crack", "torrent", "cheat sheet", "exam", "past paper", "flashcard",
)

BAD_LONG_DIGIT_RE = re.compile(r"\b\d{4,}\b")
SPLIT_TITLE_RE = re.compile(r"\s*[|–—•·]\s*|\s+-\s+|\s*:\s*")
CLEAN_CHARS_RE = re.compile(r"^[a-z0-9£&'/\-\.\s\?()]+$")
MULTISPACE_RE = re.compile(r"\s+")

SILO_CONTRACT_MODIFIERS: dict[str, list[str]] = {
    "dispute-resolution": [
        "jct 2024", "jct design and build 2024", "jct standard building contract",
        "jct minor works", "jct intermediate", "jct subcontract", "nec4 ecc",
        "nec4 option a", "nec4 option c", "nec4 subcontract", "hgcra 1996",
        "construction act 1996", "scheme for construction contracts", "tcc enforcement",
        "rics adjudication", "tecsa rules",
    ],
    "contract-management": [
        "jct 2024", "jct design and build 2024", "jct standard building contract",
        "jct minor works 2024", "jct intermediate 2024", "jct subcontract 2024",
        "nec4 ecc", "nec4 option a", "nec4 option c", "nec4 ecs subcontract",
        "hgcra 1996", "construction act 1996", "rics contract guidance", "bespoke amendments",
        "collateral warranties", "schedule of amendments",
    ],
    "quantity-surveying": [
        "jct 2024", "jct design and build 2024", "jct subcontract", "nec4 ecc",
        "nec4 option a", "nec4 option b", "nec4 option c", "rics nrm2",
        "smm7", "cesmm4", "hgcra 1996 payment", "scheme for construction contracts",
        "interim valuation", "final account", "bill of quantities",
    ],
    "cost-advice": [
        "rics nrm1", "rics nrm2", "rics nrm3", "bcis benchmarks", "riba stage 1",
        "riba stage 2", "riba stage 3", "riba stage 4", "jct 2024",
        "nec4 target cost", "design and build", "traditional procurement",
        "value engineering", "whole life cost", "elemental cost plan",
    ],
    "project-management": [
        "jct 2024", "jct design and build 2024", "jct standard building contract",
        "jct intermediate 2024", "nec4 ecc", "nec4 project manager",
        "riba plan of work 2020", "riba stage 4", "riba stage 5", "riba stage 6",
        "rics project management", "employers requirements", "contract administration",
        "practical completion", "defects liability period",
    ],
    "project-management-for-builders": [
        "jct minor works 2024", "jct homeowner contract", "jct intermediate 2024",
        "jct design and build", "jct domestic subcontract", "fmb contract",
        "cis reverse charge", "hgcra 1996 payment", "valuation schedule",
        "variation claim", "stage payment schedule", "snagging handover",
        "retention release", "subcontractor package", "domestic commercial",
    ],
    "quality-control": [
        "building safety act 2022", "bsa gateway 2", "bsa gateway 3",
        "higher risk building", "golden thread", "iso 9001 construction",
        "iso 19650 bim", "nhbc standards", "rics quality standards",
        "jct 2024 quality", "nec4 defects", "clerk of works inspection",
        "building regulations part l", "building regulations part b", "handover om manual",
    ],
    "risk-management": [
        "jct 2024", "jct design and build 2024", "nec4 early warning",
        "nec4 risk register", "nec4 compensation event", "scl delay protocol",
        "time impact analysis", "windows delay analysis", "contractor insolvency",
        "performance bond", "parent company guarantee", "liquidated damages",
        "concurrent delay", "extension of time", "insurance risk allocation",
    ],
    "health-and-safety-management": [
        "cdm 2015", "building safety act 2022", "hse compliance", "hsg168 fire safety",
        "bs 5975 temporary works", "car 2012 asbestos", "iso 45001", "ssip accreditation",
        "chas compliance", "safecontractor", "riddor reporting", "rams review",
        "construction phase plan", "pre construction information", "principal designer duties",
    ],
    "guides-tools-core": [
        "jct 2024", "jct design and build 2024", "nec4 ecc", "hgcra 1996",
        "construction act 1996", "rics guidance", "building safety act 2022",
        "cdm 2015", "uk construction", "commercial construction",
        "residential development", "fit out projects", "healthcare estates",
        "industrial warehousing", "education projects",
    ],
}

BUYER_INTENT_MODIFIERS = [
    ("services uk", "commercial_service"),
    ("consultant uk", "commercial_service"),
    ("specialist uk", "commercial_service"),
    ("advisory uk", "commercial_service"),
    ("support uk", "commercial_service"),
    ("fees uk", "commercial_pricing"),
    ("cost uk", "commercial_pricing"),
    ("rates uk", "commercial_pricing"),
    ("pricing guide uk", "commercial_pricing"),
    ("checklist uk", "informational_tool"),
    ("template uk", "informational_tool"),
    ("example uk", "informational_tool"),
    ("timeline uk", "informational"),
    ("process uk", "informational"),
    ("requirements uk", "informational"),
    ("best practice uk", "informational"),
    ("compliance audit uk", "commercial_service"),
    ("for main contractors uk", "commercial_audience"),
    ("for subcontractors uk", "commercial_audience"),
    ("for property developers uk", "commercial_audience"),
    ("for sme builders uk", "commercial_audience"),
    ("for employers uk", "commercial_audience"),
    ("for commercial directors uk", "commercial_audience"),
    ("review service uk", "commercial_service"),
    ("outsourced support uk", "commercial_service"),
    ("independent advice uk", "commercial_service"),
    ("notice requirements uk", "informational"),
    ("common mistakes uk", "informational"),
    ("documentation checklist uk", "informational_tool"),
    ("step by step guide uk", "informational"),
    ("evidence requirements uk", "informational"),
    ("risk assessment uk", "commercial_service"),
]

UK_REGIONS = [
    "london", "manchester", "birmingham", "leeds", "bristol", "glasgow",
    "edinburgh", "cardiff", "sheffield", "liverpool", "newcastle", "nottingham",
    "reading", "milton keynes", "cambridge", "oxford", "south east", "north west",
    "west midlands", "yorkshire", "scotland", "wales",
]


def _reject_non_finite(token: str) -> Any:
    raise ValueError(f"Non-finite JSON constant rejected: {token!r}")


def _load_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"), parse_constant=_reject_non_finite)


def _write_json(path: Path, data: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2, ensure_ascii=False, allow_nan=False) + "\n", encoding="utf-8")


def _norm_kw(text: str) -> str:
    return MULTISPACE_RE.sub(" ", str(text or "").strip().lower()).strip(" .,:;|–—-")


def _strip_uk_tail(text: str) -> str:
    t = _norm_kw(text)
    t = re.sub(r"\s+(?:uk|united kingdom|england and wales|england & wales)$", "", t).strip()
    t = re.sub(r"\b(?:2024|2025|2026|2027)\s+(?:uk)$", lambda m: m.group(0).replace(" uk", ""), t).strip()
    return t


def _stem_tokens(text: str) -> set[str]:
    return {tok for tok in re.findall(r"[a-z0-9]{3,}", text.lower()) if tok not in STOPWORDS}


def _is_clean_uk_construction_keyword(text: str) -> bool:
    kw = _norm_kw(text)
    if not kw or len(kw) < 8 or len(kw) > 130:
        return False
    words = kw.split()
    if len(words) < 2 or len(words) > 14:
        return False
    if not CLEAN_CHARS_RE.match(kw):
        return False
    for bad in BANNED_SUBSTRINGS:
        if bad in kw:
            return False
    for m in BAD_LONG_DIGIT_RE.findall(kw):
        if m not in ALLOWED_LONG_NUMBERS:
            return False
    # Reject accidental duplicate adjacent words like "uk uk" or "cost cost"
    for i in range(len(words) - 1):
        if words[i] == words[i + 1] and words[i] not in ("no", "very"):
            return False
    return True


def _fetch_google_uk_autocomplete(seed: str, timeout_s: float = 5.0) -> list[str]:
    url = "https://suggestqueries.google.com/complete/search?" + urllib.parse.urlencode(
        {"client": "firefox", "gl": "uk", "hl": "en-GB", "q": seed}
    )
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (compatible; search-silo-research/1.0)"})
    try:
        with urllib.request.urlopen(req, timeout=timeout_s) as resp:
            if resp.status != 200:
                return []
            raw = resp.read().decode("utf-8", errors="replace")
            arr = json.loads(raw)
            if isinstance(arr, list) and len(arr) >= 2 and isinstance(arr[1], list):
                return [str(x).strip() for x in arr[1] if isinstance(x, str) and x.strip()]
    except Exception:
        return []
    return []


def _extract_title_h1_phrases(raw_text: str) -> list[str]:
    if not raw_text:
        return []
    out: list[str] = []
    for part in SPLIT_TITLE_RE.split(raw_text):
        cand = _norm_kw(part)
        cand = re.sub(r"^(?:home|blog|insight|insights|guide|article|news|case study|faq)\s+", "", cand).strip()
        if _is_clean_uk_construction_keyword(cand) and len(cand.split()) <= 10:
            out.append(cand)
    return out


def _build_autocomplete_seeds(pages: list[dict[str, Any]]) -> list[tuple[str, dict[str, Any]]]:
    seeds: list[tuple[str, dict[str, Any]]] = []
    seen_seed: set[str] = set()
    silo_hub_map: dict[str, dict[str, Any]] = {}
    for p in pages:
        if p.get("page_role") == "silo_hub" or p["silo_key"] not in silo_hub_map:
            silo_hub_map[p["silo_key"]] = p

    # High-yield 2-3 word UK construction commercial head seeds (return 8-10 live Google.co.uk suggestions each!)
    for skey, head_list in SILO_SHORT_AUTOCOMPLETE_SEEDS.items():
        owner = silo_hub_map.get(skey) or pages[0]
        for head in head_list:
            for suffix in ("", " uk", " cost", " jct", " template", " guide", " process"):
                sn = _norm_kw(f"{head}{suffix}")
                if sn and sn not in seen_seed:
                    seen_seed.add(sn)
                    seeds.append((sn, owner))

    for p in pages:
        pk = _norm_kw(p["primary_keyword"])
        stem = _strip_uk_tail(pk)
        if not stem:
            continue
        candidates = [
            pk,
            stem,
            f"{stem} uk",
            f"{stem} cost",
            f"{stem} jct",
            f"{stem} nec4",
            f"{stem} template",
        ]
        # Add concise 3-4 word head stem for rich autocomplete coverage
        stem_words = stem.split()
        if len(stem_words) > 4:
            short = " ".join(stem_words[:4])
            candidates.append(f"{short} uk")
        for s in candidates:
            sn = _norm_kw(s)
            if sn and sn not in seen_seed and 4 <= len(sn) <= 85:
                seen_seed.add(sn)
                seeds.append((sn, p))
    return seeds


def _build_compact_stem(p: dict[str, Any]) -> str:
    stem = _strip_uk_tail(p["primary_keyword"])
    words = stem.split()
    # Keep up to 6 meaningful words so modified keywords stay natural and readable (<= 11 words)
    if len(words) > 6:
        stem = " ".join(words[:6])
    return stem.strip()


def _infer_intent(kw: str, base_intent: str, role_hint: str) -> str:
    if role_hint in ("commercial_service", "commercial_pricing", "commercial_regional", "commercial_audience"):
        return "commercial"
    if role_hint == "informational_tool":
        return "informational_tool"
    if role_hint == "informational":
        return "informational"
    if any(w in kw for w in ("how to", "what is", "why ", "when ", "guide", "meaning", "explained", "checklist", "template", "example")):
        return "informational"
    if any(w in kw for w in ("cost", "fee", "rate", "price", "consultant", "solicitor", "service", "specialist", "london", "manchester", "birmingham")):
        return "commercial"
    return base_intent or "commercial"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Harvest & map 15,000–25,000+ clean UK Costs & Contracts keywords across all 281 pages.")
    parser.add_argument("--max-total", type=int, default=24000, help="Hard cap on total unique keywords (default: 24000)")
    parser.add_argument("--ac-workers", type=int, default=14, help="Parallel Google UK Autocomplete workers (default: 14)")
    parser.add_argument("--skip-autocomplete", action="store_true", help="Skip live Google UK Autocomplete calls")
    args = parser.parse_args(argv)

    # 1. Load all 10 shards
    pages: list[dict[str, Any]] = []
    kw_to_page_primary: dict[str, dict[str, Any]] = {}
    for sid in range(1, 11):
        sd = _load_json(SHARDS_DIR / f"shard_{sid:02d}.json")
        silo_key = str(sd.get("silo_key") or f"shard-{sid:02d}")
        silo_name = str(sd.get("silo_name") or silo_key)
        tier = str(sd.get("commercial_tier") or "")
        for p in sd.get("pages") or []:
            rec = {
                **p,
                "shard_id": sid,
                "silo_key": silo_key,
                "silo_name": silo_name,
                "commercial_tier": tier,
                "canonical_url": p.get("canonical_url") or f"{BASE_ORIGIN}{p['url_path']}",
            }
            pages.append(rec)
            pk_n = _norm_kw(rec["primary_keyword"])
            if pk_n:
                kw_to_page_primary[pk_n] = rec

    # 2. Load SERP snapshots & competitor audits for cross-referencing + Title/H1 harvesting
    serp_meta: dict[str, dict[str, Any]] = {}
    serp_url_to_page: dict[str, dict[str, Any]] = {}
    comp_audits: list[dict[str, Any]] = []
    if COMPETITOR_MASTER_PATH.exists():
        cm = _load_json(COMPETITOR_MASTER_PATH)
        for snap in cm.get("serp_snapshots") or []:
            kwn = _norm_kw(snap.get("keyword") or "")
            items = snap.get("items") or []
            if kwn:
                top_dom = ""
                if items:
                    u0 = str(items[0].get("url") or "")
                    try:
                        h = (urllib.parse.urlsplit(u0).hostname or "").lower()
                        top_dom = h[4:] if h.startswith("www.") else h
                    except Exception:
                        top_dom = ""
                serp_meta[kwn] = {
                    "ranked_competitors_count": len(items),
                    "top_competitor_domain": top_dom,
                }
                owner = kw_to_page_primary.get(kwn)
                if owner:
                    for it in items:
                        u = str(it.get("url") or "").strip()
                        if u and u not in serp_url_to_page:
                            serp_url_to_page[u] = owner
        comp_audits = cm.get("competitor_page_audits") or []

    # 3. Registry with strict global dedup (1 keyword -> 1 canonical target URL)
    registry: dict[str, dict[str, Any]] = {}
    page_counts: Counter[str] = Counter()
    source_counts: Counter[str] = Counter()

    def _add(raw_kw: str, page: dict[str, Any], keyword_role: str, source: str, intent_hint: str = "", *, force_primary: bool = False) -> bool:
        if len(registry) >= args.max_total and not force_primary:
            return False
        kw = _norm_kw(raw_kw)
        if not kw:
            return False
        if not force_primary and not _is_clean_uk_construction_keyword(kw):
            return False
        if kw in registry:
            return False
        sm = serp_meta.get(kw)
        registry[kw] = {
            "keyword": kw,
            "keyword_role": keyword_role,
            "source": source,
            "intent": _infer_intent(kw, str(page.get("search_intent") or ""), intent_hint),
            "silo_key": page["silo_key"],
            "silo_name": page["silo_name"],
            "shard_id": page["shard_id"],
            "target_slug": page["url_path"],
            "canonical_url": page["canonical_url"],
            "dev_status": page.get("dev_status") or "live_unpublished_dev",
            "page_role": page.get("page_role") or "",
            "serp_measured": bool(sm),
            "ranked_competitors_count": sm["ranked_competitors_count"] if sm else 0,
            "top_competitor_domain": sm["top_competitor_domain"] if sm else "",
            "monthly_search_volume": None,
        }
        page_counts[page["url_path"]] += 1
        source_counts[source] += 1
        return True

    # Source A1: Primary keywords (281) — guaranteed ownership
    for p in pages:
        _add(p["primary_keyword"], p, "primary", "shard_primary", force_primary=True)

    # Source A2: Secondary keywords
    for p in pages:
        for sk in p.get("secondary_keywords") or []:
            _add(str(sk), p, "secondary", "shard_secondary")

    # Source A3: AI query fan-out sub-questions
    for p in pages:
        for fq in p.get("ai_query_fanout") or []:
            _add(str(fq), p, "ai_fanout", "shard_ai_fanout", "informational")

    # Source B: Live Google.co.uk Autocomplete harvesting
    ac_seeds_run = 0
    ac_added = 0
    if not args.skip_autocomplete:
        seeds = _build_autocomplete_seeds(pages)
        t0 = time.time()
        print(f"[kw-universe] Harvesting live Google.co.uk Autocomplete across {len(seeds)} UK seeds...", flush=True)
        with ThreadPoolExecutor(max_workers=max(1, args.ac_workers)) as pool:
            futs = {pool.submit(_fetch_google_uk_autocomplete, s): (s, p) for s, p in seeds}
            for fut in as_completed(futs):
                seed, p = futs[fut]
                ac_seeds_run += 1
                suggestions = fut.result()
                page_stems = _stem_tokens(p["primary_keyword"] + " " + p["silo_name"] + " " + seed)
                for sug in suggestions:
                    if not _is_clean_uk_construction_keyword(sug):
                        continue
                    sug_stems = _stem_tokens(sug)
                    # Require meaningful overlap with target page/seed so unrelated autocomplete noise never enters
                    if not page_stems or (sug_stems & page_stems):
                        if _add(sug, p, "long_tail_autocomplete", "google_uk_autocomplete_live"):
                            ac_added += 1
                if ac_seeds_run % 300 == 0 or ac_seeds_run == len(seeds):
                    print(
                        f"[kw-universe] Autocomplete progress: {ac_seeds_run}/{len(seeds)} seeds, "
                        f"+{ac_added} unique live UK suggestions ({time.time() - t0:.1f}s)",
                        flush=True,
                    )

    # Source C: Clean phrases extracted from audited HTTP-200 UK competitor <title> and <h1> tags
    comp_added = 0
    silo_first_page: dict[str, dict[str, Any]] = {}
    for p in pages:
        silo_first_page.setdefault(p["silo_key"], p)
    for aud in comp_audits:
        if aud.get("status") != "ok":
            continue
        owner = serp_url_to_page.get(aud.get("url") or "") or silo_first_page.get(aud.get("silo_key") or "")
        if not owner:
            continue
        owner_stems = _stem_tokens(owner["primary_keyword"] + " " + owner["silo_name"])
        for raw_field in (aud.get("title") or "", aud.get("h1") or ""):
            for phrase in _extract_title_h1_phrases(str(raw_field)):
                p_stems = _stem_tokens(phrase)
                if len(p_stems & owner_stems) >= 1 and len(phrase.split()) >= 3:
                    if _add(phrase, owner, "competitor_topic", "competitor_serp_title_h1"):
                        comp_added += 1

    # Source D1: Silo-tailored UK contract clause & statutory variants
    for p in pages:
        stem = _build_compact_stem(p)
        if not stem:
            continue
        mods = SILO_CONTRACT_MODIFIERS.get(p["silo_key"], SILO_CONTRACT_MODIFIERS["guides-tools-core"])
        for mod in mods:
            # Skip redundant modifier if already inside stem
            mod_head = mod.split()[0]
            if mod_head in stem.split() and mod in stem:
                continue
            cand = f"{stem} {mod}"
            _add(cand, p, "contract_statutory_variant", "uk_contract_clause_matrix", "commercial")
            # Also add compact head + modifier when stem is 3-4 words for crisp high-intent search phrasing
            if len(stem.split()) <= 4:
                _add(f"{mod} {stem}", p, "contract_statutory_variant", "uk_contract_clause_matrix", "commercial")

    # Source D2: Commercial buyer, pricing, template, checklist & audience variants
    for p in pages:
        stem = _build_compact_stem(p)
        if not stem:
            continue
        for mod, ihint in BUYER_INTENT_MODIFIERS:
            mod_clean = mod
            if stem.endswith(" uk") and mod_clean.endswith(" uk"):
                mod_clean = mod_clean[:-3].strip()
            if mod_clean.split()[0] in stem.split():
                continue
            cand = f"{stem} {mod_clean}"
            _add(cand, p, "buyer_intent_variant", "uk_buyer_intent_matrix", ihint)

    # Guarantee every page has strong depth (>= 45 mapped keywords) BEFORE regional expansion
    fallback_mods = [
        "uk guidance", "commercial advice", "contractual rights uk", "deadlines uk",
        "key clauses uk", "practical checklist", "dispute prevention uk", "cost implications uk",
        "notice period uk", "employer guide uk", "contractor guide uk", "subcontractor guide uk",
        "project risk uk", "commercial checklist uk", "audit checklist uk", "best practice guide uk",
    ]
    for p in pages:
        if page_counts[p["url_path"]] >= 45:
            continue
        stem = _build_compact_stem(p)
        for fm in fallback_mods:
            if page_counts[p["url_path"]] >= 45:
                break
            _add(f"{stem} {fm}", p, "buyer_intent_variant", "uk_buyer_intent_matrix", "informational")

    # Source D3: UK Regional commercial modifiers on commercial hubs, subservices, money spokes & sector hubs
    commercial_roles = {"silo_hub", "commercial_subservice", "planned_money_spoke", "sector_hub", "core_page"}
    for p in pages:
        if p.get("page_role") not in commercial_roles and p.get("content_type_profile") not in ("main_service_page", "landing_page_sales"):
            continue
        stem = _build_compact_stem(p)
        if not stem:
            continue
        for region in UK_REGIONS:
            if region in stem:
                continue
            _add(f"{stem} {region}", p, "regional_commercial", "uk_regional_commercial_matrix", "commercial_regional")

    kw_list = list(registry.values())
    by_silo = Counter(k["silo_key"] for k in kw_list)
    by_role = Counter(k["keyword_role"] for k in kw_list)
    per_page_counts = [page_counts[p["url_path"]] for p in pages]
    serp_measured_count = sum(1 for k in kw_list if k["serp_measured"])

    payload = {
        "schema_version": "cc-full-keyword-universe-2027.1",
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "site_domain": "costsandcontracts.co.uk",
        "summary": {
            "total_unique_keywords": len(kw_list),
            "pages_covered": len({k["target_slug"] for k in kw_list}),
            "min_keywords_per_page": min(per_page_counts) if per_page_counts else 0,
            "max_keywords_per_page": max(per_page_counts) if per_page_counts else 0,
            "avg_keywords_per_page": round(sum(per_page_counts) / len(per_page_counts), 1) if per_page_counts else 0,
            "serp_measured_keywords": serp_measured_count,
            "autocomplete_seeds_run": ac_seeds_run,
            "google_uk_autocomplete_added": ac_added,
            "competitor_title_h1_added": comp_added,
            "by_source": dict(source_counts),
            "by_role": dict(by_role),
            "by_silo": dict(sorted(by_silo.items())),
        },
        "keywords": kw_list,
    }
    _write_json(OUT_JSON_PATH, payload)

    csv_cols = [
        "keyword",
        "keyword_role",
        "source",
        "intent",
        "silo_key",
        "silo_name",
        "target_slug",
        "canonical_url",
        "dev_status",
        "page_role",
        "serp_measured",
        "ranked_competitors_count",
        "top_competitor_domain",
        "monthly_search_volume",
    ]
    with OUT_CSV_PATH.open("w", encoding="utf-8-sig", newline="") as fh:
        writer = csv.writer(fh)
        writer.writerow(csv_cols)
        for k in kw_list:
            writer.writerow(["" if k.get(c) is None else k.get(c) for c in csv_cols])

    print(json.dumps(payload["summary"], indent=2), flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
