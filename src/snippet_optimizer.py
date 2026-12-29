"""Featured Snippet Optimizer for SEO/GEO Framework."""
from typing import List, Dict, Any, Optional, Tuple
import re
from dataclasses import dataclass


@dataclass
class SnippetOpportunity:
    """Represents a detected snippet opportunity."""
    snippet_type: str
    confidence: float
    suggested_format: str
    content_segment: str
    optimization_tips: List[str]


class FeaturedSnippetOptimizer:
    """Optimizes content for Google featured snippets."""
    
    SNIPPET_TYPES = ['paragraph', 'list', 'table']
    
    # Word count targets for paragraph snippets
    MIN_PARAGRAPH_WORDS = 40
    MAX_PARAGRAPH_WORDS = 60
    OPTIMAL_PARAGRAPH_WORDS = 50
    
    def __init__(self):
        self.sentence_endings = re.compile(r'[.!?]+')
        self.word_pattern = re.compile(r'\b\w+\b')
    
    def optimize_for_paragraph_snippet(self, content: str, question: str) -> str:
        """
        Create a 40-60 word concise answer optimized for paragraph snippets.
        
        Args:
            content: Source content to extract answer from
            question: The question being answered
            
        Returns:
            Optimized paragraph snippet (40-60 words)
        """
        # Extract the most relevant sentence(s) from content
        sentences = self._split_into_sentences(content)
        if not sentences:
            return self._format_as_answer("", question)
        
        # Score sentences by relevance to question
        question_words = set(self.word_pattern.findall(question.lower()))
        scored_sentences = []
        
        for sentence in sentences:
            sentence_words = set(self.word_pattern.findall(sentence.lower()))
            overlap = len(question_words & sentence_words)
            scored_sentences.append((overlap, sentence))
        
        # Sort by relevance
        scored_sentences.sort(key=lambda x: x[0], reverse=True)
        
        # Build answer within word limit
        selected_sentences = []
        word_count = 0
        
        for _, sentence in scored_sentences:
            sentence_words = len(self.word_pattern.findall(sentence))
            if word_count + sentence_words <= self.MAX_PARAGRAPH_WORDS:
                selected_sentences.append(sentence)
                word_count += sentence_words
            if word_count >= self.MIN_PARAGRAPH_WORDS:
                break
        
        # If still under minimum, add more sentences
        if word_count < self.MIN_PARAGRAPH_WORDS:
            for _, sentence in scored_sentences[len(selected_sentences):]:
                sentence_words = len(self.word_pattern.findall(sentence))
                if word_count + sentence_words <= self.MAX_PARAGRAPH_WORDS:
                    selected_sentences.append(sentence)
                    word_count += sentence_words
        
        answer = " ".join(selected_sentences)
        return self._format_as_answer(answer, question)
    
    def _format_as_answer(self, answer: str, question: str) -> str:
        """Format answer to directly address the question."""
        if not answer:
            return ""
        
        # Ensure answer starts with a direct response pattern
        answer = answer.strip()
        first_letter = answer[0].upper() if answer else ""
        rest = answer[1:] if len(answer) > 1 else ""
        
        return f"{first_letter}{rest}"
    
    def optimize_for_list_snippet(self, items: List[str], list_type: str = 'ol') -> str:
        """
        Create an optimized list snippet.
        
        Args:
            items: List items to format
            list_type: 'ol' for ordered list, 'ul' for unordered
            
        Returns:
            HTML formatted list
        """
        if not items:
            return ""
        
        # Clean and optimize items
        optimized_items = []
        for item in items:
            # Remove leading numbers/bullets and trim
            cleaned = re.sub(r'^[\d\.\-\*\•]+\s*', '', str(item)).strip()
            if cleaned:
                # Keep items concise (under 10 words ideal)
                words = cleaned.split()
                if len(words) > 10:
                    cleaned = " ".join(words[:10]) + "..."
                optimized_items.append(cleaned)
        
        # Limit to 8 items max for snippet visibility
        optimized_items = optimized_items[:8]
        
        tag = "ol" if list_type == "ol" else "ul"
        
        html_items = [f"<li>{item}</li>" for item in optimized_items]
        return f"<{tag}>\n" + "\n".join(html_items) + f"\n</{tag}>"
    
    def optimize_for_table_snippet(self, data: List[Dict], headers: List[str]) -> str:
        """
        Create an optimized table snippet.
        
        Args:
            data: List of row dictionaries
            headers: Column headers
            
        Returns:
            HTML formatted table
        """
        if not data or not headers:
            return ""
        
        # Limit columns to 4 for snippet visibility
        headers = headers[:4]
        
        # Build table HTML
        header_row = "<tr>" + "".join(f"<th>{h}</th>" for h in headers) + "</tr>"
        
        rows = []
        # Limit to 5 rows for snippet visibility
        for row_data in data[:5]:
            cells = []
            for header in headers:
                value = str(row_data.get(header, ""))
                # Truncate long values
                if len(value) > 50:
                    value = value[:47] + "..."
                cells.append(f"<td>{value}</td>")
            rows.append("<tr>" + "".join(cells) + "</tr>")
        
        return f"<table>\n<thead>\n{header_row}\n</thead>\n<tbody>\n" + "\n".join(rows) + "\n</tbody>\n</table>"
    
    def detect_snippet_opportunity(self, content: str, query: str) -> Dict[str, Any]:
        """
        Analyze content to detect featured snippet opportunities.
        
        Args:
            content: Content to analyze
            query: Search query context
            
        Returns:
            Dictionary with opportunity analysis
        """
        opportunities = []
        
        # Check for paragraph opportunity
        para_opp = self._detect_paragraph_opportunity(content, query)
        if para_opp:
            opportunities.append(para_opp)
        
        # Check for list opportunity
        list_opp = self._detect_list_opportunity(content)
        if list_opp:
            opportunities.append(list_opp)
        
        # Check for table opportunity
        table_opp = self._detect_table_opportunity(content)
        if table_opp:
            opportunities.append(table_opp)
        
        # Sort by confidence
        opportunities.sort(key=lambda x: x['confidence'], reverse=True)
        
        return {
            'query': query,
            'opportunities': opportunities,
            'best_opportunity': opportunities[0] if opportunities else None,
            'recommendation': self._generate_recommendation(opportunities)
        }
    
    def _detect_paragraph_opportunity(self, content: str, query: str) -> Optional[Dict[str, Any]]:
        """Detect if content is suitable for paragraph snippet."""
        # Check for question-based queries
        question_patterns = [
            r'^(what|who|when|where|why|how|is|are|can|does|do)',
            r'\?$'
        ]
        
        is_question = any(re.search(p, query.lower()) for p in question_patterns)
        
        # Look for definition or direct answer patterns
        definition_patterns = [
            r'(\w+)\s+(is|are|means|refers to)\s+',
            r'(defined as|definition of)',
        ]
        
        has_definition = any(re.search(p, content.lower()) for p in definition_patterns)
        
        # Calculate confidence
        confidence = 0.0
        tips = []
        
        if is_question:
            confidence += 0.3
        if has_definition:
            confidence += 0.3
        
        # Check word count of first paragraph
        first_para = content.split('\n\n')[0] if '\n\n' in content else content
        word_count = len(self.word_pattern.findall(first_para))
        
        if self.MIN_PARAGRAPH_WORDS <= word_count <= self.MAX_PARAGRAPH_WORDS:
            confidence += 0.4
        elif word_count < self.MIN_PARAGRAPH_WORDS:
            tips.append(f"Increase answer length to {self.MIN_PARAGRAPH_WORDS}-{self.MAX_PARAGRAPH_WORDS} words")
            confidence += 0.1
        else:
            tips.append(f"Reduce answer length to {self.MIN_PARAGRAPH_WORDS}-{self.MAX_PARAGRAPH_WORDS} words")
            confidence += 0.2
        
        if confidence < 0.3:
            return None
        
        return {
            'snippet_type': 'paragraph',
            'confidence': min(confidence, 1.0),
            'suggested_format': 'Direct answer in 40-60 words',
            'content_segment': first_para[:200] + "..." if len(first_para) > 200 else first_para,
            'optimization_tips': tips
        }
    
    def _detect_list_opportunity(self, content: str) -> Optional[Dict[str, Any]]:
        """Detect if content is suitable for list snippet."""
        # Look for list patterns
        list_patterns = [
            r'^\s*[\d]+\.\s',  # Numbered list
            r'^\s*[\-\*\•]\s',  # Bullet list
            r'(steps|ways|tips|types|benefits|reasons)',
        ]
        
        matches = 0
        lines = content.split('\n')
        list_lines = []
        
        for line in lines:
            if re.match(r'^\s*[\d\.\-\*\•]+\s', line):
                list_lines.append(line)
                matches += 1
        
        confidence = 0.0
        tips = []
        
        if matches >= 3:
            confidence += 0.4
        if matches >= 5:
            confidence += 0.2
        
        # Check for list-related keywords
        if any(re.search(p, content.lower()) for p in list_patterns[3:]):
            confidence += 0.3
        
        if confidence < 0.3:
            return None
        
        if matches > 8:
            tips.append("Consider limiting list to 8 items for better visibility")
        
        return {
            'snippet_type': 'list',
            'confidence': min(confidence, 1.0),
            'suggested_format': 'HTML <ol> or <ul> with 3-8 items',
            'content_segment': "\n".join(list_lines[:5]),
            'optimization_tips': tips
        }
    
    def _detect_table_opportunity(self, content: str) -> Optional[Dict[str, Any]]:
        """Detect if content is suitable for table snippet."""
        # Look for table patterns
        table_indicators = [
            r'\|.*\|',  # Markdown table
            r'<table',
            r'(comparison|vs|versus|difference)',
            r'(price|cost|rating|score)',
        ]
        
        confidence = 0.0
        tips = []
        
        # Check for markdown tables
        if re.search(r'\|.*\|.*\|', content):
            confidence += 0.5
        
        # Check for comparison keywords
        if re.search(r'(comparison|vs|versus)', content.lower()):
            confidence += 0.3
        
        # Check for structured data indicators
        if re.search(r'(price|cost|rating|feature)', content.lower()):
            confidence += 0.2
        
        if confidence < 0.4:
            return None
        
        return {
            'snippet_type': 'table',
            'confidence': min(confidence, 1.0),
            'suggested_format': 'HTML <table> with headers and 3-5 rows',
            'content_segment': "Comparison or structured data detected",
            'optimization_tips': tips + ["Use clear column headers", "Keep cell content concise"]
        }
    
    def _generate_recommendation(self, opportunities: List[Dict]) -> str:
        """Generate optimization recommendation."""
        if not opportunities:
            return "No clear snippet opportunity detected. Consider restructuring content."
        
        best = opportunities[0]
        return f"Best opportunity: {best['snippet_type']} snippet (confidence: {best['confidence']:.0%}). {best['suggested_format']}"
    
    def _split_into_sentences(self, text: str) -> List[str]:
        """Split text into sentences."""
        if not text:
            return []
        
        # Split on sentence endings
        sentences = self.sentence_endings.split(text)
        # Re-add punctuation and clean
        result = []
        punct_positions = [m.end() for m in self.sentence_endings.finditer(text)]
        
        start = 0
        for end in punct_positions:
            sentence = text[start:end].strip()
            if sentence:
                result.append(sentence)
            start = end
        
        return result
