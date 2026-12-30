"""Python 3.12 timezone-aware UTC timestamp sweep tests — Wave 3 (TASK-175).

Covers top-level `src/*.py` modules:
- `src/ab_testing.py`
- `src/base_automator.py`
- `src/content_gap_analyzer.py`
- `src/database.py`
- `src/document_analyzer.py`
- `src/exceptions.py`
- `src/security.py`
- `src/technical_seo_auditor.py`

Verifies both AST zero-`.utcnow`/`.utcfromtimestamp` compliance and runtime
timezone-aware UTC behavior cleanly under `-W error::DeprecationWarning`.
Zero GCP, zero external network, zero paid APIs.
"""

from __future__ import annotations

import ast
import importlib.util
import json
import sys
import types
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Dict

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]

SWEPT_MODULES = (
    "src/ab_testing.py",
    "src/base_automator.py",
    "src/content_gap_analyzer.py",
    "src/database.py",
    "src/document_analyzer.py",
    "src/exceptions.py",
    "src/security.py",
    "src/technical_seo_auditor.py",
)


def _parse_aware_iso(raw: str) -> datetime:
    dt = datetime.fromisoformat(raw.replace("Z", "+00:00"))
    assert dt.tzinfo is not None, f"Expected timezone-aware ISO timestamp, got {raw!r}"
    assert dt.utcoffset() == timedelta(0)
    return dt


@pytest.mark.parametrize("rel_path", SWEPT_MODULES)
def test_ast_zero_utcnow_or_utcfromtimestamp_calls(rel_path: str) -> None:
    src = (REPO_ROOT / rel_path).read_text(encoding="utf-8-sig")
    tree = ast.parse(src, filename=rel_path)
    forbidden: list[tuple[int, str]] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Attribute) and node.attr in ("utcnow", "utcfromtimestamp"):
            forbidden.append((getattr(node, "lineno", 0), node.attr))
    assert forbidden == [], f"{rel_path} still references deprecated UTC APIs: {forbidden}"


def test_ab_testing_emits_utc_aware_start_and_end_dates() -> None:
    from src.ab_testing import RollbackMechanism, SEOTestCase

    tc = SEOTestCase(
        test_id="ab-utc-1",
        url_pattern="/guides/*",
        variant_a_title="Title A",
        variant_b_title="Title B",
        variant_a_meta="Meta A",
        variant_b_meta="Meta B",
    )
    _parse_aware_iso(tc.start_date)

    # Trigger statistically significant rollback so end_date is set
    tc.update_metrics(impressions_a=10000, clicks_a=1000, impressions_b=10000, clicks_b=500)
    engine = RollbackMechanism(rollback_threshold=-0.10)
    outcome = engine.evaluate_test(tc)
    assert outcome["rollback_triggered"] is True
    assert tc.end_date is not None
    _parse_aware_iso(tc.end_date)


def test_base_automator_and_row_payload_template_use_utc_aware_timestamps(capsys: pytest.CaptureFixture[str]) -> None:
    from src.base_automator import BaseAutomator, RowPayloadTemplate

    class _DummyAutomator(BaseAutomator):
        def process(self, payload: Dict[str, Any]) -> Dict[str, Any]:
            return payload

        def validate(self, payload: Dict[str, Any]) -> bool:
            return True

    auto = _DummyAutomator({"mode": "local"})
    assert auto.created_at.tzinfo is timezone.utc
    meta = auto.get_metadata()
    _parse_aware_iso(meta["created_at"])

    auto.log("utc check")
    captured = capsys.readouterr().out
    assert "[_Dummy]" in captured

    empty = RowPayloadTemplate.create_empty()
    _parse_aware_iso(empty["created_at"])
    _parse_aware_iso(empty["updated_at"])


def test_content_gap_analyzer_report_timestamp_is_utc_aware() -> None:
    from src.content_gap_analyzer import ContentGapAnalyzer

    report = ContentGapAnalyzer().get_content_gap_report("enterprise seo")
    _parse_aware_iso(report["timestamp"])


def test_database_utc_default_helper_and_sqlite_insert() -> None:
    from src.database import ContentModel, DatabaseManager, _utc_now

    now_val = _utc_now()
    assert now_val.tzinfo is timezone.utc

    db = DatabaseManager(db_url="sqlite:///:memory:")
    db.init_db()
    with db.get_session() as session:
        row = ContentModel(post_id="utc-post-1", post_title="UTC Test", focus_keyword="utc", raw_payload={})
        session.add(row)
        session.flush()
        assert row.created_at is not None
        assert row.updated_at is not None


def test_document_analyzer_dataclass_timestamp_is_utc_aware() -> None:
    from src.document_analyzer import DocumentAnalysis

    doc = DocumentAnalysis(
        file_name="sample.md",
        total_words=100,
        summary="Summary",
        entities=[],
        topics=["seo"],
        citation_blocks=[],
        information_gain="high",
    )
    _parse_aware_iso(doc.timestamp)


