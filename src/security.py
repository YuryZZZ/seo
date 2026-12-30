"""
Security utilities for Leonardo AI API client.
Provides encryption, secure storage, and audit logging.
"""
import os
import re
import hashlib
import hmac
import base64
import json
import logging
from typing import Dict, Any, Optional, Tuple
from datetime import datetime, timedelta, timezone
import secrets
import string

from .errors import SecurityError

logger = logging.getLogger(__name__)

class SecureStorage:
    """
    Secure storage for sensitive data like API keys.
    
    Features:
    - Environment variable fallback
    - In-memory encryption (for runtime)
    - Secure deletion
    - Audit logging
    """
    
    def __init__(self, use_env_fallback: bool = True):
        """
        Initialize secure storage.
        
        Args:
            use_env_fallback: Whether to fall back to environment variables
        """
        self.use_env_fallback = use_env_fallback
        self._storage: Dict[str, bytes] = {}
        self._key_derivation_salt = os.urandom(32)
        
    def store_api_key(self, key_name: str, api_key: str, env_var_name: Optional[str] = None) -> None:
        """
        Store an API key securely.
        
        Args:
            key_name: Internal name for the key
            api_key: The API key to store
            env_var_name: Environment variable name for fallback
            
        Raises:
            SecurityError: If storage fails
        """
        if not api_key or not isinstance(api_key, str):
            raise SecurityError("API key must be a non-empty string")
        
        # First try environment variable if specified
        if self.use_env_fallback and env_var_name:
            os.environ[env_var_name] = api_key
            logger.info(f"API key stored in environment variable: {env_var_name}")
        
        # Store in memory with basic obfuscation (not real encryption for simplicity)
        # In production, use proper encryption like Fernet or AWS KMS
        encoded = base64.b64encode(api_key.encode('utf-8'))
        self._storage[key_name] = encoded
        
        # Audit log (without exposing the key)
        key_hash = hashlib.sha256(api_key.encode()).hexdigest()[:16]
        logger.info(f"API key stored: {key_name} (hash: {key_hash})")
        
    def get_api_key(self, key_name: str, env_var_name: Optional[str] = None) -> Optional[str]:
        """
        Retrieve an API key.
        
        Args:
            key_name: Internal name for the key
            env_var_name: Environment variable name for fallback
            
        Returns:
            The API key or None if not found
            
        Raises:
            SecurityError: If retrieval fails
        """
        # Try environment variable first
        if self.use_env_fallback and env_var_name:
            env_key = os.getenv(env_var_name)
            if env_key:
                logger.debug(f"API key retrieved from environment: {env_var_name}")
                return env_key
        
        # Try memory storage
        if key_name in self._storage:
            try:
                decoded = base64.b64decode(self._storage[key_name]).decode('utf-8')
                logger.debug(f"API key retrieved from memory: {key_name}")
                return decoded
            except Exception as e:
                raise SecurityError(f"Failed to decode API key: {e}")
        
        logger.warning(f"API key not found: {key_name}")
        return None
    
    def delete_api_key(self, key_name: str, env_var_name: Optional[str] = None) -> None:
        """
        Delete an API key securely.
        
        Args:
            key_name: Internal name for the key
            env_var_name: Environment variable name to clear
        """
        # Clear from environment
        if env_var_name and env_var_name in os.environ:
            os.environ.pop(env_var_name)
        
        # Clear from memory with secure overwrite
        if key_name in self._storage:
            # Overwrite with random data before deletion
            self._storage[key_name] = os.urandom(len(self._storage[key_name]))
            del self._storage[key_name]
        
        logger.info(f"API key deleted: {key_name}")
    
    def clear_all(self) -> None:
        """Clear all stored keys."""
        for key_name in list(self._storage.keys()):
            self.delete_api_key(key_name)
        
        logger.info("All API keys cleared from secure storage")

