"""Test suite for SchemaEngineer."""

import pytest
from unittest.mock import Mock, patch
import json
from schema_engineer import SchemaEngineer

class TestSchemaEngineer:
    """Test cases for SchemaEngineer."""
    
    def setup_method(self):
        """Set up test fixtures."""
        self.engineer = SchemaEngineer()
    
    def test_generate_article_schema(self):
        """Test Article schema generation."""
        article_data = {
            'headline': 'Test Article',
            'author': 'Test Author',
            'date_published': '2024-01-01',
            'date_modified': '2024-01-02',
            'article_body': 'Test content'
        }
        
        schema = self.engineer.generate_article_schema(article_data)
        
        assert isinstance(schema, dict)
        assert schema['@type'] == 'Article'
        assert schema['headline'] == 'Test Article'
        assert schema['author']['@type'] == 'Person'
        assert schema['author']['name'] == 'Test Author'
    
    def test_generate_faq_schema(self):
        """Test FAQPage schema generation."""
        questions = [
            {'question': 'What is test?', 'answer': 'Test is a test.'},
            {'question': 'How to test?', 'answer': 'Test by testing.'}
        ]
        
        schema = self.engineer.generate_faq_schema(questions)
        
        assert schema['@type'] == 'FAQPage'
        assert 'mainEntity' in schema
        assert len(schema['mainEntity']) == 2
        assert schema['mainEntity'][0]['@type'] == 'Question'
        assert schema['mainEntity'][0]['name'] == 'What is test?'
    
    def test_dom_validation(self):
        """Test DOM validation functionality."""
        # Mock DOM content
        dom_content = {
            'headlines': ['Test Headline'],
            'authors': ['Test Author'],
            'dates': ['2024-01-01']
        }
        
        schema = {
            '@type': 'Article',
            'headline': 'Test Headline',
            'author': {'@type': 'Person', 'name': 'Test Author'}
        }
        
        # Test validation
        is_valid = self.engineer.validate_schema_against_dom(schema, dom_content)
        
        # Should be valid when schema matches DOM
        assert is_valid is True
    
    def test_schema_types(self):
        """Test all supported schema types."""
        supported_types = self.engineer.get_supported_schema_types()
        
        expected_types = [
            'Article', 'FAQPage', 'HowTo', 'Person',
            'BreadcrumbList', 'VideoObject', 'Organization'
        ]
        
        for schema_type in expected_types:
            assert schema_type in supported_types
    
    def test_json_ld_output(self):
        """Test JSON-LD output format."""
        article_data = {
            'headline': 'Test',
            'author': 'Author'
        }
        
        schema = self.engineer.generate_article_schema(article_data)
        json_ld = self.engineer.to_json_ld(schema)
        
        # Should be valid JSON
        parsed = json.loads(json_ld)
        assert parsed['@context'] == 'https://schema.org'
        assert parsed['@type'] == 'Article'

if __name__ == "__main__":
    pytest.main([__file__])
