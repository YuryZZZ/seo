"""FastAPI route module exposing Enterprise 10-Phase End-to-End Orchestration Engine."""

import time
import logging
import math
from typing import Dict, List, Any, Optional
from fastapi import APIRouter, HTTPException, Path, status

from src.api.schemas import (
    OrchestrationPhaseInfo,
    OrchestrationCatalogResponse,
    AgentStatusInfo,
    OrchestratorAgentsResponse,
    PipelineRunRequest,
    PhaseRunRequest,
    PhaseRunResponse,
    PipelineRunResponse,
)

logger = logging.getLogger("seo_api.orchestration")

router = APIRouter(prefix="/api/v1/orchestration", tags=["orchestration"])

_orchestrator: Optional[Any] = None


def _get_orchestrator() -> Any:
    """Retrieve or lazily initialize the shared orchestrator instance."""
    global _orchestrator
    if _orchestrator is None:
        try:
            from src.orchestrator import SEOGEOOrchestrator
            _orchestrator = SEOGEOOrchestrator()
        except Exception as e:
            logger.error("Failed to initialize SEOGEOOrchestrator: %s", e, exc_info=True)
            raise HTTPException(status_code=503, detail="Orchestrator unavailable.")
    return _orchestrator


PHASE_METADATA: List[Dict[str, Any]] = [
    {
        "phase_id": 0,
        "name": "Project Initialization & Setup",
        "description": "Initializes workspace, binds target URLs, sets baseline metrics and industry parameters",
        "assigned_agents": ["orchestrator"],
        "typical_inputs": ["target_url", "target_keywords", "geo_locations"],
        "key_outputs": ["industry_leading_config", "target_keywords", "geo_locations"],
    },
    {
        "phase_id": 1,
        "name": "Keyword Research & Semantic Search",
        "description": "Explores keyword search intent, clustering, volume metrics, and long-tail variants",
        "assigned_agents": ["keyword_researcher"],
        "typical_inputs": ["target_url", "focus_keyword", "target_keywords"],
        "key_outputs": ["keyword_clusters", "search_intent", "cost_contract_framework"],
    },
    {
        "phase_id": 2,
        "name": "SERP Analysis & Competitive Intelligence",
        "description": "Extracts top-ranking organic URLs, PAA question graph, and SERP feature landscape",
        "assigned_agents": ["serp_analyzer"],
        "typical_inputs": ["focus_keyword", "num_results"],
        "key_outputs": ["organic_results", "serp_features", "content_gaps"],
    },
    {
        "phase_id": 3,
        "name": "Information Architecture & Outline Design",
        "description": "Designs hierarchical document outlines, optimal H2/H3 headings, and BLUF blocks",
        "assigned_agents": ["ia_architect"],
        "typical_inputs": ["topic", "target_keywords", "focus_keyword"],
        "key_outputs": ["outline", "citable_blocks", "table_of_contents"],
    },
    {
        "phase_id": 4,
        "name": "Content Optimization & Creation",
        "description": "Drafts comprehensive copy, calculates Information Gain, analyzes multimedia, and extracts entities",
        "assigned_agents": ["content_optimizer", "ai_overview_optimizer", "entity_extractor"],
        "typical_inputs": ["sample_content", "focus_keyword", "images", "videos"],
        "key_outputs": ["draft_content", "bluf", "information_gain_score", "sge_summary", "multimedia_seo"],
    },
    {
        "phase_id": 5,
        "name": "Geographic Targeting & Local Optimization",
        "description": "Optimizes for geo-targeted markets, NAP consistency, local schema, and entity MIDs",
        "assigned_agents": ["geo_targeter"],
        "typical_inputs": ["focus_keyword", "geo_locations", "business_name"],
        "key_outputs": ["local_business_schema", "geo_modified_keywords", "entity_mids", "paa_questions"],
    },
    {
        "phase_id": 6,
        "name": "Schema Generation & Structured Data",
        "description": "Synthesizes multi-type JSON-LD Schema.org markup (Article, FAQ, BreadcrumbList, LocalBusiness)",
        "assigned_agents": ["schema_generator"],
        "typical_inputs": ["target_url", "focus_keyword", "schemas_to_generate"],
        "key_outputs": ["schemas", "primary_schema", "json_ld_bundle"],
    },
    {
        "phase_id": 7,
        "name": "Backlink Analysis & Authority Profiling",
        "description": "Audits link profile, domain trust flow, toxic link detection, and outreach targets",
        "assigned_agents": ["backlink_analyzer"],
        "typical_inputs": ["target_url", "competitor_urls"],
        "key_outputs": ["domain_authority", "referring_domains", "outreach_opportunities"],
    },
    {
        "phase_id": 8,
        "name": "Competitive Gap Analysis & Benchmarking",
        "description": "Benchmarks competitor content length, heading depth, semantic gaps, and topic deficits",
        "assigned_agents": ["competitive_analyzer"],
        "typical_inputs": ["competitor_urls", "focus_keyword"],
        "key_outputs": ["competitors_benchmarked", "content_gaps", "keyword_gaps", "opportunities_identified"],
    },
    {
        "phase_id": 9,
        "name": "Performance Tracking & Validation Gates",
        "description": "Runs 12 enterprise validation gates, evaluates KPI benchmarks, and generates remediation plan",
        "assigned_agents": ["performance_tracker", "gate_registry"],
        "typical_inputs": ["pipeline_data", "validation_rules"],
        "key_outputs": ["kpis_established", "validation_gates_run", "validation_gates_passed", "validation_gates_failed"],
    },
]

