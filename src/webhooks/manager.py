"""Webhook Subscription Manager for SEO/GEO Framework.

Manages webhook subscriptions, event emission, and delivery tracking.
"""

import asyncio
import json
import uuid
import hmac
import hashlib
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Any
from datetime import datetime, timezone

import aiohttp


@dataclass
class WebhookSubscription:
    """Represents a webhook subscription."""
    id: str
    url: str
    events: List[str]
    secret: str
    active: bool = True
    created_at: str = field(default_factory=lambda: datetime.now(timezone.utc).isoformat())
    metadata: Dict[str, Any] = field(default_factory=dict)


@dataclass
class DeliveryResult:
    """Result of a webhook delivery attempt."""
    subscription_id: str
    url: str
    event_type: str
    success: bool
    status_code: Optional[int] = None
    error: Optional[str] = None
    timestamp: str = field(default_factory=lambda: datetime.now(timezone.utc).isoformat())


class WebhookManager:
    """Manages webhook subscriptions and event emission."""
    
    def __init__(self) -> None:
        """Initialize the webhook manager."""
        self._subscriptions: Dict[str, WebhookSubscription] = {}
        self._session: Optional[aiohttp.ClientSession] = None
    
    async def _get_session(self) -> aiohttp.ClientSession:
        """Get or create aiohttp session."""
        if self._session is None or self._session.closed:
            self._session = aiohttp.ClientSession()
        return self._session
    
    def subscribe(self, url: str, events: List[str], secret: str = "") -> str:
        """Create a new webhook subscription.
        
        Args:
            url: The webhook endpoint URL
            events: List of event types to subscribe to
            secret: Optional secret for HMAC signature
            
        Returns:
            Subscription ID
        """
        subscription_id = str(uuid.uuid4())
        subscription = WebhookSubscription(
            id=subscription_id,
            url=url,
            events=events,
            secret=secret,
            active=True
        )
        self._subscriptions[subscription_id] = subscription
        return subscription_id
    
    def unsubscribe(self, subscription_id: str) -> bool:
        """Remove a webhook subscription.
        
        Args:
            subscription_id: The subscription ID to remove
            
        Returns:
            True if removed, False if not found
        """
        if subscription_id in self._subscriptions:
            del self._subscriptions[subscription_id]
            return True
        return False
    
    def _generate_signature(self, payload: Dict[str, Any], secret: str) -> str:
        """Generate HMAC signature for webhook payload.
        
        Args:
            payload: The webhook payload
            secret: The secret key
            
        Returns:
            Hex-encoded HMAC signature
        """
        if not secret:
            return ""
        payload_bytes = json.dumps(payload, sort_keys=True).encode('utf-8')
        return hmac.new(
            secret.encode('utf-8'),
            payload_bytes,
            hashlib.sha256
        ).hexdigest()
    
    async def _send_webhook(
        self,
        subscription: WebhookSubscription,
        event_type: str,
        payload: Dict[str, Any]
    ) -> DeliveryResult:
        """Send webhook to a single subscription.
        
        Args:
            subscription: The subscription to send to
            event_type: The type of event
            payload: The event payload
            
        Returns:
            DeliveryResult with status
        """
        headers = {
            "Content-Type": "application/json",
            "X-Webhook-Event": event_type,
            "X-Webhook-ID": subscription.id
        }
        
        if subscription.secret:
            signature = self._generate_signature(payload, subscription.secret)
            headers["X-Webhook-Signature"] = f"sha256={signature}"
        
        full_payload = {
            "event": event_type,
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "data": payload
        }
        
        try:
            session = await self._get_session()
            async with session.post(
                subscription.url,
                json=full_payload,
                headers=headers,
                timeout=aiohttp.ClientTimeout(total=30)
            ) as response:
                success = 200 <= response.status < 300
                return DeliveryResult(
                    subscription_id=subscription.id,
                    url=subscription.url,
                    event_type=event_type,
                    success=success,
                    status_code=response.status
                )
        except asyncio.TimeoutError:
            return DeliveryResult(
                subscription_id=subscription.id,
                url=subscription.url,
                event_type=event_type,
                success=False,
                error="Timeout"
            )
        except Exception as e:
            return DeliveryResult(
                subscription_id=subscription.id,
                url=subscription.url,
                event_type=event_type,
                success=False,
                error=str(e)
            )
    
    async def emit(self, event_type: str, payload: Dict[str, Any]) -> List[DeliveryResult]:
        """Emit an event to all matching subscriptions.
        
        Args:
            event_type: The type of event to emit
            payload: The event payload
            
        Returns:
            List of delivery results
        """
        matching_subs = [
            sub for sub in self._subscriptions.values()
            if sub.active and event_type in sub.events
        ]
        
        if not matching_subs:
            return []
        
        tasks = [
            self._send_webhook(sub, event_type, payload)
            for sub in matching_subs
        ]
        
        results = await asyncio.gather(*tasks, return_exceptions=True)
        
        processed_results: List[DeliveryResult] = []
        for result in results:
            if isinstance(result, Exception):
                processed_results.append(DeliveryResult(
                    subscription_id="unknown",
                    url="unknown",
                    event_type=event_type,
                    success=False,
                    error=str(result)
                ))
            else:
                processed_results.append(result)
        
        return processed_results
    
    def list_subscriptions(self, event_type: Optional[str] = None) -> List[WebhookSubscription]:
        """List all subscriptions, optionally filtered by event type.
        
        Args:
            event_type: Optional event type to filter by
            
        Returns:
            List of matching subscriptions
        """
        subs = list(self._subscriptions.values())
        if event_type:
            subs = [sub for sub in subs if event_type in sub.events]
        return subs
    
    def toggle_subscription(self, subscription_id: str, active: bool) -> bool:
        """Enable or disable a subscription.
        
        Args:
            subscription_id: The subscription ID
            active: True to enable, False to disable
            
        Returns:
            True if found and updated, False otherwise
        """
        if subscription_id in self._subscriptions:
            self._subscriptions[subscription_id].active = active
            return True
        return False
    
    def get_subscription(self, subscription_id: str) -> Optional[WebhookSubscription]:
        """Get a specific subscription by ID.
        
        Args:
            subscription_id: The subscription ID
            
        Returns:
            The subscription or None if not found
        """
        return self._subscriptions.get(subscription_id)
    
    async def close(self) -> None:
        """Close the HTTP session."""
        if self._session and not self._session.closed:
            await self._session.close()
