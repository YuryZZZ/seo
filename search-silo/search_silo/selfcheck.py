"""Live self-check: one minimal, read-only real call per configured provider.

    python -m search_silo.selfcheck [--only a,b] [--free-only] [--json]

Each provider gets a status:
- pass     the real response has the shape the code expects
- warn     the call worked but the answer is thin (for example zero citations)
- fail     the call raised, or the response lacks the expected shape
- skipped  not configured (never reported as pass), paid call skipped, or write-only

No credential is printed or returned: every message and sample passes through the
values of the configured keys and through search_silo.http.redact. Nothing writes
to a database. IndexNow is never called because submitting URLs is not read-only.
"""
from __future__ import annotations

import argparse
import base64
import json
import os
import sys
import time
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any, Callable

from . import auth, envfile, fastapi_llm, langfuse_tracer
from .errors import NotConfigured, ProviderError
from .http import redact, request_json, validate_credential_endpoint_url
from .registry import Registry

SAMPLE_MAX = 300
WARN_PREFIX = "WARN: "
AI_QUESTION = "What is the capital of France? Answer in one word and cite a source."
NO_SOURCES_NOTE = "this engine returned no sources for this question"


@dataclass
class Observation:
    """A call result that needs a note attached (for example a valid 404 or an empty list)."""
    value: Any
    note: str = ""


@dataclass(frozen=True)
class Check:
    attr: str                                   # attribute name on Registry
    label: str
    cost: str                                   # "free" | "paid" | "uses quota"
    call: Callable[[Any], Any] | None           # one minimal read-only call; None = never called
    validate: Callable[[Any], list[str]] | None
    skip_reason: str | None = None


# ---------------------------------------------------------------- validators
# Each returns a list. Plain strings are failures. Strings starting with WARN_PREFIX are warnings.

def _is_int(value: Any) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def _is_number(value: Any) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def _v_ddg(value: Any) -> list[str]:
    if not isinstance(value, dict):
        return [f"expected dict, got {type(value).__name__}"]
    problems = [f"missing key {k!r}" for k in ("heading", "abstract", "related_topics") if k not in value]
    if problems:
        return problems
    for key in ("heading", "abstract"):
        if value[key] is not None and not isinstance(value[key], str):
            problems.append(f"{key} is not a string")
    if not isinstance(value["related_topics"], list):
        problems.append("related_topics is not a list")
    if problems:
        return problems
    if not value["abstract"]:
        return [WARN_PREFIX + "DuckDuckGo returned no abstract for this query"]
    return []


def _v_serp(value: Any) -> list[str]:
    data = value.to_dict() if hasattr(value, "to_dict") else value
    if not isinstance(data, dict):
        return [f"expected SerpResponse, got {type(value).__name__}"]
    if data.get("status") != "ok":
        return [f"status is {data.get('status')!r}: {data.get('detail') or 'no detail'}"]
    items = data.get("items") or []
    if not items:
        return ["no result items returned"]
    problems: list[str] = []
    for i, item in enumerate(items):
        if not isinstance(item, dict):
            problems.append(f"item {i}: not a mapping")
            continue
        url = item.get("url")
        if not isinstance(url, str) or not url.startswith("http"):
            problems.append(f"item {i}: url missing or not http(s): {url!r}")
        pos = item.get("position")
        if not _is_int(pos) or pos < 1:
            problems.append(f"item {i}: position is not an integer >= 1: {pos!r}")
    return problems


def _v_features(value: Any) -> list[str]:
    if not isinstance(value, dict):
        return [f"expected dict, got {type(value).__name__}"]
    keys = ("present", "ai_overview", "featured_snippet", "people_also_ask")
    problems = [f"missing key {k!r}" for k in keys if k not in value]
    if problems:
        return problems
    present = value["present"]
    if not isinstance(present, dict):
        return ["present is not a mapping"]
    for k in ("ai_overview", "featured_snippet", "people_also_ask"):
        if not isinstance(present.get(k), bool):
            problems.append(f"present.{k} is not a bool")
    if not isinstance(value["ai_overview"], dict) or not isinstance(value["ai_overview"].get("present"), bool):
        problems.append("ai_overview.present is not a bool")
    if not isinstance(value["featured_snippet"], dict):
        problems.append("featured_snippet is not a mapping")
    if not isinstance(value["people_also_ask"], list):
        problems.append("people_also_ask is not a list")
    if problems:
        return problems
    if not value["people_also_ask"]:
        return [WARN_PREFIX + "no People Also Ask questions returned for this query"]
    return []


