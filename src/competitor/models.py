"""Competitor Intelligence Data Models.

Defines dataclasses for competitor profiles, keyword rankings,
ranking change events, and content gap opportunities.
"""

from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Optional, List, Dict, Any
from enum import Enum
import json


def _utc_now() -> datetime:
    """Return a timezone-aware UTC datetime for dataclass defaults."""
    return datetime.now(timezone.utc)


class SERPFeatureType(Enum):
    """Types of SERP features that competitors may appear in."""
    FEATURED_SNIPPET = "featured_snippet"
    KNOWLEDGE_PANEL = "knowledge_panel"
    LOCAL_PACK = "local_pack"
    IMAGE_PACK = "image_pack"
    VIDEO_CAROUSEL = "video_carousel"
    PEOPLE_ALSO_ASK = "people_also_ask"
    SITE_LINKS = "site_links"
    REVIEWS = "reviews"
    SHOPPING_RESULTS = "shopping_results"
    NEWS_RESULTS = "news_results"


@dataclass
class CompetitorProfile:
    """Profile of a tracked competitor domain.
    
    Attributes:
        domain: The competitor's domain name (e.g., "example.com")
        name: Human-readable company name
        first_seen: When this competitor was first detected
        last_updated: When the profile was last updated
        industry_tags: Industry/category tags for grouping
        estimated_traffic: Monthly organic traffic estimate
        domain_authority: Moz-style domain authority score (0-100)
        page_authority_avg: Average page authority across tracked pages
        backlinks_count: Estimated number of backlinks
        referring_domains: Number of referring domains
        organic_keywords: Number of organic keywords ranked
        paid_keywords: Number of paid keywords (PPC)
        social_signals: Social media engagement metrics
        content_strategy: Detected content strategy patterns
        target_audience: Inferred target audience segments
        tech_stack: Detected technologies (CMS, frameworks, etc.)
        notes: Manual notes about this competitor
        is_active: Whether this competitor is currently being tracked
        priority: Tracking priority level (1-10)
    """
    domain: str
    name: Optional[str] = None
    first_seen: datetime = field(default_factory=_utc_now)
    last_updated: datetime = field(default_factory=_utc_now)
    industry_tags: List[str] = field(default_factory=list)
    estimated_traffic: Optional[int] = None
    domain_authority: Optional[float] = None
    page_authority_avg: Optional[float] = None
    backlinks_count: Optional[int] = None
    referring_domains: Optional[int] = None
    organic_keywords: Optional[int] = None
    paid_keywords: Optional[int] = None
    social_signals: Dict[str, int] = field(default_factory=dict)
    content_strategy: List[str] = field(default_factory=list)
    target_audience: List[str] = field(default_factory=list)
    tech_stack: List[str] = field(default_factory=list)
    notes: str = ""
    is_active: bool = True
    priority: int = 5
    
    def to_dict(self) -> Dict[str, Any]:
        """Convert profile to dictionary for serialization."""
        return {
            "domain": self.domain,
            "name": self.name,
            "first_seen": self.first_seen.isoformat() if self.first_seen else None,
            "last_updated": self.last_updated.isoformat() if self.last_updated else None,
            "industry_tags": self.industry_tags,
            "estimated_traffic": self.estimated_traffic,
            "domain_authority": self.domain_authority,
            "page_authority_avg": self.page_authority_avg,
            "backlinks_count": self.backlinks_count,
            "referring_domains": self.referring_domains,
            "organic_keywords": self.organic_keywords,
            "paid_keywords": self.paid_keywords,
            "social_signals": self.social_signals,
            "content_strategy": self.content_strategy,
            "target_audience": self.target_audience,
            "tech_stack": self.tech_stack,
            "notes": self.notes,
            "is_active": self.is_active,
            "priority": self.priority,
        }
    
    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "CompetitorProfile":
        """Create profile from dictionary."""
        if isinstance(data.get("first_seen"), str):
            data["first_seen"] = datetime.fromisoformat(data["first_seen"])
        if isinstance(data.get("last_updated"), str):
            data["last_updated"] = datetime.fromisoformat(data["last_updated"])
        return cls(**data)


