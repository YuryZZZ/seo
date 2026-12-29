"""Tests for batch schema generation."""

import sys
import os

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), '..', 'src')))

from schema_generator import SchemaGenerator

class TestBatchSchemaGenerator:
    
    def test_batch_generate_schemas(self):
        batch = [
            {
                "schema_type": "Article",
                "data": {"title": "Test Article", "author": "John"}
            },
            {
                "schema_type": "FAQPage",
                "data": [{"question": "Q1?", "answer": "A1"}]
            },
            {
                "schema_type": "UnknownType",
                "data": {"customProp": "Value"}
            }
        ]
        
        results = SchemaGenerator.batch_generate_schemas(batch)
        
        assert len(results) == 3
        
        # Article schema
        assert results[0]["@type"] == "Article"
        assert results[0]["headline"] == "Test Article"
        assert results[0]["author"]["name"] == "John"
        
        # FAQ schema
        assert results[1]["@type"] == "FAQPage"
        assert len(results[1]["mainEntity"]) == 1
        assert results[1]["mainEntity"][0]["name"] == "Q1?"
        
        # Fallback schema
        assert results[2]["@type"] == "UnknownType"
        assert results[2]["customProp"] == "Value"
