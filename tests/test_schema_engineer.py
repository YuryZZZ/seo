import pytest
import json
from schema_engineer import SchemaEngineer

class TestSchemaEngineer:
    def test_generate_article_schema(self):
        engineer = SchemaEngineer()
        dom_content = '<article><h1>Title</h1><p>Content</p></article>'
        result = engineer.generate_schema('Article', dom_content)
        schema = json.loads(result)
        assert schema['@type'] == 'Article'
        assert 'headline' in schema

    def test_validate_dom_match(self):
        engineer = SchemaEngineer()
        schema = {'@type': 'Article', 'headline': 'Test'}
        dom = '<h1>Test</h1>'
        assert engineer.validate_dom_match(schema, dom) == True

    def test_generate_faq_schema(self):
        engineer = SchemaEngineer()
        faqs = [{'q': 'Q1?', 'a': 'A1'}]
        result = engineer.generate_faq_schema(faqs)
        schema = json.loads(result)
        assert schema['@type'] == 'FAQPage'
