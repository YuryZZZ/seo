import pytest
import json
from src.master_copywriter import MasterCopywriter
from src.schema_engineer import SchemaEngineer


class TestMasterCopywriterInit:
    def test_init_no_llm_client(self):
        """Test MasterCopywriter initializes without LLM client"""
        writer = MasterCopywriter()
        assert writer.llm_client is None
    
    def test_init_with_llm_client(self):
        """Test MasterCopywriter stores LLM client"""
        mock_client = type('MockClient', (), {'generate': lambda s, p, max_tokens: 'test'})()
        writer = MasterCopywriter(llm_client=mock_client)
        assert writer.llm_client is not None


class TestAITellDetection:
    def test_detect_ai_tells_finds_banned_words(self):
        """Test detect_ai_tells finds banned AI words"""
        writer = MasterCopywriter()
        text = "Let's delve into the tapestry of SEO and unlock its potential."
        tells = writer.detect_ai_tells(text)
        assert "delve" in tells
        assert "tapestry" in tells
        assert "unlock" in tells
    
    def test_detect_ai_tells_empty_for_clean_text(self):
        """Test detect_ai_tells returns empty list for clean text"""
        writer = MasterCopywriter()
        text = "This is normal content without AI tells."
        tells = writer.detect_ai_tells(text)
        assert tells == []
    
    def test_detect_ai_tells_case_insensitive(self):
        """Test detect_ai_tells is case insensitive"""
        writer = MasterCopywriter()
        text = "DELVE into the REALM of SEO."
        tells = writer.detect_ai_tells(text)
        assert "delve" in tells
        assert "realm" in tells


class TestBLUFGeneration:
    def test_generate_bluf_paragraph_returns_string(self):
        """Test generate_bluf_paragraph returns string"""
        writer = MasterCopywriter()
        result = writer.generate_bluf_paragraph("SEO", "Context about SEO")
        assert isinstance(result, str)
    
    def test_generate_bluf_paragraph_with_mock_client(self):
        """Test BLUF with mock LLM client"""
        mock_client = type('MockClient', (), {'generate': lambda s, p, max_tokens: 'This is a short BLUF answer.'})()
        writer = MasterCopywriter(llm_client=mock_client)
        result = writer.generate_bluf_paragraph("Test", "Context")
        assert "BLUF" in result or "short" in result.lower()


class TestSnippetBait:
    def test_create_snippet_bait_blocks_returns_list(self):
        """Test create_snippet_bait_blocks returns list of dicts"""
        writer = MasterCopywriter()
        qa = {"What is SEO?": "SEO context"}
        blocks = writer.create_snippet_bait_blocks(qa)
        assert isinstance(blocks, list)
        assert len(blocks) == 1
        assert 'question' in blocks[0]
        assert 'answer' in blocks[0]


class TestMarkdownTable:
    def test_generate_markdown_tables_creates_header(self):
        """Test markdown table creates header row"""
        writer = MasterCopywriter()
        table = writer.generate_markdown_tables(['A', 'B'], [['1', '2']])
        assert '| A | B |' in table
        assert '|---|---|' in table
    
    def test_generate_markdown_tables_empty_returns_empty(self):
        """Test empty table returns empty string"""
        writer = MasterCopywriter()
        table = writer.generate_markdown_tables([], [])
        assert table == ""


class TestBulletedLists:
    def test_create_bulleted_lists_unordered(self):
        """Test unordered list creation"""
        writer = MasterCopywriter()
        result = writer.create_bulleted_lists(['Item 1', 'Item 2'], ordered=False)
        assert '- Item 1' in result
        assert '- Item 2' in result
    
    def test_create_bulleted_lists_ordered(self):
        """Test ordered list creation"""
        writer = MasterCopywriter()
        result = writer.create_bulleted_lists(['First', 'Second'], ordered=True)
        assert '1. First' in result
        assert '2. Second' in result


class TestMetaDescription:
    def test_generate_meta_description_truncates_long(self):
        """Test meta description truncates to 160 chars"""
        writer = MasterCopywriter()
        result = writer.generate_meta_description("Test", "keyword")
        assert len(result) <= 163  # 160 + "..."


class TestSchemaEngineerInit:
    def test_init_stores_dom_and_url(self):
        """Test SchemaEngineer stores DOM content and URL"""
        dom = '<html><body><h1>Test</h1></body></html>'
        engineer = SchemaEngineer(dom, "https://example.com/page")
        assert engineer.url == "https://example.com/page"
        assert engineer.soup is not None
    
    def test_extract_base_url(self):
        """Test base URL extraction"""
        dom = '<html></html>'
        engineer = SchemaEngineer(dom, "https://example.com/page/sub")
        assert engineer.base_url == "https://example.com"


