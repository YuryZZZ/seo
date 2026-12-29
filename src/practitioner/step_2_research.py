"""
SEO/GEO Practitioner OS - Step 2: Research and Gap Synthesis

Implements the Research and Gap synthesis phase (Step 2) of the 5-step sequential execution pipeline.
Based on json_file.txt specification.
"""

from dataclasses import dataclass, field
from typing import Dict, List, Any, Optional
from .models import GateResult


@dataclass
class ResearchConfig:
    """Configuration for research and gap synthesis."""
    serp_snapshot_raw: Optional[str] = None
    paa_extraction: List[str] = field(default_factory=list)
    competitor_analysis: Optional[str] = None
    content_gaps: List[str] = field(default_factory=list)
    external_source_targets: Optional[List[Dict[str, str]]] = None
    internal_link_targets: Optional[List[Dict[str, str]]] = None
    schema_type: Optional[str] = None


@dataclass
class ResearchOutput:
    """Output from Step 2: Research and Gap Synthesis."""
    serp_features: List[str] = field(default_factory=list)
    paa_questions: List[str] = field(default_factory=list)
    information_gain_opportunities: List[str] = field(default_factory=list)
    gap_coverage: Dict[str, List[str]] = field(default_factory=dict)
    competitive_insights: List[str] = field(default_factory=list)
    content_gaps: List[str] = field(default_factory=list)
    
    def to_dict(self) -> Dict[str, Any]:
        return {
            "serp_features": self.serp_features,
            "paa_questions": self.paa_questions,
            "information_gain_opportunities": self.information_gain_opportunities,
            "gap_coverage": self.gap_coverage,
            "competitive_insights": self.competitive_insights,
            "content_gaps": self.content_gaps
        }


class ResearchGapSynthesizer:
    """Synthesizes research and gap data into content output."""
    
    def __init__(self, config: ResearchConfig):
        self.config = config
        self.gaps: List[str] = []
        self.opportunities: List[str] = []
    
    def analyze_serp_data(self, serp_data: Dict[str, Any]) -> ResearchOutput:
        """Analyze SERP data and synthesize content gaps."""
        # Analyze SERP features
        serp_features = self._analyze_serp_features(serp_data)
        
        # Analyze PAA extraction
        paa_questions = self._extract_paa_questions(serp_data)
        
        # Analyze competitor gaps
        competitive_insights = self._analyze_competitor_gaps(serp_data)
        
        # Calculate information gain opportunities
        info_gain_opportunities = self._calculate_information_gain_opportunities()
        
        # Determine gap coverage
        gap_coverage = self._determine_gap_coverage()
        
        return ResearchOutput(
            serp_features=serp_features,
            paa_questions=paa_questions,
            competitor_analysis=self.config.competitor_analysis,
            content_gaps=self.config.content_gaps,
            information_gain_opportunities=info_gain_opportunities,
            gap_coverage=gap_coverage,
            competitive_insights=competitive_insights
        )
    
    def _analyze_serp_features(self, serp_data: Dict[str, Any]) -> List[str]:
        """Analyze SERP features from snapshot."""
        if serp_data:
            return serp_data.get("serp_features", [])
        return []
    
    def _extract_paa_questions(self, serp_data: Dict[str, Any]) -> List[str]:
        """Extract PAA questions from PAA extraction data."""
        if serp_data:
            return serp_data.get("paa_questions", [])
        return self.config.paa_extraction
    
    def _analyze_competitor_gaps(self, competitor_analysis: Dict[str, Any]) -> List[str]:
        """Analyze competitor gaps for content synthesis opportunities."""
        gaps = []
        if competitor_analysis:
            for gap in competitor_analysis.get("gaps", []):
                if isinstance(gap, dict) and gap.get('type') == 'content_gap':
                    gaps.append(gap.get('topic', 'Unknown gap'))
                else:
                    gaps.append("Weak competitor coverage")
        return gaps
    
    def _calculate_information_gain_opportunities(self) -> List[str]:
        """Calculate information gain opportunities based on gaps."""
        opportunities = []
        for gap in self.config.content_gaps:
            opportunities.append(f"Opportunity: {gap}")
        
        if not opportunities:
            opportunities.append("No significant information gain opportunities identified")
        
        return opportunities
    
    def _determine_gap_coverage(self) -> Dict[str, List[str]]:
        """Generate gap coverage summary."""
        if not self.config.content_gaps:
            return {"summary": ["No gaps identified"]}
        
        return {
            "content_gaps": self.config.content_gaps,
            "coverage_summary": [f"Gap {i+1}: {gap}" for i, gap in enumerate(self.config.content_gaps)]
        }


class ContentGapAnalyzer:
    """Analyzes content gaps for information gain opportunities."""
    
    def analyze_content_gaps(self, text: str) -> List[str]:
        """Analyze content gaps in text."""
        gaps = []
        if text:
            for word in text.split():
                if len(word) > 5:  # Skip short words
                    gaps.append(word)
        return gaps[:10]  # Limit to top 10
    
    def _summarize_gaps(self, gaps: List[str]) -> str:
        """Create a human-readable summary of gaps."""
        if not gaps:
            return "- No gaps identified"
        
        summary = []
        for i, gap in enumerate(gaps):
            summary.append(f"- **Gap {i+1}**: {gap}")
        
        return "\n".join(summary)