AGENT_ROLE_MAP: Dict[str, str] = {
    "keyword_researcher": "Keyword Research & Long-Tail Variant Discovery",
    "serp_analyzer": "SERP Feature Analysis & Top-Ranked Page Scraping",
    "entity_extractor": "Knowledge Graph & Wikidata Entity Mapping",
    "ia_architect": "Information Architecture & Outline Structuring",
    "content_optimizer": "Master Copywriting & Readability Optimization",
    "geo_targeter": "Generative Engine Optimization & Local Entity Targeting",
    "schema_generator": "Schema.org JSON-LD Structured Data Engineering",
    "backlink_analyzer": "Backlink Profiling & Link Velocity Tracking",
    "competitive_analyzer": "Competitor Benchmarking & Semantic Gap Identification",
    "performance_tracker": "KPI Monitoring, Search Console Tracking & Iteration",
    "gate_registry": "12-Gate Quality & Production Publishing Validation",
    "ai_overview_optimizer": "AI Overview & SGE Direct Answer Scaffolding",
}


@router.get("/phases", response_model=OrchestrationCatalogResponse)
async def get_orchestration_phases() -> OrchestrationCatalogResponse:
    """Retrieve the authoritative catalog of all 10 orchestration phases and mapped automators."""
    orch = _get_orchestrator()
    phase_field_map = getattr(orch, "PHASE_FIELD_MAP", {})

    phases_info = []
    total_fields = 0
    for meta in PHASE_METADATA:
        pid = meta["phase_id"]
        field_codes = phase_field_map.get(pid, [])
        total_fields += len(field_codes)
        phases_info.append(
            OrchestrationPhaseInfo(
                phase_id=pid,
                name=meta["name"],
                description=meta["description"],
                assigned_agents=meta["assigned_agents"],
                mapped_field_codes=field_codes,
                typical_inputs=meta["typical_inputs"],
                key_outputs=meta["key_outputs"],
            )
        )

    return OrchestrationCatalogResponse(
        framework_version="2.0.0",
        total_phases=len(phases_info),
        phases=phases_info,
        total_field_automators=total_fields,
    )


