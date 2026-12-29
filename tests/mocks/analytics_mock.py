"""Mock Google Analytics API client for testing.

Provides a mock implementation of Google Analytics 4 (GA4) Data API client with support
for simulating reports, realtime data, latency, and error conditions.
"""

from typing import Any, Dict, List, Optional
import time


class MockGoogleAnalytics:
    """Mock Google Analytics client for testing GA4 Data API integrations.

    Simulates GA4 runReport and runRealtimeReport endpoints with configurable
    latency, custom responses, call tracking, and error simulation.
    """

    def __init__(
        self,
        property_id: str = "123456789",
        api_key: Optional[str] = None,
        credentials: Optional[Any] = None,
    ):
        self.property_id = property_id
        self.api_key = api_key or "mock-ga-api-key"
        self.credentials = credentials
        self.call_history: List[Dict[str, Any]] = []
        self._latency_ms: int = 0
        self._simulate_error: Optional[str] = None
        self._custom_report_response: Optional[Dict[str, Any]] = None

    def set_latency(self, latency_ms: int) -> None:
        """Set latency in milliseconds for simulated calls."""
        self._latency_ms = latency_ms

    def set_simulate_error(self, error_message: Optional[str]) -> None:
        """Configure error simulation on subsequent calls."""
        self._simulate_error = error_message

    def set_mock_report_response(self, response: Dict[str, Any]) -> None:
        """Configure a custom response dictionary for report calls."""
        self._custom_report_response = response

    def reset(self) -> None:
        """Reset call history and error state."""
        self.call_history.clear()
        self._simulate_error = None
        self._latency_ms = 0
        self._custom_report_response = None

    def run_report(
        self,
        property_id: Optional[str] = None,
        dimensions: Optional[List[str]] = None,
        metrics: Optional[List[str]] = None,
        date_ranges: Optional[List[Dict[str, str]]] = None,
        **kwargs: Any,
    ) -> Dict[str, Any]:
        """Execute a simulated runReport query."""
        target_property = property_id or self.property_id
        call_record = {
            "method": "run_report",
            "property_id": target_property,
            "dimensions": dimensions or [],
            "metrics": metrics or [],
            "date_ranges": date_ranges or [],
            "kwargs": kwargs,
            "timestamp": time.time(),
        }
        self.call_history.append(call_record)

        if self._latency_ms > 0:
            time.sleep(self._latency_ms / 1000.0)

        if self._simulate_error:
            raise RuntimeError(self._simulate_error)

        if self._custom_report_response is not None:
            return self._custom_report_response

        # Default standard GA4 report response schema
        return {
            "dimensionHeaders": [{"name": d} for d in (dimensions or ["pagePath"])],
            "metricHeaders": [{"name": m, "type": "TYPE_INTEGER"} for m in (metrics or ["screenPageViews"])],
            "rows": [
                {
                    "dimensionValues": [{"value": "/seo-guide"}],
                    "metricValues": [{"value": "1250"}],
                },
                {
                    "dimensionValues": [{"value": "/geo-optimization"}],
                    "metricValues": [{"value": "890"}],
                },
            ],
            "rowCount": 2,
            "metadata": {"currencyCode": "USD", "timeZone": "UTC"},
        }

    def run_realtime_report(
        self,
        property_id: Optional[str] = None,
        dimensions: Optional[List[str]] = None,
        metrics: Optional[List[str]] = None,
        **kwargs: Any,
    ) -> Dict[str, Any]:
        """Execute a simulated runRealtimeReport query."""
        target_property = property_id or self.property_id
        call_record = {
            "method": "run_realtime_report",
            "property_id": target_property,
            "dimensions": dimensions or [],
            "metrics": metrics or [],
            "kwargs": kwargs,
            "timestamp": time.time(),
        }
        self.call_history.append(call_record)

        if self._latency_ms > 0:
            time.sleep(self._latency_ms / 1000.0)

        if self._simulate_error:
            raise RuntimeError(self._simulate_error)

        return {
            "dimensionHeaders": [{"name": d} for d in (dimensions or ["country"])],
            "metricHeaders": [{"name": m, "type": "TYPE_INTEGER"} for m in (metrics or ["activeUsers"])],
            "rows": [
                {
                    "dimensionValues": [{"value": "United States"}],
                    "metricValues": [{"value": "42"}],
                }
            ],
            "rowCount": 1,
        }

    def get_page_views(self, path: Optional[str] = None) -> int:
        """Convenience method returning page views for a path."""
        report = self.run_report(dimensions=["pagePath"], metrics=["screenPageViews"])
        rows = report.get("rows", [])
        if path:
            for row in rows:
                if row.get("dimensionValues", [{}])[0].get("value") == path:
                    return int(row.get("metricValues", [{}])[0].get("value", 0))
            return 0
        return sum(int(r.get("metricValues", [{}])[0].get("value", 0)) for r in rows)

    def get_active_users(self) -> int:
        """Convenience method returning current active users."""
        report = self.run_realtime_report(metrics=["activeUsers"])
        rows = report.get("rows", [])
        return sum(int(r.get("metricValues", [{}])[0].get("value", 0)) for r in rows)
