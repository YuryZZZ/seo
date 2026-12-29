"""Metadata automators for Section B: SEO Metadata."""
from typing import Dict, Any, Optional, List
from ..base_automator import BaseAutomator
import re

class MetaDescriptionAutomator(BaseAutomator):
    """Automates meta description generation and validation."""
    
    def __init__(self):
        super().__init__()
        self.field_name = "meta_description"
        self.section = "B"
        
    def validate(self, value: str, context: Dict[str, Any]) -> Dict[str, Any]:
        """Validate meta description."""
        result = {"valid": True, "errors": [], "warnings": []}
        
        if not value or not isinstance(value, str):
            result["valid"] = False
            result["errors"].append("Meta description must be a non-empty string")
            return result
            
        # Check length
        if len(value) < 120:
            result["warnings"].append("Meta description is too short (< 120 chars)")
        elif len(value) > 160:
            result["warnings"].append("Meta description is too long (> 160 chars)")
            
        # Check for focus keyword if provided
        focus_keyword = context.get("focus_keyword")
        if focus_keyword and focus_keyword.lower() not in value.lower():
            result["warnings"].append(f"Focus keyword '{focus_keyword}' not found in meta description")
            
        # Check for call to action
        cta_words = ["learn", "discover", "find", "get", "try", "explore", "see"]
        has_cta = any(word in value.lower() for word in cta_words)
        if not has_cta:
            result["warnings"].append("Meta description lacks a clear call-to-action")
            
        return result
        
    def automate(self, context: Dict[str, Any]) -> str:
        """Generate meta description automatically."""
        title = context.get("post_title", "")
        content = context.get("post_content", "")
        focus_keyword = context.get("focus_keyword", "")
        
        # Extract first meaningful paragraph
        paragraphs = [p.strip() for p in content.split("\n\n") if p.strip()]
        first_para = paragraphs[0] if paragraphs else ""
        
        # Create meta description
        if focus_keyword:
            base = f"Learn about {focus_keyword}. {first_para[:100]}"
        else:
            base = f"{title}. {first_para[:120]}"
            
        # Ensure proper length
        if len(base) > 160:
            base = base[:157] + "..."
        elif len(base) < 120 and first_para:
            # Add more content
            extra = first_para[100:200] if len(first_para) > 100 else ""
            base = f"{base} {extra}".strip()
            if len(base) > 160:
                base = base[:157] + "..."
                
        return base
        
    def get_failure_mode(self) -> str:
        """Return failure mode."""
        return "use_default"

class SEOTitleAutomator(BaseAutomator):
    """Automates SEO title generation and validation."""
    
    def __init__(self):
        super().__init__()
        self.field_name = "seo_title"
        self.section = "B"
        
    def validate(self, value: str, context: Dict[str, Any]) -> Dict[str, Any]:
        """Validate SEO title."""
        result = {"valid": True, "errors": [], "warnings": []}
        
        if not value or not isinstance(value, str):
            result["valid"] = False
            result["errors"].append("SEO title must be a non-empty string")
            return result
            
        # Check length
        if len(value) < 30:
            result["warnings"].append("SEO title is too short (< 30 chars)")
        elif len(value) > 60:
            result["warnings"].append("SEO title is too long (> 60 chars)")
            
        # Check for focus keyword if provided
        focus_keyword = context.get("focus_keyword")
        if focus_keyword and focus_keyword.lower() not in value.lower():
            result["warnings"].append(f"Focus keyword '{focus_keyword}' not found in SEO title")
            
        # Check for brand/separator
        if "|" not in value and "-" not in value:
            result["warnings"].append("SEO title lacks separator (| or -) for brand name")
            
        return result
        
    def automate(self, context: Dict[str, Any]) -> str:
        """Generate SEO title automatically."""
        title = context.get("post_title", "")
        focus_keyword = context.get("focus_keyword", "")
        brand = context.get("brand_name", "Portals")
        
        # Create SEO title
        if focus_keyword:
            seo_title = f"{focus_keyword}: {title} | {brand}"
        else:
            seo_title = f"{title} | {brand}"
            
        # Ensure proper length
        if len(seo_title) > 60:
            # Truncate title part
            max_title_len = 60 - len(f" | {brand}") - 3
            truncated_title = title[:max_title_len] + "..."
            seo_title = f"{truncated_title} | {brand}"
            
        return seo_title
        
    def get_failure_mode(self) -> str:
        """Return failure mode."""
        return "use_post_title"

