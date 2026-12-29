"""Pinterest API v5 Integration for SEO image optimization."""
import os
import time
import hashlib
import logging
from typing import Dict, Any, List, Optional
from dataclasses import dataclass
import aiohttp
import asyncio

logger = logging.getLogger(__name__)


@dataclass
class PinterestPin:
    """Represents a Pinterest pin."""
    id: str
    title: str
    description: str
    link: str
    media_url: str
    board_id: str
    created_at: str


class PinterestV5Client:
    """
    Pinterest API v5 client for SEO-optimized pin creation.
    
    Key SEO factors:
    - Title = 40% ranking power (max 100 chars)
    - Description = 30% ranking power (max 500 chars)
    - Optimal aspect ratio: 2:3 (1000x1500px)
    - Optimal posting: 3-5 pins daily
    """
    
    API_BASE = "https://api.pinterest.com/v5"
    
    def __init__(
        self,
        access_token: Optional[str] = None,
        app_id: Optional[str] = None,
        app_secret: Optional[str] = None
    ):
        self.access_token = access_token or os.environ.get("PINTEREST_ACCESS_TOKEN")
        self.app_id = app_id or os.environ.get("PINTEREST_APP_ID")
        self.app_secret = app_secret or os.environ.get("PINTEREST_APP_SECRET")
        self.rate_limiter = RateLimiter(200, 3600)  # 200 requests/hour
        self._session: Optional[aiohttp.ClientSession] = None
        
    async def _get_session(self) -> aiohttp.ClientSession:
        if self._session is None or self._session.closed:
            self._session = aiohttp.ClientSession(
                headers={
                    "Authorization": f"Bearer {self.access_token}",
                    "Content-Type": "application/json"
                }
            )
        return self._session
    
    async def close(self):
        if self._session and not self._session.closed:
            await self._session.close()
    
    def get_oauth_url(self, redirect_uri: str, scope: str = "boards:read,pins:read,pins:write,user_accounts:read") -> str:
        """Generate OAuth 2.0 authorization URL."""
        return (
            f"https://www.pinterest.com/oauth/?"
            f"client_id={self.app_id}&"
            f"redirect_uri={redirect_uri}&"
            f"response_type=code&"
            f"scope={scope}"
        )
    
    async def exchange_code_for_token(self, code: str, redirect_uri: str) -> Dict[str, Any]:
        """Exchange authorization code for access token."""
        session = await self._get_session()
        
        async with session.post(
            f"{self.API_BASE}/oauth/token",
            json={
                "grant_type": "authorization_code",
                "code": code,
                "redirect_uri": redirect_uri
            },
            auth=aiohttp.BasicAuth(self.app_id, self.app_secret)
        ) as response:
            return await response.json()
    
    async def create_pin(
        self,
        title: str,
        description: str,
        board_id: str,
        media_source: str,
        link: Optional[str] = None,
        alt_text: Optional[str] = None
    ) -> PinterestPin:
        """
        Create a new pin with SEO-optimized content.
        
        Args:
            title: Pin title (max 100 chars, 40% ranking power)
            description: Pin description (max 500 chars)
            board_id: Target board ID
            media_source: Image URL or base64 data
            link: Destination URL
            alt_text: Accessibility text
        """
        await self.rate_limiter.acquire()
        session = await self._get_session()
        
        payload = {
            "title": title[:100],
            "description": description[:500],
            "board_id": board_id,
            "media_source": {
                "source_type": "image_url",
                "url": media_source
            } if media_source.startswith("http") else {
                "source_type": "image_base64",
                "content_type": "image/jpeg",
                "data": media_source
            }
        }
        
        if link:
            payload["link"] = link
        if alt_text:
            payload["alt_text"] = alt_text[:500]
            
        async with session.post(f"{self.API_BASE}/pins", json=payload) as response:
            data = await response.json()
            return PinterestPin(
                id=data["id"],
                title=title,
                description=description,
                link=link or "",
                media_url=media_source,
                board_id=board_id,
                created_at=data.get("created_at", "")
            )
    
    async def get_boards(self, page_size: int = 25) -> List[Dict[str, Any]]:
        """Get all boards for authenticated user."""
        await self.rate_limiter.acquire()
        session = await self._get_session()
        
        boards = []
        bookmark = None
        
        while True:
            params = {"page_size": page_size}
            if bookmark:
                params["bookmark"] = bookmark
                
            async with session.get(f"{self.API_BASE}/boards", params=params) as response:
                data = await response.json()
                boards.extend(data.get("items", []))
                
                bookmark = data.get("bookmark")
                if not bookmark:
                    break
                    
        return boards
    
    async def create_board(
        self,
        name: str,
        description: Optional[str] = None,
        privacy: str = "PUBLIC"
    ) -> Dict[str, Any]:
        """Create a new board."""
        await self.rate_limiter.acquire()
        session = await self._get_session()
        
        payload = {
            "name": name,
            "privacy": privacy
        }
        if description:
            payload["description"] = description
            
        async with session.post(f"{self.API_BASE}/boards", json=payload) as response:
            return await response.json()
    
    async def get_pin_analytics(
        self,
        pin_id: str,
        start_date: str,
        end_date: str,
        metric_types: List[str] = None
    ) -> Dict[str, Any]:
        """Get analytics for a specific pin."""
        await self.rate_limiter.acquire()
        session = await self._get_session()
        
        if metric_types is None:
            metric_types = [
                "IMPRESSION_1",
                "SAVE_1",
                "PIN_CLICK_1",
                "OUTBOUND_CLICK_1"
            ]
            
        params = {
            "start_date": start_date,
            "end_date": end_date,
            "metric_types": ",".join(metric_types)
        }
        
        async with session.get(
            f"{self.API_BASE}/pins/{pin_id}/analytics",
            params=params
        ) as response:
            return await response.json()


