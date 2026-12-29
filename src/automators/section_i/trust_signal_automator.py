"""
Trust Signal Automator (I5)
Detects trust signals in content for E-E-A-T quality scoring.
"""

import re
from dataclasses import dataclass, field
from typing import List, Dict, Any, Optional
from enum import Enum


class SignalType(Enum):
    """Types of trust signals."""
    TESTIMONIAL = "testimonial"
    CONTACT = "contact"
    SECURITY = "security"
    EXPERTISE = "expertise"


@dataclass
class TrustSignal:
    """Represents a detected trust signal."""
    signal_type: SignalType
    matched_text: str
    confidence: float
    pattern_name: str
    position: int = 0


@dataclass
class AutomationResult:
    """Result from trust signal analysis."""
    trust_signal_score: float
    signal_types: List[str]
    confidence: float
    signals: List[TrustSignal] = field(default_factory=list)
    signal_counts: Dict[str, int] = field(default_factory=dict)
    metadata: Dict[str, Any] = field(default_factory=dict)


class BaseAutomator:
    """Base class for automators."""
    
    def analyze(self, content: str) -> AutomationResult:
        """Analyze content and return results."""
        raise NotImplementedError("Subclasses must implement analyze()")


class TrustSignalAutomator(BaseAutomator):
    """
    Detects trust signals in content for E-E-A-T quality scoring.
    
    Trust signals include:
    - Contact patterns: email, phone, address, contact forms
    - Testimonial patterns: reviews, testimonials, customer quotes
    - Security patterns: SSL, secure checkout, privacy policy
    - Expertise patterns: credentials, certifications, awards
    """
    
    # Contact pattern definitions
    CONTACT_PATTERNS = {
        'email': r'\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Z|a-z]{2,}\b',
        'phone_us': r'\b(\+?1[-.\s]?)?\(?\d{3}\)?[-.\s]?\d{3}[-.\s]?\d{4}\b',
        'phone_intl': r'\+(\d{1,3}[-.\s]?)?\d{2,4}[-.\s]?\d{3,4}[-.\s]?\d{3,4}\b',
        'address': r'\b\d+\s+[A-Za-z0-9\s]+(?:Street|St|Avenue|Ave|Road|Rd|Boulevard|Blvd|Drive|Dr|Lane|Ln|Way|Court|Ct|Place|Pl)\b',
        'contact_form': r'(contact\s*(us|form|page)|get\s*in\s*touch|reach\s*out)',
        'contact_link': r'href=["\'].*?(?:contact|mailto|tel:).*?["\']',
    }
    
    # Testimonial pattern definitions
    TESTIMONIAL_PATTERNS = {
        'testimonial_word': r'\b(testimonials?|reviews?|feedback|endorsements?)\b',
        'customer_says': r'(customer|client|user)\s*(says?|said|reviews?|feedback)',
        'quote_block': r'["\x201C]([^"\x201D]{10,})["\x201D]\s*[—–-]\s*(?:\w+\s+\w+)',
        'star_rating': r'[⭐★]{1,5}|(\d(?:\.\d)?)[/]\d\s*(stars?|rating)',
        'verified_badge': r'(verified|confirmed|authentic)\s*(buyer|purchase|customer|review)',
        'what_people_say': r'(what\s*(our\s*)?(customers?|clients?|users?)\s*(say|are\s*saying))',
    }
    
    # Security pattern definitions
    SECURITY_PATTERNS = {
        'ssl_https': r'https://',
        'ssl_badge': r'(ssl|tls|secure\s*socket|padlock|lock\s*icon)',
        'secure_checkout': r'(secure\s*(checkout|payment|transaction)|encrypted\s*payment)',
        'privacy_policy': r'(privacy\s*policy|privacy\s*statement|data\s*protection)',
        'terms_of_service': r'(terms\s*(of\s*service|of\s*use|and\s*conditions)|legal\s*notice)',
        'trust_seal': r'(trust\s*seal|security\s*badge|verified\s*by|certified\s*by)',
        'gdpr_compliance': r'(gdpr|ccpa|data\s*privacy|cookie\s*policy)',
        'secure_badges': r'(norton|mcafee|truste|bbb|better\s*business\s*bureau)',
    }
    
    # Expertise pattern definitions
    EXPERTISE_PATTERNS = {
        'credential': r'\b(PhD|MD|MBA|JD|CPA|PE|PMP|CFA|CFP|CLU|ChFC|RHIA|RHIT|CISSP|CEH)\b',
        'certification': r'(certified|board\s*certified|accredited|licensed)',
        'award': r'(award|recognition|honor|prize|winner)',
        'years_experience': r'(\d{1,2}\+?)\s*years?\s*(of\s*)?(experience|in\s*(business|industry))',
        'published': r'(published|featured\s*in|as\s*seen\s*in|written\s*for)',
        'expert_title': r'(expert|specialist|authority|leader|thought\s*leader)',
        'association': r'(member\s*(of|in)|fellow|diplomat|affiliate)',
    }
    
    # Weights for different signal types in final score
    SIGNAL_WEIGHTS = {
        SignalType.CONTACT: 0.25,
        SignalType.TESTIMONIAL: 0.30,
        SignalType.SECURITY: 0.25,
        SignalType.EXPERTISE: 0.20,
    }
    
    def __init__(self, min_confidence: float = 0.3):
        """
        Initialize the TrustSignalAutomator.
        
        Args:
            min_confidence: Minimum confidence threshold for signal detection.
        """
        self.min_confidence = min_confidence
        self._compile_patterns()
    
    def _compile_patterns(self) -> None:
        """Pre-compile regex patterns for performance."""
        self._compiled_contact = {
            name: re.compile(pattern, re.IGNORECASE)
            for name, pattern in self.CONTACT_PATTERNS.items()
        }
        self._compiled_testimonial = {
            name: re.compile(pattern, re.IGNORECASE)
            for name, pattern in self.TESTIMONIAL_PATTERNS.items()
        }
        self._compiled_security = {
            name: re.compile(pattern, re.IGNORECASE)
            for name, pattern in self.SECURITY_PATTERNS.items()
        }
        self._compiled_expertise = {
            name: re.compile(pattern, re.IGNORECASE)
            for name, pattern in self.EXPERTISE_PATTERNS.items()
        }
    
    def analyze(self, content: str) -> AutomationResult:
        """
        Analyze content for trust signals.
        
        Args:
            content: The content string to analyze.
            
        Returns:
            AutomationResult with trust signal analysis.
        """
        if not content or not isinstance(content, str):
            return AutomationResult(
                trust_signal_score=0.0,
                signal_types=[],
                confidence=0.0,
                signals=[],
                signal_counts={},
                metadata={'error': 'Invalid content'}
            )
        
        all_signals: List[TrustSignal] = []
        
        # Detect all signal types
        all_signals.extend(self.detect_contact_patterns(content))
        all_signals.extend(self.detect_testimonial_patterns(content))
        all_signals.extend(self.detect_security_patterns(content))
        all_signals.extend(self._detect_expertise_patterns(content))
        
        # Filter by minimum confidence
        filtered_signals = [
            s for s in all_signals if s.confidence >= self.min_confidence
        ]
        
        # Calculate scores
        signal_counts = self._count_signals_by_type(filtered_signals)
        trust_score = self.calculate_trust_score(filtered_signals)
        overall_confidence = self._calculate_overall_confidence(filtered_signals)
        signal_types = list(set(s.signal_type.value for s in filtered_signals))
        
        return AutomationResult(
            trust_signal_score=trust_score,
            signal_types=signal_types,
            confidence=overall_confidence,
            signals=filtered_signals,
            signal_counts=signal_counts,
            metadata={
                'total_signals_detected': len(all_signals),
                'signals_after_filtering': len(filtered_signals),
                'content_length': len(content),
            }
        )
    
    def detect_contact_patterns(self, content: str) -> List[TrustSignal]:
        """
        Detect contact-related trust signals.
        
        Args:
            content: Content to analyze.
            
        Returns:
            List of detected contact TrustSignals.
        """
        signals: List[TrustSignal] = []
        
        for pattern_name, compiled_pattern in self._compiled_contact.items():
            matches = compiled_pattern.finditer(content)
            for match in matches:
                confidence = self._get_pattern_confidence(pattern_name, 'contact')
                signals.append(TrustSignal(
                    signal_type=SignalType.CONTACT,
                    matched_text=match.group(),
                    confidence=confidence,
                    pattern_name=pattern_name,
                    position=match.start()
                ))
        
        return signals
    
    def detect_testimonial_patterns(self, content: str) -> List[TrustSignal]:
        """
        Detect testimonial-related trust signals.
        
        Args:
            content: Content to analyze.
            
        Returns:
            List of detected testimonial TrustSignals.
        """
        signals: List[TrustSignal] = []
        
        for pattern_name, compiled_pattern in self._compiled_testimonial.items():
            matches = compiled_pattern.finditer(content)
            for match in matches:
                confidence = self._get_pattern_confidence(pattern_name, 'testimonial')
                signals.append(TrustSignal(
                    signal_type=SignalType.TESTIMONIAL,
                    matched_text=match.group(),
                    confidence=confidence,
                    pattern_name=pattern_name,
                    position=match.start()
                ))
        
        return signals
    
    def detect_security_patterns(self, content: str) -> List[TrustSignal]:
        """
        Detect security-related trust signals.
        
        Args:
            content: Content to analyze.
            
        Returns:
            List of detected security TrustSignals.
        """
        signals: List[TrustSignal] = []
        
        for pattern_name, compiled_pattern in self._compiled_security.items():
            matches = compiled_pattern.finditer(content)
            for match in matches:
                confidence = self._get_pattern_confidence(pattern_name, 'security')
                signals.append(TrustSignal(
                    signal_type=SignalType.SECURITY,
                    matched_text=match.group(),
                    confidence=confidence,
                    pattern_name=pattern_name,
                    position=match.start()
                ))
        
        return signals
    
    def _detect_expertise_patterns(self, content: str) -> List[TrustSignal]:
        """
        Detect expertise-related trust signals.
        
        Args:
            content: Content to analyze.
            
        Returns:
            List of detected expertise TrustSignals.
        """
        signals: List[TrustSignal] = []
        
        for pattern_name, compiled_pattern in self._compiled_expertise.items():
            matches = compiled_pattern.finditer(content)
            for match in matches:
                confidence = self._get_pattern_confidence(pattern_name, 'expertise')
                signals.append(TrustSignal(
                    signal_type=SignalType.EXPERTISE,
                    matched_text=match.group(),
                    confidence=confidence,
                    pattern_name=pattern_name,
                    position=match.start()
                ))
        
        return signals
    
    def calculate_trust_score(self, signals: List[TrustSignal]) -> float:
        """
        Calculate overall trust score using weighted average.
        
        Args:
            signals: List of detected trust signals.
            
        Returns:
            Weighted trust score from 0.0 to 1.0.
        """
        if not signals:
            return 0.0
        
        # Group signals by type and get max confidence per type
        type_scores: Dict[SignalType, float] = {}
        for signal in signals:
            current_max = type_scores.get(signal.signal_type, 0.0)
            type_scores[signal.signal_type] = max(current_max, signal.confidence)
        
        # Apply weights and calculate weighted average
        weighted_sum = 0.0
        weight_sum = 0.0
        
        for signal_type, score in type_scores.items():
            weight = self.SIGNAL_WEIGHTS.get(signal_type, 0.25)
            weighted_sum += score * weight
            weight_sum += weight
        
        # Bonus for having multiple signal types
        type_count = len(type_scores)
        diversity_bonus = min(type_count * 0.05, 0.15)
        
        base_score = weighted_sum / weight_sum if weight_sum > 0 else 0.0
        final_score = min(base_score + diversity_bonus, 1.0)
        
        return round(final_score, 3)
    
    def classify_signal_type(self, signal: TrustSignal) -> str:
        """
        Classify the type of a trust signal.
        
        Args:
            signal: TrustSignal to classify.
            
        Returns:
            String representation of signal type.
        """
        return signal.signal_type.value
    
    def _get_pattern_confidence(self, pattern_name: str, category: str) -> float:
        """
        Get confidence score for a specific pattern.
        
        Args:
            pattern_name: Name of the matched pattern.
            category: Category of the pattern (contact, testimonial, etc.)
            
        Returns:
            Confidence score from 0.0 to 1.0.
        """
        # High confidence patterns
        high_confidence = {
            'email', 'phone_us', 'phone_intl', 'address',
            'ssl_https', 'ssl_badge', 'privacy_policy',
            'credential', 'certification', 'star_rating',
            'verified_badge',
        }
        
        # Medium confidence patterns
        medium_confidence = {
            'contact_form', 'contact_link',
            'testimonial_word', 'customer_says', 'quote_block',
            'secure_checkout', 'terms_of_service', 'trust_seal',
            'gdpr_compliance', 'secure_badges',
            'award', 'years_experience', 'published',
        }
        
        # Lower confidence patterns (more generic)
        low_confidence = {
            'what_people_say', 'expert_title', 'association',
        }
        
        if pattern_name in high_confidence:
            return 0.85
        elif pattern_name in medium_confidence:
            return 0.70
        elif pattern_name in low_confidence:
            return 0.55
        else:
            return 0.60
    
    def _count_signals_by_type(self, signals: List[TrustSignal]) -> Dict[str, int]:
        """
        Count signals by type.
        
        Args:
            signals: List of trust signals.
            
        Returns:
            Dictionary with counts per signal type.
        """
        counts: Dict[str, int] = {}
        for signal in signals:
            type_name = signal.signal_type.value
            counts[type_name] = counts.get(type_name, 0) + 1
        return counts
    
    def _calculate_overall_confidence(self, signals: List[TrustSignal]) -> float:
        """
        Calculate overall confidence from all signals.
        
        Args:
            signals: List of trust signals.
            
        Returns:
            Average confidence score.
        """
        if not signals:
            return 0.0
        
        total_confidence = sum(s.confidence for s in signals)
        return round(total_confidence / len(signals), 3)
