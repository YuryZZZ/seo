"""
Automation Module for SEO/GEO Framework
Provides field automators, workflow engines, and master registry.
"""

# Keep package import resilient even when optional automation modules are mid-development.
# This allows importing subpackages like `automation.field_automators.*` without forcing
# registry initialization of every field module.
try:
    from .workflow_engine import WorkflowEngine
except Exception:  # pragma: no cover - defensive compatibility shim
    WorkflowEngine = None

try:
    from .notification_manager import NotificationManager
except Exception:  # pragma: no cover - defensive compatibility shim
    NotificationManager = None

try:
    from .master_registry import MasterAutomationRegistry, get_master_registry
except Exception:  # pragma: no cover - defensive compatibility shim
    MasterAutomationRegistry = None
    get_master_registry = None

__all__ = [
    "WorkflowEngine",
    "NotificationManager",
    "MasterAutomationRegistry",
    "get_master_registry",
]
