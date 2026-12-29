"""
E-E-A-T Scorer Module
Breaks down E-E-A-T (Experience, Expertise, Authoritativeness, Trustworthiness) scores.
"""
from typing import Dict, Any, List
from dataclasses import dataclass

@dataclass
class EEATScoreBreakdown:
    overall_eeat_score: float
    experience_score: float
    expertise_score: float
    authoritativeness_score: float
    trustworthiness_score: float
    critical_issues: List[str]
    recommendations: List[str]

class EEATScorer:
    """
    Calculates E-E-A-T scores with detailed breakdown.
    
    Key Statistics (2025):
    - E-E-A-T evaluated for EVERY query since 2022
    - Trustworthiness is most critical factor
    - Experience added as 4th pillar (2022)
    - Quality Rater Guidelines emphasis increased
    """
    
    def __init__(self):
        self.weights = {
            'experience': 0.20,
            'expertise': 0.25,
            'authoritativeness': 0.25,
            'trustworthiness': 0.30
        }
    
    def calculate_eeat_score(self, content: Dict[str, Any]) -> EEATScoreBreakdown:
        """Calculate comprehensive E-E-A-T score with breakdown"""
        
        experience = self._calculate_experience(content)
        expertise = self._calculate_expertise(content)
        authoritativeness = self._calculate_authoritativeness(content)
        trustworthiness = self._calculate_trustworthiness(content)
        
        overall = (
            experience * self.weights['experience'] +
            expertise * self.weights['expertise'] +
            authoritativeness * self.weights['authoritativeness'] +
            trustworthiness * self.weights['trustworthiness']
        )
        
        critical_issues = self._identify_critical_issues(
            experience, expertise, authoritativeness, trustworthiness
        )
        
        recommendations = self._generate_recommendations(
            experience, expertise, authoritativeness, trustworthiness
        )
        
        return EEATScoreBreakdown(
            overall_eeat_score=round(overall, 2),
            experience_score=round(experience, 2),
            expertise_score=round(expertise, 2),
            authoritativeness_score=round(authoritativeness, 2),
            trustworthiness_score=round(trustworthiness, 2),
            critical_issues=critical_issues,
            recommendations=recommendations
        )
    
    def _calculate_experience(self, content: Dict) -> float:
        """Calculate Experience score - firsthand knowledge demonstration"""
        score = 30.0
        
        # Personal anecdotes/case studies
        if content.get('has_personal_experience', False):
            score += 25.0
        
        # Original research/data
        if content.get('has_original_research', False):
            score += 20.0
        
        # Firsthand examples
        if content.get('firsthand_examples_count', 0) >= 3:
            score += 15.0
        
        # Author experience demonstration
        if content.get('author_experience_demonstrated', False):
            score += 10.0
        
        return min(100.0, score)
    
    def _calculate_expertise(self, content: Dict) -> float:
        """Calculate Expertise score - credentials and knowledge"""
        score = 25.0
        
        # Author credentials
        if content.get('author_credentials'):
            score += 20.0
        
        # Author bio present
        if content.get('author_bio'):
            score += 15.0
        
        # Subject matter depth
        word_count = content.get('word_count', 0)
        if word_count >= 2000:
            score += 15.0
        elif word_count >= 1000:
            score += 10.0
        
        # Technical accuracy
        if content.get('technical_accuracy_score', 0) > 80:
            score += 15.0
        
        # Citations to authoritative sources
        if len(content.get('external_links_out', [])) >= 3:
            score += 10.0
        
        return min(100.0, score)
    
    def _calculate_authoritativeness(self, content: Dict) -> float:
        """Calculate Authoritativeness score - recognition and reputation"""
        score = 20.0
        
        # Backlinks
        backlinks = content.get('backlink_count', 0)
        score += min(25.0, backlinks * 0.5)
        
        # Domain authority
        da = content.get('domain_authority_score', 0)
        score += da * 0.20
        
        # Industry recognition
        if content.get('industry_recognition_score', 0) > 50:
            score += 15.0
        
        # Author citations
        author_citations = content.get('author_citation_count', 0)
        score += min(10.0, author_citations * 0.5)
        
        # Awards/mentions
        if content.get('has_awards_mentions', False):
            score += 10.0
        
        return min(100.0, score)
    
    def _calculate_trustworthiness(self, content: Dict) -> float:
        """Calculate Trustworthiness score - most critical E-E-A-T factor"""
        score = 25.0
        
        # SSL/Security
        if content.get('ssl_version') == 'TLS 1.3':
            score += 10.0
        
        # Contact information
        if content.get('has_contact_info', False):
            score += 10.0
        
        # Privacy policy
        if content.get('has_privacy_policy', False):
            score += 10.0
        
        # About page
        if content.get('has_about_page', False):
            score += 10.0
        
        # Reviews/testimonials
        if content.get('has_reviews', False):
            score += 10.0
        
        # Factual accuracy
        if content.get('factual_accuracy_score', 0) > 80:
            score += 15.0
        
        # Correction policy
        if content.get('has_correction_policy', False):
            score += 10.0
        
        return min(100.0, score)
    
    def _identify_critical_issues(self, exp, exp2, auth, trust) -> List[str]:
        issues = []
        
        if trust < 50:
            issues.append("CRITICAL: Trustworthiness below 50 - immediate attention required")
        if exp2 < 40:
            issues.append("WARNING: Expertise signals weak - add credentials")
        if auth < 40:
            issues.append("WARNING: Low authoritativeness - build backlinks")
        if exp < 40:
            issues.append("WARNING: Experience not demonstrated - add firsthand examples")
        
        return issues
    
    def _generate_recommendations(self, exp, exp2, auth, trust) -> List[str]:
        recs = []
        
        if trust < 70:
            recs.append("Add contact information, privacy policy, and about page")
            recs.append("Ensure SSL/TLS 1.3 is enabled")
        if exp2 < 70:
            recs.append("Add detailed author bio with credentials")
            recs.append("Cite authoritative sources")
        if auth < 70:
            recs.append("Build quality backlinks from authoritative sites")
            recs.append("Get mentioned in industry publications")
        if exp < 70:
            recs.append("Add personal anecdotes and case studies")
            recs.append("Include original research or data")
        
        return recs