class SEOOptimizer:
    """Optimizes Pinterest content for SEO."""
    
    @staticmethod
    def optimize_title(keyword: str, context: str = "") -> str:
        """
        Optimize pin title for SEO.
        
        Title = 40% ranking power.
        - Keyword at start
        - Max 100 chars
        - Action words increase CTR
        """
        action_words = ["Complete", "Ultimate", "Best", "Top", "Essential", "Guide"]
        action = action_words[hash(keyword) % len(action_words)]
        
        title = f"{action} {keyword}"
        if context:
            remaining = 100 - len(title) - 3
            title = f"{title} - {context[:remaining]}"
            
        return title[:100]
    
    @staticmethod
    def optimize_description(
        keyword: str,
        content_summary: str,
        call_to_action: str = "Read more"
    ) -> str:
        """
        Optimize pin description for SEO.
        
        Description = 30% ranking power.
        - Max 500 chars
        - Include keyword 2-3 times
        - Add hashtags (3-5)
        - Include CTA
        """
        parts = [
            f"Discover {keyword}",
            content_summary[:200],
            call_to_action,
            f"#{keyword.replace(' ', '')} #SEO #Marketing"
        ]
        
        description = " | ".join(parts)
        return description[:500]
    
    @staticmethod
    def optimize_image_dimensions(width: int = 1000, height: int = 1500) -> Dict[str, int]:
        """
        Get optimal image dimensions.
        
        - Optimal aspect ratio: 2:3
        - Recommended: 1000x1500px
        - Min: 600x900px
        """
        return {
            "width": width,
            "height": height,
            "aspect_ratio": "2:3",
            "format": "JPEG or PNG"
        }
    
    @staticmethod
    def get_optimal_schedule() -> Dict[str, Any]:
        """
        Get optimal pinning schedule.
        
        - 3-5 pins daily optimal
        - Best times: 2-4 PM, 8-11 PM EST
        - Spread throughout day
        """
        return {
            "daily_pins": "3-5",
            "best_times": ["2:00 PM", "4:00 PM", "8:00 PM", "11:00 PM"],
            "timezone": "EST",
            "spacing_minutes": 30
        }


class RateLimiter:
    """Token bucket rate limiter."""
    
    def __init__(self, rate: int, period: int):
        self.rate = rate
        self.period = period
        self.tokens = rate
        self.last_update = time.time()
        self._lock = asyncio.Lock()
    
    async def acquire(self):
        """Acquire a token, waiting if necessary."""
        async with self._lock:
            now = time.time()
            elapsed = now - self.last_update
            
            # Replenish tokens
            self.tokens = min(
                self.rate,
                self.tokens + (elapsed * self.rate / self.period)
            )
            self.last_update = now
            
            if self.tokens < 1:
                wait_time = (1 - self.tokens) * self.period / self.rate
                await asyncio.sleep(wait_time)
                self.tokens = 0
            else:
                self.tokens -= 1


def apply_for_standard_access() -> Dict[str, str]:
    """
    Helper to apply for Standard access.
    
    Standard access required for:
    - Read/write pins
    - Access analytics
    - More API calls
    """
    return {
        "application_url": "https://developers.pinterest.com/apps/",
        "requirements": [
            "Valid business account",
            "Privacy policy URL",
            "Terms of service URL",
            "App description",
            "Use case documentation"
        ],
        "review_time": "1-3 business days",
        "documentation": "https://developers.pinterest.com/docs/getting-started/standard-access/"
    }
