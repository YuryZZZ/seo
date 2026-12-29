"""Unit and Integration Tests for Vector Embeddings, Cross-Lingual Search & KG Entity Disambiguation Engine (TASK-105).

Covers Knowledge Graph entity extraction, context-aware polysemy disambiguation,
salience scoring, Schema.org JSON-LD generation, dense vector embeddings,
cosine similarity, cross-lingual hreflang cluster parity, standards catalog,
FastAPI route status codes (200, 400, 422, 500), and edge cases.
"""

from __future__ import annotations

import math
from typing import Any, Dict, List
from unittest.mock import patch

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from src.api.entity_embedding_engine import EntityEmbeddingEngine
from src.api.routes.entity_embedding import router as entity_embedding_router
from src.api.schemas import (
    CrossLingualParityRequest,
    EntityAuditRequest,
    KnowledgeGraphEntityType,
    SemanticSimilarityRequest,
)

# ---------------------------------------------------------------------------
# Test Fixtures & Setup
# ---------------------------------------------------------------------------

@pytest.fixture
def engine() -> EntityEmbeddingEngine:
    return EntityEmbeddingEngine()


@pytest.fixture
def client() -> TestClient:
    app = FastAPI()
    app.include_router(entity_embedding_router)
    return TestClient(app)


# ---------------------------------------------------------------------------
# Unit Tests: Curated Ontology & Basic Extraction
# ---------------------------------------------------------------------------

class TestOntologyAndExtraction:
    """Test suite for Knowledge Graph entity recognition and ontology mapping."""

    def test_ontology_contains_expected_entities(self, engine: EntityEmbeddingEngine):
        """Verify the curated ontology has required baseline entities."""
        assert len(engine.AUTHORITATIVE_ONTOLOGY) >= 15
        assert "google" in engine.AUTHORITATIVE_ONTOLOGY
        assert "schema.org" in engine.AUTHORITATIVE_ONTOLOGY
        assert "apple" in engine.AUTHORITATIVE_ONTOLOGY
        assert "python" in engine.AUTHORITATIVE_ONTOLOGY
        assert "new york" in engine.AUTHORITATIVE_ONTOLOGY

    def test_extract_empty_or_whitespace_text(self, engine: EntityEmbeddingEngine):
        """Empty or whitespace text should return an empty list without error."""
        assert engine.extract_entities("") == []
        assert engine.extract_entities("   \n\t  ") == []

    def test_extract_unmatched_text(self, engine: EntityEmbeddingEngine):
        """Text without recognizable entities should return empty list."""
        text = "The quick brown fox jumps over the lazy sleeping dog in the yard."
        entities = engine.extract_entities(text)
        assert len(entities) == 0

    def test_extract_technology_entities(self, engine: EntityEmbeddingEngine):
        """Recognize core tech entities: Google, OpenAI, Microsoft, Meta."""
        text = "Google and OpenAI are pioneering artificial intelligence, while Microsoft and Meta build cloud infrastructure."
        entities = engine.extract_entities(text)
        names = [e.normalized_name for e in entities]

        assert "Google" in names
        assert "OpenAI" in names
        assert "Microsoft" in names
        assert "Meta Platforms" in names

        # Check primary disambiguation metadata
        google_entity = next(e for e in entities if e.normalized_name == "Google")
        assert google_entity.primary_disambiguation is not None
        assert google_entity.primary_disambiguation.qid == "Q95"
        assert google_entity.primary_disambiguation.schema_type == "Corporation"
        assert google_entity.primary_disambiguation.wikipedia_url == "https://en.wikipedia.org/wiki/Google"

    def test_extract_seo_and_web_standards_entities(self, engine: EntityEmbeddingEngine):
        """Recognize SEO specific entities: Schema.org, PageRank, Core Web Vitals."""
        text = "Implementing Schema.org JSON-LD improves rich results, while PageRank and Core Web Vitals determine rankings."
        entities = engine.extract_entities(text)
        names = [e.normalized_name for e in entities]

        assert "Schema.org" in names
        assert "PageRank" in names
        assert "Core Web Vitals" in names

    def test_extract_geographic_places(self, engine: EntityEmbeddingEngine):
        """Recognize geographic locations: New York City, London, Tokyo, San Francisco."""
        text = "Offices are located in New York, London, Tokyo, and San Francisco."
        entities = engine.extract_entities(text)
        names = [e.normalized_name for e in entities]

        assert "New York City" in names
        assert "London" in names
        assert "Tokyo" in names
        assert "San Francisco" in names


