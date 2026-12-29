"""E-E-A-T Enforcement System for SEO/GEO Framework.

Provides comprehensive E-E-A-T (Experience, Expertise, Authoritativeness, Trustworthiness)
scoring and enforcement for content quality assessment.
"""

from dataclasses import dataclass
from typing import List, Dict, Any, Optional, Tuple
import re
from datetime import datetime
from enum import Enum


class EEATComponent(Enum):
    """E-E-A-T components enumeration."""
    EXPERIENCE = "experience"
    EXPERTISE = "expertise"
    AUTHORITATIVENESS = "authoritativeness"
    TRUSTWORTHINESS = "trustworthiness"


@dataclass
class EEATScore:
    """E-E-A-T scoring results."""
    experience_score: float  # 0-100
    expertise_score: float    # 0-100
    authoritativeness_score: float  # 0-100
    trustworthiness_score: float  # 0-100
    overall_score: float  # 0-100
    missing_elements: List[str]
    recommendations: List[str]
    detected_signals: Dict[str, List[str]]
    
    def to_dict(self) -> Dict[str, Any]:
        """Convert score to dictionary representation."""
        return {
            "experience_score": self.experience_score,
            "expertise_score": self.expertise_score,
            "authoritativeness_score": self.authoritativeness_score,
            "trustworthiness_score": self.trustworthiness_score,
            "overall_score": self.overall_score,
            "missing_elements": self.missing_elements,
            "recommendations": self.recommendations,
            "detected_signals": self.detected_signals,
            "timestamp": datetime.now().isoformat()
        }


