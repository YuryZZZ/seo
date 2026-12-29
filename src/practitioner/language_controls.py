"""
SEO/GEO Practitioner OS - Language Controls

Implements non-generic language controls, banned phrases, and concrete language preferences.
Based on json_file.txt specification.
"""

from dataclasses import dataclass, field
from typing import Dict, List, Any, Optional
import re


# Banned transition words that signal AI/template writing
BANNED_TRANSITIONS = [
    "Furthermore",
    "Moreover",
    "Additionally",
    "Consequently",
    "Therefore",
    "In conclusion",
    "To summarize",
    "It is important to note",
    "It should be noted",
    "As previously mentioned"
]

# Banned phrases that signal AI/template writing
BANNED_PHRASES = [
    "It is worth noting that",
    "In today's fast-paced world",
    "In the ever-evolving landscape",
    "This comprehensive guide",
    "Whether you're a beginner or an expert",
    "Seamless",
    "Robust solution",
    "Cutting-edge",
    "Leverage",
    "Utilize",
    "Delve deeper",
    "Unlock the power of",
    "A testament to",
    "Navigate the complexities of",
    "Game-changer",
    "Revolutionize",
    "Elevate your",
    "Empower your",
    "Transform your",
    "Optimize your",
    "Streamline your",
    "Best practices for",
    "Key takeaways",
    "Bottom line (in non-BLUF context)",
    "Let's dive in",
    "Without further ado"
]

# Banned metaphors that signal AI writing
BANNED_METAPHORS = [
    "Tapestry",
    "Symphony",
    "Landscape (as metaphor)",
    "Journey",
    "Realm",
    "Compass",
    "Roadmap",
    "Blueprint",
    "Cornerstone",
    "Pillar (as metaphor)",
    "Backbone",
    "Lifeline",
    "Game-changer",
    "Paradigm shift",
    "Silver bullet",
    "Holy grail"
]

# Preferred natural transitions
PREFERRED_TRANSITIONS = [
    "Here's the catch...",
    "The brutal reality is...",
    "Now, you might be wondering...",
    "Look at it from the other side...",
    "So, why does this matter?",
    "The thing is...",
    "What most people miss...",
    "Here's what actually works...",
    "The counterintuitive part...",
    "What nobody tells you..."
]

# Abstractions to minimize
ABSTRACTIONS_TO_MINIMIZE = [
    "solutions",
    "things",
    "stuff",
    "processes",
    "aspects",
    "factors",
    "elements",
    "components",
    "features",
    "capabilities"
]

# Field-specific concrete language examples
FIELD_SPECIFIC_EXAMPLES = {
    "construction": ["galvanized pipe", "load-bearing beam", "concrete slump", 
                     "rebar schedule", "subgrade preparation", "moisture barrier"],
    "legal": ["motion to dismiss", "subpoena duces tecum", "prima facie",
              "summary judgment", "deposition transcript", "discovery request"],
    "software": ["API latency", "database sharding", "race condition",
                 "memory leak", "deadlock", "cache invalidation", "idempotency"],
    "medical": ["tibial plateau", "ejection fraction", "differential diagnosis",
                "contraindication", "prophylaxis", "comorbidity"],
    "marketing": ["customer acquisition cost", "churn rate", "lifetime value",
                  "conversion funnel", "attribution model", "cohort analysis"],
    "finance": ["amortization schedule", "debt service coverage", "EBITDA margin",
                "working capital", "cash conversion cycle", "duration risk"],
    "seo": ["Core Web Vitals", "canonical URL", "hreflang tags",
            "structured data markup", "crawl budget", "index bloat"]
}


@dataclass
class LanguageCheckResult:
    """Result of language control check."""
    passed: bool
    banned_transitions_found: List[str] = field(default_factory=list)
    banned_phrases_found: List[str] = field(default_factory=list)
    banned_metaphors_found: List[str] = field(default_factory=list)
    abstractions_overused: List[str] = field(default_factory=list)
    suggestions: List[str] = field(default_factory=list)


