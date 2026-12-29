from __future__ import annotations

from enum import Enum
from pydantic import BaseModel, Field, ConfigDict, field_validator
from typing import Optional, List, Dict, Any, Literal, Union
from datetime import datetime, timezone
from uuid import UUID

class HealthResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")
    status: str
    version: str
    timestamp: datetime

class WebhookConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")
    url: str = Field(description="Target webhook HTTP/HTTPS endpoint URL")
    secret: Optional[str] = Field(default=None, description="Optional shared secret for HMAC SHA-256 signatures")
    events: List[str] = Field(default_factory=lambda: ["*"], description="List of events to subscribe to, or ['*'] for all")
    max_retries: int = Field(ge=0, le=5, default=3, description="Maximum retry attempts on dispatch failure")
    timeout_seconds: float = Field(gt=0.0, le=60.0, default=10.0, description="HTTP request timeout in seconds")

WebhookDeliveryStatus = Literal["pending", "delivered", "failed", "exhausted"]

class WebhookDeliveryRecord(BaseModel):
    model_config = ConfigDict(extra="forbid")
    delivery_id: str = Field(description="Unique delivery attempt ID")
    job_id: Optional[UUID] = Field(default=None, description="Associated job ID if applicable")
    event_type: str = Field(description="Event type dispatched")
    url: str = Field(description="Target webhook URL")
    status: WebhookDeliveryStatus = Field(default="pending", description="Current delivery status")
    attempts: int = Field(default=0, ge=0, description="Number of dispatch attempts made")
    max_retries: int = Field(default=3, ge=0, description="Maximum retry attempts allowed")
    last_status_code: Optional[int] = Field(default=None, description="HTTP status code from last attempt")
    last_error: Optional[str] = Field(default=None, description="Error message from last failure if any")
    payload: Dict[str, Any] = Field(default_factory=dict, description="Webhook payload sent")
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc), description="Delivery record creation timestamp")
    updated_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc), description="Last update timestamp")

class WebhookDeliveryListResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")
    deliveries: List[WebhookDeliveryRecord]
    total: int
    offset: int
    limit: int

class WebhookRedriveResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")
    status: str
    delivery_id: str
    message: str
    delivery: Optional[WebhookDeliveryRecord] = None


class JobProgress(BaseModel):
    model_config = ConfigDict(extra="forbid")
    progress_pct: float = Field(ge=0.0, le=100.0, default=0.0, description="Overall completion percentage (0.0 to 100.0)")
    current_phase: Optional[int] = Field(default=None, ge=0, le=9, description="Current executing pipeline phase (0-9)")
    phase_name: Optional[str] = Field(default=None, description="Descriptive name of current phase")
    completed_phases: int = Field(default=0, ge=0, description="Total completed phases")
    total_phases: int = Field(default=10, description="Total phases in pipeline")
    completed_fields: int = Field(default=0, ge=0, description="Total completed field automators")
    total_fields: int = Field(default=200, description="Total field automators")
    message: Optional[str] = Field(default=None, description="Status or progress log message")
    updated_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc), description="Timestamp of progress update")

class JobEvent(BaseModel):
    model_config = ConfigDict(extra="forbid")
    event_id: str = Field(description="Unique identifier for the event")
    job_id: UUID = Field(description="Associated job ID")
    event_type: str = Field(description="Event classification (e.g. job.created, job.started, phase.completed, job.completed, job.failed, job.cancelled)")
    timestamp: datetime = Field(default_factory=lambda: datetime.now(timezone.utc), description="UTC timestamp of the event")
    message: str = Field(description="Human-readable event description")
    data: Dict[str, Any] = Field(default_factory=dict, description="Structured event context data")

JobPriority = Literal["urgent", "high", "standard", "low"]

class JobSubmitRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    topic: str = Field(min_length=5, max_length=500, description="Content topic")
    keywords: List[str] = Field(max_length=20, description="Target keywords")
    content_type: Literal["blog", "landing_page", "product_page", "faq"]
    target_audience: Optional[str] = Field(default=None, max_length=200)
    tone: Literal["professional", "casual", "technical", "persuasive"] = "professional"
    priority: Union[int, JobPriority] = Field(default=3, description="Priority level: 1 (urgent) to 5 (low) or named priority")
    webhook: Optional[WebhookConfig] = None
    target_domain: Optional[str] = Field(default=None, max_length=253, description="Target domain for concurrency rate limiting")

    @field_validator("priority", mode="before")
    @classmethod
    def validate_priority(cls, v: Any) -> int:
        if isinstance(v, str):
            mapping = {"urgent": 1, "high": 2, "standard": 3, "normal": 3, "low": 4}
            if v.lower() in mapping:
                return mapping[v.lower()]
            try:
                v = int(v)
            except ValueError:
                raise ValueError(f"Invalid priority '{v}'. Must be one of {list(mapping.keys())} or integer 1-5")
        if isinstance(v, int):
            if 1 <= v <= 5:
                return v
            raise ValueError("Priority must be between 1 and 5")
        return 3

class BatchJobSubmitRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    jobs: List[JobSubmitRequest] = Field(min_length=1, max_length=100, description="List of jobs to submit in batch")
    default_priority: Optional[Union[int, JobPriority]] = Field(default=None, description="Default priority for batch items")
    default_webhook: Optional[WebhookConfig] = Field(default=None, description="Default webhook for batch items")
    target_domain: Optional[str] = Field(default=None, max_length=253, description="Default target domain for batch items")

    @field_validator("default_priority", mode="before")
    @classmethod
    def validate_default_priority(cls, v: Any) -> Optional[int]:
        if v is None:
            return None
        if isinstance(v, str):
            mapping = {"urgent": 1, "high": 2, "standard": 3, "normal": 3, "low": 4}
            if v.lower() in mapping:
                return mapping[v.lower()]
            try:
                v = int(v)
            except ValueError:
                raise ValueError(f"Invalid default_priority '{v}'. Must be one of {list(mapping.keys())} or integer 1-5")
        if isinstance(v, int):
            if 1 <= v <= 5:
                return v
            raise ValueError("default_priority must be between 1 and 5")
        return None

class RowPayloadResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")
    post_id: int
    post_title: str
    post_content: str
    post_excerpt: Optional[str] = None
    seo_title: str
    meta_description: str
    focus_keyword: str
    canonical_url: str
    url_slug: str
    schema_type: str
    schema_markup: Optional[Union[str, Dict[str, Any]]] = None
    serp_snapshot_raw: Optional[Union[str, Dict[str, Any], List[Any]]] = None
    paa_extraction: Optional[Union[List[str], List[Dict[str, Any]], Dict[str, Any]]] = None
    competitor_missing_gaps: Optional[Union[List[str], List[Dict[str, Any]], Dict[str, Any]]] = None
    bluf_paragraph: Optional[str] = None
    snippet_bait_block: Optional[Union[str, Dict[str, Any]]] = None
    ai_tell_score: Optional[Union[float, int, Dict[str, Any]]] = None
    field_automations: Optional[Dict[str, Any]] = None

class JobResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")
    job_id: UUID
    status: Literal["pending", "running", "completed", "failed", "cancelled", "retrying"]
    created_at: datetime
    completed_at: Optional[datetime] = None
    result: Optional[RowPayloadResponse] = None
    error_message: Optional[str] = None
    retry_count: int = 0
    progress: Optional[JobProgress] = None
    events: Optional[List[JobEvent]] = None
    webhook: Optional[WebhookConfig] = None
    priority: int = 3
    target_domain: Optional[str] = None

class BatchJobSubmitResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")
    batch_id: str
    total_submitted: int
    job_ids: List[UUID]
    jobs: List[JobResponse]

class ExportFormat(str, Enum):
    MARKDOWN = "markdown"
    HTML = "html"
    JSONLD = "jsonld"
    CSV = "csv"
    JSON = "json"

class BatchExportRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    job_ids: List[UUID] = Field(..., min_length=1, max_length=100, description="List of job IDs to export")
    format: ExportFormat = Field(default=ExportFormat.CSV, description="Target export format")
    allow_partial: bool = Field(default=False, description="Include incomplete jobs with partial metadata")



class AgentStatusResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")
    agent_name: str
    is_available: bool
    last_run: Optional[datetime] = None
    metrics: Dict[str, Any] = Field(default_factory=dict)

class ErrorResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")
    error_code: str
    message: str
    details: Optional[List[Dict[str, Any]]] = None
    timestamp: datetime

class JobListResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")
    jobs: List[JobResponse]
    total: int
    offset: int
    limit: int


class SEOFrameworkRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    topic: str = Field(min_length=3, max_length=200, description="Seed topic for the framework")
    base_url: str = Field(default="https://example.com")
    target_keyword_count: int = Field(default=600, ge=100, le=5000)
    target_topic_count: int = Field(default=48, ge=12, le=500)
    max_spokes_per_cluster: int = Field(default=6, ge=2, le=12)
    max_repository_terms: int = Field(default=800, ge=200, le=5000)
    enable_live: bool = True
    write_artifacts: bool = True
    output_json: Optional[str] = None
    output_md: Optional[str] = None
    include_framework: bool = False


class SEOFrameworkResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")
    status: str
    topic: str
    framework_type: str
    keywords: int
    topics: int
    app_pages: int
    templates: int
    flows: int
    output_json: Optional[str] = None
    output_md: Optional[str] = None
    framework: Optional[Dict[str, Any]] = None


class SEODraftsRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    topic: str = Field(min_length=3, max_length=200)
    base_url: str = Field(default="https://example.com")
    package_json: Optional[str] = None
    output_root: Optional[str] = None
    enable_live: bool = True


class SEODraftsResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")
    status: str
    topic: str
    draft_count: int
    flow_count: int
    output_root: str


class PSEOPageTemplates(BaseModel):
    model_config = ConfigDict(extra="forbid")
    title_template: str
    meta_description_template: str
    h1_template: str
    body_template: str


class PSEOBulkGenerateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    templates: PSEOPageTemplates
    dataset: List[Dict[str, Any]]
    spin: bool = True
    seed_key: Optional[str] = None


class PSEORenderedPage(BaseModel):
    model_config = ConfigDict(extra="forbid")
    title: str
    meta_description: str
    h1: str
    body: str


class PSEORenderedRow(BaseModel):
    model_config = ConfigDict(extra="forbid")
    row_index: int
    data: Dict[str, Any]
    rendered: PSEORenderedPage


class PSEOBulkGenerateResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")
    status: str
    pages: List[PSEORenderedRow]


class AutomationStatsResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")
    status: str = "success"
    registered_automators: int
    numbered_fields: int
    section_automators: int
    framework_coverage_pct: float
    phases_mapped: int
    cache_stats: Optional[Dict[str, Any]] = None


class FieldAutomatorInfo(BaseModel):
    model_config = ConfigDict(extra="forbid")
    field_id: str
    phase: Optional[int] = None
    category: str


class AutomationFieldsListResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")
    status: str = "success"
    total_count: int
    fields: List[FieldAutomatorInfo]


class AutomationFieldExecuteRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    field_id: str = Field(min_length=1, max_length=50, description="Field ID or code, e.g. '001', 'schema_types', 'section_a'")
    context: Dict[str, Any] = Field(default_factory=dict, description="Input context parameters for field automator")


class AutomationFieldExecuteResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")
    status: str
    field_id: str
    success: bool
    score: float
    output: Any
    warnings: List[str] = Field(default_factory=list)
    error: Optional[str] = None


class AutomationPhaseExecuteRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    phase: int = Field(ge=0, le=9, description="Pipeline phase index (0-9)")
    context: Dict[str, Any] = Field(default_factory=dict, description="Input context parameters for phase automators")


class AutomationAllExecuteRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    context: Dict[str, Any] = Field(default_factory=dict, description="Input context parameters for all automators")
    field_ids: Optional[List[str]] = Field(default=None, description="Optional filter list of specific field IDs to execute")


class AutomationBatchExecutionResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")
    status: str
    phase: Optional[int] = None
    executed_count: int
    successful_count: int
    failed_count: int
    pass_rate: float
    average_score: float
    results: Dict[str, Any]
    warnings: List[str] = Field(default_factory=list)


# --- Audit & Quality Engine Schemas (TASK-078) ---

class AuditSeverity(str, Enum):
    CRITICAL = "critical"
    WARNING = "warning"
    OPTIMIZATION = "optimization"


class AuditRecommendation(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: str
    category: str
    severity: AuditSeverity
    title: str
    message: str
    remediation: str


class AuditScoreBreakdown(BaseModel):
    model_config = ConfigDict(extra="forbid")
    on_page_seo: float = Field(ge=0.0, le=100.0)
    geo_readiness: float = Field(ge=0.0, le=100.0)
    readability: float = Field(ge=0.0, le=100.0)
    technical_schema: float = Field(ge=0.0, le=100.0)
    overall_score: float = Field(ge=0.0, le=100.0)
    letter_grade: str


class ContentAuditRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    topic: Optional[str] = None
    content: str = Field(..., min_length=1, description="Markdown, HTML, or raw article text to audit")
    seo_title: Optional[str] = None
    meta_description: Optional[str] = None
    focus_keyword: Optional[str] = None
    canonical_url: Optional[str] = None
    schema_markup: Optional[Dict[str, Any]] = None


class AuditReport(BaseModel):
    model_config = ConfigDict(extra="forbid")
    job_id: Optional[UUID] = None
    target_domain: Optional[str] = None
    focus_keyword: Optional[str] = None
    word_count: int
    flesch_reading_ease: float
    scores: AuditScoreBreakdown
    passed_checks: List[str] = Field(default_factory=list)
    recommendations: List[AuditRecommendation] = Field(default_factory=list)
    audited_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))


class SearchIntent(str, Enum):
    INFORMATIONAL = "informational"
    COMMERCIAL = "commercial"
    TRANSACTIONAL = "transactional"
    NAVIGATIONAL = "navigational"


class CannibalizationRisk(str, Enum):
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"
    CRITICAL = "critical"


class CannibalizationAction(str, Enum):
    PROCEED = "proceed"
    RETARGET_KEYWORD = "retarget_keyword"
    DIFFERENTIATE_INTENT = "differentiate_intent"
    MERGE_CONTENT = "merge_content"


class CorpusPageItem(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: Optional[str] = None
    url: Optional[str] = None
    title: str = Field(..., min_length=1)
    focus_keyword: str = Field(..., min_length=1)
    secondary_keywords: List[str] = Field(default_factory=list)
    headings: List[str] = Field(default_factory=list)
    search_intent: Optional[SearchIntent] = None


class CannibalizationConflict(BaseModel):
    model_config = ConfigDict(extra="forbid")
    target_id: Optional[str] = None
    target_url: Optional[str] = None
    target_title: str
    target_keyword: str
    risk_score: float = Field(..., ge=0.0, le=100.0)
    risk_level: CannibalizationRisk
    candidate_intent: SearchIntent
    target_intent: SearchIntent
    keyword_overlap: float = Field(..., ge=0.0, le=1.0)
    title_overlap: float = Field(..., ge=0.0, le=1.0)
    heading_overlap: float = Field(..., ge=0.0, le=1.0)
    action: CannibalizationAction
    reasoning: str


class CandidateCheckRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    candidate: CorpusPageItem
    existing_corpus: List[CorpusPageItem] = Field(default_factory=list)
    threshold: float = Field(default=40.0, ge=0.0, le=100.0)


class CandidateCheckResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")
    candidate_title: str
    candidate_keyword: str
    detected_intent: SearchIntent
    highest_risk_score: float = Field(..., ge=0.0, le=100.0)
    highest_risk_level: CannibalizationRisk
    overall_action: CannibalizationAction
    conflicts_count: int
    conflicts: List[CannibalizationConflict] = Field(default_factory=list)
    checked_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))


class CorpusAuditRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    pages: List[CorpusPageItem] = Field(..., min_length=1)
    threshold: float = Field(default=40.0, ge=0.0, le=100.0)


class CannibalizationCluster(BaseModel):
    model_config = ConfigDict(extra="forbid")
    cluster_id: str
    primary_keyword: str
    pages: List[CorpusPageItem]
    conflict_count: int
    highest_risk_level: CannibalizationRisk
    suggested_action: CannibalizationAction


class CorpusAuditResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")
    total_pages: int
    cannibalization_clusters_count: int
    conflict_pairs_count: int
    clusters: List[CannibalizationCluster] = Field(default_factory=list)
    conflicts: List[CannibalizationConflict] = Field(default_factory=list)
    audited_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))


class IntentClassificationRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    query: str = Field(..., min_length=1)


class IntentClassificationResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")
    query: str
    detected_intent: SearchIntent
    confidence: float = Field(..., ge=0.0, le=1.0)
    matched_indicators: List[str] = Field(default_factory=list)


# ---------------------------------------------------------------------------
# SERP Competitor Diffing & Structural Gap Analysis Schemas (TASK-081)
# ---------------------------------------------------------------------------

class WordCountBenchmarkStatus(str, Enum):
    DEFICIT = "deficit"
    OPTIMAL = "optimal"
    EXCESS = "excess"


class CompetitorDiffPriority(str, Enum):
    HIGH = "high"
    MEDIUM = "medium"
    LOW = "low"


class TargetPageSnapshot(BaseModel):
    model_config = ConfigDict(extra="forbid")
    url: Optional[str] = None
    title: str = Field(..., min_length=1)
    focus_keyword: str = Field(..., min_length=1)
    word_count: int = Field(..., ge=0)
    headings: List[str] = Field(default_factory=list)
    schema_types: List[str] = Field(default_factory=list)
    has_faq: bool = False
    has_bluf: bool = False
    has_tables: bool = False


class CompetitorPageSnapshot(BaseModel):
    model_config = ConfigDict(extra="forbid")
    url: str = Field(..., min_length=1)
    title: str = Field(..., min_length=1)
    rank_position: int = Field(..., ge=1, le=100)
    word_count: int = Field(..., ge=0)
    headings: List[str] = Field(default_factory=list)
    schema_types: List[str] = Field(default_factory=list)
    has_faq: bool = False
    has_bluf: bool = False
    has_tables: bool = False


class WordCountBenchmark(BaseModel):
    model_config = ConfigDict(extra="forbid")
    target_word_count: int
    competitor_avg: float
    competitor_median: float
    competitor_min: int
    competitor_max: int
    delta_vs_median: int
    status: WordCountBenchmarkStatus


class HeadingGapItem(BaseModel):
    model_config = ConfigDict(extra="forbid")
    topic: str
    competitor_frequency: int
    sample_headings: List[str]
    recommendation: str


class FeatureMatrixGap(BaseModel):
    model_config = ConfigDict(extra="forbid")
    faq_coverage_competitors_pct: float
    target_has_faq: bool
    tables_coverage_competitors_pct: float
    target_has_tables: bool
    bluf_coverage_competitors_pct: float
    target_has_bluf: bool
    missing_schema_types: List[str]


class CompetitorRecommendation(BaseModel):
    model_config = ConfigDict(extra="forbid")
    category: str
    priority: CompetitorDiffPriority
    title: str
    action: str


class CompetitorDiffReport(BaseModel):
    model_config = ConfigDict(extra="forbid")
    target_title: str
    target_keyword: str
    competitors_analyzed: int
    structural_gap_score: float = Field(..., ge=0.0, le=100.0)
    word_count_benchmark: WordCountBenchmark
    missing_subtopics: List[HeadingGapItem]
    unique_target_angles: List[str]
    feature_matrix_gap: FeatureMatrixGap
    recommendations: List[CompetitorRecommendation]
    generated_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))


class CompetitorDiffRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    target: TargetPageSnapshot
    competitors: List[CompetitorPageSnapshot] = Field(..., min_length=1)


# ---------------------------------------------------------------------------
# Internal Linking & Topic Cluster Schemas (TASK-082)
# ---------------------------------------------------------------------------

class AnchorTextType(str, Enum):
    EXACT_MATCH = "exact_match"
    PARTIAL_MATCH = "partial_match"
    SEMANTIC_PHRASE = "semantic_phrase"


class AnchorTextOption(BaseModel):
    model_config = ConfigDict(extra="forbid")
    anchor_text: str
    anchor_type: AnchorTextType
    suggested_context: str


class InternalLinkRecommendation(BaseModel):
    model_config = ConfigDict(extra="forbid")
    source_id: str
    source_url: Optional[str] = None
    target_id: str
    target_url: Optional[str] = None
    target_title: str
    relevance_score: float = Field(..., ge=0.0, le=1.0)
    direction: str = Field(..., description="'outgoing' (target links to corpus) or 'incoming' (corpus links to target)")
    primary_anchor: str
    anchor_options: List[AnchorTextOption] = Field(default_factory=list)
    reasoning: str


class ClusterRole(str, Enum):
    PILLAR_HUB = "pillar_hub"
    SPOKE = "spoke"
    SUPPORTING = "supporting"


class ClusterAnalysis(BaseModel):
    model_config = ConfigDict(extra="forbid")
    assigned_role: ClusterRole
    pillar_candidate_id: Optional[str] = None
    spoke_count: int = 0
    cluster_coherence_score: float = Field(..., ge=0.0, le=100.0)
    is_orphan_risk: bool = False


class InternalLinkRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    target_page: CorpusPageItem
    corpus: List[CorpusPageItem] = Field(..., min_length=1)
    target_content: Optional[str] = None
    target_word_count: Optional[int] = Field(None, ge=0)
    max_outgoing: int = Field(5, ge=1, le=20)
    max_incoming: int = Field(5, ge=1, le=20)


class InternalLinkResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")
    target_id: str
    target_url: Optional[str] = None
    outgoing_recommendations: List[InternalLinkRecommendation] = Field(default_factory=list)
    incoming_recommendations: List[InternalLinkRecommendation] = Field(default_factory=list)
    cluster_analysis: ClusterAnalysis
    recommended_link_count: int
    generated_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))


# ---------------------------------------------------------------------------
# Schema.org Structured Data & GEO Knowledge Graph Schemas (TASK-083)
# ---------------------------------------------------------------------------

class SchemaIssueSeverity(str, Enum):
    ERROR = "error"
    WARNING = "warning"
    INFO = "info"


class SchemaIssue(BaseModel):
    model_config = ConfigDict(extra="forbid")
    path: str
    message: str
    severity: SchemaIssueSeverity
    field_name: Optional[str] = None


class SchemaEntityValidationSummary(BaseModel):
    model_config = ConfigDict(extra="forbid")
    type_name: str
    is_valid: bool
    errors_count: int
    warnings_count: int
    missing_required_fields: List[str] = Field(default_factory=list)
    missing_recommended_fields: List[str] = Field(default_factory=list)


class SchemaValidationReport(BaseModel):
    model_config = ConfigDict(extra="forbid")
    is_valid: bool
    total_entities: int
    geo_entity_score: float = Field(..., ge=0.0, le=100.0)
    issues: List[SchemaIssue] = Field(default_factory=list)
    entity_summaries: List[SchemaEntityValidationSummary] = Field(default_factory=list)
    remediated_schema: Optional[Dict[str, Any]] = None
    validated_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))


class SchemaValidationRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    schema_data: Union[Dict[str, Any], str]
    target_url: Optional[str] = None
    auto_remediate: bool = False


class BreadcrumbItemInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str
    url: str


class SchemaEnrichmentRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    base_schema: Dict[str, Any]
    author_name: Optional[str] = None
    author_same_as: Optional[List[str]] = None
    publisher_name: Optional[str] = None
    publisher_logo_url: Optional[str] = None
    publisher_same_as: Optional[List[str]] = None
    canonical_url: Optional[str] = None
    breadcrumbs: Optional[List[BreadcrumbItemInput]] = None


class SchemaEnrichmentResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")
    enriched_schema: Dict[str, Any]
    entities_added: List[str] = Field(default_factory=list)
    geo_score_before: float = Field(..., ge=0.0, le=100.0)
    geo_score_after: float = Field(..., ge=0.0, le=100.0)
    enriched_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))


# ---------------------------------------------------------------------------
# Topic Hierarchy & Semantic Outline Schemas (TASK-084)
# ---------------------------------------------------------------------------

class HeadingLevel(str, Enum):
    H1 = "h1"
    H2 = "h2"
    H3 = "h3"
    H4 = "h4"


class SnippetBaitType(str, Enum):
    DEFINITION_PARAGRAPH = "definition_paragraph"
    COMPARISON_TABLE = "comparison_table"
    ORDERED_STEPS = "ordered_steps"
    BULLET_LIST = "bullet_list"
    FAQ_ACCORDION = "faq_accordion"


class SnippetBaitSpec(BaseModel):
    model_config = ConfigDict(extra="forbid")
    bait_type: SnippetBaitType
    placement_heading: str
    description: str
    target_query: Optional[str] = None


class OutlineHeadingNode(BaseModel):
    model_config = ConfigDict(extra="forbid")
    level: HeadingLevel
    title: str
    is_question: bool = False
    target_word_count: int = Field(0, ge=0)
    target_keywords: List[str] = Field(default_factory=list)
    snippet_bait: Optional[SnippetBaitSpec] = None
    subheadings: List["OutlineHeadingNode"] = Field(default_factory=list)


class OutlineGenerateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    topic: str = Field(..., min_length=1)
    primary_keyword: str = Field(..., min_length=1)
    secondary_keywords: List[str] = Field(default_factory=list)
    target_word_count: int = Field(1500, ge=300, le=15000)
    search_intent: SearchIntent = SearchIntent.INFORMATIONAL
    include_faq: bool = True
    include_comparison_table: bool = True
    competitor_headings: List[str] = Field(default_factory=list)
    target_audience: Optional[str] = "decision makers and practitioners"


class OutlineGenerateResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")
    topic: str
    primary_keyword: str
    title: str
    meta_description: str
    headings: List[OutlineHeadingNode] = Field(default_factory=list)
    snippet_baits: List[SnippetBaitSpec] = Field(default_factory=list)
    total_target_words: int
    outline_quality_score: float = Field(..., ge=0.0, le=100.0)
    markdown_outline: str
    generated_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))


class OutlineScoreRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    headings: List[str] = Field(..., min_length=1)
    primary_keyword: str = Field(..., min_length=1)
    search_intent: SearchIntent = SearchIntent.INFORMATIONAL


class OutlineScoreResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")
    quality_score: float = Field(..., ge=0.0, le=100.0)
    question_percentage: float = Field(..., ge=0.0, le=100.0)
    heading_count: int
    issues: List[str] = Field(default_factory=list)
    recommendations: List[str] = Field(default_factory=list)


# ===========================================================================
# Sitemap & Robots.txt Models (TASK-085)
# ===========================================================================

class SitemapChangeFreq(str, Enum):
    ALWAYS = "always"
    HOURLY = "hourly"
    DAILY = "daily"
    WEEKLY = "weekly"
    MONTHLY = "monthly"
    YEARLY = "yearly"
    NEVER = "never"


class SitemapImageItem(BaseModel):
    model_config = ConfigDict(extra="forbid")
    loc: str = Field(..., min_length=1, description="Direct URL of the image")
    title: Optional[str] = Field(default=None, description="Image title/caption")
    caption: Optional[str] = Field(default=None, description="Image description")


class SitemapNewsPublication(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str = Field(..., min_length=1, description="Publication name")
    language: str = Field(..., min_length=2, max_length=5, description="ISO 639 language code (e.g. en, es)")


class SitemapNewsItem(BaseModel):
    model_config = ConfigDict(extra="forbid")
    publication: SitemapNewsPublication
    publication_date: str = Field(..., description="ISO 8601 publication date")
    title: str = Field(..., min_length=1, description="Article title")


class SitemapUrlEntry(BaseModel):
    model_config = ConfigDict(extra="forbid")
    loc: str = Field(..., min_length=1, description="Canonical page URL")
    lastmod: Optional[str] = Field(default=None, description="ISO 8601 last modified date (YYYY-MM-DD or full timestamp)")
    changefreq: Optional[SitemapChangeFreq] = Field(default=None, description="Update frequency hint")
    priority: Optional[float] = Field(default=None, ge=0.0, le=1.0, description="Priority relative to other URLs [0.0 - 1.0]")
    images: Optional[List[SitemapImageItem]] = Field(default=None, description="Google Image Sitemap extension items")
    news: Optional[SitemapNewsItem] = Field(default=None, description="Google News Sitemap extension item")


class SitemapGenerateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    entries: List[SitemapUrlEntry] = Field(..., min_length=1, description="List of URL entries to compile")
    base_sitemap_url: Optional[str] = Field(default="https://example.com", description="Base URL used for partition index locations")
    partition_limit: int = Field(default=50000, ge=1, le=50000, description="Max URLs per partition before splitting into a sitemap index")


class SitemapPartitionOutput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    filename: str
    url_count: int
    xml_content: str


class SitemapGenerateResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")
    is_partitioned: bool
    total_urls: int
    partition_count: int
    index_xml: Optional[str] = Field(default=None, description="Sitemap index XML if partitioned, otherwise None")
    partitions: List[SitemapPartitionOutput]
    generated_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))


class RobotsRuleDirective(BaseModel):
    model_config = ConfigDict(extra="forbid")
    user_agent: str = Field(default="*", description="User-agent string or wildcard *")
    allow: List[str] = Field(default_factory=list, description="Allowed path prefixes or patterns")
    disallow: List[str] = Field(default_factory=list, description="Disallowed path prefixes or patterns")
    crawl_delay: Optional[int] = Field(default=None, ge=0, description="Optional crawl delay in seconds")


class RobotsTxtGenerateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    rules: List[RobotsRuleDirective] = Field(..., min_length=1, description="List of crawler rule directives")
    sitemaps: List[str] = Field(default_factory=list, description="List of full sitemap XML URLs to declare")
    host: Optional[str] = Field(default=None, description="Optional preferred host declaration")


class RobotsTxtGenerateResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")
    content: str = Field(..., description="Rendered robots.txt string")
    rule_count: int
    sitemap_count: int
    generated_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))


class RobotsPathTestRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    robots_txt: str = Field(..., min_length=1, description="Full robots.txt content to evaluate")
    user_agent: str = Field(default="Googlebot", description="Crawler user-agent to test")
    path: str = Field(..., min_length=1, description="URL path to evaluate (e.g. /blog/post-1)")


class RobotsPathTestResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")
    path: str
    user_agent: str
    is_allowed: bool
    matched_rule: Optional[str] = Field(default=None, description="The winning Allow or Disallow rule directive, if any")
    reason: str


# ===========================================================================
# E-E-A-T & Brand Authority Evaluation Models (TASK-086)
# ===========================================================================

class YMYLLevel(str, Enum):
    NONE = "none"
    LOW = "low"
    MODERATE = "moderate"
    HIGH = "high"
    CRITICAL = "critical"


class EEATPillarStatus(str, Enum):
    EXCELLENT = "excellent"
    ADEQUATE = "adequate"
    DEFICIENT = "deficient"
    CRITICAL_RISK = "critical_risk"


class EEATPillarScore(BaseModel):
    model_config = ConfigDict(extra="forbid")
    pillar: str = Field(..., description="Pillar name: Experience, Expertise, Authoritativeness, Trustworthiness")
    score: float = Field(..., ge=0.0, le=100.0, description="Pillar score from 0 to 100")
    status: EEATPillarStatus
    weight: float = Field(..., ge=0.0, le=1.0, description="Effective weight assigned to this pillar")
    strengths: List[str] = Field(default_factory=list)
    gaps: List[str] = Field(default_factory=list)


class EEATContentInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    url: Optional[str] = Field(default=None, description="Content canonical URL")
    content_text: str = Field(..., min_length=20, description="Body text or markdown content of the page")
    title: Optional[str] = Field(default=None, description="Content title or H1 headline")
    author_name: Optional[str] = Field(default=None, description="Primary author full name")
    author_bio: Optional[str] = Field(default=None, description="Author bio snippet or full biography text")
    author_credentials: List[str] = Field(default_factory=list, description="List of degrees or certifications (e.g. ['MD', 'PhD', 'CFA'])")
    author_same_as: List[str] = Field(default_factory=list, description="Links to verified profiles (LinkedIn, Scholar, ORCID, etc.)")
    outbound_links: List[str] = Field(default_factory=list, description="Outbound external links cited within content")
    has_editorial_policy: bool = Field(default=False, description="Whether website maintains a published editorial review policy")
    has_contact_page: bool = Field(default=False, description="Whether transparent direct contact information exists")
    has_privacy_policy: bool = Field(default=False, description="Whether published privacy policy and terms exist")
    has_affiliate_disclosure: bool = Field(default=False, description="Whether affiliate or commercial sponsorship disclosure is present")
    published_date: Optional[str] = Field(default=None, description="Published or last updated ISO date (YYYY-MM-DD)")
    category_hint: Optional[str] = Field(default=None, description="Optional category hint: health, finance, legal, news, ecommerce, general")


class EEATEvaluationResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")
    overall_score: float = Field(..., ge=0.0, le=100.0, description="Weighted composite E-E-A-T score [0-100]")
    ymyl_level: YMYLLevel
    ymyl_detected_keywords: List[str] = Field(default_factory=list)
    pillars: Dict[str, EEATPillarScore]
    critical_issues: List[str] = Field(default_factory=list)
    recommendations: List[str] = Field(default_factory=list)
    suggested_author_schema: Dict[str, Any] = Field(default_factory=dict, description="Recommended Schema.org Person JSON-LD entity")
    evaluated_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))


class AuthorAuditRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    author_name: str = Field(..., min_length=1, description="Full name of author")
    bio: Optional[str] = Field(default=None, description="Author biography text")
    credentials: List[str] = Field(default_factory=list, description="List of degrees, licenses, or professional credentials")
    same_as_links: List[str] = Field(default_factory=list, description="External profile links (LinkedIn, ORCID, Google Scholar, etc.)")
    publications_count: int = Field(default=0, ge=0, description="Estimated number of external or peer-reviewed publications")


class AuthorAuditResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")
    author_name: str
    authority_score: float = Field(..., ge=0.0, le=100.0, description="Author entity authority score")
    credential_level: str = Field(..., description="Classification: NONE, BASIC, EXPERT, ACADEMIC_AUTHORITATIVE")
    verified_same_as_platforms: List[str] = Field(default_factory=list)
    missing_signals: List[str] = Field(default_factory=list)
    recommendations: List[str] = Field(default_factory=list)
    json_ld_schema: Dict[str, Any] = Field(default_factory=dict)
    audited_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))


class EEATBenchmarkResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")
    industry_benchmarks: Dict[str, float]
    weights_by_ymyl: Dict[str, Dict[str, float]]
    evaluation_rubric: Dict[str, str]


# ===========================================================================
# AI Search & GEO Citation Propensity Models (TASK-087)
# ===========================================================================

class GeoEngineTarget(str, Enum):
    ALL = "all"
    GOOGLE_AI_OVERVIEW = "google_ai_overview"
    PERPLEXITY = "perplexity"
    SEARCHGPT = "searchgpt"
    CLAUDE = "claude"


class GeoCitationLikelihood(str, Enum):
    HIGH = "high"
    MODERATE = "moderate"
    LOW = "low"
    NEGLIGIBLE = "negligible"


class GeoSignalBreakdown(BaseModel):
    model_config = ConfigDict(extra="forbid")
    direct_answer_score: float = Field(..., ge=0.0, le=100.0, description="Direct answer and definitional clarity score")
    empirical_data_score: float = Field(..., ge=0.0, le=100.0, description="Density of statistics, metrics, and empirical claims")
    structural_extractability_score: float = Field(..., ge=0.0, le=100.0, description="Readiness for machine extraction (tables, lists, clean headings)")
    information_density_score: float = Field(..., ge=0.0, le=100.0, description="Information gain ratio versus promotional/fluff phrases")


class EnginePropensityScore(BaseModel):
    model_config = ConfigDict(extra="forbid")
    engine: GeoEngineTarget = Field(..., description="Target search engine")
    score: float = Field(..., ge=0.0, le=100.0, description="Engine-specific citation propensity score")
    citation_likelihood: GeoCitationLikelihood = Field(..., description="High, Moderate, Low, Negligible")
    primary_factor: str = Field(..., description="Key driving factor for this engine's ranking")


class GeoSimulationRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    query: str = Field(..., min_length=2, max_length=500, description="Target search or prompt query (e.g., 'What is vector search?')")
    content: str = Field(..., min_length=20, description="Page content or markdown body to analyze for citation propensity")
    target_engine: GeoEngineTarget = Field(default=GeoEngineTarget.ALL, description="Target search engine or all")
    url: Optional[str] = Field(default=None, description="Canonical URL of the content")
    author: Optional[str] = Field(default=None, description="Author attribution, if present")


class ExtractedFactProposition(BaseModel):
    model_config = ConfigDict(extra="forbid")
    fact_text: str = Field(..., description="Extracted factual proposition")
    confidence_score: float = Field(..., ge=0.0, le=1.0, description="Confidence of factual statement")
    has_numerical_data: bool = Field(default=False, description="Whether the fact contains empirical numbers/percentages")


class GeoSimulationResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")
    query: str
    overall_geo_score: float = Field(..., ge=0.0, le=100.0, description="Composite GEO citation propensity score")
    overall_likelihood: GeoCitationLikelihood
    signals: GeoSignalBreakdown
    engine_scores: List[EnginePropensityScore]
    simulated_ai_overview: str = Field(..., description="Synthesized AI Overview / Perplexity-style answer with citation markers")
    extracted_facts: List[ExtractedFactProposition]
    recommendations: List[str] = Field(default_factory=list, description="Prioritized GEO optimization recommendations")
    simulated_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))


class GeoGuidelineResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")
    benchmarks: Dict[str, float] = Field(..., description="Target thresholds for top citation propensity")
    best_practices: List[str] = Field(..., description="Actionable best practices for generative engine inclusion")
    penalty_factors: List[str] = Field(..., description="Patterns that cause generative engines to skip or ignore content")


# ==============================================================================
# Core Web Vitals (CWV) & Real-User Experience (CrUX) Schemas (TASK-088)
# ==============================================================================

class CWVMetricRating(str, Enum):
    GOOD = "good"
    NEEDS_IMPROVEMENT = "needs_improvement"
    POOR = "poor"


class CWVAssessmentResult(str, Enum):
    PASS = "pass"
    FAIL = "fail"


class CWVBottleneckCategory(str, Enum):
    LCP_RESOURCE_LOADING = "lcp_resource_loading"
    INP_MAIN_THREAD = "inp_main_thread"
    CLS_LAYOUT_STABILITY = "cls_layout_stability"
    RENDER_BLOCKING_RESOURCES = "render_blocking_resources"
    SERVER_LATENCY = "server_latency"
    DOM_SIZE = "dom_size"


class CWVMetricDetail(BaseModel):
    model_config = ConfigDict(extra="forbid")
    metric: str = Field(..., description="Metric abbreviation (e.g. LCP, INP, CLS, FCP, TTFB)")
    name: str = Field(..., description="Full metric name (e.g. Largest Contentful Paint)")
    value: float = Field(..., ge=0.0, description="Measured metric value")
    unit: str = Field(..., description="Measurement unit (e.g. ms, unitless)")
    rating: CWVMetricRating = Field(..., description="Google CrUX rating (good, needs_improvement, poor)")
    score: float = Field(..., ge=0.0, le=100.0, description="Normalized performance score (0-100)")
    weight: float = Field(..., ge=0.0, le=1.0, description="Contribution weight in overall score")
    threshold_good: float = Field(..., description="Upper threshold for good rating")
    threshold_poor: float = Field(..., description="Threshold beyond which rating is poor")


class CWVBottleneck(BaseModel):
    model_config = ConfigDict(extra="forbid")
    category: CWVBottleneckCategory = Field(..., description="Bottleneck category")
    title: str = Field(..., description="Short summary of technical bottleneck")
    description: str = Field(..., description="Detailed diagnosis and root cause explanation")
    impact_metric: str = Field(..., description="Core metric impacted (e.g. LCP, CLS, INP)")
    estimated_savings: str = Field(..., description="Estimated improvement or savings (e.g. ~350ms, 0.12 CLS)")
    remediation_snippet: Optional[str] = Field(None, description="Recommended HTML/CSS/JS code remediation")


class CWVDiagnosticRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    url: Optional[str] = Field(None, description="Target URL analyzed")
    lcp_ms: Optional[float] = Field(None, ge=0.0, description="Largest Contentful Paint in milliseconds")
    inp_ms: Optional[float] = Field(None, ge=0.0, description="Interaction to Next Paint in milliseconds")
    cls: Optional[float] = Field(None, ge=0.0, description="Cumulative Layout Shift score")
    fcp_ms: Optional[float] = Field(None, ge=0.0, description="First Contentful Paint in milliseconds")
    ttfb_ms: Optional[float] = Field(None, ge=0.0, description="Time to First Byte in milliseconds")
    html_content: Optional[str] = Field(None, description="Raw HTML string for static DOM, resource, and layout shift analysis")


class CWVDiagnosticResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")
    url: Optional[str] = Field(None, description="Target URL analyzed")
    assessment: CWVAssessmentResult = Field(..., description="Overall Google Page Experience assessment (PASS if LCP, INP, and CLS are all GOOD; otherwise FAIL)")
    overall_cwv_score: float = Field(..., ge=0.0, le=100.0, description="Weighted composite CWV performance score (0-100)")
    metrics: List[CWVMetricDetail] = Field(..., description="Detailed breakdown of each Core Web Vital metric")
    bottlenecks: List[CWVBottleneck] = Field(default_factory=list, description="Identified technical bottlenecks and code-level fixes")
    recommendations: List[str] = Field(default_factory=list, description="Prioritized recommendations to pass Core Web Vitals assessment")
    diagnosed_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))


class CWVThresholdsResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")
    thresholds: Dict[str, Dict[str, Any]] = Field(..., description="Official Google 2025/2026 CrUX metric thresholds")
    assessment_rule: str = Field(..., description="Google CWV assessment criteria description")
    weights: Dict[str, float] = Field(..., description="Metric contribution weights to composite score")


# ==============================================================================
# IndexNow Push Notification Engine Schemas (TASK-089)
# ==============================================================================


class IndexNowTargetEngine(str, Enum):
    """Supported IndexNow search engine targets."""
    INDEXNOW = "indexnow"
    BING = "bing"
    YANDEX = "yandex"
    NAVER = "naver"
    SEZNAM = "seznam"
    ALL = "all"


class IndexNowSubmissionRequest(BaseModel):
    """Payload for submitting URLs to IndexNow protocol endpoints."""
    model_config = ConfigDict(extra="forbid")

    host: str = Field(..., min_length=3, max_length=255, description="Domain name of the website (e.g. 'www.example.com')")
    key: str = Field(..., min_length=8, max_length=128, description="IndexNow API key (8-128 hex or alphanumeric characters)")
    key_location: Optional[str] = Field(None, description="Optional custom URL path or location where the key file is served")
    url_list: List[str] = Field(..., min_length=1, max_length=10000, description="List of changed or new URLs to notify (up to 10,000 URLs)")
    target_engine: IndexNowTargetEngine = Field(IndexNowTargetEngine.ALL, description="Target search engine endpoint(s)")
    dry_run: bool = Field(False, description="When true, validates payload and simulates endpoint dispatch without external network calls")


class IndexNowKeyGenerateRequest(BaseModel):
    """Request to generate a cryptographically strong IndexNow API key."""
    model_config = ConfigDict(extra="forbid")

    host: str = Field(..., min_length=3, max_length=255, description="Domain name of the website")
    key_length: int = Field(32, ge=8, le=128, description="Length of the generated key in characters (8-128)")


class IndexNowKeyGenerateResponse(BaseModel):
    """Generated IndexNow key and hosting instructions."""
    model_config = ConfigDict(extra="forbid")

    host: str = Field(..., description="Target domain host")
    key: str = Field(..., description="Generated cryptographically secure IndexNow API key")
    filename: str = Field(..., description="Key file name to host (e.g. '{key}.txt')")
    verification_url: str = Field(..., description="Expected verification URL where key file must be accessible")
    file_content: str = Field(..., description="Exact content that must be served in the key file")
    instructions: str = Field(..., description="Step-by-step instructions for search engine verification")
    generated_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))


class IndexNowEndpointResult(BaseModel):
    """Result from a single IndexNow endpoint dispatch."""
    model_config = ConfigDict(extra="forbid")

    engine: str = Field(..., description="Name of the search engine target")
    endpoint_url: str = Field(..., description="HTTP endpoint URL dispatched to")
    status_code: int = Field(..., description="HTTP status code returned by the endpoint")
    message: str = Field(..., description="Standardized explanation of the status code")
    success: bool = Field(..., description="Whether submission was accepted (200 OK or 202 Accepted)")
    submitted_count: int = Field(..., description="Number of URLs submitted")


class IndexNowSubmissionResponse(BaseModel):
    """Response returned after IndexNow push notification dispatch."""
    model_config = ConfigDict(extra="forbid")

    host: str = Field(..., description="Domain name submitted for")
    total_urls_submitted: int = Field(..., description="Total URLs processed")
    key_used: str = Field(..., description="Masked or identifier of key used")
    dry_run: bool = Field(..., description="Whether submission was executed in dry-run simulation mode")
    results: List[IndexNowEndpointResult] = Field(..., description="Per-endpoint dispatch results")
    all_succeeded: bool = Field(..., description="True if all dispatched endpoints returned 200 or 202")
    submitted_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))


class IndexNowEndpointsResponse(BaseModel):
    """Official IndexNow participating endpoints and protocol specifications."""
    model_config = ConfigDict(extra="forbid")

    spec_version: str = Field("1.0", description="IndexNow protocol specification version")
    endpoints: Dict[str, str] = Field(..., description="Active search engine IndexNow API endpoints")
    max_urls_per_batch: int = Field(10000, description="Maximum URLs allowed per batch submission")
    status_codes_guide: Dict[int, str] = Field(..., description="Official protocol status codes and meanings")


# ==============================================================================
# Hreflang & International Multi-Regional SEO Architecture Schemas (TASK-090)
# ==============================================================================

class HreflangIssueSeverity(str, Enum):
    """Severity classification for international SEO / hreflang errors."""
    CRITICAL = "critical"
    ERROR = "error"
    WARNING = "warning"
    INFO = "info"


class HreflangIssueCategory(str, Enum):
    """Category of hreflang implementation defect."""
    SYNTAX_ERROR = "syntax_error"
    MISSING_RETURN_TAG = "missing_return_tag"
    MISSING_SELF_REFERENCE = "missing_self_reference"
    MISSING_X_DEFAULT = "missing_x_default"
    DUPLICATE_LOCALE = "duplicate_locale"
    CANONICAL_MISMATCH = "canonical_mismatch"
    RELATIVE_URL = "relative_url"
    ASYMMETRIC_CLUSTER = "asymmetric_cluster"


class HreflangTag(BaseModel):
    """Individual hreflang alternate link entry."""
    model_config = ConfigDict(extra="forbid")

    lang_code: str = Field(..., min_length=2, max_length=20, description="ISO language/region code or 'x-default' (e.g., 'en', 'en-US', 'x-default')")
    url: str = Field(..., min_length=1, max_length=2048, description="Target localized URL")


class HreflangClusterItem(BaseModel):
    """A page and its declared hreflang alternate annotations."""
    model_config = ConfigDict(extra="forbid")

    url: str = Field(..., min_length=1, max_length=2048, description="Absolute URL of the page")
    canonical_url: Optional[str] = Field(None, description="Optional canonical URL declared on this page")
    tags: List[HreflangTag] = Field(..., min_length=1, description="List of alternate hreflang tags declared by this page")


class HreflangIssue(BaseModel):
    """Specific defect identified during international SEO cluster audit."""
    model_config = ConfigDict(extra="forbid")

    category: HreflangIssueCategory = Field(..., description="Defect category")
    severity: HreflangIssueSeverity = Field(..., description="Severity level")
    source_url: str = Field(..., description="URL where defect was detected")
    target_url: Optional[str] = Field(None, description="Target alternate URL associated with defect")
    lang_code: Optional[str] = Field(None, description="Affected language or locale code")
    description: str = Field(..., description="Technical explanation of the defect")
    remediation: str = Field(..., description="Exact code or configuration fix to resolve defect")


class HreflangAuditRequest(BaseModel):
    """Payload for auditing an international hreflang URL cluster."""
    model_config = ConfigDict(extra="forbid")

    cluster: List[HreflangClusterItem] = Field(..., min_length=1, max_length=500, description="Cluster of localized URLs with their hreflang declarations")
    check_x_default: bool = Field(True, description="Whether to enforce presence of an 'x-default' fallback tag")


class HreflangAuditResponse(BaseModel):
    """Comprehensive international SEO and reciprocal link cluster audit results."""
    model_config = ConfigDict(extra="forbid")

    overall_score: float = Field(..., ge=0.0, le=100.0, description="International SEO compliance score (0-100)")
    is_valid: bool = Field(..., description="True if no critical or error severity defects were detected")
    total_urls_audited: int = Field(..., description="Number of URLs analyzed in cluster")
    total_locales_detected: int = Field(..., description="Distinct language/region locales declared")
    issues: List[HreflangIssue] = Field(default_factory=list, description="Prioritized list of hreflang defects")
    cluster_matrix: Dict[str, Dict[str, str]] = Field(..., description="Cross-reference matrix of source URL -> {locale: target_url}")
    recommendations: List[str] = Field(default_factory=list, description="High-priority actionable recommendations")
    audited_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))


class HreflangGenerateRequest(BaseModel):
    """Request to generate multi-format hreflang alternate tags."""
    model_config = ConfigDict(extra="forbid")

    url_map: Dict[str, str] = Field(..., min_length=1, description="Dictionary of locale code -> target URL (e.g. {'en-US': 'https://example.com/us', 'es-ES': 'https://example.com/es'})")
    default_url: Optional[str] = Field(None, description="Optional URL to designate for 'x-default' fallback")


class HreflangGenerateResponse(BaseModel):
    """Generated hreflang tags formatted for HTML, HTTP headers, and XML sitemaps."""
    model_config = ConfigDict(extra="forbid")

    html_tags: str = Field(..., description="HTML <link rel='alternate' hreflang=... href=... /> markup snippet")
    http_header: str = Field(..., description="HTTP Link header format snippet")
    xml_sitemap_snippet: str = Field(..., description="XML Sitemap <xhtml:link ... /> extension snippet")
    total_variants: int = Field(..., description="Total language variants included")
    generated_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))


class HreflangCatalogResponse(BaseModel):
    """Reference catalog of recognized ISO language/region codes and common corrections."""
    model_config = ConfigDict(extra="forbid")

    supported_languages: Dict[str, str] = Field(..., description="Recognized ISO 639-1 language codes and English names")
    supported_regions: Dict[str, str] = Field(..., description="Recognized ISO 3166-1 alpha-2 region codes and English names")
    common_corrections: Dict[str, str] = Field(..., description="Lookup dictionary of common mistaken codes and their canonical replacements")


# ==============================================================================
# Search Engine Bot Log File & Crawl Budget Intelligence Schemas (TASK-091)
# ==============================================================================

class BotCategory(str, Enum):
    """Classification category for web crawlers and automated agents."""
    SEARCH_ENGINE = "search_engine"
    AI_CRAWLER = "ai_crawler"
    SEO_TOOL = "seo_tool"
    COMMERCIAL_BOT = "commercial_bot"
    SPOOFED_BOT = "spoofed_bot"
    UNKNOWN = "unknown"


class LogFormatType(str, Enum):
    """Log file syntax formats supported for ingestion."""
    COMBINED = "combined"
    COMMON = "common"
    JSON = "json"
    AUTO = "auto"


class CrawlerLogEntry(BaseModel):
    """Structured server log entry representing a single HTTP request."""
    model_config = ConfigDict(extra="forbid")

    ip: str = Field(..., description="Client IP address")
    timestamp: Optional[str] = Field(None, description="Request timestamp string or ISO 8601 representation")
    method: str = Field("GET", description="HTTP method (e.g., GET, HEAD, POST)")
    path: str = Field(..., description="Request URI path and optional query parameters")
    status_code: int = Field(..., ge=100, le=599, description="HTTP response status code")
    response_time_ms: Optional[float] = Field(None, ge=0.0, description="Server response processing latency in milliseconds")
    bytes_sent: Optional[int] = Field(None, ge=0, description="Body bytes transferred in response")
    user_agent: str = Field(..., description="Raw User-Agent header string")


class BotVerificationRequest(BaseModel):
    """Request to verify the authenticity of a search engine bot request."""
    model_config = ConfigDict(extra="forbid")

    ip: str = Field(..., description="Originating client IP address")
    user_agent: str = Field(..., description="Reported User-Agent header string")


class BotVerificationResponse(BaseModel):
    """Authenticity verification result for a search engine crawler."""
    model_config = ConfigDict(extra="forbid")

    is_verified: bool = Field(..., description="True if IP matches official crawler hostname / ASN signatures")
    bot_name: str = Field(..., description="Identified bot family name (e.g. 'Googlebot', 'Bingbot', 'GPTBot')")
    bot_category: BotCategory = Field(..., description="Taxonomy classification of the crawler")
    claimed_bot: Optional[str] = Field(None, description="Bot claimed in User-Agent header")
    reverse_dns_hostname: Optional[str] = Field(None, description="Resolved reverse DNS PTR record or simulated hostname")
    verification_method: str = Field(..., description="Method used for verification (e.g., 'reverse_dns_lookup', 'ip_range_match', 'mock_simulation')")
    notes: str = Field(..., description="Detailed verification explanation and anti-spoofing advice")


class CrawlerLogAnalyzeRequest(BaseModel):
    """Request to parse, classify, and analyze server access logs for bot behavior."""
    model_config = ConfigDict(extra="forbid")

    raw_logs: Optional[List[str]] = Field(None, description="List of raw Nginx/Apache Combined/Common log lines")
    entries: Optional[List[CrawlerLogEntry]] = Field(None, description="Pre-parsed structured log entries")
    format: LogFormatType = Field(LogFormatType.AUTO, description="Log line format syntax")
    verify_reverse_dns: bool = Field(False, description="Whether to simulate or execute reverse DNS spoofing verification")


class BotCrawlMetrics(BaseModel):
    """Aggregated crawl metrics for a specific crawler family."""
    model_config = ConfigDict(extra="forbid")

    bot_name: str = Field(..., description="Bot identifier name")
    bot_category: BotCategory = Field(..., description="Crawler classification category")
    total_requests: int = Field(..., ge=0, description="Total HTTP requests made by this bot")
    unique_urls: int = Field(..., ge=0, description="Distinct URL paths crawled")
    status_distribution: Dict[str, int] = Field(..., description="Status breakdown by class (e.g. {'2xx': 450, '3xx': 20, '4xx': 10, '5xx': 0})")
    average_latency_ms: float = Field(..., ge=0.0, description="Mean server response latency in ms")
    slow_requests_count: int = Field(..., ge=0, description="Number of requests with latency exceeding 1000ms")
    total_bytes: int = Field(..., ge=0, description="Total payload bytes downloaded by bot")


class CrawlerLogAnalyzeResponse(BaseModel):
    """Comprehensive search engine bot crawl behavior and crawl budget audit report."""
    model_config = ConfigDict(extra="forbid")

    crawl_budget_health_score: float = Field(..., ge=0.0, le=100.0, description="Composite score (0-100) reflecting crawl efficiency and waste minimization")
    total_requests_analyzed: int = Field(..., ge=0, description="Total lines/entries analyzed")
    total_bot_requests: int = Field(..., ge=0, description="Total requests identified as originating from bots/scrapers")
    spoofed_requests_count: int = Field(..., ge=0, description="Total requests flagged as spoofed/faked search engine bots")
    crawl_waste_ratio: float = Field(..., ge=0.0, le=1.0, description="Proportion of bot crawl volume wasted on 4xx/5xx errors or redirect chains")
    query_param_url_ratio: float = Field(..., ge=0.0, le=1.0, description="Proportion of crawled URLs containing query parameters")
    bot_metrics: Dict[str, BotCrawlMetrics] = Field(..., description="Per-bot aggregated statistics")
    top_crawled_urls: List[Dict[str, Any]] = Field(..., description="Highest-frequency URL paths crawled by search bots")
    top_wasted_urls: List[Dict[str, Any]] = Field(..., description="URLs generating 4xx/5xx errors or excessive redirects during bot crawls")
    recommendations: List[str] = Field(..., description="Prioritized directives for crawl budget reclamation and bot traffic optimization")
    analyzed_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))


class CrawlerCatalogResponse(BaseModel):
    """Reference directory of recognized bots, scrapers, and recommended robots.txt control policies."""
    model_config = ConfigDict(extra="forbid")

    recognized_bots: Dict[str, Dict[str, Any]] = Field(..., description="Catalog of known bot families, user-agent tokens, categories, and reverse DNS patterns")
    recommended_robots_txt_rules: Dict[str, str] = Field(..., description="Recommended robots.txt syntax blocks for each bot category")


# ==============================================================================
# SERP Volatility, Algorithm Fluctuation & Rank Anomaly Schemas (TASK-092)
# ==============================================================================

class VolatilitySeverity(str, Enum):
    """Macro SERP fluctuation turbulence levels."""
    CALM = "calm"          # 0.0 - 2.9
    MODERATE = "moderate"  # 3.0 - 4.9
    HIGH = "high"          # 5.0 - 7.9
    STORMY = "stormy"      # 8.0 - 10.0


class RankChangeType(str, Enum):
    """Direction and qualitative nature of individual keyword ranking movement."""
    IMPROVED = "improved"
    DECLINED = "declined"
    STABLE = "stable"
    NEW_ENTRANT = "new_entrant"
    LOST_FROM_TOP_100 = "lost_from_top_100"
    AI_DISPLACED = "ai_displaced"


class AnomalyAttribution(str, Enum):
    """Root-cause attribution classification for rank fluctuations."""
    MACRO_ALGORITHMIC_UPDATE = "macro_algorithmic_update"
    SITE_WIDE_TECHNICAL_DROP = "site_wide_technical_drop"
    SERP_LAYOUT_MUTATION = "serp_layout_mutation"
    ISOLATED_PAGE_REGRESSION = "isolated_page_regression"


class KeywordRankSnapshot(BaseModel):
    """Ranking comparison point for a single keyword query and landing page."""
    model_config = ConfigDict(extra="forbid")

    keyword: str = Field(..., description="Target search query keyword")
    url: str = Field(..., description="Ranking landing page URL")
    previous_rank: Optional[int] = Field(None, ge=1, le=100, description="Previous organic SERP position (1-100), or None if unranked")
    current_rank: Optional[int] = Field(None, ge=1, le=100, description="Current organic SERP position (1-100), or None if dropped out")
    ai_overview_present: bool = Field(False, description="Whether Google AI Overview is rendered at the top of the SERP")
    ai_overview_displaced: bool = Field(False, description="Whether landing page was pushed below fold due to AI Overview insertion")
    search_volume: Optional[int] = Field(None, ge=0, description="Monthly keyword search volume")


class RankAnomalyItem(BaseModel):
    """Detailed anomaly diagnostic for an individual keyword rank delta."""
    model_config = ConfigDict(extra="forbid")

    keyword: str = Field(..., description="Target keyword query")
    url: str = Field(..., description="Landing page URL")
    previous_rank: Optional[int] = Field(None, description="Previous position")
    current_rank: Optional[int] = Field(None, description="Current position")
    rank_delta: int = Field(..., description="Numeric position change (positive = improved, negative = declined)")
    z_score: float = Field(..., description="Standard deviation anomaly Z-score relative to sample population")
    change_type: RankChangeType = Field(..., description="Qualitative category of movement")
    attribution: AnomalyAttribution = Field(..., description="Inferred causal root cause")
    severity: VolatilitySeverity = Field(..., description="Impact severity tier")
    description: str = Field(..., description="Diagnostic summary of the rank delta")
    recommended_action: str = Field(..., description="Concrete tactical action to recover or protect rankings")


class SerpVolatilityAnalyzeRequest(BaseModel):
    """Request to compute SERP volatility index and detect rank anomalies across a keyword portfolio."""
    model_config = ConfigDict(extra="forbid")

    domain: str = Field(..., description="Website domain being tracked (e.g. 'example.com')")
    snapshots: List[KeywordRankSnapshot] = Field(default_factory=list, description="List of keyword rank snapshot pairs")
    include_serp_features: bool = Field(True, description="Factor AI Overviews and SERP layout mutations into volatility score")
    z_score_threshold: float = Field(2.0, ge=1.0, le=4.0, description="Outlier sensitivity threshold for Z-score anomaly detection")


class SerpVolatilityAnalyzeResponse(BaseModel):
    """Comprehensive SERP volatility and rank anomaly audit report."""
    model_config = ConfigDict(extra="forbid")

    volatility_score: float = Field(..., ge=0.0, le=10.0, description="Macro SERP turbulence score on 0.0 - 10.0 scale")
    severity: VolatilitySeverity = Field(..., description="Turbulence category band")
    total_keywords_tracked: int = Field(..., ge=0, description="Total keyword queries analyzed")
    improved_count: int = Field(..., ge=0, description="Count of keywords that gained positions")
    declined_count: int = Field(..., ge=0, description="Count of keywords that dropped positions")
    stable_count: int = Field(..., ge=0, description="Count of keywords with zero or minimal shift")
    new_entrants_count: int = Field(..., ge=0, description="Count of keywords freshly entering the top 100")
    lost_count: int = Field(..., ge=0, description="Count of keywords completely falling off the top 100")
    ai_displaced_count: int = Field(..., ge=0, description="Count of keywords pushed down by AI Overview insertions")
    macro_attribution: AnomalyAttribution = Field(..., description="Primary systemic driver of observed ranking movements")
    anomalies: List[RankAnomalyItem] = Field(..., description="Flagged high-magnitude or statistical outlier ranking drops")
    distribution_summary: Dict[str, int] = Field(..., description="Movement distribution buckets (e.g. '+10+', '+4 to +9', 'stable', '-4 to -9', '-10+')")
    recommendations: List[str] = Field(..., description="Strategic recommendations for algorithm recovery and portfolio stabilization")
    analyzed_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))


class SerpVolatilityThresholdsResponse(BaseModel):
    """Reference guide for SERP volatility severity tiers and anomaly detection parameters."""
    model_config = ConfigDict(extra="forbid")

    severity_bands: Dict[str, Dict[str, Any]] = Field(..., description="Score intervals and descriptions for Calm, Moderate, High, and Stormy bands")
    change_classification_rules: Dict[str, str] = Field(..., description="Criteria for classifying rank deltas into qualitative movement types")
    attribution_criteria: Dict[str, str] = Field(..., description="Diagnostic heuristics used to attribute drops to algorithm updates vs site regressions")


# ============================================================================
# TASK-093: Backlink Toxicity, Anchor Diversity & Disavow Generator Schemas
# ============================================================================

class ToxicityRiskLevel(str, Enum):
    """Overall toxicity risk classification of a backlink profile."""
    LOW = "low"
    MODERATE = "moderate"
    HIGH = "high"
    SEVERE = "severe"


class AnchorCategory(str, Enum):
    """Classification of backlink anchor text."""
    BRANDED = "branded"
    EXACT_MATCH = "exact_match"
    PARTIAL_MATCH = "partial_match"
    GENERIC = "generic"
    NAKED_URL = "naked_url"
    EMPTY = "empty"


class ToxicSignalType(str, Enum):
    """Specific spam or manipulative pattern triggering link toxicity."""
    SUSPICIOUS_TLD = "suspicious_tld"
    TOXIC_ANCHOR_PATTERN = "toxic_anchor_pattern"
    HIGH_SPAM_SCORE = "high_spam_score"
    ZERO_AUTHORITY_FARM = "zero_authority_farm"
    COMMERCIAL_OVER_OPTIMIZATION = "commercial_over_optimization"
    SITEWIDE_BLAST = "sitewide_blast"


class BacklinkItem(BaseModel):
    """Single inbound link observation."""
    model_config = ConfigDict(extra="forbid")

    source_url: str = Field(..., description="URL containing the backlink")
    target_url: str = Field(..., description="Target landing page on the monitored website")
    anchor_text: Optional[str] = Field("", description="Anchor text of the link")
    domain_authority: Optional[int] = Field(None, ge=0, le=100, description="Estimated domain authority / rating (0-100)")
    spam_score: Optional[int] = Field(None, ge=0, le=100, description="Third-party link spam score percentage (0-100)")
    is_dofollow: bool = Field(True, description="True if link passes PageRank (no rel=nofollow/sponsored/ugc)")
    rel_attributes: List[str] = Field(default_factory=list, description="HTML rel attributes (e.g. ['nofollow', 'ugc'])")


class ToxicLinkFlag(BaseModel):
    """Details of an inbound backlink flagged for toxicity or manipulative patterns."""
    model_config = ConfigDict(extra="forbid")

    source_url: str = Field(..., description="Source URL where the toxic backlink originates")
    source_domain: str = Field(..., description="Root domain of the toxic backlink")
    anchor_text: str = Field(..., description="Anchor text of the link")
    toxicity_score: float = Field(..., ge=0.0, le=100.0, description="Toxicity index for this specific link (0-100)")
    signals: List[ToxicSignalType] = Field(..., description="Identified toxic patterns triggering the flag")
    recommended_disavow_scope: str = Field("domain", description="'domain' for domain-level disavow rule, 'url' for single page")
    rationale: str = Field(..., description="Human-readable explanation of why this link poses a risk")


class BacklinkAuditRequest(BaseModel):
    """Request to audit backlink profile, evaluate anchor distribution, and detect toxic links."""
    model_config = ConfigDict(extra="forbid")

    domain: str = Field(..., description="Domain being audited (e.g. 'example.com')")
    brand_names: List[str] = Field(default_factory=list, description="Brand variations for classifying branded anchor text")
    target_keywords: List[str] = Field(default_factory=list, description="Target commercial money keywords for detecting over-optimization")
    backlinks: List[BacklinkItem] = Field(default_factory=list, description="List of inbound backlinks to evaluate")
    spam_score_threshold: int = Field(50, ge=10, le=90, description="Spam score threshold above which links are automatically flagged")


class BacklinkAuditResponse(BaseModel):
    """Audit results detailing backlink health, anchor diversity, and flagged toxic links."""
    model_config = ConfigDict(extra="forbid")

    domain: str = Field(..., description="Monitored website domain")
    total_backlinks_analyzed: int = Field(..., ge=0, description="Total number of evaluated backlink items")
    unique_domains_count: int = Field(..., ge=0, description="Count of distinct referring root domains")
    backlink_health_score: float = Field(..., ge=0.0, le=100.0, description="Overall backlink profile health score (0-100, higher is healthier)")
    risk_level: ToxicityRiskLevel = Field(..., description="Categorical risk assessment")
    dofollow_ratio: float = Field(..., ge=0.0, le=1.0, description="Proportion of backlinks that are dofollow")
    anchor_distribution: Dict[str, float] = Field(..., description="Percentage share of each anchor category (branded, exact_match, etc.)")
    exact_match_overoptimized: bool = Field(..., description="True if exact-match commercial anchors exceed healthy tolerance")
    toxic_links_count: int = Field(..., ge=0, description="Count of toxic backlinks detected")
    toxic_links: List[ToxicLinkFlag] = Field(..., description="Granular list of flagged toxic backlinks")
    disavow_candidate_domains: List[str] = Field(..., description="Recommended domains to include in Google Disavow file")
    recommendations: List[str] = Field(..., description="Actionable link building and disavow recommendations")
    analyzed_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))


class DisavowGenerateRequest(BaseModel):
    """Request to generate RFC-compliant Google Search Console disavow.txt file."""
    model_config = ConfigDict(extra="forbid")

    domain: str = Field(..., description="Domain being protected")
    disavow_domains: List[str] = Field(default_factory=list, description="List of root domains to disavow (generates 'domain:example.com')")
    disavow_urls: List[str] = Field(default_factory=list, description="List of specific URLs to disavow")
    comments: Optional[str] = Field(None, description="Optional custom notes or audit rationale to include as header comments")


class DisavowGenerateResponse(BaseModel):
    """Output containing the generated disavow.txt file content."""
    model_config = ConfigDict(extra="forbid")

    domain: str = Field(..., description="Monitored domain")
    filename: str = Field(..., description="Recommended filename (e.g. 'disavow-example.com-20260906.txt')")
    disavow_content: str = Field(..., description="Google Search Console-compliant text content")
    total_rules: int = Field(..., ge=0, description="Total count of disavow directives")
    domain_rules_count: int = Field(..., ge=0, description="Count of domain: directives")
    url_rules_count: int = Field(..., ge=0, description="Count of exact URL directives")
    generated_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))


class BacklinkPatternCatalogResponse(BaseModel):
    """Reference guide for toxic TLDs, spam anchor patterns, and anchor diversity benchmarks."""
    model_config = ConfigDict(extra="forbid")

    high_risk_tlds: List[str] = Field(..., description="Top-level domains strongly correlated with scraper/link farm abuse")
    toxic_anchor_patterns: List[str] = Field(..., description="Keyword patterns indicative of negative SEO, casino, adult, or pharma spam")
    recommended_anchor_ratios: Dict[str, str] = Field(..., description="Industry-standard safe anchor text distribution ranges")
    health_score_bands: Dict[str, str] = Field(..., description="Threshold breakdown for Low, Moderate, High, and Severe toxicity risk")


# ============================================================================
# TASK-094: HTTP Redirect Chain, Canonical Graph & PageRank Leak Schemas
# ============================================================================

class RedirectIssueType(str, Enum):
    """Categorization of HTTP redirect issues, chains, and canonical conflicts."""
    REDIRECT_LOOP = "redirect_loop"
    EXCESSIVE_CHAIN = "excessive_chain"
    TEMPORARY_REDIRECT_LEAK = "temporary_redirect_leak"
    PROTOCOL_DOWNGRADE = "protocol_downgrade"
    BROKEN_REDIRECT = "broken_redirect"
    CANONICAL_MISMATCH = "canonical_mismatch"
    TRAILING_SLASH_INCONSISTENCY = "trailing_slash_inconsistency"


class ServerRuleFormat(str, Enum):
    """Supported server/edge web server redirect syntax formats."""
    NGINX = "nginx"
    APACHE = "apache"
    CLOUDFLARE = "cloudflare"
    NEXTJS = "nextjs"


class RedirectHop(BaseModel):
    """Represents an individual step or hop in an HTTP redirect chain."""
    model_config = ConfigDict(extra="forbid")

    from_url: str = Field(..., description="Source URL that triggered redirect")
    to_url: str = Field(..., description="Target URL specified in Location header")
    status_code: int = Field(301, ge=100, le=599, description="HTTP response status code (e.g. 301, 302, 307, 308)")
    latency_ms: Optional[float] = Field(None, ge=0.0, description="Round-trip latency in milliseconds for this hop")


class RedirectTraceRequest(BaseModel):
    """Request to trace and audit a redirect path with canonical inspection."""
    model_config = ConfigDict(extra="forbid")

    initial_url: str = Field(..., description="The entrypoint URL requested by user or crawler")
    hops: List[RedirectHop] = Field(default_factory=list, description="Sequence of redirect hops recorded")
    final_canonical_url: Optional[str] = Field(None, description="Optional rel='canonical' tag found on destination page")


class RedirectTraceResult(BaseModel):
    """Diagnostic result for an audited redirect hop path."""
    model_config = ConfigDict(extra="forbid")

    initial_url: str = Field(..., description="Entrypoint URL")
    final_url: str = Field(..., description="Final resolved landing URL")
    hop_count: int = Field(..., ge=0, description="Total redirect hops traversed")
    has_loop: bool = Field(False, description="Whether a circular redirect cycle was identified")
    final_status_code: int = Field(..., description="Status code of the terminal landing page")
    issues: List[RedirectIssueType] = Field(default_factory=list, description="Detected redirect anti-patterns")
    issue_descriptions: List[str] = Field(default_factory=list, description="Human-readable explanations of issues")
    estimated_equity_loss_pct: float = Field(..., ge=0.0, le=100.0, description="Estimated percentage of PageRank / link equity dissipated")
    direct_redirect_target: Optional[str] = Field(None, description="Recommended 1-hop direct target to replace multi-hop chain")
    canonical_aligned: bool = Field(True, description="Whether destination URL matches its rel='canonical' reference")
    total_latency_ms: float = Field(0.0, ge=0.0, description="Cumulative latency across all redirect hops")


class RedirectBatchAuditRequest(BaseModel):
    """Request to audit a batch of redirect paths."""
    model_config = ConfigDict(extra="forbid")

    traces: List[RedirectTraceRequest] = Field(default_factory=list, description="List of URL redirect traces to audit")


class RedirectBatchAuditResponse(BaseModel):
    """Comprehensive summary of redirect chain health and equity preservation."""
    model_config = ConfigDict(extra="forbid")

    total_traces: int = Field(..., ge=0, description="Total redirect sequences audited")
    clean_count: int = Field(..., ge=0, description="Count of clean 0-hop or single 301 redirects")
    chained_count: int = Field(..., ge=0, description="Count of multi-hop (>1 hop) redirect chains")
    loop_count: int = Field(..., ge=0, description="Count of circular redirect loops detected")
    broken_count: int = Field(..., ge=0, description="Count of redirects terminating in 4xx or 5xx")
    overall_health_score: float = Field(..., ge=0.0, le=100.0, description="Overall health score (0-100)")
    average_equity_preservation_pct: float = Field(..., ge=0.0, le=100.0, description="Average PageRank preservation percentage")
    trace_results: List[RedirectTraceResult] = Field(default_factory=list, description="Detailed trace outcomes")
    recommendations: List[str] = Field(default_factory=list, description="Actionable server configuration and consolidation advice")
    audited_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))


class RedirectPair(BaseModel):
    """A pair mapping source path/URL to direct destination path/URL."""
    model_config = ConfigDict(extra="forbid")

    source: str = Field(..., description="Old source path or URL (e.g. '/old-page' or 'https://example.com/old')")
    target: str = Field(..., description="Target destination path or URL (e.g. '/new-page' or 'https://example.com/new')")


class RedirectRuleGenerateRequest(BaseModel):
    """Request to generate server configuration rules for direct 1-hop redirection."""
    model_config = ConfigDict(extra="forbid")

    redirect_pairs: List[RedirectPair] = Field(default_factory=list, description="List of direct redirection mappings")
    format: ServerRuleFormat = Field(default=ServerRuleFormat.NGINX, description="Server configuration format")
    status_code: int = Field(301, description="HTTP redirect status code (default 301 permanent)")


class RedirectRuleGenerateResponse(BaseModel):
    """Output containing generated configuration rules and file metadata."""
    model_config = ConfigDict(extra="forbid")

    format: ServerRuleFormat = Field(..., description="Format generated")
    status_code: int = Field(..., description="HTTP status code applied")
    rule_count: int = Field(..., ge=0, description="Total rules generated")
    configuration_content: str = Field(..., description="Generated configuration directives")
    file_extension: str = Field(..., description="Standard configuration filename or extension")
    generated_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))


class RedirectStandardsCatalogResponse(BaseModel):
    """Reference guide for HTTP redirect status codes, PageRank preservation, and crawler limits."""
    model_config = ConfigDict(extra="forbid")

    status_code_reference: Dict[str, str] = Field(..., description="Descriptions of 301, 302, 303, 307, 308, 410, etc.")
    pagerank_preservation_guidelines: Dict[str, str] = Field(..., description="Google guidelines on link equity pass-through")
    server_syntax_templates: Dict[str, str] = Field(..., description="Example configuration syntax across web servers")
    crawler_limits: Dict[str, str] = Field(..., description="Search engine crawl budget and redirect depth limits")


# ============================================================================
# TASK-095: Robots Exclusion Protocol (REP), X-Robots-Tag & Directive Conflict
# ============================================================================


class RepConflictType(str, Enum):
    """Categories of Robots Exclusion Protocol and indexing directive conflicts."""
    DISALLOWED_AND_NOINDEX = "disallowed_and_noindex"
    SITEMAP_WITH_NOINDEX = "sitemap_with_noindex"
    HEADER_HTML_CONFLICT = "header_html_conflict"
    USER_AGENT_CONFLICT = "user_agent_conflict"
    CONTRADICTORY_DIRECTIVES = "contradictory_directives"
    DISCOVER_INELIGIBLE = "discover_ineligible"
    SNIPPET_SUPPRESSION = "snippet_suppression"
    MALFORMED_DIRECTIVE = "malformed_directive"


class RepRuleFormat(str, Enum):
    """Supported output formats for robots directives."""
    HTML = "html"
    NGINX = "nginx"
    APACHE = "apache"
    NEXTJS = "nextjs"


class RobotsDirectiveSet(BaseModel):
    """Normalized representation of parsed robots directives."""
    model_config = ConfigDict(extra="forbid")

    raw_content: Optional[str] = Field(None, description="Raw input directive string")
    index: Optional[bool] = Field(None, description="True for index, False for noindex, None if unset")
    follow: Optional[bool] = Field(None, description="True for follow, False for nofollow, None if unset")
    noarchive: bool = Field(False, description="Prevents cached copy in SERP")
    nosnippet: bool = Field(False, description="Completely suppresses text snippet preview")
    noimageindex: bool = Field(False, description="Prevents page images from appearing in Google Images")
    notranslate: bool = Field(False, description="Prevents translation offering in search")
    max_snippet: Optional[int] = Field(None, description="Character limit for text snippet (-1 unlimited, 0 none)")
    max_image_preview: Optional[str] = Field(None, description="none, standard, or large")
    max_video_preview: Optional[int] = Field(None, description="Video preview max duration in seconds (-1 unlimited)")
    unavailable_after: Optional[str] = Field(None, description="RFC 850 timestamp after which page is de-indexed")


class RepAuditRequest(BaseModel):
    """Request to audit indexing directives and REP conflicts for a URL."""
    model_config = ConfigDict(extra="forbid")

    url: str = Field(..., description="Target URL being audited")
    html_meta_robots: Optional[str] = Field(None, description="Content of <meta name='robots' content='...'>")
    html_meta_googlebot: Optional[str] = Field(None, description="Content of <meta name='googlebot' content='...'>")
    x_robots_tag_headers: Optional[List[str]] = Field(None, description="HTTP X-Robots-Tag headers received")
    is_disallowed_in_robots_txt: bool = Field(False, description="Whether URL path matches a Disallow in robots.txt")
    is_in_sitemap: bool = Field(False, description="Whether URL is listed in an active XML sitemap")


class RepAuditResult(BaseModel):
    """Comprehensive diagnostic verdict and conflict audit for a URL."""
    model_config = ConfigDict(extra="forbid")

    url: str = Field(..., description="Target URL")
    is_indexable: bool = Field(..., description="Final indexability verdict")
    is_followable: bool = Field(..., description="Final link followability verdict")
    is_discover_eligible: bool = Field(..., description="True if configured with max-image-preview:large for Discover")
    is_snippet_allowed: bool = Field(..., description="True if text snippets are permitted in search results")
    effective_directives: Dict[str, Any] = Field(..., description="Consolidated effective directive dictionary")
    conflicts_detected: List[RepConflictType] = Field(default_factory=list, description="Conflict categories identified")
    conflict_details: List[str] = Field(default_factory=list, description="Explanatory issue notes")
    rep_health_score: float = Field(..., ge=0.0, le=100.0, description="Health score (0-100)")
    recommended_html_tag: str = Field(..., description="Optimized, unambiguous HTML meta robots tag")
    recommended_http_header: str = Field(..., description="Optimized X-Robots-Tag HTTP header")
    recommendations: List[str] = Field(default_factory=list, description="Prioritized remediation steps")


class RepBatchAuditRequest(BaseModel):
    """Batch request to audit multiple URLs for indexing conflicts."""
    model_config = ConfigDict(extra="forbid")

    pages: List[RepAuditRequest] = Field(..., description="List of URL audit definitions")


class RepBatchAuditResponse(BaseModel):
    """Aggregated batch audit response across multiple pages."""
    model_config = ConfigDict(extra="forbid")

    total_pages: int = Field(..., ge=0, description="Total audited pages")
    indexable_count: int = Field(..., ge=0, description="Count of indexable pages")
    noindex_count: int = Field(..., ge=0, description="Count of noindexed pages")
    conflict_count: int = Field(..., ge=0, description="Count of pages exhibiting REP conflicts")
    discover_ready_count: int = Field(..., ge=0, description="Count of pages with Google Discover large image preview")
    overall_health_score: float = Field(..., ge=0.0, le=100.0, description="Aggregate health score across batch")
    results: List[RepAuditResult] = Field(..., description="Individual diagnostic results")
    systemic_recommendations: List[str] = Field(default_factory=list, description="Macro architectural recommendations")
    audited_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))


class RepRuleGenerateRequest(BaseModel):
    """Input parameters to generate standardized robots directive code."""
    model_config = ConfigDict(extra="forbid")

    index: bool = Field(True, description="Allow search engines to index this page")
    follow: bool = Field(True, description="Allow search engines to crawl outbound links")
    enable_discover: bool = Field(True, description="Include max-image-preview:large for Google Discover")
    allow_snippets: bool = Field(True, description="Allow rich text snippets in search results")
    max_snippet: int = Field(-1, description="Max snippet length (-1 unlimited)")
    max_video_preview: int = Field(-1, description="Max video preview seconds (-1 unlimited)")
    noarchive: bool = Field(False, description="Disallow cached archive links")
    format: RepRuleFormat = Field(RepRuleFormat.HTML, description="Target syntax format")


class RepRuleGenerateResponse(BaseModel):
    """Generated robots exclusion code snippet."""
    model_config = ConfigDict(extra="forbid")

    format: RepRuleFormat = Field(..., description="Target format generated")
    code_snippet: str = Field(..., description="Generated code directive")
    directive_summary: Dict[str, Any] = Field(..., description="Summary of applied settings")
    generated_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))


class RepStandardsCatalogResponse(BaseModel):
    """Reference guide on standard and extended robots directives, precedence rules, and traps."""
    model_config = ConfigDict(extra="forbid")

    standard_directives: Dict[str, str] = Field(..., description="RFC 9309 and standard REP directives")
    extended_google_directives: Dict[str, str] = Field(..., description="Google/Bing extended parameters")
    common_traps_and_pitfalls: Dict[str, str] = Field(..., description="Frequent enterprise SEO indexing blunders")
    precedence_rules: Dict[str, str] = Field(..., description="Hierarchy rules between headers, HTML, and robots.txt")


# ============================================================================
# TASK-091: Faceted Navigation & Query Parameter Canonicalization Schemas
# ============================================================================

class ParamCategory(str, Enum):
    TRACKING = "tracking"
    SESSION = "session"
    SORTING = "sorting"
    PAGINATION = "pagination"
    FILTER = "filter"
    UNKNOWN = "unknown"


class ParamAction(str, Enum):
    STRIP = "strip"
    CANONICALIZE_TO_BASE = "canonicalize_to_base"
    PRESERVE = "preserve"
    NOINDEX = "noindex"


class ParamClassification(BaseModel):
    model_config = ConfigDict(extra="forbid")

    param: str = Field(..., description="Query parameter key")
    value: str = Field(..., description="Query parameter value in input")
    category: ParamCategory = Field(..., description="Detected category")
    action: ParamAction = Field(..., description="Recommended action for canonicalization and crawling")
    reason: str = Field(..., description="Explanation for policy action")


class UrlCanonicalizeRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    url: str = Field(..., min_length=1, description="Absolute or relative HTTP/HTTPS URL to evaluate and canonicalize")
    allowed_indexable_facets: Optional[List[str]] = Field(
        default=None,
        description="List of specific facet keys permitted to be indexed (e.g. ['category', 'brand'])"
    )
    max_indexable_facets: int = Field(
        1, ge=0, le=5,
        description="Maximum number of active facet filters before page is deemed combinatorial and noindexed"
    )
    default_param_values: Optional[Dict[str, str]] = Field(
        default=None,
        description="Default query parameter values that represent baseline view (e.g. {'page': '1', 'sort': 'default'})"
    )


class UrlCanonicalizeResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    original_url: str = Field(..., description="Normalized input URL")
    canonical_url: str = Field(..., description="Computed definitive canonical URL")
    is_self_canonical: bool = Field(..., description="Whether canonical URL is identical to original URL")
    is_indexable: bool = Field(..., description="Whether this URL variant should be indexable")
    robots_directive: str = Field(..., description="Robots meta directive: 'index, follow' or 'noindex, follow'")
    canonical_html_tag: str = Field(..., description="HTML <link rel='canonical' href='...' /> tag")
    canonical_header: str = Field(..., description="HTTP Link header snippet")
    classified_params: List[ParamClassification] = Field(default_factory=list, description="Classifications for all detected query parameters")
    stripped_params: List[str] = Field(default_factory=list, description="Query parameter keys stripped from canonical target")
    preserved_params: List[str] = Field(default_factory=list, description="Query parameter keys retained in canonical target")
    remediation_notes: List[str] = Field(default_factory=list, description="Actionable architectural guidance notes")
    evaluated_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))


class DuplicateCanonicalGroup(BaseModel):
    model_config = ConfigDict(extra="forbid")

    canonical_url: str = Field(..., description="Canonical URL target")
    variant_count: int = Field(..., ge=1, description="Number of duplicate URL variants pointing to this canonical target")
    variant_urls: List[str] = Field(..., description="List of URL variants")
    waste_percentage: float = Field(..., ge=0.0, le=100.0, description="Percentage of cluster waste caused by this group")


class FacetedClusterAnalysisRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    urls: List[str] = Field(..., min_length=1, max_length=2000, description="List of URLs to analyze for crawl budget waste and combinatorial traps")
    allowed_indexable_facets: Optional[List[str]] = Field(default=None, description="Allowed indexable facet keys")
    max_indexable_facets: int = Field(1, ge=0, le=5, description="Max indexable facet filters")


class FacetedClusterAnalysisResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    total_urls: int = Field(..., ge=0, description="Total input URLs analyzed")
    unique_canonicals: int = Field(..., ge=0, description="Count of distinct canonical target pages")
    duplicate_urls_count: int = Field(..., ge=0, description="Count of redundant/variant URLs that collapse into another canonical")
    crawl_budget_waste_ratio: float = Field(..., ge=0.0, le=1.0, description="Ratio of redundant URLs to total URLs (0.0 = perfect, 1.0 = total waste)")
    crawl_risk_level: str = Field(..., description="Crawl budget risk level: 'low', 'moderate', 'high', 'critical'")
    duplicate_clusters: List[DuplicateCanonicalGroup] = Field(default_factory=list, description="Top duplicate clusters ranked by waste")
    suggested_robots_disallow: List[str] = Field(default_factory=list, description="Recommended robots.txt Disallow directives to preserve crawl budget")
    recommendations: List[str] = Field(default_factory=list, description="Architectural recommendations for faceted navigation")
    analyzed_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))


class CanonicalPolicyCatalogResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    tracking_parameters: List[str] = Field(..., description="Recognized tracking and attribution query parameters")
    session_parameters: List[str] = Field(..., description="Recognized session state parameters")
    sorting_parameters: List[str] = Field(..., description="Recognized sort and ordering parameters")
    pagination_parameters: List[str] = Field(..., description="Recognized pagination parameters")
    default_rules: Dict[str, str] = Field(..., description="Standard handling rules per parameter category")
    best_practices: List[str] = Field(..., description="Google/Bing crawling and canonicalization best practices")


# ==============================================================================
# Multi-Region CDN Edge Caching & Security Header Schemas (TASK-097)
# ==============================================================================

class CdnResourceType(str, Enum):
    """Classification of web resources for edge caching policies."""
    HTML = "html"
    STATIC_ASSET = "static_asset"
    MEDIA = "media"
    API = "api"


class CdnIssueSeverity(str, Enum):
    """Severity of CDN or header configuration issues."""
    INFO = "info"
    WARNING = "warning"
    CRITICAL = "critical"


class CdnIssue(BaseModel):
    """Detailed diagnosis of a caching or security header issue."""
    model_config = ConfigDict(extra="forbid")

    code: str = Field(..., description="Unique issue code identifier")
    severity: CdnIssueSeverity = Field(..., description="Severity classification")
    message: str = Field(..., description="Human-readable description of the problem")
    recommendation: str = Field(..., description="Actionable fix directive")


class CacheControlDirectives(BaseModel):
    """Decomposed Cache-Control directives and TTL values."""
    model_config = ConfigDict(extra="forbid")

    raw_value: Optional[str] = Field(None, description="Original Cache-Control header string")
    is_public: bool = Field(False, description="Whether cacheable by public CDN edge caches")
    is_private: bool = Field(False, description="Whether restricted to end-user browser only")
    no_cache: bool = Field(False, description="Whether revalidation is forced prior to serving")
    no_store: bool = Field(False, description="Whether caching is strictly prohibited everywhere")
    must_revalidate: bool = Field(False, description="Whether stale cache usage is forbidden upon expiry")
    immutable: bool = Field(False, description="Whether response body never mutates (permanent cache)")
    max_age: Optional[int] = Field(None, ge=0, description="Browser client TTL in seconds")
    s_maxage: Optional[int] = Field(None, ge=0, description="Shared CDN edge cache TTL in seconds")
    stale_while_revalidate: Optional[int] = Field(None, ge=0, description="Grace period to serve stale while revalidating asynchronously in seconds")
    stale_if_error: Optional[int] = Field(None, ge=0, description="Grace period to serve stale if origin returns 5xx error in seconds")


class ConditionalRequestAudit(BaseModel):
    """Audit of conditional request validation headers (ETag / Last-Modified)."""
    model_config = ConfigDict(extra="forbid")

    etag: Optional[str] = Field(None, description="ETag entity validator token")
    is_weak_etag: bool = Field(False, description="Whether ETag is weak (prefixed with W/)")
    last_modified: Optional[str] = Field(None, description="Last-Modified timestamp string")
    supports_304_revalidation: bool = Field(..., description="Whether bot crawlers can use 304 Not Modified to save crawl budget")


class SecurityHeaderAudit(BaseModel):
    """Evaluation of essential HTTP security and trust headers."""
    model_config = ConfigDict(extra="forbid")

    hsts_present: bool = Field(..., description="Whether Strict-Transport-Security is configured")
    hsts_max_age: Optional[int] = Field(None, description="HSTS max-age duration in seconds")
    hsts_includes_subdomains: bool = Field(False, description="Whether HSTS applies to all subdomains")
    hsts_preload: bool = Field(False, description="Whether HSTS preload directive is declared")
    nosniff_present: bool = Field(..., description="Whether X-Content-Type-Options: nosniff is set")
    x_frame_options: Optional[str] = Field(None, description="X-Frame-Options directive (DENY or SAMEORIGIN)")
    referrer_policy: Optional[str] = Field(None, description="Referrer-Policy directive")
    csp_present: bool = Field(..., description="Whether Content-Security-Policy header is configured")
    security_score: float = Field(..., ge=0.0, le=100.0, description="Security header compliance score (0-100)")


class CdnAuditRequest(BaseModel):
    """Request to audit HTTP caching, conditional validation, and security headers."""
    model_config = ConfigDict(extra="forbid")

    url: str = Field(..., description="Target URL being audited")
    resource_type: CdnResourceType = Field(CdnResourceType.HTML, description="Type of web resource")
    headers: Dict[str, str] = Field(..., description="Dictionary of HTTP response headers to evaluate")
    status_code: int = Field(200, ge=100, le=599, description="HTTP response status code")


class CdnAuditResponse(BaseModel):
    """Comprehensive CDN edge caching, crawl efficiency, and header security report."""
    model_config = ConfigDict(extra="forbid")

    url: str = Field(..., description="Audited URL")
    resource_type: CdnResourceType = Field(..., description="Classified resource type")
    cache_directives: CacheControlDirectives = Field(..., description="Decomposed Cache-Control directives")
    conditional_audit: ConditionalRequestAudit = Field(..., description="Validation token inspection")
    security_audit: SecurityHeaderAudit = Field(..., description="Security header compliance audit")
    vary_headers: List[str] = Field(default_factory=list, description="Extracted Vary header tokens")
    cache_health_score: float = Field(..., ge=0.0, le=100.0, description="Caching and crawl efficiency score (0-100)")
    security_header_score: float = Field(..., ge=0.0, le=100.0, description="Security header compliance score (0-100)")
    composite_score: float = Field(..., ge=0.0, le=100.0, description="Weighted composite score (0-100)")
    issues: List[CdnIssue] = Field(default_factory=list, description="Identified issues and traps")
    recommendations: List[str] = Field(default_factory=list, description="Prioritized remediation directives")
    analyzed_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))


class CdnBatchItemRequest(BaseModel):
    """Individual item in a batch CDN audit request."""
    model_config = ConfigDict(extra="forbid")

    url: str = Field(..., description="Resource URL")
    resource_type: CdnResourceType = Field(CdnResourceType.HTML, description="Type of resource")
    headers: Dict[str, str] = Field(..., description="HTTP response headers")
    status_code: int = Field(200, ge=100, le=599, description="HTTP status code")


class CdnBatchAuditRequest(BaseModel):
    """Request to batch audit multiple site resources for edge caching health."""
    model_config = ConfigDict(extra="forbid")

    items: List[CdnBatchItemRequest] = Field(..., min_length=1, max_length=100, description="Batch of resources to audit")


class CdnBatchAuditResponse(BaseModel):
    """Aggregated batch audit report for site CDN and edge caching architecture."""
    model_config = ConfigDict(extra="forbid")

    total_resources_audited: int = Field(..., ge=0, description="Total resources evaluated")
    average_cache_score: float = Field(..., ge=0.0, le=100.0, description="Mean caching score")
    average_security_score: float = Field(..., ge=0.0, le=100.0, description="Mean security score")
    average_composite_score: float = Field(..., ge=0.0, le=100.0, description="Overall cluster CDN rating")
    caching_efficiency_rating: str = Field(..., description="Qualitative rating: 'poor', 'suboptimal', 'good', 'excellent'")
    critical_issues_count: int = Field(..., ge=0, description="Total critical issues detected")
    results: List[CdnAuditResponse] = Field(..., description="Per-resource audit results")
    systemic_recommendations: List[str] = Field(default_factory=list, description="Cluster-wide optimization directives")
    analyzed_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))


class CdnRuleGenerateRequest(BaseModel):
    """Request to generate server and CDN edge cache configuration snippets."""
    model_config = ConfigDict(extra="forbid")

    resource_type: CdnResourceType = Field(..., description="Target resource type")
    max_age: int = Field(..., ge=0, description="Client browser TTL in seconds")
    s_maxage: Optional[int] = Field(None, ge=0, description="Shared edge CDN TTL in seconds")
    stale_while_revalidate: Optional[int] = Field(None, ge=0, description="Stale-while-revalidate duration in seconds")
    stale_if_error: Optional[int] = Field(None, ge=0, description="Stale-if-error duration in seconds")
    immutable: bool = Field(False, description="Declare immutable asset cache")
    is_public: bool = Field(True, description="Public vs private cache directive")
    enable_hsts: bool = Field(True, description="Include Strict-Transport-Security header")
    enable_nosniff: bool = Field(True, description="Include X-Content-Type-Options: nosniff")
    referrer_policy: str = Field("strict-origin-when-cross-origin", description="Referrer-Policy value")


class CdnRuleGenerateResponse(BaseModel):
    """Production-ready configuration blocks for major web servers and edge CDNs."""
    model_config = ConfigDict(extra="forbid")

    nginx_config: str = Field(..., description="Nginx server block directives")
    apache_htaccess: str = Field(..., description="Apache .htaccess directives")
    cloudflare_headers: str = Field(..., description="Cloudflare _headers file format")
    nextjs_headers_config: str = Field(..., description="Next.js next.config.js async headers snippet")


class CdnStandardsCatalogResponse(BaseModel):
    """Authoritative standards catalog for CDN edge caching and security headers."""
    model_config = ConfigDict(extra="forbid")

    optimal_ttls: Dict[str, Dict[str, Any]] = Field(..., description="Recommended TTL matrix by resource type")
    conditional_headers_guide: Dict[str, str] = Field(..., description="Best practices for ETag, Last-Modified, and 304 caching")
    security_headers_standards: Dict[str, Dict[str, Any]] = Field(..., description="Baseline security headers specification")
    anti_patterns_guide: List[Dict[str, str]] = Field(..., description="Common CDN caching mistakes and remediation steps")


# ==============================================================================
# Mobile-First Indexing & Responsive Web Design Parity Schemas (TASK-098)
# ==============================================================================

class MobileIssueSeverity(str, Enum):
    """Severity tier for mobile-first indexing and usability defects."""
    INFO = "info"
    WARNING = "warning"
    CRITICAL = "critical"


class MobileIssue(BaseModel):
    """Detailed defect or optimization recommendation for mobile indexing."""
    model_config = ConfigDict(extra="forbid")

    code: str = Field(..., description="Issue code, e.g. 'VIEWPORT_MISSING', 'TOUCH_TARGET_TOO_SMALL'")
    severity: MobileIssueSeverity = Field(..., description="Issue severity: info, warning, critical")
    title: str = Field(..., description="Human-readable summary of the defect")
    description: str = Field(..., description="Detailed architectural and SEO impact")
    recommendation: str = Field(..., description="Exact technical remediation step")


class ViewportMeta(BaseModel):
    """Parsed and validated HTML <meta name="viewport"> structure."""
    model_config = ConfigDict(extra="forbid")

    raw_content: Optional[str] = Field(None, description="Raw content attribute string")
    has_viewport_tag: bool = Field(False, description="Whether a viewport meta tag was located")
    width: Optional[str] = Field(None, description="width directive (e.g. 'device-width' or '1024')")
    initial_scale: Optional[float] = Field(None, description="initial-scale directive")
    maximum_scale: Optional[float] = Field(None, description="maximum-scale directive")
    minimum_scale: Optional[float] = Field(None, description="minimum-scale directive")
    user_scalable: Optional[bool] = Field(None, description="user-scalable directive (True=yes, False=no)")
    viewport_fit: Optional[str] = Field(None, description="viewport-fit directive (e.g. 'cover', 'auto')")
    is_compliant: bool = Field(False, description="Meets Google Mobile-First Indexing standards")


class MobileUsabilityAudit(BaseModel):
    """Audit of mobile HTML rendering, touch ergonomics, and layout behavior."""
    model_config = ConfigDict(extra="forbid")

    viewport: ViewportMeta = Field(..., description="Viewport configuration audit")
    usability_score: float = Field(..., ge=0.0, le=100.0, description="Mobile usability health score (0-100)")
    small_touch_targets_count: int = Field(0, ge=0, description="Interactive elements smaller than 48x48px")
    touch_target_details: List[Dict[str, Any]] = Field(default_factory=list, description="Samples of undersized touch targets")
    intrusive_interstitials_count: int = Field(0, ge=0, description="Full-screen overlays or intrusive modal popups")
    unresponsive_tables_count: int = Field(0, ge=0, description="Tables lacking responsive overflow scrolling")
    responsive_images_ratio: float = Field(1.0, ge=0.0, le=1.0, description="Ratio of images with srcset or <picture>")
    issues: List[MobileIssue] = Field(default_factory=list, description="Discovered mobile usability defects")


class MobileParityAudit(BaseModel):
    """Differential audit comparing desktop and mobile viewport versions."""
    model_config = ConfigDict(extra="forbid")

    parity_score: float = Field(..., ge=0.0, le=100.0, description="Desktop-to-mobile equivalence score (0-100)")
    desktop_word_count: int = Field(..., ge=0, description="Word count extracted from desktop HTML")
    mobile_word_count: int = Field(..., ge=0, description="Word count extracted from mobile HTML")
    content_parity_ratio: float = Field(..., ge=0.0, description="mobile_word_count / desktop_word_count")
    desktop_headings_count: int = Field(..., ge=0, description="Total headings (H1-H6) in desktop HTML")
    mobile_headings_count: int = Field(..., ge=0, description="Total headings (H1-H6) in mobile HTML")
    desktop_schemas_count: int = Field(..., ge=0, description="JSON-LD structured data blocks in desktop HTML")
    mobile_schemas_count: int = Field(..., ge=0, description="JSON-LD structured data blocks in mobile HTML")
    desktop_links_count: int = Field(..., ge=0, description="Internal hyperlinks in desktop HTML")
    mobile_links_count: int = Field(..., ge=0, description="Internal hyperlinks in mobile HTML")
    metadata_parity: Dict[str, bool] = Field(..., description="Parity flags for title, meta_desc, robots, canonical")
    issues: List[MobileIssue] = Field(default_factory=list, description="Discovered parity violations")


class MobileAuditRequest(BaseModel):
    """Request to audit mobile HTML and optional desktop comparison."""
    model_config = ConfigDict(extra="forbid")

    html: str = Field(..., min_length=1, description="Mobile HTML string to evaluate")
    url: Optional[str] = Field(None, description="Target page URL")
    desktop_html: Optional[str] = Field(None, description="Optional desktop HTML string for parity audit")


class MobileAuditResponse(BaseModel):
    """Comprehensive mobile-first indexing and parity evaluation response."""
    model_config = ConfigDict(extra="forbid")

    url: Optional[str] = Field(None, description="Target page URL")
    usability: MobileUsabilityAudit = Field(..., description="Mobile usability assessment")
    parity: Optional[MobileParityAudit] = Field(None, description="Parity analysis if desktop HTML provided")
    composite_score: float = Field(..., ge=0.0, le=100.0, description="Overall Mobile-First Indexing Score (0-100)")
    mobile_ready: bool = Field(..., description="Whether page meets Google Mobile-First Indexing requirements")
    all_issues: List[MobileIssue] = Field(default_factory=list, description="Consolidated issue registry")
    summary_recommendations: List[str] = Field(default_factory=list, description="Prioritized remediation steps")
    audited_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))


class MobileParityRequest(BaseModel):
    """Request for explicit desktop vs mobile parity comparison."""
    model_config = ConfigDict(extra="forbid")

    desktop_html: str = Field(..., min_length=1, description="Desktop version HTML")
    mobile_html: str = Field(..., min_length=1, description="Mobile version HTML")
    url: Optional[str] = Field(None, description="Target page URL")


class MobileParityResponse(BaseModel):
    """Response containing parity audit, differences, and recommendations."""
    model_config = ConfigDict(extra="forbid")

    url: Optional[str] = Field(None, description="Target page URL")
    parity: MobileParityAudit = Field(..., description="Detailed parity comparison")
    issues: List[MobileIssue] = Field(default_factory=list, description="Parity issues found")
    recommendations: List[str] = Field(default_factory=list, description="Actionable recommendations")
    audited_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))


class MobileFixRequest(BaseModel):
    """Request for production-ready viewport and mobile CSS remediations."""
    model_config = ConfigDict(extra="forbid")

    include_viewport: bool = Field(True, description="Generate standard viewport meta tag")
    include_touch_targets: bool = Field(True, description="Generate 48px touch target CSS utility rules")
    include_responsive_tables: bool = Field(True, description="Generate responsive table overflow CSS")
    include_responsive_media: bool = Field(True, description="Generate responsive fluid media CSS rules")


class MobileFixResponse(BaseModel):
    """Production-ready HTML tags and CSS snippets for mobile readiness."""
    model_config = ConfigDict(extra="forbid")

    viewport_html_tag: str = Field(..., description="Canonical HTML <meta name='viewport'> element")
    css_rules: str = Field(..., description="Responsive CSS stylesheets and utility classes")
    html_wrapper_example: str = Field(..., description="Sample markup showing table wrappers and touch targets")


class MobileStandardsResponse(BaseModel):
    """Authoritative reference standards for Google Mobile-First Indexing and WCAG."""
    model_config = ConfigDict(extra="forbid")

    viewport_standards: Dict[str, Any] = Field(..., description="Viewport directives and compliant configurations")
    touch_target_benchmarks: Dict[str, Any] = Field(..., description="Touch target sizes, spacing, and guidelines")
    parity_checklist: List[str] = Field(..., description="Key parity requirements for Mobile-First Indexing")
    anti_patterns_guide: List[Dict[str, str]] = Field(..., description="Common mobile SEO anti-patterns and remedies")


# =============================================================================
# TASK-099: Edge / CDN Dynamic Prerendering & Anti-Cloaking Crawler Routing Schemas
# =============================================================================

class CrawlerCategory(str, Enum):
    """Classification of web crawlers and user agents."""
    SEARCH_ENGINE = "search_engine"
    AI_CRAWLER = "ai_crawler"
    SOCIAL_PREVIEW = "social_preview"
    SEO_AUDIT = "seo_audit"
    BROWSER = "browser"
    UNKNOWN_BOT = "unknown_bot"


class EdgePlatform(str, Enum):
    """Supported Edge and CDN compute platforms."""
    CLOUDFLARE_WORKERS = "cloudflare_workers"
    FASTLY_VCL = "fastly_vcl"
    NGINX = "nginx"
    APACHE = "apache"
    NEXTJS_MIDDLEWARE = "nextjs_middleware"


class CloakingRiskBand(str, Enum):
    """Google Anti-Cloaking risk classifications."""
    SAFE = "safe"
    LOW = "low"
    MODERATE = "moderate"
    HIGH = "high"
    CRITICAL = "critical"


class PrerenderAction(str, Enum):
    """Edge routing action decision."""
    PRERENDER = "prerender"
    PASS_THROUGH = "pass_through"
    BLOCK = "block"
    CACHE_HIT = "cache_hit"


class BotDetectionRequest(BaseModel):
    """Request to identify and categorize a user agent."""
    model_config = ConfigDict(extra="forbid")

    user_agent: str = Field(..., description="Raw User-Agent string from HTTP request header")


class BotDetectionResponse(BaseModel):
    """Classification details for detected user agent."""
    model_config = ConfigDict(extra="forbid")

    user_agent: str = Field(..., description="Processed User-Agent string")
    is_bot: bool = Field(..., description="Whether the user-agent is an automated bot/crawler")
    bot_name: Optional[str] = Field(None, description="Identified bot identifier (e.g., Googlebot, GPTBot)")
    category: CrawlerCategory = Field(..., description="Crawler category classification")
    should_prerender: bool = Field(..., description="Whether this bot warrants dynamic HTML snapshot prerendering")
    confidence: float = Field(..., ge=0.0, le=1.0, description="Confidence score of classification")
    details: str = Field(..., description="Explanation of classification rationale")


class PrerenderDecisionRequest(BaseModel):
    """Request to evaluate edge routing decision for an incoming request."""
    model_config = ConfigDict(extra="forbid")

    url: str = Field(..., description="Full target URL requested")
    user_agent: str = Field(..., description="Incoming HTTP User-Agent header")
    headers: Dict[str, str] = Field(default_factory=dict, description="Incoming HTTP headers map")
    prerender_service_url: str = Field("https://service.prerender.io", description="Base URL of dynamic prerender service")
    prerender_token: Optional[str] = Field(None, description="Optional authentication token for prerender service")
    cache_ttl_seconds: int = Field(86400, ge=0, le=2592000, description="Recommended CDN edge cache TTL in seconds")


class PrerenderDecisionResponse(BaseModel):
    """Edge routing resolution decision."""
    model_config = ConfigDict(extra="forbid")

    action: PrerenderAction = Field(..., description="Routing action to take at the edge")
    target_url: str = Field(..., description="Original URL requested")
    forward_url: Optional[str] = Field(None, description="Upstream destination URL if prerendering")
    headers_to_add: Dict[str, str] = Field(default_factory=dict, description="Headers to inject when proxying upstream")
    cache_ttl: int = Field(..., ge=0, description="Recommended CDN cache TTL for this response")
    reasons: List[str] = Field(..., description="Deterministic decision path explanations")
    is_loop_prevented: bool = Field(False, description="Whether an infinite prerender proxy loop was intercepted")


class CloakingViolation(BaseModel):
    """Specific anti-cloaking discrepancy or violation."""
    model_config = ConfigDict(extra="forbid")

    severity: str = Field(..., description="Severity level: info, warning, critical")
    category: str = Field(..., description="Violation category (e.g., canonical_mismatch, text_discrepancy)")
    message: str = Field(..., description="Detailed description of the discrepancy")
    recommendation: str = Field(..., description="Remediation guidance to ensure Google compliance")


class ContentParityRequest(BaseModel):
    """Request to audit differential parity between prerendered and client HTML."""
    model_config = ConfigDict(extra="forbid")

    url: str = Field(..., description="Target URL being audited")
    prerendered_html: str = Field(..., description="HTML snapshot generated by prerender service for bots")
    client_html: str = Field(..., description="Raw HTML/DOM served to human browser visitors")


class ContentParityResponse(BaseModel):
    """Google Anti-Cloaking compliance audit results."""
    model_config = ConfigDict(extra="forbid")

    url: str = Field(..., description="Audited URL")
    cloaking_risk_score: float = Field(..., ge=0.0, le=100.0, description="Risk score from 0.0 (clean) to 100.0 (high cloaking risk)")
    risk_band: CloakingRiskBand = Field(..., description="Cloaking risk band classification")
    is_compliant: bool = Field(..., description="Whether page meets Google Webmaster Anti-Cloaking policies")
    title_similarity: float = Field(..., ge=0.0, le=1.0, description="Title tag similarity ratio (0.0 - 1.0)")
    description_similarity: float = Field(..., ge=0.0, le=1.0, description="Meta description similarity ratio (0.0 - 1.0)")
    canonical_match: bool = Field(..., description="Whether canonical URLs match 100% between bot and human versions")
    heading_similarity: float = Field(..., ge=0.0, le=1.0, description="H1/H2 heading structure similarity ratio (0.0 - 1.0)")
    body_text_similarity: float = Field(..., ge=0.0, le=1.0, description="Body copy token similarity ratio (0.0 - 1.0)")
    link_count_ratio: float = Field(..., ge=0.0, description="Ratio of prerendered internal links to client links")
    violations: List[CloakingViolation] = Field(..., description="List of detected cloaking risks and discrepancies")
    summary: str = Field(..., description="High-level audit narrative and verdict")


class EdgeRuleGenerateRequest(BaseModel):
    """Request to generate Edge/CDN reverse proxy configuration."""
    model_config = ConfigDict(extra="forbid")

    platform: EdgePlatform = Field(..., description="Target Edge/CDN platform")
    prerender_service_url: str = Field("https://service.prerender.io", description="Base URL of prerender service")
    prerender_token: Optional[str] = Field(None, description="Secret token for prerender service authorization")
    custom_bot_regex: Optional[str] = Field(None, description="Optional custom regex pattern to extend bot matching")
    cache_ttl_seconds: int = Field(86400, ge=0, le=2592000, description="Edge caching TTL in seconds")


class EdgeRuleGenerateResponse(BaseModel):
    """Generated Edge/CDN configuration and deployment instructions."""
    model_config = ConfigDict(extra="forbid")

    platform: EdgePlatform = Field(..., description="Selected Edge/CDN platform")
    filename: str = Field(..., description="Standard filename for this configuration (e.g., worker.ts, nginx.conf)")
    code: str = Field(..., description="Production-ready configuration or script code")
    instructions: str = Field(..., description="Step-by-step instructions for deploying to CDN/Edge infrastructure")


class EdgePrerenderCatalogResponse(BaseModel):
    """Authoritative standards catalog for Edge prerendering and crawler classification."""
    model_config = ConfigDict(extra="forbid")

    recognized_crawlers: Dict[str, List[str]] = Field(..., description="Comprehensive list of categorized bot identifiers")
    ignored_extensions: List[str] = Field(..., description="Standard static asset file extensions bypassed from prerendering")
    supported_platforms: List[str] = Field(..., description="Supported edge compute platforms")
    cloaking_policy_guidelines: List[str] = Field(..., description="Summary of Google guidelines on cloaking vs dynamic rendering")
    best_practices: List[str] = Field(..., description="Industry best practices for Edge prerendering and cache invalidation")


# Backward-compatible aliases for Edge Prerender Engine
BotDetectionResult = BotDetectionResponse
PrerenderDecisionResult = PrerenderDecisionResponse
ContentParityResult = ContentParityResponse
ParityViolation = CloakingViolation


# =============================================================================
# TASK-100: JavaScript Rendering Budget, Dynamic Hydration & DOM Depth Optimization
# =============================================================================


class DomComplexityRiskBand(str, Enum):
    """Risk classification for DOM tree complexity and depth."""
    SAFE = "safe"
    MODERATE = "moderate"
    HIGH = "high"
    CRITICAL = "critical"


class ScriptExecutionType(str, Enum):
    """Classification of script tag loading and execution semantics."""
    RENDER_BLOCKING = "render_blocking"
    ASYNC = "async"
    DEFER = "defer"
    MODULE = "module"
    INLINE = "inline"


class ScriptAuditItem(BaseModel):
    """Detailed metadata for an inspected <script> element."""
    model_config = ConfigDict(extra="forbid")

    src: Optional[str] = Field(None, description="Script src URL or '[inline]' for inline scripts")
    execution_type: ScriptExecutionType = Field(..., description="Script execution behavior")
    is_third_party: bool = Field(..., description="Whether script belongs to an external vendor domain")
    vendor_name: Optional[str] = Field(None, description="Identified vendor or service name if third-party")
    char_length: int = Field(0, description="Length of script content (for inline scripts)")
    risk_level: str = Field("low", description="Risk level (low, medium, high)")
    recommendation: Optional[str] = Field(None, description="Optimization directive for this script")


class DomComplexityRequest(BaseModel):
    """Request payload for DOM tree structure and depth analysis."""
    model_config = ConfigDict(extra="forbid")

    url: str = Field(..., description="Target webpage URL")
    html: str = Field(..., description="Raw or pre-rendered HTML document")
    max_depth_threshold: int = Field(32, ge=1, le=100, description="Warning threshold for DOM depth")
    max_nodes_threshold: int = Field(800, ge=10, le=10000, description="Warning threshold for total DOM elements")


class DomComplexityResponse(BaseModel):
    """Results of DOM tree complexity, depth, and fanout analysis."""
    model_config = ConfigDict(extra="forbid")

    url: str = Field(..., description="Audited webpage URL")
    max_depth: int = Field(..., description="Deepest element nesting level in DOM")
    total_nodes: int = Field(..., description="Total count of HTML elements in DOM")
    max_fanout: int = Field(..., description="Maximum immediate child elements under a single parent")
    max_fanout_parent_tag: Optional[str] = Field(None, description="HTML tag with highest child count")
    deepest_path: List[str] = Field(..., description="Element hierarchy path leading to the deepest node")
    redundant_containers_count: int = Field(..., description="Chains of unstyled, single-child container wrappers")
    risk_band: DomComplexityRiskBand = Field(..., description="Overall DOM structure risk band")
    wrs_timeout_risk: float = Field(..., ge=0.0, le=100.0, description="Risk score (0-100) of Googlebot WRS rendering timeout")
    violations: List[str] = Field(..., description="List of detected structural DOM defects")
    remediations: List[str] = Field(..., description="Actionable recommendations for DOM flattening and optimization")
    summary: str = Field(..., description="Executive assessment of DOM architecture")


class HydrationBudgetRequest(BaseModel):
    """Request payload for JavaScript execution and hydration budget evaluation."""
    model_config = ConfigDict(extra="forbid")

    url: str = Field(..., description="Target webpage URL")
    html: str = Field(..., description="HTML content containing script tags")
    estimated_js_kb: Optional[float] = Field(None, ge=0.0, description="Optional total JS transfer size in KB")
    main_thread_budget_ms: float = Field(2500.0, gt=0.0, description="Target main-thread execution budget in milliseconds")


class HydrationBudgetResponse(BaseModel):
    """Results of JavaScript execution, third-party script, and hydration budget analysis."""
    model_config = ConfigDict(extra="forbid")

    url: str = Field(..., description="Audited webpage URL")
    total_scripts: int = Field(..., description="Total script tags discovered")
    render_blocking_count: int = Field(..., description="Count of synchronous render-blocking scripts")
    async_count: int = Field(..., description="Count of scripts with async attribute")
    defer_count: int = Field(..., description="Count of scripts with defer attribute")
    module_count: int = Field(..., description="Count of ES module scripts")
    inline_count: int = Field(..., description="Count of inline script tags")
    third_party_count: int = Field(..., description="Count of external third-party vendor scripts")
    scripts: List[ScriptAuditItem] = Field(..., description="Detailed audit breakdown for each script")
    estimated_parse_compile_ms: float = Field(..., description="Estimated JavaScript parse, compile, and execution time in ms")
    budget_exceeded: bool = Field(..., description="Whether estimated execution exceeds main-thread budget")
    hydration_health_score: float = Field(..., ge=0.0, le=100.0, description="Composite score (0-100) of hydration efficiency")
    recommendations: List[str] = Field(..., description="Prioritized recommendations for script optimization")
    summary: str = Field(..., description="Executive summary of JavaScript hydration budget")


class DomOptimizationCatalogResponse(BaseModel):
    """Authoritative standards catalog for DOM depth and JavaScript hydration optimization."""
    model_config = ConfigDict(extra="forbid")

    dom_depth_thresholds: Dict[str, Any] = Field(..., description="Official Google and Lighthouse DOM size benchmarks")
    script_execution_types: Dict[str, str] = Field(..., description="Definitions and best practices for script loading attributes")
    recognized_third_parties: Dict[str, str] = Field(..., description="Directory of recognized third-party vendors and domains")
    wrs_guidelines: List[str] = Field(..., description="Google Web Rendering Service rendering timeout principles")
    best_practices: List[str] = Field(..., description="Actionable frontend best practices for hydration and DOM containment")


# Backward-compatible aliases for DOM Rendering Engine
DomAuditResult = DomComplexityResponse
HydrationAuditResult = HydrationBudgetResponse


# =============================================================================
# TASK-101: Internal PageRank, Crawl Depth & Link Equity Simulation Schemas
# =============================================================================


class LinkEquityRelType(str, Enum):
    """HTML relationship attribute classification for internal link equity calculation."""
    FOLLOW = "follow"
    NOFOLLOW = "nofollow"
    UGC = "ugc"
    SPONSORED = "sponsored"


class InternalLinkEdge(BaseModel):
    """Directed edge representing an internal hyperlink between two URLs."""
    model_config = ConfigDict(extra="forbid")

    source_url: str = Field(..., min_length=1, description="Source URL containing the hyperlink")
    target_url: str = Field(..., min_length=1, description="Target destination URL")
    anchor_text: Optional[str] = Field(None, description="Anchor text used in the link")
    rel: LinkEquityRelType = Field(LinkEquityRelType.FOLLOW, description="Link relation attribute affecting equity transmission")


class PageNodeMetrics(BaseModel):
    """Graph metrics, crawl depth, and calculated PageRank for an individual page node."""
    model_config = ConfigDict(extra="forbid")

    url: str = Field(..., description="Canonical page URL")
    crawl_depth: int = Field(..., description="Shortest click distance from the seed URL (-1 if unreachable/orphan)")
    in_degree: int = Field(..., ge=0, description="Count of inbound internal links")
    out_degree: int = Field(..., ge=0, description="Count of outbound internal links")
    raw_pagerank: float = Field(..., ge=0.0, description="Raw stationary probability mass from PageRank simulation")
    normalized_pagerank: float = Field(..., ge=0.0, le=100.0, description="Scaled relative PageRank score (0-100)")
    equity_percentile: float = Field(..., ge=0.0, le=100.0, description="Percentile rank of link equity compared to entire site")
    is_orphan: bool = Field(..., description="Whether the page has 0 inbound links or is unreachable from seed")
    is_near_orphan: bool = Field(..., description="Whether the page has only 1 inbound link and is deep in the crawl tree (depth >= 4)")


class PageRankSimulationRequest(BaseModel):
    """Request payload for internal PageRank and crawl depth graph simulation."""
    model_config = ConfigDict(extra="forbid")

    seed_url: str = Field(..., min_length=1, description="Seed/root URL (e.g. homepage) to compute crawl depths from")
    pages: List[str] = Field(..., min_length=1, description="List of all internal page URLs on the domain")
    links: List[InternalLinkEdge] = Field(..., description="List of directed internal hyperlinks connecting the pages")
    damping_factor: float = Field(0.85, ge=0.1, le=0.99, description="PageRank damping factor (standard default is 0.85)")
    max_iterations: int = Field(100, ge=1, le=1000, description="Maximum power iterations before stopping")
    convergence_threshold: float = Field(1e-6, ge=1e-12, le=1e-2, description="L1 norm convergence tolerance threshold")


class PageRankSimulationResponse(BaseModel):
    """Response payload containing simulated internal PageRank, crawl depths, and distribution metrics."""
    model_config = ConfigDict(extra="forbid")

    seed_url: str = Field(..., description="Seed URL used as root for crawl depth calculations")
    total_pages: int = Field(..., ge=1, description="Total internal pages analyzed")
    total_links: int = Field(..., ge=0, description="Total internal links evaluated")
    max_crawl_depth: int = Field(..., ge=0, description="Maximum crawl depth found among reachable pages")
    average_crawl_depth: float = Field(..., ge=0.0, description="Mean crawl depth across reachable pages")
    orphan_count: int = Field(..., ge=0, description="Number of true orphan pages (unreachable from seed)")
    near_orphan_count: int = Field(..., ge=0, description="Number of near-orphan pages (1 inbound link and depth >= 4)")
    nodes: List[PageNodeMetrics] = Field(..., description="Detailed graph and equity metrics for each page node")
    recommendations: List[str] = Field(..., description="Prioritized recommendations to optimize internal link equity distribution")
    summary: str = Field(..., description="Executive summary of graph simulation and equity distribution")


class OrphanAuditRequest(BaseModel):
    """Request payload for detecting orphaned and link-equity starved pages."""
    model_config = ConfigDict(extra="forbid")

    seed_url: str = Field(..., min_length=1, description="Seed/root URL (e.g. homepage)")
    pages: List[str] = Field(..., min_length=1, description="List of all internal page URLs on the domain")
    links: List[InternalLinkEdge] = Field(..., description="List of directed internal hyperlinks connecting the pages")


class OrphanAuditResponse(BaseModel):
    """Response payload detailing orphan pages, near-orphans, and crawl architecture health."""
    model_config = ConfigDict(extra="forbid")

    seed_url: str = Field(..., description="Seed URL used as root")
    total_pages: int = Field(..., ge=1, description="Total pages analyzed")
    orphan_pages: List[str] = Field(..., description="List of URLs that are true orphans (0 inbound links or unreachable)")
    near_orphan_pages: List[str] = Field(..., description="List of URLs that have only 1 inbound link and depth >= 4")
    orphan_ratio: float = Field(..., ge=0.0, le=1.0, description="Fraction of pages that are orphaned or near-orphaned")
    health_score: float = Field(..., ge=0.0, le=100.0, description="Crawl architecture health score (0-100)")
    recommendations: List[str] = Field(..., description="Actionable recommendations to connect orphaned pages")
    summary: str = Field(..., description="Executive summary of orphan page audit")


class PageRankCatalogResponse(BaseModel):
    """Standards catalog for internal PageRank simulation, click depth, and link equity best practices."""
    model_config = ConfigDict(extra="forbid")

    damping_factor_guidelines: Dict[str, Any] = Field(..., description="Guidelines on PageRank damping factor and convergence")
    crawl_depth_thresholds: Dict[str, Any] = Field(..., description="Lighthouse and Google crawl depth benchmarks")
    link_rel_weights: Dict[str, float] = Field(..., description="Relative equity transmission weights by rel attribute")
    equity_distribution_guidelines: List[str] = Field(..., description="Principles for distributing internal link equity")
    best_practices: List[str] = Field(..., description="Actionable recommendations for site architecture and internal linking")


# Backward-compatible aliases for PageRank Engine
PageRankSimResult = PageRankSimulationResponse
OrphanAuditResult = OrphanAuditResponse


# =============================================================================
# TASK-102: AI Search Engine Optimization (GEO) & LLM Citation Optimizer Schemas
# =============================================================================


class GeoPlatform(str, Enum):
    """Target generative search engines and frontier LLM retrieval platforms."""
    GOOGLE_AI_OVERVIEWS = "google_ai_overviews"
    PERPLEXITY_PRO = "perplexity_pro"
    OPENAI_SEARCHGPT = "openai_searchgpt"
    CLAUDE_SONNET = "claude_sonnet"
    GEMINI_PRO = "gemini_pro"


class InformationGainGrade(str, Enum):
    """Qualitative grading of original empirical data point and factual density."""
    EXCEPTIONAL = "exceptional"
    STRONG = "strong"
    MODERATE = "moderate"
    LOW = "low"
    COMMODITY = "commodity"


class RagChunkBoundaryRisk(str, Enum):
    """Risk band for semantic chunk retrieval degradation in vector search engines."""
    SAFE = "safe"
    MODERATE = "moderate"
    HIGH = "high"


class RagChunkDiagnostic(BaseModel):
    """Diagnostic metrics for an individual RAG semantic chunk."""
    model_config = ConfigDict(extra="forbid")

    chunk_index: int = Field(..., ge=0, description="0-indexed position of chunk in document")
    word_count: int = Field(..., ge=0, description="Word count of chunk")
    estimated_tokens: int = Field(..., ge=0, description="Estimated token count (approx. 1.33 words/token)")
    starts_with_unanchored_pronoun: bool = Field(..., description="Whether chunk begins with an ambiguous pronoun (This, They, It)")
    detected_pronoun: Optional[str] = Field(None, description="The detected unanchored pronoun string")
    nearest_heading: Optional[str] = Field(None, description="Preceding structural section heading")
    contains_quantitative_facts: bool = Field(..., description="Whether chunk contains numbers, percentages, or metrics")
    boundary_risk: RagChunkBoundaryRisk = Field(..., description="Severity of contextual loss when chunk is retrieved in isolation")
    recommendation: Optional[str] = Field(None, description="Actionable fix to resolve context drift or size anomaly")


class GeoPlatformScore(BaseModel):
    """Platform-specific retrieval and citation propensity evaluation."""
    model_config = ConfigDict(extra="forbid")

    platform: GeoPlatform = Field(..., description="Frontier AI engine evaluated")
    citation_propensity_score: float = Field(..., ge=0.0, le=100.0, description="Predicted likelihood of being cited as authoritative source (0-100)")
    ranking_tier: str = Field(..., description="Descriptive tier (High Propensity, Moderate Propensity, Low Propensity)")
    key_strengths: List[str] = Field(..., description="Content attributes favored by this specific model's citation heuristics")
    improvement_areas: List[str] = Field(..., description="Deficits reducing citation likelihood on this engine")


class GeoAuditRequest(BaseModel):
    """Request payload for Generative Engine Optimization (GEO) audit."""
    model_config = ConfigDict(extra="forbid")

    content: str = Field(..., min_length=1, description="Markdown or text content to audit for LLM citation propensity")
    target_query: Optional[str] = Field(None, description="Primary search query or user prompt the content targets")
    url: Optional[str] = Field(None, description="Canonical page URL if auditing an existing web resource")
    platforms: Optional[List[GeoPlatform]] = Field(None, description="Subset of platforms to evaluate (defaults to all platforms)")


class GeoAuditResponse(BaseModel):
    """Response payload containing comprehensive GEO and LLM citation propensity diagnostics."""
    model_config = ConfigDict(extra="forbid")

    url: Optional[str] = Field(None, description="Target URL audited")
    target_query: Optional[str] = Field(None, description="Target search query evaluated")
    total_word_count: int = Field(..., ge=0, description="Total word count of audited content")
    bluf_score: float = Field(..., ge=0.0, le=100.0, description="Bottom Line Up Front (BLUF) direct answer clarity score (0-100)")
    has_preamble_filler: bool = Field(..., description="Whether opening section contains low-value filler clichés")
    detected_fillers: List[str] = Field(..., description="Specific filler clichés detected in the content")
    data_point_density_per_1k: float = Field(..., ge=0.0, description="Count of quantitative data points per 1,000 words")
    information_gain_grade: InformationGainGrade = Field(..., description="Qualitative grade of factual information gain")
    empirical_data_points_count: int = Field(..., ge=0, description="Total count of verifiable metrics, percentages, and study citations")
    structural_extractability_score: float = Field(..., ge=0.0, le=100.0, description="Score evaluating tables, lists, and headings for LLM parsing")
    composite_geo_score: float = Field(..., ge=0.0, le=100.0, description="Weighted composite Generative Engine Optimization score (0-100)")
    platform_scores: List[GeoPlatformScore] = Field(..., description="Detailed breakdown across major LLM search engines")
    chunks_diagnostics: List[RagChunkDiagnostic] = Field(..., description="RAG semantic chunk boundary analysis")
    recommendations: List[str] = Field(..., description="Prioritized recommendations to boost LLM citations and Perplexity rank")
    summary: str = Field(..., description="Executive summary of GEO audit")


class BlufSynthesisRequest(BaseModel):
    """Request payload for synthesizing an optimized Bottom Line Up Front answer block."""
    model_config = ConfigDict(extra="forbid")

    query: str = Field(..., min_length=1, description="Target user question or search prompt")
    key_facts: List[str] = Field(..., min_length=1, description="Core factual data points, metrics, and conclusions to synthesize")
    target_audience: Optional[str] = Field("general", description="Tone or audience targeting (general, technical, executive)")
    word_limit: int = Field(60, ge=30, le=150, description="Maximum desired word count for the direct answer block")


class BlufSynthesisResponse(BaseModel):
    """Response payload containing synthesized high-density BLUF block."""
    model_config = ConfigDict(extra="forbid")

    query: str = Field(..., description="Original user question")
    synthesized_bluf: str = Field(..., description="Direct, concise, zero-fluff answer block optimized for AI snippet extraction")
    word_count: int = Field(..., ge=0, description="Word count of synthesized block")
    bluf_quality_score: float = Field(..., ge=0.0, le=100.0, description="Evaluation score for factual density and conciseness")
    key_facts_included: int = Field(..., ge=0, description="Number of provided facts incorporated into the answer block")
    recommendations: List[str] = Field(..., description="Implementation recommendations for placement in article or page")


class RagChunkAuditRequest(BaseModel):
    """Request payload for auditing semantic chunk segmentation for RAG vector retrieval."""
    model_config = ConfigDict(extra="forbid")

    content: str = Field(..., min_length=1, description="Full text or markdown content to segment and audit")
    chunk_size_words: int = Field(200, ge=50, le=800, description="Target nominal chunk size in words")


class RagChunkAuditResponse(BaseModel):
    """Response payload detailing RAG chunkability, context boundary integrity, and vector retrieval health."""
    model_config = ConfigDict(extra="forbid")

    total_chunks: int = Field(..., ge=1, description="Total semantic chunks analyzed")
    flagged_chunks_count: int = Field(..., ge=0, description="Number of chunks with context drift or boundary risks")
    average_chunk_words: float = Field(..., ge=0.0, description="Average word count per chunk")
    chunks: List[RagChunkDiagnostic] = Field(..., description="Chunk-by-chunk diagnostics")
    rag_readiness_score: float = Field(..., ge=0.0, le=100.0, description="Overall RAG and vector database compatibility score (0-100)")
    recommendations: List[str] = Field(..., description="Remediations to optimize content for dense vector embeddings")
    summary: str = Field(..., description="Summary of chunk boundary audit")


class GeoStandardsCatalogResponse(BaseModel):
    """Authoritative standards catalog and retrieval heuristics for Generative Engine Optimization."""
    model_config = ConfigDict(extra="forbid")

    model_benchmarks: Dict[str, Any] = Field(..., description="Citation criteria and weights for Google AI Overviews, Perplexity, SearchGPT")
    filler_phrases: List[str] = Field(..., description="Directory of penalized conversational preamble clichés")
    citation_ranking_factors: Dict[str, Any] = Field(..., description="Frontier LLM information retrieval ranking dimensions")
    best_practices: List[str] = Field(..., description="Actionable best practices for maximizing citations and synthetic snippets")


# Backward-compatible aliases for GEO Optimizer Engine
GeoAuditResult = GeoAuditResponse
BlufSynthesisResult = BlufSynthesisResponse
RagChunkAuditResult = RagChunkAuditResponse


# ==============================================================================
# TASK-102: Information Gain, Citational Authority & Fact-Density Schemas
# ==============================================================================

class InformationGainBand(str, Enum):
    """Classification of novelty and unique value relative to baseline corpus."""
    LOW = "low"
    MODERATE = "moderate"
    HIGH = "high"
    EXCEPTIONAL = "exceptional"


class TopicFreshnessCategory(str, Enum):
    """Query Deserves Freshness (QDF) classification with associated half-life decay."""
    BREAKING_NEWS = "breaking_news"        # Half-life: 7 days
    RAPID_EVOLUTION = "rapid_evolution"    # Half-life: 90 days (tech, AI, SEO)
    CYCLICAL_ANNUAL = "cyclical_annual"    # Half-life: 365 days (yearly reviews, taxes)
    EVERGREEN = "evergreen"                # Half-life: 1095 days (foundational knowledge)


class DecayUrgency(str, Enum):
    """Urgency tier for updating and refreshing content."""
    CRITICAL_REFRESH = "critical_refresh"
    SCHEDULED_UPDATE = "scheduled_update"
    STABLE = "stable"
    EVERGREEN = "evergreen"


class OutdatedSignalMatch(BaseModel):
    """Detected obsolete year, stale temporal phrase, or outdated metric indicator."""
    model_config = ConfigDict(extra="forbid")

    signal_type: str = Field(..., description="Category of decay signal (e.g. obsolete_year, stale_temporal_phrase)")
    matched_text: str = Field(..., description="Exact matched string in content")
    context_snippet: str = Field(..., description="Sentence or excerpt showing surrounding context")
    severity: str = Field(..., description="Severity level: critical, moderate, or advisory")
    recommended_action: str = Field(..., description="Prescriptive remediation guidance")


class ContentDecayResult(BaseModel):
    """Mathematical assessment of content decay and freshness under QDF modeling."""
    model_config = ConfigDict(extra="forbid")

    decay_risk_score: float = Field(..., ge=0.0, le=100.0, description="Overall content decay risk score (0-100)")
    urgency: DecayUrgency = Field(..., description="Urgency classification for updating content")
    topic_category: TopicFreshnessCategory = Field(..., description="Assigned QDF topic classification")
    document_age_days: Optional[int] = Field(None, ge=0, description="Elapsed days since publication/last update")
    half_life_days: int = Field(..., ge=1, description="Expected half-life in days for topic category")
    half_life_decay_percentage: float = Field(..., ge=0.0, le=100.0, description="Calculated exponential decay percentage")
    outdated_signals: List[OutdatedSignalMatch] = Field(default_factory=list, description="List of detected obsolete references")
    temporal_anchors_found: List[str] = Field(default_factory=list, description="All year or date anchors identified in text")
    refresh_priority_reasons: List[str] = Field(default_factory=list, description="Key drivers behind the decay score")



class FluffCategory(str, Enum):
    """Classification of AI and conversational filler clichés."""
    PREAMBLE_FILLER = "preamble_filler"
    SYNTHETIC_TRANSITION = "synthetic_transition"
    SUPERFICIAL_INTENSIFIER = "superficial_intensifier"
    CLICHE_METAPHOR = "cliche_metaphor"


class FluffPhraseMatch(BaseModel):
    """Detected synthetic filler or cliché phrase with remediation suggestion."""
    model_config = ConfigDict(extra="forbid")

    phrase: str = Field(..., description="The detected fluff phrase")
    category: FluffCategory = Field(..., description="Category of the cliché")
    context_snippet: str = Field(..., description="Sentence context where phrase occurs")
    suggested_replacement: str = Field(..., description="Concrete, professional replacement suggestion")


class FactClaim(BaseModel):
    """Extracted empirical or quantitative fact claim."""
    model_config = ConfigDict(extra="forbid")

    claim_type: str = Field(..., description="Type of fact (percentage, numerical_metric, currency, benchmark, temporal_anchor, primary_study)")
    extracted_text: str = Field(..., description="Exact factual snippet")
    confidence: float = Field(..., ge=0.0, le=1.0, description="Extraction confidence score")


class DocumentFactMetrics(BaseModel):
    """Quantitative evidence and fact-density metrics of document."""
    model_config = ConfigDict(extra="forbid")

    total_words: int = Field(..., ge=0, description="Total word count")
    total_sentences: int = Field(..., ge=0, description="Total sentence count")
    facts_count: int = Field(..., ge=0, description="Total count of verifiable facts extracted")
    facts_per_100_words: float = Field(..., ge=0.0, description="Density of factual claims per 100 words")
    fact_to_sentence_ratio: float = Field(..., ge=0.0, description="Proportion of sentences containing verifiable facts")
    quotability_index: float = Field(..., ge=0.0, le=100.0, description="Quotability score for generative search engines (0-100)")
    extracted_facts: List[FactClaim] = Field(default_factory=list, description="Granular extracted fact claims")


class FluffAuditResult(BaseModel):
    """Diagnostic evaluation of synthetic filler and generic prose."""
    model_config = ConfigDict(extra="forbid")

    fluff_count: int = Field(..., ge=0, description="Total instances of flagged fluff phrases")
    fluff_density_pct: float = Field(..., ge=0.0, le=100.0, description="Percentage of sentences containing fluff")
    fluff_instances: List[FluffPhraseMatch] = Field(default_factory=list, description="Detailed list of detected clichés")
    fluff_cleanliness_score: float = Field(..., ge=0.0, le=100.0, description="Score measuring absence of fluff (100 = completely clean)")


class CorpusComparisonResult(BaseModel):
    """Comparative Information Gain analysis against baseline or competitor corpus."""
    model_config = ConfigDict(extra="forbid")

    baseline_documents_count: int = Field(..., ge=0, description="Number of comparison documents in corpus")
    novel_unigrams_count: int = Field(..., ge=0, description="Number of unique vocabulary terms not found in corpus")
    novel_bigrams_count: int = Field(..., ge=0, description="Number of novel 2-word phrase combinations")
    corpus_overlap_ratio: float = Field(..., ge=0.0, le=1.0, description="Jaccard overlap ratio with baseline corpus")
    novel_information_ratio: float = Field(..., ge=0.0, le=1.0, description="Proportion of content providing novel information")
    information_gain_score: float = Field(..., ge=0.0, le=100.0, description="Overall Information Gain score (0-100)")
    information_gain_band: InformationGainBand = Field(..., description="Qualitative classification band")
    unique_angles: List[str] = Field(default_factory=list, description="Identified novel angles or subtopics")


class InformationGainAuditRequest(BaseModel):
    """Request payload for comprehensive Information Gain and Fact-Density audit."""
    model_config = ConfigDict(extra="forbid")

    content: str = Field(..., min_length=1, description="Document body text or markdown to audit")
    title: Optional[str] = Field(None, description="Document title")
    target_query: Optional[str] = Field(None, description="Target search query or primary topic")
    publication_date: Optional[str] = Field(None, description="Publication or last updated date string")
    topic_category: Optional[TopicFreshnessCategory] = Field(None, description="Optional QDF topic freshness category")
    reference_year: int = Field(default=2026, ge=2020, le=2100, description="Current reference year for obsolescence detection")
    competitor_corpus: Optional[List[str]] = Field(None, description="Optional competitor articles to benchmark against")


class InformationGainAuditResponse(BaseModel):
    """Complete diagnostic report for document Information Gain, Fact-Density, and LLM Quotability."""
    model_config = ConfigDict(extra="forbid")

    title: Optional[str] = Field(None, description="Audited document title")
    target_query: Optional[str] = Field(None, description="Audited search query")
    fact_metrics: DocumentFactMetrics = Field(..., description="Empirical evidence and fact density")
    fluff_audit: FluffAuditResult = Field(..., description="Synthetic boilerplate diagnostic")
    quotability_score: float = Field(..., ge=0.0, le=100.0, description="Score indicating fitness for direct AI Overview snippet extraction")
    ai_overview_inclusion_probability: float = Field(..., ge=0.0, le=100.0, description="Estimated likelihood of inclusion in Google AI Overviews")
    information_gain_score: float = Field(..., ge=0.0, le=100.0, description="Overall Information Gain score (0-100)")
    information_gain_band: InformationGainBand = Field(..., description="Novelty and value classification")
    corpus_comparison: Optional[CorpusComparisonResult] = Field(None, description="Comparative corpus analysis if baseline provided")
    decay_result: Optional[ContentDecayResult] = Field(None, description="Content decay and freshness analysis if date or category provided")
    structured_elements_detected: Dict[str, int] = Field(..., description="Counts of markdown tables, lists, definitions, and code blocks")
    actionable_recommendations: List[str] = Field(..., description="Prescriptive directives to maximize citational authority")
    analyzed_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))


class InformationGainCompareRequest(BaseModel):
    """Request payload to benchmark candidate document against competitor corpus."""
    model_config = ConfigDict(extra="forbid")

    target_content: str = Field(..., min_length=1, description="Candidate document text")
    competitor_contents: List[str] = Field(..., min_length=1, max_length=10, description="List of competitor articles to compare against")
    target_query: Optional[str] = Field(None, description="Target search query")


class InformationGainCompareResponse(BaseModel):
    """Comparative benchmarking report comparing candidate content against competitors."""
    model_config = ConfigDict(extra="forbid")

    target_query: Optional[str] = Field(None, description="Audited search query")
    competitor_count: int = Field(..., ge=1, description="Total competitor documents evaluated")
    target_word_count: int = Field(..., ge=0, description="Word count of target article")
    average_competitor_word_count: float = Field(..., ge=0.0, description="Average word count across competitors")
    comparison: CorpusComparisonResult = Field(..., description="Corpus differential analysis")
    fact_density_advantage: float = Field(..., description="Ratio of target fact density relative to competitor average (>1.0 indicates advantage)")
    shared_consensus_topics: List[str] = Field(..., description="Key topics universally covered across all documents")
    differentiating_facets: List[str] = Field(..., description="Distinctive subtopics or concepts covered only by target")
    recommendations: List[str] = Field(..., description="Strategic recommendations to solidify information gain superiority")
    analyzed_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))


class FreshnessDecayRequest(BaseModel):
    """Request payload to evaluate content freshness, temporal decay, and obsolescence."""
    model_config = ConfigDict(extra="forbid")

    content: str = Field(..., min_length=1, description="Document body text or markdown to audit")
    topic_category: TopicFreshnessCategory = Field(default=TopicFreshnessCategory.RAPID_EVOLUTION, description="QDF topic freshness classification")
    publication_date: Optional[str] = Field(None, description="Publication or last update date string (ISO 8601 YYYY-MM-DD)")
    reference_year: int = Field(default=2026, ge=2020, le=2100, description="Current reference year for obsolescence detection")


class FreshnessDecayResponse(BaseModel):
    """Report detailing content freshness, decay risk, and update roadmap."""
    model_config = ConfigDict(extra="forbid")

    content_length: int = Field(..., ge=0, description="Character count of audited content")
    word_count: int = Field(..., ge=0, description="Word count of audited content")
    topic_category: TopicFreshnessCategory = Field(..., description="QDF topic freshness classification")
    decay_risk_score: float = Field(..., ge=0.0, le=100.0, description="Overall content decay risk score (0-100)")
    urgency: DecayUrgency = Field(..., description="Urgency classification")
    document_age_days: Optional[int] = Field(None, description="Age in days if publication date was resolved")
    decay_details: ContentDecayResult = Field(..., description="Comprehensive decay breakdown")
    recommendations: List[str] = Field(..., description="Actionable directives to restore freshness")
    summary: str = Field(..., description="Executive summary of freshness status")
    analyzed_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))


class InformationGainCatalogResponse(BaseModel):
    """Reference guide for Google Information Gain patents, fluff directories, and citational heuristics."""
    model_config = ConfigDict(extra="forbid")

    patent_principles: Dict[str, str] = Field(..., description="Google patent US 10,956,521 and US 11,599,576 core mechanisms")
    fluff_phrase_categories: Dict[str, List[str]] = Field(..., description="Directory of recognized AI boilerplate phrases by category")
    fact_extraction_heuristics: Dict[str, str] = Field(..., description="Rules and patterns used to identify verifiable claims")
    geo_ai_overview_scoring_criteria: Dict[str, str] = Field(..., description="Key signals governing generative snippet selection")
    qdf_half_life_benchmarks: Dict[str, Any] = Field(..., description="QDF topic decay half-life benchmarks")
    outdated_signal_patterns: Dict[str, str] = Field(..., description="Recognized obsolete temporal phrases and indicators")
    best_practices: List[str] = Field(..., description="Authoritative editorial best practices for maximizing information gain")


# ==============================================================================
# SERP Snippet Preview, Desktop/Mobile Pixel Truncation & CTR Schemas (TASK-103)
# ==============================================================================

class SerpDevice(str, Enum):
    """Target user device context for SERP rendering."""
    DESKTOP = "desktop"
    MOBILE = "mobile"


class SnippetType(str, Enum):
    """Search snippet rendering profile."""
    STANDARD = "standard"
    PRODUCT = "product"
    ARTICLE = "article"
    FAQ = "faq"
    RECIPE = "recipe"
    LOCAL = "local"


class CtrScoreTier(str, Enum):
    """Estimated organic click-through propensity tier."""
    EXCELLENT = "excellent"
    GOOD = "good"
    AVERAGE = "average"
    POOR = "poor"


class BreadcrumbItem(BaseModel):
    """Single breadcrumb link node."""
    model_config = ConfigDict(extra="forbid")

    name: str = Field(..., min_length=1, description="Breadcrumb display label")
    url: Optional[str] = Field(None, description="Optional breadcrumb target URL")


class FaqSnippetItem(BaseModel):
    """FAQ rich question-answer pair for SERP accordion preview."""
    model_config = ConfigDict(extra="forbid")

    question: str = Field(..., min_length=1, description="FAQ question")
    answer: str = Field(..., min_length=1, description="Concise answer preview")


class RichSnippetConfig(BaseModel):
    """Structured data signals that generate rich result badges on Google SERP."""
    model_config = ConfigDict(extra="forbid")

    rating_value: Optional[float] = Field(None, ge=0.0, le=5.0, description="Aggregate star rating (e.g. 4.8)")
    review_count: Optional[int] = Field(None, ge=0, description="Total review count (e.g. 145)")
    price: Optional[float] = Field(None, ge=0.0, description="Product price numerical value")
    currency: Optional[str] = Field("USD", description="Currency symbol or 3-letter code (e.g. USD, EUR, $)")
    availability: Optional[str] = Field(None, description="Stock status (e.g. InStock, OutOfStock, PreOrder)")
    published_date: Optional[str] = Field(None, description="Publication timestamp string (ISO date or human format e.g. '2025-10-15')")
    breadcrumbs: Optional[List[BreadcrumbItem]] = Field(None, description="Breadcrumb hierarchy list")
    faq_items: Optional[List[FaqSnippetItem]] = Field(None, description="FAQ question items for rich dropdown preview")


class SerpPreviewRequest(BaseModel):
    """Request payload to simulate Google desktop and mobile SERP previews."""
    model_config = ConfigDict(extra="forbid")

    title: str = Field(..., min_length=1, description="Page title tag string")
    description: Optional[str] = Field(None, description="Meta description text")
    url: str = Field(..., min_length=1, description="Landing page absolute URL")
    brand_name: Optional[str] = Field(None, description="Brand name for auto-formatting and consistency checks")
    rich_snippet: Optional[RichSnippetConfig] = Field(None, description="Optional rich result structured data parameters")


class DeviceSnippetPreview(BaseModel):
    """Rendered SERP presentation and pixel metrics for a specific device viewport."""
    model_config = ConfigDict(extra="forbid")

    device: SerpDevice = Field(..., description="Target device category")
    title_pixel_width: float = Field(..., ge=0.0, description="Computed pixel width of title in Arial 20px")
    title_max_pixels: float = Field(..., ge=0.0, description="Max safe pixel threshold for title (Desktop: 600px, Mobile: 540px)")
    title_truncated: bool = Field(..., description="Whether title exceeds safe pixel width and was truncated")
    rendered_title: str = Field(..., description="Display title as shown on SERP (with ellipsis if truncated)")
    description_pixel_width: float = Field(..., ge=0.0, description="Computed pixel width of description in Arial 14px")
    description_max_pixels: float = Field(..., ge=0.0, description="Max safe pixel threshold for description (Desktop: 960px, Mobile: 680px)")
    description_truncated: bool = Field(..., description="Whether description exceeds safe pixel threshold and was truncated")
    rendered_description: str = Field(..., description="Display description as shown on SERP")
    visible_url: str = Field(..., description="Google-style clean URL or breadcrumb path")
    rich_elements_rendered: List[str] = Field(default_factory=list, description="Formatted rich snippet elements displayed")


class CtrFactor(BaseModel):
    """Individual signal influencing organic SERP click-through rate."""
    model_config = ConfigDict(extra="forbid")

    factor_name: str = Field(..., description="Name of CTR factor")
    impact: str = Field(..., description="Impact category: positive, negative, or neutral")
    score_delta: float = Field(..., description="Numerical score adjustment applied")
    description: str = Field(..., description="Rationale for the factor evaluation")


class SerpPreviewResponse(BaseModel):
    """Comprehensive SERP visual preview, pixel width audit, and CTR score analysis."""
    model_config = ConfigDict(extra="forbid")

    desktop_preview: DeviceSnippetPreview = Field(..., description="Desktop SERP presentation metrics")
    mobile_preview: DeviceSnippetPreview = Field(..., description="Mobile SERP presentation metrics")
    ctr_score: float = Field(..., ge=0.0, le=100.0, description="Estimated organic CTR score (0-100)")
    ctr_tier: CtrScoreTier = Field(..., description="CTR potential tier")
    factors: List[CtrFactor] = Field(..., description="List of positive and negative CTR factors evaluated")
    remediation_suggestions: List[str] = Field(..., description="Actionable recommendations to maximize CTR and prevent truncation")
    summary: str = Field(..., description="Executive summary of SERP snippet performance")
    analyzed_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))


class PixelWidthRequest(BaseModel):
    """Request to compute proportional font pixel width for arbitrary text."""
    model_config = ConfigDict(extra="forbid")

    text: str = Field(..., min_length=1, description="Input string to measure")
    font_size: int = Field(default=20, ge=8, le=36, description="Font size in pixels (20 for Google title, 14 for snippet)")


class PixelWidthResponse(BaseModel):
    """Precise typographical measurement response."""
    model_config = ConfigDict(extra="forbid")

    text: str = Field(..., description="Measured text string")
    font_size: int = Field(..., description="Font size in px used for calculation")
    pixel_width: float = Field(..., ge=0.0, description="Total computed pixel width")
    character_count: int = Field(..., ge=0, description="Total unicode character count")
    average_pixels_per_char: float = Field(..., ge=0.0, description="Average pixel width per character")


class TitleOptimizeRequest(BaseModel):
    """Request to generate optimized title tag variations tailored to pixel limits."""
    model_config = ConfigDict(extra="forbid")

    title: str = Field(..., min_length=1, description="Original page title tag")
    target_keyword: Optional[str] = Field(None, description="Primary focus keyword to preserve and front-load")
    brand_name: Optional[str] = Field(None, description="Brand name to include or format cleanly")
    device: SerpDevice = Field(default=SerpDevice.DESKTOP, description="Target device standard (Desktop: 600px, Mobile: 540px)")
    target_pixel_limit: Optional[float] = Field(None, ge=200.0, le=800.0, description="Custom pixel limit override")


class TitleVariation(BaseModel):
    """A generated title alternative with typographical measurements."""
    model_config = ConfigDict(extra="forbid")

    title: str = Field(..., description="Proposed title variation")
    pixel_width: float = Field(..., ge=0.0, description="Computed pixel width in Arial 20px")
    fits_desktop: bool = Field(..., description="True if title is <= 600px")
    fits_mobile: bool = Field(..., description="True if title is <= 540px")
    strategy: str = Field(..., description="Optimization technique applied")


class TitleOptimizeResponse(BaseModel):
    """Collection of high-CTR title variations guaranteed within pixel boundaries."""
    model_config = ConfigDict(extra="forbid")

    original_title: str = Field(..., description="Original input title")
    original_pixel_width: float = Field(..., ge=0.0, description="Original pixel width in Arial 20px")
    variations: List[TitleVariation] = Field(..., description="List of generated title options")
    recommendations: List[str] = Field(..., description="Actionable title tag best practices")


class SerpStandardsCatalogResponse(BaseModel):
    """Authoritative reference of Google SERP display limits and CTR benchmarks."""
    model_config = ConfigDict(extra="forbid")

    pixel_limits: Dict[str, Dict[str, float]] = Field(..., description="Pixel width boundaries for desktop and mobile")
    ctr_power_words: List[str] = Field(..., description="Recognized emotional and authority power words that increase CTR")
    ctr_penalties: Dict[str, str] = Field(..., description="SERP anti-patterns that depress click-through rate")
    rich_snippet_types: Dict[str, str] = Field(..., description="Supported rich snippet schema types and display features")
    best_practices: List[str] = Field(..., description="Authoritative guidelines for snippet optimization")


# ============================================================================
# TASK-103: Core Web Vitals RUM, INP & LoAF Diagnostic Engine Schemas
# ============================================================================

class CwvMetricType(str, Enum):
    """Core Web Vitals and performance diagnostic metric types."""
    INP = "INP"
    LCP = "LCP"
    CLS = "CLS"
    FCP = "FCP"
    TTFB = "TTFB"
    LOAF = "LOAF"


class CwvRating(str, Enum):
    """General Core Web Vitals rating tier."""
    GOOD = "good"
    NEEDS_IMPROVEMENT = "needs_improvement"
    POOR = "poor"


class InpRating(str, Enum):
    """Google Web Vitals official INP rating status."""
    GOOD = "good"                          # <= 200ms
    NEEDS_IMPROVEMENT = "needs_improvement"  # > 200ms and <= 500ms
    POOR = "poor"                            # > 500ms


class InpBottleneckSubpart(str, Enum):
    """Primary bottleneck phase of user interaction latency."""
    INPUT_DELAY = "input_delay"                  # Waiting for main thread to be free
    PROCESSING_DURATION = "processing_duration"  # Executing JS event handler callbacks
    PRESENTATION_DELAY = "presentation_delay"    # Layout, style recalc, paint & composite
    BALANCED = "balanced"                        # Distributed without single dominant factor


class LoafInvokerType(str, Enum):
    """W3C Long Animation Frame (LoAF) invoker type classification."""
    EVENT_LISTENER = "event-listener"
    USER_CALLBACK = "user-callback"
    RESOLVE_PROMISE = "resolve-promise"
    REJECT_PROMISE = "reject-promise"
    CLASSIC_SCRIPT = "classic-script"
    MODULE_SCRIPT = "module-script"
    UNKNOWN = "unknown"


class InpSubpartTimings(BaseModel):
    """Decomposition of user interaction latency into discrete subparts."""
    model_config = ConfigDict(extra="forbid")

    input_delay_ms: float = Field(..., ge=0.0, description="Queuing delay before first event listener executes (ms)")
    processing_duration_ms: float = Field(..., ge=0.0, description="Total execution time of event handler callbacks (ms)")
    presentation_delay_ms: float = Field(..., ge=0.0, description="Frame presentation, style recalc, layout and paint delay (ms)")
    total_duration_ms: float = Field(..., ge=0.0, description="Total Interaction to Next Paint latency (ms)")
    dominant_subpart: InpBottleneckSubpart = Field(..., description="Primary subpart contributing to interaction latency")


class LoafScriptAttribution(BaseModel):
    """Script execution record captured by Long Animation Frames API."""
    model_config = ConfigDict(extra="forbid")

    source_url: str = Field(..., description="Script source URL or inline location")
    function_name: Optional[str] = Field(None, description="Invoked JavaScript function or entrypoint name")
    invoker_type: LoafInvokerType = Field(LoafInvokerType.UNKNOWN, description="Type of callback or script invoker")
    execution_duration_ms: float = Field(..., ge=0.0, description="Execution duration of this script block (ms)")
    is_third_party: bool = Field(False, description="True if script origin is external/third-party")


class LoafEntry(BaseModel):
    """Long Animation Frame (LoAF) event entry (>50ms frame duration)."""
    model_config = ConfigDict(extra="forbid")

    frame_duration_ms: float = Field(..., ge=0.0, description="Total animation frame duration in milliseconds")
    blocking_duration_ms: float = Field(..., ge=0.0, description="Sum of task chunks exceeding 50ms (ms)")
    style_and_layout_duration_ms: float = Field(0.0, ge=0.0, description="Time spent in style recalculation and layout (ms)")
    render_start_delay_ms: float = Field(0.0, ge=0.0, description="Time from frame start to render execution start (ms)")
    scripts: List[LoafScriptAttribution] = Field(default_factory=list, description="Scripts attributed to this long frame")


class RumInteractionSample(BaseModel):
    """Individual real-user interaction measurement recorded in the field."""
    model_config = ConfigDict(extra="forbid")

    interaction_id: str = Field(..., description="Unique ID of the interaction gesture")
    event_type: str = Field(..., description="Event type, e.g. 'pointerdown', 'click', 'keydown'")
    target_element_selector: Optional[str] = Field(None, description="CSS selector or descriptor of interaction target")
    timestamp_ms: Optional[float] = Field(None, ge=0.0, description="Session timestamp of interaction in milliseconds")
    subpart_timings: InpSubpartTimings = Field(..., description="Decomposed timings for this interaction")
    associated_loaf_entries: List[LoafEntry] = Field(default_factory=list, description="LoAF entries overlapping this interaction")


class InpSessionSummary(BaseModel):
    """Single page visit session INP evaluation with outlier protection."""
    model_config = ConfigDict(extra="forbid")

    session_id: str = Field(..., description="Session identifier")
    interaction_count: int = Field(..., ge=0, description="Total interactions logged during this session")
    session_inp_ms: float = Field(..., ge=0.0, description="Calculated session INP after 98th-percentile outlier drop (ms)")
    worst_interaction_id: Optional[str] = Field(None, description="Interaction ID determining the session INP")
    worst_interaction_event: Optional[str] = Field(None, description="Event type of the worst interaction")
    worst_target_element: Optional[str] = Field(None, description="Target DOM selector of worst interaction")
    session_rating: InpRating = Field(..., description="Rating status of this session's INP")


class InpDiagnosticAnalysis(BaseModel):
    """Aggregated field RUM diagnostic analysis across user sessions."""
    model_config = ConfigDict(extra="forbid")

    p75_inp_ms: float = Field(..., ge=0.0, description="75th percentile INP across all evaluated sessions (ms)")
    p90_inp_ms: float = Field(..., ge=0.0, description="90th percentile INP across all evaluated sessions (ms)")
    overall_rating: InpRating = Field(..., description="Official CrUX assessment based on p75 threshold")
    total_sessions_evaluated: int = Field(..., ge=0, description="Number of user sessions analyzed")
    total_interactions_evaluated: int = Field(..., ge=0, description="Total interaction gestures processed")
    good_percentage: float = Field(..., ge=0.0, le=100.0, description="Percentage of sessions with Good INP (<=200ms)")
    needs_improvement_percentage: float = Field(..., ge=0.0, le=100.0, description="Percentage of sessions needing improvement")
    poor_percentage: float = Field(..., ge=0.0, le=100.0, description="Percentage of sessions with Poor INP (>500ms)")
    primary_bottleneck_subpart: InpBottleneckSubpart = Field(..., description="Dominant bottleneck across the corpus")
    average_subparts: InpSubpartTimings = Field(..., description="Mean subpart latency decomposition")
    worst_offending_element_selectors: List[Dict[str, Any]] = Field(default_factory=list, description="DOM elements with highest interaction latency")
    top_culprit_scripts: List[Dict[str, Any]] = Field(default_factory=list, description="Scripts contributing most blocking duration via LoAF")
    loaf_blocking_ratio: float = Field(..., ge=0.0, le=1.0, description="Ratio of total blocking duration to total frame duration")


class RumAuditRequest(BaseModel):
    """Request to evaluate a corpus of real-user interaction samples for INP and LoAF health."""
    model_config = ConfigDict(extra="forbid")

    url: str = Field(..., description="Target webpage URL audited")
    device_type: Optional[str] = Field("all", description="Filter by device: 'mobile', 'desktop', 'tablet', or 'all'")
    session_samples: List[List[RumInteractionSample]] = Field(
        default_factory=list,
        description="List of user sessions, where each session is a list of interaction samples",
    )
    interaction_samples: Optional[List[RumInteractionSample]] = Field(
        default_factory=list,
        description="Flat list of interaction samples (treated as a single session if session_samples is empty)",
    )


class RumAuditResponse(BaseModel):
    """Full RUM Core Web Vitals audit response with INP and LoAF attribution."""
    model_config = ConfigDict(extra="forbid")

    url: str = Field(..., description="Audited page URL")
    device_type: str = Field(..., description="Evaluated device scope")
    overall_rating: InpRating = Field(..., description="CrUX-aligned INP rating")
    inp_analysis: InpDiagnosticAnalysis = Field(..., description="Detailed statistical and subpart diagnostics")
    actionable_remediations: List[str] = Field(..., description="Tailored engineering remediations based on bottlenecks")
    rum_data_sufficiency: bool = Field(..., description="True if sample size meets statistical confidence threshold")
    summary: str = Field(..., description="Executive summary of INP performance and LoAF findings")
    analyzed_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))


class SingleInteractionAuditRequest(BaseModel):
    """Request to analyze a single interaction gesture in detail."""
    model_config = ConfigDict(extra="forbid")

    interaction: RumInteractionSample = Field(..., description="Interaction sample with subparts and LoAF entries")


class SingleInteractionAuditResponse(BaseModel):
    """Detailed attribution and remediation for a single interaction gesture."""
    model_config = ConfigDict(extra="forbid")

    interaction_id: str = Field(..., description="Interaction identifier")
    total_duration_ms: float = Field(..., description="Total interaction latency (ms)")
    rating: InpRating = Field(..., description="Interaction performance rating")
    dominant_subpart: InpBottleneckSubpart = Field(..., description="Dominant bottleneck subpart")
    subpart_breakdown_percentages: Dict[str, float] = Field(..., description="Percentage contribution of each subpart")
    loaf_attribution_summary: Dict[str, Any] = Field(..., description="Summary of correlated LoAF scripts and blocking time")
    immediate_remediations: List[str] = Field(..., description="Specific code fixes for this interaction")


class LoafStandardsCatalogResponse(BaseModel):
    """Authoritative reference of Google CrUX INP standards and W3C LoAF specifications."""
    model_config = ConfigDict(extra="forbid")

    crux_inp_thresholds: Dict[str, Any] = Field(..., description="Official Google thresholds for Good, Needs Improvement, Poor")
    subpart_target_budgets: Dict[str, Any] = Field(..., description="Recommended maximum budget allocations for subparts")
    loaf_spec_parameters: Dict[str, Any] = Field(..., description="W3C Long Animation Frame API parameters and thresholds")
    remediation_code_patterns: Dict[str, str] = Field(..., description="Production-ready code snippets (scheduler.yield, debouncing, etc.)")
    best_practices: List[str] = Field(..., description="Strategic recommendations for optimizing INP")


class LoafFrameEntry(BaseModel):
    """Entry describing a single frame timing observed by LoAF API."""
    model_config = ConfigDict(extra="forbid")

    frame_duration_ms: float = Field(..., ge=0.0, description="Total duration of the animation frame in ms")
    blocking_duration_ms: float = Field(..., ge=0.0, description="Duration in excess of 50ms (ms)")
    style_and_layout_duration_ms: float = Field(0.0, ge=0.0, description="Time spent in style recalculation and layout")
    render_start_delay_ms: float = Field(0.0, ge=0.0, description="Delay before rendering work started")
    scripts: List[LoafScriptAttribution] = Field(default_factory=list, description="Attributed script executions")


class LoafAuditRequest(BaseModel):
    """Request to audit a batch of Long Animation Frame entries."""
    model_config = ConfigDict(extra="forbid")

    frames: List[LoafFrameEntry] = Field(default_factory=list, description="Observed frame entries")


class LoafAuditResponse(BaseModel):
    """Diagnostic response for audited Long Animation Frame entries."""
    model_config = ConfigDict(extra="forbid")

    total_frames: int = Field(..., ge=0, description="Total frames processed")
    long_animation_frames_count: int = Field(..., ge=0, description="Frames exceeding 50ms threshold")
    total_blocking_duration_ms: float = Field(..., ge=0.0, description="Sum of blocking duration across frames (ms)")
    max_frame_duration_ms: float = Field(..., ge=0.0, description="Longest frame duration (ms)")
    average_style_layout_ms: float = Field(..., ge=0.0, description="Mean style and layout duration (ms)")
    forced_reflow_detected: bool = Field(..., description="True if layout thrashing / forced reflow detected")
    top_culprit_scripts: List[Dict[str, Any]] = Field(default_factory=list, description="Scripts contributing most execution time")
    remediations: List[str] = Field(..., description="Actionable recommendations to eliminate long frames")
    summary: str = Field(..., description="Executive summary of LoAF audit")


class RumBeaconEntry(BaseModel):
    """Raw Core Web Vital beacon collected from real-user sessions."""
    model_config = ConfigDict(extra="forbid")

    metric_name: str = Field(..., description="Metric identifier, e.g. 'INP', 'LCP', 'CLS', 'FCP', 'TTFB'")
    value: float = Field(..., ge=0.0, description="Measured metric value")
    device_type: Optional[str] = Field("unknown", description="User device: 'mobile', 'desktop', 'tablet'")
    connection_type: Optional[str] = Field(None, description="Effective connection type: '4g', '5g', 'wifi', etc.")
    page_url: Optional[str] = Field(None, description="Target URL measured")
    timestamp_ms: Optional[float] = Field(None, ge=0.0, description="Timestamp of collection")


class RumMetricSummary(BaseModel):
    """Statistical distribution summary for a single Core Web Vital metric."""
    model_config = ConfigDict(extra="forbid")

    metric_name: str = Field(..., description="Metric name")
    sample_count: int = Field(..., ge=0, description="Number of observed measurements")
    p50: float = Field(..., ge=0.0, description="50th percentile (median)")
    p75: float = Field(..., ge=0.0, description="75th percentile (Google CrUX compliance threshold)")
    p90: float = Field(..., ge=0.0, description="90th percentile")
    p95: float = Field(..., ge=0.0, description="95th percentile")
    min_value: float = Field(..., ge=0.0, description="Minimum observed value")
    max_value: float = Field(..., ge=0.0, description="Maximum observed value")
    rating: CwvRating = Field(..., description="CrUX rating based on p75 value")


class RumAggregationRequest(BaseModel):
    """Request to aggregate a batch of real-user Core Web Vitals beacons."""
    model_config = ConfigDict(extra="forbid")

    beacons: List[RumBeaconEntry] = Field(..., min_length=1, description="List of raw CWV beacons")


class RumAggregationResponse(BaseModel):
    """Aggregated Core Web Vitals distribution and Google Page Experience status."""
    model_config = ConfigDict(extra="forbid")

    total_beacons: int = Field(..., ge=0, description="Total beacons aggregated")
    metrics_summary: Dict[str, RumMetricSummary] = Field(..., description="Distribution summary per metric")
    google_page_experience_status: str = Field(..., description="'PASS' if p75 of LCP, INP, CLS are Good, else 'FAIL'")
    failing_metrics: List[str] = Field(default_factory=list, description="List of metrics failing Good thresholds")
    device_breakdown: Dict[str, int] = Field(default_factory=dict, description="Beacon count per device category")
    connection_breakdown: Dict[str, int] = Field(default_factory=dict, description="Beacon count per connection category")
    summary: str = Field(..., description="Executive summary of CWV aggregation and ranking eligibility")


# ---------------------------------------------------------------------------
# Vector Embeddings, Cross-Lingual Search & KG Entity Disambiguation (TASK-105)
# ---------------------------------------------------------------------------

class KnowledgeGraphEntityType(str, Enum):
    """Supported Knowledge Graph entity types."""
    PERSON = "Person"
    ORGANIZATION = "Organization"
    PLACE = "Place"
    PRODUCT = "Product"
    EVENT = "Event"
    CREATIVE_WORK = "CreativeWork"
    MEDICAL_ENTITY = "MedicalEntity"
    CONCEPT = "Concept"
    OTHER = "Other"


class DisambiguationCandidate(BaseModel):
    """Candidate entity link with confidence and authoritative Knowledge Graph identifiers."""
    model_config = ConfigDict(extra="forbid")

    label: str = Field(..., description="Canonical entity label")
    qid: Optional[str] = Field(None, description="Wikidata item identifier, e.g. 'Q42'")
    schema_type: str = Field(..., description="Schema.org @type name, e.g. 'Corporation', 'Person'")
    wikipedia_url: Optional[str] = Field(None, description="Canonical Wikipedia article URL")
    google_kg_id: Optional[str] = Field(None, description="Google Knowledge Graph Search ID, e.g. '/m/0...'/")
    description: Optional[str] = Field(None, description="Brief disambiguation summary")
    confidence: float = Field(..., ge=0.0, le=1.0, description="Match confidence score between 0.0 and 1.0")
    match_reasons: List[str] = Field(default_factory=list, description="List of criteria supporting this candidate")
    aliases: List[str] = Field(default_factory=list, description="Alternative names or acronyms")


class ExtractedEntity(BaseModel):
    """Recognized entity mention within document text."""
    model_config = ConfigDict(extra="forbid")

    text: str = Field(..., description="Exact entity mention substring in text")
    normalized_name: str = Field(..., description="Standardized canonical name")
    entity_type: KnowledgeGraphEntityType = Field(..., description="Categorized entity type")
    start_char: int = Field(..., ge=0, description="Zero-indexed start character offset")
    end_char: int = Field(..., ge=0, description="Zero-indexed end character offset")
    salience_score: float = Field(..., ge=0.0, le=100.0, description="Entity importance / topical centrality score (0-100)")
    frequency: int = Field(..., ge=1, description="Number of occurrences within the text")
    in_heading: bool = Field(False, description="True if mentioned in H1-H4 heading tags")
    in_title: bool = Field(False, description="True if mentioned in page title tag")
    primary_disambiguation: Optional[DisambiguationCandidate] = Field(None, description="Highest-confidence disambiguation candidate")
    alternative_candidates: List[DisambiguationCandidate] = Field(default_factory=list, description="Other possible disambiguation candidates")


class EntityAuditRequest(BaseModel):
    """Request to extract and disambiguate Knowledge Graph entities from content."""
    model_config = ConfigDict(extra="forbid")

    text: str = Field(..., min_length=1, description="Text or HTML content to analyze")
    title: Optional[str] = Field(None, description="Document title for salience weighting")
    page_url: Optional[str] = Field(None, description="Document URL")
    headings: Optional[List[str]] = Field(default_factory=list, description="List of heading texts on the page")
    generate_jsonld: bool = Field(True, description="Whether to generate Schema.org JSON-LD @graph snippet")
    min_confidence: float = Field(0.2, ge=0.0, le=1.0, description="Minimum candidate confidence filter")


class EntityAuditResponse(BaseModel):
    """Entity audit report with disambiguated entities, salience, and JSON-LD markup."""
    model_config = ConfigDict(extra="forbid")

    total_entities_found: int = Field(..., ge=0, description="Total entity mentions identified")
    unique_entities_count: int = Field(..., ge=0, description="Count of distinct entities identified")
    top_salient_entities: List[str] = Field(default_factory=list, description="Most prominent entities ranked by salience")
    entities: List[ExtractedEntity] = Field(default_factory=list, description="List of recognized and disambiguated entities")
    entity_density_per_100w: float = Field(..., ge=0.0, description="Entity density per 100 words of content")
    jsonld_schema_graph: Optional[Dict[str, Any]] = Field(None, description="Schema.org JSON-LD @graph with sameAs references")
    knowledge_graph_readiness_score: float = Field(..., ge=0.0, le=100.0, description="Readiness for Knowledge Graph indexing (0-100)")
    recommendations: List[str] = Field(default_factory=list, description="Actionable entity SEO recommendations")


class CrossLingualEntityParity(BaseModel):
    """Individual entity status across source and target language texts."""
    model_config = ConfigDict(extra="forbid")

    entity_label: str = Field(..., description="Canonical entity label")
    source_present: bool = Field(..., description="True if entity exists in source text")
    target_present: bool = Field(..., description="True if entity exists in target translated text")
    status: str = Field(..., description="'PRESERVED', 'DROPPED', or 'ADDED'")
    wikidata_qid: Optional[str] = Field(None, description="Wikidata QID for language-agnostic alignment")
    similarity_score: float = Field(..., ge=0.0, le=100.0, description="Match confidence or semantic equivalence")


class CrossLingualParityRequest(BaseModel):
    """Request to assess semantic and entity parity between two localized texts."""
    model_config = ConfigDict(extra="forbid")

    source_text: str = Field(..., min_length=1, description="Original source content")
    source_lang: str = Field(..., min_length=2, max_length=10, description="Source language tag, e.g. 'en', 'en-US'")
    target_text: str = Field(..., min_length=1, description="Localized or translated content")
    target_lang: str = Field(..., min_length=2, max_length=10, description="Target language tag, e.g. 'de', 'es-ES'")
    hreflang_expected: bool = Field(True, description="True if pages belong to an hreflang cluster")


class CrossLingualParityResponse(BaseModel):
    """Report evaluating entity preservation and semantic fidelity across localized versions."""
    model_config = ConfigDict(extra="forbid")

    source_lang: str = Field(..., description="Source language code")
    target_lang: str = Field(..., description="Target language code")
    source_entity_count: int = Field(..., ge=0, description="Count of entities in source")
    target_entity_count: int = Field(..., ge=0, description="Count of entities in target")
    preserved_entity_count: int = Field(..., ge=0, description="Count of entities successfully preserved")
    dropped_entities: List[str] = Field(default_factory=list, description="Entities missing from target version")
    added_entities: List[str] = Field(default_factory=list, description="Entities added into target version")
    semantic_parity_score: float = Field(..., ge=0.0, le=100.0, description="Entity preservation score (0-100)")
    cross_lingual_vector_similarity: float = Field(..., ge=0.0, le=100.0, description="Vector cosine similarity (0-100)")
    hreflang_parity_status: str = Field(..., description="'OPTIMAL', 'ACCEPTABLE', 'DEGRADED', 'CRITICAL'")
    entity_parity_details: List[CrossLingualEntityParity] = Field(default_factory=list, description="Entity breakdown")
    recommendations: List[str] = Field(default_factory=list, description="Remediation steps for international SEO parity")


class SemanticSimilarityRequest(BaseModel):
    """Request to compute dense vector representation and cosine similarity between two texts."""
    model_config = ConfigDict(extra="forbid")

    text_a: str = Field(..., min_length=1, description="First text input")
    text_b: str = Field(..., min_length=1, description="Second text input")
    dimension: int = Field(256, ge=64, le=1024, description="Embedding vector dimensionality")


class SemanticSimilarityResponse(BaseModel):
    """Cosine similarity, semantic drift, and vocabulary overlap analysis."""
    model_config = ConfigDict(extra="forbid")

    cosine_similarity: float = Field(..., ge=-1.0, le=1.0, description="Raw cosine similarity [-1.0 to 1.0]")
    similarity_percentage: float = Field(..., ge=0.0, le=100.0, description="Normalized similarity percentage [0-100%]")
    semantic_drift_score: float = Field(..., ge=0.0, le=100.0, description="Semantic drift / divergence score [0-100%]")
    shared_topical_tokens: List[str] = Field(default_factory=list, description="Key shared terms and concepts")
    divergent_tokens_a: List[str] = Field(default_factory=list, description="Distinctive terms in text A")
    divergent_tokens_b: List[str] = Field(default_factory=list, description="Distinctive terms in text B")
    interpretation: str = Field(..., description="Verbal assessment of semantic alignment")


class EntityKnowledgeGraphCatalogResponse(BaseModel):
    """Authoritative Knowledge Graph ontology catalog and standards."""
    model_config = ConfigDict(extra="forbid")

    supported_types: List[str] = Field(default_factory=list, description="Supported Schema.org and KG types")
    entity_count: int = Field(..., ge=0, description="Number of cataloged authoritative entities")
    authoritative_registries: List[str] = Field(default_factory=list, description="Referenced registries")
    standards: Dict[str, Any] = Field(default_factory=dict, description="Best practice rules and thresholds")


# ============================================================================
# TASK-106: Server-Timing, HTTP 103 Early Hints & Resource Hints Schemas
# ============================================================================

class ResourceHintType(str, Enum):
    """Supported W3C and HTML resource hint types."""
    PRELOAD = "preload"
    PRECONNECT = "preconnect"
    PREFETCH = "prefetch"
    DNS_PREFETCH = "dns-prefetch"
    MODULEPRELOAD = "modulepreload"
    PRERENDER = "prerender"


class ServerTimingMetric(BaseModel):
    """A parsed metric from a W3C Server-Timing header."""
    model_config = ConfigDict(extra="forbid")

    name: str = Field(..., min_length=1, description="Metric identifier/slug")
    duration_ms: Optional[float] = Field(None, ge=0.0, description="Duration in milliseconds")
    description: Optional[str] = Field(None, description="Human-readable description or status")
    category: str = Field(default="other", description="Classified category (database, caching, rendering, auth, upstream_network, other)")


class ServerTimingAuditRequest(BaseModel):
    """Request to parse and audit W3C Server-Timing header against TTFB."""
    model_config = ConfigDict(extra="forbid")

    server_timing_header: str = Field(..., min_length=1, description="Raw Server-Timing header value")
    ttfb_ms: Optional[float] = Field(None, ge=0.0, description="Measured client-side Time to First Byte in ms")
    threshold_slow_server_ms: float = Field(default=500.0, gt=0.0, description="Threshold above which server duration is deemed slow")


class ServerTimingAuditResponse(BaseModel):
    """Diagnostic audit results for server-side execution timing."""
    model_config = ConfigDict(extra="forbid")

    metrics: List[ServerTimingMetric] = Field(default_factory=list, description="Parsed individual timing metrics")
    total_server_duration_ms: float = Field(..., ge=0.0, description="Cumulative execution time reported by server")
    ttfb_ms: Optional[float] = Field(None, description="Client TTFB if provided")
    server_to_ttfb_ratio: Optional[float] = Field(None, description="Ratio of server execution time to TTFB")
    dominant_stage: Optional[str] = Field(None, description="Category consuming the greatest portion of server time")
    stage_breakdown_ms: Dict[str, float] = Field(default_factory=dict, description="Duration breakdown by category in ms")
    stage_breakdown_pct: Dict[str, float] = Field(default_factory=dict, description="Percentage breakdown by category")
    status: str = Field(..., description="Server health status: OPTIMAL, ACCEPTABLE, DEGRADED, CRITICAL")
    issues_found: List[str] = Field(default_factory=list, description="Performance anti-patterns or delays detected")
    recommendations: List[str] = Field(default_factory=list, description="Actionable server optimization steps")


class ResourceHintItem(BaseModel):
    """An individual resource hint declared in HTML or HTTP headers."""
    model_config = ConfigDict(extra="forbid")

    url: str = Field(..., min_length=1, description="Resource URL or domain")
    hint_type: ResourceHintType = Field(..., description="Type of hint (preload, preconnect, etc.)")
    as_attribute: Optional[str] = Field(None, description="The 'as' attribute (style, script, font, image, etc.)")
    crossorigin: Optional[str] = Field(None, description="CORS setting (anonymous, use-credentials, or None)")
    is_render_blocking: bool = Field(default=False, description="Whether this resource blocks first render")
    transfer_size_kb: Optional[float] = Field(None, ge=0.0, description="Resource byte size in KB")
    issues: List[str] = Field(default_factory=list, description="Detected configuration issues on this hint")


class CriticalRequestNode(BaseModel):
    """A node in the critical request dependency graph."""
    model_config = ConfigDict(extra="forbid")

    url: str = Field(..., min_length=1, description="Resource URL")
    resource_type: str = Field(default="other", description="Type: style, script, font, image, document")
    depth: int = Field(default=1, ge=1, description="Chain depth level from initial document")
    duration_ms: float = Field(default=50.0, ge=0.0, description="Estimated or observed download duration")
    transfer_size_kb: float = Field(default=10.0, ge=0.0, description="Transfer size in KB")
    is_render_blocking: bool = Field(default=True, description="Whether resource blocks rendering")
    children: List[Dict[str, Any]] = Field(default_factory=list, description="Dependent child resources")


class ResourceHintAuditRequest(BaseModel):
    """Request to audit HTML resource hints, Link headers, and critical request chains."""
    model_config = ConfigDict(extra="forbid")

    html_content: Optional[str] = Field(None, description="Raw HTML string containing <link> tags")
    link_headers: Optional[List[str]] = Field(None, description="List of raw HTTP Link header strings")
    hints: Optional[List[ResourceHintItem]] = Field(None, description="Directly supplied hint items")
    critical_chain: Optional[List[CriticalRequestNode]] = Field(None, description="Optional Critical Request Chain nodes")


class ResourceHintAuditResponse(BaseModel):
    """Audit analysis of resource hints, anti-patterns, and critical paths."""
    model_config = ConfigDict(extra="forbid")

    total_hints_found: int = Field(..., ge=0, description="Total resource hints analyzed")
    hint_type_breakdown: Dict[str, int] = Field(default_factory=dict, description="Counts by hint type")
    detected_hints: List[ResourceHintItem] = Field(default_factory=list, description="Processed hint items with status")
    preconnect_origins: List[str] = Field(default_factory=list, description="Unique preconnect host origins")
    critical_chain_depth: int = Field(default=1, ge=0, description="Max depth of critical request chain")
    critical_chain_transfer_kb: float = Field(default=0.0, ge=0.0, description="Total critical path byte weight in KB")
    critical_chain_estimated_latency_ms: float = Field(default=0.0, ge=0.0, description="Estimated serial latency of critical path")
    anti_patterns_detected: List[str] = Field(default_factory=list, description="Specific anti-patterns flagged")
    health_score: float = Field(..., ge=0.0, le=100.0, description="Composite health score (0-100)")
    health_status: str = Field(..., description="OPTIMAL, ACCEPTABLE, DEGRADED, CRITICAL")
    recommendations: List[str] = Field(default_factory=list, description="Actionable optimization guidance")


class EarlyHintsGenerationRequest(BaseModel):
    """Request to synthesize RFC 8297 Early Hints (HTTP 103) headers and server rules."""
    model_config = ConfigDict(extra="forbid")

    preload_styles: List[str] = Field(default_factory=list, description="Critical CSS stylesheet URLs to preload")
    preload_fonts: List[str] = Field(default_factory=list, description="Key web font URLs to preload")
    preload_scripts: List[str] = Field(default_factory=list, description="Critical scripts to preload or modulepreload")
    preconnect_origins: List[str] = Field(default_factory=list, description="Third-party origins to preconnect (e.g. fonts.gstatic.com)")
    prefetch_urls: List[str] = Field(default_factory=list, description="Next-route assets to prefetch")


class EarlyHintsGenerationResponse(BaseModel):
    """Synthesized RFC 8297 Link headers and server configuration snippets."""
    model_config = ConfigDict(extra="forbid")

    rfc8297_link_header: str = Field(..., description="Raw RFC 8297 Link header string for HTTP 103")
    link_elements_html: List[str] = Field(default_factory=list, description="HTML <link> tags for head inclusion")
    cloudflare_workers_snippet: str = Field(..., description="Cloudflare Workers 103 Early Hints code")
    nginx_conf_snippet: str = Field(..., description="Nginx reverse proxy / early_hints directive")
    apache_htaccess_snippet: str = Field(..., description="Apache Header add Link snippet")
    nextjs_headers_snippet: str = Field(..., description="Next.js next.config.js headers array")


class ServerTimingStandardsResponse(BaseModel):
    """Authoritative reference standards for W3C Server-Timing and HTTP 103."""
    model_config = ConfigDict(extra="forbid")

    w3c_server_timing_spec: Dict[str, Any] = Field(default_factory=dict, description="W3C Server-Timing specification details")
    rfc8297_early_hints_spec: Dict[str, Any] = Field(default_factory=dict, description="RFC 8297 Early Hints details")
    resource_hint_rules: Dict[str, Any] = Field(default_factory=dict, description="Chromium / Web standards hint guidelines")
    ttfb_thresholds_ms: Dict[str, float] = Field(default_factory=dict, description="Core Web Vitals TTFB benchmarks")
    best_practices: List[str] = Field(default_factory=list, description="Key architectural guidelines")


# ============================================================================
# TASK-107: XML Sitemap Index & Multi-Type Extension Deep Audit Engine Schemas
# ============================================================================

class SitemapType(str, Enum):
    """Sitemap document type."""
    URLSET = "urlset"
    SITEMAP_INDEX = "sitemapindex"


class SitemapExtensionType(str, Enum):
    """Supported specialized Google and W3C sitemap extensions."""
    STANDARD = "standard"
    IMAGE = "image"
    VIDEO = "video"
    NEWS = "news"
    HREFLANG = "hreflang"


class SitemapImageEntry(BaseModel):
    """Google Image Sitemap extension item."""
    model_config = ConfigDict(extra="forbid")

    loc: str = Field(..., description="Target image URL")
    caption: Optional[str] = Field(None, description="Image caption or alt description")
    geo_location: Optional[str] = Field(None, description="Geographic location of image")
    title: Optional[str] = Field(None, description="Title of the image")
    license: Optional[str] = Field(None, description="URL pointing to image copyright license")


class SitemapVideoEntry(BaseModel):
    """Google Video Sitemap extension item."""
    model_config = ConfigDict(extra="forbid")

    thumbnail_loc: str = Field(..., description="Thumbnail image URL for the video")
    title: str = Field(..., description="Video title")
    description: str = Field(..., description="Video description")
    content_loc: Optional[str] = Field(None, description="Direct URL to video media file (mp4, webm)")
    player_loc: Optional[str] = Field(None, description="Embed player URL (iframe player)")
    duration_seconds: Optional[int] = Field(None, ge=1, le=28800, description="Duration in seconds (1 to 28,800)")
    publication_date: Optional[str] = Field(None, description="ISO 8601 publication date")
    expiration_date: Optional[str] = Field(None, description="ISO 8601 expiration date")
    family_friendly: Optional[bool] = Field(True, description="Whether video is safe for all audiences")
    live: Optional[bool] = Field(False, description="Whether the video is a live stream")


class SitemapNewsEntry(BaseModel):
    """Google News Sitemap extension item."""
    model_config = ConfigDict(extra="forbid")

    publication_name: str = Field(..., description="Name of news publication (matching Google News Center)")
    publication_language: str = Field(..., description="ISO 639-1 two-letter language code (e.g. 'en', 'es')")
    publication_date: str = Field(..., description="ISO 8601 publication timestamp (must be within last 48 hours)")
    title: str = Field(..., description="Title of news article")


class SitemapHreflangEntry(BaseModel):
    """W3C XHTML alternate hreflang entry."""
    model_config = ConfigDict(extra="forbid")

    hreflang: str = Field(..., description="Language/region code (e.g. 'en-us', 'de', 'x-default')")
    href: str = Field(..., description="Absolute URL of alternate version")


class SitemapAuditUrlEntry(BaseModel):
    """Standard XML sitemap <url> entry with optional extension attachments."""
    model_config = ConfigDict(extra="forbid")

    loc: str = Field(..., description="Target page URL")
    lastmod: Optional[str] = Field(None, description="W3C Datetime / ISO 8601 last modified date")
    changefreq: Optional[str] = Field(None, description="always, hourly, daily, weekly, monthly, yearly, never")
    priority: Optional[float] = Field(None, ge=0.0, le=1.0, description="Priority score between 0.0 and 1.0")
    images: List[SitemapImageEntry] = Field(default_factory=list, description="Associated image extension entries")
    videos: List[SitemapVideoEntry] = Field(default_factory=list, description="Associated video extension entries")
    news: Optional[SitemapNewsEntry] = Field(None, description="Associated news extension entry")
    hreflang_alternates: List[SitemapHreflangEntry] = Field(default_factory=list, description="Hreflang alternate variants")
    issues: List[str] = Field(default_factory=list, description="Issues detected on this specific entry")


class SitemapIndexEntry(BaseModel):
    """XML sitemap index <sitemap> entry."""
    model_config = ConfigDict(extra="forbid")

    loc: str = Field(..., description="Sub-sitemap URL")
    lastmod: Optional[str] = Field(None, description="W3C Datetime / ISO 8601 last modified date")
    issues: List[str] = Field(default_factory=list, description="Issues detected on this sitemap entry")


class SitemapParseRequest(BaseModel):
    """Request to parse and validate an XML sitemap or sitemap index."""
    model_config = ConfigDict(extra="forbid")

    xml_content: str = Field(..., description="Raw XML string of the sitemap or sitemap index")
    sitemap_url: Optional[str] = Field(None, description="Source URL of sitemap (for relative URL resolution)")
    file_size_bytes: Optional[int] = Field(None, description="Actual transfer size in bytes")


class SitemapParseResponse(BaseModel):
    """Audit analysis and parsed contents of an XML sitemap or sitemap index."""
    model_config = ConfigDict(extra="forbid")

    sitemap_type: SitemapType = Field(..., description="urlset or sitemapindex")
    total_urls_or_sitemaps: int = Field(..., description="Total child entries parsed")
    extensions_detected: List[SitemapExtensionType] = Field(default_factory=list, description="Detected extensions")
    urls: List[SitemapAuditUrlEntry] = Field(default_factory=list, description="Parsed URL entries (if urlset)")
    sitemaps: List[SitemapIndexEntry] = Field(default_factory=list, description="Parsed sitemap entries (if index)")
    is_valid_xml: bool = Field(..., description="Whether XML syntax parsed without fatal errors")
    syntax_errors: List[str] = Field(default_factory=list, description="XML parser errors")
    schema_violations: List[str] = Field(default_factory=list, description="Violations of Sitemaps 0.9 or extension rules")
    uncompressed_size_bytes: int = Field(..., description="Calculated UTF-8 byte size of XML content")
    health_score: float = Field(..., ge=0.0, le=100.0, description="Health score (0-100)")
    health_status: str = Field(..., description="OPTIMAL, ACCEPTABLE, DEGRADED, CRITICAL")
    recommendations: List[str] = Field(default_factory=list, description="Remediation steps")


class SitemapParityItem(BaseModel):
    """Crawled page metadata for canonical & indexability reconciliation."""
    model_config = ConfigDict(extra="forbid")

    url: str = Field(..., description="Crawled page URL")
    status_code: int = Field(200, description="HTTP status code (200, 301, 404, 500)")
    canonical_url: Optional[str] = Field(None, description="Target of rel=canonical tag if present")
    meta_robots: Optional[str] = Field(None, description="Meta robots / X-Robots-Tag directive (e.g. 'noindex, follow')")
    is_robots_allowed: bool = Field(True, description="Whether URL is allowed by robots.txt")


class SitemapParityAuditRequest(BaseModel):
    """Request to reconcile sitemap URLs against crawled indexability & canonical targets."""
    model_config = ConfigDict(extra="forbid")

    sitemap_urls: List[str] = Field(..., min_length=1, description="List of URLs extracted from sitemap")
    crawled_pages: List[SitemapParityItem] = Field(..., min_length=1, description="Crawled page states")


class SitemapParityAuditResponse(BaseModel):
    """Parity audit analysis isolating non-indexable waste in crawl budget."""
    model_config = ConfigDict(extra="forbid")

    total_sitemap_urls: int = Field(..., description="Count of URLs submitted in sitemap")
    valid_canonical_indexable_urls: int = Field(..., description="URLs that are 200 OK, self-canonical, and indexable")
    non_canonical_urls: List[str] = Field(default_factory=list, description="Sitemap URLs pointing canonical elsewhere")
    non_200_urls: Dict[str, List[str]] = Field(default_factory=dict, description="Status code to non-200 URLs mapping")
    noindex_urls: List[str] = Field(default_factory=list, description="Sitemap URLs blocked by noindex directives")
    robots_blocked_urls: List[str] = Field(default_factory=list, description="Sitemap URLs disallowed in robots.txt")
    duplicate_urls: List[str] = Field(default_factory=list, description="Duplicate URLs in sitemap")
    orphan_urls: List[str] = Field(default_factory=list, description="Crawled 200 indexable pages missing from sitemap")
    health_score: float = Field(..., ge=0.0, le=100.0, description="Crawl budget parity score (0-100)")
    health_status: str = Field(..., description="OPTIMAL, ACCEPTABLE, DEGRADED, CRITICAL")
    recommendations: List[str] = Field(default_factory=list, description="Remediation steps to prune sitemap waste")


class SitemapAuditGenerateRequest(BaseModel):
    """Request to programmatically generate clean XML sitemap or sitemap index with full extensions."""
    model_config = ConfigDict(extra="forbid")

    urls: List[SitemapAuditUrlEntry] = Field(default_factory=list, description="URL entries to serialize")
    sitemaps: List[SitemapIndexEntry] = Field(default_factory=list, description="Sitemap index entries to serialize")
    is_index: bool = Field(False, description="Whether to generate a <sitemapindex> instead of <urlset>")
    pretty_print: bool = Field(True, description="Whether to indent XML tags")


class SitemapAuditGenerateResponse(BaseModel):
    """Serialized XML sitemap and deployment recommendations."""
    model_config = ConfigDict(extra="forbid")

    xml_content: str = Field(..., description="Generated XML string")
    total_entries: int = Field(..., description="Count of entries serialized")
    estimated_size_bytes: int = Field(..., description="UTF-8 byte length")
    is_gzip_recommended: bool = Field(..., description="True if size > 10MB or > 10,000 entries")
    robots_txt_directive: str = Field(..., description="Standard robots.txt Sitemap declaration")


class SitemapStandardsResponse(BaseModel):
    """Authoritative reference specifications for Sitemaps 0.9 and Google extensions."""
    model_config = ConfigDict(extra="forbid")

    protocol_limits: Dict[str, Any] = Field(default_factory=dict, description="Sitemaps 0.9 hard limits")
    extension_schemas: Dict[str, Any] = Field(default_factory=dict, description="Google Image, Video, News namespaces")
    w3c_datetime_rules: Dict[str, Any] = Field(default_factory=dict, description="ISO 8601 / W3C Datetime specs")
    canonical_guidelines: List[str] = Field(default_factory=list, description="Best practices for sitemap crawl hygiene")
    compression_rules: Dict[str, Any] = Field(default_factory=dict, description="Gzip compression and transport specs")


# ==============================================================================
# TASK-108: Next-Gen Image Optimization, Responsive Breakpoints & CLS Schemas
# ==============================================================================


class ImageFormat(str, Enum):
    """Supported image file formats."""
    AVIF = "avif"
    WEBP = "webp"
    JPEG = "jpeg"
    PNG = "png"
    GIF = "gif"
    SVG = "svg"
    UNKNOWN = "unknown"


class ImageLoadingStrategy(str, Enum):
    """HTML loading attribute values."""
    LAZY = "lazy"
    EAGER = "eager"
    AUTO = "auto"


class ImageFetchPriority(str, Enum):
    """HTML fetchpriority attribute values."""
    HIGH = "high"
    LOW = "low"
    AUTO = "auto"


class ImageRiskLevel(str, Enum):
    """Risk tiers for layout shift and LCP impact."""
    OPTIMAL = "optimal"
    ACCEPTABLE = "acceptable"
    DEGRADED = "degraded"
    CRITICAL = "critical"


class ImageAuditItem(BaseModel):
    """Single image asset audit details."""
    model_config = ConfigDict(extra="forbid")

    url: str = Field(..., description="Image source URL or path")
    format: ImageFormat = Field(default=ImageFormat.UNKNOWN, description="Detected or declared image format")
    width: Optional[int] = Field(None, description="Explicit HTML/CSS width in pixels")
    height: Optional[int] = Field(None, description="Explicit HTML/CSS height in pixels")
    natural_width: Optional[int] = Field(None, description="Intrinsic/natural image width in pixels")
    natural_height: Optional[int] = Field(None, description="Intrinsic/natural image height in pixels")
    file_size_bytes: Optional[int] = Field(None, description="File size in bytes")
    alt_text: Optional[str] = Field(None, description="Image alt attribute content")
    is_hero_lcp: bool = Field(default=False, description="True if image is above the fold or LCP candidate")
    loading: ImageLoadingStrategy = Field(default=ImageLoadingStrategy.AUTO, description="HTML loading strategy")
    fetchpriority: ImageFetchPriority = Field(default=ImageFetchPriority.AUTO, description="HTML fetchpriority")
    has_aspect_ratio: bool = Field(default=False, description="True if CSS aspect-ratio is defined")
    is_decorative: bool = Field(default=False, description="True if alt='' or aria-hidden='true'")
    issues: List[str] = Field(default_factory=list, description="Specific performance, CLS, or SEO issues")
    potential_savings_bytes: int = Field(default=0, description="Estimated bytes saved via AVIF/WebP conversion")
    suggested_format: Optional[ImageFormat] = Field(None, description="Recommended modern image format")


class ImageAuditRequest(BaseModel):
    """Request to audit a collection of page images or media declarations."""
    model_config = ConfigDict(extra="forbid")

    page_url: str = Field(..., description="URL of the page containing the images")
    images: List[ImageAuditItem] = Field(..., description="List of images to audit")
    viewport_width: int = Field(default=1200, ge=320, le=3840, description="Viewport width in CSS pixels")


class ImageAuditResponse(BaseModel):
    """Comprehensive visual media performance and layout stability audit result."""
    model_config = ConfigDict(extra="forbid")

    page_url: str = Field(..., description="Target page URL audited")
    total_images: int = Field(..., description="Total images evaluated")
    total_bytes: int = Field(..., description="Total unoptimized media payload in bytes")
    total_potential_savings_bytes: int = Field(..., description="Total projected savings via next-gen formats")
    potential_savings_percentage: float = Field(..., description="Percentage of media weight reducible")
    unsized_images_count: int = Field(..., description="Images lacking explicit width/height causing CLS risk")
    cls_risk_score: float = Field(..., ge=0.0, le=100.0, description="Layout shift vulnerability (0=safe, 100=extreme shift)")
    hero_lcp_issues_count: int = Field(..., description="LCP hero images with anti-patterns")
    alt_issues_count: int = Field(..., description="Accessibility / SEO alt text defects")
    image_health_score: float = Field(..., ge=0.0, le=100.0, description="Composite visual media score (0-100)")
    health_status: ImageRiskLevel = Field(..., description="Risk categorization")
    audited_images: List[ImageAuditItem] = Field(..., description="Per-image audit assessments")
    recommendations: List[str] = Field(default_factory=list, description="Prioritized remediation actions")


class ResponsiveMarkupRequest(BaseModel):
    """Request to generate optimized modern responsive <picture> markup."""
    model_config = ConfigDict(extra="forbid")

    src: str = Field(..., description="Base original image source URL")
    alt: str = Field(default="", description="Accessible image description")
    width: int = Field(..., gt=0, description="Intrinsic/natural image width")
    height: int = Field(..., gt=0, description="Intrinsic/natural image height")
    is_hero: bool = Field(default=False, description="True if hero image above the fold")
    breakpoints: List[int] = Field(default_factory=lambda: [480, 768, 1200], description="Target viewport widths")
    sizes: Optional[str] = Field(None, description="Custom HTML sizes attribute string")


class ResponsiveMarkupResponse(BaseModel):
    """Generated standards-compliant responsive markup and CSS."""
    model_config = ConfigDict(extra="forbid")

    picture_html: str = Field(..., description="Synthesized HTML <picture> markup")
    preload_link_tag: Optional[str] = Field(None, description="Preload tag for LCP hero images")
    css_aspect_ratio: str = Field(..., description="Recommended CSS aspect-ratio rule")
    avif_srcset: str = Field(..., description="Generated AVIF srcset string")
    webp_srcset: str = Field(..., description="Generated WebP srcset string")


class ImageServerRulesRequest(BaseModel):
    """Request to generate server-side content negotiation rules."""
    model_config = ConfigDict(extra="forbid")

    server_type: str = Field(..., description="Server type: nginx, apache, or cloudflare")
    media_path_prefix: str = Field(default="/images/", description="URL path prefix where media is served")


class ImageServerRulesResponse(BaseModel):
    """Generated server content-negotiation configuration."""
    model_config = ConfigDict(extra="forbid")

    server_type: str = Field(..., description="Target server platform")
    config_content: str = Field(..., description="Configuration directives or worker script")
    documentation: str = Field(..., description="Deployment guidance")


class ImageStandardsResponse(BaseModel):
    """Authoritative standards, format compression ratios, and Core Web Vitals guidelines."""
    model_config = ConfigDict(extra="forbid")

    format_benchmarks: Dict[str, Any] = Field(default_factory=dict)
    lcp_optimization_rules: List[str] = Field(default_factory=list)
    cls_prevention_rules: List[str] = Field(default_factory=list)
    image_seo_guidelines: List[str] = Field(default_factory=list)


# ==============================================================================
# Local SEO, NAP Consistency, LocalBusiness Schema & Geo-Targeting Schemas (TASK-109)
# ==============================================================================

class LocalBusinessType(str, Enum):
    """Schema.org LocalBusiness types and specialized subtypes."""
    LOCAL_BUSINESS = "LocalBusiness"
    STORE = "Store"
    RESTAURANT = "Restaurant"
    MEDICAL_BUSINESS = "MedicalBusiness"
    PHYSICIAN = "Physician"
    DENTIST = "Dentist"
    PHARMACY = "Pharmacy"
    LEGAL_SERVICE = "LegalService"
    ATTORNEY = "Attorney"
    FINANCIAL_SERVICE = "FinancialService"
    AUTOMOTIVE_BUSINESS = "AutomotiveBusiness"
    AUTO_REPAIR = "AutoRepair"
    LODGING_BUSINESS = "LodgingBusiness"
    HOTEL = "Hotel"
    HOME_AND_CONSTRUCTION_BUSINESS = "HomeAndConstructionBusiness"
    PLUMBER = "Plumber"
    ELECTRICIAN = "Electrician"
    GENERAL_CONTRACTOR = "GeneralContractor"
    PROFESSIONAL_SERVICE = "ProfessionalService"


class LocalDayOfWeek(str, Enum):
    """Days of the week for Schema.org OpeningHoursSpecification."""
    MONDAY = "Monday"
    TUESDAY = "Tuesday"
    WEDNESDAY = "Wednesday"
    THURSDAY = "Thursday"
    FRIDAY = "Friday"
    SATURDAY = "Saturday"
    SUNDAY = "Sunday"


DayOfWeek = LocalDayOfWeek


class OpeningHoursItem(BaseModel):
    """Opening hours specification item."""
    model_config = ConfigDict(extra="forbid")

    day_of_week: List[LocalDayOfWeek] = Field(..., description="Day(s) of the week")
    opens: str = Field(..., description="Opening time in HH:MM format (e.g. '09:00')")
    closes: str = Field(..., description="Closing time in HH:MM format (e.g. '17:00')")


class PostalAddressItem(BaseModel):
    """Structured postal address."""
    model_config = ConfigDict(extra="forbid")

    street_address: str = Field(..., description="Street number and name (e.g. '123 Main St, Suite 400')")
    locality: str = Field(..., description="City or locality name (e.g. 'Austin')")
    region: str = Field(..., description="State, province, or region (e.g. 'TX')")
    postal_code: str = Field(..., description="Postal or ZIP code (e.g. '78701')")
    country: str = Field(default="US", description="Two-letter ISO 3166-1 country code (e.g. 'US')")


class GeoCoordinatesItem(BaseModel):
    """Geographic latitude and longitude coordinates."""
    model_config = ConfigDict(extra="forbid")

    latitude: float = Field(..., ge=-90.0, le=90.0, description="Latitude in decimal degrees")
    longitude: float = Field(..., ge=-180.0, le=180.0, description="Longitude in decimal degrees")


class NAPLocation(BaseModel):
    """Name, Address, Phone identity data structure for a business location."""
    model_config = ConfigDict(extra="forbid")

    name: str = Field(..., description="Business name")
    phone: str = Field(..., description="Primary business phone number")
    address: PostalAddressItem = Field(..., description="Physical business street address")
    website: Optional[str] = Field(None, description="Official website URL")
    email: Optional[str] = Field(None, description="Business contact email")


class CitationSource(BaseModel):
    """External citation observation from a directory, map, or social platform."""
    model_config = ConfigDict(extra="forbid")

    platform_name: str = Field(..., description="Platform name (e.g. 'Google Business Profile', 'Yelp', 'Bing Places', 'Apple Maps')")
    url: Optional[str] = Field(None, description="URL of the business profile on this platform")
    location: NAPLocation = Field(..., description="Observed NAP data on the platform")


class NAPDiscrepancy(BaseModel):
    """Identified inconsistency between canonical NAP and a directory citation."""
    model_config = ConfigDict(extra="forbid")

    platform_name: str = Field(..., description="Platform where mismatch was found")
    field_name: str = Field(..., description="Field with discrepancy: 'name', 'phone', 'street_address', 'locality', 'region', 'postal_code', 'website'")
    canonical_value: str = Field(..., description="Canonical reference value")
    citation_value: str = Field(..., description="Observed citation value")
    severity: str = Field(..., description="Severity of discrepancy: 'critical', 'high', 'medium', 'low'")
    remediation: str = Field(..., description="Actionable step to correct the citation")


class NAPAuditRequest(BaseModel):
    """Request to audit NAP consistency across citation directory listings."""
    model_config = ConfigDict(extra="forbid")

    canonical_location: NAPLocation = Field(..., description="Authoritative master NAP record for the business")
    citations: List[CitationSource] = Field(..., description="Observed directory listings to audit")


class NAPAuditResponse(BaseModel):
    """Results of cross-directory NAP consistency evaluation."""
    model_config = ConfigDict(extra="forbid")

    canonical_normalized: Dict[str, Any] = Field(..., description="Normalized canonical NAP components")
    total_citations_checked: int = Field(..., description="Total directories audited")
    consistent_citations_count: int = Field(..., description="Citations matching canonical within tolerance")
    discrepancies: List[NAPDiscrepancy] = Field(default_factory=list, description="Specific discrepancies flagged")
    consistency_score: float = Field(..., ge=0.0, le=100.0, description="Overall NAP consistency score (0-100)")
    health_status: str = Field(..., description="Status: 'OPTIMAL', 'ACCEPTABLE', 'DEGRADED', 'CRITICAL'")
    recommendations: List[str] = Field(default_factory=list, description="Prioritized remediation actions")


class LocalBusinessSchemaRequest(BaseModel):
    """Request to generate and validate Schema.org LocalBusiness JSON-LD structured data."""
    model_config = ConfigDict(extra="forbid")

    business_type: LocalBusinessType = Field(default=LocalBusinessType.LOCAL_BUSINESS, description="Schema.org LocalBusiness subtype")
    id_uri: Optional[str] = Field(None, description="Authoritative URI identifier (defaults to url + '#localbusiness')")
    name: str = Field(..., description="Official business name")
    legal_name: Optional[str] = Field(None, description="Registered corporate legal name")
    alternate_name: Optional[str] = Field(None, description="DBA or popular trade name")
    description: Optional[str] = Field(None, description="Description of the business and services")
    url: str = Field(..., description="Canonical website URL")
    telephone: str = Field(..., description="Primary telephone number")
    email: Optional[str] = Field(None, description="Contact email address")
    address: PostalAddressItem = Field(..., description="Physical business address")
    geo: Optional[GeoCoordinatesItem] = Field(None, description="Geographic coordinates")
    opening_hours: Optional[List[OpeningHoursItem]] = Field(None, description="Weekly opening hours specifications")
    area_served: Optional[List[str]] = Field(None, description="Target cities, counties, or regions served")
    has_map: Optional[str] = Field(None, description="Google Maps URL or CID place link")
    price_range: Optional[str] = Field(None, description="Relative price range indicator (e.g. '$$', '$$$')")
    currencies_accepted: Optional[str] = Field(None, description="Currency codes accepted (e.g. 'USD')")
    payment_accepted: Optional[List[str]] = Field(None, description="Payment methods accepted (e.g. ['Credit Card', 'Cash', 'Apple Pay'])")
    same_as: Optional[List[str]] = Field(None, description="Social profile URLs and authoritative citation links")
    image: Optional[str] = Field(None, description="Primary business storefront or logo image URL")


class LocalBusinessSchemaResponse(BaseModel):
    """Synthesized Schema.org LocalBusiness JSON-LD markup and validation report."""
    model_config = ConfigDict(extra="forbid")

    json_ld: Dict[str, Any] = Field(..., description="Valid Schema.org JSON-LD object")
    raw_html_script_tag: str = Field(..., description="Ready-to-embed HTML <script type='application/ld+json'> tag")
    rich_result_eligible: bool = Field(..., description="True if meeting Google Rich Results minimum requirements")
    completeness_score: float = Field(..., ge=0.0, le=100.0, description="Schema completeness score (0-100)")
    validation_issues: List[str] = Field(default_factory=list, description="Any missing recommended attributes or warnings")


class LocalPageAuditRequest(BaseModel):
    """Request to audit a geo-targeted / multi-location landing page."""
    model_config = ConfigDict(extra="forbid")

    url: str = Field(..., description="Target landing page URL")
    target_city: str = Field(..., description="Target city name (e.g. 'Denver')")
    target_state: str = Field(..., description="Target state or province (e.g. 'CO')")
    title: Optional[str] = Field(None, description="Page <title> tag text")
    meta_description: Optional[str] = Field(None, description="Meta description tag content")
    h1: Optional[str] = Field(None, description="Primary H1 heading text")
    body_text: str = Field(..., description="Extracted visible text of the landing page")
    has_nap_in_footer: bool = Field(default=False, description="True if explicit NAP is present in footer or page body")
    has_map_embed: bool = Field(default=False, description="True if Google Maps iframe or embed is present")
    has_local_schema: bool = Field(default=False, description="True if LocalBusiness JSON-LD is embedded on the page")
    has_driving_directions: bool = Field(default=False, description="True if page provides localized driving/transit directions")
    has_local_landmarks: bool = Field(default=False, description="True if page references recognizable local landmarks")
    other_location_pages_texts: Optional[List[str]] = Field(None, description="Texts of other city landing pages for boilerplate cannibalization detection")


class LocalPageAuditResponse(BaseModel):
    """Comprehensive geo-targeted landing page audit result."""
    model_config = ConfigDict(extra="forbid")

    url: str = Field(..., description="Target landing page URL")
    target_city: str = Field(..., description="Target city name evaluated")
    target_state: str = Field(..., description="Target state evaluated")
    local_signals_found: Dict[str, bool] = Field(..., description="Audit of on-page local trust signals")
    keyword_in_title: bool = Field(..., description="City/state keyword found in <title>")
    keyword_in_meta: bool = Field(..., description="City/state keyword found in meta description")
    keyword_in_h1: bool = Field(..., description="City/state keyword found in primary H1")
    keyword_in_intro: bool = Field(..., description="City/state keyword found in first 100 words")
    boilerplate_similarity_max: float = Field(..., ge=0.0, le=100.0, description="Highest similarity to another location page (0-100)")
    is_doorway_risk: bool = Field(..., description="True if flagged as thin/templated doorway page cannibalizing other locations")
    local_readiness_score: float = Field(..., ge=0.0, le=100.0, description="Overall local landing page score (0-100)")
    risk_band: str = Field(..., description="Status: 'OPTIMAL', 'ACCEPTABLE', 'DEGRADED', 'CRITICAL'")
    critical_issues: List[str] = Field(default_factory=list, description="High-priority defects impacting local ranking")
    recommendations: List[str] = Field(default_factory=list, description="Actionable optimization steps")


class LocalStandardsResponse(BaseModel):
    """Authoritative Local SEO, Google Local Pack, and Schema.org standards."""
    model_config = ConfigDict(extra="forbid")

    ranking_factors: Dict[str, Any] = Field(default_factory=dict)
    schema_specifications: Dict[str, Any] = Field(default_factory=dict)
    nap_guidelines: List[str] = Field(default_factory=list)
    multi_location_rules: List[str] = Field(default_factory=list)


# ==============================================================================
# TASK-110: Video SEO, VideoObject Schema & Key Moments Engine Models
# ==============================================================================


class VideoPlatform(str, Enum):
    """Recognized video host/platform."""
    YOUTUBE = "YouTube"
    VIMEO = "Vimeo"
    WISTIA = "Wistia"
    TIKTOK = "TikTok"
    SELF_HOSTED = "Self-Hosted"
    OTHER = "Other"


class VideoKeyMomentType(str, Enum):
    """Google Key Moments structured data strategy."""
    CLIP = "Clip"
    SEEK_TO_ACTION = "SeekToAction"
    NONE = "None"


class VideoClipItem(BaseModel):
    """Key Moment Clip segment."""
    model_config = ConfigDict(extra="forbid")

    name: str = Field(..., description="Segment title describing the scene/topic")
    start_offset: int = Field(..., ge=0, description="Segment start in seconds from beginning")
    end_offset: int = Field(..., ge=1, description="Segment end in seconds from beginning")
    url: Optional[str] = Field(default=None, description="Direct URL linking to video playback at start time (e.g. #t=120)")


class VideoSeekToAction(BaseModel):
    """Google SeekToAction specification for dynamic deep linking."""
    model_config = ConfigDict(extra="forbid")

    target_url_template: str = Field(..., description="URL template with {seek_to_second_number}, e.g. https://example.com/video?t={seek_to_second_number}")
    start_offset_input: str = Field(default="required name=seek_to_second_number", description="Schema PropertyValueSpecification directive")


class VideoSchemaRequest(BaseModel):
    """Request to generate and validate Schema.org VideoObject JSON-LD."""
    model_config = ConfigDict(extra="forbid")

    name: str = Field(..., description="Video title")
    description: str = Field(..., description="Video description")
    thumbnail_url: str = Field(..., description="URL of the video thumbnail image")
    upload_date: str = Field(..., description="Publication date in ISO 8601 format (YYYY-MM-DD or YYYY-MM-DDTHH:MM:SSZ)")
    duration: Optional[str] = Field(default=None, description="Duration in ISO 8601 format (e.g. PT1M33S) or numeric seconds")
    content_url: Optional[str] = Field(default=None, description="Direct URL to video media file (e.g. .mp4, .m3u8)")
    embed_url: Optional[str] = Field(default=None, description="URL of the video player iframe")
    clips: List[VideoClipItem] = Field(default_factory=list, description="Explicit Clip key moments")
    seek_to_action: Optional[VideoSeekToAction] = Field(default=None, description="Dynamic SeekToAction key moments")
    transcript: Optional[str] = Field(default=None, description="Full spoken text transcript")
    expires: Optional[str] = Field(default=None, description="Expiration date in ISO 8601 for limited-availability content")
    is_family_friendly: bool = Field(default=True, description="True if content is safe for all audiences")
    is_live_broadcast: bool = Field(default=False, description="True if video is a live stream")
    publisher_name: Optional[str] = Field(default=None, description="Author or organization name")
    publisher_logo: Optional[str] = Field(default=None, description="Publisher logo URL")


class VideoSchemaResponse(BaseModel):
    """Response containing Schema.org VideoObject structured data."""
    model_config = ConfigDict(extra="forbid")

    json_ld: Dict[str, Any] = Field(..., description="Generated JSON-LD dictionary")
    script_tag: str = Field(..., description="HTML script tag containing formatted JSON-LD")
    rich_result_eligible: bool = Field(..., description="True if satisfies mandatory Google Video Rich Result criteria")
    key_moments_type: str = Field(..., description="Key moments strategy: 'Clip', 'SeekToAction', or 'None'")
    validation_issues: List[str] = Field(default_factory=list, description="Missing or suboptimal properties for Google Search")
    recommendations: List[str] = Field(default_factory=list, description="Suggested enhancements to boost visibility")


class VideoAuditRequest(BaseModel):
    """Request to audit video SEO signals and Google Video Page Indexing eligibility."""
    model_config = ConfigDict(extra="forbid")

    page_url: str = Field(..., description="URL of the web page hosting the video")
    video_title: str = Field(..., description="Title of the video")
    video_description: Optional[str] = Field(default=None, description="Description of the video")
    duration_seconds: Optional[int] = Field(default=None, ge=0, description="Video duration in integer seconds")
    thumbnail_url: Optional[str] = Field(default=None, description="Thumbnail image URL")
    player_width: Optional[int] = Field(default=None, ge=0, description="Rendered video player width in CSS pixels")
    player_height: Optional[int] = Field(default=None, ge=0, description="Rendered video player height in CSS pixels")
    is_primary_content: bool = Field(default=True, description="Whether the video is the primary subject of the page")
    has_schema: bool = Field(default=False, description="Whether VideoObject schema is already present on page")
    has_transcript: bool = Field(default=False, description="Whether text transcript is provided")
    has_captions: bool = Field(default=False, description="Whether closed caption track is available")
    embed_url: Optional[str] = Field(default=None, description="Player embed URL")
    content_url: Optional[str] = Field(default=None, description="Direct video media URL")
    clips: List[VideoClipItem] = Field(default_factory=list, description="Defined key moments clips")


class VideoAuditResponse(BaseModel):
    """Comprehensive video SEO audit and Google Video Page Indexing diagnostic."""
    model_config = ConfigDict(extra="forbid")

    page_url: str = Field(..., description="URL of the audited page")
    platform: str = Field(..., description="Detected video hosting platform")
    primary_content_eligible: bool = Field(..., description="True if eligible under Google's primary video page requirement")
    player_dimensions_valid: bool = Field(..., description="True if dimensions meet minimum 256x144 pixels")
    thumbnail_valid: bool = Field(..., description="True if thumbnail format and protocol meet requirements")
    rich_result_eligible: bool = Field(..., description="True if eligible for Google Video Rich Result snippet")
    key_moments_count: int = Field(default=0, description="Number of valid key moments detected")
    video_seo_score: float = Field(..., ge=0.0, le=100.0, description="Overall Video SEO readiness score (0-100)")
    risk_band: str = Field(..., description="Status: 'OPTIMAL', 'ACCEPTABLE', 'DEGRADED', 'CRITICAL'")
    issues: List[str] = Field(default_factory=list, description="Identified video SEO defects")
    recommendations: List[str] = Field(default_factory=list, description="Remediation guidance")


class VideoDurationParseRequest(BaseModel):
    """Request to parse duration strings."""
    model_config = ConfigDict(extra="forbid")

    input_duration: str = Field(..., description="Duration string (e.g. 'PT1M33S', '01:33', '93s', or raw seconds)")


class VideoDurationParseResponse(BaseModel):
    """Parsed duration result in seconds, ISO 8601, and human-readable format."""
    model_config = ConfigDict(extra="forbid")

    input_duration: str = Field(..., description="Original input duration string")
    seconds: int = Field(..., ge=0, description="Duration in total integer seconds")
    iso_8601: str = Field(..., description="Standard ISO 8601 duration format (e.g. PT1M33S)")
    formatted: str = Field(..., description="Formatted string (e.g. '1m 33s' or '1h 05m 12s')")
    is_valid: bool = Field(..., description="Whether duration parsed successfully")


class VideoStandardsResponse(BaseModel):
    """Authoritative Google Video SEO and Rich Result standards catalog."""
    model_config = ConfigDict(extra="forbid")

    google_requirements: Dict[str, Any] = Field(default_factory=dict)
    key_moments_guidelines: Dict[str, Any] = Field(default_factory=dict)
    video_sitemap_rules: List[str] = Field(default_factory=list)
    best_practices: List[str] = Field(default_factory=list)


# ==============================================================================
# TASK-111: SERP Intelligence, People Also Ask (PAA) & Search Intent Schemas
# ==============================================================================


class PaaSearchIntent(str, Enum):
    """Core search intent classification categories."""
    INFORMATIONAL = "INFORMATIONAL"
    COMMERCIAL = "COMMERCIAL"
    TRANSACTIONAL = "TRANSACTIONAL"
    NAVIGATIONAL = "NAVIGATIONAL"
    LOCAL = "LOCAL"


class AnswerFormatType(str, Enum):
    """Optimal answer structure for Google Featured Snippets and PAA expansion."""
    PARAGRAPH = "PARAGRAPH"
    LIST = "LIST"
    TABLE = "TABLE"
    DEFINITION = "DEFINITION"


class SerpFeatureType(str, Enum):
    """SERP Features detectable in Google Search Results."""
    FEATURED_SNIPPET = "FEATURED_SNIPPET"
    PEOPLE_ALSO_ASK = "PEOPLE_ALSO_ASK"
    LOCAL_PACK = "LOCAL_PACK"
    KNOWLEDGE_PANEL = "KNOWLEDGE_PANEL"
    VIDEO_CAROUSEL = "VIDEO_CAROUSEL"
    SHOPPING_ADS = "SHOPPING_ADS"
    TOP_STORIES = "TOP_STORIES"
    SITELINKS = "SITELINKS"
    AI_OVERVIEW = "AI_OVERVIEW"


class PaaQuestionItem(BaseModel):
    """Individual People Also Ask question item."""
    model_config = ConfigDict(extra="forbid")

    question: str = Field(..., description="The PAA question string")
    answer: Optional[str] = Field(default=None, description="Existing or crawled answer snippet")
    source_url: Optional[str] = Field(default=None, description="Source URL where Google derived answer")
    depth: int = Field(default=1, ge=1, le=5, description="Expansion tree depth (1=root, 2=sub-accordion)")
    parent_question: Optional[str] = Field(default=None, description="Parent question that spawned this item")


class PaaCluster(BaseModel):
    """Thematic cluster of semantically related PAA questions."""
    model_config = ConfigDict(extra="forbid")

    cluster_name: str = Field(..., description="Topic label for this cluster")
    intent: PaaSearchIntent = Field(..., description="Primary search intent of the cluster")
    answer_format: AnswerFormatType = Field(..., description="Recommended Featured Snippet format")
    questions: List[PaaQuestionItem] = Field(..., description="Member questions belonging to cluster")
    suggested_h2: str = Field(..., description="Optimized SEO H2 heading addressing cluster")
    recommended_answer_snippet: str = Field(..., description="Direct BLUF answer (< 58 words / ~300 chars)")


class PaaClusterRequest(BaseModel):
    """Request to cluster and structure PAA questions."""
    model_config = ConfigDict(extra="forbid")

    query: str = Field(..., description="Target root query or topic")
    questions: List[PaaQuestionItem] = Field(..., description="List of raw or extracted PAA questions")
    similarity_threshold: float = Field(default=0.45, ge=0.1, le=0.9, description="Token Jaccard clustering threshold")


class PaaClusterResponse(BaseModel):
    """Clustered PAA response with intent and heading recommendations."""
    model_config = ConfigDict(extra="forbid")

    query: str = Field(..., description="Target search query")
    dominant_intent: PaaSearchIntent = Field(..., description="Dominant overall search intent")
    clusters: List[PaaCluster] = Field(default_factory=list, description="Thematic question clusters")
    total_questions: int = Field(..., description="Count of input questions")
    deduplicated_count: int = Field(..., description="Count of unique semantic question clusters")


class SearchIntentClassifyRequest(BaseModel):
    """Request to classify query search intent."""
    model_config = ConfigDict(extra="forbid")

    query: str = Field(..., description="User query or target keyword")
    serp_features: Optional[List[SerpFeatureType]] = Field(default=None, description="SERP features present on Google results page")
    top_titles: Optional[List[str]] = Field(default=None, description="Top ranking page title tags")


class SearchIntentClassifyResponse(BaseModel):
    """Search intent classification result."""
    model_config = ConfigDict(extra="forbid")

    query: str = Field(..., description="Analyzed query")
    primary_intent: PaaSearchIntent = Field(..., description="Dominant intent category")
    secondary_intent: Optional[PaaSearchIntent] = Field(default=None, description="Secondary intent category if mixed intent")
    intent_confidence: float = Field(..., ge=0.0, le=1.0, description="Confidence score (0.0 to 1.0)")
    matched_signals: List[str] = Field(default_factory=list, description="Signals and trigger keywords matched")
    recommended_serp_strategy: str = Field(..., description="Actionable SEO content strategy for this intent")


class FaqSchemaGenerateRequest(BaseModel):
    """Request to generate Schema.org FAQPage or QAPage structured data."""
    model_config = ConfigDict(extra="forbid")

    questions: List[PaaQuestionItem] = Field(..., description="Questions and answers to include in FAQ schema")
    schema_type: str = Field(default="FAQPage", description="Schema type: 'FAQPage' or 'QAPage'")


class FaqSchemaGenerateResponse(BaseModel):
    """Synthesized Schema.org FAQ/QA JSON-LD structured data."""
    model_config = ConfigDict(extra="forbid")

    json_ld: Dict[str, Any] = Field(..., description="Schema.org JSON-LD dictionary")
    script_tag: str = Field(..., description="Formatted HTML script tag with JSON-LD")
    question_count: int = Field(..., description="Number of valid questions included")
    rich_result_eligible: bool = Field(..., description="True if compliant with Google guidelines")
    validation_issues: List[str] = Field(default_factory=list, description="Any guideline discrepancies or warnings")


class PaaStandardsResponse(BaseModel):
    """Authoritative Google Search Intent, PAA & FAQ Schema standards reference."""
    model_config = ConfigDict(extra="forbid")

    intent_definitions: Dict[str, Any] = Field(default_factory=dict)
    paa_mechanics: Dict[str, Any] = Field(default_factory=dict)
    featured_snippet_rules: Dict[str, Any] = Field(default_factory=dict)
    faq_schema_guidelines: Dict[str, Any] = Field(default_factory=dict)


# ============================================================================
# TASK-112: Competitor Semantic Content Gap, Keyword Deficit & Topical Authority Engine
# ============================================================================

class ContentGapType(str, Enum):
    """Categorization of competitor content and topical deficits."""
    MISSING_CRITICAL_TOPIC = "MISSING_CRITICAL_TOPIC"
    KEYWORD_DEFICIT = "KEYWORD_DEFICIT"
    STRUCTURAL_DEFICIT = "STRUCTURAL_DEFICIT"
    QUESTION_GAP = "QUESTION_GAP"
    FRESHNESS_DEFICIT = "FRESHNESS_DEFICIT"


class GapSeverity(str, Enum):
    """Priority severity for content gap remediation."""
    HIGH = "HIGH"
    MEDIUM = "MEDIUM"
    LOW = "LOW"


class CompetitorContentItem(BaseModel):
    """Single competitor ranking page document snapshot."""
    model_config = ConfigDict(extra="forbid")

    url: Optional[str] = Field(default=None, description="Competitor URL")
    title: Optional[str] = Field(default=None, description="Competitor page title")
    headings: List[str] = Field(default_factory=list, description="Subheadings (H2, H3) extracted from page")
    body_text: str = Field(..., description="Extracted textual content or body copy")
    word_count: Optional[int] = Field(default=None, description="Word count (calculated automatically if omitted)")


class TargetContentInput(BaseModel):
    """Candidate target page to benchmark against ranking competitors."""
    model_config = ConfigDict(extra="forbid")

    url: Optional[str] = Field(default=None, description="Target page URL if available")
    title: Optional[str] = Field(default=None, description="Target page title")
    headings: List[str] = Field(default_factory=list, description="Subheadings on target page")
    body_text: str = Field(..., description="Target body text or article content")


class DetectedContentGap(BaseModel):
    """Single identified topical or keyword gap relative to competitors."""
    model_config = ConfigDict(extra="forbid")

    gap_type: ContentGapType = Field(..., description="Category of gap detected")
    term_or_topic: str = Field(..., description="Missing or under-represented concept, phrase, or heading")
    severity: GapSeverity = Field(..., description="Remediation priority severity")
    competitor_consensus_pct: float = Field(..., ge=0.0, le=100.0, description="Percentage of competitors covering this")
    target_occurrences: int = Field(..., ge=0, description="Number of times found in target content")
    competitor_avg_occurrences: float = Field(..., ge=0.0, description="Average frequency across competitor corpus")
    opportunity_score: float = Field(..., ge=0.0, le=100.0, description="Opportunity score (0.0 to 100.0)")
    recommended_action: str = Field(..., description="Specific editorial guidance to bridge the gap")


class ContentGapAuditRequest(BaseModel):
    """Request payload to execute full competitor semantic gap analysis."""
    model_config = ConfigDict(extra="forbid")

    target: TargetContentInput = Field(..., description="Candidate target content to audit")
    competitors: List[CompetitorContentItem] = Field(..., description="List of top-ranking competitor pages (1 to 10)")
    focus_keyword: str = Field(..., description="Primary keyword/query for which pages are ranking")
    min_consensus_pct: float = Field(default=50.0, ge=0.0, le=100.0, description="Minimum % of competitors mentioning a topic to register a gap")


class ContentGapAuditResponse(BaseModel):
    """Comprehensive competitor content gap audit results."""
    model_config = ConfigDict(extra="forbid")

    focus_keyword: str = Field(..., description="Target query analysed")
    target_word_count: int = Field(..., ge=0, description="Word count of target article")
    competitor_avg_word_count: int = Field(..., ge=0, description="Average word count across competitors")
    word_count_deficit_pct: float = Field(..., description="Percentage deficit (-) or surplus (+) vs competitor average")
    topical_completeness_score: float = Field(..., ge=0.0, le=100.0, description="Overall topical completeness score (0-100)")
    total_gaps_identified: int = Field(..., ge=0, description="Total number of discrete gaps detected")
    gaps: List[DetectedContentGap] = Field(default_factory=list, description="Detailed list of detected content gaps")
    suggested_headings: List[str] = Field(default_factory=list, description="Recommended H2/H3 headings to add")
    priority_recommendations: List[str] = Field(default_factory=list, description="Actionable editorial recommendations")


class ContentGapStandardsResponse(BaseModel):
    """Authoritative standards catalog on semantic gaps and topical authority."""
    model_config = ConfigDict(extra="forbid")

    gap_taxonomy: Dict[str, Any] = Field(default_factory=dict)
    consensus_thresholds: Dict[str, Any] = Field(default_factory=dict)
    ranking_impact_principles: List[str] = Field(default_factory=list)


# ============================================================================
# TASK-113: Content Creation, Programmatic Brief-to-Draft & Readability Schemas
# ============================================================================

class ContentTone(str, Enum):
    """Tone of voice for content synthesis."""
    INFORMATIONAL = "informational"
    AUTHORITATIVE = "authoritative"
    CONVERSATIONAL = "conversational"
    COMMERCIAL = "commercial"
    TECHNICAL = "technical"


class ArticleSectionPrompt(BaseModel):
    """Specification for an article section in a content brief."""
    model_config = ConfigDict(extra="forbid")

    heading: str = Field(..., min_length=1, description="Section heading title")
    level: int = Field(default=2, ge=2, le=4, description="Heading level (H2, H3, H4)")
    key_points: List[str] = Field(default_factory=list, description="Key arguments or concepts to cover")
    target_keywords: List[str] = Field(default_factory=list, description="Target semantic keywords for this section")


class ArticleBriefRequest(BaseModel):
    """Request to synthesize a full programmatic article draft from a brief."""
    model_config = ConfigDict(extra="forbid")

    primary_keyword: str = Field(..., min_length=1, description="Focus primary keyword")
    secondary_keywords: List[str] = Field(default_factory=list, description="Secondary LSI and semantic keywords")
    search_intent: str = Field(default="Informational", description="Classified search intent (Informational, Commercial, etc.)")
    target_audience: str = Field(default="General audience and industry practitioners", description="Target reader demographic/persona")
    tone: ContentTone = Field(default=ContentTone.AUTHORITATIVE, description="Tone of voice")
    target_word_count: int = Field(default=1200, ge=100, le=20000, description="Target total word count budget")
    sections: List[ArticleSectionPrompt] = Field(default_factory=list, description="Structured outline sections")
    include_faq: bool = Field(default=True, description="Whether to generate an FAQ section")
    include_key_takeaways: bool = Field(default=True, description="Whether to generate an executive takeaways block")
    faq_questions: List[str] = Field(default_factory=list, description="Specific questions to answer in the FAQ")


class ReadabilityScore(BaseModel):
    """Quantitative readability and editorial statistics."""
    model_config = ConfigDict(extra="forbid")

    flesch_reading_ease: float = Field(..., description="Flesch Reading Ease score (typically 0-100)")
    flesch_kincaid_grade_level: float = Field(..., ge=0.0, description="Flesch-Kincaid Grade Level")
    reading_ease_band: str = Field(..., description="Ease classification band (e.g. Standard, Fairly Easy)")
    sentence_count: int = Field(..., ge=0, description="Total sentences counted")
    word_count: int = Field(..., ge=0, description="Total words counted")
    avg_words_per_sentence: float = Field(..., ge=0.0, description="Mean sentence length")
    long_sentences_count: int = Field(..., ge=0, description="Sentences with >25 words")
    paragraph_count: int = Field(..., ge=0, description="Total paragraphs counted")
    avg_sentences_per_paragraph: float = Field(..., ge=0.0, description="Mean paragraph length in sentences")
    passive_voice_pct: float = Field(..., ge=0.0, le=100.0, description="Estimated percentage of passive voice sentences")
    transition_word_pct: float = Field(..., ge=0.0, le=100.0, description="Estimated percentage of sentences containing transition words")


class ArticleDraftResponse(BaseModel):
    """Generated programmatic article draft and editorial breakdown."""
    model_config = ConfigDict(extra="forbid")

    selected_title: str = Field(..., description="Primary suggested H1 title")
    title_candidates: List[str] = Field(default_factory=list, description="Alternative H1 title variations")
    selected_meta_description: str = Field(..., description="Primary suggested meta description")
    meta_description_candidates: List[str] = Field(default_factory=list, description="Alternative meta descriptions")
    bluf_summary: str = Field(..., description="Direct Answer BLUF summary for GEO citation snippet")
    markdown_content: str = Field(..., description="Full synthesized Markdown article")
    word_count: int = Field(..., ge=0, description="Actual word count of generated draft")
    reading_time_minutes: float = Field(..., ge=0.0, description="Estimated reading time in minutes at 225 wpm")
    readability: ReadabilityScore = Field(..., description="Readability metrics of the generated draft")
    keyword_usage: Dict[str, int] = Field(default_factory=dict, description="Occurrences of primary and secondary keywords")
    faqs: List[Dict[str, str]] = Field(default_factory=list, description="Questions and answers formatted for FAQPage schema")


class ReadabilityAuditRequest(BaseModel):
    """Request to audit text readability and editorial style."""
    model_config = ConfigDict(extra="forbid")

    content: str = Field(..., min_length=1, description="Markdown or plain text content to analyze")


class ReadabilityAuditResponse(BaseModel):
    """Readability audit output with actionable recommendations."""
    model_config = ConfigDict(extra="forbid")

    readability: ReadabilityScore = Field(..., description="Readability and stylistic metrics")
    recommendations: List[str] = Field(default_factory=list, description="Actionable editorial suggestions")


class TitleCandidate(BaseModel):
    """Generated title tag candidate with SEO quality metrics."""
    model_config = ConfigDict(extra="forbid")

    title: str = Field(..., description="Candidate title string")
    char_count: int = Field(..., ge=0, description="Character count")
    estimated_pixel_width: int = Field(..., ge=0, description="Estimated desktop pixel width in Arial 20px")
    power_words: List[str] = Field(default_factory=list, description="Identified CTR power words")


class MetaDescriptionCandidate(BaseModel):
    """Generated meta description candidate with SEO quality metrics."""
    model_config = ConfigDict(extra="forbid")

    description: str = Field(..., description="Candidate meta description string")
    char_count: int = Field(..., ge=0, description="Character count")
    contains_keyword: bool = Field(..., description="Whether primary keyword is present")
    contains_cta: bool = Field(..., description="Whether a call to action verb is included")


class MetadataGenerationRequest(BaseModel):
    """Request to generate high-CTR SEO title and meta description candidates."""
    model_config = ConfigDict(extra="forbid")

    primary_keyword: str = Field(..., min_length=1, description="Primary focus keyword")
    content_summary: str = Field(default="", description="Summary or excerpt of the content")
    secondary_keywords: List[str] = Field(default_factory=list, description="Optional secondary keywords")
    brand_name: Optional[str] = Field(default=None, description="Optional brand name to append")


class MetadataGenerationResponse(BaseModel):
    """Response containing title and meta description candidates."""
    model_config = ConfigDict(extra="forbid")

    primary_keyword: str = Field(..., description="Primary focus keyword analyzed")
    title_candidates: List[TitleCandidate] = Field(default_factory=list, description="Ranked title candidates")
    meta_description_candidates: List[MetaDescriptionCandidate] = Field(default_factory=list, description="Ranked meta description candidates")


class ContentCreatorStandardsResponse(BaseModel):
    """Authoritative standards catalog on content creation, readability, and metadata."""
    model_config = ConfigDict(extra="forbid")

    readability_benchmarks: Dict[str, Any] = Field(default_factory=dict)
    heading_guidelines: Dict[str, Any] = Field(default_factory=dict)
    seo_title_meta_rules: Dict[str, Any] = Field(default_factory=dict)
    geo_bluf_principles: List[str] = Field(default_factory=list)


# ============================================================================
# TASK-114: Multi-Dimensional SEO Validation & 12-Gate Quality Engine Schemas
# ============================================================================

class GateSeverity(str, Enum):
    """Severity tier for validation gate compliance failures."""
    CRITICAL = "critical"
    MAJOR = "major"
    MINOR = "minor"


class GateStatus(str, Enum):
    """Evaluation status of a validation gate."""
    PASSED = "passed"
    WARNING = "warning"
    FAILED = "failed"
    SKIPPED = "skipped"


class PublishReadiness(str, Enum):
    """Overall publication readiness status based on gate evaluation and score."""
    PRODUCTION_READY = "production_ready"
    NEEDS_REVISION = "needs_revision"
    REJECTED = "rejected"


class ValidationGateId(str, Enum):
    """Identifiers for the 12 core SEO/GEO framework validation gates."""
    HELPFUL_CONTENT = "helpful_content"
    VISIBLE_SCHEMA = "visible_schema"
    PINTEREST_PAYLOAD = "pinterest_payload"
    YOUTUBE_CAPTIONS = "youtube_captions"
    AI_SIGNATURE = "ai_signature"
    IMAGE_SIZE = "image_size"
    AUTHOR_EEAT = "author_eeat"
    H2_RATIO = "h2_ratio"
    BLUF_PRESENCE = "bluf_presence"
    ALT_TEXT = "alt_text"
    CANONICAL_INTEGRITY = "canonical_integrity"
    RICH_RESULTS = "rich_results"


class GateAuditResult(BaseModel):
    """Audit result for an individual validation gate."""
    model_config = ConfigDict(extra="forbid")

    gate_id: str = Field(..., description="Unique machine identifier of the validation gate")
    gate_name: str = Field(..., description="Human-readable title of the gate")
    status: GateStatus = Field(..., description="Evaluation outcome status")
    passed: bool = Field(..., description="True if gate passed without failure")
    score: float = Field(..., ge=0.0, le=100.0, description="Gate quality score (0.0 to 100.0)")
    severity: GateSeverity = Field(..., description="Impact severity classification")
    message: str = Field(..., description="Diagnostic assessment message")
    action_on_fail: str = Field(..., description="Actionable remediation directive")
    details: Dict[str, Any] = Field(default_factory=dict, description="Diagnostic payload details")


class DimensionScore(BaseModel):
    """Scoring aggregation for an SEO quality dimension."""
    model_config = ConfigDict(extra="forbid")

    dimension_name: str = Field(..., description="Name of the quality dimension")
    score: float = Field(..., ge=0.0, le=100.0, description="Dimension score (0.0 to 100.0)")
    weight: float = Field(..., ge=0.0, le=1.0, description="Weight factor in composite score (0.0 to 1.0)")
    gates_total: int = Field(..., ge=0, description="Total gates evaluated in this dimension")
    gates_passed: int = Field(..., ge=0, description="Gates passing in this dimension")


class ValidationRemediation(BaseModel):
    """Prioritized remediation directive for resolving gate failures."""
    model_config = ConfigDict(extra="forbid")

    priority: int = Field(..., ge=1, description="1-indexed priority ranking (1 = most urgent)")
    gate_id: str = Field(..., description="Gate identifier requiring remediation")
    gate_name: str = Field(..., description="Gate title")
    severity: GateSeverity = Field(..., description="Failure severity")
    issue: str = Field(..., description="Identified issue description")
    recommendation: str = Field(..., description="Remediation guideline")
    suggested_action: str = Field(..., description="Specific suggested implementation action")


class ContentValidationRequest(BaseModel):
    """Request payload for multi-gate SEO validation and quality scoring."""
    model_config = ConfigDict(extra="forbid")

    content: str = Field(..., description="Draft article body text or Markdown")
    target_url: Optional[str] = Field(default=None, description="Target landing page canonical URL")
    focus_keyword: Optional[str] = Field(default=None, description="Primary target keyword")
    title: Optional[str] = Field(default=None, description="Article page title / H1")
    meta_description: Optional[str] = Field(default=None, description="Meta description candidate")
    canonical_url: Optional[str] = Field(default=None, description="Designated canonical link")
    h2_headings: Optional[List[str]] = Field(default=None, description="List of H2 headings if pre-parsed")
    images: Optional[List[Dict[str, Any]]] = Field(default=None, description="List of image dicts with url, alt, width, height")
    schema_markup: Optional[Dict[str, Any]] = Field(default=None, description="Schema.org JSON-LD structured data dict")
    author: Optional[Dict[str, Any]] = Field(default=None, description="Author profile dict (name, bio, job_title, url, etc.)")
    video: Optional[Dict[str, Any]] = Field(default=None, description="Video metadata dict (url, captions_available, duration)")
    pinterest_payload: Optional[Dict[str, Any]] = Field(default=None, description="Pinterest distribution payload (title, description, board_id, link)")


class ContentValidationResponse(BaseModel):
    """Comprehensive SEO quality audit response with composite score and recommendations."""
    model_config = ConfigDict(extra="forbid")

    seo_quality_score: float = Field(..., ge=0.0, le=100.0, description="Overall composite quality score (0-100)")
    publish_readiness: PublishReadiness = Field(..., description="Overall publishing readiness tier")
    summary: str = Field(..., description="Executive summary of validation results")
    total_gates_evaluated: int = Field(..., ge=0, description="Total number of active gates evaluated")
    gates_passed: int = Field(..., ge=0, description="Number of gates passed")
    gates_warning: int = Field(..., ge=0, description="Number of gates in warning state")
    gates_failed: int = Field(..., ge=0, description="Number of gates failed")
    dimension_scores: Dict[str, DimensionScore] = Field(default_factory=dict, description="Dimension score breakdown")
    gate_results: List[GateAuditResult] = Field(default_factory=list, description="Individual gate results")
    prioritized_recommendations: List[ValidationRemediation] = Field(default_factory=list, description="Actionable remediation steps")


class ValidationStandardsResponse(BaseModel):
    """Authoritative standards catalog for validation gates and scoring thresholds."""
    model_config = ConfigDict(extra="forbid")

    framework_version: str = Field(..., description="SEO/GEO validation framework version")
    total_gates: int = Field(..., ge=1, description="Total number of supported validation gates")
    dimensions: Dict[str, Dict[str, Any]] = Field(default_factory=dict, description="Dimension definitions and weights")
    gates: List[Dict[str, Any]] = Field(default_factory=list, description="Catalog of validation gate specifications")
    readiness_thresholds: Dict[str, Any] = Field(default_factory=dict, description="Threshold benchmarks for publish readiness")


# ==============================================================================
# Enterprise 10-Phase End-to-End Orchestration Engine Schemas (TASK-115)
# ==============================================================================

class OrchestrationPhaseInfo(BaseModel):
    """Metadata specification for a single orchestration pipeline phase."""
    model_config = ConfigDict(extra="forbid")

    phase_id: int = Field(..., ge=0, le=9, description="Phase index (0 to 9)")
    name: str = Field(..., description="Canonical phase title")
    description: str = Field(..., description="Phase description and role in SEO/GEO architecture")
    assigned_agents: List[str] = Field(default_factory=list, description="Assigned AI agents responsible for phase")
    mapped_field_codes: List[str] = Field(default_factory=list, description="Automator field codes executed in this phase")
    typical_inputs: List[str] = Field(default_factory=list, description="Expected input keys for this phase")
    key_outputs: List[str] = Field(default_factory=list, description="Key produced outputs from this phase")


class OrchestrationCatalogResponse(BaseModel):
    """Authoritative catalog of all 10 orchestration phases and field mappings."""
    model_config = ConfigDict(extra="forbid")

    framework_version: str = Field("2.0.0", description="Orchestration engine version")
    total_phases: int = Field(10, description="Total number of architectural phases")
    phases: List[OrchestrationPhaseInfo] = Field(..., description="List of phase specifications")
    total_field_automators: int = Field(..., ge=0, description="Total mapped field automators across all phases")


class AgentStatusInfo(BaseModel):
    """Live status and capability details for an orchestrator agent."""
    model_config = ConfigDict(extra="forbid")

    agent_id: str = Field(..., description="Unique agent identifier")
    wired: bool = Field(..., description="Whether agent is successfully wired and active")
    class_name: Optional[str] = Field(None, description="Python implementation class name")
    role: str = Field(..., description="Agent specialization in the SEO/GEO framework")


class OrchestratorAgentsResponse(BaseModel):
    """Catalog of all 12 orchestrator agents and their wiring health."""
    model_config = ConfigDict(extra="forbid")

    total_agents: int = Field(..., ge=1, description="Total configured orchestrator agents")
    wired_agents_count: int = Field(..., ge=0, description="Number of currently wired and active agents")
    all_wired: bool = Field(..., description="True if all agents are wired")
    agents: List[AgentStatusInfo] = Field(..., description="Detailed status for each agent")


class PipelineRunRequest(BaseModel):
    """Execution request payload for the 10-phase SEO/GEO pipeline."""
    model_config = ConfigDict(extra="forbid")

    target_url: Optional[str] = Field(default="https://example.com", description="Target website or landing page URL")
    focus_keyword: Optional[str] = Field(default="seo", description="Primary focus keyword")
    target_keywords: Optional[List[str]] = Field(default_factory=list, description="Secondary or semantic keywords")
    geo_locations: Optional[List[str]] = Field(default_factory=list, description="Geographic target locations/markets")
    topic: Optional[str] = Field(default=None, description="Optional topic or content theme")
    competitor_urls: Optional[List[str]] = Field(default_factory=list, description="Explicit competitor URLs for benchmarking")
    images: Optional[List[Dict[str, Any]]] = Field(default_factory=list, description="Image asset specifications")
    videos: Optional[List[Dict[str, Any]]] = Field(default_factory=list, description="Video asset specifications")
    phases: Optional[List[int]] = Field(default=None, description="Optional subset of phases (0-9) to execute; if None, runs all 10")
    run_field_automations: bool = Field(default=True, description="Whether to execute 200-field automators after each phase")
    dry_run: bool = Field(default=False, description="Simulate execution without external API mutations")


class PhaseRunRequest(BaseModel):
    """Execution request for a single targeted pipeline phase."""
    model_config = ConfigDict(extra="forbid")

    phase_id: Optional[int] = Field(default=None, ge=0, le=9, description="Optional phase index (0 to 9), defaults to path parameter")
    task_data: Dict[str, Any] = Field(default_factory=dict, description="Arbitrary task context and inputs for the phase")
    run_field_automations: bool = Field(default=True, description="Whether to execute field automators for this phase")


class PhaseRunResponse(BaseModel):
    """Output results from executing a single orchestration phase."""
    model_config = ConfigDict(extra="forbid")

    phase_id: int = Field(..., ge=0, le=9, description="Phase index executed")
    phase_name: str = Field(..., description="Phase title")
    status: str = Field(..., description="Execution status ('completed', 'failed', 'dry_run')")
    duration_ms: float = Field(..., ge=0.0, description="Execution duration in milliseconds")
    result: Dict[str, Any] = Field(default_factory=dict, description="Phase result payload")
    field_automations: Optional[Dict[str, Any]] = Field(default=None, description="Field automation execution summary")


class PipelineRunResponse(BaseModel):
    """Consolidated results from full 10-phase pipeline execution."""
    model_config = ConfigDict(extra="forbid")

    overall_status: str = Field(..., description="Overall pipeline status ('completed', 'partial_failure', 'failed')")
    duration_ms: float = Field(..., ge=0.0, description="Total pipeline run duration in milliseconds")
    phases_executed: int = Field(..., ge=0, le=10, description="Total number of phases executed")
    failed_phases: List[int] = Field(default_factory=list, description="List of phase numbers that encountered failures")
    results: Dict[str, Any] = Field(default_factory=dict, description="Dictionary of phase result dicts keyed by phase_#")
    automation_summary: Optional[Dict[str, Any]] = Field(default=None, description="Consolidated 200-field automation summary")
    validation_quality_score: Optional[float] = Field(default=None, ge=0.0, le=100.0, description="Quality score from Phase 9 validation if executed")


# ==============================================================================
# Enterprise SEO & GEO Analytics Engine Schemas (TASK-116)
# ==============================================================================

class AnalyticsMetricType(str, Enum):
    """Supported analytics metric types."""
    CLICKS = "clicks"
    IMPRESSIONS = "impressions"
    CTR = "ctr"
    POSITION = "position"
    SESSIONS = "sessions"
    BOUNCE_RATE = "bounce_rate"
    ENGAGEMENT_TIME = "engagement_time"
    CONVERSIONS = "conversions"


class AnomalySeverity(str, Enum):
    """Severity levels for analytics anomalies."""
    CRITICAL = "critical"
    HIGH = "high"
    MEDIUM = "medium"
    LOW = "low"


class AnomalyType(str, Enum):
    """Classification of detected metric anomalies."""
    TRAFFIC_DROP = "traffic_drop"
    IMPRESSION_SPIKE = "impression_spike"
    CTR_COLLAPSE = "ctr_collapse"
    RANKING_SLIP = "ranking_slip"
    ENGAGEMENT_DEFICIT = "engagement_deficit"
    CONVERSION_DROP = "conversion_drop"
    UNKNOWN = "unknown"


class PerformanceQuadrant(str, Enum):
    """Query/URL opportunity performance quadrants."""
    WINNER = "winner"
    CTR_QUICK_WIN = "ctr_quick_win"
    STRIKING_DISTANCE = "striking_distance"
    UNDERPERFORMER = "underperformer"


class GeoEngineSource(str, Enum):
    """Identified Generative AI engine referral sources."""
    CHATGPT = "chatgpt"
    PERPLEXITY = "perplexity"
    CLAUDE = "claude"
    COPILOT = "copilot"
    GEMINI = "gemini"
    AI_OVERVIEW = "ai_overview"
    OTHER_AI = "other_ai"


class AnalyticsRecord(BaseModel):
    """Harmonized GSC search and GA4 behavioral record for a query/page."""
    model_config = ConfigDict(extra="forbid")

    url: str = Field(..., description="Target page URL")
    query: Optional[str] = Field(default=None, description="Search query if query-level record")
    clicks: int = Field(default=0, ge=0, description="GSC total organic clicks")
    impressions: int = Field(default=0, ge=0, description="GSC total search impressions")
    ctr: float = Field(default=0.0, ge=0.0, le=1.0, description="GSC click-through rate")
    position: float = Field(default=0.0, ge=0.0, description="GSC average position")
    sessions: int = Field(default=0, ge=0, description="GA4 organic sessions")
    bounce_rate: float = Field(default=0.0, ge=0.0, le=1.0, description="GA4 bounce rate")
    engagement_time_sec: float = Field(default=0.0, ge=0.0, description="GA4 average engagement duration in seconds")
    conversions: int = Field(default=0, ge=0, description="GA4 goal/key event conversions")
    intent: Optional[str] = Field(default=None, description="Inferred or classified search intent")


class TimeSeriesMetric(BaseModel):
    """Time-series metric point for statistical anomaly detection."""
    model_config = ConfigDict(extra="forbid")

    date: str = Field(..., description="Date identifier (YYYY-MM-DD)")
    metric_name: AnalyticsMetricType = Field(..., description="Metric identifier")
    value: float = Field(..., description="Observed metric value")


class ReferralRecord(BaseModel):
    """Inbound referral visit record for AI/GEO source attribution."""
    model_config = ConfigDict(extra="forbid")

    referrer_url: str = Field(..., description="Inbound HTTP referrer URL or domain")
    target_url: str = Field(..., description="Destination landing page URL")
    source: Optional[GeoEngineSource] = Field(default=None, description="Pre-classified GEO engine source if known")
    sessions: int = Field(default=1, ge=1, description="Number of referral sessions")
    avg_engagement_time_sec: float = Field(default=0.0, ge=0.0, description="Average engagement duration")
    conversions: int = Field(default=0, ge=0, description="Key conversion count from this referral path")
    user_agent: Optional[str] = Field(default=None, description="User agent string (e.g. PerplexityBot, GPTBot)")


class AnalyticsAnomaly(BaseModel):
    """Detailed statistical anomaly detected in search or behavioral metrics."""
    model_config = ConfigDict(extra="forbid")

    anomaly_id: str = Field(..., description="Unique anomaly identifier")
    metric: AnalyticsMetricType = Field(..., description="Affected metric")
    anomaly_type: AnomalyType = Field(..., description="Type classification")
    severity: AnomalySeverity = Field(..., description="Severity grading")
    detected_value: float = Field(..., description="Observed value during anomaly")
    expected_value: float = Field(..., description="Expected baseline or mean value")
    deviation_pct: float = Field(..., description="Percentage deviation from expected value")
    z_score: Optional[float] = Field(default=None, description="Statistical Z-score if computed")
    description: str = Field(..., description="Human-readable anomaly diagnostic")
    affected_dimension: str = Field(..., description="Dimension context (e.g. date, query, or URL)")
    remediation_advice: str = Field(..., description="Actionable immediate remediation instruction")


class QueryPerformanceSummary(BaseModel):
    """Evaluated performance and opportunity quadrant for an individual query."""
    model_config = ConfigDict(extra="forbid")

    query: str = Field(..., description="Search query")
    clicks: int = Field(..., ge=0, description="Total clicks")
    impressions: int = Field(..., ge=0, description="Total impressions")
    ctr: float = Field(..., ge=0.0, le=1.0, description="Observed CTR")
    position: float = Field(..., ge=0.0, description="Average position")
    quadrant: PerformanceQuadrant = Field(..., description="Opportunity quadrant classification")
    expected_ctr: float = Field(..., ge=0.0, le=1.0, description="Benchmark expected CTR for this position")
    ctr_gap: float = Field(..., description="CTR surplus or deficit against benchmark")
    opportunity_score: float = Field(..., ge=0.0, le=100.0, description="Calculated opportunity score (0-100)")
    recommended_action: str = Field(..., description="Tactical action recommendation")


class PagePerformanceSummary(BaseModel):
    """Evaluated performance and health score for a landing page."""
    model_config = ConfigDict(extra="forbid")

    url: str = Field(..., description="Landing page URL")
    clicks: int = Field(..., ge=0, description="Organic clicks")
    impressions: int = Field(..., ge=0, description="Impressions")
    sessions: int = Field(..., ge=0, description="Sessions")
    bounce_rate: float = Field(..., ge=0.0, le=1.0, description="Bounce rate")
    engagement_time_sec: float = Field(..., ge=0.0, description="Engagement time in seconds")
    conversions: int = Field(..., ge=0, description="Conversions")
    conversion_rate: float = Field(..., ge=0.0, le=1.0, description="Conversion rate")
    health_score: float = Field(..., ge=0.0, le=100.0, description="Composite page health score (0-100)")
    status: str = Field(..., description="Health status ('EXCELLENT', 'HEALTHY', 'NEEDS_OPTIMIZATION', 'CRITICAL')")


class GeoEngineDetail(BaseModel):
    """Detailed attribution metrics for a specific generative AI engine."""
    model_config = ConfigDict(extra="forbid")

    engine: GeoEngineSource = Field(..., description="AI engine source")
    referral_sessions: int = Field(..., ge=0, description="Total inbound sessions from this engine")
    share_pct: float = Field(..., ge=0.0, le=100.0, description="Share percentage among all GEO referrals")
    avg_engagement_time_sec: float = Field(..., ge=0.0, description="Average engagement duration")
    conversions: int = Field(..., ge=0, description="Total conversions generated")
    conversion_rate: float = Field(..., ge=0.0, le=1.0, description="Conversion rate")


class GeoAttributionSummary(BaseModel):
    """Consolidated Generative Engine Optimization (GEO) referral attribution summary."""
    model_config = ConfigDict(extra="forbid")

    total_geo_sessions: int = Field(..., ge=0, description="Total AI referral sessions")
    total_organic_sessions: int = Field(..., ge=0, description="Total search/organic sessions")
    geo_share_pct: float = Field(..., ge=0.0, le=100.0, description="GEO share percentage of total organic traffic")
    top_engine: Optional[GeoEngineSource] = Field(default=None, description="Dominant AI referral source")
    engines: List[GeoEngineDetail] = Field(default_factory=list, description="Breakdown across AI engines")
    top_cited_landing_pages: List[str] = Field(default_factory=list, description="Most cited landing pages")
    ai_search_readiness_score: float = Field(..., ge=0.0, le=100.0, description="AI citation readiness score (0-100)")


class ActionableRemediation(BaseModel):
    """Synthesized prescriptive remediation action."""
    model_config = ConfigDict(extra="forbid")

    remediation_id: str = Field(..., description="Unique remediation identifier")
    priority: AnomalySeverity = Field(..., description="Execution priority")
    category: str = Field(..., description="Category (CTR, ENGAGEMENT, STRIKING_DISTANCE, ANOMALY, GEO)")
    title: str = Field(..., description="Concise remediation headline")
    action: str = Field(..., description="Detailed prescriptive action")
    target: str = Field(..., description="Target query or URL")
    projected_impact: str = Field(..., description="Estimated performance benefit")


class AnalyticsAuditRequest(BaseModel):
    """Input payload for multi-channel SEO & GEO performance audit."""
    model_config = ConfigDict(extra="forbid")

    site_url: str = Field(..., description="Website domain or root URL being audited")
    records: List[AnalyticsRecord] = Field(default_factory=list, description="Current period GSC + GA4 performance records")
    baseline_records: Optional[List[AnalyticsRecord]] = Field(default=None, description="Optional previous period baseline records for anomaly checking")
    referral_records: Optional[List[ReferralRecord]] = Field(default=None, description="Optional inbound referral records for GEO attribution")
    industry: Optional[str] = Field(default="general", description="Industry vertical for benchmark comparisons")
    anomaly_sensitivity: float = Field(default=2.0, ge=1.0, le=4.0, description="Standard deviation sensitivity threshold for anomalies")


class AnalyticsAuditResponse(BaseModel):
    """Comprehensive performance audit, correlation, and opportunity matrix response."""
    model_config = ConfigDict(extra="forbid")

    site_url: str = Field(..., description="Target site URL")
    audit_timestamp: str = Field(..., description="Audit completion ISO timestamp")
    total_records_analyzed: int = Field(..., ge=0, description="Total performance records evaluated")
    total_clicks: int = Field(..., ge=0, description="Total organic clicks")
    total_impressions: int = Field(..., ge=0, description="Total organic impressions")
    overall_ctr: float = Field(..., ge=0.0, le=1.0, description="Overall average CTR")
    average_position: float = Field(..., ge=0.0, description="Average organic ranking position")
    total_sessions: int = Field(..., ge=0, description="Total GA4 behavioral sessions")
    average_bounce_rate: float = Field(..., ge=0.0, le=1.0, description="Average bounce rate across pages")
    average_engagement_time_sec: float = Field(..., ge=0.0, description="Average engagement duration across pages")
    total_conversions: int = Field(..., ge=0, description="Total goal conversions recorded")
    overall_conversion_rate: float = Field(..., ge=0.0, le=1.0, description="Overall conversion rate")
    composite_analytics_score: float = Field(..., ge=0.0, le=100.0, description="Composite SEO/GEO analytics health score (0-100)")
    health_rating: str = Field(..., description="Health classification ('EXCELLENT', 'HEALTHY', 'NEEDS_ATTENTION', 'CRITICAL')")
    quadrant_counts: Dict[str, int] = Field(default_factory=dict, description="Count of queries in each opportunity quadrant")
    top_queries: List[QueryPerformanceSummary] = Field(default_factory=list, description="Analyzed query opportunities")
    top_pages: List[PagePerformanceSummary] = Field(default_factory=list, description="Analyzed landing page performance")
    anomalies: List[AnalyticsAnomaly] = Field(default_factory=list, description="Detected statistical anomalies")
    geo_attribution: Optional[GeoAttributionSummary] = Field(default=None, description="Generative AI referral attribution")
    remediations: List[ActionableRemediation] = Field(default_factory=list, description="Prioritized tactical remediations")


class AnalyticsAnomalyRequest(BaseModel):
    """Input payload for time-series metric statistical anomaly detection."""
    model_config = ConfigDict(extra="forbid")

    metrics: List[TimeSeriesMetric] = Field(..., min_length=1, description="Observed time-series metrics")
    baseline_metrics: Optional[List[TimeSeriesMetric]] = Field(default=None, description="Optional historical baseline time-series")
    sensitivity: float = Field(default=2.0, ge=1.0, le=4.0, description="Z-score multiplier threshold (default 2.0)")


class AnalyticsAnomalyResponse(BaseModel):
    """Statistical anomaly detection response."""
    model_config = ConfigDict(extra="forbid")

    anomalies_detected: int = Field(..., ge=0, description="Count of detected statistical anomalies")
    has_critical_anomaly: bool = Field(..., description="Whether any critical anomalies were detected")
    anomalies: List[AnalyticsAnomaly] = Field(default_factory=list, description="List of detected anomalies")
    statistical_summary: Dict[str, Any] = Field(default_factory=dict, description="Summary mean, stddev, and range by metric")


class GeoAttributionRequest(BaseModel):
    """Input payload for AI/GEO referral engine attribution and bot crawl analysis."""
    model_config = ConfigDict(extra="forbid")

    referrals: List[ReferralRecord] = Field(..., min_length=1, description="Inbound referral records to attribute")
    total_organic_sessions: Optional[int] = Field(default=0, ge=0, description="Optional total organic sessions for share percentage")


class GeoAttributionResponse(BaseModel):
    """AI/GEO attribution response."""
    model_config = ConfigDict(extra="forbid")

    summary: GeoAttributionSummary = Field(..., description="Consolidated attribution metrics")
    detected_sources_count: int = Field(..., ge=0, description="Number of distinct AI sources identified")
    ai_bot_agents_detected: List[str] = Field(default_factory=list, description="Detected AI crawler user agents")
    recommendations: List[str] = Field(default_factory=list, description="Strategic recommendations to boost GEO citation traffic")


class AnalyticsStandardsResponse(BaseModel):
    """Authoritative industry benchmarks and anomaly threshold standards."""
    model_config = ConfigDict(extra="forbid")

    serp_ctr_benchmarks: Dict[int, float] = Field(..., description="Expected CTR by Google organic position (1-10)")
    engagement_benchmarks: Dict[str, Dict[str, float]] = Field(..., description="Industry GA4 bounce rate and engagement duration benchmarks")
    anomaly_rules: Dict[str, str] = Field(..., description="Statistical anomaly detection rules and thresholds")
    quadrant_definitions: Dict[str, str] = Field(..., description="Opportunity quadrant definitions")
    supported_geo_engines: List[str] = Field(..., description="Supported Generative AI referral engine identifiers")


# ==============================================================================
# TASK-117: Enterprise Content Decay, Freshness Scoring & Refresh Strategy Models
# ==============================================================================

class DecayRiskTier(str, Enum):
    """Normalized content decay risk tiers."""
    CRITICAL_EMERGENCY = "CRITICAL_EMERGENCY"
    HIGH_DECAY = "HIGH_DECAY"
    MODERATE_DECAY = "MODERATE_DECAY"
    FRESHNESS_AT_RISK = "FRESHNESS_AT_RISK"
    STABLE_EVERGREEN = "STABLE_EVERGREEN"


class DecayIndustryVertical(str, Enum):
    """Industry vertical presets for exponential content half-life velocity."""
    TECH_AI = "tech_ai"
    NEWS_CURRENT_EVENTS = "news_current_events"
    MARKETING_SEO = "marketing_seo"
    ECOMMERCE = "ecommerce"
    FINANCE_LEGAL = "finance_legal"
    HEALTH_MEDICAL = "health_medical"
    GENERAL_EVERGREEN = "general_evergreen"


class DecayPrimaryDriver(str, Enum):
    """Dominant root cause identified behind content decay score."""
    TRAFFIC_COLLAPSE = "TRAFFIC_COLLAPSE"
    TEMPORAL_AGING = "TEMPORAL_AGING"
    OUTDATED_YEAR_MARKERS = "OUTDATED_YEAR_MARKERS"
    MISSING_ENTITIES = "MISSING_ENTITIES"
    BALANCED_DECAY = "BALANCED_DECAY"


class PageDecayInput(BaseModel):
    """Input payload representing a candidate page for decay analysis."""
    model_config = ConfigDict(extra="forbid")

    url: str = Field(..., description="Canonical page URL")
    title: Optional[str] = Field(None, description="Page title")
    content: Optional[str] = Field(None, description="Current markdown or plain text page body")
    focus_keyword: Optional[str] = Field(None, description="Primary focus keyword")
    last_modified_iso: str = Field(..., description="ISO 8601 modification or publication timestamp")
    current_30_clicks: int = Field(0, ge=0, description="Organic search clicks in last 30 days")
    baseline_90_clicks: int = Field(0, ge=0, description="Organic search clicks across 90-day baseline")
    current_30_impressions: Optional[int] = Field(None, ge=0, description="Organic search impressions in last 30 days")
    baseline_90_impressions: Optional[int] = Field(None, ge=0, description="Organic search impressions across 90-day baseline")
    current_position: Optional[float] = Field(None, ge=1.0, description="Current average SERP ranking position")
    baseline_position: Optional[float] = Field(None, ge=1.0, description="Baseline average SERP ranking position")


class PageDecayReport(BaseModel):
    """Individual evaluated decay audit report for a specific page."""
    model_config = ConfigDict(extra="forbid")

    url: str = Field(..., description="Evaluated page URL")
    title: str = Field(..., description="Page title")
    decay_score: float = Field(..., ge=0.0, le=1.0, description="Weighted composite decay score (0.0 fresh to 1.0 severely decayed)")
    risk_tier: DecayRiskTier = Field(..., description="Assigned decay risk classification")
    days_since_modification: int = Field(..., ge=0, description="Elapsed calendar days since last modification")
    time_decay_factor: float = Field(..., ge=0.0, le=1.0, description="Exponential time decay component (0.0-1.0)")
    traffic_drop_pct: float = Field(..., description="Percentage traffic drop vs 30-day baseline equivalent (-100.0 to +inf)")
    impression_drop_pct: Optional[float] = Field(None, description="Percentage impression drop vs baseline")
    ranking_slip: Optional[float] = Field(None, description="SERP position slip (positive means worse ranking)")
    primary_driver: DecayPrimaryDriver = Field(..., description="Leading cause of calculated decay")
    outdated_year_references: List[int] = Field(default_factory=list, description="Outdated year markers detected in content/title")
    urgency_rank: int = Field(..., ge=1, description="Priority rank for content refresh (1 = highest urgency)")
    recommended_refresh_actions: List[str] = Field(default_factory=list, description="Prescriptive editorial actions to reverse decay")


class DecayAuditRequest(BaseModel):
    """Request payload for auditing a batch of pages for content decay."""
    model_config = ConfigDict(extra="forbid")

    pages: List[PageDecayInput] = Field(..., min_length=1, description="List of candidate pages to audit")
    vertical: DecayIndustryVertical = Field(
        default=DecayIndustryVertical.GENERAL_EVERGREEN,
        description="Industry vertical determining decay velocity half-life",
    )
    custom_half_life_days: Optional[float] = Field(None, gt=0, description="Custom half-life in days (overrides vertical preset)")
    traffic_weight: float = Field(0.7, ge=0.0, le=1.0, description="Weight given to search traffic drop")
    time_weight: float = Field(0.3, ge=0.0, le=1.0, description="Weight given to elapsed time decay")
    minimum_decay_threshold: float = Field(0.20, ge=0.0, le=1.0, description="Minimum decay score required to enter queue")


class DecayAuditResponse(BaseModel):
    """Consolidated decay audit and prioritization response."""
    model_config = ConfigDict(extra="forbid")

    total_pages_analyzed: int = Field(..., ge=0, description="Total number of evaluated URLs")
    decaying_pages_count: int = Field(..., ge=0, description="Count of pages exceeding minimum decay threshold")
    critical_emergency_count: int = Field(..., ge=0, description="Count of critical emergency decaying pages")
    high_decay_count: int = Field(..., ge=0, description="Count of high decay pages")
    moderate_decay_count: int = Field(..., ge=0, description="Count of moderate decay pages")
    freshness_at_risk_count: int = Field(..., ge=0, description="Count of freshness-at-risk pages")
    stable_count: int = Field(..., ge=0, description="Count of stable/evergreen pages")
    average_decay_score: float = Field(..., ge=0.0, le=1.0, description="Average decay score across all analyzed pages")
    effective_half_life_days: float = Field(..., gt=0, description="Decay half-life used for modeling")
    decay_queue: List[PageDecayReport] = Field(default_factory=list, description="Prioritized queue of decaying pages")
    strategic_recommendations: List[str] = Field(default_factory=list, description="Global strategic refresh recommendations")


class RefreshStrategyRequest(BaseModel):
    """Request to synthesize an AI content refresh strategy and system prompt."""
    model_config = ConfigDict(extra="forbid")

    url: str = Field(..., description="Target page URL")
    current_content: str = Field(..., min_length=10, description="Current page body markdown or plain text")
    focus_keyword: str = Field(..., min_length=1, description="Primary focus keyword")
    missing_lsi: List[str] = Field(default_factory=list, description="Missing LSI entities or semantic terms to integrate")
    target_year: int = Field(2026, ge=2024, le=2035, description="Target calendar year for temporal references")
    decay_score: Optional[float] = Field(None, ge=0.0, le=1.0, description="Previously calculated decay score")
    outdated_terms: List[str] = Field(default_factory=list, description="Explicit outdated terms to purge or replace")


class RefreshStrategyResponse(BaseModel):
    """Structured refresh strategy and LLM rewrite prompt."""
    model_config = ConfigDict(extra="forbid")

    url: str = Field(..., description="Target page URL")
    focus_keyword: str = Field(..., description="Focus keyword targeted")
    target_year: int = Field(..., description="Target temporal benchmark year")
    refresh_prompt: str = Field(..., description="Engineered LLM system prompt to execute the refresh")
    detected_stale_years: List[int] = Field(default_factory=list, description="Detected obsolete calendar years in content")
    lsi_injection_targets: List[str] = Field(default_factory=list, description="LSI keywords targeted for inclusion")
    editorial_instructions: List[str] = Field(default_factory=list, description="Step-by-step editorial instructions")
    estimated_effort: str = Field(..., description="Estimated revision complexity (Low, Medium, High, Complete Rewrite)")


class ContentDiffRequest(BaseModel):
    """Request to compute lexical and structural diff between original and updated drafts."""
    model_config = ConfigDict(extra="forbid")

    original_content: str = Field(..., min_length=1, description="Original content before refresh")
    updated_content: str = Field(..., min_length=1, description="Refreshed and updated content")
    context_lines: int = Field(3, ge=0, le=10, description="Context lines for unified diff output")


class ContentDiffResponse(BaseModel):
    """Quantitative and visual diff analysis of content refresh."""
    model_config = ConfigDict(extra="forbid")

    original_word_count: int = Field(..., ge=0, description="Word count of original draft")
    updated_word_count: int = Field(..., ge=0, description="Word count of updated draft")
    word_count_delta: int = Field(..., description="Net change in word count")
    word_count_change_pct: float = Field(..., description="Percentage change in word count")
    added_lines_count: int = Field(..., ge=0, description="Number of newly added lines")
    removed_lines_count: int = Field(..., ge=0, description="Number of deleted lines")
    unchanged_lines_count: int = Field(..., ge=0, description="Number of unchanged lines")
    change_density_pct: float = Field(..., ge=0.0, le=100.0, description="Overall modification density percentage")
    unified_diff: str = Field(..., description="Standard unified diff text format")
    detailed_diff_lines: List[Dict[str, Any]] = Field(default_factory=list, description="Structured per-line diff items")
    freshness_verdict: str = Field(..., description="Verdict on refresh thoroughness (Significant Refresh, Moderate Polish, Minor Tweak, Identical)")


class DecayStandardsResponse(BaseModel):
    """Authoritative industry decay half-lives and risk thresholds."""
    model_config = ConfigDict(extra="forbid")

    vertical_half_life_days: Dict[str, float] = Field(..., description="Half-life decay benchmarks by industry vertical in days")
    risk_tier_thresholds: Dict[str, float] = Field(..., description="Composite decay score thresholds for risk classification")
    decay_formulas: Dict[str, str] = Field(..., description="Mathematical formulas for exponential time decay and traffic drops")
    recommended_refresh_frequencies: Dict[str, str] = Field(..., description="Recommended editorial refresh intervals by vertical")


# ============================================================================
# TASK-118: Voice Search Optimization, Conversational AI & Speakable Schema
# ============================================================================

class VoiceIntentType(str, Enum):
    INFORMATIONAL_QUESTION = "informational_question"
    LOCAL_DISCOVERY = "local_discovery"
    ACTION_TRANSACTION = "action_transaction"
    NAVIGATIONAL = "navigational"
    COMPARISON = "comparison"


class VoicePlatform(str, Enum):
    GOOGLE_ASSISTANT = "google_assistant"
    APPLE_SIRI = "apple_siri"
    AMAZON_ALEXA = "amazon_alexa"
    CHATGPT_VOICE = "chatgpt_voice"
    GEMINI_LIVE = "gemini_live"


class SpeakableSelectorType(str, Enum):
    CSS_SELECTOR = "css_selector"
    XPATH = "xpath"


class VoiceReadinessTier(str, Enum):
    OPTIMAL = "optimal"
    ACCEPTABLE = "acceptable"
    DEGRADED = "degraded"
    CRITICAL = "critical"


class VoiceAuditRequest(BaseModel):
    """Request to audit content or page for voice search & conversational assistant readiness."""
    model_config = ConfigDict(extra="forbid")

    content: str = Field(..., min_length=1, description="Text content to audit for voice search")
    target_query: Optional[str] = Field(None, description="Target voice query or question being addressed")
    css_selectors: Optional[List[str]] = Field(None, description="Candidate CSS selectors on page for speakable elements")
    target_platform: VoicePlatform = Field(VoicePlatform.GOOGLE_ASSISTANT, description="Primary voice platform target")


class VoiceAuditResponse(BaseModel):
    """Evaluation of voice search readiness, speech cadence, and speakable schema compliance."""
    model_config = ConfigDict(extra="forbid")

    voice_intent: VoiceIntentType = Field(..., description="Detected voice intent type")
    voice_readiness_score: float = Field(..., ge=0.0, le=100.0, description="Composite voice readiness score")
    readiness_tier: VoiceReadinessTier = Field(..., description="Voice readiness tier rating")
    total_words: int = Field(..., ge=0, description="Total words analyzed")
    average_sentence_length: float = Field(..., ge=0.0, description="Average words per sentence")
    flesch_kincaid_grade: float = Field(..., description="Flesch-Kincaid Reading Grade Level for speech")
    phonetic_difficulty_score: float = Field(..., ge=0.0, le=100.0, description="Phonetic speech difficulty penalty score")
    run_on_sentence_count: int = Field(..., ge=0, description="Count of sentences exceeding 25 words")
    polysyllabic_words_count: int = Field(..., ge=0, description="Count of words with 4+ syllables")
    conversational_tone_score: float = Field(..., ge=0.0, le=100.0, description="Conversational vs formal tone score")
    has_direct_answer: bool = Field(..., description="Whether content starts with an immediate direct answer")
    direct_answer_word_count: int = Field(..., ge=0, description="Word count of the initial direct answer block")
    speakable_css_selectors: List[str] = Field(default_factory=list, description="Recommended speakable CSS selectors")
    prioritized_recommendations: List[str] = Field(default_factory=list, description="Prioritized recommendations to improve voice rankings")


class VoiceAnswerRequest(BaseModel):
    """Request to extract and synthesize an optimal direct voice answer."""
    model_config = ConfigDict(extra="forbid")

    content: str = Field(..., min_length=1, description="Source article or section content")
    question: str = Field(..., min_length=1, description="Voice query or question being asked")
    max_words: int = Field(35, ge=15, le=60, description="Maximum word count cap (optimal 29-35)")
    conversational_rewrite: bool = Field(True, description="Whether to convert formal connectors into conversational spoken language")
    expand_speech_tokens: bool = Field(True, description="Whether to normalize numbers, currencies, and abbreviations into spoken words")


class VoiceAnswerResponse(BaseModel):
    """Optimized direct voice answer for smart speakers and voice assistants."""
    model_config = ConfigDict(extra="forbid")

    question: str = Field(..., description="Voice question addressed")
    direct_answer: str = Field(..., description="Concise, speakable direct answer")
    word_count: int = Field(..., ge=0, description="Word count of direct answer")
    is_optimal_length: bool = Field(..., description="Whether answer is within optimal 20-40 word window")
    speech_duration_seconds: float = Field(..., ge=0.0, description="Estimated audio playback duration at average speaking rate (150 wpm)")
    conversational_text: str = Field(..., description="Full text rewritten with conversational phrasing")
    normalized_speech_text: str = Field(..., description="Text with numbers, currencies, and abbreviations expanded phonetically")


class SpeakableSchemaRequest(BaseModel):
    """Request to generate Schema.org SpeakableSpecification JSON-LD."""
    model_config = ConfigDict(extra="forbid")

    url: str = Field(..., description="Canonical page URL")
    page_title: str = Field(..., min_length=1, description="Title of the page")
    headline: Optional[str] = Field(None, description="Headline of article or primary section")
    css_selectors: Optional[List[str]] = Field(None, description="CSS selectors targeting speakable sections")
    xpaths: Optional[List[str]] = Field(None, description="XPath expressions targeting speakable sections")
    selector_type: SpeakableSelectorType = Field(SpeakableSelectorType.CSS_SELECTOR, description="Selector mode for Speakable specification")


class SpeakableSchemaResponse(BaseModel):
    """Generated Schema.org SpeakableSpecification JSON-LD markup."""
    model_config = ConfigDict(extra="forbid")

    schema_json_ld: Dict[str, Any] = Field(..., description="Valid Schema.org WebPage with SpeakableSpecification")
    schema_markup_string: str = Field(..., description="Formatted JSON-LD script tag string")
    used_selectors: List[str] = Field(..., description="Selectors applied in speakable property")
    selector_type: SpeakableSelectorType = Field(..., description="Selector type used")
    google_speakable_compliant: bool = Field(..., description="Whether schema passes Google Assistant speakable rules")
    validation_warnings: List[str] = Field(default_factory=list, description="Validation notes or warnings")


class SsmlGenerateRequest(BaseModel):
    """Request to generate W3C SSML 1.1 markup for voice synthesis."""
    model_config = ConfigDict(extra="forbid")

    text: str = Field(..., min_length=1, description="Text to convert to SSML")
    speaking_rate: str = Field("medium", description="Prosody speaking rate (x-slow, slow, medium, fast, x-fast)")
    pitch: str = Field("medium", description="Prosody pitch (x-low, low, medium, high, x-high)")
    add_sentence_breaks: bool = Field(True, description="Whether to insert natural pauses between sentences")
    break_time_ms: int = Field(350, ge=100, le=2000, description="Pause duration between sentences in milliseconds")
    emphasize_keywords: Optional[List[str]] = Field(None, description="List of keywords to wrap in <emphasis level='moderate'>")


class SsmlGenerateResponse(BaseModel):
    """W3C SSML 1.1 voice synthesis markup."""
    model_config = ConfigDict(extra="forbid")

    ssml_markup: str = Field(..., description="W3C SSML 1.1 XML string")
    plain_text: str = Field(..., description="Clean plain text without SSML tags")
    estimated_audio_duration_seconds: float = Field(..., ge=0.0, description="Estimated playback time in seconds")
    sentence_count: int = Field(..., ge=0, description="Total sentences marked up")
    speaking_rate: str = Field(..., description="Speaking rate used")


class VoiceQueryExpandRequest(BaseModel):
    """Request to expand a root keyword into conversational voice queries."""
    model_config = ConfigDict(extra="forbid")

    keyword: str = Field(..., min_length=1, description="Root topic or keyword")
    include_assistant_triggers: bool = Field(True, description="Include 'Hey Google', 'Alexa', 'Siri' triggers")
    include_local_variations: bool = Field(True, description="Include 'near me', 'nearby', 'open now' variations")
    include_comparison_queries: bool = Field(True, description="Include 'vs', 'difference between', 'better than' variations")


class VoiceQueryExpandResponse(BaseModel):
    """Expanded conversational and natural language voice queries."""
    model_config = ConfigDict(extra="forbid")

    keyword: str = Field(..., description="Root keyword")
    total_queries: int = Field(..., ge=0, description="Total generated voice queries")
    question_queries: Dict[str, List[str]] = Field(..., description="Queries grouped by 5W1H question modifier")
    assistant_queries: List[str] = Field(default_factory=list, description="Queries formatted with voice assistant prefixes")
    local_queries: List[str] = Field(default_factory=list, description="Local intent voice queries")
    action_queries: List[str] = Field(default_factory=list, description="Action and transactional voice queries")
    comparison_queries: List[str] = Field(default_factory=list, description="Comparison voice queries")


class VoiceStandardsResponse(BaseModel):
    """Authoritative voice search, assistant guidelines, and SSML specifications."""
    model_config = ConfigDict(extra="forbid")

    optimal_answer_length: Dict[str, Any] = Field(..., description="Optimal word count, character count, and sentence bounds")
    supported_platforms: List[str] = Field(..., description="Supported voice platforms and assistants")
    speakable_spec_rules: Dict[str, Any] = Field(..., description="Google guidelines for SpeakableSchema")
    ssml_specifications: Dict[str, Any] = Field(..., description="W3C SSML 1.1 tag and attribute specifications")
    readability_benchmarks: Dict[str, Any] = Field(..., description="Readability grade and cadence benchmarks for audio TTS")


# ==============================================================================
# Enterprise Multi-Modal Visual Search, Google Lens & Image Entity Schemas (TASK-119)
# ==============================================================================

class VisualReadinessTier(str, Enum):
    """Categorical tier for visual search, Google Lens, and Discover readiness."""
    OPTIMAL = "optimal"        # >= 85.0
    ACCEPTABLE = "acceptable"  # 70.0 - 84.9
    DEGRADED = "degraded"      # 50.0 - 69.9
    CRITICAL = "critical"      # < 50.0


class VisualEntityCategory(str, Enum):
    """Entity categorization for visual recognition and knowledge graph mapping."""
    PRODUCT = "product"
    BRAND = "brand"
    LANDMARK = "landmark"
    OBJECT = "object"
    STYLE = "style"
    COLOR = "color"
    MATERIAL = "material"
    PERSON = "person"


class VisualEntity(BaseModel):
    """Detected or linked visual entity for multi-modal search engines."""
    model_config = ConfigDict(extra="forbid")

    name: str = Field(..., description="Entity name or label")
    category: VisualEntityCategory = Field(..., description="Entity taxonomy classification")
    confidence: float = Field(..., ge=0.0, le=1.0, description="Confidence score of entity detection")
    wikidata_id: Optional[str] = Field(None, description="Wikidata QID entity identifier (e.g. Q1321)")
    schema_type: Optional[str] = Field(None, description="Schema.org type mapping (e.g. Product, Brand, Place)")


class MultiSearchQuery(BaseModel):
    """Google Lens multi-search combination (visual image + text refinement)."""
    model_config = ConfigDict(extra="forbid")

    query_text: str = Field(..., description="Refinement text query appended to image")
    attribute_type: str = Field(..., description="Attribute modified (e.g. color, material, style, occasion)")
    intent: str = Field(..., description="User search intent (e.g. purchase, alternative, styling, comparison)")
    estimated_lens_propensity: float = Field(..., ge=0.0, le=100.0, description="Propensity score of query combination")


class VisualReadinessScore(BaseModel):
    """Decomposed multi-factor visual search readiness score."""
    model_config = ConfigDict(extra="forbid")

    composite_score: float = Field(..., ge=0.0, le=100.0, description="Overall readiness score (0-100)")
    tier: VisualReadinessTier = Field(..., description="Readiness health tier")
    resolution_factor: float = Field(..., ge=0.0, le=25.0, description="Resolution & aspect ratio score (0-25)")
    co_occurrence_factor: float = Field(..., ge=0.0, le=25.0, description="Semantic co-occurrence score (0-25)")
    metadata_factor: float = Field(..., ge=0.0, le=20.0, description="IPTC & EXIF metadata score (0-20)")
    schema_factor: float = Field(..., ge=0.0, le=15.0, description="ImageObject structured data score (0-15)")
    compliance_factor: float = Field(..., ge=0.0, le=15.0, description="Discover & SafeSearch compliance score (0-15)")
    recommendations: List[str] = Field(default_factory=list, description="Prioritized remediation recommendations")


class VisualSearchAuditRequest(BaseModel):
    """Request to audit an image asset for Google Lens and visual search readiness."""
    model_config = ConfigDict(extra="forbid")

    image_url: str = Field(..., description="Publicly accessible URL of the image")
    image_width: Optional[int] = Field(1200, ge=1, description="Image pixel width")
    image_height: Optional[int] = Field(800, ge=1, description="Image pixel height")
    image_format: Optional[str] = Field("WEBP", description="File format (e.g. WEBP, AVIF, JPEG, PNG)")
    alt_text: Optional[str] = Field("", description="Image HTML alt attribute")
    caption: Optional[str] = Field("", description="Visible image caption or figcaption")
    target_keyword: Optional[str] = Field("", description="Target search query or product name")
    page_heading: Optional[str] = Field("", description="Adjacent H1/H2 heading")
    surrounding_text: Optional[str] = Field("", description="Surrounding body paragraph text")
    has_image_schema: Optional[bool] = Field(False, description="Whether Schema.org ImageObject is present")
    license_url: Optional[str] = Field(None, description="URL explaining image licensing rights")
    creator_name: Optional[str] = Field(None, description="Photographer, artist, or organization credit")
    max_image_preview_large: Optional[bool] = Field(True, description="Whether max-image-preview:large meta tag is present")


class VisualSearchAuditResponse(BaseModel):
    """Audit results detailing Google Lens, Discover, and visual SEO readiness."""
    model_config = ConfigDict(extra="forbid")

    image_url: str = Field(..., description="Audited image URL")
    audit_timestamp: str = Field(..., description="Timestamp of visual audit")
    readiness: VisualReadinessScore = Field(..., description="Composite readiness evaluation")
    detected_entities: List[VisualEntity] = Field(default_factory=list, description="Extracted visual and semantic entities")
    discover_eligible: bool = Field(..., description="Whether image meets Google Discover 1200px and meta requirements")
    safesearch_compliant: bool = Field(..., description="Whether context passes SafeSearch content safety heuristics")
    licensable_badge_eligible: bool = Field(..., description="Whether image qualifies for Google Images Licensable badge")
    co_occurrence_score: float = Field(..., ge=0.0, le=100.0, description="Alignment between image and document semantics")


class ImageSchemaGenRequest(BaseModel):
    """Request to generate Schema.org ImageObject JSON-LD structured data."""
    model_config = ConfigDict(extra="forbid")

    content_url: str = Field(..., description="Direct URL to full-resolution image file")
    thumbnail_url: Optional[str] = Field(None, description="Direct URL to thumbnail image")
    name: str = Field(..., min_length=1, description="Image title or subject name")
    caption: Optional[str] = Field(None, description="Descriptive image caption")
    description: Optional[str] = Field(None, description="Full image description")
    width: Optional[int] = Field(None, ge=1, description="Image width in pixels")
    height: Optional[int] = Field(None, ge=1, description="Image height in pixels")
    creator_name: Optional[str] = Field(None, description="Name of creator or photographer")
    creator_type: Optional[str] = Field("Organization", description="Type of creator (Person or Organization)")
    license_url: Optional[str] = Field(None, description="License terms URL for Google Images Licensable badge")
    acquire_license_page: Optional[str] = Field(None, description="URL where users can purchase or acquire a license")
    representative_of_page: Optional[bool] = Field(True, description="Whether image is the primary visual entity of page")
    about_entities: Optional[List[str]] = Field(None, description="Names of primary entities depicted in image")


class ImageSchemaGenResponse(BaseModel):
    """Generated Schema.org ImageObject JSON-LD markup and validation status."""
    model_config = ConfigDict(extra="forbid")

    schema_json_ld: Dict[str, Any] = Field(..., description="Schema.org JSON-LD object")
    schema_snippet_html: str = Field(..., description="Embeddable <script type='application/ld+json'> HTML tag")
    has_licensing_badge_markup: bool = Field(..., description="True if license and acquireLicensePage are configured")
    validation_warnings: List[str] = Field(default_factory=list, description="Validation recommendations")


class MultiSearchVariationsRequest(BaseModel):
    """Request to generate Google Lens multi-search text refinement combinations."""
    model_config = ConfigDict(extra="forbid")

    primary_entity: str = Field(..., min_length=1, description="Primary visual object or product (e.g. 'linen blazer')")
    attributes: Optional[Dict[str, str]] = Field(None, description="Known attributes (e.g. {'color': 'beige', 'material': 'linen'})")
    target_query: Optional[str] = Field(None, description="Optional custom base query override")


class MultiSearchVariationsResponse(BaseModel):
    """Generated Google Lens multi-search query combinations."""
    model_config = ConfigDict(extra="forbid")

    primary_entity: str = Field(..., description="Audited primary visual entity")
    multi_search_queries: List[MultiSearchQuery] = Field(..., description="Synthesized multi-search query variations")
    total_variations: int = Field(..., ge=0, description="Total count of variations generated")


class ContextAlignmentRequest(BaseModel):
    """Request to evaluate and optimize semantic co-occurrence across image context signals."""
    model_config = ConfigDict(extra="forbid")

    filename: str = Field(..., description="Raw image filename (e.g. 'IMG_2048.JPG' or 'leather-office-chair.webp')")
    alt_text: str = Field(..., description="Current alt text attribute")
    caption: Optional[str] = Field("", description="Current image caption")
    target_keyword: str = Field(..., min_length=1, description="Primary target keyword or product name")
    heading: Optional[str] = Field("", description="Closest preceding heading")
    surrounding_text: Optional[str] = Field("", description="Adjacent body copy")


class ContextAlignmentResponse(BaseModel):
    """Audit and optimized suggestions for image contextual alignment."""
    model_config = ConfigDict(extra="forbid")

    co_occurrence_score: float = Field(..., ge=0.0, le=100.0, description="Overall contextual alignment score")
    filename_score: float = Field(..., ge=0.0, le=100.0, description="Filename descriptiveness and kebab-case score")
    alt_text_score: float = Field(..., ge=0.0, le=100.0, description="Alt text descriptiveness and length score")
    caption_score: float = Field(..., ge=0.0, le=100.0, description="Caption quality score")
    surrounding_text_score: float = Field(..., ge=0.0, le=100.0, description="Body copy semantic overlap score")
    optimized_filename: str = Field(..., description="Recommended SEO-friendly kebab-case filename")
    optimized_alt_text: str = Field(..., description="Recommended accessible and descriptive alt text")
    optimized_caption: str = Field(..., description="Recommended contextual figcaption")
    recommendations: List[str] = Field(default_factory=list, description="Actionable recommendations")


class VisualSearchStandardsResponse(BaseModel):
    """Authoritative standards catalog for Google Lens, Google Images, Discover, and SafeSearch."""
    model_config = ConfigDict(extra="forbid")

    google_discover_standards: Dict[str, Any] = Field(..., description="Specifications for Google Discover image inclusion")
    google_lens_best_practices: Dict[str, Any] = Field(..., description="Optimizations for Google Lens visual entity recognition")
    licensable_badge_requirements: Dict[str, Any] = Field(..., description="Google Images licensable badge requirements")
    safesearch_guidelines: Dict[str, Any] = Field(..., description="Google SafeSearch compliance thresholds")
    recommended_image_formats: List[str] = Field(..., description="Recommended next-gen image file formats")


# ============================================================================
# TASK-120: Enterprise E-Commerce Product SEO & Merchant Center Free Listings
# ============================================================================

class ProductAvailability(str, Enum):
    """Schema.org ItemAvailability enumeration."""
    IN_STOCK = "https://schema.org/InStock"
    OUT_OF_STOCK = "https://schema.org/OutOfStock"
    PRE_ORDER = "https://schema.org/PreOrder"
    BACK_ORDER = "https://schema.org/BackOrder"
    DISCONTINUED = "https://schema.org/Discontinued"
    IN_STORE_ONLY = "https://schema.org/InStoreOnly"
    ONLINE_ONLY = "https://schema.org/OnlineOnly"


class ItemCondition(str, Enum):
    """Schema.org OfferItemCondition enumeration."""
    NEW = "https://schema.org/NewCondition"
    REFURBISHED = "https://schema.org/RefurbishedCondition"
    USED = "https://schema.org/UsedCondition"
    DAMAGED = "https://schema.org/DamagedCondition"


class ReturnPolicyCategory(str, Enum):
    """Schema.org MerchantReturnEnumeration."""
    FINITE_WINDOW = "https://schema.org/MerchantReturnFiniteReturnWindow"
    NOT_PERMITTED = "https://schema.org/MerchantReturnNotPermitted"
    UNLIMITED_WINDOW = "https://schema.org/MerchantReturnUnlimitedWindow"


class ReturnFeesEnumeration(str, Enum):
    """Schema.org ReturnFeesEnumeration."""
    FREE_RETURN = "https://schema.org/FreeReturn"
    RETURN_SHIPPING_FEES = "https://schema.org/ReturnShippingFees"
    RETURN_FEES_CUSTOMER_RESPONSIBILITY = "https://schema.org/ReturnFeesCustomerResponsibility"


class ProductSEOReadinessTier(str, Enum):
    """Readiness classification for Google Shopping Rich Results & Merchant Center Free Listings."""
    OPTIMAL = "OPTIMAL"          # 85-100: Eligible for all rich badges, Google Shopping tab, price drops
    ACCEPTABLE = "ACCEPTABLE"    # 70-84.9: Eligible for basic rich results, minor missing metadata
    DEGRADED = "DEGRADED"        # 50-69.9: Ineligible for trust badges (shipping/return/GTIN missing)
    CRITICAL = "CRITICAL"        # < 50: Ineligible for rich results or schema parsing error


class ProductShippingInput(BaseModel):
    """Shipping configuration for Google Merchant Center free listings."""
    model_config = ConfigDict(extra="forbid")

    shipping_rate: float = Field(0.0, ge=0.0, description="Shipping cost in target currency")
    shipping_currency: str = Field("USD", min_length=3, max_length=3, description="ISO 4217 currency code")
    shipping_destination_country: str = Field("US", min_length=2, max_length=2, description="ISO 3166-1 alpha-2 country code")
    min_transit_days: int = Field(1, ge=0, description="Minimum transit delivery time in business days")
    max_transit_days: int = Field(3, ge=0, description="Maximum transit delivery time in business days")
    min_handling_days: int = Field(0, ge=0, description="Minimum handling time in business days")
    max_handling_days: int = Field(1, ge=0, description="Maximum handling time in business days")


class ProductReturnPolicyInput(BaseModel):
    """Merchant return policy for Google Shopping free listings & trust badges."""
    model_config = ConfigDict(extra="forbid")

    applicable_country: str = Field("US", min_length=2, max_length=2, description="ISO 3166-1 alpha-2 country code")
    return_policy_category: ReturnPolicyCategory = Field(
        ReturnPolicyCategory.FINITE_WINDOW,
        description="Return window policy category"
    )
    merchant_return_days: int = Field(30, ge=0, description="Number of days permitted for returns")
    return_fees: ReturnFeesEnumeration = Field(
        ReturnFeesEnumeration.FREE_RETURN,
        description="Return shipping fee structure"
    )
    return_shipping_fee: Optional[float] = Field(None, ge=0.0, description="Fixed return shipping fee if applicable")
    refund_type: str = Field("https://schema.org/FullRefund", description="Type of refund offered")


class ProductReviewInput(BaseModel):
    """Customer product review snippet input."""
    model_config = ConfigDict(extra="forbid")

    author: str = Field(..., min_length=1, description="Review author or verified purchaser name")
    review_rating: float = Field(..., ge=1.0, le=5.0, description="Numerical rating out of 5")
    review_body: Optional[str] = Field(None, description="Review feedback commentary")
    date_published: Optional[str] = Field(None, description="ISO 8601 date review was published")


class ProductVariantInput(BaseModel):
    """Variant specification for multi-variant product groups (ProductGroup)."""
    model_config = ConfigDict(extra="forbid")

    name: str = Field(..., min_length=1, description="Variant name, e.g. 'Pro Chair - Black / Large'")
    sku: Optional[str] = Field(None, description="Variant Stock Keeping Unit")
    gtin: Optional[str] = Field(None, description="Variant GS1 barcode (GTIN-8/12/13/14)")
    price: float = Field(..., ge=0.0, description="Variant price")
    price_currency: str = Field("USD", min_length=3, max_length=3, description="ISO 4217 currency")
    availability: ProductAvailability = Field(ProductAvailability.IN_STOCK, description="Stock status")
    color: Optional[str] = Field(None, description="Color attribute value")
    size: Optional[str] = Field(None, description="Size attribute value")
    material: Optional[str] = Field(None, description="Material attribute value")
    image_url: Optional[str] = Field(None, description="Variant specific image URL")


class ProductSEOAuditRequest(BaseModel):
    """Request payload for E-Commerce Product SEO and Merchant Center audit."""
    model_config = ConfigDict(extra="forbid")

    name: str = Field(..., min_length=1, description="Product title / name")
    description: str = Field(..., min_length=1, description="Product description body")
    brand: Optional[str] = Field(None, description="Brand name or manufacturer")
    sku: Optional[str] = Field(None, description="Stock Keeping Unit")
    gtin: Optional[str] = Field(None, description="GS1 Barcode (GTIN-8, UPC, EAN-13, GTIN-14)")
    mpn: Optional[str] = Field(None, description="Manufacturer Part Number")
    price: float = Field(..., description="Product offer price")
    price_currency: str = Field("USD", min_length=3, max_length=3, description="ISO 4217 currency code")
    availability: ProductAvailability = Field(ProductAvailability.IN_STOCK, description="Product stock availability")
    item_condition: ItemCondition = Field(ItemCondition.NEW, description="Item condition")
    price_valid_until: Optional[str] = Field(None, description="ISO 8601 date when price expires (YYYY-MM-DD)")
    image_urls: List[str] = Field(default_factory=list, description="Product photography URLs")
    category: Optional[str] = Field(None, description="Google product category or breadcrumb")
    rating_value: Optional[float] = Field(None, ge=1.0, le=5.0, description="Average review rating")
    review_count: Optional[int] = Field(None, ge=0, description="Total verified review count")
    reviews: List[ProductReviewInput] = Field(default_factory=list, description="Individual review snippets")
    shipping: Optional[ProductShippingInput] = Field(None, description="Shipping details for Merchant Center")
    return_policy: Optional[ProductReturnPolicyInput] = Field(None, description="Return policy details")
    variants: List[ProductVariantInput] = Field(default_factory=list, description="Product variants if applicable")


class GTINValidationResult(BaseModel):
    """Validation diagnostics for GS1 GTIN / UPC / EAN identifiers."""
    model_config = ConfigDict(extra="forbid")

    raw_gtin: str = Field(..., description="Supplied GTIN string")
    is_valid: bool = Field(..., description="Whether GTIN checksum passes GS1 standard")
    format_type: str = Field(..., description="Identified format: GTIN-8, GTIN-12 (UPC), GTIN-13 (EAN), GTIN-14, or INVALID")
    check_digit: Optional[int] = Field(None, description="Calculated expected check digit")
    actual_digit: Optional[int] = Field(None, description="Actual trailing digit in barcode")
    issues: List[str] = Field(default_factory=list, description="Validation issues identified")


class ProductTitleAuditResult(BaseModel):
    """Evaluation of product title quality for Google Shopping & Organic SERP."""
    model_config = ConfigDict(extra="forbid")

    title: str = Field(..., description="Evaluated title")
    length: int = Field(..., description="Character count")
    has_brand: bool = Field(..., description="Whether title includes brand name")
    has_promotional_spam: bool = Field(..., description="Whether title contains spammy triggers (e.g. FREE SHIPPING)")
    is_all_caps: bool = Field(..., description="Whether title is excessively capitalized")
    score: float = Field(..., ge=0.0, le=100.0, description="Title quality score (0-100)")
    optimized_title: str = Field(..., description="Recommended optimized title")
    recommendations: List[str] = Field(default_factory=list, description="Title improvement recommendations")


class ProductSEOAuditResponse(BaseModel):
    """Comprehensive E-Commerce Product SEO & Merchant Center Readiness Audit Response."""
    model_config = ConfigDict(extra="forbid")

    composite_score: float = Field(..., ge=0.0, le=100.0, description="Overall product SEO readiness score (0-100)")
    readiness_tier: ProductSEOReadinessTier = Field(..., description="Product SEO readiness tier classification")
    core_metadata_factor: float = Field(..., ge=0.0, le=100.0, description="Core title, description, brand score (20%)")
    pricing_offer_factor: float = Field(..., ge=0.0, le=100.0, description="Pricing, currency, availability score (25%)")
    merchant_fulfillment_factor: float = Field(..., ge=0.0, le=100.0, description="Shipping & Return policy score (20%)")
    social_proof_factor: float = Field(..., ge=0.0, le=100.0, description="Ratings & Reviews score (20%)")
    identifier_factor: float = Field(..., ge=0.0, le=100.0, description="GTIN / MPN / SKU precision score (15%)")
    gtin_validation: Optional[GTINValidationResult] = Field(None, description="GTIN diagnostics")
    title_audit: ProductTitleAuditResult = Field(..., description="Title SEO diagnostics")
    merchant_center_eligible: bool = Field(..., description="Whether product qualifies for Google Merchant Center free listings")
    rich_result_eligible: bool = Field(..., description="Whether product qualifies for Google Product Rich Results (stars/price/availability)")
    warnings: List[str] = Field(default_factory=list, description="Identified deficiencies")
    prioritized_recommendations: List[str] = Field(default_factory=list, description="Ranked remediation actions")


class ProductSchemaGenerateRequest(BaseModel):
    """Request to synthesize Schema.org Product or ProductGroup JSON-LD."""
    model_config = ConfigDict(extra="forbid")

    product_data: ProductSEOAuditRequest = Field(..., description="Product details for schema generation")
    include_script_tag: bool = Field(True, description="Whether to wrap in HTML <script type='application/ld+json'>")


class ProductSchemaGenerateResponse(BaseModel):
    """Response containing synthesized Schema.org Product or ProductGroup JSON-LD."""
    model_config = ConfigDict(extra="forbid")

    schema_type: str = Field(..., description="Schema type synthesized: Product or ProductGroup")
    schema_payload: Dict[str, Any] = Field(..., description="Raw Schema.org JSON-LD dictionary")
    formatted_snippet: str = Field(..., description="Pretty-printed JSON-LD with optional script tags")
    rich_result_features: List[str] = Field(..., description="List of Google Rich Result badges enabled")


class ProductStandardsResponse(BaseModel):
    """Authoritative reference for Google Shopping & Product Rich Results standards."""
    model_config = ConfigDict(extra="forbid")

    rich_results_spec: Dict[str, Any] = Field(..., description="Google Search Central Product structured data spec")
    merchant_center_free_listings: Dict[str, Any] = Field(..., description="Google Merchant Center free listings requirements")
    gtin_standards: Dict[str, Any] = Field(..., description="GS1 Barcode validation rules")
    variant_group_rules: Dict[str, Any] = Field(..., description="ProductGroup and variesBy guidelines")


# ============================================================================
# Section 44: Enterprise News & Editorial Publishing SEO (TASK-121)
# ============================================================================

class NewsArticleType(str, Enum):
    """Schema.org Article and NewsArticle specialization types."""
    NEWS_ARTICLE = "NewsArticle"
    ANALYSIS_NEWS_ARTICLE = "AnalysisNewsArticle"
    OPINION_NEWS_ARTICLE = "OpinionNewsArticle"
    REVIEW_NEWS_ARTICLE = "ReviewNewsArticle"
    LIVE_BLOG_POSTING = "LiveBlogPosting"
    REPORTAGE_NEWS_ARTICLE = "ReportageNewsArticle"


class NewsSEOReadinessTier(str, Enum):
    """Google News & Discover optimization readiness tier."""
    OPTIMAL = "OPTIMAL"
    ACCEPTABLE = "ACCEPTABLE"
    DEGRADED = "DEGRADED"
    CRITICAL = "CRITICAL"


class NewsPaywallAccessType(str, Enum):
    """Access restrictions for subscription/metered news content."""
    FREE = "Free"
    METERED = "Metered"
    SUBSCRIPTION_PAYWALL = "SubscriptionPaywall"
    HARD_PAYWALL = "HardPaywall"


class NewsAuthorInput(BaseModel):
    """Author attribution metadata conforming to journalistic E-E-A-T."""
    model_config = ConfigDict(extra="forbid")

    name: str = Field(..., min_length=1, max_length=150, description="Author full name")
    job_title: Optional[str] = Field(None, max_length=150, description="Journalistic role or beat, e.g. Senior Tech Reporter")
    bio: Optional[str] = Field(None, max_length=1000, description="Author credentials and editorial background")
    same_as: List[str] = Field(default_factory=list, description="Authoritative profile links (X, LinkedIn, Muck Rack, Wikipedia)")
    email: Optional[str] = Field(None, max_length=150, description="Public editorial contact email")


class NewsPublisherInput(BaseModel):
    """Publisher and news media organization trust signals."""
    model_config = ConfigDict(extra="forbid")

    name: str = Field(..., min_length=1, max_length=150, description="Publication name")
    url: str = Field(..., description="Publication home URL")
    logo_url: Optional[str] = Field(None, description="Organization logo image URL (min 60x600px ideal)")
    masthead_url: Optional[str] = Field(None, description="Public editorial masthead URL")
    corrections_policy_url: Optional[str] = Field(None, description="Corrections policy page URL")
    ethics_policy_url: Optional[str] = Field(None, description="Code of editorial ethics URL")
    diversity_policy_url: Optional[str] = Field(None, description="Diversity policy URL")
    fact_checking_policy_url: Optional[str] = Field(None, description="Verification and fact-checking policy URL")


class LiveBlogUpdateInput(BaseModel):
    """Individual live blog micro-post update for LiveBlogPosting schema."""
    model_config = ConfigDict(extra="forbid")

    update_id: str = Field(..., min_length=1, max_length=100, description="Unique anchor ID for this live update")
    headline: str = Field(..., min_length=3, max_length=200, description="Headline or timestamp label for update")
    article_body: str = Field(..., min_length=10, description="Body content of the live update")
    date_published: str = Field(..., description="ISO 8601 published datetime")
    date_modified: Optional[str] = Field(None, description="ISO 8601 modified datetime")
    author_name: Optional[str] = Field(None, max_length=150, description="Reporting author for this update")
    update_url: Optional[str] = Field(None, description="Direct URL anchor to this update")


class NewsPaywallConfigInput(BaseModel):
    """Paywall and metered access configuration for Google Search Central."""
    model_config = ConfigDict(extra="forbid")

    is_accessible_for_free: bool = Field(False, description="Whether full article is free or behind a paywall barrier")
    css_selector: str = Field(..., min_length=1, max_length=150, description="CSS selector for paywalled content element")
    access_type: NewsPaywallAccessType = Field(NewsPaywallAccessType.SUBSCRIPTION_PAYWALL, description="Subscription model")


class NewsArticleAuditRequest(BaseModel):
    """Request payload for evaluating an article for Google News and Discover."""
    model_config = ConfigDict(extra="forbid")

    headline: str = Field(..., min_length=5, max_length=300, description="Article headline / title")
    date_published: str = Field(..., description="ISO 8601 publication timestamp")
    date_modified: Optional[str] = Field(None, description="ISO 8601 modification timestamp")
    lead_paragraph: str = Field(..., min_length=10, description="First paragraph / lede containing 5W1H core facts")
    body_text: str = Field(..., min_length=50, description="Full editorial body content")
    dateline: Optional[str] = Field(None, max_length=150, description="Journalistic dateline, e.g. 'WASHINGTON (AP)'")
    author: Optional[NewsAuthorInput] = Field(None, description="Author entity")
    publisher: Optional[NewsPublisherInput] = Field(None, description="Publisher organization")
    hero_image_url: Optional[str] = Field(None, description="Main lead image URL")
    hero_image_width: Optional[int] = Field(None, ge=1, description="Lead image pixel width")
    hero_image_height: Optional[int] = Field(None, ge=1, description="Lead image pixel height")
    robots_meta: Optional[str] = Field(None, description="Page robots meta content (e.g. 'index, follow, max-image-preview:large')")
    paywall_config: Optional[NewsPaywallConfigInput] = Field(None, description="Paywall configuration if restricted")
    original_sources: List[str] = Field(default_factory=list, description="URLs or citations of primary source materials")


class NewsHeadlineAuditResult(BaseModel):
    """Diagnostic audit of news headline quality and clickbait propensity."""
    model_config = ConfigDict(extra="forbid")

    score: float = Field(..., ge=0.0, le=100.0, description="Headline quality score (0-100)")
    char_count: int = Field(..., ge=0, description="Headline character length")
    word_count: int = Field(..., ge=0, description="Headline word count")
    clickbait_detected: bool = Field(..., description="Whether sensationalist or curiosity gap patterns were detected")
    flags: List[str] = Field(default_factory=list, description="Diagnostic warnings and triggers")
    suggestions: List[str] = Field(default_factory=list, description="Actionable headline optimization advice")
    optimized_headline: str = Field(..., description="Cleaned, journalistic suggested headline")


class NewsDiscoverAuditResult(BaseModel):
    """Google Discover eligibility and visual engagement diagnostics."""
    model_config = ConfigDict(extra="forbid")

    is_eligible: bool = Field(..., description="Whether article meets baseline Google Discover requirements")
    score: float = Field(..., ge=0.0, le=100.0, description="Discover readiness score (0-100)")
    max_image_preview_large: bool = Field(..., description="Whether max-image-preview:large directive is present")
    resolution_compliant: bool = Field(..., description="Whether hero image width is at least 1200px")
    aspect_ratio_compliant: bool = Field(..., description="Whether hero image has 16:9, 4:3, or 1:1 aspect ratio")
    flags: List[str] = Field(default_factory=list, description="Discover blockers and warnings")
    recommendations: List[str] = Field(default_factory=list, description="Remediation steps for Discover inclusion")


class NewsSEOAuditResponse(BaseModel):
    """Complete multi-factor Google News and Discover audit report."""
    model_config = ConfigDict(extra="forbid")

    composite_score: float = Field(..., ge=0.0, le=100.0, description="Composite News SEO readiness score (0-100)")
    readiness_tier: NewsSEOReadinessTier = Field(..., description="Readiness tier classification")
    freshness_factor: float = Field(..., ge=0.0, le=100.0, description="Freshness and dateline score")
    discover_factor: float = Field(..., ge=0.0, le=100.0, description="Discover visual asset and preview score")
    eeat_factor: float = Field(..., ge=0.0, le=100.0, description="Journalistic E-E-A-T and transparency score")
    schema_paywall_factor: float = Field(..., ge=0.0, le=100.0, description="Structured data and paywall compliance score")
    headline_factor: float = Field(..., ge=0.0, le=100.0, description="Headline integrity and non-clickbait score")
    is_google_news_eligible: bool = Field(..., description="Passes Google News inclusion criteria")
    is_discover_eligible: bool = Field(..., description="Passes Google Discover feed criteria")
    headline_audit: NewsHeadlineAuditResult = Field(..., description="Headline diagnostics")
    discover_audit: NewsDiscoverAuditResult = Field(..., description="Discover diagnostics")
    prioritized_recommendations: List[str] = Field(default_factory=list, description="Ranked editorial remediations")


class NewsSchemaGenerateRequest(BaseModel):
    """Request payload for generating Schema.org NewsArticle structured data."""
    model_config = ConfigDict(extra="forbid")

    article_type: NewsArticleType = Field(NewsArticleType.NEWS_ARTICLE, description="Schema.org article type")
    headline: str = Field(..., min_length=5, max_length=300, description="Article headline")
    description: str = Field(..., min_length=10, max_length=500, description="Short summary or meta description")
    date_published: str = Field(..., description="ISO 8601 publication datetime")
    date_modified: Optional[str] = Field(None, description="ISO 8601 modification datetime")
    canonical_url: str = Field(..., description="Canonical URL of article")
    image_urls: List[str] = Field(default_factory=list, description="Array of image URLs")
    dateline: Optional[str] = Field(None, max_length=150, description="Dateline string")
    author: Optional[NewsAuthorInput] = Field(None, description="Author entity")
    publisher: Optional[NewsPublisherInput] = Field(None, description="Publisher entity")
    paywall_config: Optional[NewsPaywallConfigInput] = Field(None, description="Paywall config if restricted")
    include_script_tag: bool = Field(True, description="Wrap payload in HTML script tag")


class NewsSchemaGenerateResponse(BaseModel):
    """Synthesized Schema.org NewsArticle JSON-LD response."""
    model_config = ConfigDict(extra="forbid")

    schema_payload: Dict[str, Any] = Field(..., description="Raw Schema.org JSON-LD dict")
    formatted_snippet: str = Field(..., description="Pretty-printed JSON-LD with optional script tags")
    validation_warnings: List[str] = Field(default_factory=list, description="Any non-fatal schema warnings")


class LiveBlogGenerateRequest(BaseModel):
    """Request payload for generating Schema.org LiveBlogPosting structured data."""
    model_config = ConfigDict(extra="forbid")

    headline: str = Field(..., min_length=5, max_length=300, description="Live blog overall event headline")
    description: str = Field(..., min_length=10, max_length=500, description="Live blog event summary")
    coverage_start_time: str = Field(..., description="ISO 8601 live coverage start datetime")
    coverage_end_time: Optional[str] = Field(None, description="ISO 8601 live coverage end datetime if closed")
    canonical_url: str = Field(..., description="Live blog canonical URL")
    publisher: Optional[NewsPublisherInput] = Field(None, description="Publisher organization")
    author: Optional[NewsAuthorInput] = Field(None, description="Lead live blog editor")
    updates: List[LiveBlogUpdateInput] = Field(default_factory=list, description="Micro-updates in reverse chronological order")
    include_script_tag: bool = Field(True, description="Wrap payload in HTML script tag")


class LiveBlogGenerateResponse(BaseModel):
    """Synthesized Schema.org LiveBlogPosting JSON-LD response."""
    model_config = ConfigDict(extra="forbid")

    schema_payload: Dict[str, Any] = Field(..., description="Raw Schema.org JSON-LD dict")
    formatted_snippet: str = Field(..., description="Pretty-printed JSON-LD with optional script tags")
    update_count: int = Field(..., ge=0, description="Total number of live updates encoded")
    validation_warnings: List[str] = Field(default_factory=list, description="Any non-fatal live blog warnings")


class NewsStandardsResponse(BaseModel):
    """Authoritative standards catalog for Google News, Discover & Publisher Center."""
    model_config = ConfigDict(extra="forbid")

    google_news_spec: Dict[str, Any] = Field(..., description="Google News inclusion & technical guidelines")
    google_discover_spec: Dict[str, Any] = Field(..., description="Google Discover feed criteria & visual rules")
    paywall_flexible_sampling_spec: Dict[str, Any] = Field(..., description="Google Search Central paywall structured data guide")
    live_blog_spec: Dict[str, Any] = Field(..., description="LiveBlogPosting schema guidelines for breaking news")


# ============================================================================
# 45. Enterprise Podcast & Audio SEO, PodcastSeries Schema & Transcripts
# ============================================================================

class PodcastAudioReadinessTier(str, Enum):
    OPTIMAL = "OPTIMAL"
    ACCEPTABLE = "ACCEPTABLE"
    DEGRADED = "DEGRADED"
    CRITICAL = "CRITICAL"


class PodcastEnclosureType(str, Enum):
    AUDIO_MPEG = "audio/mpeg"
    AUDIO_MP4 = "audio/mp4"
    AUDIO_AAC = "audio/aac"
    AUDIO_OGG = "audio/ogg"
    AUDIO_X_M4A = "audio/x-m4a"
    AUDIO_WAV = "audio/wav"


class PodcastEpisodeType(str, Enum):
    FULL = "full"
    TRAILER = "trailer"
    BONUS = "bonus"


class PodcastHostInput(BaseModel):
    """Host, co-host, guest, or producer profile for a podcast."""
    model_config = ConfigDict(extra="forbid")

    name: str = Field(..., min_length=1, max_length=150, description="Full name of the speaker/host")
    role: str = Field("Host", description="Role: Host, Co-host, Guest, Producer")
    bio: Optional[str] = Field(None, description="Short biography of the host/guest")
    same_as: List[str] = Field(default_factory=list, description="Social or knowledge graph profile URLs")


class PodcastSeriesInput(BaseModel):
    """Channel-level podcast series metadata."""
    model_config = ConfigDict(extra="forbid")

    title: str = Field(..., min_length=2, max_length=250, description="Podcast show/series title")
    description: str = Field(..., min_length=10, max_length=3000, description="Show description / about summary")
    feed_url: Optional[str] = Field(None, description="Public RSS feed URL")
    website_url: Optional[str] = Field(None, description="Official podcast website URL")
    author: Optional[str] = Field(None, description="Podcast author / organization name")
    owner_email: Optional[str] = Field(None, description="Podcast owner contact email")
    category: str = Field("Technology", description="Primary iTunes / IAB category")
    subcategory: Optional[str] = Field(None, description="Secondary subcategory")
    artwork_url: Optional[str] = Field(None, description="Series cover art URL")
    artwork_width: Optional[int] = Field(None, ge=1, description="Artwork width in pixels")
    artwork_height: Optional[int] = Field(None, ge=1, description="Artwork height in pixels")
    explicit: bool = Field(False, description="Whether podcast contains explicit content")
    language: str = Field("en", description="ISO 639-1 two-letter language code")


class PodcastTranscriptSegmentInput(BaseModel):
    """Timestamped audio transcript cue segment."""
    model_config = ConfigDict(extra="forbid")

    start_time: float = Field(..., ge=0.0, description="Segment start time in seconds")
    end_time: float = Field(..., ge=0.0, description="Segment end time in seconds")
    speaker: Optional[str] = Field(None, description="Speaker identification label")
    text: str = Field(..., min_length=1, description="Spoken dialogue text")


class PodcastClipInput(BaseModel):
    """Highlighted audio moment or key clip."""
    model_config = ConfigDict(extra="forbid")

    title: str = Field(..., min_length=2, max_length=200, description="Clip title")
    start_seconds: int = Field(..., ge=0, description="Clip start offset in seconds")
    end_seconds: int = Field(..., ge=0, description="Clip end offset in seconds")
    description: Optional[str] = Field(None, description="Summary of clip topic")


class PodcastTranscriptFormat(str, Enum):
    VTT = "vtt"
    SRT = "srt"
    HTML = "html"
    TEXT = "text"
    UNKNOWN = "unknown"


class PodcastChapterInput(BaseModel):
    """Timestamped episode chapter marker for player navigation and key moments."""
    model_config = ConfigDict(extra="forbid")

    title: str = Field(..., min_length=1, max_length=200, description="Chapter title")
    start_seconds: int = Field(..., ge=0, description="Chapter start offset in seconds")
    url: Optional[str] = Field(None, description="Optional chapter reference URL")
    img: Optional[str] = Field(None, description="Optional chapter artwork URL")


class PodcastEnclosureInput(BaseModel):
    """Audio media file enclosure specifications."""
    model_config = ConfigDict(extra="forbid")

    url: str = Field(..., description="Direct HTTPS audio download/streaming URL")
    length_bytes: Optional[int] = Field(None, ge=1, description="File size in bytes")
    mime_type: str = Field("audio/mpeg", description="MIME type, e.g. audio/mpeg, audio/mp4")
    duration_seconds: Optional[int] = Field(None, description="Audio duration in seconds")


class PodcastEpisodeAuditRequest(BaseModel):
    """Request payload for evaluating an individual podcast episode and audio discoverability."""
    model_config = ConfigDict(extra="forbid")

    title: str = Field(..., min_length=2, max_length=300, description="Episode title")
    description: str = Field(..., min_length=10, max_length=6000, description="Episode show notes or summary")
    published_date: Optional[str] = Field(None, description="Publication timestamp (ISO 8601 or RFC 2822)")
    episode_number: Optional[int] = Field(None, ge=1, description="Sequential episode number")
    season_number: Optional[int] = Field(None, ge=1, description="Season number")
    episode_type: str = Field("full", description="Episode type: full, trailer, bonus")
    canonical_url: Optional[str] = Field(None, description="Episode web landing page URL")
    series: Optional[PodcastSeriesInput] = Field(None, description="Parent podcast show metadata")
    enclosure: Optional[PodcastEnclosureInput] = Field(None, description="Audio file enclosure")
    artwork_url: Optional[str] = Field(None, description="Episode-specific or series cover artwork URL")
    artwork_width: Optional[int] = Field(None, ge=1, description="Cover artwork width in pixels")
    artwork_height: Optional[int] = Field(None, ge=1, description="Cover artwork height in pixels")
    artwork_color_space: Optional[str] = Field(None, description="Cover artwork color space (e.g., sRGB, RGB, CMYK)")
    hosts: List[PodcastHostInput] = Field(default_factory=list, description="Episode hosts")
    guests: List[PodcastHostInput] = Field(default_factory=list, description="Episode guest speakers")
    transcript_text: Optional[str] = Field(None, description="Full raw text transcript")
    transcript_format: Optional[PodcastTranscriptFormat] = Field(None, description="Transcript format (vtt, srt, html, text)")
    transcript_segments: List[PodcastTranscriptSegmentInput] = Field(default_factory=list, description="Timestamped transcript cues")
    chapters: List[PodcastChapterInput] = Field(default_factory=list, description="Timestamped chapter navigation markers")
    clips: List[PodcastClipInput] = Field(default_factory=list, description="Key moments / clips")
    target_keywords: List[str] = Field(default_factory=list, description="Target search queries or topic entities")
    page_html: Optional[str] = Field(None, description="Optional episode webpage HTML to check RSS <link rel='alternate'> autodiscovery")


class PodcastEnclosureAuditResult(BaseModel):
    """Audit of the audio enclosure file and technical stream parameters."""
    model_config = ConfigDict(extra="forbid")

    score: float = Field(..., ge=0.0, le=100.0, description="Enclosure health score (0-100)")
    is_https: bool = Field(..., description="Whether enclosure uses secure HTTPS protocol")
    valid_mime: bool = Field(..., description="Whether enclosure uses standard podcast MIME type")
    estimated_bitrate_kbps: Optional[float] = Field(None, description="Estimated audio bitrate in kbps")
    duration_formatted: Optional[str] = Field(None, description="Formatted duration string (HH:MM:SS)")
    warnings: List[str] = Field(default_factory=list, description="Enclosure warnings")
    issues: List[str] = Field(default_factory=list, description="Severe enclosure compliance blockers")


class PodcastArtworkAuditResult(BaseModel):
    """Audit of podcast cover artwork against Apple, Spotify & Google requirements."""
    model_config = ConfigDict(extra="forbid")

    score: float = Field(..., ge=0.0, le=100.0, description="Artwork compliance score (0-100)")
    width: Optional[int] = Field(None, description="Artwork pixel width")
    height: Optional[int] = Field(None, description="Artwork pixel height")
    is_square: bool = Field(..., description="Whether artwork is exact 1:1 square aspect ratio")
    meets_minimum_resolution: bool = Field(..., description="Meets 1400x1400px minimum")
    meets_maximum_resolution: bool = Field(..., description="Within 3000x3000px maximum")
    color_space_compliant: Optional[bool] = Field(None, description="Whether color space is RGB/sRGB when specified")
    warnings: List[str] = Field(default_factory=list, description="Artwork warnings")
    issues: List[str] = Field(default_factory=list, description="Severe artwork blockers")


class PodcastTranscriptAuditResult(BaseModel):
    """Audit of spoken audio transcript depth and voice search indexability."""
    model_config = ConfigDict(extra="forbid")

    score: float = Field(..., ge=0.0, le=100.0, description="Transcript indexability score (0-100)")
    word_count: int = Field(..., ge=0, description="Total word count of transcript")
    detected_format: PodcastTranscriptFormat = Field(PodcastTranscriptFormat.UNKNOWN, description="Detected transcript format")
    has_timestamps: bool = Field(..., description="Whether transcript contains timestamp cues")
    has_speaker_labels: bool = Field(..., description="Whether speaker identification is present")
    detected_speakers: List[str] = Field(default_factory=list, description="Identified speakers")
    keyword_mentions: Dict[str, int] = Field(default_factory=dict, description="Occurrences of target keywords")
    keyword_density_pct: float = Field(0.0, ge=0.0, description="Aggregate target keyword density percentage")
    has_chapters: bool = Field(False, description="Whether timestamped chapter navigation is present")
    chapter_count: int = Field(0, ge=0, description="Number of detected or supplied timestamped chapters")
    segment_count: int = Field(..., ge=0, description="Total timestamped cue segments")
    filler_word_count: int = Field(..., ge=0, description="Identified conversational filler words")
    warnings: List[str] = Field(default_factory=list, description="Transcript recommendations")


class PodcastMetadataAuditResult(BaseModel):
    """Audit of episode title, description, show notes, and editorial clarity."""
    model_config = ConfigDict(extra="forbid")

    score: float = Field(..., ge=0.0, le=100.0, description="Metadata quality score (0-100)")
    title_char_count: int = Field(..., ge=0, description="Title character length")
    has_episode_number_in_title: bool = Field(..., description="True if episode # prefix clutters title")
    description_char_count: int = Field(..., ge=0, description="Description character length")
    has_show_notes_links: bool = Field(..., description="True if description contains resource links")
    optimized_title: Optional[str] = Field(None, description="Cleaned title suggestion without prefix clutter")
    warnings: List[str] = Field(default_factory=list, description="Metadata warnings")


class PodcastAudioSEOAuditResponse(BaseModel):
    """Complete multi-dimensional enterprise audit response for podcast & audio SEO."""
    model_config = ConfigDict(extra="forbid")

    composite_score: float = Field(..., ge=0.0, le=100.0, description="Composite audio SEO score (0-100)")
    readiness_tier: PodcastAudioReadinessTier = Field(..., description="Readiness tier classification")
    apple_podcasts_eligible: bool = Field(..., description="Meets Apple Podcasts delivery specs")
    spotify_eligible: bool = Field(..., description="Meets Spotify for Podcasters delivery specs")
    google_podcasts_eligible: bool = Field(..., description="Meets Google audio indexability standards")
    youtube_podcasts_eligible: bool = Field(False, description="Meets YouTube Podcasts RSS/artwork/audio specs")
    pocket_casts_eligible: bool = Field(False, description="Meets Pocket Casts RSS & enclosure specs")
    amazon_music_eligible: bool = Field(False, description="Meets Amazon Music / Audible podcast specs")
    rss_autodiscovery_valid: Optional[bool] = Field(None, description="True if HTML contains <link rel='alternate' type='application/rss+xml'>")
    distribution_checks: Dict[str, bool] = Field(default_factory=dict, description="Platform eligibility map")
    enclosure_audit: PodcastEnclosureAuditResult = Field(..., description="Audio file enclosure audit")
    artwork_audit: PodcastArtworkAuditResult = Field(..., description="Cover artwork audit")
    transcript_audit: PodcastTranscriptAuditResult = Field(..., description="Spoken transcript audit")
    metadata_audit: PodcastMetadataAuditResult = Field(..., description="Metadata & show notes audit")
    prioritized_recommendations: List[str] = Field(default_factory=list, description="Prioritized remediation items")


class PodcastSchemaGenerateRequest(BaseModel):
    """Request payload for generating Schema.org PodcastSeries & PodcastEpisode JSON-LD."""
    model_config = ConfigDict(extra="forbid")

    schema_type: str = Field("PodcastEpisode", description="Target Schema.org type: PodcastEpisode or PodcastSeries")
    episode_title: str = Field(..., min_length=2, max_length=300, description="Episode title")
    episode_description: str = Field(..., min_length=10, max_length=6000, description="Episode description")
    published_date: str = Field(..., description="ISO 8601 publication datetime")
    duration_seconds: Optional[int] = Field(None, ge=1, description="Audio duration in seconds")
    audio_url: str = Field(..., description="Direct audio enclosure URL")
    audio_mime_type: str = Field("audio/mpeg", description="Audio MIME type")
    canonical_url: str = Field(..., description="Canonical episode URL")
    series_title: Optional[str] = Field(None, description="Podcast series/show title")
    series_url: Optional[str] = Field(None, description="Podcast series canonical URL")
    series_description: Optional[str] = Field(None, description="Podcast series description")
    rss_feed_url: Optional[str] = Field(None, description="RSS feed URL for PodcastSeries webFeed")
    episode_number: Optional[int] = Field(None, ge=1, description="Episode number")
    season_number: Optional[int] = Field(None, ge=1, description="Season number")
    transcript_url: Optional[str] = Field(None, description="URL pointing to WebVTT or HTML transcript")
    transcript_text: Optional[str] = Field(None, description="Raw transcript text")
    artwork_url: Optional[str] = Field(None, description="Artwork cover image URL")
    hosts: List[str] = Field(default_factory=list, description="Host names")
    chapters: List[PodcastChapterInput] = Field(default_factory=list, description="Episode chapters mapped as Clip hasPart")
    include_script_tag: bool = Field(True, description="Wrap output in HTML script tags")


class PodcastSchemaGenerateResponse(BaseModel):
    """Generated Schema.org PodcastEpisode & PodcastSeries structured data."""
    model_config = ConfigDict(extra="forbid")

    schema_payload: Dict[str, Any] = Field(..., description="Raw Schema.org JSON-LD dict")
    series_schema_payload: Optional[Dict[str, Any]] = Field(None, description="Companion Schema.org PodcastSeries JSON-LD dict")
    formatted_snippet: str = Field(..., description="Pretty-printed JSON-LD with optional script tags")
    validation_warnings: List[str] = Field(default_factory=list, description="Non-fatal schema warnings")


class PodcastWebVTTGenerateRequest(BaseModel):
    """Request payload for synthesizing W3C WebVTT transcript file."""
    model_config = ConfigDict(extra="forbid")

    title: str = Field(..., min_length=1, description="Episode title for WebVTT header")
    segments: List[PodcastTranscriptSegmentInput] = Field(..., min_length=1, description="Transcript cue segments")


class PodcastWebVTTGenerateResponse(BaseModel):
    """Synthesized W3C WebVTT transcript response."""
    model_config = ConfigDict(extra="forbid")

    webvtt_content: str = Field(..., description="Formatted W3C WebVTT text file content")
    segment_count: int = Field(..., ge=0, description="Total number of cues generated")
    duration_seconds: float = Field(..., ge=0.0, description="Duration covered by cues in seconds")


class PodcastRSSCheckRequest(BaseModel):
    """Request payload for auditing a Podcast RSS 2.0 + iTunes + Podcast Index XML feed."""
    model_config = ConfigDict(extra="forbid")

    rss_xml: str = Field(..., min_length=10, description="Raw RSS 2.0 XML feed document")
    artwork_width: Optional[int] = Field(None, ge=1, description="Measured artwork pixel width")
    artwork_height: Optional[int] = Field(None, ge=1, description="Measured artwork pixel height")
    artwork_color_space: Optional[str] = Field(None, description="Artwork color space (e.g., sRGB, RGB, CMYK)")
    page_html: Optional[str] = Field(None, description="Optional webpage HTML to verify <link rel='alternate' type='application/rss+xml'>")


class PodcastRSSEpisodeSummary(BaseModel):
    """Per-item audit summary extracted from a Podcast RSS feed."""
    model_config = ConfigDict(extra="forbid")

    title: str = Field(..., description="Episode title")
    guid: Optional[str] = Field(None, description="Episode GUID")
    guid_unique: bool = Field(..., description="Whether GUID is present and unique across the feed")
    enclosure_url: Optional[str] = Field(None, description="Audio enclosure URL")
    enclosure_type: Optional[str] = Field(None, description="Audio enclosure MIME type")
    enclosure_length_bytes: Optional[int] = Field(None, description="Audio enclosure byte length")
    duration_raw: Optional[str] = Field(None, description="Raw itunes:duration text")
    duration_seconds: Optional[int] = Field(None, description="Parsed duration in seconds")
    has_podcast_transcript: bool = Field(False, description="Whether <podcast:transcript> tag is present")
    has_podcast_chapters: bool = Field(False, description="Whether <podcast:chapters> tag is present")
    issues: List[str] = Field(default_factory=list, description="Item-level compliance blockers")
    warnings: List[str] = Field(default_factory=list, description="Item-level warnings")


class PodcastRSSCheckResponse(BaseModel):
    """Audit response for Podcast RSS 2.0 + Apple Podcasts (itunes:*) + Podcast Index (podcast:*) feeds."""
    model_config = ConfigDict(extra="forbid")

    score: float = Field(..., ge=0.0, le=100.0, description="Composite RSS feed compliance score (0-100)")
    readiness_tier: PodcastAudioReadinessTier = Field(..., description="Feed readiness tier")
    is_valid_xml: bool = Field(..., description="Whether RSS XML parsed cleanly")
    has_itunes_namespace: bool = Field(..., description="Whether Apple iTunes namespace is declared or used")
    has_podcast_index_namespace: bool = Field(..., description="Whether Podcast Index (podcast:*) namespace is declared or used")
    channel_title: Optional[str] = Field(None, description="RSS channel title")
    has_explicit_tag: bool = Field(..., description="Whether itunes:explicit is present")
    explicit_valid: bool = Field(..., description="Whether itunes:explicit has a valid boolean/clean value")
    categories: List[str] = Field(default_factory=list, description="Detected itunes:category values")
    owner_email: Optional[str] = Field(None, description="Detected itunes:owner/itunes:email")
    owner_email_valid: bool = Field(..., description="Whether owner email is valid")
    artwork_audit: Optional[PodcastArtworkAuditResult] = Field(None, description="Channel artwork audit")
    has_rss_autodiscovery_link: Optional[bool] = Field(None, description="Whether page HTML exposes RSS <link rel='alternate'>")
    guid_all_unique: bool = Field(..., description="Whether all episode GUIDs are present and unique")
    episode_count: int = Field(..., ge=0, description="Total <item> episodes in feed")
    episodes: List[PodcastRSSEpisodeSummary] = Field(default_factory=list, description="Per-episode RSS audit breakdown")
    podcast_index_tags_detected: List[str] = Field(default_factory=list, description="Detected podcast:* tags")
    distribution_eligibility: Dict[str, bool] = Field(default_factory=dict, description="Platform distribution eligibility flags")
    issues: List[str] = Field(default_factory=list, description="Channel-level compliance blockers")
    warnings: List[str] = Field(default_factory=list, description="Channel-level warnings")
    recommendations: List[str] = Field(default_factory=list, description="Prioritized RSS remediation actions")


class PodcastStandardsResponse(BaseModel):
    """Authoritative standards catalog for Podcast RSS, Apple, Spotify & Google indexing."""
    model_config = ConfigDict(extra="forbid")

    apple_podcasts_spec: Dict[str, Any] = Field(..., description="Apple Podcasts RSS & artwork requirements")
    spotify_spec: Dict[str, Any] = Field(..., description="Spotify delivery & audio encoding standards")
    google_audio_spec: Dict[str, Any] = Field(..., description="Google Search audio indexability rules")
    schema_org_podcast_spec: Dict[str, Any] = Field(..., description="Schema.org PodcastEpisode & PodcastSeries rules")
    podcast_index_spec: Dict[str, Any] = Field(default_factory=dict, description="Podcast Index (podcast:*) namespace standards")
    distribution_platforms_spec: Dict[str, Any] = Field(default_factory=dict, description="YouTube Podcasts, Pocket Casts & Amazon Music requirements")

