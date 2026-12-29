"""Citation management for E-E-A-T signal enhancement."""
from dataclasses import dataclass, field
from typing import Dict, List, Any, Optional
import re
import random
from datetime import datetime


@dataclass
class Source:
    """Represents a citation source."""
    title: str
    url: str
    publisher: str
    publish_date: Optional[str] = None
    authors: List[str] = field(default_factory=list)
    source_type: str = "web"  # web, academic, government, industry_report
    credibility_score: int = 50  # 0-100
    
    def to_citation(self, style: str = "inline") -> str:
        """Format source as citation.
        
        Args:
            style: Citation style (inline, footnote, apa, mla).
            
        Returns:
            Formatted citation string.
        """
        if style == "inline":
            return f'({self.publisher}, {self._get_year()})'
        elif style == "footnote":
            return f'[{self.title}]({self.url})'
        elif style == "apa":
            authors_str = ", ".join(self.authors) if self.authors else self.publisher
            return f'{authors_str} ({self._get_year()}). {self.title}. {self.publisher}.'
        elif style == "mla":
            authors_str = ", ".join(self.authors) if self.authors else self.publisher
            return f'"{self.title}." {self.publisher}, {self._get_year()}.'
        return f'({self.publisher})'
    
    def _get_year(self) -> str:
        """Extract year from publish date or return current year."""
        if self.publish_date:
            match = re.search(r'\d{4}', self.publish_date)
            if match:
                return match.group()
        return str(datetime.now().year)
    
    def to_reference(self) -> str:
        """Format source as reference list entry.
        
        Returns:
            Reference list entry string.
        """
        authors_str = ", ".join(self.authors) if self.authors else self.publisher
        year = self._get_year()
        return f'- {authors_str} ({year}). "{self.title}." {self.publisher}. [{self.url}]({self.url})'


class CitationManager:
    """Manages citations for E-E-A-T signal enhancement."""
    
    # Priority source types for credibility
    SOURCE_PRIORITY = {
        "academic": 100,
        "government": 95,
        "industry_report": 85,
        "web": 70,
    }
    
    def __init__(
        self, 
        min_sources: int = 3, 
        max_sources: int = 8,
        citation_style: str = "inline"
    ):
        """Initialize CitationManager.
        
        Args:
            min_sources: Minimum number of sources to include.
            max_sources: Maximum number of sources to include.
            citation_style: Default citation style to use.
        """
        self.min_sources = min_sources
        self.max_sources = max_sources
        self.citation_style = citation_style
        self._sources: List[Source] = []
        self._citation_counter = 0
        
    def add_source(self, source: Source) -> None:
        """Add a source to the citation manager.
        
        Args:
            source: Source object to add.
        """
        self._sources.append(source)
        
    def add_sources(self, sources: List[Dict[str, Any]]) -> None:
        """Add multiple sources from dictionaries.
        
        Args:
            sources: List of source dictionaries.
        """
        for src_dict in sources:
            source = Source(
                title=src_dict.get("title", ""),
                url=src_dict.get("url", ""),
                publisher=src_dict.get("publisher", ""),
                publish_date=src_dict.get("publish_date"),
                authors=src_dict.get("authors", []),
                source_type=src_dict.get("source_type", "web"),
                credibility_score=src_dict.get("credibility_score", 50)
            )
            self.add_source(source)
    
    def get_sorted_sources(self) -> List[Source]:
        """Get sources sorted by credibility.
        
        Returns:
            List of sources sorted by credibility score and type priority.
        """
        def sort_key(source: Source) -> tuple:
            type_priority = self.SOURCE_PRIORITY.get(source.source_type, 50)
            return (-type_priority, -source.credibility_score)
        
        return sorted(self._sources, key=sort_key)
    
    def insert_citations(self, content: str, sources: List[Dict]) -> str:
        """Insert citations into content.
        
        Args:
            content: The content to add citations to.
            sources: List of source dictionaries.
            
        Returns:
            Content with citations inserted.
        """
        self.add_sources(sources)
        
        # Get top sources up to max_sources
        sorted_sources = self.get_sorted_sources()[:self.max_sources]
        
        if not sorted_sources:
            return content
        
        # Split content into paragraphs
        paragraphs = content.split("\n\n")
        
        # Determine citation placement points
        citation_points = self._find_citation_points(paragraphs, len(sorted_sources))
        
        # Insert citations
        result_paragraphs = paragraphs.copy()
        for i, source in enumerate(sorted_sources):
            if i < len(citation_points):
                point_idx = citation_points[i]
                citation = source.to_citation(self.citation_style)
                result_paragraphs[point_idx] += f" {citation}"
        
        return "\n\n".join(result_paragraphs)
    
    def _find_citation_points(self, paragraphs: List[str], num_citations: int) -> List[int]:
        """Find appropriate points to insert citations.
        
        Args:
            paragraphs: List of content paragraphs.
            num_citations: Number of citations to place.
            
        Returns:
            List of paragraph indices for citation placement.
        """
        if not paragraphs:
            return []
            
        # Skip intro and conclusion, focus on body paragraphs
        body_start = min(1, len(paragraphs) - 1)
        body_end = max(1, len(paragraphs) - 2)
        
        body_indices = list(range(body_start, body_end + 1))
        
        if len(body_indices) <= num_citations:
            return body_indices
        
        # Distribute citations evenly through body
        step = len(body_indices) / num_citations
        return [body_indices[int(i * step)] for i in range(num_citations)]
    
    def generate_reference_section(self, sources: List[Dict]) -> str:
        """Generate a reference section from sources.
        
        Args:
            sources: List of source dictionaries.
            
        Returns:
            Formatted reference section string.
        """
        if not self._sources and sources:
            self.add_sources(sources)
            
        sorted_sources = self.get_sorted_sources()[:self.max_sources]
        
        if not sorted_sources:
            return ""
        
        references = ["## References", ""]
        references.extend([source.to_reference() for source in sorted_sources])
        
        return "\n".join(references)
    
    def calculate_source_diversity_score(self) -> float:
        """Calculate diversity score based on source types.
        
        Returns:
            Diversity score from 0-100.
        """
        if not self._sources:
            return 0.0
            
        type_counts: Dict[str, int] = {}
        for source in self._sources:
            type_counts[source.source_type] = type_counts.get(source.source_type, 0) + 1
        
        # More diverse = better score
        num_types = len(type_counts)
        diversity_score = min(100, num_types * 25)  # Max at 4 types
        
        # Bonus for high-priority sources
        if "academic" in type_counts:
            diversity_score += 10
        if "government" in type_counts:
            diversity_score += 10
            
        return min(100, diversity_score)
    
    def get_citation_count(self) -> int:
        """Get current number of sources.
        
        Returns:
            Number of sources in the manager.
        """
        return len(self._sources)
    
    def meets_minimum_sources(self) -> bool:
        """Check if minimum source requirement is met.
        
        Returns:
            True if sources meet minimum requirement.
        """
        return len(self._sources) >= self.min_sources
    
    def clear_sources(self) -> None:
        """Clear all sources from the manager."""
        self._sources = []
        self._citation_counter = 0
