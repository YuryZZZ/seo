"""
Core Column 02: post_title
SEO-optimized title for content.

This module provides:
- PostTitle value object
- SEO analysis and optimization
- Title variation generation
- Validation and sanitization
"""

import re
import unicodedata
from html import unescape
from dataclasses import dataclass
from typing import Optional, List, Tuple, Dict
from datetime import datetime


@dataclass
class PostTitle:
    """
    Value object for post_title with SEO optimization.
    
    Usage:
        title = PostTitle("Ultimate SEO Guide 2025", target_keyword="SEO")
        analysis = title.analyze()
        print(f"SEO Score: {analysis['score']}/100")
    """
    value: str
    target_keyword: Optional[str] = None
    seo_optimized: bool = False
    
    def __post_init__(self):
        """Validate and sanitize on creation."""
        # Sanitize
        self.value = TitleEncoder.sanitize(self.value)
        
        # Validate
        is_valid, errors = PostTitleValidator.validate(self.value)
        if not is_valid:
            raise ValueError(f"Invalid post_title: {'; '.join(errors)}")
    
    def analyze(self) -> Dict:
        """Analyze title for SEO effectiveness."""
        if self.target_keyword:
            return TitleOptimizer.analyze(self.value, self.target_keyword)
        return {'error': 'No target keyword set for analysis'}
    
    def optimize(self) -> "PostTitle":
        """Return optimized version of this title."""
        if not self.target_keyword:
            raise ValueError("Cannot optimize without target_keyword")
        
        optimized = TitleOptimizer.optimize(self.value, self.target_keyword)
        return PostTitle(
            value=optimized,
            target_keyword=self.target_keyword,
            seo_optimized=True
        )
    
    def to_seo_title(self, site_name: Optional[str] = None) -> str:
        """Convert to SEO title tag format."""
        return TitleEncoder.to_seo_title(self.value, site_name)
    
    def to_slug(self) -> str:
        """Convert title to URL-friendly slug."""
        # Normalize and lowercase
        slug = unicodedata.normalize('NFKD', self.value.lower())
        
        # Remove special chars, keep alphanumeric and spaces
        slug = re.sub(r'[^\w\s-]', '', slug)
        
        # Replace spaces with hyphens
        slug = re.sub(r'\s+', '-', slug)
        
        # Remove multiple hyphens
        slug = re.sub(r'-+', '-', slug)
        
        # Trim
        slug = slug.strip('-')
        
        return slug[:100]  # Limit slug length
    
    def __str__(self) -> str:
        return self.value
    
    def __len__(self) -> int:
        return len(self.value)


class TitleEncoder:
    """Handle character encoding for post_title."""
    
    @staticmethod
    def sanitize(title: str) -> str:
        """
        Sanitize title for safe storage and display.
        """
        # Strip whitespace
        title = title.strip()
        
        # Remove control characters
        title = ''.join(char for char in title if ord(char) >= 32 or char == '\n')
        
        # Normalize Unicode (NFKC)
        title = unicodedata.normalize('NFKC', title)
        
        # Remove HTML tags
        title = re.sub(r'<[^>]+>', '', title)
        
        # Unescape HTML entities
        title = unescape(title)
        
        return title
    
    @staticmethod
    def to_seo_title(title: str, site_name: Optional[str] = None) -> str:
        """
        Convert post_title to SEO-optimized title tag.
        """
        if site_name and len(title) + len(site_name) + 3 <= 60:
            return f"{title} | {site_name}"
        elif len(title) > 60:
            return title[:57] + "..."
        return title


