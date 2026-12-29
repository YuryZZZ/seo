"""Tests for MasterAutomationRegistry execution caching and cache endpoints."""

import time
from unittest.mock import patch
import pytest
from fastapi.testclient import TestClient

from src.automation.master_registry import MasterAutomationRegistry, get_master_registry
from src.automation.fields.base_automator import ValidationResult
from src.api.app import app


@pytest.fixture
def clean_registry():
    """Provides a fresh MasterAutomationRegistry with a clear cache."""
    reg = MasterAutomationRegistry()
    reg.clear_cache()
    return reg


@pytest.fixture
def client():
    """FastAPI TestClient fixture."""
    return TestClient(app)


def test_cache_initial_state(clean_registry):
    """Verify initial cache metrics."""
    stats = clean_registry.get_cache_stats()
    assert stats["enabled"] is True
    assert stats["size"] == 0
    assert stats["hits"] == 0
    assert stats["misses"] == 0
    assert stats["total_requests"] == 0
    assert stats["hit_rate"] == 0.0


def test_cache_hit_and_miss(clean_registry):
    """Verify that repeated executions with identical inputs hit the cache."""
    input_data = {"target_url": "https://example.com/test-slug", "keyword": "seo test"}
    context = {"topic": "Search Engine Optimization"}

    # First call - cache miss
    res1 = clean_registry.automate_field("001", input_data, context=context)
    assert isinstance(res1, ValidationResult)
    stats1 = clean_registry.get_cache_stats()
    assert stats1["misses"] == 1
    assert stats1["hits"] == 0
    assert stats1["size"] == 1

    # Second call with same inputs - cache hit
    res2 = clean_registry.automate_field("001", input_data, context=context)
    assert isinstance(res2, ValidationResult)
    assert res2.is_valid == res1.is_valid
    assert res2.value == res1.value
    assert res2.error_message == res1.error_message
    stats2 = clean_registry.get_cache_stats()
    assert stats2["misses"] == 1
    assert stats2["hits"] == 1
    assert stats2["hit_rate"] == 0.5


def test_cache_different_inputs(clean_registry):
    """Verify that different inputs create distinct cache entries."""
    clean_registry.automate_field("001", {"target_url": "https://a.com"})
    clean_registry.automate_field("001", {"target_url": "https://b.com"})

    stats = clean_registry.get_cache_stats()
    assert stats["misses"] == 2
    assert stats["hits"] == 0
    assert stats["size"] == 2


def test_cache_bypass_use_cache_false(clean_registry):
    """Verify use_cache=False bypasses cache lookup and storage."""
    input_data = {"target_url": "https://example.com/bypass"}

    # First call with use_cache=False
    res = clean_registry.automate_field("001", input_data, use_cache=False)
    assert isinstance(res, ValidationResult)
    stats = clean_registry.get_cache_stats()
    assert stats["hits"] == 0
    assert stats["misses"] == 0
    assert stats["size"] == 0


def test_cache_disabled_toggle(clean_registry):
    """Verify disabling cache on registry prevents caching."""
    clean_registry.cache_enabled = False
    clean_registry.automate_field("001", {"target_url": "https://example.com"})

    stats = clean_registry.get_cache_stats()
    assert stats["enabled"] is False
    assert stats["size"] == 0
    assert stats["hits"] == 0
    assert stats["misses"] == 0


def test_cache_clear(clean_registry):
    """Verify clear_cache empties the cache and resets counters."""
    clean_registry.automate_field("001", {"target_url": "https://example.com"})
    clean_registry.automate_field("002", {"target_url": "https://example.com"})
    assert clean_registry.get_cache_stats()["size"] == 2

    cleared = clean_registry.clear_cache()
    assert cleared == 2
    stats = clean_registry.get_cache_stats()
    assert stats["size"] == 0
    assert stats["hits"] == 0
    assert stats["misses"] == 0


def test_cache_batch_all(clean_registry):
    """Verify automate_all populates and utilizes cache."""
    input_data = {"target_url": "https://example.com", "keyword": "batch test"}
    field_subset = ["001", "002", "003"]

    # First batch execution
    res_batch1 = clean_registry.automate_all(input_data, field_ids=field_subset)
    assert len(res_batch1) == 3
    stats1 = clean_registry.get_cache_stats()
    assert stats1["misses"] == 3
    assert stats1["hits"] == 0

    # Second batch execution with same inputs - should all hit cache
    res_batch2 = clean_registry.automate_all(input_data, field_ids=field_subset)
    assert len(res_batch2) == 3
    stats2 = clean_registry.get_cache_stats()
    assert stats2["misses"] == 3
    assert stats2["hits"] == 3
    assert stats2["hit_rate"] == 0.5


def test_cache_performance_speedup(clean_registry):
    """Verify cached lookups avoid repeated automator work and run faster than cold runs."""
    input_data = {"target_url": "https://example.com/speed", "keyword": "performance test"}
    orig_automate = clean_registry.registry.automate_field
    calls = 0

    def slow_miss(field_id, data, ctx=None):
        nonlocal calls
        calls += 1
        time.sleep(0.002)
        return orig_automate(field_id, data, ctx)

    with patch.object(clean_registry.registry, "automate_field", side_effect=slow_miss):
        # Cold runs (bypass cache -> 30 miss executions)
        t0 = time.perf_counter()
        uncached_results = [
            clean_registry.automate_field("001", input_data, use_cache=False)
            for _ in range(30)
        ]
        uncached_duration = time.perf_counter() - t0
        assert calls == 30

        # Cached runs (1 miss + 29 cache hits)
        clean_registry.clear_cache()
        calls = 0
        t1 = time.perf_counter()
        cached_results = [
            clean_registry.automate_field("001", input_data, use_cache=True)
            for _ in range(30)
        ]
        cached_duration = time.perf_counter() - t1

    assert calls == 1
    assert cached_duration < uncached_duration * 0.5
    assert all(r.value == uncached_results[0].value for r in cached_results)
    stats = clean_registry.get_cache_stats()
    assert stats["hits"] == 29
    assert stats["misses"] == 1


def test_api_cache_endpoints(client):
    """Verify stats endpoint returns cache_stats and clear endpoint works."""
    # Check stats endpoint
    stats_res = client.get("/api/v1/automation/stats")
    assert stats_res.status_code == 200
    data = stats_res.json()
    assert "cache_stats" in data
    assert data["cache_stats"]["enabled"] is True

    # Clear cache endpoint
    clear_res = client.post("/api/v1/automation/cache/clear")
    assert clear_res.status_code == 200
    clear_data = clear_res.json()
    assert clear_data["status"] == "success"
    assert "cleared_entries" in clear_data
    assert clear_data["cache_stats"]["size"] == 0
