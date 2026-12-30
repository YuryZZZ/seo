"""Tenant Isolation for SEO/GEO Framework.
Provides data isolation and encryption for multi-tenant environments.
"""
import hashlib
import json
import logging
from typing import Dict, Any, List, Optional
from datetime import datetime, timezone
import uuid

try:
    from cryptography.fernet import Fernet
    from cryptography.hazmat.primitives import hashes
    from cryptography.hazmat.primitives.kdf.pbkdf2 import PBKDF2HMAC
    import base64
    CRYPTOGRAPHY_AVAILABLE = True
except ImportError:
    CRYPTOGRAPHY_AVAILABLE = False
    logger = logging.getLogger(__name__)
    logger.warning("cryptography module not available. Using fallback encryption.")

logger = logging.getLogger(__name__)

class TenantIsolation:
    """Provides data isolation and encryption for tenants."""
    
    def __init__(self, tenant_id: str) -> None:
        """Initialize tenant isolation.
        
        Args:
            tenant_id: Tenant ID for isolation
        """
        self.tenant_id = tenant_id
        self._encryption_key = self._generate_encryption_key(tenant_id)
        self._audit_log: List[Dict[str, Any]] = []
        
        if CRYPTOGRAPHY_AVAILABLE:
            self._cipher = Fernet(self._encryption_key)
        else:
            self._cipher = None
        
        logger.info(f"TenantIsolation initialized for tenant: {tenant_id}")
    
    def _generate_encryption_key(self, tenant_id: str) -> bytes:
        """Generate encryption key from tenant ID.
        
        Args:
            tenant_id: Tenant ID to derive key from
            
        Returns:
            Encryption key bytes
        """
        if CRYPTOGRAPHY_AVAILABLE:
            # Use PBKDF2 to derive key from tenant ID
            salt = b'seo_geo_framework_salt'  # In production, use unique salt per tenant
            kdf = PBKDF2HMAC(
                algorithm=hashes.SHA256(),
                length=32,
                salt=salt,
                iterations=100000,
            )
            key = base64.urlsafe_b64encode(kdf.derive(tenant_id.encode()))
            return key
        else:
            # Fallback: simple hash-based key
            key = hashlib.sha256(tenant_id.encode()).digest()[:32]
            # Pad to 32 bytes if needed
            return key.ljust(32, b'0')
    
    def filter_query(self, query: str) -> str:
        """Filter database query to include tenant isolation.
        
        Args:
            query: Original SQL query
            
        Returns:
            Filtered query with tenant constraint
        """
        # Simple example: add WHERE clause for tenant_id
        # This is a simplistic implementation - real implementation would depend on ORM/query builder
        query_lower = query.lower()
        
        if 'where' in query_lower:
            # Insert tenant filter into existing WHERE clause
            where_pos = query_lower.find('where') + 5
            return query[:where_pos] + f' tenant_id = "{self.tenant_id}" AND' + query[where_pos:]
        else:
            # Add WHERE clause
            if 'group by' in query_lower:
                group_pos = query_lower.find('group by')
                return query[:group_pos] + f' WHERE tenant_id = "{self.tenant_id}" ' + query[group_pos:]
            elif 'order by' in query_lower:
                order_pos = query_lower.find('order by')
                return query[:order_pos] + f' WHERE tenant_id = "{self.tenant_id}" ' + query[order_pos:]
            else:
                return query + f' WHERE tenant_id = "{self.tenant_id}"'
    
    def encrypt_data(self, data: Dict[str, Any]) -> bytes:
        """Encrypt sensitive data for tenant isolation.
        
        Args:
            data: Data dictionary to encrypt
            
        Returns:
            Encrypted bytes
        """
        try:
            # Convert data to JSON string
            data_str = json.dumps(data, separators=(',', ':'))
            
            if CRYPTOGRAPHY_AVAILABLE and self._cipher:
                # Use Fernet encryption
                encrypted = self._cipher.encrypt(data_str.encode())
            else:
                # Fallback: simple XOR encryption (not secure for production)
                data_bytes = data_str.encode()
                key = self._encryption_key
                encrypted = bytearray()
                for i, byte in enumerate(data_bytes):
                    encrypted.append(byte ^ key[i % len(key)])
                encrypted = bytes(encrypted)
            
            logger.debug(f"Encrypted {len(data)} fields for tenant {self.tenant_id}")
            return encrypted
            
        except Exception as e:
            logger.error(f"Encryption failed for tenant {self.tenant_id}: {e}")
            raise
    
    def decrypt_data(self, encrypted: bytes) -> Dict[str, Any]:
        """Decrypt data for tenant isolation.
        
        Args:
            encrypted: Encrypted bytes
            
        Returns:
            Decrypted data dictionary
        """
        try:
            if CRYPTOGRAPHY_AVAILABLE and self._cipher:
                # Use Fernet decryption
                decrypted = self._cipher.decrypt(encrypted).decode()
            else:
                # Fallback: simple XOR decryption
                key = self._encryption_key
                decrypted_bytes = bytearray()
                for i, byte in enumerate(encrypted):
                    decrypted_bytes.append(byte ^ key[i % len(key)])
                decrypted = decrypted_bytes.decode()
            
            data = json.loads(decrypted)
            logger.debug(f"Decrypted data for tenant {self.tenant_id}")
            return data
            
        except Exception as e:
            logger.error(f"Decryption failed for tenant {self.tenant_id}: {e}")
            raise
    
    def audit_access(self, action: str, resource: str) -> None:
        """Audit access to resources.
        
        Args:
            action: Action performed (e.g., 'read', 'write', 'delete')
            resource: Resource identifier
        """
        audit_entry = {
            'timestamp': datetime.now(timezone.utc).isoformat(),
            'tenant_id': self.tenant_id,
            'action': action,
            'resource': resource,
            'request_id': str(uuid.uuid4()),
            'thread_id': threading.get_native_id() if 'threading' in globals() else 0
        }
        
        self._audit_log.append(audit_entry)
        
        # Log to application logger
        logger.info(
            f"Tenant audit: {self.tenant_id} performed {action} on {resource} "
            f"(request_id: {audit_entry['request_id']})"
        )
    
    def get_audit_log(self, limit: int = 100) -> List[Dict[str, Any]]:
        """Get audit log entries.
        
        Args:
            limit: Maximum number of entries to return
            
        Returns:
            List of audit log entries
        """
        return self._audit_log[-limit:] if self._audit_log else []

import threading  # Import here for thread_id in audit_access
