"""Tenant Manager for SEO/GEO Framework.
Provides multi-tenant context management and access control.
"""
import contextvars
import threading
from typing import List, Dict, Any, Optional
import logging

logger = logging.getLogger(__name__)

# Context variable for current tenant
_current_tenant = contextvars.ContextVar('tenant_id', default="default")
_tenant_data = threading.local()

class TenantManager:
    """Manages multi-tenant context and access control."""
    
    def __init__(self, default_tenant: str = "default") -> None:
        """Initialize tenant manager.
        
        Args:
            default_tenant: Default tenant ID to use when none is set
        """
        self.default_tenant = default_tenant
        self._tenants: Dict[str, Dict[str, Any]] = {}
        self._access_rules: Dict[str, List[str]] = {}
        logger.info(f"TenantManager initialized with default tenant: {default_tenant}")
    
    def get_tenant_context(self) -> str:
        """Get the current tenant context.
        
        Returns:
            Current tenant ID
        """
        try:
            return _current_tenant.get()
        except LookupError:
            return self.default_tenant
    
    def switch_tenant(self, tenant_id: str) -> None:
        """Switch to a different tenant context.
        
        Args:
            tenant_id: Tenant ID to switch to
        """
        if tenant_id not in self._tenants:
            self._tenants[tenant_id] = {
                "id": tenant_id,
                "created_at": threading.get_native_id(),
                "active": True
            }
            logger.info(f"Created new tenant: {tenant_id}")
        
        _current_tenant.set(tenant_id)
        _tenant_data.id = tenant_id
        logger.debug(f"Switched to tenant: {tenant_id}")
    
    def validate_access(self, tenant_id: str, resource: str) -> bool:
        """Validate if a tenant has access to a resource.
        
        Args:
            tenant_id: Tenant ID to validate
            resource: Resource identifier
            
        Returns:
            True if access is allowed, False otherwise
        """
        # Check if tenant exists
        if tenant_id not in self._tenants:
            logger.warning(f"Tenant not found: {tenant_id}")
            return False
        
        # Check if tenant is active
        if not self._tenants[tenant_id].get("active", True):
            logger.warning(f"Tenant is inactive: {tenant_id}")
            return False
        
        # Check access rules (simplified - in production would use RBAC)
        if resource in self._access_rules.get(tenant_id, []):
            logger.debug(f"Access granted for tenant {tenant_id} to resource {resource}")
            return True
        
        # Default: allow access if tenant is active
        logger.debug(f"Default access granted for tenant {tenant_id} to resource {resource}")
        return True
    
    def list_tenants(self) -> List[str]:
        """List all registered tenants.
        
        Returns:
            List of tenant IDs
        """
        return list(self._tenants.keys())
    
    def register_tenant(self, tenant_id: str, metadata: Optional[Dict[str, Any]] = None) -> None:
        """Register a new tenant.
        
        Args:
            tenant_id: Tenant ID
            metadata: Optional tenant metadata
        """
        if tenant_id in self._tenants:
            logger.warning(f"Tenant already exists: {tenant_id}")
            return
        
        self._tenants[tenant_id] = {
            "id": tenant_id,
            "metadata": metadata or {},
            "created_at": threading.get_native_id(),
            "active": True
        }
        logger.info(f"Registered new tenant: {tenant_id}")
    
    def set_access_rule(self, tenant_id: str, resource: str) -> None:
        """Set access rule for a tenant.
        
        Args:
            tenant_id: Tenant ID
            resource: Resource to grant access to
        """
        if tenant_id not in self._access_rules:
            self._access_rules[tenant_id] = []
        
        if resource not in self._access_rules[tenant_id]:
            self._access_rules[tenant_id].append(resource)
            logger.debug(f"Added access rule: {tenant_id} -> {resource}")

# Global tenant manager instance
tenant_manager = TenantManager()
