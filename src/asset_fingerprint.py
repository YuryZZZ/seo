"""Static asset fingerprinter for cache busting."""

import hashlib
import os
from typing import Dict, Optional

class AssetFingerprinter:
    """Generates MD5 fingerprints for static files to enable cache-busting."""
    
    def __init__(self, base_dir: str):
        """
        Args:
            base_dir: The root directory for static assets
        """
        self.base_dir = base_dir
        self._cache: Dict[str, str] = {}

    def get_fingerprint(self, filepath: str) -> Optional[str]:
        """Get the MD5 hash of a file.
        
        Args:
            filepath: Path relative to base_dir
            
        Returns:
            The MD5 hex string, or None if file doesn't exist
        """
        full_path = os.path.join(self.base_dir, filepath)
        
        if not os.path.exists(full_path):
            return None
            
        # Optional optimization: cache the fingerprint in memory based on mtime
        mtime = os.path.getmtime(full_path)
        cache_key = f"{filepath}_{mtime}"
        
        if cache_key in self._cache:
            return self._cache[cache_key]
            
        md5_hash = hashlib.md5()
        with open(full_path, "rb") as f:
            # Read in chunks to handle large files efficiently
            for chunk in iter(lambda: f.read(4096), b""):
                md5_hash.update(chunk)
                
        fingerprint = md5_hash.hexdigest()
        
        # Keep cache small - flush if it gets too big
        if len(self._cache) > 1000:
            self._cache.clear()
            
        self._cache[cache_key] = fingerprint
        return fingerprint

    def get_fingerprinted_url(self, url_path: str, filepath: str) -> str:
        """Get a URL with the fingerprint attached as a query parameter.
        
        Args:
            url_path: The base URL path (e.g., '/static/css/style.css')
            filepath: The local file path relative to base_dir
            
        Returns:
            URL string with ?v=<fingerprint>
        """
        fingerprint = self.get_fingerprint(filepath)
        if not fingerprint:
            return url_path
            
        separator = "&" if "?" in url_path else "?"
        return f"{url_path}{separator}v={fingerprint[:8]}"