class TestArticleSchema:
    def test_compile_article_schema_returns_dict(self):
        """Test compile_article_schema returns schema dict"""
        dom = '<html><body><h1>Test Article</h1><p>By John Doe</p></body></html>'
        engineer = SchemaEngineer(dom, "https://example.com/article")
        schema = engineer.compile_article_schema(
            headline="Test Article",
            image_urls=["https://example.com/img.jpg"],
            date_published="2024-01-01T00:00:00Z",
            date_modified="2024-01-02T00:00:00Z",
            author_name="John Doe",
            publisher_name="Example Corp",
            publisher_logo_url="https://example.com/logo.jpg"
        )
        assert schema is not None
        assert schema["@type"] == "Article"
        assert schema["headline"] == "Test Article"
    
    def test_compile_article_schema_none_if_not_in_dom(self):
        """Test returns None if headline not in DOM"""
        dom = '<html><body><p>No headline here</p></body></html>'
        engineer = SchemaEngineer(dom, "https://example.com")
        schema = engineer.compile_article_schema(
            headline="Missing Headline",
            image_urls=[],
            date_published="2024-01-01",
            date_modified="2024-01-01",
            author_name="John",
            publisher_name="Corp",
            publisher_logo_url=""
        )
        assert schema is None


class TestFAQSchema:
    def test_compile_faq_schema_returns_valid(self):
        """Test compile_faq_schema returns valid schema"""
        dom = '<html><body><h2>What is SEO?</h2><p>SEO is optimization.</p></body></html>'
        engineer = SchemaEngineer(dom, "https://example.com")
        qa = [{"question": "What is SEO?", "answer": "SEO is optimization."}]
        schema = engineer.compile_faq_schema(qa)
        assert schema is not None
        assert schema["@type"] == "FAQPage"
        assert len(schema["mainEntity"]) == 1
    
    def test_compile_faq_schema_skips_invisible(self):
        """Test FAQ schema skips Q/A not in DOM"""
        dom = '<html><body><h2>Visible</h2><p>Content</p></body></html>'
        engineer = SchemaEngineer(dom, "https://example.com")
        qa = [{"question": "Invisible Q?", "answer": "Invisible A."}]
        schema = engineer.compile_faq_schema(qa)
        assert schema is None


class TestHowToSchema:
    def test_compile_howto_schema_returns_valid(self):
        """Test compile_howto_schema returns valid schema"""
        dom = '<html><body><h1>How to SEO</h1><p>Step 1: Research. Step 2: Optimize.</p></body></html>'
        engineer = SchemaEngineer(dom, "https://example.com")
        steps = [{"name": "Step 1", "text": "Step 1: Research."}, {"name": "Step 2", "text": "Step 2: Optimize."}]
        schema = engineer.compile_howto_schema("How to SEO", "Guide", steps)
        assert schema is not None
        assert schema["@type"] == "HowTo"
        assert len(schema["step"]) == 2


class TestSchemaValidation:
    def test_validate_schema_dom_match_true(self):
        """Test DOM validation passes for visible content"""
        dom = '<html><body><h1>Test Content</h1></body></html>'
        engineer = SchemaEngineer(dom, "https://example.com")
        schema = {"@type": "Article", "headline": "Test Content"}
        assert engineer.validate_schema_dom_match(schema) == True
    
    def test_validate_schema_dom_match_false(self):
        """Test DOM validation fails for invisible content"""
        dom = '<html><body><h1>Different</h1></body></html>'
        engineer = SchemaEngineer(dom, "https://example.com")
        schema = {"@type": "Article", "headline": "Not In DOM At All XYZ123"}
        assert engineer.validate_schema_dom_match(schema) == False


class TestRichResultsValidation:
    def test_validate_rich_results_checks_context(self):
        """Test rich results validation checks @context"""
        dom = '<html><body><h1>Test</h1></body></html>'
        engineer = SchemaEngineer(dom, "https://example.com")
        schemas = [{"@type": "Article", "headline": "Test"}]
        result = engineer.validate_rich_results(schemas)
        assert "@context" in str(result["errors"])
    
    def test_validate_rich_results_passes_valid_schemas(self):
        """Test validation passes for valid schemas"""
        dom = '<html><body><h1>Test Headline</h1></body></html>'
        engineer = SchemaEngineer(dom, "https://example.com")
        schemas = [{"@context": "https://schema.org", "@type": "Article", "headline": "Test Headline"}]
        result = engineer.validate_rich_results(schemas)
        assert result["valid"] == True
