import pytest
from unittest.mock import Mock, patch
import sys
sys.path.insert(0, 'src')

from document_analyzer import DocumentAnalyzer, DocumentType, AnalysisResult

class TestDocumentAnalyzer:
    @pytest.fixture
    def analyzer(self):
        return DocumentAnalyzer()
    
    def test_init(self, analyzer):
        assert analyzer is not None
    
    def test_detect_type_pdf(self, analyzer):
        assert analyzer.detect_type("file.pdf") == DocumentType.PDF
    
    def test_detect_type_html(self, analyzer):
        assert analyzer.detect_type("file.html") == DocumentType.HTML
    
    def test_detect_type_docx(self, analyzer):
        assert analyzer.detect_type("file.docx") == DocumentType.DOCX
    
    def test_extract_text_html(self, analyzer):
        html = "<html><body><p>Hello World</p></body></html>"
        text = analyzer.extract_text(html, DocumentType.HTML)
        assert "Hello" in text
    
    def test_analyze_structure(self, analyzer):
        content = "# Header 1\n## Header 2\nParagraph"
        structure = analyzer.analyze_structure(content)
        assert "headers" in structure
    
    def test_extract_keywords(self, analyzer):
        text = "SEO content SEO optimization SEO strategy"
        keywords = analyzer.extract_keywords(text, top_n=3)
        assert "seo" in [k.lower() for k in keywords]
    
    def test_calculate_readability(self, analyzer):
        text = "This is simple. Short words used here."
        score = analyzer.calculate_readability(text)
        assert isinstance(score, (int, float))

class TestDocumentType:
    def test_values_exist(self):
        assert hasattr(DocumentType, 'PDF')
        assert hasattr(DocumentType, 'HTML')
        assert hasattr(DocumentType, 'DOCX')

class TestAnalysisResult:
    def test_creation(self):
        result = AnalysisResult(document_type=DocumentType.HTML, word_count=100)
        assert result.word_count == 100