# ---------------------------------------------------------------------------
# Unit Tests: Context-Aware Polysemy Disambiguation
# ---------------------------------------------------------------------------

class TestPolysemyDisambiguation:
    """Test suite for disambiguating polysemous entities using surrounding context."""

    def test_disambiguate_apple_corporation(self, engine: EntityEmbeddingEngine):
        """'Apple' in tech context should disambiguate to Apple Inc. (Q312)."""
        text = "Apple announced the new iPhone and MacBook running iOS with silicon chips at Cupertino."
        entities = engine.extract_entities(text)
        apple_entity = next((e for e in entities if "apple" in e.text.lower()), None)

        assert apple_entity is not None
        assert apple_entity.primary_disambiguation is not None
        assert apple_entity.primary_disambiguation.label == "Apple Inc."
        assert apple_entity.primary_disambiguation.qid == "Q312"
        assert apple_entity.primary_disambiguation.schema_type == "Corporation"
        assert apple_entity.entity_type == KnowledgeGraphEntityType.ORGANIZATION

    def test_disambiguate_apple_fruit(self, engine: EntityEmbeddingEngine):
        """'Apple' in culinary/orchard context should disambiguate to Apple (fruit) (Q89)."""
        text = "We visited the orchard to harvest fresh apple fruit for baking sweet cider and pie."
        entities = engine.extract_entities(text)
        apple_entity = next((e for e in entities if "apple" in e.text.lower()), None)

        assert apple_entity is not None
        assert apple_entity.primary_disambiguation is not None
        assert apple_entity.primary_disambiguation.label == "Apple (fruit)"
        assert apple_entity.primary_disambiguation.qid == "Q89"
        assert apple_entity.entity_type == KnowledgeGraphEntityType.CONCEPT

    def test_disambiguate_python_programming(self, engine: EntityEmbeddingEngine):
        """'Python' in coding context should disambiguate to ComputerLanguage (Q28865)."""
        text = "Install packages using pip to develop web backends in Python with FastAPI and Django."
        entities = engine.extract_entities(text)
        python_entity = next((e for e in entities if "python" in e.text.lower()), None)

        assert python_entity is not None
        assert python_entity.primary_disambiguation is not None
        assert python_entity.primary_disambiguation.label == "Python (programming language)"
        assert python_entity.primary_disambiguation.qid == "Q28865"
        assert python_entity.primary_disambiguation.schema_type == "ComputerLanguage"

    def test_disambiguate_python_snake(self, engine: EntityEmbeddingEngine):
        """'Python' in biological/reptile context should disambiguate to snake family (Q184018)."""
        text = "The Burmese python is a large nonvenomous constrictor snake found in the jungle wildlife."
        entities = engine.extract_entities(text)
        python_entity = next((e for e in entities if "python" in e.text.lower()), None)

        assert python_entity is not None
        assert python_entity.primary_disambiguation is not None
        assert python_entity.primary_disambiguation.label == "Pythonidae (snake)"
        assert python_entity.primary_disambiguation.qid == "Q184018"

    def test_disambiguate_mercury_contexts(self, engine: EntityEmbeddingEngine):
        """Verify Mercury disambiguation across astronomy, chemistry, and mythology."""
        # Astronomy context
        text_planet = "Mercury is the smallest planet orbiting closest to the Sun in our solar system."
        ent_planet = next(e for e in engine.extract_entities(text_planet) if "mercury" in e.text.lower())
        assert ent_planet.primary_disambiguation.label == "Mercury (planet)"
        assert ent_planet.primary_disambiguation.qid == "Q308"

        # Chemistry context
        text_elem = "Liquid mercury is a toxic metallic element with atomic number 80 in chemistry."
        ent_elem = next(e for e in engine.extract_entities(text_elem) if "mercury" in e.text.lower())
        assert ent_elem.primary_disambiguation.label == "Mercury (element)"
        assert ent_elem.primary_disambiguation.qid == "Q925"

        # Mythology context
        text_myth = "Mercury was the Roman god of commerce and messenger to the gods in ancient mythology."
        ent_myth = next(e for e in engine.extract_entities(text_myth) if "mercury" in e.text.lower())
        assert ent_myth.primary_disambiguation.label == "Mercury (mythology)"
        assert ent_myth.primary_disambiguation.qid == "Q1150"

    def test_disambiguate_amazon_and_jaguar(self, engine: EntityEmbeddingEngine):
        """Verify Amazon and Jaguar context disambiguation."""
        # Amazon ecommerce vs rainforest
        ecom = "Shop online at Amazon marketplace with fast delivery and AWS cloud services."
        ecom_ent = next(e for e in engine.extract_entities(ecom) if "amazon" in e.text.lower())
        assert ecom_ent.primary_disambiguation.label == "Amazon (company)"

        jungle = "The Amazon rainforest basin in Brazil is vital for global climate and biodiversity."
        jungle_ent = next(e for e in engine.extract_entities(jungle) if "amazon" in e.text.lower())
        assert jungle_ent.primary_disambiguation.label == "Amazon rainforest"

        # Jaguar automobile vs cat
        auto = "Jaguar Land Rover unveiled an electric vehicle sports car with a luxury motor."
        auto_ent = next(e for e in engine.extract_entities(auto) if "jaguar" in e.text.lower())
        assert auto_ent.primary_disambiguation.label == "Jaguar Cars"

        cat = "A wild jaguar prowls through the jungle with spotted feline fur and sharp claws."
        cat_ent = next(e for e in engine.extract_entities(cat) if "jaguar" in e.text.lower())
        assert cat_ent.primary_disambiguation.label == "Jaguar (animal)"


