"""
Google Search Integration Module for SEO/GEO Framework.

This module provides comprehensive integration with various Google Search APIs:
1. Google Search Console API (GSC)
2. Google Knowledge Graph API (KG)
3. Google Custom Search API (Programmable Search)
4. Google PageSpeed Insights API (PSI)

It includes OAuth2 authentication, rate limiting, and robust error handling.
"""

import os
import json
import time
import logging
import functools
from typing import Dict, List, Any, Optional, Union
from datetime import datetime, timedelta
import urllib.parse
import requests

try:
    from google.oauth2.credentials import Credentials
    from google_auth_oauthlib.flow import InstalledAppFlow
    from google.auth.transport.requests import Request
    from googleapiclient.discovery import build
    from googleapiclient.errors import HttpError
except ImportError:
    logging.warning("Google API client libraries not installed. Please install required packages: "
                    "pip install google-api-python-client google-auth-httplib2 google-auth-oauthlib requests")

logger = logging.getLogger(__name__)

# Constants
GSC_SCOPES = [
    'https://www.googleapis.com/auth/webmasters.readonly',
    'https://www.googleapis.com/auth/webmasters'
]
INDEXING_SCOPES = ['https://www.googleapis.com/auth/indexing']


def rate_limit(calls_per_second: float):
    """Decorator to enforce rate limiting on API calls."""
    min_interval = 1.0 / calls_per_second
    last_called = [0.0]

    def decorator(func):
        @functools.wraps(func)
        def wrapper(*args, **kwargs):
            elapsed = time.time() - last_called[0]
            left_to_wait = min_interval - elapsed
            if left_to_wait > 0:
                time.sleep(left_to_wait)
            try:
                return func(*args, **kwargs)
            finally:
                last_called[0] = time.time()
        return wrapper
    return decorator


def api_error_handler(func):
    """Decorator for handling Google API exceptions and standardizing responses."""
    @functools.wraps(func)
    def wrapper(*args, **kwargs):
        try:
            return func(*args, **kwargs)
        except HttpError as e:
            error_content = json.loads(e.content.decode('utf-8'))
            logger.error(f"Google API HttpError in {func.__name__}: {error_content}")
            return {"error": True, "message": error_content.get('error', {}).get('message', str(e))}
        except requests.exceptions.RequestException as e:
            logger.error(f"Network error in {func.__name__}: {str(e)}")
            return {"error": True, "message": f"Network error: {str(e)}"}
        except Exception as e:
            logger.error(f"Unexpected error in {func.__name__}: {str(e)}")
            return {"error": True, "message": f"Unexpected error: {str(e)}"}
    return wrapper


class GoogleSearchConsoleClient:
    """Client for Google Search Console API (v3/v1) and Indexing API."""

    def __init__(self, site_url: str, credentials_path: str = 'credentials.json', token_path: str = 'token.json'):
        self.site_url = site_url
        self.credentials_path = credentials_path
        self.token_path = token_path
        self.creds = self._authenticate(GSC_SCOPES + INDEXING_SCOPES)
        
        # Search Console API uses 'searchconsole' v1 (replacement for webmasters v3)
        self.service = build('searchconsole', 'v1', credentials=self.creds)
        self.indexing_service = build('indexing', 'v3', credentials=self.creds)

    def _authenticate(self, scopes: List[str]) -> Any:
        """Handles OAuth2 authentication and token refresh."""
        creds = None
        if os.path.exists(self.token_path):
            try:
                creds = Credentials.from_authorized_user_file(self.token_path, scopes)
            except Exception as e:
                logger.warning(f"Failed to load token: {e}")

        if not creds or not creds.valid:
            if creds and creds.expired and creds.refresh_token:
                try:
                    creds.refresh(Request())
                except Exception as e:
                    logger.warning(f"Failed to refresh token: {e}. Will re-authenticate.")
                    creds = None

            if not creds:
                if not os.path.exists(self.credentials_path):
                    raise FileNotFoundError(f"OAuth credentials file not found: {self.credentials_path}")
                flow = InstalledAppFlow.from_client_secrets_file(self.credentials_path, scopes)
                creds = flow.run_local_server(port=0)

            with open(self.token_path, 'w') as token_file:
                token_file.write(creds.to_json())

        return creds

    @api_error_handler
    @rate_limit(calls_per_second=2.0)
    def query_search_analytics(self, start_date: str, end_date: str, dimensions: List[str] = None, row_limit: int = 1000) -> Dict[str, Any]:
        """Query search analytics for impressions, clicks, CTR, and position."""
        if dimensions is None:
            dimensions = ['query', 'page']
            
        request_body = {
            'startDate': start_date,
            'endDate': end_date,
            'dimensions': dimensions,
            'rowLimit': row_limit
        }
        
        response = self.service.searchanalytics().query(
            siteUrl=self.site_url,
            body=request_body
        ).execute()
        
        return response.get('rows', [])

    @api_error_handler
    @rate_limit(calls_per_second=5.0)
    def get_sitemaps(self) -> List[Dict[str, Any]]:
        """Retrieve all submitted sitemaps for the site."""
        response = self.service.sitemaps().list(siteUrl=self.site_url).execute()
        return response.get('sitemap', [])

    @api_error_handler
    @rate_limit(calls_per_second=1.0)
    def submit_url_for_indexing(self, url: str, action: str = 'URL_UPDATED') -> Dict[str, Any]:
        """Submit a URL to the Google Indexing API."""
        if action not in ['URL_UPDATED', 'URL_DELETED']:
            raise ValueError("Action must be 'URL_UPDATED' or 'URL_DELETED'")
            
        request_body = {
            "url": url,
            "type": action
        }
        response = self.indexing_service.urlNotifications().publish(body=request_body).execute()
        return response

    @api_error_handler
    @rate_limit(calls_per_second=2.0)
    def get_indexing_status(self, url: str) -> Dict[str, Any]:
        """Check indexing metadata status for a URL."""
        response = self.indexing_service.urlNotifications().getMetadata(url=urllib.parse.quote(url, safe='')).execute()
        return response

    @api_error_handler
    def get_core_web_vitals(self, url: str = None) -> Dict[str, Any]:
        """
        Fetch Core Web Vitals data.
        Note: True CWV data comes from PageSpeed Insights API. This method wraps that integration
        to fulfill the requested interface logic cleanly from the SEO console perspective.
        """
        target_url = url or self.site_url
        logger.info(f"Delegating Core Web Vitals check for {target_url} to PageSpeed API integration.")
        # Typically handled by GooglePageSpeedClient. Including as placeholder for GSC specific mapping if needed.
        return {"status": "Delegated to GooglePageSpeedClient.get_core_web_vitals", "url": target_url}


