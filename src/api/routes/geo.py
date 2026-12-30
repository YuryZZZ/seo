"""
FastAPI Router for Generative Engine Optimization (GEO) & AI Search Citation Simulation.
"""

import logging
from fastapi import APIRouter, HTTPException, status

from src.api.geo_simulator_engine import GeoSimulatorEngine
from src.api.schemas import (
    GeoGuidelineResponse,
    GeoSimulationRequest,
    GeoSimulationResponse,
)

logger = logging.getLogger("SEO_GEO_Framework.Routes.GEO")

geo_router = APIRouter(tags=["Generative Engine Optimization (GEO)"])


@geo_router.post(
    "/api/v1/geo/simulate",
    response_model=GeoSimulationResponse,
    status_code=status.HTTP_200_OK,
    summary="Simulate AI Search Citation & Inclusion Propensity",
    description=(
        "Simulates how Generative AI search engines (Google AI Overviews, Perplexity, "
        "SearchGPT, Claude) evaluate, synthesize, and cite page content. Analyzes direct "
        "answer readiness, empirical data density, structural extractability, and information gain."
    ),
)
def simulate_geo_citation(request: GeoSimulationRequest) -> GeoSimulationResponse:
    try:
        return GeoSimulatorEngine.simulate_citation(request)
    except HTTPException:
        raise
    except Exception as exc:
        logger.error("Failed to simulate GEO citation: %s", exc, exc_info=True)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to simulate GEO citation.",
        )


@geo_router.get(
    "/api/v1/geo/guidelines",
    response_model=GeoGuidelineResponse,
    status_code=status.HTTP_200_OK,
    summary="Retrieve GEO Citation Guidelines & Benchmarks",
    description="Returns target benchmarks, extraction best practices, and penalty triggers for generative engines.",
)
def get_geo_guidelines() -> GeoGuidelineResponse:
    try:
        return GeoSimulatorEngine.get_guidelines()
    except HTTPException:
        raise
    except Exception as exc:
        logger.error("Failed to retrieve GEO guidelines: %s", exc, exc_info=True)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to retrieve GEO guidelines.",
        )
