"""Tests for runtime budget guardrail behavior."""

from unittest.mock import MagicMock

import pytest

from src.apis.perplexity_search import PerplexitySearchAPI
from src.apis.service_registry import (
    BudgetLimitExceeded,
    CostPolicy,
    RetryPolicy,
    ServiceBudgetManager,
    ServiceContract,
    reset_service_budget,
)


def _test_contract(service_name: str, tier: str) -> ServiceContract:
    return ServiceContract(
        service_name=service_name,
        owner="test-owner",
        tier=tier,
        module_path="tests",
        auth_mode="api_key",
        required_env=[],
        timeout_s=10,
        retry_policy=RetryPolicy(max_attempts=2),
        cost_policy=CostPolicy(
            billable=True,
            unit="request",
            unit_cost_usd=1.0,
            monthly_budget_usd=10.0,
        ),
        base_url=None,
    )


def test_budget_status_progression_for_tier2():
    manager = ServiceBudgetManager()
    contract = _test_contract("tier2_test", "tier_2")

    event1 = manager.enforce("tier2_test", units=5, contract_override=contract)
    assert event1.status == "ok"

    event2 = manager.enforce("tier2_test", units=3, contract_override=contract)
    assert event2.status == "warning"

    event3 = manager.enforce("tier2_test", units=1.5, contract_override=contract)
    assert event3.status == "critical"

    with pytest.raises(BudgetLimitExceeded) as exc:
        manager.enforce("tier2_test", units=1, contract_override=contract)
    assert exc.value.event.status == "hard_stop"
    assert exc.value.event.blocked is True


def test_hard_stop_not_blocked_for_tier1():
    manager = ServiceBudgetManager()
    contract = _test_contract("tier1_test", "tier_1")

    event = manager.enforce("tier1_test", units=11, contract_override=contract)
    assert event.status == "hard_stop"
    assert event.blocked is False


def test_api_stub_returns_budget_payload():
    reset_service_budget("perplexity_search")
    api = PerplexitySearchAPI(api_key="test-key")
    api.client.rate_limiter.wait = lambda: None
    response = MagicMock()
    response.raise_for_status.return_value = None
    response.text = "ok"
    response.json.return_value = {"result": "ok"}
    api.client.session.request = MagicMock(return_value=response)

    result = api.search("example.com")

    assert result["status"] == "ok"
    assert "budget" in result
    assert result["budget"]["service_name"] == "perplexity_search"