# ---------------------------------------------------------------------------
# Unit Tests: Salience Scoring & JSON-LD Generation
# ---------------------------------------------------------------------------

class TestSalienceAndJsonLd:
    """Test suite for entity salience calculation and Schema.org markup generation."""

    def test_salience_boosts(self, engine: EntityEmbeddingEngine):
        """Entity in title and headings should receive higher salience than plain mention."""
        body_only = "We use Google for search."
        ent_body = engine.extract_entities(body_only)[0]

        in_title_and_heading = engine.extract_entities(
            text="We use Google for search.",
            title="Google Best Practices",
            headings=["Overview of Google Tools"],
        )[0]

        assert in_title_and_heading.salience_score > ent_body.salience_score
        assert in_title_and_heading.in_title is True
        assert in_title_and_heading.in_heading is True

    def test_generate_jsonld_graph(self, engine: EntityEmbeddingEngine):
        """Generate valid Schema.org @graph with sameAs references."""
        text = "Google develops search and Android from California."
        entities = engine.extract_entities(text)
        graph = engine.generate_jsonld_graph(entities, page_url="https://example.com/page")

        assert graph["@context"] == "https://schema.org"
        nodes = graph["@graph"]
        assert len(nodes) >= 1

        google_node = next(n for n in nodes if n["name"] == "Google")
        assert google_node["@type"] == "Corporation"
        assert "https://www.wikidata.org/wiki/Q95" in google_node["sameAs"]
        assert "https://en.wikipedia.org/wiki/Google" in google_node["sameAs"]
        assert "https://www.google.com/search?kgmid=/m/045c7b" in google_node["sameAs"]


# ---------------------------------------------------------------------------
# Unit Tests: Vector Embeddings & Cosine Similarity
# ---------------------------------------------------------------------------

