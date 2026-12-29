"""API Versioning for SEO/GEO Framework.

Provides version management, comparison, and compatibility checking.
"""
from dataclasses import dataclass
from typing import Dict, List, Optional, Any


@dataclass
class Version:
    """Represents a semantic version."""
    major: int
    minor: int
    patch: int
    
    def __str__(self) -> str:
        return f"{self.major}.{self.minor}.{self.patch}"
    
    def __eq__(self, other: object) -> bool:
        if not isinstance(other, Version):
            return False
        return (self.major, self.minor, self.patch) == (other.major, other.minor, other.patch)
    
    def __lt__(self, other: "Version") -> bool:
        return (self.major, self.minor, self.patch) < (other.major, other.minor, other.patch)
    
    def __le__(self, other: "Version") -> bool:
        return self == other or self < other
    
    def __gt__(self, other: "Version") -> bool:
        return (self.major, self.minor, self.patch) > (other.major, other.minor, other.patch)
    
    def __ge__(self, other: "Version") -> bool:
        return self == other or self > other


class VersionManager:
    """Manages API versions, compatibility, and changelogs."""
    
    def __init__(self, current_version: str) -> None:
        """Initialize with the current API version.
        
        Args:
            current_version: Current version string (e.g., "1.2.3")
        """
        self._current = self.parse_version(current_version)
        self._changelog: Dict[str, Dict[str, Any]] = {}
        self._min_compatible: Optional[Version] = None
    
    def parse_version(self, version_str: str) -> Version:
        """Parse a version string into a Version object.
        
        Args:
            version_str: Version string (e.g., "1.2.3" or "v1.2.3")
            
        Returns:
            Version object
            
        Raises:
            ValueError: If version string is invalid
        """
        cleaned = version_str.lstrip("vV")
        parts = cleaned.split(".")
        
        if len(parts) != 3:
            raise ValueError(f"Invalid version format: {version_str}. Expected X.Y.Z")
        
        try:
            return Version(
                major=int(parts[0]),
                minor=int(parts[1]),
                patch=int(parts[2])
            )
        except ValueError as e:
            raise ValueError(f"Invalid version numbers in: {version_str}") from e
    
    def compare_versions(self, v1: Version, v2: Version) -> int:
        """Compare two versions.
        
        Args:
            v1: First version
            v2: Second version
            
        Returns:
            -1 if v1 < v2, 0 if equal, 1 if v1 > v2
        """
        if v1 < v2:
            return -1
        elif v1 > v2:
            return 1
        return 0
    
    def is_compatible(self, version: str) -> bool:
        """Check if a version is compatible with current version.
        
        Uses semantic versioning: major version must match.
        
        Args:
            version: Version string to check
            
        Returns:
            True if compatible, False otherwise
        """
        try:
            v = self.parse_version(version)
            # Major version must match for compatibility
            if v.major != self._current.major:
                return False
            
            # If min_compatible is set, check against it
            if self._min_compatible is not None:
                return v >= self._min_compatible
            
            return True
        except ValueError:
            return False
    
    def get_changelog(self) -> Dict[str, Any]:
        """Get the changelog dictionary.
        
        Returns:
            Dictionary mapping version strings to changelog entries
        """
        return self._changelog.copy()
    
    def add_changelog_entry(self, version: str, changes: Dict[str, Any]) -> None:
        """Add a changelog entry for a version.
        
        Args:
            version: Version string
            changes: Dictionary of changes (added, changed, deprecated, removed, fixed)
        """
        self._changelog[version] = changes
    
    def set_minimum_compatible(self, version: str) -> None:
        """Set the minimum compatible version.
        
        Args:
            version: Minimum compatible version string
        """
        self._min_compatible = self.parse_version(version)
    
    @property
    def current_version(self) -> Version:
        """Get the current version."""
        return self._current
    
    @property
    def current_version_string(self) -> str:
        """Get the current version as string."""
        return str(self._current)
    
    def get_version_info(self) -> Dict[str, Any]:
        """Get comprehensive version information.
        
        Returns:
            Dictionary with current version, min compatible, and changelog
        """
        return {
            "current_version": str(self._current),
            "min_compatible": str(self._min_compatible) if self._min_compatible else None,
            "changelog": self.get_changelog()
        }