class TitleOptimizer:
    """
    SEO optimization engine for post titles.
    """
    
    # Power words that increase CTR
    POWER_WORDS = {
        'urgency': ['Now', 'Today', 'Immediately', 'Limited', 'Last Chance'],
        'curiosity': ['Secret', 'Hidden', 'Little-Known', 'Surprising', 'Unexpected'],
        'value': ['Free', 'Best', 'Top', 'Ultimate', 'Complete', 'Definitive'],
        'ease': ['Easy', 'Simple', 'Quick', 'Fast', 'Step-by-Step'],
        'proof': ['Proven', 'Research-Backed', 'Science-Backed', 'Data-Driven']
    }
    
    # Words to avoid (stop words that dilute impact)
    STOP_WORDS = {'a', 'an', 'the', 'and', 'or', 'but', 'in', 'on', 'at', 'to', 'for'}
    
    @classmethod
    def analyze(cls, title: str, target_keyword: str) -> Dict:
        """
        Analyze title for SEO effectiveness.
        """
        issues = []
        suggestions = []
        
        # Length analysis
        char_count = len(title)
        if char_count < 30:
            issues.append("Title too short (min 30 chars)")
            suggestions.append("Add descriptive words or secondary keywords")
        elif char_count > 60:
            issues.append(f"Title too long ({char_count} chars, will be truncated)")
            suggestions.append("Shorten to 50-60 characters")
        
        # Keyword position
        keyword_lower = target_keyword.lower()
        title_lower = title.lower()
        
        if keyword_lower not in title_lower:
            issues.append("Target keyword missing from title")
            suggestions.append(f"Include '{target_keyword}' in title")
        elif title_lower.find(keyword_lower) > 20:
            issues.append("Keyword appears late in title")
            suggestions.append("Move keyword closer to beginning")
        
        # Power words
        found_power_words = []
        for category, words in cls.POWER_WORDS.items():
            for word in words:
                if word.lower() in title_lower:
                    found_power_words.append((category, word))
        
        if not found_power_words:
            suggestions.append("Add power words to increase CTR (e.g., 'Ultimate', 'Proven')")
        
        # Stop words count
        words = title_lower.split()
        stop_word_count = sum(1 for word in words if word in cls.STOP_WORDS)
        if stop_word_count > len(words) * 0.3:
            issues.append("Too many stop words (dilutes impact)")
            suggestions.append("Remove filler words like 'the', 'and', 'in'")
        
        # Number presence
        has_number = bool(re.search(r'\d', title))
        if not has_number:
            suggestions.append("Consider adding a number (e.g., '7 Tips', '2025 Guide')")
        
        # Calculate score
        score = 100
        score -= len(issues) * 15
        score -= len(suggestions) * 5
        score = max(0, min(100, score))
        
        # Generate previews
        previews = {
            'serp': title[:60] if len(title) <= 60 else title[:57] + "...",
            'social_twitter': title[:70] if len(title) <= 70 else title[:67] + "...",
            'social_facebook': title[:80] if len(title) <= 80 else title[:77] + "...",
            'email_subject': title
        }
        
        return {
            'score': score,
            'char_count': char_count,
            'word_count': len(words),
            'keyword_position': title_lower.find(keyword_lower) if keyword_lower in title_lower else -1,
            'power_words': found_power_words,
            'has_number': has_number,
            'issues': issues,
            'suggestions': suggestions,
            'previews': previews
        }
    
    @classmethod
    def optimize(cls, title: str, target_keyword: str) -> str:
        """
        Auto-optimize a title for SEO.
        """
        # Capitalize properly (Title Case)
        title = title.title()
        
        # Ensure keyword is present
        keyword_title = target_keyword.title()
        if keyword_title not in title:
            title = f"{keyword_title}: {title}"
        
        # Trim to optimal length
        if len(title) > 60:
            truncated = title[:60]
            last_space = truncated.rfind(' ')
            if last_space > 40:
                title = truncated[:last_space]
        
        return title


class PostTitleValidator:
    """Comprehensive validator for post_title values."""
    
    ALL_CAPS_PATTERN = re.compile(r'^[A-Z\s\d\W]+$')
    SPAM_PATTERN = re.compile(r'(.+)\1{2,}')
    CLICKBAIT_PATTERNS = [
        r'you won\'t believe',
        r'shocking',
        r'\bomg\b',
        r'click here',
        r'this is crazy'
    ]
    
    @classmethod
    def validate(cls, title: str) -> Tuple[bool, List[str]]:
        """Validate post_title against all rules."""
        errors = []
        warnings = []
        
        if not title:
            errors.append("post_title cannot be empty")
            return False, errors
        
        if not isinstance(title, str):
            errors.append(f"post_title must be string, got {type(title).__name__}")
            return False, errors
        
        # Length checks
        char_count = len(title)
        if char_count < 10:
            errors.append(f"Title too short ({char_count} chars, min 10)")
        
        if char_count > 70:
            errors.append(f"Title too long ({char_count} chars, max 70)")
        
        # Content quality
        if cls.ALL_CAPS_PATTERN.match(title):
            warnings.append("Title in ALL CAPS (consider Title Case)")
        
        if cls.SPAM_PATTERN.search(title):
            warnings.append("Title contains repeated words (spam indicator)")
        
        for pattern in cls.CLICKBAIT_PATTERNS:
            if re.search(pattern, title, re.IGNORECASE):
                warnings.append(f"Title may appear clickbaity")
        
        if title.count('!') > 1:
            warnings.append("Multiple exclamation marks (!!) reduce credibility")
        
        return len(errors) == 0, errors + warnings


def generate_title_variations(base_title: str, keywords: List[str]) -> List[str]:
    """
    Generate title variations for A/B testing.
    """
    variations = [base_title]
    
    # Variation 1: Add year
    year = datetime.now().year
    variations.append(f"{base_title} ({year})")
    
    # Variation 2: Add "Ultimate Guide"
    variations.append(f"The Ultimate Guide to {base_title}")
    
    # Variation 3: Number + keyword
    if keywords:
        variations.append(f"7 {keywords[0].title()} Tips for {base_title}")
    
    # Variation 4: How-to format
    variations.append(f"How to {base_title}: Complete Guide")
    
    return variations[:4]


# Exports
__all__ = [
    'PostTitle',
    'TitleEncoder',
    'TitleOptimizer',
    'PostTitleValidator',
    'generate_title_variations',
]
