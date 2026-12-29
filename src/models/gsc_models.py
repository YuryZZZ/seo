"""Google Search Console API Models.
Pydantic models for GSC API request/response validation.
"""
from pydantic import BaseModel, Field
from typing import List, Optional, Dict, Any
from datetime import date
from enum import Enum


class DimensionType(str, Enum):
    """GSC dimension types."""
    DATE = "date"
    QUERY = "query"
    PAGE = "page"
    COUNTRY = "country"
    DEVICE = "device"
    SEARCH_APPEARANCE = "searchAppearance"


class AggregationType(str, Enum):
    """GSC aggregation types."""
    AUTO = "auto"
    BY_PAGE = "byPage"
    BY_PROPERTY = "byProperty"
    BY_NEWS = "byNews"


class SearchAnalyticsQuery(BaseModel):
    """Search Analytics query request."""
    start_date: date
    end_date: date
    dimensions: List[str] = Field(default_factory=lambda: ["query", "page"])
    type: str = "web"
    dimension_filter_groups: List[Dict[str, Any]] = Field(default_factory=list)
    aggregation_type: AggregationType = AggregationType.AUTO
    row_limit: int = Field(default=1000, ge=1, le=25000)
    start_row: int = Field(default=0, ge=0)

    class Config:
        use_enum_values = True


class SearchAnalyticsRow(BaseModel):
    """Single row from Search Analytics response."""
    keys: List[str]
    clicks: float
    impressions: float
    ctr: float
    position: float


class SearchAnalyticsResponse(BaseModel):
    """Search Analytics API response."""
    rows: List[SearchAnalyticsRow] = Field(default_factory=list)
    response_aggregation_type: str = ""


class PermissionLevel(str, Enum):
    """Site permission levels."""
    SITE_OWNER = "siteOwner"
    SITE_FULL_USER = "siteFullUser"
    SITE_RESTRICTED_USER = "siteRestrictedUser"
    SITE_UNVERIFIED_USER = "siteUnverifiedUser"


class Site(BaseModel):
    """GSC Site resource."""
    site_url: str
    permission_level: str = PermissionLevel.SITE_UNVERIFIED_USER


class SitesListResponse(BaseModel):
    """Response from list sites API."""
    site_entry: List[Site] = Field(default_factory=list)


class SitemapContent(BaseModel):
    """Sitemap content type counts."""
    index: Optional[int] = None
    rss: Optional[int] = None
    atom: Optional[int] = None
    web: Optional[int] = None
    image: Optional[int] = None
    video: Optional[int] = None
    news: Optional[int] = None
    mobile: Optional[int] = None


class SitemapWarning(BaseModel):
    """Sitemap warning issue."""
    count: int = 0
    type: Optional[str] = None


class SitemapError(BaseModel):
    """Sitemap error issue."""
    count: int = 0
    type: Optional[str] = None


class Sitemap(BaseModel):
    """GSC Sitemap resource."""
    path: str
    last_submitted: Optional[str] = None
    is_pending: bool = False
    last_downloaded: Optional[str] = None
    warnings: List[SitemapWarning] = Field(default_factory=list)
    errors: List[SitemapError] = Field(default_factory=list)
    contents: List[SitemapContent] = Field(default_factory=list)
    type: str = "sitemap"
    is_sitemaps_index: bool = False


class SitemapsListResponse(BaseModel):
    """Response from list sitemaps API."""
    sitemap: List[Sitemap] = Field(default_factory=list)


class IndexCoverageIssue(BaseModel):
    """Index coverage issue."""
    issue_type: str
    severity: str
    state: str
    impact: str
    page_count: int = 0
    sample_urls: List[str] = Field(default_factory=list)
    last_crawled: Optional[str] = None


class IndexCoverageSummary(BaseModel):
    """Index coverage summary by state."""
    valid: int = 0
    error: int = 0
    warning: int = 0
    excluded: int = 0


class URLInspectionResult(BaseModel):
    """URL inspection result."""
    inspection_result_link: Optional[str] = None
    index_status: Optional[Dict[str, Any]] = None
    amp_result: Optional[Dict[str, Any]] = None
    mobile_usability_result: Optional[Dict[str, Any]] = None
    rich_results_result: Optional[Dict[str, Any]] = None


class URLInspectionRequest(BaseModel):
    """URL inspection request."""
    site_url: str
    inspection_url: str
    language_code: str = "en-US"
