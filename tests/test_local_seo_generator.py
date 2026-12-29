import pytest
from src.local_seo_generator import LocalSEOGenerator, LocalEntity, LocationPage

class TestLocalSEOGenerator:
    def test_init(self):
        gen = LocalSEOGenerator({'name': 'Test Biz', 'type': 'plumbing'}, ['New York'])
        assert gen.business_name == 'Test Biz'
    
    def test_audit_local_entities(self):
        gen = LocalSEOGenerator({'name': 'Test', 'type': 'hvac', 'services': ['repair', 'install']}, ['NYC'])
        result = gen.audit_local_entities()
        assert result['total_entities'] > 0
    
    def test_analyze_entity_gaps(self):
        gen = LocalSEOGenerator({'name': 'Test', 'type': 'hvac'}, ['NYC'])
        gen.audit_local_entities()
        gaps = gen.analyze_entity_gaps(['existing-page'])
        assert isinstance(gaps, list)
    
    def test_create_location_pages(self):
        gen = LocalSEOGenerator({'name': 'Test', 'type': 'hvac'}, ['NYC', 'LA'])
        pages = gen.create_location_pages(['NYC'], ['repair'], max_pages=5)
        assert len(pages) <= 5
        assert pages[0].title != ''
    
    def test_generate_local_schema(self):
        gen = LocalSEOGenerator({'name': 'Test', 'type': 'hvac'}, ['NYC'])
        schema = gen.generate_local_schema('NYC', 'repair')
        assert schema['@type'] == 'LocalBusiness'