class TestEmbeddingsAndCosine:
    """Test suite for dense vector calculation, normalization, and similarity."""

    def test_embedding_determinism(self, engine: EntityEmbeddingEngine):
        """Identical text must generate the exact same dense vector embedding."""
        text = "Semantic search and knowledge graphs empower modern generative engine optimization."
        vec_1 = engine.compute_text_embedding(text, dimension=256)
        vec_2 = engine.compute_text_embedding(text, dimension=256)

        assert len(vec_1) == 256
        assert vec_1 == vec_2

    def test_embedding_l2_normalization(self, engine: EntityEmbeddingEngine):
        """Vector norm must equal 1.0 (unit vector)."""
        text = "Natural language processing and cross lingual entity alignment."
        vec = engine.compute_text_embedding(text, dimension=128)

        norm = math.sqrt(sum(x * x for x in vec))
        assert pytest.approx(norm, rel=1e-4) == 1.0

    def test_embedding_empty_text(self, engine: EntityEmbeddingEngine):
        """Empty string embedding returns zero vector."""
        vec = engine.compute_text_embedding("", dimension=64)
        assert len(vec) == 64
        assert all(x == 0.0 for x in vec)

    def test_cosine_similarity_identity(self, engine: EntityEmbeddingEngine):
        """Cosine similarity with self must yield 1.0 and 100% similarity."""
        text = "Optimizing for Google Knowledge Panels with structured data markup."
        vec = engine.compute_text_embedding(text)
        cosine, pct, drift = engine.calculate_cosine_similarity(vec, vec)

        assert pytest.approx(cosine, abs=1e-3) == 1.0
        assert pytest.approx(pct, abs=0.1) == 100.0
        assert pytest.approx(drift, abs=0.1) == 0.0

    def test_cosine_similarity_distinct_texts(self, engine: EntityEmbeddingEngine):
        """Divergent texts should have lower similarity and higher drift."""
        vec_seo = engine.compute_text_embedding("Google SEO backlinks crawl indexing Schema.org PageRank")
        vec_cooking = engine.compute_text_embedding("Chocolate chip cookies butter flour sugar baking oven recipe")

        cosine, pct, drift = engine.calculate_cosine_similarity(vec_seo, vec_cooking)
        assert cosine < 0.5
        assert pct < 75.0
        assert drift > 25.0

    def test_cosine_similarity_mismatched_or_empty(self, engine: EntityEmbeddingEngine):
        """Mismatched or empty vectors return safe defaults."""
        assert engine.calculate_cosine_similarity([], [1.0, 2.0]) == (0.0, 0.0, 100.0)
        assert engine.calculate_cosine_similarity([1.0], [1.0, 2.0]) == (0.0, 0.0, 100.0)
        assert engine.calculate_cosine_similarity([0.0, 0.0], [0.0, 0.0]) == (0.0, 0.0, 100.0)

    def test_semantic_similarity_analysis(self, engine: EntityEmbeddingEngine):
        """Full semantic similarity analysis endpoint logic."""
        req = SemanticSimilarityRequest(
            text_a="Google Search engine optimization and structured data with Schema.org.",
            text_b="Optimizing for Google Search using structured Schema.org markup.",
            dimension=256,
        )
        res = engine.analyze_semantic_similarity(req)

        assert res.similarity_percentage > 70.0
        assert res.semantic_drift_score < 30.0
        assert "schema" in [t.lower() for t in res.shared_topical_tokens] or "google" in [t.lower() for t in res.shared_topical_tokens]
        assert "alignment" in res.interpretation.lower()


# ---------------------------------------------------------------------------
# Unit Tests: Cross-Lingual Parity Auditing
# ---------------------------------------------------------------------------

class TestCrossLingualParity:
    """Test suite for multilingual entity preservation and hreflang parity."""

    def test_cross_lingual_parity_optimal(self, engine: EntityEmbeddingEngine):
        """Source and target with matching entities should achieve OPTIMAL status."""
        req = CrossLingualParityRequest(
            source_text="Google and Microsoft provide enterprise cloud services in London.",
            source_lang="en",
            target_text="Google und Microsoft bieten Cloud-Dienste für Unternehmen in London an.",
            target_lang="de",
            hreflang_expected=True,
        )
        res = engine.audit_cross_lingual_parity(req)

        assert res.hreflang_parity_status in ("OPTIMAL", "ACCEPTABLE")
        assert res.preserved_entity_count >= 3
        assert len(res.dropped_entities) == 0
        assert res.semantic_parity_score >= 80.0

    def test_cross_lingual_parity_multilingual_synonyms(self, engine: EntityEmbeddingEngine):
        """Multilingual synonym recognition (German: Suchmaschinenoptimierung -> Search Engine Optimization)."""
        req = CrossLingualParityRequest(
            source_text="We specialize in search engine optimization and technical auditing.",
            source_lang="en",
            target_text="Wir sind spezialisiert auf Suchmaschinenoptimierung und technische Audits.",
            target_lang="de",
            hreflang_expected=True,
        )
        res = engine.audit_cross_lingual_parity(req)
        assert res.preserved_entity_count >= 1
        assert len(res.dropped_entities) == 0

    def test_cross_lingual_parity_dropped_entities(self, engine: EntityEmbeddingEngine):
        """Dropped entity in target language triggers alerts and recommendations."""
        req = CrossLingualParityRequest(
            source_text="Our company partners with Google and OpenAI to deliver AI solutions.",
            source_lang="en",
            target_text="Notre entreprise s'associe uniquement avec Google pour des solutions.",
            target_lang="fr",
            hreflang_expected=True,
        )
        res = engine.audit_cross_lingual_parity(req)

        assert "OpenAI" in res.dropped_entities
        assert any("OpenAI" in r for r in res.recommendations)

    def test_cross_lingual_empty_inputs_raise_error(self, engine: EntityEmbeddingEngine):
        """Empty or whitespace source or target text should raise ValueError."""
        with pytest.raises(ValueError, match="Source text cannot be empty"):
            engine.audit_cross_lingual_parity(
                CrossLingualParityRequest(source_text="   ", source_lang="en", target_text="Hello", target_lang="de")
            )
        with pytest.raises(ValueError, match="Target text cannot be empty"):
            engine.audit_cross_lingual_parity(
                CrossLingualParityRequest(source_text="Hello", source_lang="en", target_text="   ", target_lang="de")
            )



