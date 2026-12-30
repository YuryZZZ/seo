import logging
import re
from typing import Dict, List, Optional, Any
from dataclasses import dataclass, field
from datetime import datetime, timezone
from collections import Counter
from enum import Enum

logger = logging.getLogger(__name__)


class DocumentType(str, Enum):
    PDF = "pdf"
    HTML = "html"
    DOCX = "docx"
    TXT = "txt"
    MD = "md"


@dataclass
class AnalysisResult:
    document_type: DocumentType
    word_count: int
    text: str = ""
    structure: Dict[str, Any] = field(default_factory=dict)
    keywords: List[str] = field(default_factory=list)
    readability_score: float = 0.0

@dataclass
class ExtractedEntity:
    text: str
    entity_type: str
    confidence: float
    start_pos: int
    end_pos: int

@dataclass
class CitationBlock:
    text: str
    source: str
    fact_type: str
    confidence: float
    entities: List[str] = field(default_factory=list)

@dataclass
class DocumentAnalysis:
    file_name: str
    total_words: int
    summary: str
    entities: List[ExtractedEntity]
    topics: List[str]
    citation_blocks: List[CitationBlock]
    information_gain: str
    timestamp: str = field(default_factory=lambda: datetime.now(timezone.utc).isoformat())

class DocumentAnalyzer:
    def __init__(self, api_keys: Optional[Dict[str, str]] = None):
        self.api_keys = api_keys or {}
        self.supported_formats = ['.pdf', '.txt', '.md', '.docx']
    
    def detect_type(self, filename: str) -> DocumentType:
        ext = filename.split('.')[-1].lower()
        if ext == 'pdf':
            return DocumentType.PDF
        elif ext in ('html', 'htm'):
            return DocumentType.HTML
        elif ext == 'docx':
            return DocumentType.DOCX
        elif ext == 'md':
            return DocumentType.MD
        return DocumentType.TXT

    def extract_text(self, raw_content: str, doc_type: DocumentType) -> str:
        if doc_type == DocumentType.HTML:
            return re.sub(r'<[^>]*>', '', raw_content)
        return raw_content

    def analyze_structure(self, content: str) -> Dict[str, Any]:
        headers = re.findall(r'^#+\s+(.*)$', content, re.MULTILINE)
        return {"headers": headers}

    def extract_keywords(self, text: str, top_n: int = 5) -> List[str]:
        words = re.findall(r'\b[a-zA-Z]{3,}\b', text.lower())
        stopwords = {'the', 'and', 'a', 'to', 'of', 'in', 'is', 'that', 'it', 'for', 'on', 'with', 'as', 'this', 'was', 'at', 'by', 'an', 'be', 'are'}
        filtered = [w for w in words if w not in stopwords]
        counts = Counter(filtered)
        return [w for w, c in counts.most_common(top_n)]

    def calculate_readability(self, text: str) -> float:
        words = len(text.split())
        sentences = len(re.split(r'[.!?]+', text)) or 1
        return float(words / sentences)
    
    def ingest_pdf(self, file_path: str) -> Dict[str, Any]:
        try:
            import PyPDF2
            text = ""
            with open(file_path, 'rb') as f:
                reader = PyPDF2.PdfReader(f)
                for page in reader.pages:
                    text += page.extract_text() + "\n"
            return {"status": "success", "text": text, "pages": len(reader.pages)}
        except ImportError:
            return {"status": "error", "message": "PyPDF2 not installed"}
        except Exception as e:
            return {"status": "error", "message": str(e)}
    
    def ingest_text(self, text: str) -> Dict[str, Any]:
        words = text.split()
        return {"status": "success", "text": text, "word_count": len(words)}
    
    def extract_entities(self, content: str) -> List[ExtractedEntity]:
        entities = []
        stat_pattern = r'\d+(?:\.\d+)?%|\$\d+(?:\.\d+)?[MBK]?|\d+(?:\.\d+)?\s*(?:million|billion)'
        for match in re.finditer(stat_pattern, content, re.IGNORECASE):
            entities.append(ExtractedEntity(text=match.group(), entity_type="STATISTIC", confidence=0.9, start_pos=match.start(), end_pos=match.end()))
        date_pattern = r'\b(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)[a-z]*\s+\d{1,2},?\s+\d{4}\b|\b\d{4}\b'
        for match in re.finditer(date_pattern, content):
            entities.append(ExtractedEntity(text=match.group(), entity_type="DATE", confidence=0.8, start_pos=match.start(), end_pos=match.end()))
        org_pattern = r'\b[A-Z][a-z]+(?:\s+[A-Z][a-z]+)+\b'
        for match in re.finditer(org_pattern, content):
            if len(match.group().split()) >= 2:
                entities.append(ExtractedEntity(text=match.group(), entity_type="ORGANIZATION", confidence=0.6, start_pos=match.start(), end_pos=match.end()))
        return entities
    
    def extract_topics(self, content: str) -> List[str]:
        words = re.findall(r'\b[a-zA-Z]{4,}\b', content.lower())
        stopwords = {'this', 'that', 'these', 'those', 'with', 'from', 'have', 'been', 'were', 'they', 'their', 'what', 'when', 'where', 'which', 'while', 'about', 'would', 'could', 'should', 'there', 'other', 'into', 'some', 'such', 'than', 'then', 'only', 'also', 'more', 'most'}
        words = [w for w in words if w not in stopwords]
        word_freq = Counter(words)
        return [word for word, count in word_freq.most_common(20)]
    
    def generate_citation_blocks(self, content: str, entities: List[ExtractedEntity]) -> List[CitationBlock]:
        blocks = []
        sentences = re.split(r'[.!?]+', content)
        for sentence in sentences:
            sentence = sentence.strip()
            if len(sentence) < 20 or len(sentence) > 300:
                continue
            has_stat = bool(re.search(r'\d+%|\$\d+', sentence))
            has_entity = any(e.text in sentence for e in entities)
            if has_stat or has_entity:
                fact_type = "statistic" if has_stat else "claim"
                blocks.append(CitationBlock(text=sentence, source="document", fact_type=fact_type, confidence=0.8, entities=[e.text for e in entities if e.text in sentence]))
        return blocks[:50]
    
    def synthesize_summary(self, content: str, max_words: int = 200) -> str:
        sentences = re.split(r'[.!?]+', content)
        sentences = [s.strip() for s in sentences if len(s.strip()) > 20]
        if sentences:
            summary_sentences = sentences[:3] + sentences[-2:]
            summary = '. '.join(summary_sentences[:5])
            words = summary.split()
            if len(words) > max_words:
                summary = ' '.join(words[:max_words]) + '...'
            return summary
        return ""
    
    def generate_information_gain(self, content: str, existing_serp: List[str]) -> str:
        unique_insights = []
        sentences = re.split(r'[.!?]+', content)
        for sentence in sentences:
            sentence = sentence.strip()
            if len(sentence) < 30:
                continue
            is_unique = not any(serp_term.lower() in sentence.lower() for serp_term in existing_serp[:10])
            if is_unique and (re.search(r'\d+', sentence) or 'new' in sentence.lower()):
                unique_insights.append(sentence)
        return '\n'.join(unique_insights[:5])
    
    def analyze_document(self, file_path: str = None, text: str = None) -> DocumentAnalysis:
        if file_path:
            result = self.ingest_pdf(file_path)
            if result["status"] == "error":
                raise ValueError(result["message"])
            content = result["text"]
            file_name = file_path
        elif text:
            content = text
            file_name = "raw_text"
        else:
            raise ValueError("Either file_path or text must be provided")
        entities = self.extract_entities(content)
        topics = self.extract_topics(content)
        citation_blocks = self.generate_citation_blocks(content, entities)
        summary = self.synthesize_summary(content)
        information_gain = self.generate_information_gain(content, [])
        return DocumentAnalysis(file_name=file_name, total_words=len(content.split()), summary=summary, entities=entities, topics=topics, citation_blocks=citation_blocks, information_gain=information_gain)
