"""
GEO Scorer Module
Calculates Generative Engine Optimization (AI citation) scores.
"""
from typing import Dict, Any, List
from dataclasses import dataclass

@dataclass
class GEOScoreBreakdown:
    overall_geo_score: float
    chatgpt_citation_probability: float
    perplexity_citation_score: float
    ai_overview_eligibility: float
    knowledge_panel_likelihood: float
    llm_training_inclusion: float
    recommendations: List[str]

class GEOScorer:
    """
    Calculates GEO (Generative Engine Optimization) scores.
    
    Key Statistics (2025):
    - 527% increase in AI-referred sessions (Jan-May 2025)
    - ChatGPT cites Wikipedia 47.9% of time
    - Perplexity processes 500M queries/month
    - 43% of queries show AI Overviews
    - 41% of LLM training includes JSON-LD
    """
    
    def __init__(self):
        self.weights = {
            'chatgpt': 0.25,
            'perplexity': 0.20,
            'ai_overview': 0.20,
            'knowledge_panel': 0.15,
            'llm_training': 0.20
        }
    
    def calculate_geo_score(self, content: Dict[str, Any]) -> GEOScoreBreakdown:
        """Calculate comprehensive GEO score"""
        
        chatgpt = self._calculate_chatgpt_score(content)
        perplexity = self._calculate_perplexity_score(content)
        ai_overview = self._calculate_ai_overview_score(content)
        knowledge_panel = self._calculate_knowledge_panel_score(content)
        llm_training = self._calculate_llm_training_score(content)
        
        overall = (
            chatgpt * self.weights['chatgpt'] +
            perplexity * self.weights['perplexity'] +
            ai_overview * self.weights['ai_overview'] +
            knowledge_panel * self.weights['knowledge_panel'] +
            llm_training * self.weights['llm_training']
        )
        
        recommendations = self._generate_recommendations(
            chatgpt, perplexity, ai_overview, knowledge_panel, llm_training
        )
        
        return GEOScoreBreakdown(
            overall_geo_score=round(overall, 2),
            chatgpt_citation_probability=round(chatgpt, 2),
            perplexity_citation_score=round(perplexity, 2),
            ai_overview_eligibility=round(ai_overview, 2),
            knowledge_panel_likelihood=round(knowledge_panel, 2),
            llm_training_inclusion=round(llm_training, 2),
            recommendations=recommendations
        )
    
    def _calculate_chatgpt_score(self, content: Dict) -> float:
        """Calculate ChatGPT citation probability"""
        score = 30.0  # Base score
        
        # Wikipedia-style content increases citations
        if content.get('comprehensive_coverage_score', 0) > 70:
            score += 20.0
        
        # Factual accuracy
        if content.get('factual_accuracy_score', 0) > 80:
            score += 15.0
        
        # Source citations
        if len(content.get('external_links_out', [])) >= 5:
            score += 15.0
        
        # JSON-LD presence
        if content.get('schema_markup'):
            score += 10.0
        
        # Author credentials
        if content.get('author_bio') and content.get('credential_verification_status'):
            score += 10.0
        
        return min(100.0, score)
    
    def _calculate_perplexity_score(self, content: Dict) -> float:
        """Calculate Perplexity citation probability"""
        score = 25.0
        
        # FAQPage schema (2.3x preferred)
        schema = str(content.get('schema_markup', ''))
        if 'FAQPage' in schema:
            score += 25.0
        
        # Top 5 position content
        if content.get('rank_position_current', 100) <= 5:
            score += 20.0
        
        # Question-based content
        h2_questions = content.get('h2_question_count', 0)
        if h2_questions >= 5:
            score += 15.0
        
        # Fresh content
        if content.get('content_freshness_score', 0) > 70:
            score += 15.0
        
        return min(100.0, score)
    
    def _calculate_ai_overview_score(self, content: Dict) -> float:
        """Calculate AI Overview eligibility"""
        score = 20.0
        
        # Schema completeness
        schema_score = content.get('schema_completeness_score', 0)
        score += schema_score * 0.25
        
        # E-E-A-T signals
        eeat = content.get('e_e_a_t_score', 0)
        score += eeat * 0.25
        
        # Content depth
        word_count = content.get('word_count', 0)
        if word_count >= 2000:
            score += 20.0
        elif word_count >= 1500:
            score += 15.0
        
        # Topical authority
        authority = content.get('topical_authority_score', 0)
        score += authority * 0.10
        
        return min(100.0, score)
    
    def _calculate_knowledge_panel_score(self, content: Dict) -> float:
        """Calculate Knowledge Panel eligibility"""
        score = 20.0
        
        # Entity MID presence
        if content.get('entity_mid'):
            score += 30.0
        
        # Schema completeness
        if content.get('schema_completeness_score', 0) > 80:
            score += 20.0
        
        # sameAs links
        sameas_count = len(content.get('sameas_links', []))
        score += min(20.0, sameas_count * 5.0)
        
        # Wikipedia/Wikidata presence
        external_links = str(content.get('external_links_out', []))
        if 'wikipedia.org' in external_links:
            score += 10.0
        
        return min(100.0, score)
    
    def _calculate_llm_training_score(self, content: Dict) -> float:
        """Calculate likelihood of being included in LLM training"""
        score = 25.0
        
        # JSON-LD structured data (41% of training includes it)
        if content.get('schema_markup'):
            score += 20.0
        
        # High-quality backlinks
        if content.get('backlink_quality_score', 0) > 70:
            score += 15.0
        
        # Content uniqueness
        if content.get('content_uniqueness_score', 0) > 80:
            score += 15.0
        
        # Domain authority
        if content.get('domain_authority_score', 0) > 50:
            score += 15.0
        
        # Factual accuracy
        if content.get('factual_accuracy_score', 0) > 75:
            score += 10.0
        
        return min(100.0, score)
    
    def _generate_recommendations(self, chatgpt, perplexity, ai_overview, 
                                   knowledge_panel, llm_training) -> List[str]:
        recs = []
        
        if chatgpt < 60:
            recs.append("Add comprehensive Wikipedia-style content with citations")
        if perplexity < 60:
            recs.append("Add FAQPage schema and question-based H2 headings")
        if ai_overview < 60:
            recs.append("Improve schema completeness and E-E-A-T signals")
        if knowledge_panel < 60:
            recs.append("Link to Knowledge Graph entities and add sameAs links")
        if llm_training < 60:
            recs.append("Increase content uniqueness and domain authority")
        
        return recs
