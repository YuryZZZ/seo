"""Plugin System for SEO/GEO Framework.
Provides sandboxed plugin execution with security policies.
"""
from .config import PluginConfig
from .security import SecurityPolicy, Permission
from .sandbox import SandboxEnvironment
from .context import PluginExecutionContext

__all__ = [
    'PluginConfig',
    'SecurityPolicy',
    'Permission',
    'SandboxEnvironment',
    'PluginExecutionContext',
]
