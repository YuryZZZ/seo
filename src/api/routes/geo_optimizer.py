"""FastAPI Router for Generative Engine Optimization (GEO) & LLM Perplexity Citation Optimizer (TASK-102).

Exposes endpoints for auditing content citation propensity, evaluating BLUF direct-answer clarity,
synthesizing high-density BLUF answer blocks, performing RAG semantic chunk diagnostics,
and retrieving the authoritative GEO criteria catalog.
"""

from __future__ import annotations

import logging
from fastapi import APIRouter, HTTPException, status

from src.api.geo_optimizer_engine import GeoOptimizerEngine
from src.api.schemas import (
    BlufSynthesisRequest,
    BlufSynthesisResponse,
    GeoAuditRequest,
    GeoAuditResponse,
    GeoStandardsCatalogResponse,
    RagChunkAuditRequest,
    RagChunkAuditResponse,
)

logger = logging.getLogger("SEO_GEO_Framework.Routes.GeoOptimizer")

router = APIRouter(
    prefix="/api/v1/geo-optimizer",
    tags=["GEO & LLM Citation Optimizer"],
)


@router.post(
    "/audit",
    response_model=GeoAuditResponse,
    status_code=status.HTTP_200_OK,
    summary="Audit Content for GEO & LLM Citation Propensity",
    description=(
        "Evaluates content for Bottom Line Up Front (BLUF) direct answer clarity, empirical data point density, "
        "structural extractability, preamble conversational filler clichés, and generates platform-specific "
        "citation propensity scores across Google AI Overviews, Perplexity Pro, and OpenAI SearchGPT."
    ),
)
async def audit_geo_content_endpoint(
    request: GeoAuditRequest,
) -> GeoAuditResponse:
    """Run full GEO content and LLM citation propensity audit."""
    try:
        if not request.content or not request.content.strip():
            raise ValueError("Audited content cannot be empty.")

        return GeoOptimizerEngine.audit_content(request)
    except ValueError as e:
        logger.warning(f"Validation error in GEO audit: {e}")
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(e),
        )
    except Exception as e:
        logger.error(f"Error executing GEO audit: {e}", exc_info=True)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Failed to execute GEO audit: {str(e)}",
        )


@router.post(
    "/synthesize-bluf",
    response_model=BlufSynthesisResponse,
    status_code=status.HTTP_200_OK,
    summary="Synthesize High-Density BLUF Direct-Answer Block",
    description=(
        "Generates an optimized Bottom Line Up Front direct factual answer block tailored for target user queries "
        "and key factual points, optimized for Google AI Overviews and Perplexity extraction."
    ),
)
async def synthesize_bluf_endpoint(
    request: BlufSynthesisRequest,
) -> BlufSynthesisResponse:
    """Synthesize concise direct-answer BLUF block."""
    try:
        if not request.query or not request.query.strip():
            raise ValueError("Target query cannot be empty.")
        if not request.key_facts:
            raise ValueError("At least one key factual point must be provided.")

        return GeoOptimizerEngine.synthesize_bluf(request)
    except ValueError as e:
        logger.warning(f"Validation error in BLUF synthesis: {e}")
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(e),
        )
    except Exception as e:
        logger.error(f"Error synthesizing BLUF block: {e}", exc_info=True)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Failed to synthesize BLUF block: {str(e)}",
        )


@router.post(
    "/chunk-audit",
    response_model=RagChunkAuditResponse,
    status_code=status.HTTP_200_OK,
    summary="Audit RAG Semantic Chunk Boundaries & Context Drift",
    description=(
        "Evaluates document chunk segmentation for vector retrieval databases, detecting unanchored ambiguous "
        "pronouns at chunk boundaries, token length anomalies, and contextual drift."
    ),
)
async def audit_rag_chunks_endpoint(
    request: RagChunkAuditRequest,
) -> RagChunkAuditResponse:
    """Audit semantic chunk boundaries for vector retrieval integrity."""
    try:
        if not request.content or not request.content.strip():
            raise ValueError("Content for RAG chunk audit cannot be empty.")

        return GeoOptimizerEngine.audit_rag_chunks(request)
    except ValueError as e:
        logger.warning(f"Validation error in RAG chunk audit: {e}")
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(e),
        )
    except Exception as e:
        logger.error(f"Error auditing RAG chunk boundaries: {e}", exc_info=True)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Failed to audit RAG chunk boundaries: {str(e)}",
        )


@router.get(
    "/benchmarks",
    response_model=GeoStandardsCatalogResponse,
    status_code=status.HTTP_200_OK,
    summary="Get Authoritative GEO Benchmarks & Retrieval Catalog",
    description=(
        "Retrieves the comprehensive standards catalog for Generative Engine Optimization, including frontier LLM "
        "retrieval weights, preamble filler directories, and empirical citation ranking dimensions."
    ),
)
async def get_geo_benchmarks_endpoint() -> GeoStandardsCatalogResponse:
    """Retrieve GEO criteria, platform weights, and standards catalog."""
    try:
        return GeoOptimizerEngine.get_benchmarks()
    except Exception as e:
        logger.error(f"Error retrieving GEO benchmarks: {e}", exc_info=True)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Failed to retrieve GEO benchmarks catalog: {str(e)}",
        )