def _v_psi(value: Any) -> list[str]:
    if not isinstance(value, dict):
        return [f"expected dict, got {type(value).__name__}"]
    problems: list[str] = []
    score = value.get("lab_performance_score")
    if score is not None and (not _is_int(score) or not 0 <= score <= 100):
        problems.append(f"lab_performance_score is not an int 0..100 or None: {score!r}")
    if not isinstance(value.get("field_data_available"), bool):
        problems.append("field_data_available is not a bool")
    if problems:
        return problems
    if score is None:
        return [WARN_PREFIX + "no lab performance score in the response"]
    return []


def _v_crux(value: Any) -> list[str]:
    if value is None:  # HTTP 404 "no data for this origin": handled by the call, a valid answer
        return []
    if not isinstance(value, dict):
        return [f"expected dict, got {type(value).__name__}"]
    p75 = value.get("p75")
    if not isinstance(p75, dict):
        return ["p75 is not a mapping"]
    if not p75:
        return [WARN_PREFIX + "record returned with no p75 metrics"]
    return []


def _v_kg(value: Any) -> list[str]:
    if not isinstance(value, list):
        return [f"expected list, got {type(value).__name__}"]
    if not value:
        return [WARN_PREFIX + "no entities returned for this query"]
    problems: list[str] = []
    for i, el in enumerate(value):
        if not isinstance(el, dict):
            problems.append(f"entity {i}: not a mapping")
            continue
        if not isinstance(el.get("name"), str):
            problems.append(f"entity {i}: name is not a string")
        if not isinstance(el.get("types"), list):
            problems.append(f"entity {i}: types is not a list")
    return problems


def _v_opr(value: Any) -> list[str]:
    if not isinstance(value, list):
        return [f"expected list, got {type(value).__name__}"]
    if not value:
        return ["no rank rows returned: the status_code 200 filter dropped every row, or the shape changed"]
    problems: list[str] = []
    for i, row in enumerate(value):
        if not isinstance(row, dict):
            problems.append(f"row {i}: not a mapping")
            continue
        if not isinstance(row.get("domain"), str):
            problems.append(f"row {i}: domain is not a string")
        pr = row.get("page_rank_decimal")
        if pr is not None and not _is_number(pr):
            problems.append(f"row {i}: page_rank_decimal is not a number: {pr!r}")
    return problems


def _v_bing(value: Any) -> list[str]:
    if not isinstance(value, list):
        return [f"expected list, got {type(value).__name__}"]
    problems: list[str] = []
    for i, site in enumerate(value):
        if not isinstance(site, dict):
            problems.append(f"site {i}: not a mapping")
        elif not isinstance(site.get("Url"), str):
            problems.append(f"site {i}: no string 'Url' field")
    return problems


def _v_gsc(value: Any) -> list[str]:
    if not isinstance(value, list):
        return [f"expected list, got {type(value).__name__}"]
    problems: list[str] = []
    for i, site in enumerate(value):
        if not isinstance(site, dict) or not isinstance(site.get("siteUrl"), str):
            problems.append(f"site {i}: no string 'siteUrl' field")
    return problems


def _v_ai(value: Any) -> list[str]:
    if not isinstance(value, dict):
        return [f"expected dict, got {type(value).__name__}"]
    problems: list[str] = []
    if not isinstance(value.get("answer"), str) or not value["answer"].strip():
        problems.append("answer is missing or empty")
    cites = value.get("citations")
    if not isinstance(cites, list):
        return problems + ["citations is not a list"]
    for c in cites:
        if not isinstance(c, str) or not c.startswith("http"):
            problems.append(f"citation is not an http(s) string: {c!r}")
    if problems:
        return problems
    if not cites:
        return [WARN_PREFIX + NO_SOURCES_NOTE]
    return []


def _v_volumes(value: Any) -> list[str]:
    if not isinstance(value, list):
        return [f"expected list, got {type(value).__name__}"]
    problems: list[str] = []
    for i, row in enumerate(value):
        if not isinstance(row, dict) or not isinstance(row.get("keyword"), str):
            problems.append(f"row {i}: no string 'keyword'")
            continue
        vol = row.get("avg_monthly_searches")
        if vol is not None and not _is_int(vol):
            problems.append(f"row {i}: avg_monthly_searches is not an int or None: {vol!r}")
    return problems


