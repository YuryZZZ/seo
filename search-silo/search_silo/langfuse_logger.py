"""Zero-dependency Langfuse v2 trace, score, and dataset recorder for search-silo.

Fail-open by design: telemetry never blocks or fails a crawl, citation check, or brief export.
Reads LANGFUSE_HOST / LANGFUSE_BASE_URL (or SEO_LANGFUSE_HOST / SEO_LANGFUSE_BASE_URL),
LANGFUSE_PUBLIC_KEY (or SEO_LANGFUSE_PUBLIC_KEY), and LANGFUSE_SECRET_KEY
(or SEO_LANGFUSE_SECRET_KEY). Never logs or prints secret values.
"""
from __future__ import annotations

import base64
from datetime import datetime, timezone
import hashlib
import json
import logging
import math
import os
from typing import Any
import urllib.request
import uuid

from . import http, langfuse_tracer

logger = logging.getLogger(__name__)

RESEARCH_DATASET_NAME = "seo_research_briefs_v1"
_ENSURED_DATASETS: set[str] = set()


def _safe_finite_float(value: Any) -> float | None:
    if value is None or isinstance(value, bool):
        return None
    try:
        num = float(value)
    except (TypeError, ValueError, OverflowError):
        return None
    return num if math.isfinite(num) else None


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


def _first_env(*names: str) -> str:
    for name in names:
        value = (os.environ.get(name) or "").strip()
        if value:
            return value
    return ""


def _cfg() -> tuple[str, str, str]:
    host = _first_env(
        "LANGFUSE_HOST",
        "LANGFUSE_BASE_URL",
        "SEO_LANGFUSE_HOST",
        "SEO_LANGFUSE_BASE_URL",
    ).rstrip("/")
    pk = _first_env("LANGFUSE_PUBLIC_KEY", "SEO_LANGFUSE_PUBLIC_KEY")
    sk = _first_env("LANGFUSE_SECRET_KEY", "SEO_LANGFUSE_SECRET_KEY")
    return host, pk, sk


def is_configured() -> bool:
    host, pk, sk = _cfg()
    return bool(host and pk and sk)


def _post(path: str, payload: dict[str, Any], timeout: float = 6.0) -> bool:
    host, pk, sk = _cfg()
    if not (host and pk and sk):
        return False
    try:
        validated_host = langfuse_tracer.validate_langfuse_url(host).rstrip("/")
    except Exception:
        # Never include the URL/exception text: it may embed credentials or hostile input.
        logger.warning("Langfuse logging skipped: untrusted or invalid LANGFUSE_HOST.")
        return False
    tok = base64.b64encode(f"{pk}:{sk}".encode("utf-8")).decode("ascii")
    req = urllib.request.Request(
        f"{validated_host}{path}",
        data=json.dumps(payload, ensure_ascii=False, allow_nan=False).encode("utf-8"),
        method="POST",
        headers={
            "Authorization": f"Basic {tok}",
            "Content-Type": "application/json",
            "Accept": "application/json",
        },
    )
    try:
        with http.no_redirect_urlopen(req, timeout=timeout) as resp:
            return 200 <= int(resp.status) < 300
    except Exception:
        logger.warning("Langfuse logging request failed or redirected; skipped.")
        return False


def ensure_dataset(name: str = RESEARCH_DATASET_NAME, description: str = "") -> bool:
    if name in _ENSURED_DATASETS:
        return True
    body: dict[str, Any] = {"name": name}
    if description:
        body["description"] = description
    ok = _post("/api/public/v2/datasets", body)
    if ok:
        _ENSURED_DATASETS.add(name)
    return ok


def log_trace_and_score(
    name: str,
    metadata: dict[str, Any],
    *,
    score_name: str | None = None,
    score_value: float | None = None,
    tags: list[str] | None = None,
    trace_id: str | None = None,
) -> str | None:
    if not is_configured():
        return None
    tid = trace_id or f"silo-{uuid.uuid4().hex[:20]}"
    ts = _utc_now()
    events: list[dict[str, Any]] = [
        {
            "id": str(uuid.uuid4()),
            "type": "trace-create",
            "timestamp": ts,
            "body": {
                "id": tid,
                "timestamp": ts,
                "name": name,
                "metadata": metadata,
                "tags": list(tags or ["search_silo"]),
                "userId": "search-silo",
            },
        }
    ]
    _post("/api/public/ingestion", {"batch": events})
    if score_name is not None and score_value is not None:
        safe_score = _safe_finite_float(score_value)
        if safe_score is not None:
            _post(
                "/api/public/scores",
                {"traceId": tid, "name": score_name, "value": safe_score},
            )
    return tid


def record_exported_brief(
    own_domain: str,
    keyword: str,
    brief: dict[str, Any],
    *,
    brief_path: str,
    brief_sha256: str,
    gcs_uploaded: bool,
) -> bool:
    if not is_configured():
        return False
    brief_dict = brief if isinstance(brief, dict) else {}
    raw_sha = brief_sha256 if isinstance(brief_sha256, str) else ""
    completeness = brief_dict.get("data_completeness") or {}
    comp_ratio = (
        sum(1 for v in completeness.values() if bool(v)) / max(1, len(completeness))
        if isinstance(completeness, dict)
        else 0.0
    )
    tid = f"silo-brief-{hashlib.sha1(f'{own_domain}:{keyword}:{raw_sha}'.encode('utf-8')).hexdigest()[:20]}"
    log_trace_and_score(
        "search_silo.export_brief",
        {
            "own_domain": own_domain,
            "keyword": keyword,
            "country": brief_dict.get("country"),
            "research_brief_path": brief_path,
            "research_brief_sha256": raw_sha,
            "gcs_uploaded": gcs_uploaded,
            "data_completeness": completeness,
            "missing_data": brief_dict.get("missing_data"),
        },
        score_name="brief_completeness_ratio",
        score_value=round(comp_ratio, 4),
        tags=["search_silo", "research_brief", f"domain:{own_domain}"],
        trace_id=tid,
    )
    ensure_dataset(
        RESEARCH_DATASET_NAME,
        description="Search-Silo live SERP, competitor page audit, AI citation, and canonical research brief dataset.",
    )
    competitors = brief_dict.get("competitors")
    comp_count = len(competitors) if isinstance(competitors, list) else 0
    return _post(
        "/api/public/dataset-items",
        {
            "id": f"silo-rb-{raw_sha[:24]}",
            "datasetName": RESEARCH_DATASET_NAME,
            "sourceTraceId": tid,
            "input": {
                "own_domain": own_domain,
                "keyword": keyword,
                "country": brief_dict.get("country"),
                "research_brief_path": brief_path,
                "research_brief_sha256": raw_sha,
            },
            "expectedOutput": {
                "data_completeness": completeness,
                "missing_data": brief_dict.get("missing_data"),
                "benchmark": brief_dict.get("benchmark"),
                "gaps": brief_dict.get("gaps"),
                "competitors_count": comp_count,
                "ai_citations": brief_dict.get("ai_citations"),
            },
            "metadata": {
                "source": "search_silo_export_briefs",
                "gcs_uploaded": gcs_uploaded,
                "schema_version": brief_dict.get("schema_version"),
            },
        },
    )
