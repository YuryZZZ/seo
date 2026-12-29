"""
Tests for template_parser module
"""
import pytest
import csv
from pathlib import Path
from src.template_parser import TemplateParser, parse_template, validate_template
from src.row_payload import RowPayload


def test_parser_initialization():
    """Test TemplateParser initialization"""
    csv_path = "data/seo_geo_template.csv"
    parser = TemplateParser(csv_path)
    assert parser.csv_path.exists()
    assert len(parser.field_names) > 0


def test_parse_template_basic():
    """Test basic template parsing"""
    csv_path = "data/seo_geo_template.csv"
    rows = parse_template(csv_path)
    assert isinstance(rows, list)
    assert len(rows) > 0
    assert all(isinstance(row, RowPayload) for row in rows)


def test_parse_stream():
    """Test streaming parser"""
    csv_path = "data/seo_geo_template.csv"
    parser = TemplateParser(csv_path)
    
    count = 0
    for payload in parser.parse_stream():
        assert isinstance(payload, RowPayload)
        count += 1
    
    assert count > 0


def test_validate_template():
    """Test template validation"""
    csv_path = "data/seo_geo_template.csv"
    results = validate_template(csv_path)
    
    assert 'valid' in results
    assert 'total_rows' in results
    assert 'errors' in results
    assert 'warnings' in results
    assert results['total_rows'] > 0


def test_get_stats():
    """Test template statistics"""
    csv_path = "data/seo_geo_template.csv"
    parser = TemplateParser(csv_path)
    stats = parser.get_stats()
    
    assert 'total_rows' in stats
    assert 'has_geo_data' in stats
    assert 'has_schema' in stats
    assert stats['total_rows'] > 0


def test_field_type_conversion():
    """Test that fields are converted to correct types"""
    csv_path = "data/seo_geo_template.csv"
    parser = TemplateParser(csv_path)
    
    for payload in parser.parse_stream():
        # Check integer fields
        if payload.post_id is not None:
            assert isinstance(payload.post_id, int)
        if payload.word_count_target is not None:
            assert isinstance(payload.word_count_target, int)
        
        # Check boolean fields
        if payload.is_cornerstone is not None:
            assert isinstance(payload.is_cornerstone, bool)
        
        # Check list fields
        if payload.target_cities is not None:
            assert isinstance(payload.target_cities, list)
        
        break  # Test first row only


def test_invalid_csv_path():
    """Test error handling for invalid CSV path"""
    with pytest.raises(FileNotFoundError):
        TemplateParser("nonexistent.csv")


def test_slug_validation():
    """Test URL slug validation"""
    parser = TemplateParser("data/seo_geo_template.csv")
    
    assert parser._is_valid_slug("valid-slug")
    assert parser._is_valid_slug("another-valid-slug-123")
    assert not parser._is_valid_slug("Invalid Slug")
    assert not parser._is_valid_slug("invalid_slug")
    assert not parser._is_valid_slug("-invalid")
    assert not parser._is_valid_slug("invalid-")


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
