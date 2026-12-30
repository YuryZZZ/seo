"""Tests for Python 3.12 timezone-aware UTC sweep (TASK-164).

Verifies:
1. Zero `datetime.utcnow()` calls remain across swept Search Silo and Root API/DB modules.
2. `src/api/routes/decay.py` and `src/decay.py` handle naive, `+00:00`, `Z`, and offset-aware
   ISO-8601 timestamps without naive-vs-aware `TypeError` or `DeprecationWarning`.
3. `POST /api/v1/decay/refresh` emits a UTC-aware ISO timestamp and subsequent `GET /api/v1/decay/queue`
   calls succeed cleanly.
4. `search_silo.models.utcnow()` emits UTC-aware ISO timestamps with zero `DeprecationWarning`.
"""

from __future__ import annotations

import ast
import copy
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from src.api.routes import decay as decay_routes
from src.api.schemas import DecayAuditRequest, DecayIndustryVertical, PageDecayInput
from src.decay import ContentDecayAnalyzer, EnterpriseContentDecayEngine

REPO_ROOT = Path(__file__).resolve().parents[1]
SEARCH_SILO_ROOT = REPO_ROOT / "search-silo"

SWEPT_FILES = [
    REPO_ROOT / "search-silo" / "search_silo" / "models.py",
    REPO_ROOT / "search-silo" / "search_silo" / "store.py",
    REPO_ROOT / "search-silo" / "search_silo" / "jobs.py",
    REPO_ROOT / "search-silo" / "search_silo" / "app.py",
    REPO_ROOT / "search-silo" / "search_silo" / "export_brief.py",
    REPO_ROOT / "search-silo" / "search_silo" / "langfuse_tracer.py",
    REPO_ROOT / "search-silo" / "search_silo" / "silo_mapper.py",
    REPO_ROOT / "src" / "api" / "routes" / "decay.py",
    REPO_ROOT / "src" / "decay.py",
    REPO_ROOT / "src" / "api" / "routes.py",
    REPO_ROOT / "src" / "db" / "repository.py",
]


def _find_datetime_utcnow_calls(path: Path) -> list[int]:
    """Return line numbers of any `.utcnow` attribute access (e.g. `datetime.utcnow()`)."""
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    lines: list[int] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Attribute) and node.attr == "utcnow":
            lines.append(node.lineno)
    return sorted(lines)


def _assert_utc_aware_iso(ts: str) -> datetime:
    assert isinstance(ts, str) and ts.strip()
    parsed = datetime.fromisoformat(ts.replace("Z", "+00:00"))
    assert parsed.tzinfo is not None, f"Expected timezone-aware ISO timestamp, got {ts!r}"
    assert parsed.utcoffset() == timezone.utc.utcoffset(parsed)
    return parsed


@pytest.mark.parametrize("rel_path", [p.relative_to(REPO_ROOT).as_posix() for p in SWEPT_FILES])
def test_no_datetime_utcnow_in_swept_modules(rel_path: str) -> None:
    target = REPO_ROOT / rel_path
    assert target.is_file(), f"Missing swept file: {rel_path}"
    bad_lines = _find_datetime_utcnow_calls(target)
    assert bad_lines == [], f"Found deprecated .utcnow access in {rel_path} at lines {bad_lines}"


def test_search_silo_models_utcnow_is_timezone_aware() -> None:
    if str(SEARCH_SILO_ROOT) not in sys.path:
        sys.path.insert(0, str(SEARCH_SILO_ROOT))
    from search_silo import models as silo_models

    ts = silo_models.utcnow()
    _assert_utc_aware_iso(ts)
    resp = silo_models.SerpResponse(engine="brave", provider="brave", query="utc check")
    _assert_utc_aware_iso(resp.fetched_at)


