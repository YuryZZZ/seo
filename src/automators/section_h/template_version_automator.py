"""
Template Version Automator (H1)
Tracks template versions using Git or timestamps for version control.
"""

import os
import json
import hashlib
import subprocess
from datetime import datetime, timezone
from pathlib import Path
from typing import Dict, List, Any, Optional
from dataclasses import dataclass, asdict


@dataclass
class TemplateVersion:
    """Represents a single template version."""
    version_id: str
    template_name: str
    content_hash: str
    timestamp: str
    author: Optional[str] = None
    message: Optional[str] = None
    git_commit: Optional[str] = None
    metadata: Dict[str, Any] = None
    
    def __post_init__(self):
        if self.metadata is None:
            self.metadata = {}


class TemplateVersionAutomator:
    """
    H1: Template Version Automator
    
    Tracks template versions using Git commits or file timestamps.
    Provides version history, diff detection, and rollback capabilities.
    """
    
    def __init__(self, storage_path: Optional[str] = None):
        """
        Initialize the automator.
        
        Args:
            storage_path: Path to store version metadata (defaults to .seo/versions)
        """
        self.storage_path = Path(storage_path or '.seo/versions')
        self.storage_path.mkdir(parents=True, exist_ok=True)
        self.version_file = self.storage_path / 'template_versions.json'
        self._load_versions()
    
    def _load_versions(self) -> None:
        """Load version history from storage."""
        if self.version_file.exists():
            with open(self.version_file, 'r', encoding='utf-8') as f:
                self._versions = json.load(f)
        else:
            self._versions = {'templates': {}, 'history': []}
    
    def _save_versions(self) -> None:
        """Save version history to storage."""
        with open(self.version_file, 'w', encoding='utf-8') as f:
            json.dump(self._versions, f, indent=2, ensure_ascii=False)
    
    def _compute_hash(self, content: str) -> str:
        """Compute SHA256 hash of content."""
        return hashlib.sha256(content.encode('utf-8')).hexdigest()[:16]
    
    def _get_git_commit(self, file_path: str) -> Optional[str]:
        """Get the latest Git commit hash for a file."""
        try:
            result = subprocess.run(
                ['git', 'log', '-1', '--format=%H', '--', file_path],
                capture_output=True,
                text=True,
                timeout=10
            )
            if result.returncode == 0 and result.stdout.strip():
                return result.stdout.strip()[:12]
        except (subprocess.TimeoutExpired, FileNotFoundError):
            pass
        return None
    
    def _is_git_available(self) -> bool:
        """Check if Git is available."""
        try:
            result = subprocess.run(
                ['git', '--version'],
                capture_output=True,
                timeout=5
            )
            return result.returncode == 0
        except (subprocess.TimeoutExpired, FileNotFoundError):
            return False
    
    def analyze(self, content: str, template_name: Optional[str] = None) -> Dict[str, Any]:
        """
        Analyze template content and determine version status.
        
        Args:
            content: Template content to analyze
            template_name: Optional name for the template
            
        Returns:
            Analysis result with version information
        """
        content_hash = self._compute_hash(content)
        template_key = template_name or 'default'
        
        # Check if this content already exists
        existing_version = None
        for version_id, version_data in self._versions.get('templates', {}).items():
            if version_data.get('content_hash') == content_hash:
                existing_version = version_data
                break
        
        return {
            'content_hash': content_hash,
            'template_name': template_key,
            'existing_version': existing_version,
            'is_new': existing_version is None,
            'git_available': self._is_git_available(),
            'timestamp': datetime.now(timezone.utc).isoformat()
        }
    
    def register_version(
        self,
        content: str,
        template_name: str,
        author: Optional[str] = None,
        message: Optional[str] = None,
        file_path: Optional[str] = None
    ) -> TemplateVersion:
        """
        Register a new template version.
        
        Args:
            content: Template content
            template_name: Name of the template
            author: Optional author name
            message: Optional version message
            file_path: Optional file path for Git tracking
            
        Returns:
            Created TemplateVersion
        """
        content_hash = self._compute_hash(content)
        timestamp = datetime.now(timezone.utc).isoformat()
        version_id = f"{template_name}_{timestamp[:10]}_{content_hash[:8]}"
        
        # Get Git commit if available
        git_commit = None
        if file_path and self._is_git_available():
            git_commit = self._get_git_commit(file_path)
        
        version = TemplateVersion(
            version_id=version_id,
            template_name=template_name,
            content_hash=content_hash,
            timestamp=timestamp,
            author=author,
            message=message,
            git_commit=git_commit
        )
        
        # Store version
        self._versions['templates'][version_id] = asdict(version)
        self._versions['history'].append({
            'action': 'register',
            'version_id': version_id,
            'timestamp': timestamp
        })
        self._save_versions()
        
        return version
    
    def get_version(self, version_id: str) -> Optional[TemplateVersion]:
        """Get a specific version by ID."""
        data = self._versions.get('templates', {}).get(version_id)
        if data:
            return TemplateVersion(**data)
        return None
    
    def list_versions(
        self,
        template_name: Optional[str] = None,
        limit: int = 50
    ) -> List[TemplateVersion]:
        """
        List template versions.
        
        Args:
            template_name: Filter by template name
            limit: Maximum number of versions to return
            
        Returns:
            List of TemplateVersion objects
        """
        versions = []
        for version_id, data in self._versions.get('templates', {}).items():
            if template_name and data.get('template_name') != template_name:
                continue
            versions.append(TemplateVersion(**data))
        
        # Sort by timestamp descending
        versions.sort(key=lambda v: v.timestamp, reverse=True)
        return versions[:limit]
    
    def detect_changes(
        self,
        content: str,
        template_name: str
    ) -> Dict[str, Any]:
        """
        Detect if content has changed from last version.
        
        Args:
            content: Current content
            template_name: Template name to check
            
        Returns:
            Change detection result
        """
        current_hash = self._compute_hash(content)
        
        # Get latest version for this template
        versions = self.list_versions(template_name, limit=1)
        
        if not versions:
            return {
                'has_changes': True,
                'is_new_template': True,
                'previous_version': None,
                'current_hash': current_hash
            }
        
        latest = versions[0]
        has_changes = latest.content_hash != current_hash
        
        return {
            'has_changes': has_changes,
            'is_new_template': False,
            'previous_version': latest.version_id,
            'previous_hash': latest.content_hash,
            'current_hash': current_hash,
            'last_modified': latest.timestamp
        }
    
    def get_history(self, limit: int = 100) -> List[Dict[str, Any]]:
        """Get version history log."""
        return self._versions.get('history', [])[-limit:]
