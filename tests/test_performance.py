import pytest
from src.row_payload import RowPayloadTemplate
from src.master_copywriter import MasterCopywriter
from src.schema_engineer import SchemaEngineer
from src.ia_architect import IAArchitect

def test_benchmark_row_payload():
    data = {
        'post_id': '1', 
        'post_title': 'Test', 
        'post_content': 'Content' * 100,
        'post_excerpt': 'Excerpt',
        'seo_title': 'SEO Title',
        'meta_description': 'Meta Description',
        'focus_keyword': 'Keyword',
        'canonical_url': 'https://example.com',
        'url_slug': 'test',
        'schema_type': 'Article',
        'schema_markup': '{}'
    }
    # RowPayloadTemplate might require specific fields based on its dataclass definition
    # Using a subset of the 80 core columns mentioned in context
    result = RowPayloadTemplate(**data)
    assert result is not None

def test_benchmark_bluf_paragraph():
    mc = MasterCopywriter()
    # Mocking or using simple strings for benchmark
    result = mc.generate_bluf_paragraph('Test topic', ['Q1', 'Q2'])
    assert result

def test_benchmark_faq_schema():
    se = SchemaEngineer()
    questions = [('Q1', 'A1'), ('Q2', 'A2')]
    result = se.compile_faq_schema(questions, 'https://example.com')
    assert result

def test_benchmark_h2_questions():
    ia = IAArchitect()
    result = ia.generate_h2_questions('Test topic', ['sub1', 'sub2'])
    assert len(result) > 0
