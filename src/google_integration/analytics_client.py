"""Google Analytics Data API (GA4) v1beta Client for SEO/GEO Framework.

Provides async query access to Google Analytics 4 properties, including
standard reports, real-time metrics, property metadata, and SEO/organic
traffic attribution breakdowns.
"""

import logging
import os
from typing import Any, Dict, List, Optional, Union
import aiohttp

from src.api.base_client import BaseAPIClient
from src.api.rate_limiter import RateLimiter

logger = logging.getLogger(__name__)

DEFAULT_ANALYTICS_BASE_URL = "https://analyticsdata.googleapis.com/v1beta"


class GoogleAnalyticsClient(BaseAPIClient):
    """Client for Google Analytics Data API v1beta (GA4)."""

    def __init__(
        self,
        api_key: Optional[str] = None,
        base_url: str = DEFAULT_ANALYTICS_BASE_URL,
        timeout: int = 30,
        requests_per_second: float = 5.0,
    ):
        token = (
            api_key
            if api_key is not None
            else os.getenv("GOOGLE_ANALYTICS_API_KEY")
            or os.getenv("GOOGLE_API_KEY")
            or os.getenv("GCP_ACCESS_TOKEN", "")
        )
        super().__init__(api_key=token, base_url=base_url.rstrip("/"), timeout=timeout)
        self.rate_limiter = RateLimiter(int(requests_per_second), 1)
        self._owns_session = False

    def _auth_headers(self) -> Dict[str, str]:
        if not self.api_key:
            raise ValueError(
                "Google Analytics API key or OAuth token is required. "
                "Pass api_key or set GOOGLE_ANALYTICS_API_KEY / GOOGLE_API_KEY / GCP_ACCESS_TOKEN."
            )

        headers = {
            "Accept": "application/json",
            "Content-Type": "application/json",
        }
        if self.api_key.startswith("Bearer ") or self.api_key.startswith("ya29."):
            bearer = self.api_key.replace("Bearer ", "")
            headers["Authorization"] = f"Bearer {bearer}"
        else:
            headers["X-goog-api-key"] = self.api_key
        return headers

    def _normalize_property_resource(self, property_id: Union[str, int]) -> str:
        """Normalize property ID into 'properties/{property_id}' format."""
        raw_id = str(property_id).strip()
        if not raw_id:
            raise ValueError("Property ID cannot be empty.")
        if raw_id.startswith("properties/"):
            clean_id = raw_id.replace("properties/", "", 1).strip()
            if not clean_id:
                raise ValueError("Property ID cannot be empty after prefix.")
            return f"properties/{clean_id}"
        return f"properties/{raw_id}"

    async def _request(self, method: str, endpoint: str, **kwargs) -> Dict[str, Any]:
        await self.rate_limiter.acquire()
        if self.session is None or self.session.closed:
            self.session = aiohttp.ClientSession(
                timeout=aiohttp.ClientTimeout(total=self.timeout)
            )
            self._owns_session = True

        url = f"{self.base_url}/{endpoint.lstrip('/')}" if endpoint else self.base_url
        headers = {**self._auth_headers(), **kwargs.pop("headers", {})}

        async with self.session.request(method, url, headers=headers, **kwargs) as resp:
            resp.raise_for_status()
            return await resp.json()

    async def close(self):
        """Close the underlying HTTP session if owned by this client."""
        if self.session and self._owns_session and not self.session.closed:
            await self.session.close()
            self.session = None

    async def run_report(
        self,
        property_id: Union[str, int],
        date_ranges: List[Dict[str, str]],
        dimensions: Optional[List[Dict[str, str]]] = None,
        metrics: Optional[List[Dict[str, str]]] = None,
        dimension_filter: Optional[Dict[str, Any]] = None,
        metric_filter: Optional[Dict[str, Any]] = None,
        limit: int = 10000,
        offset: int = 0,
        order_bys: Optional[List[Dict[str, Any]]] = None,
        keep_empty_rows: bool = False,
    ) -> Dict[str, Any]:
        """Run a standard Google Analytics 4 report.

        Args:
            property_id: GA4 property ID (e.g. '123456789' or 'properties/123456789').
            date_ranges: List of date range dicts, e.g. [{"startDate": "2026-01-01", "endDate": "today"}].
            dimensions: List of dimension dicts, e.g. [{"name": "pagePath"}].
            metrics: List of metric dicts, e.g. [{"name": "screenPageViews"}].
            dimension_filter: Filter clause for dimensions.
            metric_filter: Filter clause for metrics.
            limit: Maximum rows to return.
            offset: Number of rows to skip.
            order_bys: Sorting criteria.
            keep_empty_rows: Whether to include rows with zero values.
        """
        property_resource = self._normalize_property_resource(property_id)
        if not date_ranges:
            raise ValueError("date_ranges must be provided and cannot be empty.")
        if not metrics:
            raise ValueError("metrics must be provided and cannot be empty.")

        body: Dict[str, Any] = {
            "dateRanges": date_ranges,
            "metrics": metrics,
            "limit": limit,
            "offset": offset,
            "keepEmptyRows": keep_empty_rows,
        }
        if dimensions:
            body["dimensions"] = dimensions
        if dimension_filter:
            body["dimensionFilter"] = dimension_filter
        if metric_filter:
            body["metricFilter"] = metric_filter
        if order_bys:
            body["orderBys"] = order_bys

        return await self._request(
            "POST",
            f"{property_resource}:runReport",
            json=body,
        )

    async def run_realtime_report(
        self,
        property_id: Union[str, int],
        dimensions: Optional[List[Dict[str, str]]] = None,
        metrics: Optional[List[Dict[str, str]]] = None,
        dimension_filter: Optional[Dict[str, Any]] = None,
        metric_filter: Optional[Dict[str, Any]] = None,
        limit: int = 10000,
        minute_ranges: Optional[List[Dict[str, str]]] = None,
    ) -> Dict[str, Any]:
        """Run a real-time GA4 report."""
        property_resource = self._normalize_property_resource(property_id)
        if not metrics:
            raise ValueError("metrics must be provided and cannot be empty.")

        body: Dict[str, Any] = {
            "metrics": metrics,
            "limit": limit,
        }
        if dimensions:
            body["dimensions"] = dimensions
        if dimension_filter:
            body["dimensionFilter"] = dimension_filter
        if metric_filter:
            body["metricFilter"] = metric_filter
        if minute_ranges:
            body["minuteRanges"] = minute_ranges

        return await self._request(
            "POST",
            f"{property_resource}:runRealtimeReport",
            json=body,
        )

    async def get_metadata(self, property_id: Union[str, int]) -> Dict[str, Any]:
        """Fetch available dimensions and metrics metadata for the given property."""
        property_resource = self._normalize_property_resource(property_id)
        return await self._request(
            "GET",
            f"{property_resource}/metadata",
        )

    async def batch_run_reports(
        self,
        property_id: Union[str, int],
        requests: List[Dict[str, Any]],
    ) -> Dict[str, Any]:
        """Run multiple GA4 reports in a single batch request."""
        property_resource = self._normalize_property_resource(property_id)
        if not requests:
            raise ValueError("requests list must not be empty.")

        body = {"requests": requests}
        return await self._request(
            "POST",
            f"{property_resource}:batchRunReports",
            json=body,
        )

    async def get_top_pages(
        self,
        property_id: Union[str, int],
        start_date: str = "30daysAgo",
        end_date: str = "today",
        limit: int = 50,
    ) -> Dict[str, Any]:
        """Convenience method: Retrieve top organic & landing pages by page views and active users."""
        date_ranges = [{"startDate": start_date, "endDate": end_date}]
        dimensions = [{"name": "pagePath"}, {"name": "pageTitle"}]
        metrics = [
            {"name": "screenPageViews"},
            {"name": "activeUsers"},
            {"name": "averageSessionDuration"},
            {"name": "bounceRate"},
        ]
        order_bys = [
            {
                "metric": {"metricName": "screenPageViews"},
                "desc": True,
            }
        ]
        return await self.run_report(
            property_id=property_id,
            date_ranges=date_ranges,
            dimensions=dimensions,
            metrics=metrics,
            limit=limit,
            order_bys=order_bys,
        )

    async def get_organic_search_performance(
        self,
        property_id: Union[str, int],
        start_date: str = "30daysAgo",
        end_date: str = "today",
        limit: int = 50,
    ) -> Dict[str, Any]:
        """Convenience method: Retrieve organic search channel traffic and engagement."""
        date_ranges = [{"startDate": start_date, "endDate": end_date}]
        dimensions = [
            {"name": "sessionDefaultChannelGroup"},
            {"name": "sessionSource"},
            {"name": "sessionMedium"},
            {"name": "landingPage"},
        ]
        metrics = [
            {"name": "sessions"},
            {"name": "activeUsers"},
            {"name": "engagementRate"},
            {"name": "conversions"},
        ]
        dimension_filter = {
            "filter": {
                "fieldName": "sessionDefaultChannelGroup",
                "stringFilter": {
                    "matchType": "EXACT",
                    "value": "Organic Search",
                },
            }
        }
        order_bys = [
            {
                "metric": {"metricName": "sessions"},
                "desc": True,
            }
        ]
        return await self.run_report(
            property_id=property_id,
            date_ranges=date_ranges,
            dimensions=dimensions,
            metrics=metrics,
            dimension_filter=dimension_filter,
            limit=limit,
            order_bys=order_bys,
        )