class LanguageController:
    """Controls language quality and prevents AI-typical patterns."""
    
    def __init__(self, field: str = None):
        self.field = field
        self.field_examples = FIELD_SPECIFIC_EXAMPLES.get(field, [])
    
    def check_text(self, text: str) -> LanguageCheckResult:
        """Check text for banned patterns and quality issues."""
        text_lower = text.lower()
        
        # Check banned transitions
        banned_transitions = []
        for phrase in BANNED_TRANSITIONS:
            if phrase.lower() in text_lower:
                banned_transitions.append(phrase)
        
        # Check banned phrases
        banned_phrases = []
        for phrase in BANNED_PHRASES:
            if phrase.lower() in text_lower:
                banned_phrases.append(phrase)
        
        # Check banned metaphors
        banned_metaphors = []
        for metaphor in BANNED_METAPHORS:
            # Check as standalone word (not part of valid compound)
            pattern = r'\b' + re.escape(metaphor.split('(')[0].strip()) + r'\b'
            if re.search(pattern, text_lower):
                banned_metaphors.append(metaphor)
        
        # Check abstraction overuse
        abstractions_overused = []
        for abstraction in ABSTRACTIONS_TO_MINIMIZE:
            count = len(re.findall(r'\b' + abstraction + r'\b', text_lower))
            if count > 3:  # More than 3 uses is overuse
                abstractions_overused.append(f"{abstraction} ({count}x)")
        
        # Generate suggestions
        suggestions = []
        if banned_transitions:
            suggestions.append(f"Replace transitions with: {', '.join(PREFERRED_TRANSITIONS[:3])}")
        if banned_phrases:
            suggestions.append("Remove AI-typical phrases and use direct language")
        if banned_metaphors:
            suggestions.append("Replace metaphors with concrete, specific terms")
        if abstractions_overused and self.field_examples:
            suggestions.append(f"Use field-specific terms like: {', '.join(self.field_examples[:3])}")
        
        passed = (
            len(banned_transitions) == 0 and
            len(banned_phrases) == 0 and
            len(banned_metaphors) == 0
        )
        
        return LanguageCheckResult(
            passed=passed,
            banned_transitions_found=banned_transitions,
            banned_phrases_found=banned_phrases,
            banned_metaphors_found=banned_metaphors,
            abstractions_overused=abstractions_overused,
            suggestions=suggestions
        )
    
    def suggest_replacements(self, text: str) -> Dict[str, str]:
        """Suggest replacements for banned patterns."""
        suggestions = {}
        text_lower = text.lower()
        
        for phrase in BANNED_TRANSITIONS + BANNED_PHRASES:
            if phrase.lower() in text_lower:
                # Find position and suggest replacement
                idx = text_lower.find(phrase.lower())
                context = text[max(0, idx-20):idx+len(phrase)+20]
                suggestions[phrase] = f"Consider rewriting: '{context}'"
        
        return suggestions
    
    def check_sentence_variation(self, text: str) -> Dict[str, Any]:
        """Check for sentence length variation."""
        sentences = re.split(r'[.!?]+', text)
        sentences = [s.strip() for s in sentences if s.strip()]
        
        if not sentences:
            return {"variation_score": 0, "analysis": "No sentences found"}
        
        lengths = [len(s.split()) for s in sentences]
        avg_length = sum(lengths) / len(lengths)
        
        # Count short (2-8), medium (9-24), long (25+)
        short = sum(1 for l in lengths if l <= 8)
        medium = sum(1 for l in lengths if 9 <= l <= 24)
        long = sum(1 for l in lengths if l >= 25)
        
        total = len(sentences)
        
        # Ideal: 20% short, 50% medium, 30% long
        variation_score = 1.0
        if short / total < 0.1:
            variation_score -= 0.2
        if long / total < 0.15:
            variation_score -= 0.2
        if medium / total > 0.7:  # Too uniform
            variation_score -= 0.3
        
        variation_score = max(0, variation_score)
        
        return {
            "variation_score": variation_score,
            "total_sentences": total,
            "short_sentences": short,
            "medium_sentences": medium,
            "long_sentences": long,
            "average_length": round(avg_length, 1),
            "analysis": "Good variation" if variation_score >= 0.7 else "Add more sentence variety"
        }
    
    def check_concrete_language(self, text: str) -> Dict[str, Any]:
        """Check for concrete vs abstract language ratio."""
        words = text.lower().split()
        
        abstract_count = 0
        for abstraction in ABSTRACTIONS_TO_MINIMIZE:
            abstract_count += words.count(abstraction)
        
        concrete_count = 0
        if self.field_examples:
            for example in self.field_examples:
                if example.lower() in text.lower():
                    concrete_count += 1
        
        total_checked = abstract_count + concrete_count
        concrete_ratio = concrete_count / total_checked if total_checked > 0 else 0.5
        
        return {
            "abstract_count": abstract_count,
            "concrete_count": concrete_count,
            "concrete_ratio": concrete_ratio,
            "field": self.field,
            "recommendation": "Use more specific field terminology" if concrete_ratio < 0.3 else "Good concrete language usage"
        }


def get_language_controller(field: str = None) -> LanguageController:
    """Get a language controller for a specific field."""
    return LanguageController(field=field)
