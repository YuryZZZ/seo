"""FastAPI Router for Vector Embeddings, Cross-Lingual Search & KG Entity Disambiguation Engine (TASK-105).

Exposes endpoints for named entity extraction and disambiguation, cross-lingual hreflang cluster
parity validation, dense vector cosine similarity analysis, and Knowledge Graph catalog standards.
"""

from __future__ import annotations

import logging
from fastapi import APIRouter, HTTPException, status

from src.api.entity_embedding_engine import EntityEmbeddingEngine
from src.api.schemas import (
    CrossLingualParityRequest,
    CrossLingualParityResponse,
    EntityAuditRequest,
    EntityAuditResponse,
    EntityKnowledgeGraphCatalogResponse,
    SemanticSimilarityRequest,
    SemanticSimilarityResponse,
)

logger = logging.getLogger("SEO_GEO_Framework.Routes.EntityEmbedding")

router = APIRouter(
    prefix="/api/v1/entity-embedding",
    tags=["Vector Embeddings & Knowledge Graph"],
)

engine = EntityEmbeddingEngine()


@router.post(
    "/extract-and-disambiguate",
    response_model=EntityAuditResponse,
    status_code=status.HTTP_200_OK,
    summary="Extract and Disambiguate Entities from Content",
    description=(
        "Performs entity recognition, contextual polysemy disambiguation against authoritative "
        "Knowledge Graph registries (Wikidata, Schema.org, Google Knowledge Graph), computes "
        "entity salience rankings, and synthesizes Schema.org JSON-LD @graph snippets."
    ),
)
async def extract_and_disambiguate_endpoint(
    request: EntityAuditRequest,
) -> EntityAuditResponse:
    """Extract and disambiguate document entities with salience and JSON-LD generation."""
    try:
        if not request.text or not request.text.strip():
            raise ValueError("Document text cannot be empty.")

        return engine.audit_document_entities(request)
    except HTTPException:
        raise
    except ValueError as e:
        logger.warning("Validation error in entity audit: %s", e)
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(e),
        )
    except Exception as e:
        logger.error("Error executing entity audit: %s", e, exc_info=True)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to execute entity audit.",
        )


@router.post(
    "/cross-lingual-parity",
    response_model=CrossLingualParityResponse,
    status_code=status.HTTP_200_OK,
    summary="Audit Cross-Lingual Entity and Semantic Parity",
    description=(
        "Validates entity preservation and semantic fidelity between source and translated pages, "
        "identifying dropped or omitted entities and quantifying hreflang cluster parity."
    ),
)
async def cross_lingual_parity_endpoint(
    request: CrossLingualParityRequest,
) -> CrossLingualParityResponse:
    """Audit entity preservation and semantic equivalence across localized pages."""
    try:
        if not request.source_text or not request.source_text.strip():
            raise ValueError("Source text cannot be empty.")
        if not request.target_text or not request.target_text.strip():
            raise ValueError("Target text cannot be empty.")

        return engine.audit_cross_lingual_parity(request)
    except HTTPException:
        raise
    except ValueError as e:
        logger.warning("Validation error in cross-lingual parity: %s", e)
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(e),
        )
    except Exception as e:
        logger.error("Error executing cross-lingual parity: %s", e, exc_info=True)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to execute cross-lingual parity audit.",
        )


@router.post(
    "/similarity",
    response_model=SemanticSimilarityResponse,
    status_code=status.HTTP_200_OK,
    summary="Compute Dense Vector Cosine Similarity and Semantic Drift",
    description=(
        "Transforms texts into deterministic high-dimensional embeddings, computes normalized "
        "cosine similarity, detects semantic drift, and extracts shared vs divergent vocabulary."
    ),
)
async def semantic_similarity_endpoint(
    request: SemanticSimilarityRequest,
) -> SemanticSimilarityResponse:
    """Compute dense vector semantic similarity and drift between two texts."""
    try:
        if not request.text_a or not request.text_a.strip():
            raise ValueError("Text A cannot be empty.")
        if not request.text_b or not request.text_b.strip():
            raise ValueError("Text B cannot be empty.")

        return engine.analyze_semantic_similarity(request)
    except HTTPException:
        raise
    except ValueError as e:
        logger.warning("Validation error in semantic similarity: %s", e)
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(e),
        )
    except Exception as e:
        logger.error("Error executing semantic similarity: %s", e, exc_info=True)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to compute semantic similarity.",
        )


@router.get(
    "/catalog",
    response_model=EntityKnowledgeGraphCatalogResponse,
    status_code=status.HTTP_200_OK,
    summary="Get Knowledge Graph Ontology Catalog and Standards",
    description=(
        "Returns the curated Knowledge Graph ontology, supported Schema.org types, "
        "authoritative registry mappings, and optimization threshold standards."
    ),
)
async def get_entity_catalog_endpoint() -> EntityKnowledgeGraphCatalogResponse:
    """Retrieve authoritative Knowledge Graph ontology catalog and standards."""
    try:
        return engine.get_catalog()
    except HTTPException:
        raise
    except Exception as e:
        logger.error("Error retrieving Knowledge Graph catalog: %s", e, exc_info=True)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to retrieve catalog.",
        )
