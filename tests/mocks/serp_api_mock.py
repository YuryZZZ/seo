"""Mock SERP API for testing.

Provides a mock implementation of SERP API clients with support for
simulating latency, errors, and various response scenarios.
"""

import asyncio
import time
from typing import Dict, List, Optional, Any


class MockSERPAPI:
    """Mock SERP API client for testing.
    
    Simulates search engine result page queries with configurable
    latency, error conditions, and response customization.
    """
    
    def __init__(self):
        self.call_history: List[Dict[str, Any]] = []
        self._latency_ms: int = 0
        self._simulate_error: Optional[str] = None
        self._default_results: List[Dict] = []
    
    def search(self, keyword: str, location: str = None, engine: str = 'google') -> Dict:
        """Execute a mock search query.
        
        Args:
            keyword: Search query string
            location: Optional location for geo-targeted search
            engine: Search engine to query (default: google)
            
        Returns:
            Dict containing mock SERP results
            
        Raises:
            Exception: If error simulation is enabled
        """
        call_record = {
            'keyword': keyword, 
            'engine': engine,
            'location': location,
            'timestamp': time.time()
        }
        self.call_history.append(call_record)
        
        if self._latency_ms > 0:
            time.sleep(self._latency_ms / 1000)
        
        if self._simulate_error:
            raise Exception(self._simulate_error)
        
        return self._build_response(keyword, location, engine)
    
    def _build_response(self, keyword: str, location: str = None, engine: str = 'google') -> Dict:
        """Build a mock SERP response.
        
        Args:
            keyword: Search keyword
            location: Optional location
            engine: Search engine
            
        Returns:
            Dict with mock search results
        """
        return {
            'search_metadata': {
                'id': f'mock_search_{len(self.call_history)}',
                'engine': engine,
                'query': keyword,
                'location': location or 'default'
            },
            'organic_results': self._generate_organic_results(keyword),
            'ads': [],
            'knowledge_graph': None,
            'related_questions': self._generate_paa(keyword),
            'total_results': 1500000,
            'time_taken': self._latency_ms + 250
        }
    
    def _generate_organic_results(self, keyword: str) -> List[Dict]:
        """Generate mock organic search results.
        
        Args:
            keyword: Search keyword
            
        Returns:
            List of organic result dicts
        """
        base_url = f"https://example.com/{keyword.replace(' ', '-')}"
        return [
            {
                'position': i,
                'title': f'Result {i} for {keyword}',
                'link': f'{base_url}-{i}',
                'snippet': f'This is the description for result {i} about {keyword}...',
                'domain': 'example.com'
            }
            for i in range(1, 11)
        ]
    
    def _generate_paa(self, keyword: str) -> List[Dict]:
        """Generate mock 'People Also Ask' questions.
        
        Args:
            keyword: Search keyword
            
        Returns:
            List of PAA question dicts
        """
        return [
            {
                'question': f'What is {keyword}?',
                'snippet': f'{keyword} is an important topic with many aspects...',
                'title': 'Example Domain'
            },
            {
                'question': f'How to use {keyword}?',
                'snippet': f'Using {keyword} effectively requires understanding...',
                'title': 'Example Domain'
            },
            {
                'question': f'Why is {keyword} important?',
                'snippet': f'{keyword} matters because of its impact on...',
                'title': 'Example Domain'
            }
        ]
    
    def set_latency(self, ms: int) -> None:
        """Set artificial latency for responses.
        
        Args:
            ms: Milliseconds to delay responses
        """
        self._latency_ms = ms
    
    def simulate_rate_limit(self) -> None:
        """Enable rate limit error simulation."""
        self._simulate_error = "Rate limit exceeded"
    
    def simulate_timeout(self) -> None:
        """Enable timeout error simulation."""
        self._simulate_error = "Timeout"
    
    def simulate_api_error(self, message: str = "API Error") -> None:
        """Simulate a generic API error.
        
        Args:
            message: Error message to raise
        """
        self._simulate_error = message
    
    def clear_error(self) -> None:
        """Clear any error simulation."""
        self._simulate_error = None
    
    def build_serp_response(self, results: List[Dict], ads: List = None, features: Dict = None) -> Dict:
        """Build a custom SERP response with specified results.
        
        Args:
            results: List of organic result dicts
            ads: Optional list of ad results
            features: Optional dict of SERP features
            
        Returns:
            Complete SERP response dict
        """
        response = {
            'search_metadata': {
                'id': f'custom_search_{len(self.call_history)}',
                'engine': 'google',
                'query': 'custom'
            },
            'organic_results': results,
            'ads': ads or [],
            'total_results': len(results) * 100000,
            'time_taken': 150
        }
        if features:
            response.update(features)
        return response
    
    async def search_async(self, keyword: str, location: str = None, engine: str = 'google') -> Dict:
        """Execute an async mock search query.
        
        Args:
            keyword: Search query string
            location: Optional location for geo-targeted search
            engine: Search engine to query
            
        Returns:
            Dict containing mock SERP results
        """
        call_record = {
            'keyword': keyword,
            'engine': engine,
            'location': location,
            'timestamp': time.time(),
            'async': True
        }
        self.call_history.append(call_record)
        
        if self._latency_ms > 0:
            await asyncio.sleep(self._latency_ms / 1000)
        
        if self._simulate_error:
            raise Exception(self._simulate_error)
        
        return self._build_response(keyword, location, engine)
    
    def get_call_count(self) -> int:
        """Get total number of API calls made.
        
        Returns:
            Number of calls in history
        """
        return len(self.call_history)
    
    def get_last_call(self) -> Optional[Dict]:
        """Get the most recent API call details.
        
        Returns:
            Last call dict or None if no calls
        """
        return self.call_history[-1] if self.call_history else None
    
    def reset_history(self) -> None:
        """Clear call history."""
        self.call_history = []