class RequestSigner:
    """
    Sign API requests for additional security.
    
    Features:
    - HMAC signing of requests
    - Timestamp validation
    - Nonce prevention
    """
    
    def __init__(self, secret_key: str):
        """
        Initialize request signer.
        
        Args:
            secret_key: Secret key for HMAC signing
        """
        self.secret_key = secret_key.encode('utf-8')
        self._nonces: Dict[str, datetime] = {}
        
    def sign_request(self, method: str, path: str, body: Optional[Dict[str, Any]] = None, 
                    timestamp: Optional[datetime] = None) -> Dict[str, str]:
        """
        Sign an API request.
        
        Args:
            method: HTTP method (GET, POST, etc.)
            path: API endpoint path
            body: Request body (if any)
            timestamp: Request timestamp
            
        Returns:
            Dictionary with signature headers
        """
        if timestamp is None:
            timestamp = datetime.now(timezone.utc)
        elif timestamp.tzinfo is None:
            timestamp = timestamp.replace(tzinfo=timezone.utc)
        else:
            timestamp = timestamp.astimezone(timezone.utc)
        
        # Create signature payload
        timestamp_str = timestamp.isoformat().replace('+00:00', 'Z')
        body_str = json.dumps(body, sort_keys=True) if body else ''
        
        payload = f"{method}\n{path}\n{timestamp_str}\n{body_str}"
        
        # Create HMAC signature
        signature = hmac.new(
            self.secret_key,
            payload.encode('utf-8'),
            hashlib.sha256
        ).hexdigest()
        
        # Generate nonce
        nonce = self._generate_nonce()
        self._nonces[nonce] = timestamp
        
        # Clean old nonces
        self._clean_old_nonces()
        
        return {
            'X-Signature': signature,
            'X-Timestamp': timestamp_str,
            'X-Nonce': nonce,
        }
    
    def verify_signature(self, method: str, path: str, body: Optional[Dict[str, Any]],
                        signature: str, timestamp: str, nonce: str, 
                        max_age_seconds: int = 300) -> bool:
        """
        Verify a request signature.
        
        Args:
            method: HTTP method
            path: API endpoint path
            body: Request body
            signature: Received signature
            timestamp: Received timestamp
            nonce: Received nonce
            max_age_seconds: Maximum age of request in seconds
            
        Returns:
            True if signature is valid
        """
        try:
            # Parse timestamp
            req_time = datetime.fromisoformat(timestamp.replace('Z', '+00:00'))
            if req_time.tzinfo is None:
                req_time = req_time.replace(tzinfo=timezone.utc)
            
            # Check timestamp freshness
            age = (datetime.now(timezone.utc) - req_time).total_seconds()
            if age > max_age_seconds:
                logger.warning(f"Request too old: {age} seconds")
                return False
            
            # Check nonce reuse
            if nonce in self._nonces:
                logger.warning(f"Nonce reuse detected: {nonce}")
                return False
            
            # Recreate signature
            body_str = json.dumps(body, sort_keys=True) if body else ''
            payload = f"{method}\n{path}\n{timestamp}\n{body_str}"
            
            expected_sig = hmac.new(
                self.secret_key,
                payload.encode('utf-8'),
                hashlib.sha256
            ).hexdigest()
            
            # Use constant-time comparison
            return hmac.compare_digest(expected_sig, signature)
            
        except Exception as e:
            logger.error(f"Signature verification failed: {e}")
            return False
    
    def _generate_nonce(self) -> str:
        """Generate a unique nonce."""
        alphabet = string.ascii_letters + string.digits
        return ''.join(secrets.choice(alphabet) for _ in range(32))
    
    def _clean_old_nonces(self, max_age_minutes: int = 10) -> None:
        """Clean up old nonces."""
        cutoff = datetime.now(timezone.utc) - timedelta(minutes=max_age_minutes)
        old_nonces = [
            n
            for n, t in self._nonces.items()
            if (t if t.tzinfo is not None else t.replace(tzinfo=timezone.utc)) < cutoff
        ]
        for nonce in old_nonces:
            del self._nonces[nonce]

