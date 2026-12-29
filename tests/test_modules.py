"""Tests for SEO/GEO Framework modules."""
import pytest
import sys
import os

# Add src to path
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'src'))

# Test imports
class TestImports:
    """Test that all modules can be imported."""
    
    def test_import_orchestrator(self):
        from orchestrator import SEOGEOOrchestrator, AgentCoordinator
        assert SEOGEOOrchestrator is not None
        assert AgentCoordinator is not None
    
    def test_import_ia_architect(self):
        from ia_architect import IAArchitect
        assert IAArchitect is not None
    
    def test_import_schema_generator(self):
        from schema_generator import SchemaGenerator
        assert SchemaGenerator is not None
    
    def test_import_backlink_analyzer(self):
        from backlink_analyzer import BacklinkAnalyzer
        assert BacklinkAnalyzer is not None
    
    def test_import_serp_analyzer(self):
        from serp_analyzer import SERPAnalyzer
        assert SERPAnalyzer is not None
    
    def test_import_content_optimizer(self):
        from content_optimizer import ContentOptimizer
        assert ContentOptimizer is not None
    
    def test_import_entity_extractor(self):
        from entity_extractor import EntityExtractor
        assert EntityExtractor is not None
    
    def test_import_keyword_researcher(self):
        from keyword_researcher import KeywordResearcher
        assert KeywordResearcher is not None
    
    def test_import_internal_linker(self):
        from internal_linker import InternalLinker
        assert InternalLinker is not None
    
    def test_import_qa_generator(self):
        from qa_generator import QAGenerator
        assert QAGenerator is not None
    
    def test_import_geo_optimizer(self):
        from geo_optimizer import GEOOptimizer
        assert GEOOptimizer is not None
    
    def test_import_competitor_analyzer(self):
        from competitor_analyzer import CompetitorAnalyzer
        assert CompetitorAnalyzer is not None


class TestIAArchitect:
    """Test IA Architect functionality."""
    
    def test_generate_h2_questions(self):
        from ia_architect import IAArchitect
        architect = IAArchitect()
        
        topic = "machine learning"
        questions = architect.generate_h2_questions(topic, count=6)
        
        assert len(questions) >= 6
        # At least 50% should be questions
        question_count = sum(1 for q in questions if '?' in q)
        assert question_count >= len(questions) * 0.5
    
    def test_design_citable_blocks(self):
        from ia_architect import IAArchitect
        architect = IAArchitect()
        
        content = {
            "tables": [{"title": "Comparison Table", "rows": [["A", "B"]]}],
            "lists": [{"title": "Key Points", "items": ["Point 1", "Point 2"]}],
            "h2_sections": ["Introduction", "Benefits"]
        }
        
        blocks = architect.design_citable_blocks(content)
        assert isinstance(blocks, list)


class TestSchemaGenerator:
    """Test Schema Generator functionality."""
    
    def test_generate_article_schema(self):
        from schema_generator import SchemaGenerator
        gen = SchemaGenerator()
        
        schema = gen.generate_article_schema(
            title="Test Article",
            description="Test description",
            author="Test Author",
            date_published="2024-01-01"
        )
        
        assert schema["@context"] == "https://schema.org"
        assert schema["@type"] == "Article"
        assert schema["headline"] == "Test Article"
    
    def test_generate_faq_schema(self):
        from schema_generator import SchemaGenerator
        gen = SchemaGenerator()
        
        faqs = [
            {"question": "What is SEO?", "answer": "SEO is search engine optimization."},
            {"question": "Why is SEO important?", "answer": "It helps rank higher in search results."}
        ]
        
        schema = gen.generate_faq_schema(faqs)
        assert schema["@type"] == "FAQPage"
        assert len(schema["mainEntity"]) == 2


class TestContentOptimizer:
    """Test Content Optimizer functionality."""
    
    def test_optimize_content(self):
        from content_optimizer import ContentOptimizer
        opt = ContentOptimizer()
        
        content = "This is a test content about machine learning."
        keywords = ["machine learning", "AI"]
        
        result = opt.optimize_content(content, keywords)
        assert "optimized_content" in result
        assert "keyword_density" in result


