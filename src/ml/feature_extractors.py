"""
Feature extractors for SEO ranking prediction.
"""
from typing import Dict, Any, List, Optional
import logging
import re

import numpy as np

logger = logging.getLogger(__name__)


class RankingFeatureExtractor:
    """
    Extract features from URL/page data for ranking prediction.
    
    Extracts 15+ features related to content quality, technical SEO,
    backlinks, and user experience signals.
    """
    
    # Feature names in order of extraction
    FEATURE_NAMES = [
        'content_score',           # 0-100 content quality score
        'backlinks_count',         # Number of backlinks
        'domain_authority',        # Domain authority score 0-100
        'page_speed_score',        # Page speed score 0-100
        'keyword_density',         # Keyword density percentage
        'content_length',          # Word count of content
        'mobile_friendly',         # Binary: 1 if mobile-friendly
        'https_enabled',           # Binary: 1 if HTTPS
        'url_length',              # Length of URL string
        'url_depth',               # Number of path segments
        'title_length',            # Length of title tag
        'meta_description_length', # Length of meta description
        'h1_count',                # Number of H1 tags
        'image_count',             # Number of images
        'internal_links',          # Number of internal links
        'external_links',          # Number of external links
        'schema_markup_present',   # Binary: 1 if schema exists
        'load_time_seconds',       # Page load time
    ]
    
    def __init__(self, normalize: bool = True):
        """
        Initialize the feature extractor.
        
        Args:
            normalize: Whether to normalize features to 0-1 range
        """
        self.normalize = normalize
        
        # Normalization ranges (min, max) for each feature
        self.ranges = {
            'content_score': (0, 100),
            'backlinks_count': (0, 10000),
            'domain_authority': (0, 100),
            'page_speed_score': (0, 100),
            'keyword_density': (0, 10),
            'content_length': (0, 5000),
            'mobile_friendly': (0, 1),
            'https_enabled': (0, 1),
            'url_length': (0, 200),
            'url_depth': (0, 10),
            'title_length': (0, 100),
            'meta_description_length': (0, 300),
            'h1_count': (0, 5),
            'image_count': (0, 50),
            'internal_links': (0, 100),
            'external_links': (0, 50),
            'schema_markup_present': (0, 1),
            'load_time_seconds': (0, 10),
        }
    
    def extract(self, url_data: Dict[str, Any]) -> np.ndarray:
        """
        Extract features from URL/page data.
        
        Args:
            url_data: Dictionary containing page metrics and data
            
        Returns:
            np.ndarray: Feature vector of shape (n_features,)
        """
        features = []
        
        # Content quality score (0-100)
        content_score = self._safe_float(url_data.get('content_score', 50))
        features.append(self._normalize('content_score', content_score))
        
        # Backlinks count
        backlinks = self._safe_int(url_data.get('backlinks_count', 
                                                 url_data.get('backlinks', 0)))
        features.append(self._normalize('backlinks_count', backlinks))
        
        # Domain authority (0-100)
        domain_auth = self._safe_float(url_data.get('domain_authority', 30))
        features.append(self._normalize('domain_authority', domain_auth))
        
        # Page speed score (0-100)
        page_speed = self._safe_float(url_data.get('page_speed_score',
                                                    url_data.get('page_speed', 50)))
        features.append(self._normalize('page_speed_score', page_speed))
        
        # Keyword density percentage
        kw_density = self._safe_float(url_data.get('keyword_density', 2.0))
        features.append(self._normalize('keyword_density', kw_density))
        
        # Content length (word count)
        content_len = self._safe_int(url_data.get('content_length',
                                                   url_data.get('word_count', 500)))
        features.append(self._normalize('content_length', content_len))
        
        # Mobile friendly (binary)
        mobile = 1 if url_data.get('mobile_friendly', True) else 0
        features.append(mobile)
        
        # HTTPS enabled (binary)
        url = url_data.get('url', '')
        https = 1 if url.startswith('https://') else 0
        features.append(https)
        
        # URL length
        url_len = len(url) if url else 50
        features.append(self._normalize('url_length', url_len))
        
        # URL depth (path segments)
        url_depth = self._calculate_url_depth(url)
        features.append(self._normalize('url_depth', url_depth))
        
        # Title length
        title_len = self._safe_int(url_data.get('title_length',
                                                 len(url_data.get('title', ''))))
        features.append(self._normalize('title_length', title_len))
        
        # Meta description length
        meta_len = self._safe_int(url_data.get('meta_description_length',
                                                len(url_data.get('meta_description', ''))))
        features.append(self._normalize('meta_description_length', meta_len))
        
        # H1 count
        h1_count = self._safe_int(url_data.get('h1_count', 1))
        features.append(self._normalize('h1_count', h1_count))
        
        # Image count
        img_count = self._safe_int(url_data.get('image_count', 5))
        features.append(self._normalize('image_count', img_count))
        
        # Internal links
        internal = self._safe_int(url_data.get('internal_links', 10))
        features.append(self._normalize('internal_links', internal))
        
        # External links
        external = self._safe_int(url_data.get('external_links', 3))
        features.append(self._normalize('external_links', external))
        
        # Schema markup present
        schema = 1 if url_data.get('schema_markup_present',
                                    url_data.get('schema_type')) else 0
        features.append(schema)
        
        # Load time
        load_time = self._safe_float(url_data.get('load_time_seconds',
                                                   url_data.get('load_time', 2.0)))
        features.append(self._normalize('load_time_seconds', load_time))
        
        return np.array(features, dtype=np.float64)
    
    def extract_batch(self, url_data_list: List[Dict[str, Any]]) -> np.ndarray:
        """
        Extract features from multiple URL/page data entries.
        
        Args:
            url_data_list: List of dictionaries containing page metrics
            
        Returns:
            np.ndarray: Feature matrix of shape (n_samples, n_features)
        """
        features = [self.extract(data) for data in url_data_list]
        return np.array(features, dtype=np.float64)
    
    def _normalize(self, feature_name: str, value: float) -> float:
        """Normalize a feature value to 0-1 range."""
        if not self.normalize:
            return value
        
        min_val, max_val = self.ranges.get(feature_name, (0, 1))
        
        if max_val == min_val:
            return 0.5
        
        normalized = (value - min_val) / (max_val - min_val)
        return max(0.0, min(1.0, normalized))
    
    def _safe_float(self, value: Any, default: float = 0.0) -> float:
        """Safely convert to float."""
        try:
            return float(value)
        except (TypeError, ValueError):
            return default
    
    def _safe_int(self, value: Any, default: int = 0) -> int:
        """Safely convert to int."""
        try:
            return int(value)
        except (TypeError, ValueError):
            return default
    
    def _calculate_url_depth(self, url: str) -> int:
        """Calculate URL path depth."""
        if not url:
            return 0
        
        # Remove protocol and domain
        match = re.match(r'https?://[^/]+(/.*)?', url)
        if match:
            path = match.group(1) or '/'
        else:
            path = url
        
        # Count path segments
        path = path.rstrip('/')
        return path.count('/')
    
    def get_feature_names(self) -> List[str]:
        """Get list of feature names."""
        return self.FEATURE_NAMES.copy()
    
    def get_feature_count(self) -> int:
        """Get number of features."""
        return len(self.FEATURE_NAMES)
