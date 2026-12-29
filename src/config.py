"""
SEO/GEO Framework Configuration Module

Centralized configuration management with environment variable support,
validation, and sensible defaults.
"""

import os
from dataclasses import dataclass, field
from typing import Optional, Dict, List, Any
from pathlib import Path
from dotenv import load_dotenv

# Load environment variables from .env file
load_dotenv()


@dataclass
class APIConfig:
    """Configuration for external API credentials."""
    
    # Google API
    google_api_key: Optional[str] = None
    google_cx: Optional[str] = None  # Custom Search Engine ID
    
    # Search/Research APIs (allowed stack)
    brave_api_key: Optional[str] = None
    tavily_api_key: Optional[str] = None
    perplexity_api_key: Optional[str] = None
    glm_api_key: Optional[str] = None
    
    # LLM APIs
    openai_api_key: Optional[str] = None
    anthropic_api_key: Optional[str] = None
    google_ai_key: Optional[str] = None
    
    def __post_init__(self):
        # Load from environment variables
        self.google_api_key = self.google_api_key or os.getenv('GOOGLE_API_KEY')
        self.google_cx = self.google_cx or os.getenv('GOOGLE_CX')
        self.brave_api_key = self.brave_api_key or os.getenv('BRAVE_SEARCH_API_KEY')
        self.tavily_api_key = self.tavily_api_key or os.getenv('TAVILY_API_KEY')
        self.perplexity_api_key = self.perplexity_api_key or os.getenv('PERPLEXITY_API_KEY')
        self.glm_api_key = self.glm_api_key or os.getenv('GLM_API_KEY')
        self.openai_api_key = self.openai_api_key or os.getenv('OPENAI_API_KEY')
        self.anthropic_api_key = self.anthropic_api_key or os.getenv('ANTHROPIC_API_KEY')
        self.google_ai_key = self.google_ai_key or os.getenv('GOOGLE_AI_KEY')


@dataclass
class RetryConfig:
    """Configuration for retry policies."""
    
    max_retries: int = 3
    base_delay: float = 1.0
    max_delay: float = 60.0
    exponential_base: float = 2.0
    jitter: bool = True
    
    # HTTP-specific
    retry_status_codes: List[int] = field(default_factory=lambda: [429, 500, 502, 503, 504])


@dataclass
class ConcurrencyConfig:
    """Configuration for concurrency limits."""
    
    max_concurrent_requests: int = 10
    rate_limit_per_second: float = 5.0
    request_timeout: float = 30.0
    connection_timeout: float = 10.0


@dataclass
class ContentConfig:
    """Configuration for content generation."""
    
    min_word_count: int = 1500
    max_word_count: int = 5000
    target_reading_level: int = 8  # Flesch-Kincaid grade level
    min_keyword_density: float = 0.01
    max_keyword_density: float = 0.03
    
    # Structure requirements
    min_h2_count: int = 5
    question_h2_ratio: float = 0.5  # 50% of H2s should be questions
    min_internal_links: int = 3
    min_external_links: int = 2
    
    # BLUF requirements
    bluf_max_words: int = 50
    bluf_position: str = "first_paragraph"


@dataclass
class IndustryLeadingConfig:
    """Configuration for industry-leading long-form SEO content.
    
    Based on 2024-2025 Google SEO guidelines:
    - Blog posts: 1,500-2,500 words optimal
    - Top 10 ranking pages: average 2,400 words
    - Comprehensive guides: 3,000-5,000 words
    - Pillar pages: 4,000-7,000 words
    """
    
    # Page-level word targets
    min_page_words: int = 2000
    optimal_page_words: int = 4000
    max_page_words: int = 10000
    
    # H2 section word targets
    h2_section_min_words: int = 300
    h2_section_max_words: int = 600
    h2_section_optimal_words: int = 450
    
    # Structure requirements
    min_h2_sections: int = 5
    optimal_h2_sections: int = 8
    max_h2_sections: int = 15
    
    # Chunking for LLM processing
    chunk_size_chars: int = 4000
    chunk_overlap_chars: int = 400
    
    # Content depth indicators
    min_bluf_words: int = 75
    max_bluf_words: int = 150
    min_key_points: int = 3
    max_key_points: int = 7
    
    # E-E-A-T requirements
    min_external_sources: int = 3
    min_data_points: int = 5
    require_author_bio: bool = True
    require_publish_date: bool = True
    require_last_updated: bool = True