class TestEntityExtractor:
    """Test Entity Extractor functionality."""
    
    def test_extract_entities(self):
        from entity_extractor import EntityExtractor
        ext = EntityExtractor()
        
        text = "Google and Microsoft are major tech companies in the United States."
        entities = ext.extract_entities(text)
        
        assert isinstance(entities, list)


class TestKeywordResearcher:
    """Test Keyword Researcher functionality."""
    
    def test_research_keywords(self):
        from keyword_researcher import KeywordResearcher
        kr = KeywordResearcher()
        
        result = kr.research_keywords("machine learning", limit=10)
        assert isinstance(result, dict)


class TestQAGenerator:
    """Test QA Generator functionality."""
    
    def test_generate_qa_pairs(self):
        from qa_generator import QAGenerator
        qag = QAGenerator()
        
        content = "Machine learning is a subset of AI. It uses algorithms to learn from data."
        pairs = qag.generate_qa_pairs(content, count=5)
        
        assert isinstance(pairs, list)


class TestInternalLinker:
    """Test Internal Linker functionality."""
    
    def test_suggest_links(self):
        from internal_linker import InternalLinker
        linker = InternalLinker()
        
        current_content = "This article discusses machine learning algorithms."
        all_articles = [
            {"title": "Deep Learning Guide", "url": "/deep-learning", "keywords": ["deep learning", "neural networks"]},
            {"title": "AI Basics", "url": "/ai-basics", "keywords": ["AI", "artificial intelligence"]}
        ]
        
        suggestions = linker.suggest_links(current_content, all_articles)
        assert isinstance(suggestions, list)


class TestGEOOptimizer:
    """Test GEO Optimizer functionality."""
    
    def test_optimize_for_geo(self):
        from geo_optimizer import GEOOptimizer
        geo = GEOOptimizer()
        
        content = "This is a local business guide."
        location = "New York"
        
        result = geo.optimize_for_geo(content, location)
        assert isinstance(result, dict)


class TestCompetitorAnalyzer:
    """Test Competitor Analyzer functionality."""
    
    def test_analyze_competitors(self):
        from competitor_analyzer import CompetitorAnalyzer
        ca = CompetitorAnalyzer()
        
        competitors = ["competitor1.com", "competitor2.com"]
        result = ca.analyze_competitors(competitors, "machine learning")
        
        assert isinstance(result, dict)


class TestSERPAnalyzer:
    """Test SERP Analyzer functionality."""
    
    def test_extract_paa(self, monkeypatch):
        from serp_analyzer import SERPAnalyzer
        sa = SERPAnalyzer()
        monkeypatch.setattr(
            sa,
            "_fetch_raw_serp",
            lambda *args, **kwargs: {
                "related_questions": [{"question": "What is machine learning?", "snippet": "ML overview"}]
            },
        )
        
        result = sa.extract_paa("machine learning")
        assert isinstance(result, list)
        assert len(result) == 1
    
    def test_analyze_serp(self, monkeypatch):
        from serp_analyzer import SERPAnalyzer
        sa = SERPAnalyzer()
        monkeypatch.setattr(
            sa,
            "_fetch_raw_serp",
            lambda *args, **kwargs: {
                "organic_results": [{"position": 1, "title": "ML Guide", "link": "https://example.com/ml", "snippet": "Guide"}],
                "related_questions": [{"question": "What is ML?", "snippet": "ML"}],
            },
        )
        
        result = sa.analyze_serp("machine learning", limit=10)
        assert isinstance(result, dict)
        assert len(result["organic_results"]) == 1


class TestBacklinkAnalyzer:
    """Test Backlink Analyzer functionality."""
    
    def test_analyze_backlinks(self):
        from backlink_analyzer import BacklinkAnalyzer
        ba = BacklinkAnalyzer()
        
        result = ba.analyze_backlinks("example.com")
        assert isinstance(result, dict)


class TestOrchestrator:
    """Test Orchestrator functionality."""
    
    def test_coordinator_initialization(self):
        from orchestrator import AgentCoordinator
        coord = AgentCoordinator()
        assert coord is not None
    
    def test_orchestrator_initialization(self):
        from orchestrator import SEOGEOOrchestrator
        orch = SEOGEOOrchestrator()
        assert orch is not None


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
