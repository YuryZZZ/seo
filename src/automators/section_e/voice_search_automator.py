"""
Voice Search Automators (E1-E3)
Optimizes content for voice search and conversational queries.
"""
import re
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional

from ..base_automator import BaseAutomator, AutomatorResult


@dataclass
class VoiceSearchOptimizationAutomator(BaseAutomator):
    """
    E1: Voice Search Optimization
    Analyzes and optimizes content for voice search queries.
    """
    name: str = "voice_search_optimization"
    description: str = "Optimizes content for voice search queries"
    
    def generate(self, content: str, context: Optional[Dict[str, Any]] = None) -> AutomatorResult:
        """Generate voice search optimized content recommendations."""
        context = context or {}
        
        # Analyze content for voice search readiness
        sentences = re.split(r'[.!?]+', content)
        avg_sentence_length = sum(len(s.split()) for s in sentences if s.strip()) / max(len([s for s in sentences if s.strip()]), 1)
        
        # Check for question patterns
        question_patterns = re.findall(r'\b(who|what|where|when|why|how|can|is|are|do|does|should|could|would)\b', content.lower())
        
        # Check for conversational phrases
        conversational_patterns = re.findall(r'\b(near me|close by|around here|open now|best|top|how do i|what is|where can i)\b', content.lower())
        
        # Calculate voice search score
        voice_score = self._calculate_voice_score(avg_sentence_length, question_patterns, conversational_patterns)
        
        # Generate recommendations
        recommendations = self._generate_recommendations(content, avg_sentence_length, question_patterns)
        
        return AutomatorResult(
            success=True,
            data={
                "voice_search_score": voice_score,
                "avg_sentence_length": round(avg_sentence_length, 1),
                "question_count": len(question_patterns),
                "conversational_phrase_count": len(conversational_patterns),
                "recommendations": recommendations,
                "optimized_content": self._optimize_for_voice(content)
            }
        )
    
    def _calculate_voice_score(self, avg_length: float, questions: List, conversational: List) -> float:
        """Calculate voice search readiness score (0-100)."""
        score = 50.0
        
        # Ideal sentence length for voice: 10-15 words
        if 10 <= avg_length <= 15:
            score += 20
        elif 8 <= avg_length <= 18:
            score += 10
        
        # Bonus for questions
        score += min(len(questions) * 2, 15)
        
        # Bonus for conversational phrases
        score += min(len(conversational) * 3, 15)
        
        return min(score, 100.0)
    
    def _generate_recommendations(self, content: str, avg_length: float, questions: List) -> List[str]:
        """Generate voice search optimization recommendations."""
        recommendations = []
        
        if avg_length > 20:
            recommendations.append("Shorten sentences to 10-15 words for better voice readability")
        if len(questions) < 3:
            recommendations.append("Add more question-based headings (Who, What, Where, When, Why, How)")
        if "near me" not in content.lower():
            recommendations.append("Include location-based phrases like 'near me' for local voice queries")
        if not re.search(r'\b(step|first|then|finally)\b', content.lower()):
            recommendations.append("Add step-by-step instructions for 'how to' voice queries")
        
        return recommendations
    
    def _optimize_for_voice(self, content: str) -> str:
        """Create voice-optimized version of content."""
        # Add question prefix if not present
        if not re.match(r'^(who|what|where|when|why|how)', content.strip().lower()):
            optimized = f"Here's what you need to know: {content[:200]}"
        else:
            optimized = content
        
        return optimized[:500]  # Voice answers should be concise
    
    def validate(self, value: Any) -> bool:
        """Validate voice search optimization data."""
        if isinstance(value, dict):
            return "voice_search_score" in value
        return False