def _v_backlinks(value: Any) -> list[str]:
    if not isinstance(value, dict):
        return [f"expected dict, got {type(value).__name__}"]
    missing = [k for k in ("backlinks", "referring_domains") if k not in value]
    if missing:
        return [f"missing key {k!r}" for k in missing]
    return [WARN_PREFIX + f"{k} is None for this domain" for k in ("backlinks", "referring_domains")
            if value[k] is None]


def _v_fastapi_llm(value: Any) -> list[str]:
    if not isinstance(value, dict):
        return [f"expected dict, got {type(value).__name__}"]
    data = value.get("data")
    if not isinstance(data, list):
        return ["missing or non-list 'data' field"]
    ids = [item.get("id") for item in data if isinstance(item, dict) and isinstance(item.get("id"), str) and item["id"].strip()]
    if not ids:
        return [WARN_PREFIX + "proxy returned no model ids"]
    return []


def _v_langflow(value: Any) -> list[str]:
    if not isinstance(value, dict):
        return [f"expected dict, got {type(value).__name__}"]
    status = value.get("status")
    if status is not None and str(status).strip().lower() not in {"ok", "healthy", "ready", "pass"}:
        return [f"unhealthy status: {status!r}"]
    if not value:
        return [WARN_PREFIX + "empty health payload"]
    return []


def _v_langfuse(value: Any) -> list[str]:
    if not isinstance(value, dict):
        return [f"expected dict, got {type(value).__name__}"]
    data = value.get("data")
    if not isinstance(data, list):
        return ["missing or non-list 'data' field"]
    if not data:
        return [WARN_PREFIX + "no Langfuse projects visible for these credentials"]
    return [f"project {i}: not a mapping" for i, item in enumerate(data) if not isinstance(item, dict)]


# ---------------------------------------------------------------- calls that need care

def _call_crux(reg: Any) -> Any:
    try:
        return reg.crux.query(origin="https://www.wikipedia.org")
    except ProviderError as exc:
        if exc.status == 404:
            return Observation(None, "no CrUX data for this origin: HTTP 404 is a valid answer "
                                     "(too little Chrome traffic), not a failure")
        raise


def _call_bing(reg: Any) -> Any:
    sites = reg.bing.list_sites()
    return sites if sites else Observation(sites, "no sites in this Bing Webmaster account")


def _call_gsc(reg: Any) -> Any:
    sites = reg.gsc.list_sites()
    return sites if sites else Observation(sites, "service account has no Search Console properties yet")


def _call_volumes(provider: Any) -> Callable[[Any], Any]:
    def call(_reg: Any) -> Any:
        rows = provider.volumes(["weather"], country="us", language="en")
        return rows if rows else Observation(rows, "no volume rows returned for 'weather'")
    return call


def _call_fastapi_llm(_reg: Any) -> Any:
    key = (os.getenv("STATELESS_LLM_PROXY_API_KEY") or "").strip()
    base = fastapi_llm.validate_proxy_url(fastapi_llm.proxy_url())
    return request_json(
        "fastapi_llm_proxy", "GET", f"{base}/models",
        headers={"Authorization": f"Bearer {key}", "X-API-Key": key},
        timeout=20.0,
    )


def _call_langflow(_reg: Any) -> Any:
    raw_base = (os.getenv("LANGFLOW_URL") or "").strip().rstrip("/")
    allowed_raw = ",".join(
        v for v in (os.getenv("ALLOWED_EGRESS_HOSTS") or "", os.getenv("LANGFLOW_ALLOWED_HOSTS") or "") if v
    )
    allowed_hosts = {p.strip().lower().rstrip(".") for p in allowed_raw.split(",") if p.strip()}
    is_prod = bool((os.getenv("K_SERVICE") or os.getenv("CLOUD_RUN_JOB") or "").strip())
    base = validate_credential_endpoint_url(
        raw_base,
        allowed_hosts=allowed_hosts,
        allow_host_suffixes=(".a.run.app", ".run.app"),
        allow_localhost_http=not is_prod,
    )
    api_key = (os.getenv("LANGFLOW_API_KEY") or "").strip()
    headers: dict[str, str] = {}
    if api_key:
        headers["x-api-key"] = api_key
    origin = auth.cloud_run_origin(base)
    if origin:
        token = auth.google_identity_token(origin)
        if token:
            headers["Authorization"] = f"Bearer {token}"
    try:
        data = request_json("langflow", "GET", f"{base}/health", headers=headers or None, timeout=20.0)
    except ProviderError as exc:
        if exc.status == 403:
            raise ProviderError(
                "langflow",
                403,
                "forbidden: service is likely protected by Cloud Run IAM invoker auth "
                "(requires roles/run/invoker and a Google identity token; x-api-key is not sufficient)",
            ) from None
        raise
    if not (os.getenv("DEFAULT_LANGFLOW_FLOW_ID") or "").strip():
        return Observation(data, "DEFAULT_LANGFLOW_FLOW_ID is unset")
    return data


