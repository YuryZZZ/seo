"""
GEO (Generative Engine Optimization) Citation Propensity Simulator Engine.

Analyzes content for its probability of inclusion, citation, and synthesis in
Generative AI search engines (Google AI Overviews, Perplexity, SearchGPT, Claude).
"""

from datetime import datetime, timezone
import math
import re
from typing import Dict, List, Optional, Tuple

from src.api.schemas import (
    EnginePropensityScore,
    ExtractedFactProposition,
    GeoCitationLikelihood,
    GeoEngineTarget,
    GeoGuidelineResponse,
    GeoSignalBreakdown,
    GeoSimulationRequest,
    GeoSimulationResponse,
)


class GeoSimulatorEngine:
    """
    Pure-Python engine evaluating content against Generative Engine Optimization (GEO)
    signals, information gain metrics, and LLM search crawler extraction heuristics.
    """

    FLUFF_PHRASES = [
        "in today's fast-paced world",
        "in today's digital age",
        "at the end of the day",
        "it goes without saying",
        "needless to say",
        "game changer",
        "revolutionary",
        "next level",
        "buckle up",
        "dive deep",
        "without further ado",
        "look no further",
        "a dime a dozen",
        "take it with a grain of salt",
        "paradigm shift",
        "cutting-edge solution",
    ]

    RESEARCH_PHRASES = [
        "our study",
        "we tested",
        "in our benchmark",
        "data reveals",
        "we surveyed",
        "empirical results",
        "analysis shows",
        "tested across",
        "our findings",
        "performance metrics indicate",
        "controlled experiment",
    ]

    DEFINITION_VERBS = [
        "is a",
        "is an",
        "are",
        "refers to",
        "defined as",
        "means",
        "consists of",
        "represents",
        "describes",
    ]

    BLUF_MARKERS = [
        "bluf",
        "bottom line",
        "key takeaway",
        "quick summary",
        "in brief",
        "summary:",
        "at a glance",
        "executive summary",
    ]

    @classmethod
    def analyze_direct_answer(cls, query: str, content: str) -> Tuple[float, List[str]]:
        """
        Evaluate how cleanly and immediately content answers the query in the opening 60 words.
        """
        score = 0.0
        gaps = []
        words = content.strip().split()
        first_60 = " ".join(words[:60]).lower()

        # Check for explicit BLUF / Summary block
        has_bluf = any(marker in first_60 for marker in cls.BLUF_MARKERS)
        if has_bluf:
            score += 35.0
        else:
            gaps.append("Missing explicit BLUF (Bottom Line Up Front) or quick summary marker in introduction.")

        # Check for definitional sentence in opening words
        has_definition = any(re.search(rf"\b{re.escape(verb)}\b", first_60) for verb in cls.DEFINITION_VERBS)
        if has_definition:
            score += 35.0
        else:
            gaps.append("Opening paragraph lacks a direct, concise definitional answer structure.")

        # Check query term presence in the first 60 words
        query_terms = [t.lower() for t in re.findall(r"\b\w{3,}\b", query)]
        if query_terms:
            matched_terms = [t for t in query_terms if t in first_60]
            query_coverage = len(matched_terms) / len(query_terms)
            score += query_coverage * 30.0
            if query_coverage < 0.5:
                gaps.append("Key query terms are missing from the opening 60 words.")
        else:
            score += 30.0

        return min(100.0, max(0.0, score)), gaps

    @classmethod
    def analyze_empirical_data(cls, content: str) -> Tuple[float, int, List[str]]:
        """
        Analyze density of numbers, percentages, currencies, and empirical research claims.
        """
        score = 0.0
        gaps = []

        # Find numbers, percentages, currencies, and measurements
        stat_patterns = [
            r"\b\d+(\.\d+)?%",                          # 45%, 12.5%
            r"[\$€£]\s?\d+(?:,\d{3})*(?:\.\d+)?",       # $100, $1,000.50
            r"\b\d+\s?(?:ms|sec|min|hours|gb|mb|tb|kg|users|x|fold)\b", # units
            r"\b(?:19|20)\d{2}\b",                      # years (2024, 2025, 2026)
            r"\b\d+(?:,\d{3})+\b",                      # formatted integers 10,000
        ]
        combined_stats = re.findall("|".join(stat_patterns), content, flags=re.IGNORECASE)
        stat_count = len(combined_stats)

        # Research phrases
        content_lower = content.lower()
        research_matches = sum(1 for phrase in cls.RESEARCH_PHRASES if phrase in content_lower)

        words = len(content.split())
        word_scale = max(1.0, words / 300.0)

        # Scale statistical density
        stat_density = stat_count / word_scale
        if stat_density >= 5.0:
            score += 55.0
        elif stat_density >= 2.0:
            score += 35.0
        elif stat_density >= 1.0:
            score += 20.0
        else:
            score += 5.0
            gaps.append("Low statistical density: Add empirical numbers, percentages, and metrics.")

        # Proprietary/original research presence
        if research_matches >= 2:
            score += 45.0
        elif research_matches == 1:
            score += 25.0
        else:
            score += 10.0
            gaps.append("No explicit original research, study, or test benchmarks detected.")

        return min(100.0, max(0.0, score)), stat_count, gaps

    @classmethod
    def analyze_structural_extractability(cls, content: str) -> Tuple[float, List[str]]:
        """
        Analyze formatting readiness for LLM web scrapers (tables, lists, clean headings).
        """
        score = 0.0
        gaps = []

        lines = content.splitlines()

        # Check for Markdown tables
        table_lines = [l for l in lines if l.strip().startswith("|") and l.strip().endswith("|")]
        has_table = len(table_lines) >= 3

        # Check for bulleted and numbered lists
        list_lines = [l for l in lines if re.match(r"^\s*([*\-+]|\d+\.)\s+", l)]
        list_count = len(list_lines)

        # Check for headings
        heading_lines = [l for l in lines if re.match(r"^#{1,4}\s+", l)]
        heading_count = len(heading_lines)

        if has_table:
            score += 35.0
        else:
            gaps.append("No markdown comparison tables found; generative models favor tabular facts.")

        if list_count >= 5:
            score += 35.0
        elif list_count >= 2:
            score += 20.0
        else:
            score += 5.0
            gaps.append("Few or no structured bullet/numbered lists found for step-by-step extraction.")

        if heading_count >= 3:
            score += 30.0
        elif heading_count >= 1:
            score += 15.0
        else:
            score += 5.0
            gaps.append("Poor heading hierarchy: Use H2 and H3 tags to organize content topics.")

        return min(100.0, max(0.0, score)), gaps

    @classmethod
    def analyze_information_density(cls, content: str) -> Tuple[float, List[str]]:
        """
        Evaluate information gain and absence of filler/promotional fluff.
        """
        content_lower = content.lower()
        fluff_count = sum(1 for phrase in cls.FLUFF_PHRASES if phrase in content_lower)

        words = content.split()
        total_words = len(words)
        if total_words == 0:
            return 0.0, ["Content is empty."]

        # Calculate lexical diversity (unique words / total words)
        unique_words = len(set(w.lower().strip(".,!?:;\"'()") for w in words))
        lexical_diversity = unique_words / total_words

        # Baseline score from lexical diversity (target around 0.40 - 0.70)
        base_score = min(70.0, lexical_diversity * 100.0)

        # Reward average sentence length around 12-20 words (clear, declarative sentences)
        sentences = [s.strip() for s in re.split(r"[.!?]+", content) if s.strip()]
        if sentences:
            avg_sentence_len = total_words / len(sentences)
            if 10.0 <= avg_sentence_len <= 22.0:
                base_score += 30.0
            else:
                base_score += 15.0
        else:
            base_score += 10.0

        # Fluff penalty (deduct 10 points per fluff phrase)
        fluff_penalty = fluff_count * 12.0
        final_score = max(0.0, base_score - fluff_penalty)

        gaps = []
        if fluff_count > 0:
            gaps.append(f"Detected {fluff_count} promotional or clichéd filler phrases reducing information density.")
        if lexical_diversity < 0.35:
            gaps.append("Low vocabulary diversity indicates redundant or repetitive wording.")

        return min(100.0, final_score), gaps

    @classmethod
    def extract_fact_propositions(cls, content: str) -> List[ExtractedFactProposition]:
        """
        Extract high-confidence declarative sentences containing data or clear definitions.
        """
        raw_candidates: List[str] = []
        for line in content.splitlines():
            line_str = line.strip()
            # Clean list markers
            line_clean = re.sub(r"^([*\-+]|\d+\.)\s+", "", line_str)
            # Skip empty, headers, or table delimiters
            if not line_clean or line_clean.startswith("#") or line_clean.startswith("|"):
                continue
            # Split line into sentences if any
            for part in re.split(r"(?<=[.!?])\s+", line_clean):
                part_clean = part.strip()
                if len(part_clean) > 20:
                    raw_candidates.append(part_clean)

        results: List[ExtractedFactProposition] = []
        num_regex = re.compile(r"\b\d+(\.\d+)?%?|\$[\d,]+|\b\d+\s?(?:ms|sec|min|gb|mb|users)\b", re.IGNORECASE)

        for candidate in raw_candidates:
            has_num = bool(num_regex.search(candidate))
            has_def = any(re.search(rf"\b{re.escape(verb)}\b", candidate.lower()) for verb in cls.DEFINITION_VERBS)
            has_research = any(phrase in candidate.lower() for phrase in cls.RESEARCH_PHRASES)

            # Assign confidence score
            conf = 0.50
            if has_num:
                conf += 0.25
            if has_def:
                conf += 0.15
            if has_research:
                conf += 0.10

            if has_num or has_def or has_research:
                results.append(
                    ExtractedFactProposition(
                        fact_text=candidate,
                        confidence_score=min(1.0, conf),
                        has_numerical_data=has_num,
                    )
                )

        # Sort by confidence descending and deduplicate by text
        seen_texts = set()
        deduped: List[ExtractedFactProposition] = []
        results.sort(key=lambda x: x.confidence_score, reverse=True)
        for r in results:
            if r.fact_text not in seen_texts:
                seen_texts.add(r.fact_text)
                deduped.append(r)

        return deduped[:5]

    @classmethod
    def synthesize_simulated_ai_overview(
        cls,
        query: str,
        facts: List[ExtractedFactProposition],
        url: Optional[str] = None,
        author: Optional[str] = None,
    ) -> str:
        """
        Synthesize a realistic AI Overview / Perplexity-style answer with citations.
        """
        if not facts:
            return f"According to available sources, detailed information regarding '{query}' is limited. Further empirical testing is recommended."

        # Take top 2-3 facts
        selected_facts = facts[:3]
        synthesized_parts = []
        for idx, fact in enumerate(selected_facts, start=1):
            text = fact.fact_text.rstrip(".")
            synthesized_parts.append(f"{text} [{idx}].")

        overview_body = " ".join(synthesized_parts)

        # Source citation footer
        source_label = url or "Source Reference"
        if author:
            source_label += f" by {author}"

        footer = f"\n\nSources:\n[1] {source_label}"
        return overview_body + footer

    @classmethod
    def compute_engine_scores(
        cls,
        signals: GeoSignalBreakdown,
        target_engine: GeoEngineTarget,
    ) -> List[EnginePropensityScore]:
        """
        Compute engine-specific propensity scores based on respective ranking weights.
        """
        engine_configs = {
            GeoEngineTarget.GOOGLE_AI_OVERVIEW: {
                "direct_answer": 0.35,
                "structure": 0.25,
                "empirical": 0.20,
                "info_density": 0.20,
                "factor": "Prioritizes concise direct answers and structured table/list extractions.",
            },
            GeoEngineTarget.PERPLEXITY: {
                "direct_answer": 0.25,
                "structure": 0.15,
                "empirical": 0.40,
                "info_density": 0.20,
                "factor": "Prioritizes hard empirical metrics, statistics, and verifiable citations.",
            },
            GeoEngineTarget.SEARCHGPT: {
                "direct_answer": 0.30,
                "structure": 0.20,
                "empirical": 0.15,
                "info_density": 0.35,
                "factor": "Prioritizes high information density and zero promotional filler.",
            },
            GeoEngineTarget.CLAUDE: {
                "direct_answer": 0.15,
                "structure": 0.25,
                "empirical": 0.30,
                "info_density": 0.30,
                "factor": "Prioritizes comprehensive technical rigor, nuanced data, and structured hierarchy.",
            },
        }

        results: List[EnginePropensityScore] = []

        targets = (
            list(engine_configs.keys())
            if target_engine == GeoEngineTarget.ALL
            else [target_engine]
        )

        for eng in targets:
            cfg = engine_configs.get(eng)
            if not cfg:
                continue
            eng_score = (
                cfg["direct_answer"] * signals.direct_answer_score
                + cfg["structure"] * signals.structural_extractability_score
                + cfg["empirical"] * signals.empirical_data_score
                + cfg["info_density"] * signals.information_density_score
            )
            eng_score = round(min(100.0, max(0.0, eng_score)), 1)

            if eng_score >= 80.0:
                lik = GeoCitationLikelihood.HIGH
            elif eng_score >= 60.0:
                lik = GeoCitationLikelihood.MODERATE
            elif eng_score >= 40.0:
                lik = GeoCitationLikelihood.LOW
            else:
                lik = GeoCitationLikelihood.NEGLIGIBLE

            results.append(
                EnginePropensityScore(
                    engine=eng,
                    score=eng_score,
                    citation_likelihood=lik,
                    primary_factor=cfg["factor"],
                )
            )

        return results

    @classmethod
    def simulate_citation(cls, request: GeoSimulationRequest) -> GeoSimulationResponse:
        """
        Run the complete multi-vector Generative Engine Optimization simulation.
        """
        da_score, da_gaps = cls.analyze_direct_answer(request.query, request.content)
        emp_score, stat_count, emp_gaps = cls.analyze_empirical_data(request.content)
        str_score, str_gaps = cls.analyze_structural_extractability(request.content)
        inf_score, inf_gaps = cls.analyze_information_density(request.content)

        signals = GeoSignalBreakdown(
            direct_answer_score=round(da_score, 1),
            empirical_data_score=round(emp_score, 1),
            structural_extractability_score=round(str_score, 1),
            information_density_score=round(inf_score, 1),
        )

        # Composite score: equal balance of the 4 core pillars
        composite = (
            0.25 * signals.direct_answer_score
            + 0.25 * signals.empirical_data_score
            + 0.25 * signals.structural_extractability_score
            + 0.25 * signals.information_density_score
        )
        composite = round(min(100.0, max(0.0, composite)), 1)

        if composite >= 80.0:
            overall_lik = GeoCitationLikelihood.HIGH
        elif composite >= 60.0:
            overall_lik = GeoCitationLikelihood.MODERATE
        elif composite >= 40.0:
            overall_lik = GeoCitationLikelihood.LOW
        else:
            overall_lik = GeoCitationLikelihood.NEGLIGIBLE

        engine_scores = cls.compute_engine_scores(signals, request.target_engine)
        facts = cls.extract_fact_propositions(request.content)
        simulated_ai_overview = cls.synthesize_simulated_ai_overview(
            request.query, facts, request.url, request.author
        )

        # Consolidate recommendations
        recommendations: List[str] = []
        recommendations.extend(da_gaps)
        recommendations.extend(emp_gaps)
        recommendations.extend(str_gaps)
        recommendations.extend(inf_gaps)

        if not recommendations:
            recommendations.append("Content meets optimal GEO standards across all generative engines.")

        return GeoSimulationResponse(
            query=request.query,
            overall_geo_score=composite,
            overall_likelihood=overall_lik,
            signals=signals,
            engine_scores=engine_scores,
            simulated_ai_overview=simulated_ai_overview,
            extracted_facts=facts,
            recommendations=recommendations,
        )

    @classmethod
    def get_guidelines(cls) -> GeoGuidelineResponse:
        """
        Return authoritative industry guidelines and thresholds for generative search citation.
        """
        return GeoGuidelineResponse(
            benchmarks={
                "direct_answer_threshold": 75.0,
                "empirical_data_density_min": 3.0,
                "structural_extractability_threshold": 70.0,
                "information_density_threshold": 70.0,
                "overall_citation_readiness_min": 75.0,
            },
            best_practices=[
                "Place a clear, declarative definition or direct answer in the first 60 words.",
                "Include a BLUF (Bottom Line Up Front) summary block at the top of the page.",
                "Incorporate empirical data, percentage improvements, and benchmark figures.",
                "Format comparisons in standard Markdown or HTML5 tables for machine parsing.",
                "Structure step-by-step processes using numbered lists with active imperative verbs.",
                "Maintain high lexical diversity and eliminate conversational or marketing filler.",
                "Provide verifiable author attribution with external schema profile links.",
            ],
            penalty_factors=[
                "Clichéd introductory filler (e.g., 'In today's fast-paced digital world').",
                "Vague adjectives without quantitative backing (e.g., 'hugely faster', 'massively better').",
                "Walls of unbroken text lacking H2/H3 headings, lists, or tables.",
                "Burying the answer below multi-paragraph background preambles.",
                "Promotional call-to-actions placed within key informational passages.",
            ],
        )