# ---------------------------------------------------------------------------
# Unit Tests: Document Audit Pipeline & Catalog
# ---------------------------------------------------------------------------

class TestDocumentAuditAndCatalog:
    """Test suite for full document audit and catalog standards."""

    def test_audit_document_entities_success(self, engine: EntityEmbeddingEngine):
        """Full document audit produces entities, density, and JSON-LD markup."""
        req = EntityAuditRequest(
            text="Google, OpenAI, and Microsoft are leading the race in artificial intelligence and cloud computing.",
            title="Google and OpenAI Tech Overview",
            headings=["Introduction to Microsoft Cloud"],
            page_url="https://example.com/ai-cloud",
            generate_jsonld=True,
        )
        res = engine.audit_document_entities(req)

        assert res.total_entities_found >= 3
        assert res.unique_entities_count >= 3
        assert res.entity_density_per_100w > 0.0
        assert res.knowledge_graph_readiness_score >= 50.0
        assert res.jsonld_schema_graph is not None
        assert "@graph" in res.jsonld_schema_graph

    def test_audit_document_empty_raises_error(self, engine: EntityEmbeddingEngine):
        """Empty text raises ValueError."""
        with pytest.raises(ValueError, match="Audit text content cannot be empty"):
            engine.audit_document_entities(EntityAuditRequest(text="   "))

    def test_get_catalog(self, engine: EntityEmbeddingEngine):
        """Catalog standards and supported registries."""
        catalog = engine.get_catalog()
        assert catalog.entity_count >= 15
        assert "Person" in catalog.supported_types
        assert "Organization" in catalog.supported_types
        assert any("Wikidata" in r for r in catalog.authoritative_registries)
        assert "min_entity_density_per_100w" in catalog.standards


# ---------------------------------------------------------------------------
# Integration Tests: FastAPI Endpoints (200, 400, 422, 500)
# ---------------------------------------------------------------------------

