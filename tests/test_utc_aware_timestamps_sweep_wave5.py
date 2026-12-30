"""Python 3.12 timezone-aware UTC timestamp sweep tests — Wave 5 (TASK-185).

Covers 8 `src/` subpackage modules (completely clearing `src/seo_geo_system/`,
`src/monitoring/`, and `src/batch/`):
- `src/seo_geo_system/database.py`
- `src/seo_geo_system/logging_engine.py`
- `src/seo_geo_system/research_engine.py`
- `src/monitoring/metrics.py`
- `src/monitoring/metrics_collector.py`
- `src/monitoring/real_time_monitor.py`
- `src/batch/progress_tracker.py`
- `src/batch/scheduler.py`

Verifies both AST zero-`.utcnow`/`.utcfromtimestamp` compliance and runtime
timezone-aware UTC behavior cleanly under `-W error::DeprecationWarning`.
Zero GCP, zero external network, zero paid APIs.
"""

from __future__ import annotations

import ast
import asyncio
import json
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]

SWEPT_MODULES = (
    "src/seo_geo_system/database.py",
    "src/seo_geo_system/logging_engine.py",
    "src/seo_geo_system/research_engine.py",
    "src/monitoring/metrics.py",
    "src/monitoring/metrics_collector.py",
    "src/monitoring/real_time_monitor.py",
    "src/batch/progress_tracker.py",
    "src/batch/scheduler.py",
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


def test_seo_geo_system_database_and_research_engine_utc_aware(tmp_path: Path) -> None:
    from src.seo_geo_system.database import ContentPiece, Keyword, SEOGEDatabase, Service, Topic
    from src.seo_geo_system.research_engine import KeywordResearcher, ResearchConfig

    db_path = tmp_path / "seo_geo.db"
    db = SEOGEDatabase(db_path=str(db_path))

    db.add_keyword(Keyword(keyword_id="kw-1", keyword="local seo"))
    db.add_topic(Topic("top-1", "Local SEO"))
    db.add_service(Service(service_id="svc-1", service_name="Audit"))
    db.add_content(ContentPiece(content_id="cnt-1", title="Guide", content_type="blog"))

    export_file = tmp_path / "export.json"
    db.export_to_json(str(export_file))
    exported = json.loads(export_file.read_text(encoding="utf-8"))
    _parse_aware_iso(exported["export_date"])

    researcher = KeywordResearcher(db=db, config=ResearchConfig(max_keywords_per_topic=2))
    kw_obj = researcher.add_seed_keyword("technical seo")
    _parse_aware_iso(kw_obj.created_at)


def test_seo_geo_system_logging_engine_utc_aware(tmp_path: Path) -> None:
    from src.seo_geo_system.logging_engine import LogCategory, LoggingEngine, LogLevel

    log_db = tmp_path / "logs.db"
    log_dir = tmp_path / "logs_out"
    eng = LoggingEngine(db_path=str(log_db), log_dir=str(log_dir))
    log_id = eng.log(
        level=LogLevel.INFO,
        category=LogCategory.SYSTEM,
        message="Testing UTC-aware log entry",
    )
    assert log_id

    export_file = tmp_path / "log_export.json"
    assert eng.export_logs(str(export_file)) is True
    data = json.loads(export_file.read_text(encoding="utf-8"))
    _parse_aware_iso(data["export_date"])


def test_monitoring_metrics_collector_and_realtime_monitor_utc_aware() -> None:
    from src.monitoring.metrics import MetricValue
    from src.monitoring.metrics_collector import Metric, MetricsCollector
    from src.monitoring.real_time_monitor import Alert, RealTimeMonitor

    mv = MetricValue(value=42.0)
    assert mv.timestamp.tzinfo is timezone.utc

    m = Metric(name="latency_ms", value=12.5)
    assert m.timestamp.tzinfo is timezone.utc

    mc = MetricsCollector()
    mc.record("requests", 1.0)
    recorded = mc.get_metrics("requests")
    assert len(recorded) == 1
    assert recorded[0].timestamp.tzinfo is timezone.utc

    alert = Alert(alert_id="a-1", alert_type="cpu", severity="info", message="ok")
    assert alert.timestamp.tzinfo is timezone.utc

    events: list[dict] = []
    mon = RealTimeMonitor(metrics_collector=mc)
    mon.subscribe(events.append)
    mon.emit("heartbeat", {"ok": True})
    assert len(events) == 1
    _parse_aware_iso(events[0]["timestamp"])


def test_batch_progress_tracker_and_scheduler_utc_aware() -> None:
    from src.batch.progress_tracker import ProgressTracker
    from src.batch.scheduler import ScheduledJob, Scheduler

    tracker = ProgressTracker()
    tracker.start(total=4)
    assert tracker.start_time is not None
    assert tracker.start_time.tzinfo is timezone.utc

    tracker.update({"status": "completed"})
    est = tracker.get_estimates()
    assert est["elapsed"] >= 0
    assert est["remaining"] == 3

    # Also tolerate legacy naive start_time without TypeError
    tracker.start_time = datetime.now(timezone.utc).replace(tzinfo=None) - timedelta(seconds=5)
    est_naive = tracker.get_estimates()
    assert est_naive["elapsed"] >= 4.0

    job = ScheduledJob(priority=1, article={"title": "Test"}, job_id="job_1")
    assert job.created_at.tzinfo is timezone.utc

    async def _run_sched() -> ScheduledJob | None:
        sched = Scheduler()
        await sched.add_job({"title": "Queued"}, priority=2)
        return await sched.get_next()

    popped = asyncio.run(_run_sched())
    assert popped is not None
    assert popped.created_at.tzinfo is timezone.utc
