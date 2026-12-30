"""Tests for Root `src/api/` Python 3.12 timezone-aware UTC sweep Wave 2 (TASK-172).

Verifies:
1. Zero `.utcnow` or `.utcfromtimestamp` attribute accesses remain across all
   swept/audited `src/api/` and security middleware modules.
2. `src.api.models.ErrorResponse` emits timezone-aware UTC `datetime` defaults
   with zero `DeprecationWarning`, and `OrchestrateRequest.phases` validation
   remains intact under Pydantic v2.
3. Runtime `health`, `jobs`, and `agents` routes operate cleanly with zero
   `datetime.utcnow()` `DeprecationWarning`s.
"""

from __future__ import annotations

import ast
import warnings
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from src.api.main import app as api_app
from src.api.models import ErrorResponse, OrchestrateRequest

REPO_ROOT = Path(__file__).resolve().parents[1]

SWEPT_WAVE2_FILES = [
    REPO_ROOT / "src" / "api" / "models.py",
    REPO_ROOT / "src" / "api" / "middleware.py",
    REPO_ROOT / "src" / "api" / "config.py",
    REPO_ROOT / "src" / "api" / "main.py",
    REPO_ROOT / "src" / "middleware_security.py",
    REPO_ROOT / "src" / "api" / "routes" / "jobs.py",
    REPO_ROOT / "src" / "api" / "routes" / "health.py",
    REPO_ROOT / "src" / "api" / "routes" / "agents.py",
]


def _find_deprecated_utc_calls(path: Path) -> list[tuple[int, str]]:
    """Return (line, attr) for any `.utcnow` or `.utcfromtimestamp` access."""
    tree = ast.parse(path.read_text(encoding="utf-8-sig"), filename=str(path))
    hits: list[tuple[int, str]] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Attribute) and node.attr in ("utcnow", "utcfromtimestamp"):
            hits.append((node.lineno, node.attr))
    return sorted(hits)


@pytest.mark.parametrize(
    "rel_path", [p.relative_to(REPO_ROOT).as_posix() for p in SWEPT_WAVE2_FILES]
)
def test_no_deprecated_utc_calls_in_wave2_api_modules(rel_path: str) -> None:
    target = REPO_ROOT / rel_path
    assert target.is_file(), f"Missing audited file: {rel_path}"
    hits = _find_deprecated_utc_calls(target)
    assert hits == [], f"Found deprecated UTC call(s) in {rel_path}: {hits}"


def test_error_response_timestamp_is_utc_aware_without_deprecation_warning() -> None:
    before = datetime.now(timezone.utc)
    with warnings.catch_warnings():
        warnings.simplefilter("error", DeprecationWarning)
        err = ErrorResponse(error="validation_failed", detail="bad input", task_id="t-1")
    after = datetime.now(timezone.utc)

    assert err.timestamp.tzinfo is not None
    assert err.timestamp.utcoffset() == timedelta(0)
    assert before <= err.timestamp <= after

    dumped = err.model_dump(mode="json")
    parsed = datetime.fromisoformat(str(dumped["timestamp"]).replace("Z", "+00:00"))
    assert parsed.tzinfo is not None
    assert parsed.utcoffset() == timedelta(0)


def test_orchestrate_request_phases_validator_preserved() -> None:
    ok_none = OrchestrateRequest(raw_input={"keyword": "seo"})
    assert ok_none.phases is None

    ok_bounds = OrchestrateRequest(raw_input={"keyword": "seo"}, phases=[0, 5, 9])
    assert ok_bounds.phases == [0, 5, 9]

    with pytest.raises(ValidationError):
        OrchestrateRequest(raw_input={"keyword": "seo"}, phases=[10])

    with pytest.raises(ValidationError):
        OrchestrateRequest(raw_input={"keyword": "seo"}, phases=[-1])


def test_health_jobs_agents_endpoints_emit_no_deprecation_warnings() -> None:
    client = TestClient(api_app)
    with warnings.catch_warnings():
        warnings.simplefilter("error", DeprecationWarning)
        r_health = client.get("/health")
        r_jobs = client.get("/api/v1/jobs?limit=5&offset=0")
        r_agents = client.get("/api/v1/agents")

    assert r_health.status_code == 200
    assert r_jobs.status_code == 200
    assert r_agents.status_code == 200
