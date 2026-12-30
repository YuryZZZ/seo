"""
Unit and Integration Tests for Generative Engine Optimization (GEO) & AI Search Citation Simulator.
"""

from unittest.mock import patch
import pytest
from fastapi.testclient import TestClient

from src.api.main import app
from src.api.geo_simulator_engine import GeoSimulatorEngine
from src.api.schemas import (
    GeoCitationLikelihood,
    GeoEngineTarget,
    GeoSignalBreakdown,
    GeoSimulationRequest,
)


@pytest.fixture
def client():
    return TestClient(app)


def test_analyze_direct_answer_strong_and_weak():
    query = "what is vector search"
    strong_content = (
        "BLUF: Vector search is an advanced information retrieval technique that indexes high-dimensional "
        "embeddings to find semantically similar documents. It calculates cosine similarity across "
        "dense mathematical vectors representing text and media."
    )
    score_strong, gaps_strong = GeoSimulatorEngine.analyze_direct_answer(query, strong_content)
    assert score_strong >= 80.0
    assert len(gaps_strong) == 0

    weak_content = (
        "Welcome to our wonderful technology blog. In this article we will explore interesting "
        "things that happen when computers look at data. Stay tuned to discover helpful tips."
    )
    score_weak, gaps_weak = GeoSimulatorEngine.analyze_direct_answer(query, weak_content)
    assert score_weak < 50.0
    assert any("BLUF" in g for g in gaps_weak)
    assert any("definitional answer" in g for g in gaps_weak)


def test_analyze_empirical_data_high_and_low():
    high_data = (
        "In our benchmark, we tested 10,000 queries across 500 users. "
        "Our study revealed a 45.2% latency reduction from 120ms to 65ms, saving $1,500 monthly."
    )
    score_high, count_high, gaps_high = GeoSimulatorEngine.analyze_empirical_data(high_data)
    assert count_high >= 5
    assert score_high >= 80.0
    assert len(gaps_high) == 0

    low_data = (
        "This tool is extremely fast and very effective for various workloads. It improves efficiency "
        "significantly without any complex configurations."
    )
    score_low, count_low, gaps_low = GeoSimulatorEngine.analyze_empirical_data(low_data)
    assert count_low == 0
    assert score_low < 40.0
    assert any("statistical density" in g.lower() for g in gaps_low)


def test_analyze_structural_extractability_tables_lists_headings():
    rich_structure = """
# Vector Search Architecture
## Core Components
* Embedding generation model
* High-dimensional vector index
* ANN approximate nearest neighbor graph
* Query reranking layer
* Metadata filtering stage

### Performance Comparison
| Algorithm | QPS | Recall@10 | Latency |
|---|---|---|---|
| HNSW | 4500 | 98.2% | 12ms |
| IVF-PQ | 8200 | 92.4% | 6ms |
| ScaNN | 6100 | 96.5% | 8ms |
"""
    score_rich, gaps_rich = GeoSimulatorEngine.analyze_structural_extractability(rich_structure)
    assert score_rich >= 90.0
    assert len(gaps_rich) == 0

    poor_structure = "Vector search relies on math. It maps texts to arrays of numbers. Computers calculate distances."
    score_poor, gaps_poor = GeoSimulatorEngine.analyze_structural_extractability(poor_structure)
    assert score_poor <= 20.0
    assert any("tables" in g.lower() for g in gaps_poor)
    assert any("bullet" in g.lower() for g in gaps_poor)


def test_analyze_information_density_and_fluff_penalty():
    dense_content = (
        "Vector indexing structures multidimensional feature embeddings into connected graph topologies. "
        "Hierarchical Navigable Small World graphs enable logarithmic query scaling across billion-scale vectors."
    )
    score_dense, gaps_dense = GeoSimulatorEngine.analyze_information_density(dense_content)
    assert score_dense >= 70.0
    assert len(gaps_dense) == 0

    fluffy_content = (
        "In today's fast-paced world, finding information is a game changer. Needless to say, "
        "buckle up and dive deep without further ado because this cutting-edge solution is next level."
    )
    score_fluffy, gaps_fluffy = GeoSimulatorEngine.analyze_information_density(fluffy_content)
    assert score_fluffy < 40.0
    assert any("filler phrases" in g for g in gaps_fluffy)

    empty_score, empty_gaps = GeoSimulatorEngine.analyze_information_density("")
    assert empty_score == 0.0
    assert "Content is empty." in empty_gaps


def test_extract_fact_propositions():
    content = (
        "Vector search refers to retrieving documents by calculating cosine distance. "
        "Our study achieved 99.4% precision on 50,000 benchmark queries. "
        "This is an introductory paragraph explaining concepts in depth."
    )
    facts = GeoSimulatorEngine.extract_fact_propositions(content)
    assert len(facts) >= 2
    assert any(f.has_numerical_data for f in facts)
    assert all(0.0 <= f.confidence_score <= 1.0 for f in facts)


def test_synthesize_simulated_ai_overview_with_facts_and_empty():
    facts = GeoSimulatorEngine.extract_fact_propositions(
        "Vector search is defined as nearest-neighbor indexing. Latency measured 15ms across 1,000 requests."
    )
    overview = GeoSimulatorEngine.synthesize_simulated_ai_overview(
        query="what is vector search",
        facts=facts,
        url="https://example.com/vector-guide",
        author="Dr. Jane Doe",
    )
    assert "[1]" in overview
    assert "Sources:" in overview
    assert "https://example.com/vector-guide by Dr. Jane Doe" in overview

    empty_overview = GeoSimulatorEngine.synthesize_simulated_ai_overview(
        query="unknown topic",
        facts=[],
    )
    assert "limited" in empty_overview.lower()


