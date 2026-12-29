"""Utility functions for SEO/GEO Framework."""
import re
import hashlib
import logging
from typing import Dict, List, Optional, Any

logger = logging.getLogger(__name__)


def slugify(text: str) -> str:
    """Convert text to URL-safe slug."""
    text = text.lower().strip()
    text = re.sub(r'[^\w\s-]+', '-', text)
    text = re.sub(r'-+', '-', text)
    text = re.sub(r'^-+|-$+', '', text)
    return text


def truncate_text(text: str, max_length: int = 160, suffix: str = '...') -> str:
    """Truncate text to max length with suffix."""
    if len(text) <= max_length:
        return text
    return text[:max_length - len(suffix)] + suffix


def extract_keywords(text: str, top_n: int = 10) -> List[str]:
    """Extract top N keywords from text using frequency analysis."""
    words = re.findall(r'\b\w+\b', text.lower())
    stopwords = {'the', 'a', 'an', 'is', 'are', 'was', 'were', 'be', 'been', 'being', 
                 'have', 'has', 'had', 'do', 'does', 'did', 'will', 'would', 'could', 'should', 
                 'may', 'might', 'must', 'shall', 'can', 'need', 'to', 'of', 'in', 'for', 
                 'on', 'with', 'at', 'by', 'from', 'as', 'into', 'through', 'during', 'before', 'after'}
    word_count: Dict[str, int] = {}
    for word in words:
        if word not in stopwords and len(word) > 2:
            word_count[word] = word_count.get(word, 0) + 1
    sorted_words = sorted(word_count.items(), key=lambda x: x[1], reverse=True)
    return [word for word, count in sorted_words[:top_n]]


def count_syllables(word: str) -> int:
    """Count syllables in a word."""
    word = word.lower().strip()
    if len(word) <= 3:
        return 1
    vowels = 'aeiouy'
    count = 0
    prev_is_vowel = False
    for char in word:
        is_vowel = char in vowels
        if is_vowel and not prev_is_vowel:
            count += 1
        prev_is_vowel = is_vowel
    if word.endswith('e'):
        count -= 1
    return max(1, count)


def calculate_readability(text: str) -> float:
    """Calculate Flesch-Kincaid readability score (0-100)."""
    if not text:
        return 0.0
    sentences = text.split('.')
    words = text.split()
    syllables = sum(count_syllables(word) for word in words)
    
    if len(sentences) == 0 or len(words) == 0:
        return 0.0
    
    avg_sentence_length = len(words) / len(sentences)
    avg_syllables = syllables / len(words)
    
    score = 206.835 - (1.015 * avg_sentence_length) - (84.6 * avg_syllables)
    return min(100, max(0, score))


def merge_dicts(base: Dict, *overrides: Dict) -> Dict:
    """Deep merge multiple dictionaries."""
    result = base.copy()
    for override in overrides:
        for key, value in override.items():
            if key in result and isinstance(result[key], dict) and isinstance(value, dict):
                result[key] = merge_dicts(result[key], value)
            else:
                result[key] = value
    return result


def flatten_dict(d: Dict, parent_key: str = '', sep: str = '.') -> Dict[str, Any]:
    """Flatten nested dictionary."""
    items = []
    for k, v in d.items():
        new_key = f"{parent_key}{sep}{k}" if parent_key else k
        if isinstance(v, dict):
            items.extend(flatten_dict(v, new_key, sep).items())
        else:
            items.append((new_key, v))
    return dict(items)


def hash_content(content: str) -> str:
    """Generate SHA256 hash of content."""
    return hashlib.sha256(content.encode()).hexdigest()


__all__ = [
    'slugify', 'truncate_text', 'extract_keywords', 'count_syllables',
    'calculate_readability', 'merge_dicts', 'flatten_dict', 'hash_content'
]