@router.get("/agents", response_model=OrchestratorAgentsResponse)
async def get_orchestrator_agents() -> OrchestratorAgentsResponse:
    """Inspect all 12 orchestrator agents and verify their wiring state."""
    orch = _get_orchestrator()
    agents_dict = getattr(orch, "agents", {})

    agent_status_list = []
    wired_count = 0
    for agent_id, role in AGENT_ROLE_MAP.items():
        agent_obj = agents_dict.get(agent_id)
        is_wired = agent_obj is not None
        class_name = agent_obj.__class__.__name__ if is_wired else None
        if is_wired:
            wired_count += 1
        agent_status_list.append(
            AgentStatusInfo(
                agent_id=agent_id,
                wired=is_wired,
                class_name=class_name,
                role=role,
            )
        )

    total_agents = len(AGENT_ROLE_MAP)
    return OrchestratorAgentsResponse(
        total_agents=total_agents,
        wired_agents_count=wired_count,
        all_wired=(wired_count == total_agents),
        agents=agent_status_list,
    )


def _ensure_finite_payload(value: Any, field_name: str) -> None:
    """Reject non-finite float values (NaN/Infinity) anywhere in arbitrary JSON payloads."""
    if isinstance(value, float) and not math.isfinite(value):
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=f"{field_name} must contain only finite numeric values.",
        )
    if isinstance(value, dict):
        for item in value.values():
            _ensure_finite_payload(item, field_name)
    elif isinstance(value, (list, tuple)):
        for item in value:
            _ensure_finite_payload(item, field_name)


@router.post("/phase/{phase_id}", response_model=PhaseRunResponse)
async def execute_orchestration_phase(
    phase_id: int = Path(..., description="Target phase ID (0-9)"),
    request: Optional[PhaseRunRequest] = None,
) -> PhaseRunResponse:
    """Execute a single phase of the SEO/GEO pipeline on-demand."""
    if phase_id < 0 or phase_id > 9:
        raise HTTPException(status_code=400, detail=f"Invalid phase_id: {phase_id}. Must be between 0 and 9.")

    task_data = request.task_data if request else {}
    _ensure_finite_payload(task_data, "task_data")
    orch = _get_orchestrator()
    run_fields = request.run_field_automations if request else True

    phase_meta = next((m for m in PHASE_METADATA if m["phase_id"] == phase_id), None)
    phase_name = phase_meta["name"] if phase_meta else f"Phase {phase_id}"

    start_time = time.time()
    try:
        result = await orch.execute_phase(phase_id, task_data)
        duration_ms = round((time.time() - start_time) * 1000, 2)
        field_automations = result.get("field_automations") if run_fields else None
        return PhaseRunResponse(
            phase_id=phase_id,
            phase_name=phase_name,
            status="completed",
            duration_ms=duration_ms,
            result=result,
            field_automations=field_automations,
        )
    except HTTPException:
        raise
    except Exception as e:
        duration_ms = round((time.time() - start_time) * 1000, 2)
        logger.error("Error executing phase %s: %s", phase_id, e, exc_info=True)
        raise HTTPException(status_code=500, detail=f"Phase {phase_id} execution failed.")


