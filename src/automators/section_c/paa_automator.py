"""
People Also Ask (PAA) Extraction Automator (C2)
Extracts and categorizes PAA questions with opportunity scoring.
"""
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Any
from datetime import datetime
import re

from ..base_automator import BaseAutomator


@dataclass
class PAAQuestion:
    """Represents a single PAA question with analysis."""
    question: str
    answer: str = ""
    source_url: str = ""
    category: str = "general"
    word_count: int = 0
    has_list_format: bool = False
    has_table_format: bool = False
    opportunity_score: float = 0.0
    
    def analyze(self):
        """Analyze the question and answer for characteristics."""
        self.word_count = len(self.answer.split())
        self.has_list_format = bool(re.search(r'\d+\.\s|\•\s|\-\s', self.answer))
        self.has_table_format = '|' in self.answer or '\t' in self.answer
        self._calculate_opportunity()
    
    def _calculate_opportunity(self):
        """Calculate opportunity score (0-100)."""
        score = 50.0  # Base score
        
        # Longer answers indicate more complex questions
        if self.word_count > 100:
            score += 15
        elif self.word_count < 30:
            score -= 10
        
        # List/table formats are featured snippet opportunities
        if self.has_list_format:
            score += 20
        if self.has_table_format:
            score += 20
        
        # Questions with question words indicate informational intent
        question_starters = ['what', 'how', 'why', 'when', 'where', 'who', 'which']
        if any(self.question.lower().startswith(w) for w in question_starters):
            score += 10
        
        self.opportunity_score = min(100, max(0, score))


@dataclass
class PAAExtraction:
    """Complete PAA extraction result."""
    keyword: str
    timestamp: str = field(default_factory=lambda: datetime.now().isoformat())
    questions: List[PAAQuestion] = field(default_factory=list)
    categories: Dict[str, int] = field(default_factory=dict)
    
    def to_dict(self) -> Dict[str, Any]:
        return {
            "keyword": self.keyword,
            "timestamp": self.timestamp,
            "questions": [
                {
                    "question": q.question,
                    "answer": q.answer,
                    "source_url": q.source_url,
                    "category": q.category,
                    "word_count": q.word_count,
                    "has_list_format": q.has_list_format,
                    "has_table_format": q.has_table_format,
                    "opportunity_score": q.opportunity_score
                }
                for q in self.questions
            ],
            "categories": self.categories,
            "total_questions": len(self.questions),
            "avg_opportunity_score": sum(q.opportunity_score for q in self.questions) / len(self.questions) if self.questions else 0
        }


class PAAExtractionAutomator(BaseAutomator):
    """
    Automator C2: Extracts and analyzes PAA questions.
    
    Maps to field: paa_extraction
    """
    
    # Question categories
    CATEGORIES = {
        "definition": ["what is", "what are", "define", "meaning of"],
        "how_to": ["how to", "how do", "how can", "steps to"],
        "comparison": ["vs", "versus", "difference between", "compare", "better"],
        "why": ["why", "why does", "why is", "reason"],
        "when": ["when", "what time", "date", "schedule"],
        "where": ["where", "location", "place", "address"],
        "who": ["who", "person", "company", "author"],
        "cost": ["how much", "price", "cost", "fee", "charge"],
        "list": ["best", "top", "list of", "examples of"],
        "problem": ["fix", "solve", "error", "issue", "problem", "not working"]
    }
    
    def run(self, keyword: str, paa_questions: Optional[List[Dict[str, str]]] = None) -> Dict[str, Any]:
        """
        Process PAA questions and return structured extraction.
        
        Args:
            keyword: The search keyword
            paa_questions: Raw PAA questions data
            
        Returns:
            Dictionary with questions, categories, and opportunity_score
        """
        self.log_start("C2", f"PAA Extraction for: {keyword}")
        
        try:
            if paa_questions is None:
                paa_questions = self._fetch_paa_data(keyword)
            
            extraction = self._process_questions(keyword, paa_questions)
            
            result = {
                "questions": [self._question_to_dict(q) for q in extraction.questions],
                "categories": extraction.categories,
                "opportunity_score": extraction.to_dict()["avg_opportunity_score"],
                "total_questions": len(extraction.questions),
                "high_opportunity_questions": [
                    self._question_to_dict(q) for q in extraction.questions 
                    if q.opportunity_score >= 70
                ],
                "success": True,
                "timestamp": extraction.timestamp
            }
            
            self.log_complete("C2", f"Extracted {len(extraction.questions)} questions")
            return result
            
        except Exception as e:
            self.logger.error(f"C2 PAA Extraction failed: {e}")
            return {
                "questions": [],
                "categories": {},
                "opportunity_score": 0,
                "total_questions": 0,
                "high_opportunity_questions": [],
                "success": False,
                "error": str(e)
            }
    
    def _fetch_paa_data(self, keyword: str) -> List[Dict[str, str]]:
        """Fetch PAA data - placeholder for actual implementation."""
        return []
    
    def _process_questions(self, keyword: str, questions: List[Dict[str, str]]) -> PAAExtraction:
        """Process raw PAA questions."""
        extraction = PAAExtraction(keyword=keyword)
        
        for item in questions:
            question = PAAQuestion(
                question=item.get("question", ""),
                answer=item.get("answer", item.get("snippet", "")),
                source_url=item.get("url", item.get("source_url", ""))
            )
            question.category = self._categorize_question(question.question)
            question.analyze()
            extraction.questions.append(question)
        
        # Calculate categories
        extraction.categories = {}
        for q in extraction.questions:
            extraction.categories[q.category] = extraction.categories.get(q.category, 0) + 1
        
        return extraction
    
    def _categorize_question(self, question: str) -> str:
        """Categorize a question based on its content."""
        question_lower = question.lower()
        
        for category, patterns in self.CATEGORIES.items():
            if any(pattern in question_lower for pattern in patterns):
                return category
        
        return "general"
    
    def _question_to_dict(self, q: PAAQuestion) -> Dict[str, Any]:
        """Convert PAAQuestion to dictionary."""
        return {
            "question": q.question,
            "answer": q.answer,
            "source_url": q.source_url,
            "category": q.category,
            "word_count": q.word_count,
            "has_list_format": q.has_list_format,
            "has_table_format": q.has_table_format,
            "opportunity_score": q.opportunity_score
        }
