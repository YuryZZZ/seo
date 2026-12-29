"""
Voice Search Research Module
Research on voice search optimization and conversational content.
"""
from typing import Dict, Any, List
from dataclasses import dataclass

@dataclass
class VoiceSearchInsight:
    metric: str
    value: float
    source: str

class VoiceSearchResearcher:
    """
    Research module for voice search optimization.
    
    Key Statistics (2025):
    - 40.7% of voice answers come from Featured Snippets
    - 75% of local searches via voice by 2025
    - 71% of voice queries are question-based
    - 40-60 words optimal for voice answers
    - 3 keywords in first 60 seconds of audio = +23% ranking
    """
    
    def __init__(self):
        self.insights = self._load_insights()
    
    def _load_insights(self) -> List[VoiceSearchInsight]:
        return [
            VoiceSearchInsight('featured_snippet_source', 40.7, 'Voice Study'),
            VoiceSearchInsight('local_voice_search', 75.0, 'Local SEO Research'),
            VoiceSearchInsight('question_queries', 71.0, 'Query Analysis'),
            VoiceSearchInsight('optimal_word_count', 50.0, 'Voice UX Study'),
            VoiceSearchInsight('audio_keyword_boost', 23.0, 'Podcast SEO'),
        ]
    
    def calculate_voice_readiness(self, content: Dict[str, Any]) -> Dict[str, Any]:
        """Calculate voice search readiness score"""
        score = 20.0
        factors = {}
        
        # BLUF paragraph presence (40-60 words)
        bluf = content.get('bluf_paragraph', '')
        bluf_words = len(bluf.split())
        if 40 <= bluf_words <= 60:
            score += 25.0
            factors['bluf_optimal'] = True
        elif bluf_words > 0:
            score += 10.0
            factors['bluf_present'] = True
        
        # Featured snippet readiness
        snippet_score = content.get('featured_snippet_readiness', 0)
        score += snippet_score * 0.20
        factors['snippet_readiness'] = snippet_score
        
        # Question-based H2s
        h2_questions = content.get('h2_question_count', 0)
        total_h2s = content.get('total_h2_count', 1)
        question_ratio = h2_questions / max(1, total_h2s)
        if question_ratio >= 0.5:
            score += 20.0
        elif question_ratio >= 0.3:
            score += 10.0
        factors['question_ratio'] = round(question_ratio * 100, 1)
        
        # Conversational content
        if content.get('conversational_keyword_score', 0) > 50:
            score += 15.0
        
        # PAA coverage
        paa_score = content.get('paa_optimization_score', 0)
        score += paa_score * 0.10
        
        return {
            'voice_readiness_score': min(100.0, score),
            'factors': factors
        }
    
    def extract_voice_queries(self, content: Dict[str, Any]) -> List[str]:
        """Extract potential voice query targets from content"""
        queries = []
        
        # From H2 questions
        h2s = content.get('h2_headings', [])
        for h2 in h2s:
            if '?' in h2:
                queries.append(h2)
        
        # From FAQ schema
        faq = content.get('faq_schema', {})
        if 'mainEntity' in faq:
            for item in faq['mainEntity']:
                if 'name' in item:
                    queries.append(item['name'])
        
        # Generate conversational variants
        focus_keyword = content.get('focus_keyword', '')
        if focus_keyword:
            queries.extend([
                f"What is {focus_keyword}?",
                f"How does {focus_keyword} work?",
                f"Why is {focus_keyword} important?",
                f"When should I use {focus_keyword}?",
            ])
        
        return queries[:20]  # Return top 20
    
    def optimize_for_voice(self, content: str) -> Dict[str, Any]:
        """Analyze content for voice optimization"""
        words = content.split()
        sentences = content.split('.')
        
        return {
            'word_count': len(words),
            'sentence_count': len(sentences),
            'avg_sentence_length': len(words) / max(1, len(sentences)),
            'is_conversational': len(words) / max(1, len(sentences)) < 20,
            'readability_for_voice': 'good' if len(words) / max(1, len(sentences)) < 15 else 'needs_improvement'
        }