@router.post("/pipeline", response_model=PipelineRunResponse)
async def execute_pipeline(request: PipelineRunRequest) -> PipelineRunResponse:
    """Execute the complete 10-phase pipeline or a targeted subset of phases."""
    _ensure_finite_payload(request.images, "images")
    _ensure_finite_payload(request.videos, "videos")
    orch = _get_orchestrator()

    # Determine phases to execute
    target_phases = request.phases
    if target_phases is None:
        phases_to_run = list(range(10))
    else:
        for p in target_phases:
            if p < 0 or p > 9:
                raise HTTPException(status_code=400, detail=f"Invalid phase ID {p}. Must be 0-9.")
        phases_to_run = sorted(list(set(target_phases)))

    initial_data: Dict[str, Any] = {
        "target_url": request.target_url,
        "focus_keyword": request.focus_keyword,
        "target_keywords": request.target_keywords or [],
        "geo_locations": request.geo_locations or [],
        "topic": request.topic or request.focus_keyword,
        "competitor_urls": request.competitor_urls or [],
        "images": request.images or [],
        "videos": request.videos or [],
    }

    start_time = time.time()

    # Dry-run execution
    if request.dry_run:
        simulated_results = {}
        for p in phases_to_run:
            meta = next((m for m in PHASE_METADATA if m["phase_id"] == p), {})
            simulated_results[f"phase_{p}"] = {
                "status": "dry_run",
                "phase": p,
                "name": meta.get("name", f"Phase {p}"),
                "description": meta.get("description", ""),
                "simulated_inputs": [k for k in meta.get("typical_inputs", []) if k in initial_data],
            }
        duration_ms = round((time.time() - start_time) * 1000, 2)
        return PipelineRunResponse(
            overall_status="completed",
            duration_ms=duration_ms,
            phases_executed=len(phases_to_run),
            failed_phases=[],
            results=simulated_results,
            automation_summary={"status": "dry_run", "message": "Simulation mode active"},
            validation_quality_score=95.0 if 9 in phases_to_run else None,
        )

    # If running all 10 phases and run_field_automations is standard
    if target_phases is None and request.run_field_automations:
        try:
            full_summary = await orch.execute_full_pipeline(initial_data)
            duration_ms = round((time.time() - start_time) * 1000, 2)

            # Compute quality score if phase 9 was run
            quality_score = None
            phase_9_res = full_summary.get("results", {}).get("phase_9", {})
            gates_run = phase_9_res.get("validation_gates_run", 0)
            gates_passed = phase_9_res.get("validation_gates_passed", 0)
            if gates_run > 0:
                quality_score = round((gates_passed / gates_run) * 100.0, 1)

            return PipelineRunResponse(
                overall_status=full_summary.get("overall_status", "completed"),
                duration_ms=duration_ms,
                phases_executed=full_summary.get("phases_executed", 10),
                failed_phases=full_summary.get("failed_phases", []),
                results=full_summary.get("results", {}),
                automation_summary=full_summary.get("automation_summary"),
                validation_quality_score=quality_score,
            )
        except HTTPException:
            raise
        except Exception as e:
            logger.error("Full pipeline execution failed: %s", e, exc_info=True)
            raise HTTPException(status_code=500, detail="Full pipeline execution failed.")

    # Executing specific subset of phases
    results = {}
    failed_phases = []

    for p in phases_to_run:
        try:
            p_res = await orch.execute_phase(p, initial_data)
            results[f"phase_{p}"] = p_res
        except Exception as e:
            logger.error(f"Error executing phase {p} in subset: {e}")
            failed_phases.append(p)
            results[f"phase_{p}"] = {"status": "failed", "phase": p, "error": str(e)}

    duration_ms = round((time.time() - start_time) * 1000, 2)
    overall_status = "completed" if not failed_phases else ("failed" if len(failed_phases) == len(phases_to_run) else "partial_failure")

    automation_summary = None
    if request.run_field_automations and orch.automation_registry:
        try:
            automation_summary = orch.automate_all_fields()
        except Exception as e:
            logger.warning(f"Automation summary error: {e}")
            automation_summary = {"status": "error", "error": str(e)}

    quality_score = None
    if "phase_9" in results and results["phase_9"].get("status") == "completed":
        gates_run = results["phase_9"].get("validation_gates_run", 0)
        gates_passed = results["phase_9"].get("validation_gates_passed", 0)
        if gates_run > 0:
            quality_score = round((gates_passed / gates_run) * 100.0, 1)

    return PipelineRunResponse(
        overall_status=overall_status,
        duration_ms=duration_ms,
        phases_executed=len(phases_to_run),
        failed_phases=failed_phases,
        results=results,
        automation_summary=automation_summary,
        validation_quality_score=quality_score,
    )