def test_exceptions_format_error_for_logging_timestamp_is_utc_aware() -> None:
    from src.exceptions import format_error_for_logging

    formatted = format_error_for_logging(ValueError("bad input"))
    assert formatted["error_type"] == "ValueError"
    _parse_aware_iso(formatted["timestamp"])


def _load_src_security_file() -> Any:
    """Load top-level `src/security.py` directly (shadowed by `src/security/` package)."""
    sec_path = REPO_ROOT / "src" / "security.py"
    stub_pkg_name = "_src_security_test_pkg"
    stub_pkg = types.ModuleType(stub_pkg_name)
    stub_pkg.__path__ = [str(REPO_ROOT / "src")]  # type: ignore[attr-defined]
    stub_errors = types.ModuleType(f"{stub_pkg_name}.errors")

    class _SecurityError(Exception):
        pass

    stub_errors.SecurityError = _SecurityError  # type: ignore[attr-defined]
    spec = importlib.util.spec_from_file_location(f"{stub_pkg_name}.security", sec_path)
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    mod.__package__ = stub_pkg_name
    prev_pkg = sys.modules.get(stub_pkg_name)
    prev_err = sys.modules.get(f"{stub_pkg_name}.errors")
    sys.modules[stub_pkg_name] = stub_pkg
    sys.modules[f"{stub_pkg_name}.errors"] = stub_errors
    try:
        spec.loader.exec_module(mod)
        return mod
    finally:
        if prev_pkg is None:
            sys.modules.pop(stub_pkg_name, None)
        else:
            sys.modules[stub_pkg_name] = prev_pkg
        if prev_err is None:
            sys.modules.pop(f"{stub_pkg_name}.errors", None)
        else:
            sys.modules[f"{stub_pkg_name}.errors"] = prev_err


def test_security_request_signer_and_audit_logger_utc_aware(tmp_path: Path) -> None:
    sec_mod = _load_src_security_file()
    AuditLogger = sec_mod.AuditLogger
    RequestSigner = sec_mod.RequestSigner

    signer_client = RequestSigner("shared-test-secret-key")
    signer_server = RequestSigner("shared-test-secret-key")

    hdrs = signer_client.sign_request("POST", "/api/v1/test", {"k": "v"})
    ts = hdrs["X-Timestamp"]
    assert ts.endswith("Z")
    assert "+00:00Z" not in ts
    _parse_aware_iso(ts)

    # Round-trip verification must succeed (previously raised naive-vs-aware TypeError)
    assert signer_server.verify_signature(
        method="POST",
        path="/api/v1/test",
        body={"k": "v"},
        signature=hdrs["X-Signature"],
        timestamp=ts,
        nonce=hdrs["X-Nonce"],
    ) is True

    # Stale timestamp must be rejected cleanly without raising
    old_ts = (datetime.now(timezone.utc) - timedelta(seconds=600)).isoformat().replace("+00:00", "Z")
    assert signer_server.verify_signature(
        method="POST",
        path="/api/v1/test",
        body={"k": "v"},
        signature=hdrs["X-Signature"],
        timestamp=old_ts,
        nonce="fresh-nonce-stale-ts",
        max_age_seconds=300,
    ) is False

    # _clean_old_nonces must tolerate both aware and legacy naive stored timestamps
    signer_client._nonces["old-aware"] = datetime.now(timezone.utc) - timedelta(minutes=30)
    signer_client._nonces["old-naive"] = datetime(2020, 1, 1, 0, 0, 0)
    signer_client._clean_old_nonces(max_age_minutes=10)
    assert "old-aware" not in signer_client._nonces
    assert "old-naive" not in signer_client._nonces

    log_file = tmp_path / "audit.jsonl"
    audit_logger = AuditLogger(log_file=str(log_file))
    audit_logger.log_security_event("auth", 'Attempt with api_key="secret123"', user="tester")
    record = json.loads(log_file.read_text(encoding="utf-8").strip())
    assert record["timestamp"].endswith("Z")
    assert "+00:00Z" not in record["timestamp"]
    _parse_aware_iso(record["timestamp"])
    assert "secret123" not in record["message"]


def test_technical_seo_auditor_report_timestamp_is_utc_aware() -> None:
    from src.technical_seo_auditor import AuditResult, TechnicalSEOAuditor

    auditor = TechnicalSEOAuditor("https://example.com")
    auditor.crawled_pages["https://example.com/"] = AuditResult(
        url="https://example.com/",
        status_code=200,
        title="Home",
        meta_description="Desc",
        h1_tags=["Welcome"],
    )
    report = auditor.generate_audit_report()
    _parse_aware_iso(report["audit_timestamp"])
