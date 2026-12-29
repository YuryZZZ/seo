"""Hook registry system for plugin event handling."""

import logging
from typing import Dict, List, Callable, Any, Optional

logger = logging.getLogger(__name__)


class HookRegistry:
    """Central registry for plugin hooks.
    
    Provides priority-based hook registration and emission.
    
    Attributes:
        _hooks: Dictionary mapping hook names to list of (callback, priority) tuples
    """
    
    def __init__(self):
        self._hooks: Dict[str, List[tuple]] = {}
    
    def register(
        self, 
        hook_name: str, 
        callback: Callable, 
        priority: int = 50
    ) -> None:
        """Register a callback for a hook.
        
        Lower priority numbers execute first (0 = highest priority).
        
        Args:
            hook_name: Hook identifier
            callback: Function to call when hook is emitted
            priority: Execution priority (0-100, default 50)
        """
        if hook_name not in self._hooks:
            self._hooks[hook_name] = []
        
        self._hooks[hook_name].append((callback, priority))
        # Sort by priority (ascending)
        self._hooks[hook_name].sort(key=lambda x: x[1])
        
        logger.debug(f"Registered {hook_name} hook with priority {priority}")
    
    def unregister(self, hook_name: str, callback: Callable) -> bool:
        """Unregister a callback from a hook.
        
        Args:
            hook_name: Hook identifier
            callback: Function to remove
            
        Returns:
            True if removed, False if not found
        """
        if hook_name not in self._hooks:
            return False
        
        original_len = len(self._hooks[hook_name])
        self._hooks[hook_name] = [
            (c, p) for c, p in self._hooks[hook_name] if c != callback
        ]
        
        removed = len(self._hooks[hook_name]) < original_len
        if removed:
            logger.debug(f"Unregistered callback from {hook_name}")
        
        return removed
    
    def emit(self, hook_name: str, *args, **kwargs) -> List[Any]:
        """Emit a hook to all registered callbacks.
        
        Args:
            hook_name: Hook identifier
            *args: Positional arguments for callbacks
            **kwargs: Keyword arguments for callbacks
            
        Returns:
            List of callback results in priority order
        """
        results = []
        
        for callback, priority in self._hooks.get(hook_name, []):
            try:
                result = callback(*args, **kwargs)
                results.append(result)
            except Exception as e:
                logger.error(
                    f"Hook {hook_name} callback failed (priority {priority}): {e}"
                )
        
        return results
    
    def emit_filter(self, hook_name: str, value: Any, *args, **kwargs) -> Any:
        """Emit a filter hook - each callback receives and returns the value.
        
        Useful for modifying data through a chain of plugins.
        
        Args:
            hook_name: Hook identifier
            value: Initial value to filter
            *args: Additional positional arguments
            **kwargs: Additional keyword arguments
            
        Returns:
            Filtered value after all callbacks processed
        """
        for callback, priority in self._hooks.get(hook_name, []):
            try:
                value = callback(value, *args, **kwargs)
            except Exception as e:
                logger.error(
                    f"Filter hook {hook_name} callback failed (priority {priority}): {e}"
                )
        
        return value
    
    def has_handlers(self, hook_name: str) -> bool:
        """Check if a hook has any registered handlers.
        
        Args:
            hook_name: Hook identifier
            
        Returns:
            True if handlers exist
        """
        return hook_name in self._hooks and len(self._hooks[hook_name]) > 0
    
    def get_handlers(self, hook_name: str) -> List[tuple]:
        """Get all handlers for a hook.
        
        Args:
            hook_name: Hook identifier
            
        Returns:
            List of (callback, priority) tuples
        """
        return self._hooks.get(hook_name, []).copy()
    
    def clear(self, hook_name: Optional[str] = None) -> None:
        """Clear all handlers for a hook or all hooks.
        
        Args:
            hook_name: Hook to clear, or None to clear all
        """
        if hook_name:
            self._hooks.pop(hook_name, None)
            logger.debug(f"Cleared handlers for {hook_name}")
        else:
            self._hooks.clear()
            logger.debug("Cleared all hook handlers")
    
    def list_hooks(self) -> List[str]:
        """List all registered hook names.
        
        Returns:
            List of hook identifiers
        """
        return list(self._hooks.keys())
