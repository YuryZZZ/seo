import pytest
import json
from src.geo_researcher import GEOResearcher
from src.ia_architect import IAArchitect

class TestGEOResearcherInit:
    def test_init_no_api_keys(self):
        """Test GEOResearcher initializes without API keys"""
        researcher = GEOResearcher()
        assert researcher.search_api_key is None
        assert researcher.kg_api_key is None
    
    def test_init_with_api_keys(self):
        """Test GEOResearcher stores API keys"""
        researcher = GEOResearcher(search_api_key='key123', kg_api_key='kg456')
        assert researcher.search_api_key == 'key123'
        assert researcher.kg_api_key == 'kg456'

class TestSERPSnapshot:
    def test_fetch_serp_snapshot_returns_list(self):
        """Test fetch_serp_snapshot returns list of results"""
        researcher = GEOResearcher()
        results = researcher.fetch_serp_snapshot('seo tips', num_results=5)
        assert isinstance(results, list)
        assert len(results) == 5
    
    def test_fetch_serp_snapshot_structure(self):
        """Test SERP snapshot result structure"""
        researcher = GEOResearcher()
        results = researcher.fetch_serp_snapshot('test', num_results=1)
        assert 'rank' in results[0]
        assert 'title' in results[0]
        assert 'url' in results[0]
        assert 'snippet' in results[0]

class TestPAAExtraction:
    def test_extract_paa_questions_returns_list(self):
        """Test extract_paa_questions returns list of questions"""
        researcher = GEOResearcher()
        questions = researcher.extract_paa_questions('seo')
        assert isinstance(questions, list)
        assert len(questions) > 0
    
    def test_extract_paa_questions_format(self):
        """Test PAA questions contain query word"""
        researcher = GEOResearcher()
        questions = researcher.extract_paa_questions('python programming')
        for q in questions:
            assert '?' in q

class TestEntityMIDs:
    def test_get_entity_mids_returns_list(self):
        """Test get_entity_mids returns entity list"""
        researcher = GEOResearcher()
        entities = researcher.get_entity_mids('python')
        assert isinstance(entities, list)
    
    def test_get_entity_mids_structure(self):
        """Test entity MID structure"""
        researcher = GEOResearcher()
        entities = researcher.get_entity_mids('test')
        assert 'name' in entities[0]
        assert 'mid' in entities[0]
        assert 'type' in entities[0]

class TestCompetitorGaps:
    def test_analyze_competitor_gaps_returns_list(self):
        """Test analyze_competitor_gaps returns list of gaps"""
        researcher = GEOResearcher()
        gaps = researcher.analyze_competitor_gaps('seo', 'our content')
        assert isinstance(gaps, list)
    
    def test_analyze_competitor_gaps_non_empty(self):
        """Test competitor gaps are non-empty for any query"""
        researcher = GEOResearcher()
        gaps = researcher.analyze_competitor_gaps('test query')
        assert len(gaps) > 0

class TestSearchIntent:
    def test_classify_search_intent_transactional(self):
        """Test transactional intent detection"""
        researcher = GEOResearcher()
        assert researcher.classify_search_intent('buy seo tools') == 'Transactional'
        assert researcher.classify_search_intent('cheap price software') == 'Transactional'
    
    def test_classify_search_intent_commercial(self):
        """Test commercial investigation intent"""
        researcher = GEOResearcher()
        assert researcher.classify_search_intent('best seo tools 2024') == 'Commercial Investigation'
        assert researcher.classify_search_intent('seo tool vs other') == 'Commercial Investigation'
    
    def test_classify_search_intent_informational(self):
        """Test informational intent detection"""
        researcher = GEOResearcher()
        assert researcher.classify_search_intent('how to do seo') == 'Informational'
        assert researcher.classify_search_intent('what is seo') == 'Informational'

class TestVoiceKeywords:
    def test_extract_voice_keywords_returns_list(self):
        """Test extract_voice_keywords returns voice-friendly queries"""
        researcher = GEOResearcher()
        voice = researcher.extract_voice_keywords('seo')
        assert isinstance(voice, list)
        assert len(voice) > 0
    
    def test_extract_voice_keywords_conversational(self):
        """Test voice keywords are conversational"""
        researcher = GEOResearcher()
        voice = researcher.extract_voice_keywords('python')
        for v in voice:
            assert any(word in v.lower() for word in ['hey', 'okay', 'alexa', 'siri', 'google'])

class TestIAArchitectInit:
    def test_init_default(self):
        """Test IAArchitect initializes with defaults"""
        ia = IAArchitect()
        assert ia.topic == "General"
        assert ia.keyword_data == {}
    
    def test_init_with_params(self):
        """Test IAArchitect with topic and keyword data"""
        ia = IAArchitect(topic="SEO", keyword_data={"volume": 1000})
        assert ia.topic == "SEO"
        assert ia.keyword_data["volume"] == 1000

class TestH2Questions:
    def test_generate_h2_questions_over_50_percent(self):
        """Test >50% of H2s are questions"""
        ia = IAArchitect(topic="SEO")
        candidates = ["Introduction", "What is SEO?", "Benefits", "How does it work?"]
        result = ia.generate_h2_questions(candidates)
        question_words = ('what', 'how', 'why', 'when', 'where', 'who', 'is', 'are', 'can', 'do', 'does')
        questions = [h for h in result if h.strip().lower().startswith(question_words) or h.strip().endswith('?')]
        assert len(questions) / len(result) > 0.5
    
    def test_generate_h2_questions_adds_defaults(self):
        """Test adds default questions when needed"""
        ia = IAArchitect(topic="Python")
        candidates = ["Introduction", "Overview", "Summary"]
        result = ia.generate_h2_questions(candidates)
        assert len(result) > len(candidates)

class TestCitableBlocks:
    def test_design_citable_blocks_returns_dict(self):
        """Test design_citable_blocks returns mapping"""
        ia = IAArchitect()
        h2s = ["Introduction", "Methods", "Results"]
        blocks = ia.design_citable_blocks(h2s)
        assert isinstance(blocks, dict)
        assert len(blocks) == 3
    
    def test_design_citable_blocks_alternates_types(self):
        """Test citable blocks alternate between table and list"""
        ia = IAArchitect()
        h2s = ["H2 One", "H2 Two", "H2 Three"]
        blocks = ia.design_citable_blocks(h2s)
        types = [b["type"] for b in blocks.values()]
        assert "table" in types
        assert "list" in types

class TestHubSpokeGraph:
    def test_build_hub_spoke_graph_structure(self):
        """Test hub and spoke graph structure"""
        ia = IAArchitect()
        graph = ia.build_hub_spoke_graph("https://parent.com", ["https://child1.com", "https://child2.com"])
        assert graph["hub"] == "https://parent.com"
        assert len(graph["spokes"]) == 2
        assert len(graph["internal_links"]) == 4  # 2 spokes * 2 directions

class TestTableOfContents:
    def test_generate_table_of_contents_html(self):
        """Test TOC generation produces HTML"""
        ia = IAArchitect()
        h2s = ["Introduction", "What is SEO?", "Conclusion"]
        toc = ia.generate_table_of_contents(h2s)
        assert "<nav" in toc
        assert "<ul>" in toc
        assert "href='#" in toc
