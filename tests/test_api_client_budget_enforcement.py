"""Tests for budget enforcement in shared APIClient."""

from unittest.mock import MagicMock

import pytest

from src.api_client import APIClient
from src.apis.service_registry import BudgetLimitExceeded, reset_service_budget


def _mock_response(payload):
    response = MagicMock()
    response.raise_for_status.return_value = None
    response.text = "ok"
    response.json.return_value = payload
    return response


def test_registered_service_hard_stop_blocks_request():
    reset_service_budget("perplexity_search")
    client = APIClient("https://example.com", calls_per_second=9999.0, service_name="perplexity_search")
    client.rate_limiter.wait = lambda: None
    client.session.request = MagicMock(return_value=_mock_response({"status": "ok"}))

    with pytest.raises(BudgetLimitExceeded):
        client.get("/search", params={"q": "seo"}, cost_units=10_000)

    client.session.request.assert_not_called()


def test_registered_service_records_budget_event_on_success():
    reset_service_budget("google_custom_search")
    client = APIClient("https://example.com", calls_per_second=9999.0, service_name="google_custom_search")
    client.rate_limiter.wait = lambda: None
    client.session.request = MagicMock(return_value=_mock_response({"status": "ok"}))

    result = client.get("/domain", params={"domain": "example.com"}, cost_units=1)

    assert result["status"] == "ok"
    assert client.last_budget_event is not None
    assert client.last_budget_event.service_name == "google_custom_search"
    assert client.last_budget_event.status == "ok"
    client.session.request.assert_called_once()


def test_unregistered_service_skips_budget_enforcement():
    client = APIClient("https://example.com", calls_per_second=9999.0, service_name="unknown_service")
    client.rate_limiter.wait = lambda: None
    client.session.request = MagicMock(return_value=_mock_response({"status": "ok"}))

    result = client.get("/health", cost_units=5)

    assert result["status"] == "ok"
    client.session.request.assert_called_once()
    _, kwargs = client.session.request.call_args
    assert "cost_units" not in kwargs
