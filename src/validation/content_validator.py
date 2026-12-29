"""
Content Validator Module
Validates content quality, E-E-A-T, and helpful content signals.
"""
from typing import Dict, Any, List
from dataclasses import dataclass

@dataclass
class ContentValidationResult:
    valid: bool
    overall_score: float
    helpful_content_score: float
    eeat_score: float
    plagiarism_score: float
    ai_detection_score: float
    errors: List[str]
    warnings: List[str]
    recommendations: List[str]

class ContentValidator:
    """
    Validates content quality factors.
    
    Checks:
    - Google Helpful Content compliance
    - E-E-A-T signals
    - Plagiarism/duplication
    - AI content detection
    - Content depth and breadth
    """
    
    def validate(self, content: Dict[str, Any]) -> ContentValidationResult:
        """Validate all content quality factors"""
        
        errors = []
        warnings = []
        
        # Validate helpful content
        helpful_score, helpful_errors, helpful_warnings = self._validate_helpful_content(content)
        errors.extend(helpful_errors)
        warnings.extend(helpful_warnings)
        
        # Validate E-E-A-T
        eeat_score, eeat_errors, eeat_warnings = self._validate_eeat(content)
        errors.extend(eeat_errors)
        warnings.extend(eeat_warnings)
        
        # Validate plagiarism
        plagiarism_score, plagiarism_warnings = self._validate_plagiarism(content)
        warnings.extend(plagiarism_warnings)
        
        # Validate AI detection
        ai_score, ai_warnings = self._validate_ai_detection(content)
        warnings.extend(ai_warnings)
        
        # Calculate overall score
        overall = (
            helpful_score * 0.35 +
            eeat_score * 0.30 +
            plagiarism_score * 0.20 +
            ai_score * 0.15
        )
        
        recommendations = self._generate_recommendations(
            helpful_score, eeat_score, plagiarism_score, ai_score
        )
        
        return ContentValidationResult(
            valid=len(errors) == 0 and overall >= 50,
            overall_score=round(overall, 2),
            helpful_content_score=round(helpful_score, 2),
            eeat_score=round(eeat_score, 2),
            plagiarism_score=round(plagiarism_score, 2),
            ai_detection_score=round(ai_score, 2),
            errors=errors,
            warnings=warnings,
            recommendations=recommendations
        )
    
    def _validate_helpful_content(self, content: Dict) -> tuple:
        """Validate against Google Helpful Content guidelines"""
        errors = []
        warnings = []
        score = 100.0
        
        # Check for people-first content indicators
        if content.get('word_count', 0) < 300:
            errors.append("Content too short - likely not helpful")
            score -= 40
        
        # Check for value-add
        if content.get('information_gain_score', 0) < 30:
            warnings.append("Low information gain - may not add value")
            score -= 20
        
        # Check for expertise demonstration
        if not content.get('author_bio'):
            warnings.append("Missing author bio - reduces trustworthiness")
            score -= 15
        
        # Check for original content
        if content.get('is_aggregated', False):
            warnings.append("Content appears aggregated - may not be helpful")
            score -= 25
        
        return max(0, score), errors, warnings
    
    def _validate_eeat(self, content: Dict) -> tuple:
        """Validate E-E-A-T signals"""
        errors = []
        warnings = []
        score = 100.0
        
        eeat_score = content.get('e_e_a_t_score', 0)
        
        if eeat_score < 30:
            errors.append(f"E-E-A-T score critically low: {eeat_score}")
            score -= 50
        elif eeat_score < 50:
            warnings.append(f"E-E-A-T score needs improvement: {eeat_score}")
            score -= 25
        
        # Check individual components
        if not content.get('author_credentials'):
            warnings.append("Missing author credentials")
            score -= 15
        
        if not content.get('has_contact_info'):
            warnings.append("Missing contact information")
            score -= 10
        
        if not content.get('has_about_page'):
            warnings.append("Missing about page")
            score -= 10
        
        return max(0, score), errors, warnings
    
    def _validate_plagiarism(self, content: Dict) -> tuple:
        """Check for plagiarism/duplication issues"""
        warnings = []
        score = 100.0
        
        plagiarism = content.get('plagiarism_score', 0)
        
        if plagiarism > 30:
            warnings.append(f"High plagiarism score: {plagiarism}%")
            score -= 40
        elif plagiarism > 15:
            warnings.append(f"Moderate plagiarism score: {plagiarism}%")
            score -= 20
        
        # Check for duplicate content
        if content.get('duplicate_content_ratio', 0) > 0.3:
            warnings.append("High duplicate content ratio")
            score -= 25
        
        return max(0, score), warnings
    
    def _validate_ai_detection(self, content: Dict) -> tuple:
        """Check AI content detection signals"""
        warnings = []
        score = 100.0
        
        ai_score = content.get('ai_detection_score', 0)
        
        # Note: Quality > detection evasion
        if ai_score > 80:
            warnings.append(f"High AI detection score: {ai_score}% - focus on quality")
            score -= 30
        elif ai_score > 60:
            warnings.append(f"Moderate AI detection: {ai_score}%")
            score -= 15
        
        # Check for AI tells
        ai_tells = content.get('ai_tell_count', 0)
        if ai_tells > 10:
            warnings.append(f"Many AI tells detected: {ai_tells}")
            score -= 20
        
        return max(0, score), warnings
    
    def _generate_recommendations(self, helpful, eeat, plagiarism, ai) -> List[str]:
        recs = []
        
        if helpful < 70:
            recs.append("Focus on people-first content with unique value")
        if eeat < 70:
            recs.append("Strengthen E-E-A-T: add credentials, contact info, about page")
        if plagiarism < 80:
            recs.append("Increase content originality and uniqueness")
        if ai < 70:
            recs.append("Add personal voice and experience to content")
        
        return recs
