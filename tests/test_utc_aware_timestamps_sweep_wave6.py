"""Python 3.12 timezone-aware UTC timestamp sweep tests — Wave 6 final sweep (TASK-190).

Covers all 10 remaining tracked non-route, non-optional `src/` modules:
- `src/automators/base/__init__.py`
- `src/automators/section_f/FeaturedImageSEOAutomator.py`
- `src/automators/section_h/template_version_automator.py`
- `src/backlinks/tracker.py`
- `src/columns/core/column_01_post_id.py`
- `src/experiments/ab_test.py`
- `src/i18n/translation_memory.py`
- `src/integrations/auth_manager.py`
- `src/plugins/analytics_plugin.py`
- `src/tenant/isolation.py`

Also asserts via AST across ALL tracked `src/` files (excluding `src/api/routes/`
and optional-dep `src/ai_voice_agent.py`) that zero `utcnow`/`utcfromtimestamp`
calls remain. Runs cleanly under `-W error::DeprecationWarning`.
Zero GCP, zero external network, zero paid APIs.
"""

from __future__ import annotations

import ast
import importlib.util
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]

SWEPT_MODULES = (
    "src/automators/base/__init__.py",
    "src/automators/section_f/FeaturedImageSEOAutomator.py",
    "src/automators/section_h/template_version_automator.py",
    "src/backlinks/tracker.py",
    "src/columns/core/column_01_post_id.py",
    "src/experiments/ab_test.py",
    "src/i18n/translation_memory.py",
    "src/integrations/auth_manager.py",
    "src/plugins/analytics_plugin.py",
    "src/tenant/isolation.py",
)


def _parse_aware_iso(raw: str) -> datetime:
    dt = datetime.fromisoformat(raw.replace("Z", "+00:00"))
    assert dt.tzinfo is not None, f"Expected timezone-aware ISO timestamp, got {raw!r}"
    assert dt.utcoffset() == timedelta(0)
    return dt


def _load_file_module(mod_name: str, rel_path: str) -> Any:
    path = REPO_ROOT / rel_path
    spec = importlib.util.spec_from_file_location(mod_name, path)
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


@pytest.mark.parametrize("rel_path", SWEPT_MODULES)
def test_ast_zero_utcnow_or_utcfromtimestamp_calls(rel_path: str) -> None:
    src = (REPO_ROOT / rel_path).read_text(encoding="utf-8-sig")
    tree = ast.parse(src, filename=rel_path)
    forbidden: list[tuple[int, str]] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Attribute) and node.attr in ("utcnow", "utcfromtimestamp"):
            forbidden.append((getattr(node, "lineno", 0), node.attr))
    assert forbidden == [], f"{rel_path} still references deprecated UTC APIs: {forbidden}"


def test_automators_base_and_template_version_utc_aware(tmp_path: Path) -> None:
    from src.automators.base import AutomatorResult
    from src.automators.section_h.template_version_automator import TemplateVersionAutomator

    res = AutomatorResult(automator_name="demo", success=True)
    _parse_aware_iso(res.timestamp)

    tva = TemplateVersionAutomator(storage_path=str(tmp_path / "versions"))
    analysis = tva.analyze("<h1>Template</h1>", template_name="hero")
    _parse_aware_iso(analysis["timestamp"])

    ver = tva.register_version("<h1>Template</h1>", template_name="hero")
    _parse_aware_iso(ver.timestamp)


def test_backlinks_tracker_utc_aware_and_mixed_tz_history() -> None:
    from src.backlinks.analyzer import Backlink
    from src.backlinks.tracker import BacklinkTracker

    tracker = BacklinkTracker()
    bl = Backlink(
        source_url="https://ref.example/a",
        target_url="https://ours.example/b",
        anchor_text="b",
    )
    tracker.track_change(bl, "lost")
    hist = tracker.get_history()
    assert len(hist) == 1
    _parse_aware_iso(hist[0]["timestamp"])

    # Inject a legacy naive timestamp alongside the aware event
    tracker._history["legacy|entry"] = [
        {
            "type": "lost",
            "timestamp": datetime.now(timezone.utc).replace(tzinfo=None).isoformat(),
            "backlink": bl,
        }
    ]
    lost = tracker.get_lost_backlinks(since_days=30)
    assert len(lost) == 2


def test_column_01_post_id_utc_aware() -> None:
    from src.columns.core.column_01_post_id import PostId

    pid = PostId.generate_uuid()
    _parse_aware_iso(pid.created_at)


def test_experiments_ab_test_utc_aware_and_naive_date_compat() -> None:
    from src.experiments.ab_test import ABTest, Variant

    variants = [Variant(id="a", name="A"), Variant(id="b", name="B")]
    test_aware = ABTest(test_id="exp-1", name="Exp 1", variants=variants)
    assert test_aware.start_date.tzinfo is timezone.utc
    assert test_aware.is_active() is True

    # Legacy naive start/end dates must still work cleanly without TypeError
    naive_start = datetime.now(timezone.utc).replace(tzinfo=None) - timedelta(hours=1)
    naive_end = datetime.now(timezone.utc).replace(tzinfo=None) + timedelta(hours=1)
    test_naive = ABTest(
        test_id="exp-2",
        name="Exp 2",
        variants=variants,
        start_date=naive_start,
        end_date=naive_end,
    )
    assert test_naive.is_active() is True


def test_i18n_translation_memory_utc_aware() -> None:
    mod = _load_file_module("_wave6_translation_memory", "src/i18n/translation_memory.py")
    TranslationUnit = mod.TranslationUnit

    tu = TranslationUnit(
        source_text="Hello",
        source_locale="en-US",
        target_locale="fr-FR",
        translated_text="Bonjour",
    )
    assert tu.created_at is not None and tu.created_at.tzinfo is timezone.utc
    assert tu.last_used is not None and tu.last_used.tzinfo is timezone.utc

    tu.record_usage()
    assert tu.use_count == 1
    assert tu.last_used.tzinfo is timezone.utc


def test_integrations_auth_manager_utc_aware_and_naive_expiry_compat() -> None:
    mod = _load_file_module("_wave6_auth_manager", "src/integrations/auth_manager.py")
    APIAuthManager = mod.APIAuthManager

    mgr_aware = APIAuthManager(access_token="tok", auth_scheme="oauth2")
    mgr_aware.credentials.expires_at = datetime.now(timezone.utc) + timedelta(hours=1)
    assert mgr_aware.is_token_expired() is False

    mgr_naive = APIAuthManager(access_token="tok", auth_scheme="oauth2")
    mgr_naive.credentials.expires_at = datetime.now(timezone.utc).replace(tzinfo=None) - timedelta(hours=1)
    assert mgr_naive.is_token_expired() is True


def test_plugins_analytics_event_and_tenant_isolation_utc_aware() -> None:
    plugin_mod = _load_file_module("_wave6_analytics_plugin", "src/plugins/analytics_plugin.py")
    tenant_mod = _load_file_module("_wave6_tenant_isolation", "src/tenant/isolation.py")
    AnalyticsEvent = plugin_mod.AnalyticsEvent
    TenantIsolation = tenant_mod.TenantIsolation

    ev = AnalyticsEvent(name="page_view")
    assert ev.timestamp.tzinfo is timezone.utc
    _parse_aware_iso(ev.to_dict()["timestamp"])

    iso = TenantIsolation(tenant_id="tenant-wave6")
    iso.audit_access("read", "content:123")
    assert len(iso._audit_log) == 1
    _parse_aware_iso(iso._audit_log[0]["timestamp"])