class GoogleKnowledgeGraphClient:
    """Client for Google Knowledge Graph Search API."""

    def __init__(self, api_key: str):
        self.api_key = api_key
        self.base_url = "https://kgsearch.googleapis.com/v1/entities:search"

    @api_error_handler
    @rate_limit(calls_per_second=5.0)
    def search_entities(self, query: str, limit: int = 10, types: List[str] = None) -> Dict[str, Any]:
        """Search the Knowledge Graph for entities."""
        params = {
            'query': query,
            'limit': limit,
            'indent': True,
            'key': self.api_key
        }
        if types:
            params['types'] = ','.join(types)
            
        response = requests.get(self.base_url, params=params)
        response.raise_for_status()
        return response.json().get('itemListElement', [])

    @api_error_handler
    @rate_limit(calls_per_second=5.0)
    def get_entity_by_mid(self, mid: str) -> Dict[str, Any]:
        """Lookup an entity by its Machine Identifier (MID)."""
        if not mid.startswith('/m/') and not mid.startswith('/g/'):
            mid = f"/m/{mid}" if not mid.startswith('/') else mid
            
        params = {
            'ids': mid,
            'limit': 1,
            'key': self.api_key
        }
        response = requests.get(self.base_url, params=params)
        response.raise_for_status()
        
        items = response.json().get('itemListElement', [])
        return items[0] if items else {}

    @api_error_handler
    def get_related_entities(self, entity_id: str) -> List[Dict[str, Any]]:
        """
        Find related entities based on a primary entity.
        Requires multi-step query or specific schema parsing as KG API doesn't natively expose a generic 'related' endpoint.
        """
        entity = self.get_entity_by_mid(entity_id)
        if not entity or 'error' in entity:
            return []
            
        # Extract name to perform a broader search
        name = entity.get('result', {}).get('name', '')
        if name:
            return self.search_entities(name, limit=5)
        return []


