"""Python 3.12 timezone-aware UTC timestamp sweep tests — Wave 4 (TASK-180).

Covers 8 `src/` subpackage modules:
- `src/db/models.py`
- `src/utils/helpers.py`
- `src/utils/webhook_handler.py`
- `src/recovery/error_aggregator.py`
- `src/recovery/dead_letter_queue.py`
- `src/competitor/models.py`
- `src/backlinks/analyzer.py`
- `src/webhooks/manager.py`

Verifies both AST zero-`.utcnow`/`.utcfromtimestamp` compliance and runtime
timezone-aware UTC behavior cleanly under `-W error::DeprecationWarning`.
Zero GCP, zero external network, zero paid APIs.
"""

from __future__ import annotations

import ast
import importlib.util
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

REPO_ROOT = Path(__file__).resolve().parents[1]


def _load_file_module(mod_name: str, rel_path: str) -> Any:
    """Load a module directly by file path (avoiding unrelated package __init__ re-exports)."""
    path = REPO_ROOT / rel_path
    spec = importlib.util.spec_from_file_location(mod_name, path)
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod

SWEPT_MODULES = (
    "src/db/models.py",
    "src/utils/helpers.py",
    "src/utils/webhook_handler.py",
    "src/recovery/error_aggregator.py",
    "src/recovery/dead_letter_queue.py",
    "src/competitor/models.py",
    "src/backlinks/analyzer.py",
    "src/webhooks/manager.py",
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


def test_db_models_utc_default_and_sqlite_insert() -> None:
    from src.db.models import AuditLog, Base, BatchJob, _utc_now

    assert _utc_now().tzinfo is timezone.utc

    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    SessionLocal = sessionmaker(bind=engine)
    with SessionLocal() as session:
        job = BatchJob(status="pending", total_rows=1)
        log = AuditLog(event_type="utc_check", event_source="wave4_test")
        session.add_all([job, log])
        session.flush()
        assert job.created_at is not None
        assert job.updated_at is not None
        assert log.created_at is not None


def test_utils_helpers_and_webhook_handler_utc_aware() -> None:
    from src.utils.helpers import format_timestamp
    from src.utils.webhook_handler import WebhookHandler

    formatted = format_timestamp()
    assert formatted.endswith("Z")
    _parse_aware_iso(formatted)

    handler = WebhookHandler(secret="test-secret")
    handler._mark_processed("evt-utc-1")
    stored = handler._idempotency_store["evt-utc-1"]
    _parse_aware_iso(stored["processed_at"])


def test_recovery_error_aggregator_handles_aware_and_legacy_naive_entries(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(tmp_path)
    mod = _load_file_module("_wave4_error_aggregator", "src/recovery/error_aggregator.py")
    ErrorAggregator = mod.ErrorAggregator

    agg = ErrorAggregator(time_window_minutes=60)
    # Mix a legacy naive ISO entry with a newly recorded UTC-aware entry
    agg._errors.append(
        {
            "timestamp": datetime.now(timezone.utc).replace(tzinfo=None).isoformat(),
            "error_type": "ValueError",
            "error_message": "legacy naive",
            "source": "legacy",
            "error_code": "ValueError",
        }
    )
    agg.record_error(ValueError("aware error"), source="wave4")

    stats = agg.get_error_stats()
    assert stats["total_errors"] == 2
    _parse_aware_iso(stats["timestamp"])

    top = agg.get_top_errors(limit=5)
    assert len(top) == 1
    assert top[0]["count"] == 2

    trend = agg.get_error_trend("ValueError", hours=24)
    assert sum(bucket["count"] for bucket in trend) == 2

    agg._cleanup_old_entries()
    assert len(agg._errors) == 2


def test_recovery_dead_letter_queue_utc_aware_and_naive_since_compat() -> None:
    mod = _load_file_module("_wave4_dead_letter_queue", "src/recovery/dead_letter_queue.py")
    DeadLetterQueue = mod.DeadLetterQueue

    dlq = DeadLetterQueue()
    entry_id = dlq.enqueue("task-1", "boom", {"k": "v"}, error_type="RuntimeError")
    entry = dlq.get_entry(entry_id)
    assert entry is not None
    assert entry.created_at.tzinfo is timezone.utc

    assert dlq.reprocess(entry_id) is True
    assert entry.last_retry_at is not None
    assert entry.last_retry_at.tzinfo is timezone.utc

    # Search must accept both UTC-aware and legacy naive `since` datetimes cleanly
    aware_past = datetime.now(timezone.utc) - timedelta(minutes=5)
    naive_past = aware_past.replace(tzinfo=None)
    assert len(dlq.search(since=aware_past)) == 1
    assert len(dlq.search(since=naive_past)) == 1
    assert dlq.purge(older_than_days=1) == 0


def test_competitor_models_defaults_are_utc_aware() -> None:
    mod = _load_file_module("_wave4_competitor_models", "src/competitor/models.py")
    BacklinkProfile = mod.BacklinkProfile
    CompetitorProfile = mod.CompetitorProfile
    ContentGapOpportunity = mod.ContentGapOpportunity
    KeywordPosition = mod.KeywordPosition
    RankingChangeEvent = mod.RankingChangeEvent

    profile = CompetitorProfile(domain="example.com")
    assert profile.first_seen.tzinfo is timezone.utc
    assert profile.last_updated.tzinfo is timezone.utc

    pos = KeywordPosition(domain="example.com", keyword="seo", position=3)
    assert pos.timestamp.tzinfo is timezone.utc

    evt = RankingChangeEvent(domain="example.com", keyword="seo", old_position=8, new_position=2)
    assert evt.change_date.tzinfo is timezone.utc

    gap = ContentGapOpportunity(competitor_domain="rival.com", keyword="geo", competitor_position=2)
    assert gap.created_at.tzinfo is timezone.utc

    bl = BacklinkProfile(domain="example.com")
    assert bl.timestamp.tzinfo is timezone.utc


def test_backlinks_analyzer_utc_aware_and_velocity_mixed_tz() -> None:
    from src.backlinks.analyzer import Backlink, BacklinkAnalyzer

    analyzer = BacklinkAnalyzer()
    b_aware = Backlink(
        source_url="https://ref1.example/post",
        target_url="https://ours.example/guide",
        anchor_text="guide",
    )
    assert b_aware.first_seen.tzinfo is timezone.utc
    assert b_aware.last_checked.tzinfo is timezone.utc

    b_naive = Backlink(
        source_url="https://ref2.example/post",
        target_url="https://ours.example/guide",
        anchor_text="legacy",
        first_seen=datetime.now(timezone.utc).replace(tzinfo=None),
    )
    analyzer.add_backlink(b_aware)
    analyzer.add_backlink(b_naive)

    vel = analyzer.get_link_velocity(days=30)
    assert sum(vel.values()) == 2


def test_webhooks_manager_dataclasses_emit_utc_aware_iso() -> None:
    from src.webhooks.manager import DeliveryResult, WebhookManager

    mgr = WebhookManager()
    sub_id = mgr.subscribe("https://hooks.example.invalid/cb", ["job.completed"], secret="s3cr3t")
    sub = mgr._subscriptions[sub_id]
    _parse_aware_iso(sub.created_at)

    res = DeliveryResult(
        subscription_id=sub_id,
        url=sub.url,
        event_type="job.completed",
        success=True,
        status_code=200,
    )
    _parse_aware_iso(res.timestamp)