def _langfuse_missing() -> list[str]:
    host, pub, sec = langfuse_tracer._read_config()
    miss: list[str] = []
    if not host:
        miss.append("LANGFUSE_HOST")
    if not pub:
        miss.append("LANGFUSE_PUBLIC_KEY")
    if not sec:
        miss.append("LANGFUSE_SECRET_KEY")
    return miss


def _call_langfuse(_reg: Any) -> Any:
    host, pub, sec = langfuse_tracer._read_config()
    missing = _langfuse_missing()
    if missing:
        raise NotConfigured("langfuse", missing)
    try:
        base = langfuse_tracer.validate_langfuse_url(host)
    except ValueError:
        raise ValueError("Invalid or untrusted Langfuse host; must be https on an allowlisted host") from None
    token = base64.b64encode(f"{pub}:{sec}".encode("utf-8")).decode("ascii")
    try:
        return request_json(
            "langfuse", "GET", f"{base}/api/public/projects",
            headers={"Authorization": f"Basic {token}"},
            timeout=20.0,
        )
    except ProviderError as exc:
        if exc.status is not None and 300 <= exc.status < 400:
            raise ProviderError("langfuse", exc.status, "redirect refused; Langfuse endpoint must not redirect") from None
        if exc.status in (401, 403):
            raise ProviderError("langfuse", exc.status, "authentication failed; check Langfuse host and key pairing") from None
        raise ProviderError("langfuse", exc.status, "Langfuse /api/public/projects request failed") from None


class _EnvProbe:
    """Provider-like configuration check for non-Registry services probed by selfcheck."""

    def __init__(self, required_env: list[str], secret_env: list[str] | None = None) -> None:
        self.required_env = list(secret_env if secret_env is not None else required_env)
        self._check_env = list(required_env)

    def missing(self) -> list[str]:
        return [k for k in self._check_env if not (os.getenv(k) or "").strip()]


class _FastapiLlmProbe:
    """Configuration check matching fastapi_llm.is_configured()."""

    required_env = ["STATELESS_LLM_PROXY_API_KEY", "STATELESS_LLM_PROXY_URL"]

    def missing(self) -> list[str]:
        miss: list[str] = []
        if not (os.getenv("STATELESS_LLM_PROXY_API_KEY") or "").strip():
            miss.append("STATELESS_LLM_PROXY_API_KEY")
        if not fastapi_llm.proxy_url():
            miss.append("STATELESS_LLM_PROXY_URL")
        return miss


class _LangfuseProbe:
    """Configuration check matching langfuse_tracer env aliases."""

    required_env = [
        "LANGFUSE_HOST", "LANGFUSE_BASE_URL", "SEO_LANGFUSE_HOST", "SEO_LANGFUSE_BASE_URL",
        "LANGFUSE_PUBLIC_KEY", "SEO_LANGFUSE_PUBLIC_KEY",
        "LANGFUSE_SECRET_KEY", "SEO_LANGFUSE_SECRET_KEY",
    ]

    def missing(self) -> list[str]:
        return _langfuse_missing()


_EXTRA_PROBES: dict[str, Any] = {
    "fastapi_llm": _FastapiLlmProbe(),
    "langflow": _EnvProbe(["LANGFLOW_URL"], secret_env=["LANGFLOW_URL", "LANGFLOW_API_KEY"]),
    "langfuse": _LangfuseProbe(),
}


# ---------------------------------------------------------------- the table

