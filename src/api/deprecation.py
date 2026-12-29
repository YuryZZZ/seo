"""Deprecation Management for SEO/GEO Framework.

Provides deprecation tracking, warnings, and removal checking.
"""
from dataclasses import dataclass, field
from datetime import datetime
from typing import Dict, List, Optional, Callable, Any
import warnings


@dataclass
class DeprecationNotice:
    """Represents a deprecation notice for a feature."""
    feature: str
    deprecated_since: datetime
    removal_version: str
    replacement: str
    message: str
    _warned: bool = field(default=False, repr=False)


class DeprecationManager:
    """Manages feature deprecations, warnings, and removal tracking."""
    
    def __init__(self) -> None:
        """Initialize the deprecation manager."""
        self._deprecations: Dict[str, DeprecationNotice] = {}
        self._callbacks: List[Callable[[DeprecationNotice], None]] = []
    
    def add_deprecation(self, notice: DeprecationNotice) -> None:
        """Add a deprecation notice.
        
        Args:
            notice: DeprecationNotice object describing the deprecation
        """
        self._deprecations[notice.feature] = notice
    
    def create_deprecation(
        self,
        feature: str,
        removal_version: str,
        replacement: str,
        message: str,
        deprecated_since: Optional[datetime] = None
    ) -> DeprecationNotice:
        """Create and add a deprecation notice.
        
        Args:
            feature: Name of the deprecated feature
            removal_version: Version when feature will be removed
            replacement: Suggested replacement feature/method
            message: Additional deprecation message
            deprecated_since: When feature was deprecated (defaults to now)
            
        Returns:
            The created DeprecationNotice
        """
        notice = DeprecationNotice(
            feature=feature,
            deprecated_since=deprecated_since or datetime.now(),
            removal_version=removal_version,
            replacement=replacement,
            message=message
        )
        self.add_deprecation(notice)
        return notice
    
    def get_deprecations(self, version: Optional[str] = None) -> List[DeprecationNotice]:
        """Get deprecation notices, optionally filtered by version.
        
        Args:
            version: If provided, only return deprecations affecting this version
            
        Returns:
            List of DeprecationNotice objects
        """
        if version is None:
            return list(self._deprecations.values())
        
        # Return deprecations where removal_version >= provided version
        result = []
        for notice in self._deprecations.values():
            if self._version_compare(notice.removal_version, version) >= 0:
                result.append(notice)
        return result
    
    def warn_if_deprecated(self, feature: str) -> Optional[str]:
        """Check if a feature is deprecated and emit warning if so.
        
        Args:
            feature: Name of the feature to check
            
        Returns:
            Warning message if deprecated, None otherwise
        """
        notice = self._deprecations.get(feature)
        if notice is None:
            return None
        
        # Build warning message
        warning_msg = (
            f"'{feature}' is deprecated since {notice.deprecated_since.strftime('%Y-%m-%d')}. "
            f"Will be removed in version {notice.removal_version}. "
            f"Use '{notice.replacement}' instead. {notice.message}"
        )
        
        # Emit warning (only once per feature by default)
        if not notice._warned:
            warnings.warn(warning_msg, DeprecationWarning, stacklevel=3)
            notice._warned = True
            
            # Trigger callbacks
            for callback in self._callbacks:
                callback(notice)
        
        return warning_msg
    
    def is_removed(self, feature: str, version: str) -> bool:
        """Check if a feature has been removed in a given version.
        
        Args:
            feature: Name of the feature to check
            version: Current version to check against
            
        Returns:
            True if the feature has been removed, False otherwise
        """
        notice = self._deprecations.get(feature)
        if notice is None:
            return False
        
        return self._version_compare(version, notice.removal_version) >= 0
    
    def register_callback(self, callback: Callable[[DeprecationNotice], None]) -> None:
        """Register a callback to be called when a deprecated feature is used.
        
        Args:
            callback: Function that takes a DeprecationNotice
        """
        self._callbacks.append(callback)
    
    def clear_warnings(self, feature: Optional[str] = None) -> None:
        """Clear the 'warned' flag so warnings can be emitted again.
        
        Args:
            feature: Specific feature to clear, or None for all
        """
        if feature is not None:
            notice = self._deprecations.get(feature)
            if notice:
                notice._warned = False
        else:
            for notice in self._deprecations.values():
                notice._warned = False
    
    def get_replacement(self, feature: str) -> Optional[str]:
        """Get the replacement for a deprecated feature.
        
        Args:
            feature: Name of the deprecated feature
            
        Returns:
            Replacement feature name, or None if not deprecated
        """
        notice = self._deprecations.get(feature)
        return notice.replacement if notice else None
    
    def _version_compare(self, v1: str, v2: str) -> int:
        """Compare two version strings.
        
        Args:
            v1: First version string
            v2: Second version string
            
        Returns:
            -1 if v1 < v2, 0 if equal, 1 if v1 > v2
        """
        def parse(v: str) -> tuple:
            return tuple(int(x) for x in v.lstrip("vV").split("."))
        
        p1, p2 = parse(v1), parse(v2)
        if p1 < p2:
            return -1
        elif p1 > p2:
            return 1
        return 0
    
    def get_summary(self) -> Dict[str, Any]:
        """Get a summary of all deprecations.
        
        Returns:
            Dictionary with deprecation counts and details
        """
        now = datetime.now()
        active = []
        scheduled_removal = []
        
        for notice in self._deprecations.values():
            active.append({
                "feature": notice.feature,
                "deprecated_since": notice.deprecated_since.isoformat(),
                "removal_version": notice.removal_version,
                "replacement": notice.replacement
            })
        
        return {
            "total_deprecations": len(self._deprecations),
            "deprecations": active
        }