class GoogleCustomSearchClient:
    """Client for Google Programmable Search (Custom Search JSON API)."""

    def __init__(self, api_key: str, cx: str):
        self.api_key = api_key
        self.cx = cx
        self.service = build("customsearch", "v1", developerKey=self.api_key)

    @api_error_handler
    @rate_limit(calls_per_second=1.0)
    def search(self, query: str, **kwargs) -> Dict[str, Any]:
        """Execute a custom search query."""
        res = self.service.cse().list(
            q=query,
            cx=self.cx,
            **kwargs
        ).execute()
        return res

    def get_serps(self, query: str, num: int = 10) -> List[Dict[str, Any]]:
        """Get a full snapshot of the Search Engine Results Page (SERP)."""
        response = self.search(query, num=num)
        if "error" in response:
            return response
            
        return response.get('items', [])

    def extract_featured_snippets(self, query: str) -> Optional[Dict[str, Any]]:
        """
        Attempt to extract featured snippets from SERP data.
        Note: Native Custom Search API has limited support for rich snippets compared to live Google.
        This parses PageMap data looking for answer snippets.
        """
        serps = self.get_serps(query, num=3)
        if not serps or isinstance(serps, dict) and 'error' in serps:
            return None
            
        for item in serps:
            # Check for pagemap features that might indicate a snippet
            pagemap = item.get('pagemap', {})
            if 'answer' in pagemap or 'question' in pagemap:
                return {
                    "title": item.get('title'),
                    "link": item.get('link'),
                    "snippet": item.get('snippet'),
                    "pagemap_data": pagemap
                }
        return None

    def extract_paa(self, query: str) -> List[Dict[str, str]]:
        """
        Extract 'People Also Ask' related questions.
        Note: CSE does not natively return PAA boxes. This uses FAQPage/QAPage schema parsing 
        from the top results as a proxy for extracting related questions.
        """
        serps = self.get_serps(query, num=10)
        paa_list = []
        
        if not serps or isinstance(serps, dict) and 'error' in serps:
            return paa_list
            
        for item in serps:
            pagemap = item.get('pagemap', {})
            # Look for FAQ schemas in the search results
            if 'question' in pagemap:
                for q in pagemap['question']:
                    if 'name' in q:
                        paa_list.append({
                            "question": q['name'],
                            "source_url": item.get('link')
                        })
                        
        # Deduplicate
        unique_paa = {q['question']: q for q in paa_list}.values()
        return list(unique_paa)


class GooglePageSpeedClient:
    """Client for Google PageSpeed Insights API (Core Web Vitals)."""

    def __init__(self, api_key: str):
        self.api_key = api_key
        self.base_url = "https://www.googleapis.com/pagespeedonline/v5/runPagespeed"

    @api_error_handler
    @rate_limit(calls_per_second=1.0)
    def _analyze(self, url: str, strategy: str) -> Dict[str, Any]:
        """Internal method to execute PageSpeed analysis."""
        params = {
            'url': url,
            'key': self.api_key,
            'strategy': strategy.upper(),
            'category': ['PERFORMANCE', 'ACCESSIBILITY', 'BEST_PRACTICES', 'SEO']
        }
        response = requests.get(self.base_url, params=params)
        response.raise_for_status()
        return response.json()

    def analyze_desktop(self, url: str) -> Dict[str, Any]:
        """Analyze page speed and metrics for Desktop."""
        return self._analyze(url, strategy='DESKTOP')

    def analyze_mobile(self, url: str) -> Dict[str, Any]:
        """Analyze page speed and metrics for Mobile."""
        return self._analyze(url, strategy='MOBILE')

    def get_core_web_vitals(self, url: str, strategy: str = 'MOBILE') -> Dict[str, Any]:
        """
        Extract specifically the Core Web Vitals (LCP, FID, CLS, INP) 
        from the CrUX (Chrome User Experience Report) loading experience data.
        """
        data = self._analyze(url, strategy=strategy)
        if 'error' in data:
            return data

        loading_experience = data.get('loadingExperience', {}).get('metrics', {})
        lighthouse_audits = data.get('lighthouseResult', {}).get('audits', {})
        
        vitals = {
            "strategy": strategy,
            "field_data": {
                "LCP": loading_experience.get('LARGEST_CONTENTFUL_PAINT_MS'),
                "FID": loading_experience.get('FIRST_INPUT_DELAY_MS'),
                "CLS": loading_experience.get('CUMULATIVE_LAYOUT_SHIFT_SCORE'),
                "INP": loading_experience.get('INTERACTION_TO_NEXT_PAINT')
            },
            "lab_data": {
                "LCP": lighthouse_audits.get('largest-contentful-paint', {}).get('displayValue'),
                "TBT": lighthouse_audits.get('total-blocking-time', {}).get('displayValue'),
                "CLS": lighthouse_audits.get('cumulative-layout-shift', {}).get('displayValue'),
                "SpeedIndex": lighthouse_audits.get('speed-index', {}).get('displayValue')
            },
            "performance_score": data.get('lighthouseResult', {}).get('categories', {}).get('performance', {}).get('score', 0) * 100
        }
        
        return vitals

# Example usage string if executed directly
if __name__ == "__main__":
    print("Google Search Integration Module loaded successfully.")
    print("Contains: GoogleSearchConsoleClient, GoogleKnowledgeGraphClient, GoogleCustomSearchClient, GooglePageSpeedClient")
