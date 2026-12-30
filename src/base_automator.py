"""
Base Automator for SEO/GEO Framework
Provides abstract base class for all section automators
"""
from abc import ABC, abstractmethod
from typing import Dict, Any, List, Optional
from datetime import datetime, timezone
import json


class BaseAutomator(ABC):
    """Abstract base class for all SEO/GEO section automators"""
    
    def __init__(self, config: Optional[Dict[str, Any]] = None):
        self.config = config or {}
        self.section_id = self.__class__.__name__.replace('Automator', '')
        self.created_at = datetime.now(timezone.utc)
        
    @abstractmethod
    def process(self, payload: Dict[str, Any]) -> Dict[str, Any]:
        """
        Process the payload and return updated data
        
        Args:
            payload: Input data dictionary containing post/SEO data
            
        Returns:
            Updated payload dictionary with section-specific fields
        """
        pass
    
    @abstractmethod
    def validate(self, payload: Dict[str, Any]) -> bool:
        """
        Validate the payload has required fields for this section
        
        Args:
            payload: Input data dictionary
            
        Returns:
            True if valid, False otherwise
        """
        pass
    
    def get_metadata(self) -> Dict[str, Any]:
        """Return metadata about this automator"""
        return {
            'section_id': self.section_id,
            'class_name': self.__class__.__name__,
            'created_at': self.created_at.isoformat(),
            'config': self.config
        }
    
    def log(self, message: str, level: str = 'INFO'):
        """Log a message with timestamp"""
        timestamp = datetime.now(timezone.utc).isoformat()
        print(f"[{timestamp}] [{self.section_id}] [{level}] {message}")


class RowPayloadTemplate:
    """Template for SEO/GEO row payload structure"""
    
    @staticmethod
    def create_empty() -> Dict[str, Any]:
        """Create empty payload with all 80 core columns"""
        return {
            # Core Post Fields
            'post_id': None,
            'post_title': '',
            'post_content': '',
            'post_excerpt': '',
            'post_status': 'draft',
            'post_type': 'post',
            'post_author': None,
            'post_date': None,
            'post_modified': None,
            
            # SEO Core Fields
            'seo_title': '',
            'meta_description': '',
            'focus_keyword': '',
            'canonical_url': '',
            'url_slug': '',
            'schema_type': 'Article',
            'schema_markup': {},
            
            # Content Structure
            'h1_title': '',
            'h2_questions': [],
            'h3_subheadings': [],
            'word_count': 0,
            'reading_time': 0,
            
            # SERP Research (Section B)
            'serp_snapshot_raw': {},
            'paa_extraction': [],
            'competitor_missing_gaps': [],
            
            # Content Brief (Section C)
            'content_brief': {},
            'target_audience': '',
            'content_goals': [],
            
            # Entity Knowledge Graph (Section K)
            'primary_entity_mid': '',
            'about_schema_urls': [],
            'mentions_schema_urls': [],
            'entity_relationships': [],
            
            # Passage Optimization (Section L)
            'bluf_paragraph': '',
            'snippet_bait_block': '',
            'featured_snippet_target': False,
            
            # Media Assets (Section M)
            'image_prompts': [],
            'seo_filenames': [],
            'alt_texts': [],
            'media_urls': [],
            
            # Backlinks (Section N)
            'backlink_profile': {},
            'referring_domains': [],
            'anchor_texts': [],
            
            # Metadata
            'created_at': datetime.now(timezone.utc).isoformat(),
            'updated_at': datetime.now(timezone.utc).isoformat(),
            'processing_status': 'pending',
            'errors': []
        }
    
    @staticmethod
    def validate_schema(payload: Dict[str, Any]) -> tuple[bool, List[str]]:
        """Validate payload has required core fields"""
        required_fields = [
            'post_id', 'post_title', 'seo_title', 
            'meta_description', 'focus_keyword'
        ]
        
        errors = []
        for field in required_fields:
            if field not in payload:
                errors.append(f"Missing required field: {field}")
        
        return len(errors) == 0, errors