class CanonicalURLAutomator(BaseAutomator):
    """Automates canonical URL generation and validation."""
    
    def __init__(self):
        super().__init__()
        self.field_name = "canonical_url"
        self.section = "B"
        
    def validate(self, value: str, context: Dict[str, Any]) -> Dict[str, Any]:
        """Validate canonical URL."""
        result = {"valid": True, "errors": [], "warnings": []}
        
        if not value or not isinstance(value, str):
            result["valid"] = False
            result["errors"].append("Canonical URL must be a non-empty string")
            return result
            
        # Check URL format
        url_pattern = r'^https?://[^\s/$.?#].[^\s]*$'
        if not re.match(url_pattern, value):
            result["errors"].append("Invalid URL format")
            result["valid"] = False
            
        # Check for self-referential canonical
        current_url = context.get("url_slug", "")
        if current_url and value.endswith(current_url):
            result["warnings"].append("Canonical URL appears to be self-referential")
            
        return result
        
    def automate(self, context: Dict[str, Any]) -> str:
        """Generate canonical URL automatically."""
        base_url = context.get("site_url", "https://portals.example.com")
        url_slug = context.get("url_slug", "")
        
        if url_slug:
            # Ensure slug starts with /
            if not url_slug.startswith("/"):
                url_slug = "/" + url_slug
            return f"{base_url}{url_slug}"
        else:
            # Generate from title
            title = context.get("post_title", "untitled")
            slug = re.sub(r'[^\w\s-]', '', title.lower())
            slug = re.sub(r'[-\s]+', '-', slug)
            return f"{base_url}/{slug}"
        
    def get_failure_mode(self) -> str:
        """Return failure mode."""
        return "use_site_root"

class RobotsDirectivesAutomator(BaseAutomator):
    """Automates robots directives generation and validation."""
    
    def __init__(self):
        super().__init__()
        self.field_name = "robots_directives"
        self.section = "B"
        
    def validate(self, value: str, context: Dict[str, Any]) -> Dict[str, Any]:
        """Validate robots directives."""
        result = {"valid": True, "errors": [], "warnings": []}
        
        if not value or not isinstance(value, str):
            result["valid"] = False
            result["errors"].append("Robots directives must be a non-empty string")
            return result
            
        # Check for valid directives
        valid_directives = ["index", "noindex", "follow", "nofollow", "none", "all", 
                           "noarchive", "nosnippet", "max-snippet", "max-image-preview", 
                           "max-video-preview"]
        
        directives = [d.strip() for d in value.split(",")]
        for directive in directives:
            if directive not in valid_directives:
                result["warnings"].append(f"Unknown robots directive: {directive}")
                
        # Check for conflicting directives
        if "index" in directives and "noindex" in directives:
            result["errors"].append("Conflicting directives: index and noindex")
            result["valid"] = False
        if "follow" in directives and "nofollow" in directives:
            result["errors"].append("Conflicting directives: follow and nofollow")
            result["valid"] = False
            
        return result
        
    def automate(self, context: Dict[str, Any]) -> str:
        """Generate robots directives automatically."""
        # Default to index, follow for most content
        content_type = context.get("schema_type", "Article")
        
        if content_type in ["FAQPage", "HowTo", "Recipe"]:
            return "index, follow, max-snippet:50"
        elif content_type == "VideoObject":
            return "index, follow, max-video-preview:standard"
        else:
            return "index, follow"
        
    def get_failure_mode(self) -> str:
        """Return failure mode."""
        return "use_index_follow"