@dataclass
class VoiceQueryAutomator(BaseAutomator):
    """
    E2: Voice Query Generator
    Generates natural voice query variations for content.
    """
    name: str = "voice_query"
    description: str = "Generates natural voice query variations"
    
    QUERY_TEMPLATES = [
        "What is {topic}?",
        "How do I {action}?",
        "Where can I find {topic}?",
        "When should I {action}?",
        "Why is {topic} important?",
        "Who provides {topic}?",
        "Can you tell me about {topic}?",
        "What are the best {topic}?",
        "How much does {topic} cost?",
        "Is {topic} available near me?"
    ]
    
    def generate(self, content: str, context: Optional[Dict[str, Any]] = None) -> AutomatorResult:
        """Generate voice query variations based on content."""
        context = context or {}
        
        # Extract topics and actions from content
        topics = self._extract_topics(content)
        actions = self._extract_actions(content)
        
        # Generate queries
        queries = []
        for topic in topics[:5]:
            for template in self.QUERY_TEMPLATES[:3]:
                if "{topic}" in template:
                    queries.append(template.format(topic=topic))
                elif "{action}" in template and actions:
                    queries.append(template.format(action=actions[0]))
        
        # Generate conversational variations
        conversational = self._generate_conversational_queries(topics, content)
        
        return AutomatorResult(
            success=True,
            data={
                "voice_queries": queries[:15],
                "conversational_queries": conversational,
                "long_tail_queries": self._generate_long_tail_queries(topics, actions),
                "total_query_count": len(queries) + len(conversational)
            }
        )
    
    def _extract_topics(self, content: str) -> List[str]:
        """Extract main topics from content."""
        # Simple noun phrase extraction
        words = re.findall(r'\b[A-Z][a-z]+\b|\b[a-z]{4,}\b', content)
        # Filter common words
        stopwords = {'this', 'that', 'with', 'from', 'have', 'been', 'were', 'they', 'their', 'would', 'could', 'should'}
        topics = [w.lower() for w in words if w.lower() not in stopwords]
        
        # Return unique topics
        seen = set()
        unique = []
        for t in topics:
            if t not in seen:
                seen.add(t)
                unique.append(t)
        return unique[:10]
    
    def _extract_actions(self, content: str) -> List[str]:
        """Extract action phrases from content."""
        actions = re.findall(r'\b(?:can|should|how to|need to|want to|try to)\s+(\w+(?:\s+\w+){0,3})', content.lower())
        return actions[:5]
    
    def _generate_conversational_queries(self, topics: List[str], content: str) -> List[str]:
        """Generate conversational query variations."""
        queries = []
        for topic in topics[:3]:
            queries.extend([
                f"Hey Google, what's the best {topic}?",
                f"Alexa, find me {topic} nearby",
                f"Siri, how do I find {topic}?",
                f"Okay Google, tell me about {topic}"
            ])
        return queries
    
    def _generate_long_tail_queries(self, topics: List[str], actions: List[str]) -> List[str]:
        """Generate long-tail voice query variations."""
        queries = []
        for topic in topics[:3]:
            queries.append(f"What is the best way to learn about {topic}")
            if actions:
                queries.append(f"How can I {actions[0]} related to {topic}")
        return queries
    
    def validate(self, value: Any) -> bool:
        """Validate voice query data."""
        if isinstance(value, dict):
            return "voice_queries" in value
        return False


@dataclass
class ConversationalKeywordAutomator(BaseAutomator):
    """
    E3: Conversational Keyword Extractor
    Extracts and generates conversational keyword patterns.
    """
    name: str = "conversational_keyword"
    description: str = "Extracts conversational keyword patterns"
    
    CONVERSATIONAL_PATTERNS = [
        r'\bhow (?:do|can|should|would) (?:i|you|we|they)\b',
        r'\bwhat (?:is|are|does|do)\b',
        r'\bwhere (?:can|do|is)\b',
        r'\bwhen (?:should|do|is)\b',
        r'\bwhy (?:is|do|does|should)\b',
        r'\bwho (?:is|are|does|can)\b',
        r'\b(?:can|could|would|should) (?:you|i|we|they)\b',
        r'\b(?:tell|show|give|find) (?:me|us)\b',
        r'\b(?:need|want|looking) (?:to|for)\b',
        r'\b(?:near|around|close to) (?:me|here)\b'
    ]
    
    def generate(self, content: str, context: Optional[Dict[str, Any]] = None) -> AutomatorResult:
        """Extract and generate conversational keywords."""
        context = context or {}
        
        # Find existing conversational patterns
        found_patterns = []
        for pattern in self.CONVERSATIONAL_PATTERNS:
            matches = re.findall(pattern + r'[^\n.!?]*', content.lower())
            found_patterns.extend(matches)
        
        # Extract natural language phrases
        nl_phrases = self._extract_natural_phrases(content)
        
        # Generate conversational variations
        variations = self._generate_variations(content)
        
        # Calculate conversational score
        conv_score = self._calculate_conversational_score(found_patterns, nl_phrases)
        
        return AutomatorResult(
            success=True,
            data={
                "conversational_score": conv_score,
                "found_patterns": list(set(found_patterns)),
                "natural_phrases": nl_phrases,
                "suggested_variations": variations,
                "pattern_coverage": len(found_patterns) / max(len(self.CONVERSATIONAL_PATTERNS), 1) * 100
            }
        )
    
    def _extract_natural_phrases(self, content: str) -> List[str]:
        """Extract natural language phrases from content."""
        # Look for phrases that sound conversational
        phrases = re.findall(r'\b(?:basically|actually|really|simply|just|easy|quick|simple)\s+[^\n.!?]{5,50}', content.lower())
        return phrases[:10]
    
    def _generate_variations(self, content: str) -> List[str]:
        """Generate conversational keyword variations."""
        words = re.findall(r'\b[a-z]{4,}\b', content.lower())
        unique_words = list(set(words))[:5]
        
        variations = []
        for word in unique_words:
            variations.extend([
                f"what is {word}",
                f"how does {word} work",
                f"best {word} near me",
                f"{word} explained simply"
            ])
        return variations[:15]
    
    def _calculate_conversational_score(self, patterns: List, phrases: List) -> float:
        """Calculate how conversational the content is."""
        base_score = min(len(patterns) * 8, 50)
        phrase_bonus = min(len(phrases) * 5, 30)
        return min(base_score + phrase_bonus + 20, 100.0)
    
    def validate(self, value: Any) -> bool:
        """Validate conversational keyword data."""
        if isinstance(value, dict):
            return "conversational_score" in value
        return False
