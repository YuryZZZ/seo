"""Video SEO Optimizer for SEO/GEO Framework.
Provides video title, description, and tag optimization for better search visibility.
"""
import re
from typing import List, Dict, Any
import logging

logger = logging.getLogger(__name__)


class VideoSEOOptimizer:
    """Optimizes video metadata for search engine visibility."""
    
    # Common stop words to filter from tags
    STOP_WORDS = frozenset([
        'a', 'an', 'the', 'and', 'or', 'but', 'in', 'on', 'at', 'to', 'for',
        'of', 'with', 'by', 'from', 'is', 'are', 'was', 'were', 'be', 'been',
        'being', 'have', 'has', 'had', 'do', 'does', 'did', 'will', 'would',
        'could', 'should', 'may', 'might', 'must', 'shall', 'can', 'this',
        'that', 'these', 'those', 'it', 'its', 'as', 'if', 'then', 'than'
    ])
    
    # High-value keywords for video SEO
    ACTION_WORDS = frozenset([
        'how', 'tutorial', 'guide', 'tips', 'best', 'top', 'review',
        'learn', 'master', 'complete', 'ultimate', 'easy', 'quick',
        'step', 'steps', 'beginners', 'advanced', '2024', '2025'
    ])
    
    def __init__(self, config: Dict[str, Any] = None):
        """Initialize the Video SEO Optimizer.
        
        Args:
            config: Optional configuration dictionary
        """
        self.config = config or {}
        self.title_template = self.config.get('title_template', '{title} | {brand}')
        self.brand_name = self.config.get('brand_name', '')
    
    def optimize_title(self, title: str, max_length: int = 60) -> str:
        """Optimize a video title for search visibility.
        
        Args:
            title: The original video title
            max_length: Maximum character length (default 60 for YouTube)
            
        Returns:
            Optimized title string
        """
        if not title:
            return ''
        
        # Clean the title
        optimized = title.strip()
        
        # Remove excessive punctuation
        optimized = re.sub(r'[!]{2,}', '!', optimized)
        optimized = re.sub(r'[?]{2,}', '?', optimized)
        optimized = re.sub(r'\s+', ' ', optimized)
        
        # Capitalize first letter of each word (title case)
        optimized = optimized.title()
        
        # Ensure important lowercase words stay lowercase
        lowercase_words = ['a', 'an', 'the', 'and', 'or', 'but', 'in', 'on', 'at', 'to', 'for', 'of', 'with', 'by']
        words = optimized.split()
        optimized = ' '.join(
            word.lower() if word.lower() in lowercase_words and i != 0 else word
            for i, word in enumerate(words)
        )
        
        # Truncate to max length, trying to break at word boundary
        if len(optimized) > max_length:
            # Try to find a good break point
            truncated = optimized[:max_length]
            last_space = truncated.rfind(' ')
            if last_space > max_length * 0.7:  # If we can keep 70% of content
                optimized = truncated[:last_space].strip()
            else:
                optimized = truncated.strip()
        
        # Remove trailing punctuation
        optimized = optimized.rstrip(' -,:;')
        
        logger.debug(f"Optimized title: '{title}' -> '{optimized}'")
        return optimized
    
    def optimize_description(self, description: str, max_length: int = 5000) -> str:
        """Optimize a video description for search visibility.
        
        Args:
            description: The original video description
            max_length: Maximum character length (default 5000 for YouTube)
            
        Returns:
            Optimized description string
        """
        if not description:
            return ''
        
        # Clean the description
        optimized = description.strip()
        
        # Normalize whitespace
        optimized = re.sub(r'\n{3,}', '\n\n', optimized)
        optimized = re.sub(r' {2,}', ' ', optimized)
        
        # Ensure first sentence is compelling (first 150 chars are crucial)
        first_150 = optimized[:150]
        if not any(word in first_150.lower() for word in self.ACTION_WORDS):
            # Add a compelling intro if missing
            if not first_150.endswith(('.', '!', '?')):
                optimized = f"Discover {optimized[:1].lower()}{optimized[1:]}"
        
        # Add timestamps section if not present and description is long enough
        if len(optimized) > 200 and 'timestamps' not in optimized.lower():
            if not re.search(r'\d+:\d+', optimized):  # No time references found
                optimized += '\n\n📌 Timestamps:\n0:00 Introduction'
        
        # Truncate if necessary
        if len(optimized) > max_length:
            optimized = optimized[:max_length].rsplit(' ', 1)[0].strip()
        
        logger.debug(f"Optimized description: {len(description)} -> {len(optimized)} chars")
        return optimized
    
    def suggest_tags(self, title: str, description: str, max_tags: int = 10) -> List[str]:
        """Suggest video tags based on title and description.
        
        Args:
            title: Video title
            description: Video description
            max_tags: Maximum number of tags to return
            
        Returns:
            List of suggested tag strings
        """
        if not title and not description:
            return []
        
        # Combine title and description for analysis
        text = f"{title} {description}".lower()
        
        # Extract words
        words = re.findall(r'\b[a-z]{3,}\b', text)
        
        # Count word frequency
        word_freq: Dict[str, int] = {}
        for word in words:
            if word not in self.STOP_WORDS:
                word_freq[word] = word_freq.get(word, 0) + 1
        
        # Extract phrases (2-3 word combinations)
        phrases = re.findall(r'\b([a-z]+(?:\s+[a-z]+){1,2})\b', text)
        phrase_freq: Dict[str, int] = {}
        for phrase in phrases:
            phrase_words = phrase.split()
            if not all(w in self.STOP_WORDS for w in phrase_words):
                phrase_freq[phrase] = phrase_freq.get(phrase, 0) + 1
        
        # Score and rank tags
        scored_tags: List[tuple] = []
        
        # Add high-frequency words
        for word, freq in word_freq.items():
            score = freq
            if word in self.ACTION_WORDS:
                score *= 2  # Boost action words
            scored_tags.append((word, score))
        
        # Add phrases with bonus for multi-word
        for phrase, freq in phrase_freq.items():
            word_count = len(phrase.split())
            score = freq * word_count
            scored_tags.append((phrase, score))
        
        # Sort by score and remove duplicates
        scored_tags.sort(key=lambda x: x[1], reverse=True)
        
        # Get unique tags
        seen = set()
        tags = []
        for tag, _ in scored_tags:
            if tag not in seen and len(tag) >= 3:
                seen.add(tag)
                tags.append(tag)
                if len(tags) >= max_tags:
                    break
        
        logger.debug(f"Suggested {len(tags)} tags from text analysis")
        return tags
    
    def calculate_engagement_score(
        self, 
        views: int, 
        likes: int, 
        comments: int,
        shares: int = 0,
        subscribers_gained: int = 0
    ) -> float:
        """Calculate an engagement score for a video.
        
        Args:
            views: Number of views
            likes: Number of likes
            comments: Number of comments
            shares: Number of shares (optional)
            subscribers_gained: Subscribers gained from video (optional)
            
        Returns:
            Engagement score from 0.0 to 100.0
        """
        if views <= 0:
            return 0.0
        
        # Calculate individual engagement rates
        like_rate = (likes / views) * 100
        comment_rate = (comments / views) * 100
        share_rate = (shares / views) * 100 if shares > 0 else 0
        subscriber_rate = (subscribers_gained / views) * 100 if subscribers_gained > 0 else 0
        
        # Weighted engagement score
        # Likes: 30%, Comments: 40%, Shares: 20%, Subscribers: 10%
        raw_score = (
            like_rate * 0.30 +
            comment_rate * 0.40 +
            share_rate * 0.20 +
            subscriber_rate * 0.10
        )
        
        # Normalize to 0-100 scale using logarithmic scaling
        # Typical good engagement is 4-5%, excellent is 8-10%+
        import math
        if raw_score > 0:
            # Log scale: 1% = ~23, 5% = ~53, 10% = ~73, 20% = ~89
            normalized = min(100, (math.log10(raw_score + 0.1) + 1) * 40)
        else:
            normalized = 0.0
        
        logger.debug(
            f"Engagement score: {normalized:.1f} "
            f"(likes={like_rate:.2f}%, comments={comment_rate:.2f}%, "
            f"shares={share_rate:.2f}%, subs={subscriber_rate:.2f}%)"
        )
        
        return round(normalized, 1)
    
    def get_optimization_recommendations(
        self,
        title: str,
        description: str,
        tags: List[str]
    ) -> List[str]:
        """Get optimization recommendations for video metadata.
        
        Args:
            title: Current video title
            description: Current video description
            tags: Current video tags
            
        Returns:
            List of recommendation strings
        """
        recommendations = []
        
        # Title recommendations
        if len(title) < 30:
            recommendations.append(
                "Title is too short. Aim for 50-60 characters for optimal visibility."
            )
        elif len(title) > 60:
            recommendations.append(
                "Title exceeds 60 characters and may be truncated in search results."
            )
        
        if not any(word in title.lower() for word in self.ACTION_WORDS):
            recommendations.append(
                "Consider adding action words like 'How', 'Tutorial', 'Guide' to improve CTR."
            )
        
        # Description recommendations
        if len(description) < 100:
            recommendations.append(
                "Description is too short. Aim for at least 250 characters."
            )
        elif len(description) < 250:
            recommendations.append(
                "Description could be longer. Add more details for better SEO."
            )
        
        if 'http' not in description.lower():
            recommendations.append(
                "Add relevant links in description to drive traffic."
            )
        
        # Tag recommendations
        if len(tags) < 5:
            recommendations.append(
                f"Only {len(tags)} tags. Use 8-15 relevant tags for better discoverability."
            )
        
        return recommendations