@dataclass
class KeywordPosition:
    """Snapshot of a domain's position for a specific keyword.
    
    Attributes:
        domain: The domain this position belongs to
        keyword: The target keyword/phrase
        position: SERP position (1-100+, 0 = not ranking)
        url: The ranking URL for this keyword
        search_volume: Monthly search volume for this keyword
        cpc: Cost per click (USD) for PPC
        difficulty: Keyword difficulty score (0-100)
        serp_features: SERP features present in results
        timestamp: When this position was recorded
        previous_position: Position in the previous snapshot
        click_through_rate: Estimated CTR for this position
        impressions: Estimated monthly impressions
        traffic_share: Percentage of search traffic captured
    """
    domain: str
    keyword: str
    position: int
    url: Optional[str] = None
    search_volume: Optional[int] = None
    cpc: Optional[float] = None
    difficulty: Optional[float] = None
    serp_features: List[SERPFeatureType] = field(default_factory=list)
    timestamp: datetime = field(default_factory=_utc_now)
    previous_position: Optional[int] = None
    click_through_rate: Optional[float] = None
    impressions: Optional[int] = None
    traffic_share: Optional[float] = None
    
    def to_dict(self) -> Dict[str, Any]:
        """Convert to dictionary for serialization."""
        return {
            "domain": self.domain,
            "keyword": self.keyword,
            "position": self.position,
            "url": self.url,
            "search_volume": self.search_volume,
            "cpc": self.cpc,
            "difficulty": self.difficulty,
            "serp_features": [f.value for f in self.serp_features],
            "timestamp": self.timestamp.isoformat() if self.timestamp else None,
            "previous_position": self.previous_position,
            "click_through_rate": self.click_through_rate,
            "impressions": self.impressions,
            "traffic_share": self.traffic_share,
        }
    
    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "KeywordPosition":
        """Create from dictionary."""
        if isinstance(data.get("timestamp"), str):
            data["timestamp"] = datetime.fromisoformat(data["timestamp"])
        if data.get("serp_features"):
            data["serp_features"] = [
                SERPFeatureType(f) if isinstance(f, str) else f
                for f in data["serp_features"]
            ]
        return cls(**data)


@dataclass
class RankingChangeEvent:
    """Represents a significant change in keyword ranking.
    
    Attributes:
        domain: The domain experiencing the change
        keyword: The affected keyword
        old_position: Previous SERP position
        new_position: Current SERP position
        change_date: When the change was detected
        change_type: Type of change (improved, declined, new, lost)
        url: The affected URL
        change_magnitude: Absolute position change
        is_significant: Whether this is a significant change
        possible_cause: Inferred cause of the change
    """
    domain: str
    keyword: str
    old_position: int
    new_position: int
    change_date: datetime = field(default_factory=_utc_now)
    url: Optional[str] = None
    change_type: str = "changed"
    change_magnitude: int = 0
    is_significant: bool = False
    possible_cause: str = ""
    
    def __post_init__(self):
        """Calculate derived fields after initialization."""
        self.change_magnitude = abs(self.new_position - self.old_position)
        
        if self.old_position == 0 and self.new_position > 0:
            self.change_type = "new"
        elif self.old_position > 0 and self.new_position == 0:
            self.change_type = "lost"
        elif self.new_position < self.old_position:
            self.change_type = "improved"
        elif self.new_position > self.old_position:
            self.change_type = "declined"
        
        # Significant if position changed by 5+ or entered/exited top 10/20
        self.is_significant = (
            self.change_magnitude >= 5 or
            (self.old_position > 10 and self.new_position <= 10) or
            (self.old_position <= 10 and self.new_position > 10) or
            self.change_type in ("new", "lost")
        )
    
    def to_dict(self) -> Dict[str, Any]:
        """Convert to dictionary for serialization."""
        return {
            "domain": self.domain,
            "keyword": self.keyword,
            "old_position": self.old_position,
            "new_position": self.new_position,
            "change_date": self.change_date.isoformat() if self.change_date else None,
            "url": self.url,
            "change_type": self.change_type,
            "change_magnitude": self.change_magnitude,
            "is_significant": self.is_significant,
            "possible_cause": self.possible_cause,
        }


