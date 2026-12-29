"""FastAPI route module exposing SEO/GEO Master Automation Registry and Field Automators."""

import logging
from typing import Dict, List, Any, Optional
from fastapi import APIRouter, HTTPException, Query

from src.automation.master_registry import get_master_registry, MasterAutomationRegistry
from src.api.schemas import (
    AutomationStatsResponse,
    AutomationFieldsListResponse,
    FieldAutomatorInfo,
    AutomationFieldExecuteRequest,
    AutomationFieldExecuteResponse,
    AutomationPhaseExecuteRequest,
    AutomationAllExecuteRequest,
    AutomationBatchExecutionResponse,
)

logger = logging.getLogger("seo_api.automation")

router = APIRouter(prefix="/api/v1/automation", tags=["automation"])

_orchestrator: Optional[Any] = None


def _get_registry() -> MasterAutomationRegistry:
    """Retrieve the global master automation registry instance."""
    registry = get_master_registry()
    if registry is None:
        raise HTTPException(status_code=503, detail="Automation registry unavailable")
    return registry


def _get_orchestrator() -> Any:
    """Retrieve or lazily initialize the shared orchestrator instance."""
    global _orchestrator
    if _orchestrator is None:
        from src.orchestrator import SEOGEOOrchestrator
        _orchestrator = SEOGEOOrchestrator()
    return _orchestrator


def _resolve_field_id(registry: MasterAutomationRegistry, raw_id: str) -> Optional[str]:
    """Resolve an incoming field identifier against registered keys."""
    raw = raw_id.strip()
    registered = registry.get_registered_fields()
    reg_lookup = {k.lower(): k for k in registered}

    # Direct match
    if raw.lower() in reg_lookup:
        return reg_lookup[raw.lower()]

    # Numeric padding: e.g. "1" -> "001"
    if raw.isdigit():
        padded = f"{int(raw):03d}"
        if padded.lower() in reg_lookup:
            return reg_lookup[padded.lower()]

    # Prefix stripping: e.g. "FIELD_001" -> "001"
    if raw.lower().startswith("field_") or raw.lower().startswith("field"):
        num_part = raw.lower().replace("field_", "").replace("field", "")
        if num_part.isdigit():
            padded = f"{int(num_part):03d}"
            if padded.lower() in reg_lookup:
                return reg_lookup[padded.lower()]

    return None


@router.get("/stats", response_model=AutomationStatsResponse)
async def get_automation_stats() -> AutomationStatsResponse:
    """Retrieve aggregate statistics for registered field and section automators."""
    registry = _get_registry()
    stats = registry.get_automation_stats()
    all_fields = registry.get_registered_fields()
    numbered = sum(1 for f in all_fields if f.isdigit() or f.lower().startswith("field"))
    sections = len(all_fields) - numbered

    orch = _get_orchestrator()
    phases_count = len(getattr(orch, "PHASE_FIELD_MAP", {}))
    return AutomationStatsResponse(
        status="success",
        registered_automators=stats.get("registered_automators", len(all_fields)),
        numbered_fields=numbered,
        section_automators=sections,
        framework_coverage_pct=float(stats.get("coverage_percentage", 100.0)),
        phases_mapped=phases_count,
        cache_stats=stats.get("cache_stats"),
    )


@router.get("/fields", response_model=AutomationFieldsListResponse)
async def list_automation_fields() -> AutomationFieldsListResponse:
    """List all registered automators with phase mappings and categories."""
    registry = _get_registry()
    registered_ids = registry.get_registered_fields()

    # Reverse lookup for phase mapping
    field_to_phase: Dict[str, int] = {}
    orch = _get_orchestrator()
    phase_field_map = getattr(orch, "PHASE_FIELD_MAP", {})
    for phase, field_codes in phase_field_map.items():
        for code in field_codes:
            field_to_phase[code.lower()] = phase

    field_infos: List[FieldAutomatorInfo] = []
    for fid in registered_ids:
        normalized = fid.lower()
        phase = field_to_phase.get(normalized)
        if fid.isdigit() or normalized.startswith("field"):
            category = "numbered_field"
        elif normalized.startswith("section_") or any(fid.startswith(p) for p in ("A", "B", "C", "D", "E", "F", "G", "H", "I", "J", "K", "L", "M", "N", "O", "P", "Q", "R", "S", "T", "U", "V")):
            category = "section_automator"
        else:
            category = "specialized_automator"

        field_infos.append(FieldAutomatorInfo(
            field_id=fid,
            phase=phase,
            category=category,
        ))

    return AutomationFieldsListResponse(
        status="success",
        total_count=len(field_infos),
        fields=field_infos,
    )