class TestApiEndpoints:
    """Integration test suite for FastAPI routes."""

    def test_extract_and_disambiguate_200_ok(self, client: TestClient):
        """POST /api/v1/entity-embedding/extract-and-disambiguate returns 200 OK."""
        payload = {
            "text": "Google Search relies on PageRank and Core Web Vitals to rank authoritative web pages.",
            "title": "Google Search Ranking Guide",
            "headings": ["Core Web Vitals Impact"],
            "page_url": "https://example.com/seo-guide",
            "generate_jsonld": True,
            "min_confidence": 0.2,
        }
        res = client.post("/api/v1/entity-embedding/extract-and-disambiguate", json=payload)
        assert res.status_code == 200
        data = res.json()
        assert data["total_entities_found"] >= 3
        assert "Google" in data["top_salient_entities"]
        assert data["jsonld_schema_graph"] is not None

    def test_extract_and_disambiguate_400_empty_text(self, client: TestClient):
        """POST /api/v1/entity-embedding/extract-and-disambiguate returns 400 on empty text."""
        res = client.post("/api/v1/entity-embedding/extract-and-disambiguate", json={"text": "   "})
        assert res.status_code == 400
        assert "cannot be empty" in res.json()["detail"]

    def test_extract_and_disambiguate_422_invalid_payload(self, client: TestClient):
        """POST /api/v1/entity-embedding/extract-and-disambiguate returns 422 on invalid schema."""
        res = client.post("/api/v1/entity-embedding/extract-and-disambiguate", json={"invalid_field": 123})
        assert res.status_code == 422

    def test_cross_lingual_parity_200_ok(self, client: TestClient):
        """POST /api/v1/entity-embedding/cross-lingual-parity returns 200 OK."""
        payload = {
            "source_text": "Google and Microsoft operate major global data centers in London.",
            "source_lang": "en",
            "target_text": "Google und Microsoft betreiben große globale Rechenzentren in London.",
            "target_lang": "de",
            "hreflang_expected": True,
        }
        res = client.post("/api/v1/entity-embedding/cross-lingual-parity", json=payload)
        assert res.status_code == 200
        data = res.json()
        assert data["source_lang"] == "en"
        assert data["target_lang"] == "de"
        assert data["preserved_entity_count"] >= 3
        assert data["hreflang_parity_status"] in ("OPTIMAL", "ACCEPTABLE")

    def test_cross_lingual_parity_400_empty_source(self, client: TestClient):
        """POST /api/v1/entity-embedding/cross-lingual-parity returns 400 on empty source text."""
        payload = {
            "source_text": "   ",
            "source_lang": "en",
            "target_text": "Hallo Welt",
            "target_lang": "de",
        }
        res = client.post("/api/v1/entity-embedding/cross-lingual-parity", json=payload)
        assert res.status_code == 400
        assert "Source text cannot be empty" in res.json()["detail"]

    def test_similarity_200_ok(self, client: TestClient):
        """POST /api/v1/entity-embedding/similarity returns 200 OK."""
        payload = {
            "text_a": "Google artificial intelligence search algorithms and knowledge graph entities.",
            "text_b": "Knowledge graph entity optimization and artificial intelligence in Google Search.",
            "dimension": 256,
        }
        res = client.post("/api/v1/entity-embedding/similarity", json=payload)
        assert res.status_code == 200
        data = res.json()
        assert 0.0 <= data["similarity_percentage"] <= 100.0
        assert 0.0 <= data["semantic_drift_score"] <= 100.0
        assert len(data["shared_topical_tokens"]) >= 1

    def test_similarity_400_empty_text(self, client: TestClient):
        """POST /api/v1/entity-embedding/similarity returns 400 on empty text inputs."""
        res_a = client.post("/api/v1/entity-embedding/similarity", json={"text_a": "  ", "text_b": "Hello"})
        assert res_a.status_code == 400

        res_b = client.post("/api/v1/entity-embedding/similarity", json={"text_a": "Hello", "text_b": "   "})
        assert res_b.status_code == 400

    def test_catalog_200_ok(self, client: TestClient):
        """GET /api/v1/entity-embedding/catalog returns 200 OK."""
        res = client.get("/api/v1/entity-embedding/catalog")
        assert res.status_code == 200
        data = res.json()
        assert data["entity_count"] >= 15
        assert len(data["supported_types"]) >= 5

    def test_500_internal_error_handling(self, client: TestClient):
        """Route handles unexpected exceptions with 500 status code."""
        with patch("src.api.routes.entity_embedding.engine.audit_document_entities", side_effect=RuntimeError("Database failure")):
            res = client.post("/api/v1/entity-embedding/extract-and-disambiguate", json={"text": "Google Search"})
            assert res.status_code == 500
            assert "Failed to execute entity audit" in res.json()["detail"]

        with patch("src.api.routes.entity_embedding.engine.audit_cross_lingual_parity", side_effect=RuntimeError("Parity error")):
            res = client.post("/api/v1/entity-embedding/cross-lingual-parity", json={"source_text": "A", "source_lang": "en", "target_text": "B", "target_lang": "de"})
            assert res.status_code == 500
            assert "Failed to execute cross-lingual parity audit" in res.json()["detail"]

        with patch("src.api.routes.entity_embedding.engine.analyze_semantic_similarity", side_effect=RuntimeError("Vector error")):
            res = client.post("/api/v1/entity-embedding/similarity", json={"text_a": "A", "text_b": "B"})
            assert res.status_code == 500
            assert "Failed to compute semantic similarity" in res.json()["detail"]

        with patch("src.api.routes.entity_embedding.engine.get_catalog", side_effect=RuntimeError("Catalog error")):
            res = client.get("/api/v1/entity-embedding/catalog")
            assert res.status_code == 500
            assert "Failed to retrieve catalog" in res.json()["detail"]