def test_compute_engine_scores_all_and_individual():
    signals = GeoSignalBreakdown(
        direct_answer_score=85.0,
        empirical_data_score=90.0,
        structural_extractability_score=80.0,
        information_density_score=85.0,
    )
    all_scores = GeoSimulatorEngine.compute_engine_scores(signals, GeoEngineTarget.ALL)
    assert len(all_scores) == 4
    engines = [s.engine for s in all_scores]
    assert GeoEngineTarget.GOOGLE_AI_OVERVIEW in engines
    assert GeoEngineTarget.PERPLEXITY in engines
    assert GeoEngineTarget.SEARCHGPT in engines
    assert GeoEngineTarget.CLAUDE in engines
    assert all(s.score >= 80.0 for s in all_scores)
    assert all(s.citation_likelihood == GeoCitationLikelihood.HIGH for s in all_scores)

    single_score = GeoSimulatorEngine.compute_engine_scores(signals, GeoEngineTarget.PERPLEXITY)
    assert len(single_score) == 1
    assert single_score[0].engine == GeoEngineTarget.PERPLEXITY


def test_simulate_citation_high_score_and_low_score():
    high_req = GeoSimulationRequest(
        query="hybrid search latency",
        content=(
            "Key takeaway: Hybrid search is an information retrieval model combining sparse lexical BM25 "
            "and dense semantic embeddings. In our benchmark, we tested 10,000 queries across 1,000 users. "
            "Analysis shows reciprocal rank fusion achieves 94.2% recall with 18ms latency.\n\n"
            "## Architecture\n"
            "* Sparse inverted index\n"
            "* Dense HNSW index\n"
            "* RRF fusion ranker\n\n"
            "| Index | Latency | Recall |\n"
            "|---|---|---|\n"
            "| BM25 | 8ms | 81% |\n"
            "| HNSW | 12ms | 89% |\n"
            "| Hybrid | 18ms | 94.2% |\n"
        ),
        target_engine=GeoEngineTarget.ALL,
        url="https://example.com/hybrid-search",
        author="Engineering Team",
    )
    res_high = GeoSimulatorEngine.simulate_citation(high_req)
    assert res_high.overall_geo_score >= 80.0
    assert res_high.overall_likelihood in [GeoCitationLikelihood.HIGH, GeoCitationLikelihood.MODERATE]
    assert len(res_high.engine_scores) == 4
    assert len(res_high.extracted_facts) >= 1

    low_req = GeoSimulationRequest(
        query="best database",
        content=(
            "In today's fast-paced world, databases are a game changer. Needless to say, "
            "buckle up and dive deep because choosing one is next level."
        ),
        target_engine=GeoEngineTarget.SEARCHGPT,
    )
    res_low = GeoSimulatorEngine.simulate_citation(low_req)
    assert res_low.overall_geo_score < 50.0
    assert res_low.overall_likelihood in [GeoCitationLikelihood.LOW, GeoCitationLikelihood.NEGLIGIBLE]
    assert len(res_low.recommendations) > 0


def test_get_guidelines():
    guidelines = GeoSimulatorEngine.get_guidelines()
    assert "direct_answer_threshold" in guidelines.benchmarks
    assert len(guidelines.best_practices) >= 5
    assert len(guidelines.penalty_factors) >= 3


def test_route_simulate_geo_endpoint(client):
    payload = {
        "query": "what is retrieval augmented generation",
        "content": (
            "BLUF: Retrieval-Augmented Generation is a generative AI framework that retrieves external "
            "ground truth documents to supplement large language model prompts. In our benchmark, "
            "we tested 5,000 queries and observed a 62.5% hallucination reduction across 250 enterprise users.\n\n"
            "## Key Steps\n"
            "* Document chunking\n"
            "* Vector indexing\n"
            "* Top-K retrieval\n\n"
            "| Step | Duration |\n"
            "|---|---|\n"
            "| Retrieval | 35ms |\n"
            "| Generation | 120ms |\n"
        ),
        "target_engine": "all",
        "url": "https://example.com/rag-guide",
        "author": "AI Research Lab",
    }
    response = client.post("/api/v1/geo/simulate", json=payload)
    assert response.status_code == 200
    data = response.json()
    assert data["query"] == "what is retrieval augmented generation"
    assert data["overall_geo_score"] >= 75.0
    assert "simulated_ai_overview" in data
    assert len(data["engine_scores"]) == 4


def test_route_simulate_geo_validation_error(client):
    # Missing required query
    payload = {
        "content": "Short text",
    }
    response = client.post("/api/v1/geo/simulate", json=payload)
    assert response.status_code == 422


def test_route_get_guidelines_endpoint(client):
    response = client.get("/api/v1/geo/guidelines")
    assert response.status_code == 200
    data = response.json()
    assert "benchmarks" in data
    assert "best_practices" in data
    assert "penalty_factors" in data


def test_route_simulate_geo_exception_handling(client):
    payload = {
        "query": "test query",
        "content": "Valid test content with enough words to exceed the minimum threshold.",
    }
    with patch("src.api.routes.geo.GeoSimulatorEngine.simulate_citation", side_effect=RuntimeError("Simulated GEO crash")):
        response = client.post("/api/v1/geo/simulate", json=payload)
        assert response.status_code == 500
        assert response.json()["detail"] == "Failed to simulate GEO citation."
        assert "Simulated GEO crash" not in response.text


def test_route_get_guidelines_exception_handling(client):
    with patch("src.api.routes.geo.GeoSimulatorEngine.get_guidelines", side_effect=RuntimeError("Simulated guidelines crash")):
        response = client.get("/api/v1/geo/guidelines")
        assert response.status_code == 500
        assert response.json()["detail"] == "Failed to retrieve GEO guidelines."
        assert "Simulated guidelines crash" not in response.text