class EEATEnforcer:
    """Enforces E-E-A-T standards in content."""
    
    # Experience indicators - first-hand knowledge and practical application
    EXPERIENCE_INDICATORS = [
        r"first[\-\s]person accounts?",
        r"practical examples?",
        r"personal insights?",
        r"case studies?",
        r"anecdotal evidence",
        r"I have (found|discovered|experienced)",
        r"in my experience",
        r"our team (discovered|found|learned)",
        r"based on my (experience|observation)",
        r"through my work with",
        r"having worked with",
        r"from my practice",
        r"real[\-\s]world examples?",
        r"hands[\-\s]on experience",
        r"field experience",
        r"practical application"
    ]
    
    # Expertise markers - depth of knowledge and technical understanding
    EXPERTISE_MARKERS = [
        r"technical terminology",
        r"industry standards?",
        r"methodology explanation",
        r"best practices",
        r"common pitfalls",
        r"advanced techniques?",
        r"nuanced understanding",
        r"technical specifications?",
        r"implementation details",
        r"methodological approach",
        r"scientific principles?",
        r"theoretical framework",
        r"conceptual understanding",
        r"domain[\-\s]specific knowledge",
        r"specialized terminology"
    ]
    
    # Authority signals - external validation and credible sources
    AUTHORITY_SIGNALS = [
        r"citations?",
        r"data sources?",
        r"expert quotes?",
        r"statistics",
        r"research references?",
        r"industry reports?",
        r"peer[\-\s]reviewed",
        r"academic sources?",
        r"government data",
        r"official statistics",
        r"credible studies?",
        r"established research",
        r"recognized authorities?",
        r"industry leaders?",
        r"published papers?"
    ]
    
    # Trust signals - transparency and reliability
    TRUST_SIGNALS = [
        r"transparent methodology",
        r"limitations? disclosed",
        r"conflict of interest statement",
        r"update date",
        r"author credentials?",
        r"fact[\-\s]checking",
        r"correction policy",
        r"editorial standards",
        r"review process",
        r"verification steps?",
        r"source transparency",
        r"methodology disclosure",
        r"data availability",
        r"reproducibility",
        r"ethical considerations?"
    ]
    
    def __init__(self, weights: Optional[Dict[str, float]] = None):
        """Initialize E-E-A-T enforcer with optional component weights.
        
        Args:
            weights: Dictionary with component weights (experience, expertise, 
                    authoritativeness, trustworthiness). Defaults to equal weights.
        """
        self.weights = weights or {
            "experience": 0.25,
            "expertise": 0.25,
            "authoritativeness": 0.25,
            "trustworthiness": 0.25
        }
        
        # Compile regex patterns for faster matching
        self.experience_patterns = [re.compile(pattern, re.IGNORECASE) 
                                   for pattern in self.EXPERIENCE_INDICATORS]
        self.expertise_patterns = [re.compile(pattern, re.IGNORECASE) 
                                  for pattern in self.EXPERTISE_MARKERS]
        self.authority_patterns = [re.compile(pattern, re.IGNORECASE) 
                                  for pattern in self.AUTHORITY_SIGNALS]
        self.trust_patterns = [re.compile(pattern, re.IGNORECASE) 
                              for pattern in self.TRUST_SIGNALS]
    
    def _calculate_component_score(self, content: str, patterns: List[re.Pattern]) -> Tuple[float, List[str]]:
        """Calculate score for a specific component based on pattern matches.
        
        Args:
            content: Text content to analyze
            patterns: Compiled regex patterns for the component
            
        Returns:
            Tuple of (score 0-100, list of detected signals)
        """
        detected_signals = []
        
        for pattern in patterns:
            matches = pattern.findall(content)
            if matches:
                detected_signals.extend(matches)
        
        # Score based on number of unique signal types detected
        unique_signals = set(detected_signals)
        max_possible = len(patterns)
        actual_detected = len(unique_signals)
        
        if max_possible == 0:
            return 0.0, detected_signals
        
        score = (actual_detected / max_possible) * 100
        return min(score, 100.0), detected_signals
    
    def _get_missing_elements(self, scores: Dict[str, float], 
                             detected_signals: Dict[str, List[str]]) -> List[str]:
        """Identify missing E-E-A-T elements based on low scores.
        
        Args:
            scores: Dictionary of component scores
            detected_signals: Dictionary of detected signals per component
            
        Returns:
            List of missing element descriptions
        """
        missing = []
        
        if scores["experience"] < 50:
            missing.append("First-hand experience indicators (case studies, personal insights)")
        
        if scores["expertise"] < 50:
            missing.append("Expertise markers (technical terminology, methodology explanation)")
        
        if scores["authoritativeness"] < 50:
            missing.append("Authority signals (citations, data sources, expert quotes)")
        
        if scores["trustworthiness"] < 50:
            missing.append("Trust signals (transparent methodology, author credentials)")
        
        return missing
    
    def _generate_recommendations(self, scores: Dict[str, float], 
                                 missing_elements: List[str],
                                 detected_signals: Dict[str, List[str]]) -> List[str]:
        """Generate actionable recommendations to improve E-E-A-T scores.
        
        Args:
            scores: Dictionary of component scores
            missing_elements: List of missing elements
            detected_signals: Dictionary of detected signals per component
            
        Returns:
            List of recommendations
        """
        recommendations = []
        
        # Experience recommendations
        if scores["experience"] < 60:
            recommendations.append(
                "Add first-person accounts or case studies demonstrating practical application"
            )
        
        # Expertise recommendations
        if scores["expertise"] < 60:
            recommendations.append(
                "Include more technical terminology and methodology explanations"
            )
        
        # Authority recommendations
        if scores["authoritativeness"] < 60:
            recommendations.append(
                "Add citations, data sources, or expert quotes to establish authority"
            )
        
        # Trust recommendations
        if scores["trustworthiness"] < 60:
            recommendations.append(
                "Include transparent methodology, author credentials, or fact-checking statements"
            )
        
        # Overall recommendations for very low scores
        if any(score < 30 for score in scores.values()):
            recommendations.append(
                "Consider collaborating with subject matter experts to improve content credibility"
            )
        
        return recommendations
    
    def calculate_eeat_score(self, content: str) -> EEATScore:
        """Calculate comprehensive E-E-A-T score for content.
        
        Args:
            content: Text content to analyze
            
        Returns:
            EEATScore object with detailed scoring results
        """
        # Calculate individual component scores
        experience_score, exp_signals = self._calculate_component_score(
            content, self.experience_patterns
        )
        expertise_score, exp_signals2 = self._calculate_component_score(
            content, self.expertise_patterns
        )
        authoritativeness_score, auth_signals = self._calculate_component_score(
            content, self.authority_patterns
        )
        trustworthiness_score, trust_signals = self._calculate_component_score(
            content, self.trust_patterns
        )
        
        # Combine all detected signals
        detected_signals = {
            "experience": exp_signals,
            "expertise": exp_signals2,
            "authoritativeness": auth_signals,
            "trustworthiness": trust_signals
        }
        
        # Calculate weighted overall score
        scores = {
            "experience": experience_score,
            "expertise": expertise_score,
            "authoritativeness": authoritativeness_score,
            "trustworthiness": trustworthiness_score
        }
        
        overall_score = sum(
            scores[component] * self.weights.get(component, 0.25)
            for component in scores
        )
        
        # Identify missing elements
        missing_elements = self._get_missing_elements(scores, detected_signals)
        
        # Generate recommendations
        recommendations = self._generate_recommendations(
            scores, missing_elements, detected_signals
        )
        
        return EEATScore(
            experience_score=round(experience_score, 2),
            expertise_score=round(expertise_score, 2),
            authoritativeness_score=round(authoritativeness_score, 2),
            trustworthiness_score=round(trustworthiness_score, 2),
            overall_score=round(overall_score, 2),
            missing_elements=missing_elements,
            recommendations=recommendations,
            detected_signals=detected_signals
        )
    
    def get_missing_elements(self, content: str) -> List[str]:
        """Identify missing E-E-A-T elements in content.
        
        Args:
            content: Text content to analyze
            
        Returns:
            List of missing element descriptions
        """
        score = self.calculate_eeat_score(content)
        return score.missing_elements
    
    def analyze_content_batch(self, contents: List[str]) -> List[EEATScore]:
        """Analyze multiple content pieces in batch.
        
        Args:
            contents: List of text contents to analyze
            
        Returns:
            List of EEATScore objects for each content piece
        """
        return [self.calculate_eeat_score(content) for content in contents]
    
    def get_score_summary(self, content: str) -> Dict[str, Any]:
        """Get comprehensive score summary as dictionary.
        
        Args:
            content: Text content to analyze
            
        Returns:
            Dictionary with complete scoring summary
        """
        score = self.calculate_eeat_score(content)
        return score.to_dict()

    def get_eeat_instructions(self) -> str:
        """Get E-E-A-T requirements for the dynamic prompt engine."""
        return """## E-E-A-T REQUIREMENTS
        
1. EXPERIENCE
   - Include first-hand experience and personal insights
   - Provide practical, real-world examples
   - Share case studies or anecdotal evidence where relevant

2. EXPERTISE
   - Use correct technical terminology and industry standards
   - Explain methodology and advanced techniques
   - Demonstrate in-depth conceptual understanding

3. AUTHORITATIVENESS
   - Include citations and references to credible sources
   - Add expert quotes and verifiable statistics
   - Link to established research or official data

4. TRUSTWORTHINESS
   - Maintain a transparent methodology
   - Disclose any limitations
   - Ensure factual accuracy and objective tone"""

def create_eeat_prompt_enhancement(score: EEATScore) -> str:
    """Create prompt enhancement based on E-E-A-T score analysis.
    
    Args:
        score: EEATScore object with scoring results
        
    Returns:
        Prompt enhancement string
    """
    enhancements = []
    
    if score.experience_score < 60:
        enhancements.append(
            "Include first-hand experience examples or case studies to demonstrate practical application."
        )
    
    if score.expertise_score < 60:
        enhancements.append(
            "Use technical terminology and explain methodologies to demonstrate depth of knowledge."
        )
    
    if score.authoritativeness_score < 60:
        enhancements.append(
            "Cite credible sources, include data references, or quote recognized experts."
        )
    
    if score.trustworthiness_score < 60:
        enhancements.append(
            "Be transparent about methodology, disclose limitations, and provide author credentials."
        )
    
    if enhancements:
        return "To improve E-E-A-T score:\n" + "\n".join(f"- {enhancement}" for enhancement in enhancements)
    
    return "Content meets good E-E-A-T standards. Maintain current approach."
