import os
import time
import asyncio
import aiohttp
import logging
from typing import Dict, Any, Optional, List, Callable

logger = logging.getLogger(__name__)

class CWVMonitor:
    """
    Core Web Vitals real-time monitoring using Google PageSpeed Insights API.
    """
    
    API_URL = "https://www.googleapis.com/pagespeedonline/v5/runPagespeed"
    
    # CWV Thresholds (Good, Needs Improvement, Poor)
    THRESHOLDS = {
        "LCP": {"good": 2500, "poor": 4000}, # ms
        "INP": {"good": 200, "poor": 500},   # ms
        "CLS": {"good": 0.1, "poor": 0.25}   # unitless
    }

    def __init__(self, api_key: Optional[str] = None):
        self.api_key = api_key or os.environ.get("PAGESPEED_API_KEY", "")
        self.cache: Dict[str, Dict[str, Any]] = {}
        self.cache_ttl = 300  # 5 minutes TTL in seconds
        self.alerts: List[Dict[str, Any]] = []
        self.alert_callbacks: List[Callable] = []

    def _get_cache(self, url: str) -> Optional[Dict[str, Any]]:
        if url in self.cache:
            entry = self.cache[url]
            if time.time() - entry["timestamp"] < self.cache_ttl:
                return entry["data"]
            else:
                del self.cache[url]
        return None

    def _set_cache(self, url: str, data: Dict[str, Any]):
        self.cache[url] = {
            "timestamp": time.time(),
            "data": data
        }

    def add_alert_callback(self, callback: Callable):
        self.alert_callbacks.append(callback)

    def _check_thresholds(self, url: str, metrics: Dict[str, Any]):
        for metric, value in metrics.items():
            if metric in self.THRESHOLDS and value is not None:
                if value > self.THRESHOLDS[metric]["poor"]:
                    self._trigger_alert(url, metric, value, "POOR")
                elif value > self.THRESHOLDS[metric]["good"]:
                    self._trigger_alert(url, metric, value, "NEEDS_IMPROVEMENT")

    def _trigger_alert(self, url: str, metric: str, value: float, status: str):
        alert = {
            "timestamp": time.time(),
            "url": url,
            "metric": metric,
            "value": value,
            "status": status,
            "threshold": self.THRESHOLDS[metric]
        }
        self.alerts.append(alert)
        logger.warning(f"CWV ALERT: {url} - {metric} is {status} ({value})")
        for callback in self.alert_callbacks:
            try:
                callback(alert)
            except Exception as e:
                logger.error(f"Error in alert callback: {e}")

    async def _fetch_pagespeed_data(self, url: str, strategy: str = "mobile") -> Dict[str, Any]:
        cached_data = self._get_cache(f"{url}_{strategy}")
        if cached_data:
            return cached_data

        params = {
            "url": url,
            "strategy": strategy,
            "category": "performance"
        }
        if self.api_key:
            params["key"] = self.api_key

        async with aiohttp.ClientSession() as session:
            try:
                async with session.get(self.API_URL, params=params) as response:
                    response.raise_for_status()
                    data = await response.json()
                    self._set_cache(f"{url}_{strategy}", data)
                    return data
            except Exception as e:
                logger.error(f"Error fetching PageSpeed data for {url}: {e}")
                return {}

    def _extract_metric(self, data: Dict[str, Any], metric_id: str) -> Optional[float]:
        try:
            # Try to get field data (real user metrics) first
            metrics = data.get("originLoadingExperience", {}).get("metrics", {})
            if metric_id in metrics:
                val = metrics[metric_id].get("percentile")
                # CLS in CrUX is often multiplied by 100
                if metric_id == "CUMULATIVE_LAYOUT_SHIFT_SCORE" and val is not None and val > 10:
                    return val / 100.0
                return val
                
            # Fallback to lighthouse lab data
            audits = data.get("lighthouseResult", {}).get("audits", {})
            if metric_id == "LARGEST_CONTENTFUL_PAINT_MS" and "largest-contentful-paint" in audits:
                return audits["largest-contentful-paint"].get("numericValue")
            elif metric_id == "CUMULATIVE_LAYOUT_SHIFT_SCORE" and "cumulative-layout-shift" in audits:
                return audits["cumulative-layout-shift"].get("numericValue")
        except Exception as e:
            logger.error(f"Error extracting metric {metric_id}: {e}")
            
        return None

    async def monitor_lcp(self, url: str) -> Optional[float]:
        """Returns Largest Contentful Paint (LCP) value in milliseconds."""
        data = await self._fetch_pagespeed_data(url)
        lcp = self._extract_metric(data, "LARGEST_CONTENTFUL_PAINT_MS")
        if lcp is not None:
            self._check_thresholds(url, {"LCP": lcp})
        return lcp

    async def monitor_inp(self, url: str) -> Optional[float]:
        """Returns Interaction to Next Paint (INP) value in milliseconds."""
        data = await self._fetch_pagespeed_data(url)
        inp = self._extract_metric(data, "INTERACTION_TO_NEXT_PAINT")
        if inp is not None:
            self._check_thresholds(url, {"INP": inp})
        return inp

    async def monitor_cls(self, url: str) -> Optional[float]:
        """Returns Cumulative Layout Shift (CLS) value (unitless)."""
        data = await self._fetch_pagespeed_data(url)
        cls = self._extract_metric(data, "CUMULATIVE_LAYOUT_SHIFT_SCORE")
        if cls is not None:
            self._check_thresholds(url, {"CLS": cls})
        return cls

    async def get_all_metrics(self, url: str) -> Dict[str, Optional[float]]:
        """Returns all Core Web Vitals metrics."""
        data = await self._fetch_pagespeed_data(url)
        
        lcp = self._extract_metric(data, "LARGEST_CONTENTFUL_PAINT_MS")
        inp = self._extract_metric(data, "INTERACTION_TO_NEXT_PAINT")
        cls = self._extract_metric(data, "CUMULATIVE_LAYOUT_SHIFT_SCORE")
        
        metrics = {
            "LCP": lcp,
            "INP": inp,
            "CLS": cls
        }
        
        self._check_thresholds(url, metrics)
        return metrics

    async def background_monitoring_task(self, urls: List[str], interval_seconds: int = 3600):
        """Background task to monitor CWV for a list of URLs periodically."""
        logger.info(f"Starting background CWV monitoring for {len(urls)} URLs")
        while True:
            for url in urls:
                try:
                    metrics = await self.get_all_metrics(url)
                    logger.info(f"Background monitor - {url}: LCP={metrics.get('LCP')}, INP={metrics.get('INP')}, CLS={metrics.get('CLS')}")
                except Exception as e:
                    logger.error(f"Error in background monitoring for {url}: {e}")
                
                # Small delay between requests to avoid hitting rate limits
                await asyncio.sleep(2)
                
            await asyncio.sleep(interval_seconds)