@dataclass
class SchemaConfig:
    """Configuration for structured data."""
    
    default_schema_type: str = "Article"
    supported_schema_types: List[str] = field(default_factory=lambda: [
        "Article", "BlogPosting", "HowTo", "FAQPage", "NewsArticle",
        "Product", "Review", "LocalBusiness", "Organization", "Person"
    ])
    
    # Entity linking
    entity_confidence_threshold: float = 0.7
    max_entities_per_article: int = 20


@dataclass
class LoggingConfig:
    """Configuration for logging."""
    
    log_level: str = "INFO"
    log_format: str = "%(asctime)s - %(name)s - %(levelname)s - %(message)s"
    log_file: Optional[str] = None
    log_to_console: bool = True
    log_to_file: bool = False
    
    def __post_init__(self):
        self.log_level = os.getenv('LOG_LEVEL', self.log_level)
        log_file_env = os.getenv('LOG_FILE')
        if log_file_env:
            self.log_file = log_file_env
            self.log_to_file = True


@dataclass
class SEOGEOConfig:
    """
    Main configuration class for SEO/GEO Framework.
    
    Usage:
        config = SEOGEOConfig()
        config.api.google_api_key  # Access nested config
    """
    
    api: APIConfig = field(default_factory=APIConfig)
    retry: RetryConfig = field(default_factory=RetryConfig)
    concurrency: ConcurrencyConfig = field(default_factory=ConcurrencyConfig)
    content: ContentConfig = field(default_factory=ContentConfig)
    industry_leading: IndustryLeadingConfig = field(default_factory=IndustryLeadingConfig)
    schema: SchemaConfig = field(default_factory=SchemaConfig)
    logging: LoggingConfig = field(default_factory=LoggingConfig)
    
    # Project paths
    project_root: Path = field(default_factory=lambda: Path(__file__).parent.parent)
    output_dir: Path = field(default=None)
    cache_dir: Path = field(default=None)
    
    def __post_init__(self):
        if self.output_dir is None:
            self.output_dir = self.project_root / "output"
        if self.cache_dir is None:
            self.cache_dir = self.project_root / ".cache"
        
        # Ensure directories exist
        self.output_dir.mkdir(parents=True, exist_ok=True)
        self.cache_dir.mkdir(parents=True, exist_ok=True)
    
    @classmethod
    def from_env(cls) -> "SEOGEOConfig":
        """Create configuration from environment variables."""
        return cls()
    
    def validate(self) -> List[str]:
        """Validate configuration and return list of issues."""
        issues = []
        
        # Check for required API keys
        if not self.api.google_api_key:
            issues.append("GOOGLE_API_KEY not set - SERP analysis will be limited")
        
        # Validate numeric ranges
        if not (0 < self.content.min_keyword_density <= 0.1):
            issues.append(f"min_keyword_density should be between 0 and 0.1, got {self.content.min_keyword_density}")
        
        if self.content.question_h2_ratio < 0 or self.content.question_h2_ratio > 1:
            issues.append(f"question_h2_ratio should be between 0 and 1, got {self.content.question_h2_ratio}")
        
        return issues


# Global configuration instance
_config: Optional[SEOGEOConfig] = None


def get_config() -> SEOGEOConfig:
    """Get the global configuration instance."""
    global _config
    if _config is None:
        _config = SEOGEOConfig.from_env()
    return _config


def set_config(config: SEOGEOConfig) -> None:
    """Set the global configuration instance."""
    global _config
    _config = config


# Convenience functions
def get_api_key(service: str) -> Optional[str]:
    """Get API key for a specific service."""
    config = get_config()
    key_map = {
        'google': config.api.google_api_key,
        'brave': config.api.brave_api_key,
        'tavily': config.api.tavily_api_key,
        'perplexity': config.api.perplexity_api_key,
        'glm': config.api.glm_api_key,
        'openai': config.api.openai_api_key,
        'anthropic': config.api.anthropic_api_key,
        'google_ai': config.api.google_ai_key,
    }
    return key_map.get(service.lower())
