"""Utility functions for SEO/GEO Framework."""
import re
import hashlib
import unicodedata
from datetime import datetime, timezone
from typing import Optional, List, Any
from pathlib import Path


def slugify(text: str, max_length: int = 100) -> str:
    """Convert text to URL-safe slug."""
    text = unicodedata.normalize('NFKD', text)
    text = text.lower()
    text = re.sub(r'[^a-z0-9\s-]', '', text)
    text = re.sub(r'[\s_]+', '-', text)
    text = re.sub(r'-+', '-', text)
    text = text.strip('-')
    return text[:max_length]


def generate_hash(content: str, length: int = 8) -> str:
    """Generate a short hash from content."""
    return hashlib.md5(content.encode()).hexdigest()[:length]


def truncate_text(text: str, max_length: int = 160, suffix: str = "...") -> str:
    """Truncate text to max length, preserving word boundaries."""
    if len(text) <= max_length:
        return text
    truncated = text[:max_length - len(suffix)].rsplit(' ', 1)[0]
    return truncated + suffix


def extract_keywords(text: str, min_length: int = 3) -> List[str]:
    """Extract potential keywords from text."""
    words = re.findall(r'\b[a-zA-Z]{' + str(min_length) + r',}\b', text.lower())
    return list(set(words))


def calculate_reading_time(text: str, wpm: int = 200) -> int:
    """Calculate reading time in minutes."""
    words = len(text.split())
    return max(1, round(words / wpm))


def is_valid_url(url: str) -> bool:
    """Check if URL is valid."""
    pattern = re.compile(
        r'^https?://'  # http:// or https://
        r'(?:(?:[A-Z0-9](?:[A-Z0-9-]{0,61}[A-Z0-9])?\.)+[A-Z]{2,6}\.?|'  # domain
        r'localhost|'  # localhost
        r'\d{1,3}\.\d{1,3}\.\d{1,3}\.\d{1,3})'  # IP
        r'(?::\d+)?'  # optional port
        r'(?:/?|[/?]\S+)$', re.IGNORECASE)
    return bool(pattern.match(url))


def clean_html(text: str) -> str:
    """Remove HTML tags from text."""
    clean = re.sub(r'<[^>]+>', '', text)
    return re.sub(r'\s+', ' ', clean).strip()


def format_timestamp(dt: Optional[datetime] = None) -> str:
    """Format datetime to ISO 8601 string."""
    if dt is None:
        dt = datetime.now(timezone.utc)
    return dt.strftime('%Y-%m-%dT%H:%M:%SZ')


def chunk_list(items: List[Any], chunk_size: int) -> List[List[Any]]:
    """Split list into chunks."""
    return [items[i:i + chunk_size] for i in range(0, len(items), chunk_size)]

def calculate_readability(text: str) -> float:
    """Calculate Flesch reading ease score."""
    words = text.split()
    if not words:
        return 0.0
    sentences = text.count('.') + text.count('!') + text.count('?') + 1
    syllables = sum(_count_syllables(w) for w in words)
    if sentences == 0:
        return 0.0
    score = 206.835 - 1.015 * (len(words) / sentences) - 84.6 * (syllables / len(words))
    return round(max(0, min(100, score)), 2)

def _count_syllables(word: str) -> int:
    """Count syllables in a word."""
    word = word.lower().strip()
    if len(word) <= 3:
        return 1
    count = 0
    vowels = 'aeiouy'
    prev_is_vowel = False
    for char in word:
        is_vowel = char in vowels
        if is_vowel and not prev_is_vowel:
            count += 1
        prev_is_vowel = is_vowel
    return max(1, count)

def merge_dicts(*dicts: dict) -> dict:
    """Merge multiple dictionaries."""
    result = {}
    for d in dicts:
        if d:
            result.update(d)
    return result

def flatten_dict(d: dict, parent_key: str = '', sep: str = '_') -> dict:
    """Flatten nested dictionary."""
    items = []
    for k, v in d.items():
        new_key = f'{parent_key}{sep}{k}' if parent_key else k
        if isinstance(v, dict):
            items.extend(flatten_dict(v, new_key, sep).items())
        else:
            items.append((new_key, v))
    return dict(items)

def hash_content(content: str, algorithm: str = 'md5') -> str:
    """Hash content using specified algorithm."""
    if algorithm == 'md5':
        return hashlib.md5(content.encode()).hexdigest()
    elif algorithm == 'sha256':
        return hashlib.sha256(content.encode()).hexdigest()
    return hashlib.md5(content.encode()).hexdigest()
