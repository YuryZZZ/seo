"""Tenant management module for SEO/GEO Framework.
Provides multi-tenant architecture support with context management and data isolation.
"""
from .manager import TenantManager, tenant_manager
from .isolation import TenantIsolation

__all__ = ['TenantManager', 'TenantIsolation', 'tenant_manager']
__version__ = '1.0.0'

# Export commonly used functions
def get_current_tenant() -> str:
    """Get the current tenant ID."""
    return tenant_manager.get_tenant_context()

def switch_tenant(tenant_id: str) -> None:
    """Switch to a different tenant."""
    tenant_manager.switch_tenant(tenant_id)

def create_tenant_isolation(tenant_id: str) -> TenantIsolation:
    """Create a TenantIsolation instance for a tenant."""
    return TenantIsolation(tenant_id)
