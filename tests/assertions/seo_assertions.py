"""
SEO Assertion Functions
Custom assertion helpers for SEO content validation.
"""
import re
from typing import Optional, List, Tuple


def assert_valid_seo_score(score: float, min_threshold: float = 70) -> None:
    """Assert that SEO score meets minimum threshold.
    
    Args:
        score: Calculated SEO score (0-100)
        min_threshold: Minimum acceptable score (default: 70)
        
    Raises:
        AssertionError: If score is below threshold
    """
    if not isinstance(score, (int, float)):
        raise AssertionError(f"SEO score must be numeric, got {type(score).__name__}: {score}")
    
    if score < min_threshold:
        raise AssertionError(f"SEO score {score} below threshold {min_threshold}")


def assert_keyword_present(content: str, keyword: str, min_count: int = 1) -> None:
    """Assert that keyword appears at least min_count times in content.
    
    Args:
        content: Text content to search
        keyword: Keyword to find (case-insensitive)
        min_count: Minimum occurrences expected (default: 1)
        
    Raises:
        AssertionError: If keyword count is below minimum
    """
    if not content or not keyword:
        raise AssertionError("Content and keyword must be non-empty strings")
    
    normalized_content = content.lower()
    normalized_keyword = keyword.lower()
    count = normalized_content.count(normalized_keyword)
    
    if count < min_count:
        raise AssertionError(f"Keyword '{keyword}' found {count} times, expected >= {min_count}")


def assert_title_length(title: str, min_len: int = 30, max_len: int = 60) -> None:
    """Assert that title length is within optimal range for SEO.
    
    Args:
        title: Page title text
        min_len: Minimum optimal length (default: 30)
        max_len: Maximum optimal length (default: 60)
        
    Raises:
        AssertionError: If title length is outside optimal range
    """
    if not title:
        raise AssertionError("Title cannot be empty")
    
    length = len(title)
    if length < min_len:
        raise AssertionError(f"Title length {length} is too short (min {min_len}): '{title}'")
    elif length > max_len:
        raise AssertionError(f"Title length {length} is too long (max {max_len}): '{title}'")


def assert_meta_description_length(desc: str, min_len: int = 120, max_len: int = 160) -> None:
    """Assert that meta description length is within optimal range.
    
    Args:
        desc: Meta description text
        min_len: Minimum optimal length (default: 120)
        max_len: Maximum optimal length (default: 160)
        
    Raises:
        AssertionError: If description length is outside optimal range
    """
    if not desc:
        raise AssertionError("Meta description cannot be empty")
    
    length = len(desc)
    if length < min_len:
        raise AssertionError(f"Meta description length {length} is too short (min {min_len}): '{desc[:50]}...'")
    elif length > max_len:
        raise AssertionError(f"Meta description length {length} is too long (max {max_len}): '{desc[:50]}...'")


def assert_heading_structure(h1_count: int, h2_count: int, h3_count: int) -> None:
    """Assert proper heading hierarchy for SEO.
    
    Args:
        h1_count: Number of H1 headings
        h2_count: Number of H2 headings
        h3_count: Number of H3 headings
        
    Raises:
        AssertionError: If heading structure violates SEO best practices
    """
    if h1_count != 1:
        raise AssertionError(f"Expected exactly 1 H1 heading, found {h1_count}")
    
    if h2_count == 0:
        raise AssertionError("Expected at least 1 H2 heading for content structure")
    
    if h2_count > 10:
        raise AssertionError(f"Too many H2 headings ({h2_count}), consider consolidating content")
    
    if h3_count > h2_count * 3:
        raise AssertionError(f"Too many H3 headings ({h3_count}) relative to H2 headings ({h2_count})")


def assert_url_slug_format(slug: str) -> None:
    """Assert that URL slug follows SEO best practices.
    
    Args:
        slug: URL slug (path segment)
        
    Raises:
        AssertionError: If slug format is invalid
    """
    if not slug:
        raise AssertionError("URL slug cannot be empty")
    
    # Check for special characters
    if re.search(r'[^a-z0-9\-]', slug):
        raise AssertionError(f"URL slug contains invalid characters: '{slug}'")
    
    # Check length
    if len(slug) > 60:
        raise AssertionError(f"URL slug too long ({len(slug)} chars): '{slug}'")
    
    # Check for stop words
    stop_words = {'a', 'an', 'the', 'and', 'or', 'but', 'in', 'on', 'at', 'to', 'for', 'of', 'with'}
    words = slug.split('-')
    if all(word in stop_words for word in words if word):
        raise AssertionError(f"URL slug consists only of stop words: '{slug}'")


def assert_canonical_url_present(canonical_url: Optional[str]) -> None:
    """Assert that canonical URL is provided.
    
    Args:
        canonical_url: Canonical URL string or None
        
    Raises:
        AssertionError: If canonical URL is missing
    """
    if not canonical_url:
        raise AssertionError("Canonical URL is required for SEO")
    
    if not canonical_url.startswith(('http://', 'https://')):
        raise AssertionError(f"Canonical URL must be absolute: '{canonical_url}'")


def assert_image_alt_text(images: List[Tuple[str, Optional[str]]]) -> None:
    """Assert that all images have alt text for accessibility and SEO.
    
    Args:
        images: List of (image_src, alt_text) tuples
        
    Raises:
        AssertionError: If any image is missing alt text
    """
    missing_alt = [src for src, alt in images if not alt or alt.strip() == '']
    
    if missing_alt:
        raise AssertionError(f"Images missing alt text: {missing_alt[:5]}{'...' if len(missing_alt) > 5 else ''}")


def assert_internal_link_count(internal_links: int, min_count: int = 3) -> None:
    """Assert minimum number of internal links for page SEO.
    
    Args:
        internal_links: Number of internal links on page
        min_count: Minimum required internal links (default: 3)
        
    Raises:
        AssertionError: If internal link count is below minimum
    """
    if internal_links < min_count:
        raise AssertionError(f"Only {internal_links} internal links found, expected >= {min_count}")
