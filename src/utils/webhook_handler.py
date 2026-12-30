import hmac
import hashlib
import json
import time
from dataclasses import dataclass
from typing import Optional, Dict, Callable, Literal, Any, Union
from datetime import datetime, timedelta, timezone


@dataclass
class WebhookResult:
    """Result of webhook processing."""
    status: Literal['processed', 'duplicate', 'invalid_signature', 'error']
    event_id: Optional[str] = None
    error_message: Optional[str] = None


class WebhookSignatureVerifier:
    """HMAC signature verifier for webhook payloads."""
    
    SUPPORTED_ALGORITHMS = {'sha256', 'sha384', 'sha512'}
    
    def __init__(self, secret: str, algorithm: str = 'sha256'):
        if algorithm not in self.SUPPORTED_ALGORITHMS:
            raise ValueError(f"Unsupported algorithm: {algorithm}. Use one of {self.SUPPORTED_ALGORITHMS}")
        self._secret = secret.encode('utf-8')
        self._algorithm = algorithm
    
    def verify_signature(self, payload: bytes, signature: str) -> bool:
        """
        Verify HMAC signature using constant-time comparison.
        
        Args:
            payload: Raw payload bytes
            signature: Expected signature (hex-encoded)
            
        Returns:
            True if signature is valid, False otherwise
        """
        if not signature:
            return False
        
        expected_sig = self.generate_signature(payload)
        # Use hmac.compare_digest for constant-time comparison to prevent timing attacks
        return hmac.compare_digest(expected_sig, signature)
    
    def generate_signature(self, payload: bytes) -> str:
        """
        Generate HMAC signature for payload.
        
        Args:
            payload: Raw payload bytes
            
        Returns:
            Hex-encoded signature string
        """
        hash_func = getattr(hashlib, self._algorithm)
        signature = hmac.new(self._secret, payload, hash_func).hexdigest()
        return signature


class WebhookHandler:
    """
    Webhook handler with signature verification and idempotency support.
    
    Features:
    - HMAC signature verification with configurable algorithm
    - Idempotency checking with TTL (prevents duplicate processing)
    - Event type routing to registered handlers
    """
    
    DEFAULT_TTL_SECONDS = 24 * 60 * 60  # 24 hours
    
    def __init__(
        self, 
        secret: str, 
        idempotency_store: Optional[Dict[str, Any]] = None,
        ttl_seconds: int = DEFAULT_TTL_SECONDS
    ):
        """
        Initialize webhook handler.
        
        Args:
            secret: Shared secret for signature verification
            idempotency_store: Optional external store for idempotency keys
                              (defaults to in-memory dict)
            ttl_seconds: TTL for idempotency keys (default 24 hours)
        """
        self._verifier = WebhookSignatureVerifier(secret)
        self._idempotency_store = idempotency_store if idempotency_store is not None else {}
        self._ttl_seconds = ttl_seconds
        self._handlers: Dict[str, Callable] = {}
    
    def process_webhook(
        self, 
        payload: Union[Dict, str, bytes], 
        headers: Dict[str, str], 
        signature: Optional[str] = None
    ) -> WebhookResult:
        """
        Process webhook with signature and idempotency checks.
        
        Args:
            payload: Webhook payload (dict, str, or bytes)
            headers: HTTP headers dict
            signature: Optional signature (if not in headers)
            
        Returns:
            WebhookResult with processing status
        """
        try:
            # Normalize payload to bytes and dict
            if isinstance(payload, dict):
                payload_dict = payload
                payload_bytes = json.dumps(payload, separators=(',', ':')).encode('utf-8')
            elif isinstance(payload, str):
                payload_bytes = payload.encode('utf-8')
                payload_dict = json.loads(payload)
            else:
                payload_bytes = payload
                payload_dict = json.loads(payload.decode('utf-8'))
            
            # Get signature from headers if not provided
            if signature is None:
                signature = headers.get('X-Signature') or headers.get('X-Hub-Signature-256') or headers.get('Signature')
            
            # Verify signature
            if signature and not self._verifier.verify_signature(payload_bytes, signature):
                return WebhookResult(
                    status='invalid_signature',
                    error_message='Signature verification failed'
                )
            
            # Get event ID for idempotency
            event_id = payload_dict.get('id') or payload_dict.get('event_id') or headers.get('X-Event-ID')
            if not event_id:
                # Generate event ID from payload hash if not present
                event_id = hashlib.sha256(payload_bytes).hexdigest()[:16]
            
            # Check idempotency
            if self._check_idempotency(event_id):
                return WebhookResult(
                    status='duplicate',
                    event_id=event_id
                )
            
            # Get event type and find handler
            event_type = payload_dict.get('type') or payload_dict.get('event_type') or headers.get('X-Event-Type', 'default')
            
            handler = self._handlers.get(event_type) or self._handlers.get('default')
            if handler:
                try:
                    handler(payload_dict, headers)
                except Exception as e:
                    return WebhookResult(
                        status='error',
                        event_id=event_id,
                        error_message=f"Handler error: {str(e)}"
                    )
            
            # Mark as processed
            self._mark_processed(event_id)
            
            return WebhookResult(
                status='processed',
                event_id=event_id
            )
            
        except json.JSONDecodeError as e:
            return WebhookResult(
                status='error',
                error_message=f"Invalid JSON payload: {str(e)}"
            )
        except Exception as e:
            return WebhookResult(
                status='error',
                error_message=f"Processing error: {str(e)}"
            )
    
    def _check_idempotency(self, key: str) -> bool:
        """
        Check if event was already processed.
        
        Args:
            key: Idempotency key (event ID)
            
        Returns:
            True if already processed, False if new
        """
        if key not in self._idempotency_store:
            return False
        
        stored = self._idempotency_store[key]
        
        # Handle tuple format (timestamp, data)
        if isinstance(stored, tuple):
            timestamp, _ = stored
        else:
            timestamp = stored.get('timestamp', 0) if isinstance(stored, dict) else stored
        
        # Check TTL
        current_time = time.time()
        if current_time - timestamp > self._ttl_seconds:
            # Expired, remove it
            del self._idempotency_store[key]
            return False
        
        return True
    
    def _mark_processed(self, key: str) -> None:
        """
        Mark event as processed with current timestamp.
        
        Args:
            key: Idempotency key (event ID)
        """
        self._idempotency_store[key] = {
            'timestamp': time.time(),
            'processed_at': datetime.now(timezone.utc).isoformat()
        }
    
    def register_handler(self, event_type: str, handler_func: Callable[[Dict, Dict], Any]) -> None:
        """
        Register handler for event type.
        
        Args:
            event_type: Event type string (e.g., 'user.created', 'order.completed')
            handler_func: Function that takes (payload_dict, headers) as arguments
        """
        self._handlers[event_type] = handler_func
    
    def unregister_handler(self, event_type: str) -> bool:
        """
        Unregister handler for event type.
        
        Args:
            event_type: Event type to unregister
            
        Returns:
            True if handler was removed, False if not found
        """
        if event_type in self._handlers:
            del self._handlers[event_type]
            return True
        return False
    
    def clear_expired(self) -> int:
        """
        Clear expired idempotency entries.
        
        Returns:
            Number of entries cleared
        """
        current_time = time.time()
        expired_keys = [
            k for k, v in self._idempotency_store.items()
            if isinstance(v, dict) and current_time - v.get('timestamp', 0) > self._ttl_seconds
        ]
        
        for key in expired_keys:
            del self._idempotency_store[key]
        
        return len(expired_keys)
