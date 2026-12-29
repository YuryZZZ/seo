import pytest
from src.geo_researcher import GEOResearcher

class TestGEOResearcher:
    def test_fetch_serp_snapshot(self):
        researcher = GEOResearcher()
        result = researcher.fetch_serp_snapshot('test query', num_results=2)
        assert isinstance(result, list)
        assert len(result) == 2
        assert result[0]['rank'] == 1
        assert 'test query' in result[0]['title'].lower()
        assert 'url' in result[0]
        assert 'snippet' in result[0]

    def test_extract_paa_questions(self):
        researcher = GEOResearcher()
        
        result = researcher.extract_paa_questions('test query')
        
        assert isinstance(result, list)
        assert len(result) == 4
        assert all('?' in q for q in result)
        assert result[0] == 'How does test query work?'
        assert result[1] == 'What are the main benefits of test query?'

    def test_fetch_serp_snapshot_empty_query(self):
        researcher = GEOResearcher()
        result = researcher.fetch_serp_snapshot('', num_results=1)
        assert isinstance(result, list)
        assert len(result) == 1
        assert 'url' in result[0]
