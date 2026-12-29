"""Exceptions for the plugin system."""


class PluginError(Exception):
    """Base exception for plugin-related errors."""
    pass


class PluginNotFoundError(PluginError):
    """Raised when a requested plugin is not found."""
    pass


class PluginDependencyError(PluginError):
    """Raised when plugin dependencies cannot be satisfied."""
    pass


class PluginConfigurationError(PluginError):
    """Raised when plugin configuration is invalid."""
    pass


class HookExecutionError(PluginError):
    """Raised when hook execution fails."""
    pass


class PluginLoadError(PluginError):
    """Raised when plugin loading fails."""
    pass


class PluginDiscoveryError(PluginError):
    """Raised when plugin discovery fails."""
    pass