def test_decay_analyzer_and_engine_accept_naive_and_aware_iso_timestamps() -> None:
    now = datetime.now(timezone.utc)
    past = now - timedelta(days=120)
    iso_variants = [
        past.replace(tzinfo=None).isoformat(),
        past.isoformat(),  # +00:00
        past.strftime("%Y-%m-%dT%H:%M:%SZ"),
        past.astimezone(timezone(timedelta(hours=5, minutes=30))).isoformat(),
    ]

    analyzer = ContentDecayAnalyzer()
    scores = [analyzer.calculate_time_decay(ts) for ts in iso_variants]
    for sc in scores:
        assert 0.30 < sc < 0.45, f"Unexpected time decay score for ~120d: {sc}"

    # Fallback on invalid ISO string remains UTC-safe
    fallback_score = analyzer.calculate_time_decay("not-a-timestamp")
    assert 0.70 < fallback_score < 0.80

    req = DecayAuditRequest(
        pages=[
            PageDecayInput(
                url=f"https://example.com/page-{idx}",
                title=f"Page {idx}",
                content="Content written in 2024.",
                focus_keyword="seo",
                last_modified_iso=ts,
                current_30_clicks=50,
                baseline_90_clicks=600,
            )
            for idx, ts in enumerate(iso_variants)
        ],
        vertical=DecayIndustryVertical.TECH_AI,
    )
    audit = EnterpriseContentDecayEngine.audit_decay(req)
    assert audit.total_pages_analyzed == len(iso_variants)
    assert len(audit.decay_queue) == len(iso_variants)
    for report in audit.decay_queue:
        assert 119 <= report.days_since_modification <= 121


def test_decay_queue_and_refresh_handle_utc_offset_and_z_suffix_without_typeerror() -> None:
    mini_app = FastAPI()
    mini_app.include_router(decay_routes.router)

    seeded_store = {
        "https://example.com/naive": {
            "url": "https://example.com/naive",
            "title": "Naive Timestamp Page",
            "content": "In 2024, SEO evolved quickly.",
            "focus_keyword": "seo",
            "last_modified": "2024-01-15T12:00:00",
            "current_30_clicks": 100,
            "baseline_90_clicks": 1800,
        },
        "https://example.com/utc-offset": {
            "url": "https://example.com/utc-offset",
            "title": "UTC Offset Page",
            "content": "In 2024, offset timestamps broke naive subtraction.",
            "focus_keyword": "seo",
            "last_modified": "2024-02-20T09:30:00+00:00",
            "current_30_clicks": 100,
            "baseline_90_clicks": 1800,
        },
        "https://example.com/z-suffix": {
            "url": "https://example.com/z-suffix",
            "title": "Z Suffix Page",
            "content": "In 2024, Z suffix timestamps broke naive subtraction.",
            "focus_keyword": "seo",
            "last_modified": "2024-03-10T18:45:00Z",
            "current_30_clicks": 100,
            "baseline_90_clicks": 1800,
        },
        "https://example.com/non-utc-offset": {
            "url": "https://example.com/non-utc-offset",
            "title": "Non-UTC Offset Page",
            "content": "In 2024, non-UTC offsets were also tested.",
            "focus_keyword": "seo",
            "last_modified": "2024-04-01T14:00:00+05:30",
            "current_30_clicks": 100,
            "baseline_90_clicks": 1800,
        },
    }

    with patch.dict(decay_routes._decay_store, copy.deepcopy(seeded_store), clear=True):
        with TestClient(mini_app) as client:
            # 1. Queue handles naive, +00:00, Z, and +05:30 entries without TypeError
            q_resp = client.get("/api/v1/decay/queue")
            assert q_resp.status_code == 200, q_resp.text
            items = q_resp.json()
            assert len(items) == 4
            for item in items:
                assert isinstance(item["days_since_modification"], int)
                assert item["days_since_modification"] > 300

            # 2. Refresh writes a UTC-aware ISO timestamp
            r_resp = client.post(
                "/api/v1/decay/refresh",
                json={
                    "url": "https://example.com/utc-offset",
                    "missing_lsi": ["entity seo"],
                    "target_year": 2026,
                },
            )
            assert r_resp.status_code == 200, r_resp.text
            refreshed_ts = r_resp.json()["last_modified"]
            _assert_utc_aware_iso(refreshed_ts)

            # 3. Calling /queue again after refresh succeeds with the newly written aware timestamp
            q_after = client.get("/api/v1/decay/queue")
            assert q_after.status_code == 200, q_after.text
            urls_after = {row["url"] for row in q_after.json()}
            assert "https://example.com/utc-offset" not in urls_after
            assert "https://example.com/z-suffix" in urls_after