class FocusKeywordAutomator(BaseAutomator):
    """Automates focus keyword extraction and validation."""
    
    def __init__(self):
        super().__init__()
        self.field_name = "focus_keyword"
        self.section = "B"
        
    def validate(self, value: str, context: Dict[str, Any]) -> Dict[str, Any]:
        """Validate focus keyword."""
        result = {"valid": True, "errors": [], "warnings": []}
        
        if not value or not isinstance(value, str):
            result["valid"] = False
            result["errors"].append("Focus keyword must be a non-empty string")
            return result
            
        # Check length
        if len(value.split()) > 3:
            result["warnings"].append("Focus keyword should be 1-3 words max")
            
        # Check for special characters
        if re.search(r'[^\w\s-]', value):
            result["warnings"].append("Focus keyword contains special characters")
            
        return result
        
    def automate(self, context: Dict[str, Any]) -> str:
        """Extract focus keyword automatically."""
        title = context.get("post_title", "")
        content = context.get("post_content", "")
        
        # Simple extraction: use first significant noun phrase from title
        words = title.split()
        if len(words) >= 2:
            # Take first 2-3 words as focus keyword
            return " ".join(words[:min(3, len(words))])
        elif title:
            return title
        else:
            # Fallback: extract from content
            sentences = content.split(".")
            if sentences:
                first_sentence = sentences[0]
                words = first_sentence.split()[:3]
                return " ".join(words)
                
        return "seo optimization"
        
    def get_failure_mode(self) -> str:
        """Return failure mode."""
        return "use_generic"

class SecondaryKeywordsAutomator(BaseAutomator):
    """Automates secondary keywords extraction and validation."""
    
    def __init__(self):
        super().__init__()
        self.field_name = "secondary_keywords"
        self.section = "B"
        
    def validate(self, value: List[str], context: Dict[str, Any]) -> Dict[str, Any]:
        """Validate secondary keywords."""
        result = {"valid": True, "errors": [], "warnings": []}
        
        if not isinstance(value, list):
            result["valid"] = False
            result["errors"].append("Secondary keywords must be a list")
            return result
            
        if len(value) == 0:
            result["warnings"].append("No secondary keywords provided")
            
        # Check each keyword
        for i, keyword in enumerate(value):
            if not isinstance(keyword, str):
                result["errors"].append(f"Keyword at index {i} is not a string")
                result["valid"] = False
            elif len(keyword.split()) > 3:
                result["warnings"].append(f"Keyword '{keyword}' should be 1-3 words max")
                
        # Check for duplicates
        if len(value) != len(set(value)):
            result["warnings"].append("Duplicate keywords found")
            
        return result
        
    def automate(self, context: Dict[str, Any]) -> List[str]:
        """Extract secondary keywords automatically."""
        title = context.get("post_title", "")
        content = context.get("post_content", "")
        focus_keyword = context.get("focus_keyword", "")
        
        # Simple extraction logic
        keywords = []
        
        # Add variations of focus keyword
        if focus_keyword:
            words = focus_keyword.split()
            if len(words) > 1:
                # Create variations
                keywords.append(f"{words[-1]} {words[0]}")
                keywords.append("best " + focus_keyword)
                keywords.append(focus_keyword + " guide")
                
        # Extract from title (excluding focus keyword)
        title_words = set(title.lower().split())
        if focus_keyword:
            focus_words = set(focus_keyword.lower().split())
            title_words -= focus_words
            
        keywords.extend(list(title_words)[:5])
        
        # Deduplicate and limit
        unique_keywords = list(dict.fromkeys(keywords))[:10]
        
        return unique_keywords
        
    def get_failure_mode(self) -> str:
        """Return failure mode."""
        return "use_empty_list"
