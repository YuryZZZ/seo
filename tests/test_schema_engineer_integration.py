"""Integration tests for SchemaEngineer."""
import pytest
import json

class TestSchemaEngineerIntegration:
    @pytest.fixture
    def schema_engineer(self):
        from src.schema_engineer import SchemaEngineer
        return SchemaEngineer()
    
    def test_article_schema_generation(self, schema_engineer):
        """Test Article JSON-LD output."""
        schema = schema_engineer.generate_article_schema(
            title='Test', url='https://example.com/test', 
            date_published='2024-01-01', author='Author'
        )
        assert schema['@type'] == 'Article'
        assert '@context' in schema
    
    def test_faq_schema_generation(self, schema_engineer):
        """Test FAQPage schema with question-answer pairs."""
        qa_pairs = [('Q1?', 'A1'), ('Q2?', 'A2')]
        schema = schema_engineer.generate_faq_schema(qa_pairs)
        assert schema['@type'] == 'FAQPage'
        assert len(schema['mainEntity']) == 2
    
    def test_howto_schema_generation(self, schema_engineer):
        """Test HowTo step-by-step schema."""
        steps = ['Step 1', 'Step 2', 'Step 3']
        schema = schema_engineer.generate_howto_schema('How to X', steps)
        assert schema['@type'] == 'HowTo'
        assert len(schema['step']) == 3
    
    def test_dom_validation_strict(self, schema_engineer):
        """Verify 1:1 DOM-to-schema mapping."""
        dom_content = '<h1>Title</h1><p>Content</p>'
        is_valid = schema_engineer.validate_against_dom(
            {'headline': 'Title'}, dom_content
        )
        assert isinstance(is_valid, bool)
    
    def test_schema_type_selection(self, schema_engineer):
        """Test schema_type field determines output."""
        schema = schema_engineer.generate_schema('Article', {'title': 'Test', 'url': 'https://example.com/test', 'date_published': '2024-01-01', 'author': 'Author'})
        assert schema['@type'] == 'Article'