@dataclass
class ContentGapOpportunity:
    """Represents a content gap where competitors outrank us.
    
    Attributes:
        competitor_domain: The competitor ranking for this keyword
        keyword: The target keyword
        competitor_position: Competitor's SERP position
        competitor_url: Competitor's ranking URL
        our_position: Our position (0 or None if not ranking)
        our_url: Our URL if we have one ranking
        search_volume: Monthly search volume
        keyword_difficulty: Keyword difficulty score (0-100)
        cpc: Cost per click for PPC consideration
        serp_features: SERP features in results
        opportunity_score: Calculated opportunity score (0-100)
        content_type: Recommended content type
        estimated_effort: Estimated effort to rank (low/medium/high)
        priority: Priority level for content creation
        competitor_content_analysis: Analysis of competitor's content
        created_at: When this opportunity was identified
    """
    competitor_domain: str
    keyword: str
    competitor_position: int
    competitor_url: Optional[str] = None
    our_position: Optional[int] = None
    our_url: Optional[str] = None
    search_volume: int = 0
    keyword_difficulty: Optional[float] = None
    cpc: Optional[float] = None
    serp_features: List[SERPFeatureType] = field(default_factory=list)
    opportunity_score: float = 0.0
    content_type: str = "article"
    estimated_effort: str = "medium"
    priority: int = 5
    competitor_content_analysis: Dict[str, Any] = field(default_factory=dict)
    created_at: datetime = field(default_factory=_utc_now)
    
    def __post_init__(self):
        """Calculate opportunity score if not provided."""
        if self.opportunity_score == 0.0:
            self.opportunity_score = self._calculate_opportunity_score()
    
    def _calculate_opportunity_score(self) -> float:
        """Calculate opportunity score based on multiple factors.
        
        Score formula considers:
        - Search volume (higher = better)
        - Keyword difficulty (lower = better)
        - Position gap (larger = better opportunity)
        - CPC value (higher = better)
        """
        score = 0.0
        
        # Search volume factor (0-30 points)
        if self.search_volume > 0:
            volume_score = min(30, (self.search_volume / 1000) * 10)
            score += volume_score
        
        # Difficulty factor (0-25 points, inverse)
        if self.keyword_difficulty is not None:
            difficulty_score = 25 * (1 - self.keyword_difficulty / 100)
            score += difficulty_score
        
        # Position gap factor (0-25 points)
        our_pos = self.our_position or 100
        position_gap = our_pos - self.competitor_position
        position_score = min(25, position_gap * 0.5)
        score += max(0, position_score)
        
        # CPC factor (0-20 points)
        if self.cpc and self.cpc > 0:
            cpc_score = min(20, self.cpc * 10)
            score += cpc_score
        
        return round(min(100, score), 2)
    
    def to_dict(self) -> Dict[str, Any]:
        """Convert to dictionary for serialization."""
        return {
            "competitor_domain": self.competitor_domain,
            "keyword": self.keyword,
            "competitor_position": self.competitor_position,
            "competitor_url": self.competitor_url,
            "our_position": self.our_position,
            "our_url": self.our_url,
            "search_volume": self.search_volume,
            "keyword_difficulty": self.keyword_difficulty,
            "cpc": self.cpc,
            "serp_features": [f.value for f in self.serp_features],
            "opportunity_score": self.opportunity_score,
            "content_type": self.content_type,
            "estimated_effort": self.estimated_effort,
            "priority": self.priority,
            "competitor_content_analysis": self.competitor_content_analysis,
            "created_at": self.created_at.isoformat() if self.created_at else None,
        }


@dataclass
class BacklinkProfile:
    """Backlink profile snapshot for a competitor.
    
    Attributes:
        domain: The competitor domain
        total_backlinks: Total number of backlinks
        referring_domains: Number of unique referring domains
        dofollow_links: Number of dofollow backlinks
        nofollow_links: Number of nofollow backlinks
        anchor_text_distribution: Top anchor texts and their counts
        tld_distribution: Distribution by top-level domain
        new_backlinks_30d: New backlinks in last 30 days
        lost_backlinks_30d: Lost backlinks in last 30 days
        timestamp: When this snapshot was taken
    """
    domain: str
    total_backlinks: int = 0
    referring_domains: int = 0
    dofollow_links: int = 0
    nofollow_links: int = 0
    anchor_text_distribution: Dict[str, int] = field(default_factory=dict)
    tld_distribution: Dict[str, int] = field(default_factory=dict)
    new_backlinks_30d: int = 0
    lost_backlinks_30d: int = 0
    timestamp: datetime = field(default_factory=_utc_now)
    
    def to_dict(self) -> Dict[str, Any]:
        """Convert to dictionary for serialization."""
        return {
            "domain": self.domain,
            "total_backlinks": self.total_backlinks,
            "referring_domains": self.referring_domains,
            "dofollow_links": self.dofollow_links,
            "nofollow_links": self.nofollow_links,
            "anchor_text_distribution": self.anchor_text_distribution,
            "tld_distribution": self.tld_distribution,
            "new_backlinks_30d": self.new_backlinks_30d,
            "lost_backlinks_30d": self.lost_backlinks_30d,
            "timestamp": self.timestamp.isoformat() if self.timestamp else None,
        }