CHECKS: list[Check] = [
    Check("ddg", "DuckDuckGo Instant Answer", "free",
          lambda r: r.ddg.answer("python programming language"), _v_ddg),
    Check("brave", "Brave Search", "paid",
          lambda r: r.brave.search("weather", count=3), _v_serp),
    Check("serper", "Serper (Google results)", "paid",
          lambda r: r.serper.search("weather", count=3), _v_serp),
    Check("serpapi", "SerpApi (engine=google)", "uses quota",
          lambda r: r.serpapi.search("weather", engine="google", count=3), _v_serp),
    Check("features", "SerpApi Google features", "uses quota",
          lambda r: r.features.features("weather"), _v_features),
    Check("psi", "PageSpeed Insights", "free",
          lambda r: r.psi.run("https://example.com", strategy="mobile"), _v_psi),
    Check("crux", "Chrome UX Report", "free", _call_crux, _v_crux),
    Check("kg", "Knowledge Graph", "free",
          lambda r: r.kg.search("Python programming language", limit=1), _v_kg),
    Check("opr", "Open PageRank", "free",
          lambda r: r.opr.ranks(["wikipedia.org"]), _v_opr),
    Check("bing", "Bing Webmaster Tools", "free", _call_bing, _v_bing),
    Check("gsc", "Google Search Console", "free", _call_gsc, _v_gsc),
    Check("indexnow", "IndexNow", "free", None, None,
          skip_reason="write-only provider; not exercised by self-check"),
    Check("perplexity", "Perplexity Sonar", "paid",
          lambda r: r.perplexity.ask(AI_QUESTION), _v_ai),
    Check("openai", "OpenAI web search", "paid",
          lambda r: r.openai.ask(AI_QUESTION), _v_ai),
    Check("gemini", "Gemini grounded", "paid",
          lambda r: r.gemini.ask(AI_QUESTION), _v_ai),
    Check("dfs_keywords", "DataForSEO keyword volume", "paid",
          lambda r: _call_volumes(r.dfs_keywords)(r), _v_volumes),
    Check("ads_keywords", "Google Ads Keyword Planner", "paid",
          lambda r: _call_volumes(r.ads_keywords)(r), _v_volumes),
    Check("backlinks", "DataForSEO backlinks", "paid",
          lambda r: r.backlinks.summary("wikipedia.org"), _v_backlinks),
    Check("fastapi_llm", "FastAPI Frontier LLM Proxy", "free", _call_fastapi_llm, _v_fastapi_llm),
    Check("langflow", "Langflow v1.14.1", "free", _call_langflow, _v_langflow),
    Check("langfuse", "Langfuse", "free", _call_langfuse, _v_langfuse),
]

CHECK_NAMES = [c.attr for c in CHECKS]


# ---------------------------------------------------------------- runner

def _secret_values(reg: Any) -> list[str]:
    names: set[str] = set()
    for check in CHECKS:
        prov = getattr(reg, check.attr, None) or _EXTRA_PROBES.get(check.attr)
        names.update(getattr(prov, "required_env", []) or [])
    values = {os.getenv(n, "").strip() for n in names}
    return sorted((v for v in values if len(v) >= 6), key=len, reverse=True)


def _clean(text: str, secrets: list[str]) -> str:
    for s in secrets:
        text = text.replace(s, "***")
    return redact(text)


def _sample(value: Any, secrets: list[str]) -> str:
    if hasattr(value, "to_dict"):
        value = value.to_dict()
    try:
        text = json.dumps(value, default=str, allow_nan=False)
    except (TypeError, ValueError):
        text = str(value)
    return _clean(text, secrets)[:SAMPLE_MAX]


def _unwrap(raw: Any) -> tuple[Any, str]:
    if isinstance(raw, Observation):
        return raw.value, raw.note
    return raw, ""


def _run_one(reg: Any, check: Check, include_paid: bool, secrets: list[str]) -> dict[str, Any]:
    prov = getattr(reg, check.attr, None) or _EXTRA_PROBES.get(check.attr)
    if prov is None:
        raise AttributeError(f"Registry has no attribute {check.attr!r}")
    missing = list(prov.missing())
    if missing:
        return {"status": "skipped", "reason": "not configured", "missing": missing, "cost": check.cost}
    if check.call is None or check.validate is None:
        return {"status": "skipped", "reason": check.skip_reason or "not exercised by self-check",
                "missing": [], "cost": check.cost}
    if check.cost != "free" and not include_paid:
        return {"status": "skipped", "reason": "paid call skipped", "missing": [], "cost": check.cost}

    started = time.monotonic()
    value: Any = None
    note = ""
    problems: list[str] = []
    warnings: list[str] = []
    try:
        value, note = _unwrap(check.call(reg))
        found = check.validate(value)
        problems = [_clean(p, secrets) for p in found if not p.startswith(WARN_PREFIX)]
        warnings = [p[len(WARN_PREFIX):] for p in found if p.startswith(WARN_PREFIX)]
    except NotConfigured as exc:
        return {"status": "skipped", "reason": "not configured", "missing": list(exc.missing),
                "cost": check.cost}
    except Exception as exc:  # one provider must never stop the others
        problems = [_clean(f"{type(exc).__name__}: {exc}", secrets)]
        value = None
    seconds = round(time.monotonic() - started, 3)

    if problems:
        status = "fail"
    elif warnings:
        status = "warn"
    else:
        status = "pass"
    note = _clean("; ".join(s for s in [note, *warnings] if s), secrets)
    return {
        "status": status,
        "cost": check.cost,
        "seconds": seconds,
        "problems": problems,
        "note": note,
        "sample": None if value is None else _sample(value, secrets),
    }