@router.post("/execute/field", response_model=AutomationFieldExecuteResponse)
async def execute_field_automation(request: AutomationFieldExecuteRequest) -> AutomationFieldExecuteResponse:
    """Execute an individual field automator with provided input context."""
    registry = _get_registry()
    field_id = _resolve_field_id(registry, request.field_id)

    if not field_id:
        raise HTTPException(
            status_code=404,
            detail=f"Field automator '{request.field_id}' not found in registry"
        )

    try:
        res = registry.automate_field(field_id, input_data=request.context, context=request.context)
        is_valid = getattr(res, "is_valid", False)
        score = getattr(res, "score", 1.0 if is_valid else 0.0)
        if score is None:
            score = 1.0 if is_valid else 0.0

        output = getattr(res, "value", None)
        warnings = getattr(res, "warnings", []) or []
        err = getattr(res, "error_message", None)

        return AutomationFieldExecuteResponse(
            status="success" if is_valid else "warning",
            field_id=field_id,
            success=is_valid,
            score=round(float(score), 3),
            output=output,
            warnings=warnings,
            error=err,
        )
    except Exception as exc:
        logger.error(f"Error executing field automator '{field_id}': {exc}", exc_info=True)
        return AutomationFieldExecuteResponse(
            status="error",
            field_id=field_id,
            success=False,
            score=0.0,
            output=None,
            warnings=[],
            error=str(exc),
        )


@router.post("/execute/phase", response_model=AutomationBatchExecutionResponse)
async def execute_phase_automation(request: AutomationPhaseExecuteRequest) -> AutomationBatchExecutionResponse:
    """Execute all field automators associated with a specific framework pipeline phase (0-9)."""
    orchestrator = _get_orchestrator()
    norm_context = orchestrator.build_automation_context(request.context)
    batch_res = orchestrator.automate_phase_fields(request.phase, norm_context)

    status = batch_res.get("status", "completed")
    fields_dict = batch_res.get("fields", {})
    executed = batch_res.get("executed_count", len(fields_dict))
    successful = batch_res.get("valid_count", sum(1 for f in fields_dict.values() if isinstance(f, dict) and f.get("is_valid", False)))
    failed = executed - successful
    pass_rate_dec = batch_res.get("pass_rate", 1.0)
    # pass_rate in orchestrator is decimal (e.g. 1.0), convert to percentage
    pass_rate = round(float(pass_rate_dec) * 100.0, 2) if pass_rate_dec <= 1.0 else round(float(pass_rate_dec), 2)

    return AutomationBatchExecutionResponse(
        status=status,
        phase=request.phase,
        executed_count=executed,
        successful_count=successful,
        failed_count=failed,
        pass_rate=pass_rate,
        average_score=float(batch_res.get("average_score", 1.0)),
        results=fields_dict,
        warnings=batch_res.get("warnings", []),
    )


@router.post("/execute/all", response_model=AutomationBatchExecutionResponse)
async def execute_all_automation(request: AutomationAllExecuteRequest) -> AutomationBatchExecutionResponse:
    """Execute all registered field automators across the entire framework with optional ID filtering."""
    orchestrator = _get_orchestrator()
    norm_context = orchestrator.build_automation_context(request.context)

    if request.field_ids:
        registry = _get_registry()
        raw_res = registry.automate_all(
            input_data=norm_context,
            context=norm_context,
            field_ids=request.field_ids
        )
        fields_summary = {}
        successful = 0
        total_score = 0.0

        for fid, res in raw_res.items():
            is_valid = getattr(res, "is_valid", False)
            if is_valid:
                successful += 1
            score = getattr(res, "score", 1.0 if is_valid else 0.0)
            if score is None:
                score = 1.0 if is_valid else 0.0
            total_score += float(score)

            fields_summary[fid] = {
                "is_valid": is_valid,
                "value": getattr(res, "value", None),
                "score": round(float(score), 3),
                "errors": getattr(res, "error_message", None),
                "warnings": getattr(res, "warnings", []) or [],
            }

        executed = len(request.field_ids)
        avg_score = round(total_score / max(1, executed), 3) if executed > 0 else 0.0
        pass_rate = round((successful / max(1, executed)) * 100.0, 2) if executed > 0 else 0.0

        return AutomationBatchExecutionResponse(
            status="completed",
            phase=None,
            executed_count=executed,
            successful_count=successful,
            failed_count=executed - successful,
            pass_rate=pass_rate,
            average_score=avg_score,
            results=fields_summary,
            warnings=[],
        )

    # Full framework execution via orchestrator
    full_res = orchestrator.automate_all_fields(norm_context)
    fields_dict = full_res.get("fields", {})
    executed = full_res.get("executed_count", len(fields_dict))
    successful = full_res.get("valid_count", sum(1 for f in fields_dict.values() if isinstance(f, dict) and f.get("is_valid", False)))
    pass_rate_dec = full_res.get("pass_rate", 1.0)
    pass_rate = round(float(pass_rate_dec) * 100.0, 2) if pass_rate_dec <= 1.0 else round(float(pass_rate_dec), 2)

    return AutomationBatchExecutionResponse(
        status=full_res.get("status", "completed"),
        phase=None,
        executed_count=executed,
        successful_count=successful,
        failed_count=executed - successful,
        pass_rate=pass_rate,
        average_score=float(full_res.get("average_score", 1.0)),
        results=fields_dict,
        warnings=full_res.get("warnings", []),
    )


@router.post("/cache/clear")
async def clear_automation_cache() -> Dict[str, Any]:
    """Clear all cached automation execution entries."""
    registry = _get_registry()
    cleared = registry.clear_cache()
    return {
        "status": "success",
        "cleared_entries": cleared,
        "cache_stats": registry.get_cache_stats(),
    }
