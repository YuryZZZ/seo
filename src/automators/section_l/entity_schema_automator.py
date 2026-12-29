"""
Entity Schema Automator (L1)
Generates Article, WebPage schema.org JSON-LD structured data.
"""

import json
import re
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Any
from datetime import datetime


@dataclass
class SchemaResult:
    """Result container for schema generation."""
    schema_type: str
    json_ld: Dict[str, Any]
    validity: bool
    metadata: Dict[str, Any] = field(default_factory=dict)
    errors: List[str] = field(default_factory=list)


class BaseSchemaAutomator:
    """Base class for all schema automators."""
    
    SCHEMA_CONTEXT = "https://schema.org"
    
    def __init__(self):
        self.errors: List[str] = []
    
    def _clean_text(self, text: str) -> str:
        """Clean and normalize text for schema."""
        if not text:
            return ""
        text = re.sub(r'\s+', ' ', text).strip()
        text = re.sub(r'<[^>]+>', '', text)
        return text
    
    def _validate_url(self, url: str) -> bool:
        """Validate URL format."""
        if not url:
            return False
        pattern = r'^https?://[^\s/$.?#].[^\s]*$'
        return bool(re.match(pattern, url))
    
    def _format_date(self, date_str: str) -> str:
        """Format date to ISO 8601 format."""
        if not date_str:
            return datetime.now().strftime('%Y-%m-%d')
        try:
            if 'T' in date_str:
                return date_str.split('T')[0]
            return date_str
        except:
            return datetime.now().strftime('%Y-%m-%d')
    
    def _build_json_ld(self, schema_dict: Dict[str, Any]) -> str:
        """Build JSON-LD script tag."""
        return json.dumps(schema_dict, ensure_ascii=False, indent=2)
    
    def generate_schema(self, content: Dict[str, Any]) -> SchemaResult:
        """Override in subclasses."""
        raise NotImplementedError


