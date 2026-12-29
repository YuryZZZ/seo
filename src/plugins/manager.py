"""Plugin manager for discovery, registration, and lifecycle."""

import logging
import importlib.util
from pathlib import Path
from typing import Dict, List, Optional, Callable, Any, Set
from collections import deque

from src.plugins.base import Plugin
from src.plugins.hooks import HookRegistry
from src.plugins.exceptions import (
    PluginNotFoundError,
    PluginDependencyError,
    PluginConfigurationError,
)

logger = logging.getLogger(__name__)


class PluginManager:
    """Manages plugin lifecycle and hook registration.
    
    Attributes:
        _plugins: Dictionary of registered plugins by ID
        _hooks: Dictionary of hook callbacks by hook name
    """
    
    def __init__(self):
        self._plugins: Dict[str, Plugin] = {}
        self._hooks: Dict[str, List[Callable]] = {}
        self._hook_registry = HookRegistry()
    
    def discover_plugins(self, search_paths: List[str]) -> Dict[str, Plugin]:
        """Discover plugins from filesystem paths.
        
        Scans directories for Python modules containing Plugin subclasses.
        
        Args:
            search_paths: List of directory paths to search
            
        Returns:
            Dictionary of discovered plugin_id -> Plugin instance
        """
        discovered: Dict[str, Plugin] = {}
        
        for path in search_paths:
            plugin_dir = Path(path)
            if not plugin_dir.exists():
                logger.warning(f"Plugin search path does not exist: {path}")
                continue
            
            for file_path in plugin_dir.rglob("*.py"):
                if file_path.name.startswith("_"):
                    continue
                
                try:
                    plugin = self._load_plugin_from_file(file_path)
                    if plugin:
                        discovered[plugin.metadata.id] = plugin
                        logger.info(f"Discovered plugin: {plugin.metadata.id}")
                except Exception as e:
                    logger.error(f"Failed to load plugin from {file_path}: {e}")
        
        return discovered
    
    def _load_plugin_from_file(self, file_path: Path) -> Optional[Plugin]:
        """Load a plugin class from a file.
        
        Args:
            file_path: Path to Python module
            
        Returns:
            Plugin instance or None if no valid plugin found
        """
        spec = importlib.util.spec_from_file_location(
            file_path.stem, file_path
        )
        if not spec or not spec.loader:
            return None
        
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        
        # Find Plugin subclasses
        for attr_name in dir(module):
            attr = getattr(module, attr_name)
            if (isinstance(attr, type) and 
                issubclass(attr, Plugin) and 
                attr is not Plugin):
                return attr()
        
        return None
    
    def register_plugin(self, plugin: Plugin) -> bool:
        """Register a plugin with the manager.
        
        Args:
            plugin: Plugin instance to register
            
        Returns:
            True if registered, False if already exists
        """
        plugin_id = plugin.metadata.id
        
        if plugin_id in self._plugins:
            logger.warning(f"Plugin already registered: {plugin_id}")
            return False
        
        self._plugins[plugin_id] = plugin
        logger.info(f"Registered plugin: {plugin_id}")
        return True
    
    def enable_plugin(self, plugin_id: str) -> bool:
        """Enable a registered plugin.
        
        Args:
            plugin_id: Plugin ID to enable
            
        Returns:
            True if enabled, False if not found or already enabled
        """
        plugin = self._plugins.get(plugin_id)
        if not plugin:
            raise PluginNotFoundError(f"Plugin not found: {plugin_id}")
        
        if plugin.enabled:
            return False
        
        # Check dependencies
        for dep_id in plugin.metadata.dependencies:
            dep = self._plugins.get(dep_id)
            if not dep:
                raise PluginDependencyError(
                    f"Plugin {plugin_id} requires missing dependency: {dep_id}"
                )
            if not dep.enabled:
                # Auto-enable dependency
                self.enable_plugin(dep_id)
        
        plugin.on_enable()
        plugin.enabled = True
        
        # Register hooks
        for hook_name, callback in plugin.register_hooks():
            self._register_hook(hook_name, callback)
        
        logger.info(f"Enabled plugin: {plugin_id}")
        return True
    
    def disable_plugin(self, plugin_id: str) -> bool:
        """Disable a registered plugin.
        
        Args:
            plugin_id: Plugin ID to disable
            
        Returns:
            True if disabled, False if not found or already disabled
        """
        plugin = self._plugins.get(plugin_id)
        if not plugin:
            raise PluginNotFoundError(f"Plugin not found: {plugin_id}")
        
        if not plugin.enabled:
            return False
        
        # Check if other enabled plugins depend on this
        for other_id, other in self._plugins.items():
            if other.enabled and plugin_id in other.metadata.dependencies:
                raise PluginDependencyError(
                    f"Cannot disable {plugin_id}: required by {other_id}"
                )
        
        plugin.on_disable()
        plugin.enabled = False
        
        # Unregister hooks (simple approach - remove all from this plugin)
        for hook_name, callbacks in self._hooks.items():
            self._hooks[hook_name] = [
                cb for cb in callbacks 
                if not hasattr(cb, "__self__") or 
                   getattr(cb, "__self__", None) is not plugin
            ]
        
        logger.info(f"Disabled plugin: {plugin_id}")
        return True
    
    def get_plugin(self, plugin_id: str) -> Optional[Plugin]:
        """Get a registered plugin by ID.
        
        Args:
            plugin_id: Plugin identifier
            
        Returns:
            Plugin instance or None
        """
        return self._plugins.get(plugin_id)
    
    def list_plugins(self) -> List[Plugin]:
        """List all registered plugins.
        
        Returns:
            List of Plugin instances
        """
        return list(self._plugins.values())
    
    def get_enabled_plugins(self) -> List[Plugin]:
        """List all enabled plugins.
        
        Returns:
            List of enabled Plugin instances
        """
        return [p for p in self._plugins.values() if p.enabled]
    
    def resolve_dependencies(self) -> List[str]:
        """Topologically sort plugins by dependencies.
        
        Returns:
            List of plugin IDs in dependency order
        """
        # Build dependency graph
        in_degree: Dict[str, int] = {pid: 0 for pid in self._plugins}
        graph: Dict[str, Set[str]] = {pid: set() for pid in self._plugins}
        
        for pid, plugin in self._plugins.items():
            for dep in plugin.metadata.dependencies:
                if dep in self._plugins:
                    graph[dep].add(pid)
                    in_degree[pid] += 1
        
        # Kahn''s algorithm
        queue = deque([pid for pid, deg in in_degree.items() if deg == 0])
        result = []
        
        while queue:
            current = queue.popleft()
            result.append(current)
            
            for dependent in graph[current]:
                in_degree[dependent] -= 1
                if in_degree[dependent] == 0:
                    queue.append(dependent)
        
        if len(result) != len(self._plugins):
            raise PluginDependencyError("Circular dependency detected")
        
        return result
    
    def emit_hook(self, hook_name: str, *args, **kwargs) -> List[Any]:
        """Emit a hook to all registered callbacks.
        
        Args:
            hook_name: Name of hook to emit
            *args: Positional arguments to pass to callbacks
            **kwargs: Keyword arguments to pass to callbacks
            
        Returns:
            List of callback results
        """
        callbacks = self._hooks.get(hook_name, [])
        results = []
        
        for callback in callbacks:
            try:
                result = callback(*args, **kwargs)
                results.append(result)
            except Exception as e:
                logger.error(f"Hook {hook_name} callback failed: {e}")
        
        return results
    
    def _register_hook(self, hook_name: str, callback: Callable) -> None:
        """Internal method to register a hook callback.
        
        Args:
            hook_name: Hook identifier
            callback: Callable to invoke
        """
        if hook_name not in self._hooks:
            self._hooks[hook_name] = []
        self._hooks[hook_name].append(callback)
        logger.debug(f"Registered hook: {hook_name}")
