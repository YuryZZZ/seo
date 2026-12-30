"""Translation Memory System for content localization.

Provides storage, retrieval, and fuzzy matching for translations
to support efficient localization workflows.
"""
import json
import logging
import os
import re
from dataclasses import dataclass, field, asdict
from datetime import datetime, timezone
from difflib import SequenceMatcher
from typing import Dict, List, Optional, Any, Tuple

logger = logging.getLogger(__name__)


@dataclass
class TranslationUnit:
    """Represents a single translation unit in memory.
    
    Attributes:
        source_text: Original text in source language
        source_locale: Source locale code (e.g., 'en-US')
        target_locale: Target locale code (e.g., 'es-ES')
        translated_text: Translated text
        context: Optional context for disambiguation
        confidence: Translation confidence score (0.0-1.0)
        last_used: Timestamp of last usage
        use_count: Number of times this translation was used
        created_at: Creation timestamp
        metadata: Additional metadata (domain, project, etc.)
    """
    source_text: str
    source_locale: str
    target_locale: str
    translated_text: str
    context: Optional[str] = None
    confidence: float = 1.0
    last_used: Optional[datetime] = None
    use_count: int = 0
    created_at: Optional[datetime] = None
    metadata: Dict[str, Any] = field(default_factory=dict)
    
    def __post_init__(self):
        if self.created_at is None:
            self.created_at = datetime.now(timezone.utc)
        if self.last_used is None:
            self.last_used = self.created_at
    
    def record_usage(self) -> None:
        """Record a usage of this translation unit."""
        self.use_count += 1
        self.last_used = datetime.now(timezone.utc)
    
    def to_dict(self) -> Dict[str, Any]:
        """Convert to dictionary for serialization."""
        data = asdict(self)
        data['created_at'] = self.created_at.isoformat() if self.created_at else None
        data['last_used'] = self.last_used.isoformat() if self.last_used else None
        return data
    
    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> 'TranslationUnit':
        """Create TranslationUnit from dictionary."""
        if data.get('created_at'):
            data['created_at'] = datetime.fromisoformat(data['created_at'])
        if data.get('last_used'):
            data['last_used'] = datetime.fromisoformat(data['last_used'])
        return cls(**data)