def _select(only: list[str] | None) -> list[Check]:
    if only is None:
        return list(CHECKS)
    unknown = sorted(set(only) - set(CHECK_NAMES))
    if unknown:
        raise ValueError(f"unknown provider(s): {', '.join(unknown)}; valid: {', '.join(CHECK_NAMES)}")
    return [c for c in CHECKS if c.attr in only]


def run_checks(reg: Any = None, only: list[str] | None = None, include_paid: bool = True) -> dict[str, Any]:
    reg = Registry() if reg is None else reg
    selected = _select(only)
    secrets = _secret_values(reg)
    started_at = datetime.now(timezone.utc).isoformat(timespec="seconds")
    results: dict[str, Any] = {}
    for check in selected:
        try:
            results[check.attr] = _run_one(reg, check, include_paid, secrets)
        except Exception as exc:  # defensive: the loop itself must never stop
            results[check.attr] = {"status": "fail", "cost": check.cost, "seconds": 0.0,
                                   "problems": [_clean(f"{type(exc).__name__}: {exc}", secrets)],
                                   "note": "", "sample": None}
    summary = {k: 0 for k in ("pass", "warn", "fail", "skipped")}
    for result in results.values():
        summary[result["status"]] += 1
    return {
        "started_at": started_at,
        "finished_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "results": results,
        "summary": summary,
    }


# ---------------------------------------------------------------- command line

def _table(report: dict[str, Any]) -> str:
    rows = [("provider", "status", "cost", "seconds", "first problem or note")]
    for name, res in report["results"].items():
        if res["status"] == "skipped":
            detail = res["reason"] + (f" (missing: {', '.join(res['missing'])})" if res.get("missing") else "")
            rows.append((name, "skipped", res.get("cost", ""), "-", detail))
            continue
        detail = (res["problems"][0] if res["problems"] else res["note"]) or ""
        rows.append((name, res["status"], res["cost"], f"{res['seconds']:.2f}", detail))
    widths = [max(len(r[i]) for r in rows) for i in range(4)]
    lines = [f"{r[0]:<{widths[0]}}  {r[1]:<{widths[1]}}  {r[2]:<{widths[2]}}  {r[3]:>{widths[3]}}  {r[4]}"
             for r in rows]
    s = report["summary"]
    lines.append(f"summary: pass={s['pass']} warn={s['warn']} fail={s['fail']} skipped={s['skipped']}")
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    _, argv = envfile.startup(argv)     # first: the checks read the environment
    parser = argparse.ArgumentParser(prog="python -m search_silo.selfcheck",
                                     description="One minimal real call per configured provider.",
                                     epilog="--env-file PATH (repeatable) reads KEY=VALUE lines from PATH instead of "
                                            "$SEARCH_SILO_ENV_FILE or ./.env. Variables already set in the environment win.")
    parser.add_argument("--only", default="", help="comma-separated provider attribute names")
    parser.add_argument("--free-only", action="store_true", help="skip paid and quota-consuming calls")
    parser.add_argument("--json", action="store_true", help="print the full report as JSON")
    args = parser.parse_args(argv)
    only = [s.strip() for s in args.only.split(",") if s.strip()] or None

    reg = Registry()
    try:
        selected = _select(only)
    except ValueError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2

    if args.free_only:
        print("free-only: paid and quota-consuming calls are skipped.", file=sys.stderr)
    else:
        paid = 0
        for c in selected:
            if c.call is None or c.cost == "free":
                continue
            prov = getattr(reg, c.attr, None) or _EXTRA_PROBES.get(c.attr)
            if prov is not None and not prov.missing():
                paid += 1
        print(f"{paid} configured provider(s) will make paid or quota-consuming calls "
              f"(use --free-only to skip them).", file=sys.stderr)

    report = run_checks(reg, only=only, include_paid=not args.free_only)
    if args.json:
        print(json.dumps(report, indent=2, default=str, allow_nan=False))
    else:
        print(_table(report))
    return 1 if report["summary"]["fail"] else 0


if __name__ == "__main__":
    sys.exit(main())
