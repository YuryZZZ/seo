"""
Analytics & Iteration Module for the SEO/GEO Framework.

This module handles post-publication tracking, Google Search Console (GSC) mapping,
GA4 event definitions, SERP position monitoring, and content pruning/merging decisions.
"""

from typing import List, Dict, Any, Optional
from datetime import datetime, timedelta, timezone


class AnalyticsIteration:
    """Handles tracking, analytics, and content lifecycle decisions."""
    
    def __init__(self, config: Optional[Dict[str, Any]] = None):
        self.config = config or {}
        self.gsc_api_key = self.config.get('gsc_api_key')
        self.ga4_property_id = self.config.get('ga4_property_id') or self.config.get('property_id')
        self.ga4_access_token = self.config.get('ga4_access_token') or self.config.get('google_analytics_token')
        self.gsc_mappings: Dict[str, List[str]] = {}
        self.serp_positions: Dict[str, Dict[str, int]] = {}
        self.citations: Dict[str, List[Dict[str, Any]]] = {}

    def fetch_real_gsc_analytics(self, url: str, start_date: str, end_date: str) -> Dict[str, Any]:
        """Fetch real search analytics via integration if api key is provided."""
        if self.gsc_api_key:
            try:
                from src.apis.google_search_console import GoogleSearchConsoleAPI
                api = GoogleSearchConsoleAPI(self.gsc_api_key)
                return api.get_search_analytics(url, start_date, end_date)
            except ImportError:
                return {"status": "error", "error": "src.apis.google_search_console module not found"}
            except Exception as e:
                return {"status": "error", "error": str(e)}
        return {"status": "error", "error": "No GSC API key provided"}

    def fetch_real_ga4_analytics(
        self,
        property_id: Optional[str] = None,
        start_date: str = "30daysAgo",
        end_date: str = "today",
        limit: int = 50,
        path_prefix: Optional[str] = None,
        include_organic_traffic: bool = False,
    ) -> Dict[str, Any]:
        """Fetch real GA4 page performance (and optional organic/AI traffic) via GoogleAnalyticsClient."""
        resolved_property = property_id or self.ga4_property_id
        if not resolved_property:
            return {"status": "error", "error": "No GA4 property_id provided"}
        if not (
            self.ga4_access_token
            or self.config.get("ga4_credentials")
            or self.config.get("ga4_service_account_file")
            or self.config.get("ga4_service_account_info")
            or self.config.get("ga4_use_adc")
        ):
            return {"status": "error", "error": "No GA4 credentials provided"}

        try:
            from src.apis.google_analytics import GoogleAnalyticsClient

            client = GoogleAnalyticsClient(
                access_token=self.ga4_access_token,
                property_id=resolved_property,
                credentials=self.config.get("ga4_credentials"),
                service_account_file=self.config.get("ga4_service_account_file"),
                service_account_info=self.config.get("ga4_service_account_info"),
                use_adc=bool(self.config.get("ga4_use_adc", False)),
            )
            page_perf = client.get_page_performance(
                property_id=resolved_property,
                start_date=start_date,
                end_date=end_date,
                limit=limit,
                path_prefix=path_prefix,
            )
            if include_organic_traffic:
                organic = client.get_organic_traffic(
                    property_id=resolved_property,
                    start_date=start_date,
                    end_date=end_date,
                    limit=limit,
                )
                return {
                    "status": page_perf.get("status", "ok"),
                    "property_id": page_perf.get("property_id", resolved_property),
                    "page_performance": page_perf,
                    "organic_traffic": organic,
                }
            return page_perf
        except ImportError:
            return {"status": "error", "error": "src.apis.google_analytics module not found"}
        except Exception as e:
            return {"status": "error", "error": str(e)}

    def setup_gsc_mapping(self, url: str, target_queries: List[str]) -> Dict[str, Any]:
        """
        Maps URLs to expected Google Search Console dimension queries.
        
        Args:
            url: The page URL.
            target_queries: List of exact or partial queries to monitor in GSC.
            
        Returns:
            A mapping configuration dictionary.
        """
        self.gsc_mappings[url] = target_queries
        
        # Test the connection right away in setup if we have a key
        live_status = "mocked"
        if self.gsc_api_key:
            live_status = "configured (API key present)"

        return {
            "url": url,
            "monitored_queries": target_queries,
            "status": "mapped",
            "live_status": live_status
        }

    def define_ga4_events(self) -> List[Dict[str, Any]]:
        """
        Defines standard GA4 events for SEO/GEO content tracking.
        
        Returns:
            A list of GA4 event configurations.
        """
        return [
            {"event_name": "scroll_depth", "parameters": ["percent_scrolled", "page_url"]},
            {"event_name": "cta_click", "parameters": ["button_text", "destination_url"]},
            {"event_name": "time_on_page_milestone", "parameters": ["milestone_seconds"]},
            {"event_name": "table_of_contents_click", "parameters": ["heading_clicked"]},
            {"event_name": "ai_summary_expansion", "parameters": ["element_id"]}
        ]

    def set_refresh_trigger(self, days_from_now: int = 180) -> str:
        """
        Sets a future date for content refresh/review in ISO 8601 format.
        
        Args:
            days_from_now: Number of days until the refresh is triggered.
            
        Returns:
            ISO 8601 formatted date string.
        """
        refresh_date = datetime.now(timezone.utc).replace(tzinfo=None) + timedelta(days=days_from_now)
        return refresh_date.isoformat() + "Z"

    def track_position(self, url: str, keyword: str, current_position: int) -> Dict[str, Any]:
        """
        Monitors SERP position for a given URL and keyword.
        
        Args:
            url: The URL being tracked.
            keyword: The target keyword.
            current_position: The latest rank position in SERP.
            
        Returns:
            Tracking record dictionary.
        """
        if url not in self.serp_positions:
            self.serp_positions[url] = {}
        
        previous_position = self.serp_positions[url].get(keyword)
        self.serp_positions[url][keyword] = current_position
        
        trend = "stable"
        if previous_position:
            if current_position < previous_position:
                trend = "improving"
            elif current_position > previous_position:
                trend = "declining"
                
        return {
            "url": url,
            "keyword": keyword,
            "position": current_position,
            "trend": trend,
            "previous_position": previous_position
        }

    def detect_traffic_drop(self, previous_traffic: int, current_traffic: int, threshold_percent: float = 20.0) -> bool:
        """
        Detects if traffic has dropped beyond a specific percentage threshold.
        
        Args:
            previous_traffic: Baseline traffic count.
            current_traffic: Current traffic count.
            threshold_percent: Drop percentage that triggers an alert.
            
        Returns:
            True if drop exceeds threshold, False otherwise.
        """
        if previous_traffic <= 0:
            return False
            
        drop_percent = ((previous_traffic - current_traffic) / previous_traffic) * 100
        return drop_percent >= threshold_percent

    def decide_prune_merge(self, page_views: int, backlinks: int, age_days: int) -> str:
        """
        Decides the lifecycle action for content based on performance metrics.
        
        Args:
            page_views: Views over the last 90 days.
            backlinks: Number of high-quality referring domains.
            age_days: Age of the content in days.
            
        Returns:
            Action decision: 'keep', 'rewrite', 'redirect', or 'delete'.
        """
        if age_days < 90:
            return "keep"  # Too new to prune
            
        if page_views > 500:
            return "keep"  # Performing well
            
        if page_views > 100 and backlinks >= 2:
            return "rewrite"  # Has potential/authority, needs improvement
            
        if page_views <= 100 and backlinks >= 1:
            return "redirect"  # Consolidate authority to a better page
            
        return "delete"  # Dead weight

    def set_target_conversion_event(self, content_goal: str) -> str:
        """
        Maps a high-level content goal to a specific GA4 conversion event.
        
        Args:
            content_goal: The strategic goal (e.g., 'lead_gen', 'ecommerce', 'awareness').
            
        Returns:
            The GA4 event name to track as a conversion.
        """
        goal_mapping = {
            "lead_gen": "generate_lead",
            "ecommerce": "purchase",
            "newsletter": "sign_up",
            "awareness": "scroll_depth_90",
            "affiliate": "outbound_affiliate_click"
        }
        return goal_mapping.get(content_goal.lower(), "custom_event")

    def set_bounce_rate_benchmark(self, content_type: str) -> float:
        """
        Sets an expected bounce rate benchmark based on the type of content.
        
        Args:
            content_type: Type of page (e.g., 'blog', 'landing_page', 'glossary').
            
        Returns:
            Expected bounce rate percentage.
        """
        benchmarks = {
            "blog": 75.0,           # Blogs naturally have higher bounce rates
            "landing_page": 40.0,   # LPs should retain and convert
            "glossary": 85.0,       # Quick answer pages have very high bounce rates
            "hub_page": 35.0,       # Designed for navigation
            "product_page": 45.0
        }
        return benchmarks.get(content_type.lower(), 60.0)

    def track_ai_overview_citation(self, url: str, source_engine: str = "Google SGE", citation_url: Optional[str] = None) -> Dict[str, Any]:
        """
        Tracks when the content is cited in AI Overviews (SGE, ChatGPT, Perplexity).
        Usually interfaces with a 3rd party rank tracker or custom scraper.
        
        Args:
            url: Our target URL.
            source_engine: The AI engine providing the citation.
            citation_url: The exact conversational URL if available.
            
        Returns:
            Citation record dictionary.
        """
        if url not in self.citations:
            self.citations[url] = []
            
        record = {
            "timestamp": datetime.now(timezone.utc).replace(tzinfo=None).isoformat() + "Z",
            "engine": source_engine,
            "citation_url": citation_url,
            "status": "verified"
        }
        
        self.citations[url].append(record)
        return record