class TranslationMemory:
    """Translation Memory for storing and retrieving translations.
    
    Supports exact matching, fuzzy matching, and TMX export/import.
    Uses in-memory storage with optional persistence.
    """
    
    def __init__(self, storage_path: Optional[str] = None):
        """Initialize Translation Memory.
        
        Args:
            storage_path: Optional path for persistent storage
        """
        self.storage_path = storage_path
        self._units: List[TranslationUnit] = []
        self._index: Dict[str, Dict[str, Dict[str, int]]] = {}  # source -> target_locale -> index
        self._hash_index: Dict[str, int] = {}  # hash -> index for fast lookup
        
        if storage_path and os.path.exists(storage_path):
            self._load_from_storage()
    
    def _compute_hash(self, source: str, source_locale: str, target_locale: str) -> str:
        """Compute unique hash for translation unit lookup."""
        return f"{source_locale}|{target_locale}|{hash(source)}"
    
    def add_translation(self, unit: TranslationUnit) -> None:
        """Add a translation unit to memory.
        
        If a matching unit exists, updates it instead of duplicating.
        
        Args:
            unit: TranslationUnit to add
        """
        unit_hash = self._compute_hash(
            unit.source_text, unit.source_locale, unit.target_locale
        )
        
        if unit_hash in self._hash_index:
            # Update existing unit
            idx = self._hash_index[unit_hash]
            self._units[idx] = unit
            logger.debug(f"Updated existing translation unit: {unit_hash}")
        else:
            # Add new unit
            idx = len(self._units)
            self._units.append(unit)
            self._hash_index[unit_hash] = idx
            logger.debug(f"Added new translation unit: {unit_hash}")
        
        self._save_to_storage()
    
    def get_translation(
        self, 
        source: str, 
        source_locale: str, 
        target_locale: str,
        fuzzy_threshold: float = 1.0
    ) -> Optional[str]:
        """Get translation for source text.
        
        Args:
            source: Source text to translate
            source_locale: Source locale code
            target_locale: Target locale code
            fuzzy_threshold: Minimum similarity for fuzzy match (1.0 = exact only)
        
        Returns:
            Translated text or None if not found
        """
        # Try exact match first
        unit_hash = self._compute_hash(source, source_locale, target_locale)
        if unit_hash in self._hash_index:
            unit = self._units[self._hash_index[unit_hash]]
            unit.record_usage()
            self._save_to_storage()
            return unit.translated_text
        
        # Try fuzzy match if threshold < 1.0
        if fuzzy_threshold < 1.0:
            matches = self.search_similar(source, source_locale, target_locale, fuzzy_threshold)
            if matches:
                best_match = matches[0]
                best_match['unit'].record_usage()
                self._save_to_storage()
                return best_match['unit'].translated_text
        
        return None
    
    def search_similar(
        self, 
        source: str,
        source_locale: Optional[str] = None,
        target_locale: Optional[str] = None,
        threshold: float = 0.85
    ) -> List[Dict[str, Any]]:
        """Search for similar translations using fuzzy matching.
        
        Args:
            source: Source text to match
            source_locale: Filter by source locale (optional)
            target_locale: Filter by target locale (optional)
            threshold: Minimum similarity ratio (0.0-1.0)
        
        Returns:
            List of matches with similarity scores, sorted by similarity desc
        """
        matches = []
        source_normalized = self._normalize_text(source)
        
        for unit in self._units:
            # Apply locale filters
            if source_locale and unit.source_locale != source_locale:
                continue
            if target_locale and unit.target_locale != target_locale:
                continue
            
            # Calculate similarity
            unit_normalized = self._normalize_text(unit.source_text)
            similarity = SequenceMatcher(
                None, source_normalized, unit_normalized
            ).ratio()
            
            if similarity >= threshold:
                matches.append({
                    'unit': unit,
                    'similarity': similarity,
                    'source_text': unit.source_text,
                    'translated_text': unit.translated_text
                })
        
        # Sort by similarity descending
        matches.sort(key=lambda x: x['similarity'], reverse=True)
        return matches
    
    def _normalize_text(self, text: str) -> str:
        """Normalize text for comparison."""
        # Lowercase, remove extra whitespace, normalize punctuation
        text = text.lower().strip()
        text = re.sub(r'\s+', ' ', text)
        text = re.sub(r'[^\w\s]', '', text)
        return text
    
    def get_by_locale_pair(
        self, 
        source_locale: str, 
        target_locale: str
    ) -> List[TranslationUnit]:
        """Get all translation units for a locale pair.
        
        Args:
            source_locale: Source locale code
            target_locale: Target locale code
        
        Returns:
            List of TranslationUnits for the locale pair
        """
        return [
            unit for unit in self._units
            if unit.source_locale == source_locale and unit.target_locale == target_locale
        ]
    
    def get_statistics(self) -> Dict[str, Any]:
        """Get translation memory statistics.
        
        Returns:
            Dictionary with statistics about the TM
        """
        locale_pairs = {}
        for unit in self._units:
            key = f"{unit.source_locale}->{unit.target_locale}"
            locale_pairs[key] = locale_pairs.get(key, 0) + 1
        
        return {
            'total_units': len(self._units),
            'locale_pairs': locale_pairs,
            'total_usage': sum(u.use_count for u in self._units),
            'average_confidence': (
                sum(u.confidence for u in self._units) / len(self._units)
                if self._units else 0.0
            )
        }
    
    def export_tmx(self, filepath: str) -> None:
        """Export translation memory to TMX format.
        
        Args:
            filepath: Path to save TMX file
        """
        tmx_header = '''<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE tmx SYSTEM "tmx14.dtd">
<tmx version="1.4">
  <header creationtool="SEO/GEO Framework" creationtoolversion="1.0"
          datatype="plaintext" segtype="sentence" adminlang="en-US"
          srclang="en-US" o-tmf="TMX"/>
  <body>
'''
        tmx_footer = '''  </body>
</tmx>
'''
        tu_entries = []
        for unit in self._units:
            tu_entry = f'''    <tu>
      <tuv xml:lang="{unit.source_locale}">
        <seg>{self._escape_xml(unit.source_text)}</seg>
      </tuv>
      <tuv xml:lang="{unit.target_locale}">
        <seg>{self._escape_xml(unit.translated_text)}</seg>
      </tuv>
    </tu>
'''
            tu_entries.append(tu_entry)
        
        tmx_content = tmx_header + ''.join(tu_entries) + tmx_footer
        
        with open(filepath, 'w', encoding='utf-8') as f:
            f.write(tmx_content)
        
        logger.info(f"Exported {len(self._units)} units to TMX: {filepath}")
    
    def import_tmx(self, filepath: str) -> int:
        """Import translations from TMX file.
        
        Args:
            filepath: Path to TMX file
        
        Returns:
            Number of translation units imported
        """
        import xml.etree.ElementTree as ET
        
        tree = ET.parse(filepath)
        root = tree.getroot()
        
        count = 0
        for tu in root.findall('.//tu'):
            tuvs = tu.findall('tuv')
            if len(tuvs) >= 2:
                source_text = tuvs[0].find('seg').text or ''
                target_text = tuvs[1].find('seg').text or ''
                source_locale = tuvs[0].get('{http://www.w3.org/XML/1998/namespace}lang', 'en-US')
                target_locale = tuvs[1].get('{http://www.w3.org/XML/1998/namespace}lang', 'en-US')
                
                unit = TranslationUnit(
                    source_text=source_text,
                    source_locale=source_locale,
                    target_locale=target_locale,
                    translated_text=target_text
                )
                self.add_translation(unit)
                count += 1
        
        logger.info(f"Imported {count} units from TMX: {filepath}")
        return count
    
    def _escape_xml(self, text: str) -> str:
        """Escape XML special characters."""
        return (
            text.replace('&', '&amp;')
                .replace('<', '&lt;')
                .replace('>', '&gt;')
                .replace('"', '&quot;')
                .replace("'", '&apos;')
        )
    
    def _save_to_storage(self) -> None:
        """Save translation memory to persistent storage."""
        if not self.storage_path:
            return
        
        data = {
            'version': '1.0',
            'units': [unit.to_dict() for unit in self._units]
        }
        
        os.makedirs(os.path.dirname(self.storage_path) or '.', exist_ok=True)
        with open(self.storage_path, 'w', encoding='utf-8') as f:
            json.dump(data, f, indent=2, ensure_ascii=False)
    
    def _load_from_storage(self) -> None:
        """Load translation memory from persistent storage."""
        if not self.storage_path or not os.path.exists(self.storage_path):
            return
        
        try:
            with open(self.storage_path, 'r', encoding='utf-8') as f:
                data = json.load(f)
            
            self._units = [TranslationUnit.from_dict(u) for u in data.get('units', [])]
            
            # Rebuild indices
            for idx, unit in enumerate(self._units):
                unit_hash = self._compute_hash(
                    unit.source_text, unit.source_locale, unit.target_locale
                )
                self._hash_index[unit_hash] = idx
            
            logger.info(f"Loaded {len(self._units)} units from storage")
        except Exception as e:
            logger.error(f"Failed to load translation memory: {e}")
    
    def clear(self) -> None:
        """Clear all translation units from memory."""
        self._units.clear()
        self._hash_index.clear()
        self._save_to_storage()