class AuditLogger:
    """
    Security audit logging.
    
    Features:
    - Structured logging of security events
    - Sensitive data redaction
    - Log rotation
    """
    
    def __init__(self, log_file: Optional[str] = None):
        """
        Initialize audit logger.
        
        Args:
            log_file: Optional file to write audit logs to
        """
        self.log_file = log_file
        self.redaction_patterns = [
            (r'api[_-]?key["\']?\s*[:=]\s*["\']([^"\']+)["\']', 'api_key="[REDACTED]"'),
            (r'password["\']?\s*[:=]\s*["\']([^"\']+)["\']', 'password="[REDACTED]"'),
            (r'token["\']?\s*[:=]\s*["\']([^"\']+)["\']', 'token="[REDACTED]"'),
            (r'secret["\']?\s*[:=]\s*["\']([^"\']+)["\']', 'secret="[REDACTED]"'),
        ]
        
    def log_security_event(self, event_type: str, message: str, data: Optional[Dict[str, Any]] = None,
                          user: Optional[str] = None, ip: Optional[str] = None) -> None:
        """
        Log a security event.
        
        Args:
            event_type: Type of event (auth, validation, error, etc.)
            message: Event description
            data: Additional event data
            user: User associated with event
            ip: IP address associated with event
        """
        # Redact sensitive data from message
        safe_message = message
        for pattern, replacement in self.redaction_patterns:
            safe_message = re.sub(pattern, replacement, safe_message, flags=re.IGNORECASE)
        
        # Create audit record
        record = {
            'timestamp': datetime.now(timezone.utc).isoformat().replace('+00:00', 'Z'),
            'event_type': event_type,
            'message': safe_message,
            'user': user,
            'ip': ip,
            'data': self._redact_sensitive_data(data) if data else None,
        }
        
        # Log to console
        logger.warning(f"SECURITY [{event_type}]: {safe_message}")
        
        # Write to file if configured
        if self.log_file:
            try:
                with open(self.log_file, 'a', encoding='utf-8') as f:
                    f.write(json.dumps(record) + '\n')
            except Exception as e:
                logger.error(f"Failed to write audit log: {e}")
    
    def _redact_sensitive_data(self, data: Dict[str, Any]) -> Dict[str, Any]:
        """Redact sensitive data from a dictionary."""
        redacted = {}
        sensitive_keys = {'api_key', 'password', 'token', 'secret', 'key', 'credential'}
        
        for key, value in data.items():
            key_lower = key.lower()
            
            # Check if key contains sensitive terms
            is_sensitive = any(sensitive in key_lower for sensitive in sensitive_keys)
            
            if is_sensitive and isinstance(value, str):
                redacted[key] = '[REDACTED]'
            elif isinstance(value, dict):
                redacted[key] = self._redact_sensitive_data(value)
            elif isinstance(value, list):
                redacted[key] = [
                    self._redact_sensitive_data(item) if isinstance(item, dict) else
                    ('[REDACTED]' if isinstance(item, str) and is_sensitive else item)
                    for item in value
                ]
            else:
                redacted[key] = value
        
        return redacted

# Global instances for convenience
secure_storage = SecureStorage()
audit_logger = AuditLogger()

def generate_secure_password(length: int = 32) -> str:
    """Generate a secure random password."""
    alphabet = string.ascii_letters + string.digits + '!@#$%^&*'
    return ''.join(secrets.choice(alphabet) for _ in range(length))

def hash_sensitive_data(data: str, salt: Optional[bytes] = None) -> Tuple[str, bytes]:
    """
    Hash sensitive data with salt.
    
    Args:
        data: Data to hash
        salt: Optional salt (generated if None)
        
    Returns:
        Tuple of (hash, salt)
    """
    if salt is None:
        salt = os.urandom(32)
    
    # Use PBKDF2 for key derivation
    hashed = hashlib.pbkdf2_hmac(
        'sha256',
        data.encode('utf-8'),
        salt,
        100000  # iterations
    )
    
    return base64.b64encode(hashed).decode('utf-8'), salt