class EntitySchemaAutomator(BaseSchemaAutomator):
    """
    Generates Article and WebPage schema.org JSON-LD.
    Handles L1: Entity Schema automation.
    """
    
    SUPPORTED_TYPES = ['Article', 'WebPage', 'BlogPosting', 'NewsArticle', 'TechArticle']
    
    def __init__(self):
        super().__init__()
    
    def generate_schema(self, content: Dict[str, Any]) -> SchemaResult:
        """Generate Article or WebPage schema based on content type."""
        self.errors = []
        schema_type = content.get('schema_type', 'Article')
        
        if schema_type not in self.SUPPORTED_TYPES:
            schema_type = 'Article'
        
        try:
            if schema_type in ['Article', 'BlogPosting', 'NewsArticle', 'TechArticle']:
                json_ld = self._build_article_schema(content)
            else:
                json_ld = self._build_webpage_schema(content)
            
            validity = self._validate_schema(json_ld)
            
            return SchemaResult(
                schema_type=schema_type,
                json_ld=json_ld,
                validity=validity,
                metadata={
                    'generated_at': datetime.now().isoformat(),
                    'fields_populated': len([k for k, v in json_ld.items() if v]),
                },
                errors=self.errors
            )
        except Exception as e:
            self.errors.append(str(e))
            return SchemaResult(
                schema_type=schema_type,
                json_ld={},
                validity=False,
                metadata={},
                errors=self.errors
            )
    
    def _build_article_schema(self, content: Dict[str, Any]) -> Dict[str, Any]:
        """Build Article schema JSON-LD."""
        schema = {
            "@context": self.SCHEMA_CONTEXT,
            "@type": content.get('schema_type', 'Article'),
        }
        
        # Required fields
        if content.get('headline'):
            schema['headline'] = self._clean_text(content['headline'])[:110]
        
        if content.get('author'):
            author = content['author']
            if isinstance(author, str):
                schema['author'] = {
                    "@type": "Person",
                    "name": author
                }
            elif isinstance(author, dict):
                schema['author'] = {
                    "@type": author.get('type', 'Person'),
                    "name": author.get('name', ''),
                    "url": author.get('url', '')
                }
        
        # Date fields
        if content.get('date_published'):
            schema['datePublished'] = self._format_date(content['date_published'])
        if content.get('date_modified'):
            schema['dateModified'] = self._format_date(content['date_modified'])
        
        # Content fields
        if content.get('description'):
            schema['description'] = self._clean_text(content['description'])[:300]
        if content.get('article_body'):
            schema['articleBody'] = self._clean_text(content['article_body'])
        
        # Image
        if content.get('image'):
            images = content['image'] if isinstance(content['image'], list) else [content['image']]
            valid_images = [img for img in images if self._validate_url(img)]
            if valid_images:
                schema['image'] = valid_images[0] if len(valid_images) == 1 else valid_images
        
        # Publisher
        if content.get('publisher'):
            publisher = content['publisher']
            schema['publisher'] = {
                "@type": "Organization",
                "name": publisher.get('name', ''),
                "logo": {
                    "@type": "ImageObject",
                    "url": publisher.get('logo_url', '')
                } if publisher.get('logo_url') else {}
            }
        
        # URL
        if content.get('url') and self._validate_url(content['url']):
            schema['url'] = content['url']
        
        # Word count
        if content.get('word_count'):
            schema['wordCount'] = content['word_count']
        elif content.get('article_body'):
            schema['wordCount'] = len(content['article_body'].split())
        
        # Article section
        if content.get('section'):
            schema['articleSection'] = content['section']
        
        # Keywords
        if content.get('keywords'):
            keywords = content['keywords']
            if isinstance(keywords, list):
                schema['keywords'] = ', '.join(keywords)
            else:
                schema['keywords'] = keywords
        
        # Main entity of page
        if content.get('main_entity_url'):
            schema['mainEntityOfPage'] = {
                "@type": "WebPage",
                "@id": content['main_entity_url']
            }
        
        return schema
    
    def _build_webpage_schema(self, content: Dict[str, Any]) -> Dict[str, Any]:
        """Build WebPage schema JSON-LD."""
        schema = {
            "@context": self.SCHEMA_CONTEXT,
            "@type": "WebPage",
        }
        
        if content.get('name'):
            schema['name'] = self._clean_text(content['name'])
        
        if content.get('description'):
            schema['description'] = self._clean_text(content['description'])[:300]
        
        if content.get('url') and self._validate_url(content['url']):
            schema['url'] = content['url']
        
        if content.get('image'):
            schema['image'] = content['image']
        
        if content.get('date_published'):
            schema['datePublished'] = self._format_date(content['date_published'])
        if content.get('date_modified'):
            schema['dateModified'] = self._format_date(content['date_modified'])
        
        if content.get('author'):
            schema['author'] = {
                "@type": "Person",
                "name": content['author'] if isinstance(content['author'], str) else content['author'].get('name', '')
            }
        
        # Breadcrumb
        if content.get('breadcrumbs'):
            schema['breadcrumb'] = {
                "@type": "BreadcrumbList",
                "itemListElement": self._build_breadcrumbs(content['breadcrumbs'])
            }
        
        return schema
    
    def _build_breadcrumbs(self, breadcrumbs: List[Dict[str, str]]) -> List[Dict[str, Any]]:
        """Build breadcrumb items."""
        items = []
        for i, crumb in enumerate(breadcrumbs, 1):
            items.append({
                "@type": "ListItem",
                "position": i,
                "name": crumb.get('name', ''),
                "item": crumb.get('url', '')
            })
        return items
    
    def _validate_schema(self, schema: Dict[str, Any]) -> bool:
        """Validate generated schema has required fields."""
        required = ['@context', '@type']
        
        for field in required:
            if field not in schema:
                self.errors.append(f"Missing required field: {field}")
                return False
        
        if schema['@type'] in ['Article', 'BlogPosting', 'NewsArticle']:
            if 'headline' not in schema:
                self.errors.append("Article schema requires headline")
                return False
            if 'author' not in schema:
                self.errors.append("Article schema requires author")
                return False
        
        return True
    
    def to_script_tag(self, result: SchemaResult) -> str:
        """Convert schema result to HTML script tag."""
        if not result.validity:
            return ""
        json_str = json.dumps(result.json_ld, ensure_ascii=False, indent=2)
        return f'<script type="application/ld+json">\n{json_str}\n</script>'
