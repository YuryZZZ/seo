"""
Pydantic models for SEO/GEO Framework API requests and responses.
"""
from typing import Dict, List, Optional, Any
from datetime import datetime, timezone
from pydantic import BaseModel, Field, field_validator


# ============ ORCHESTRATE ============

class OrchestrateRequest(BaseModel):
    """Request model for full orchestration workflow"""
    raw_input: Dict[str, Any] = Field(..., description="Raw input data for orchestration")
    run_validation: bool = Field(True, description="Whether to run validation gates")
    phases: Optional[List[int]] = Field(None, description="Specific phases to run (0-9)")
    
    @field_validator('phases')
    @classmethod
    def validate_phases(cls, v):
        if v is not None:
            if not all(0 <= p <= 9 for p in v):
                raise ValueError("Phases must be between 0 and 9")
        return v


class OrchestrateResponse(BaseModel):
    """Response model for orchestration"""
    task_id: str = Field(..., description="Unique task identifier")
    status: str = Field(..., description="Task status: pending, running, completed, failed")
    message: str = Field(..., description="Status message")
    final_payload: Optional[Dict[str, Any]] = Field(None, description="Final RowPayloadTemplate JSON")


# ============ RESEARCH ============

class ResearchRequest(BaseModel):
    """Request model for research operations"""
    query: str = Field(..., min_length=3, max_length=500, description="Search query")
    research_type: str = Field("geo", description="Type: geo, policy, competitor, serp")
    depth: int = Field(1, ge=1, le=3, description="Research depth (1-3)")
    include_paa: bool = Field(True, description="Include People Also Ask extraction")
    include_entities: bool = Field(True, description="Include entity extraction")


class ResearchResponse(BaseModel):
    """Response model for research operations"""
    task_id: str
    status: str
    serp_snapshot: Optional[Dict[str, Any]] = None
    paa_extraction: Optional[List[str]] = None
    entities: Optional[List[Dict[str, Any]]] = None
    competitor_gaps: Optional[List[str]] = None


# ============ COPYWRITE ============

class CopywriteRequest(BaseModel):
    """Request model for content generation"""
    topic: str = Field(..., min_length=3, description="Content topic")
    content_type: str = Field("article", description="Type: article, bluf, snippet_bait, meta")
    target_length: int = Field(500, ge=100, le=5000, description="Target word count")
    focus_keyword: Optional[str] = Field(None, description="Primary focus keyword")
    tone: str = Field("professional", description="Content tone")
    include_bluf: bool = Field(True, description="Include BLUF paragraph")
    avoid_ai_tells: bool = Field(True, description="Remove AI tell words")


class CopywriteResponse(BaseModel):
    """Response model for content generation"""
    task_id: str
    status: str
    content: Optional[str] = None
    bluf_paragraph: Optional[str] = None
    meta_description: Optional[str] = None
    word_count: Optional[int] = None
    ai_tell_score: Optional[float] = None


# ============ SCHEMA ============

class SchemaRequest(BaseModel):
    """Request model for JSON-LD schema generation"""
    content: str = Field(..., min_length=50, description="Page content to analyze")
    schema_types: List[str] = Field(
        default=["Article"],
        description="Schema types to generate: Article, FAQPage, HowTo, Person, Organization, VideoObject"
    )
    validate_dom: bool = Field(True, description="Validate against DOM content")
    include_breadcrumbs: bool = Field(True, description="Include BreadcrumbList schema")


class SchemaResponse(BaseModel):
    """Response model for schema generation"""
    task_id: str
    status: str
    schemas: Optional[Dict[str, Any]] = None
    validation_errors: Optional[List[str]] = None


# ============ VALIDATE ============

class ValidateRequest(BaseModel):
    """Request model for validation gates"""
    content: Dict[str, Any] = Field(..., description="Content to validate")
    gates: Optional[List[str]] = Field(
        None,
        description="Specific gates to run: helpful_content, schema_fidelity, pinterest, youtube, ai_signature, image_size, author_eeat, h2_questions, bluf, alt_text, canonical, rich_results"
    )
    strict_mode: bool = Field(False, description="Fail on any gate failure")


class ValidateResponse(BaseModel):
    """Response model for validation"""
    task_id: str
    status: str
    passed: bool
    gate_results: Dict[str, bool]
    errors: List[str] = []
    warnings: List[str] = []


# ============ SYNDICATE ============

class SyndicateRequest(BaseModel):
    """Request model for content syndication"""
    content_id: str = Field(..., description="Content identifier")
    channels: List[str] = Field(
        default=["pinterest", "youtube"],
        description="Syndication channels: pinterest, youtube, twitter, facebook, linkedin"
    )
    pinterest_board: Optional[str] = Field(None, description="Pinterest board ID")
    youtube_playlist: Optional[str] = Field(None, description="YouTube playlist ID")


class SyndicateResponse(BaseModel):
    """Response model for syndication"""
    task_id: str
    status: str
    channel_results: Dict[str, Dict[str, Any]]
    published_urls: Dict[str, str] = {}


# ============ TASK STATUS ============

class TaskStatusResponse(BaseModel):
    """Response model for task status"""
    task_id: str
    status: str  # pending, running, completed, failed
    progress_pct: int = 0
    created_at: datetime
    updated_at: datetime
    result: Optional[Dict[str, Any]] = None
    error: Optional[str] = None


# ============ ERROR ============

class ErrorResponse(BaseModel):
    """Standard error response"""
    error: str
    detail: Optional[str] = None
    task_id: Optional[str] = None
    timestamp: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
