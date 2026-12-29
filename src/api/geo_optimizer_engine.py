"""Generative Engine Optimization (GEO) & LLM Perplexity Citation Optimizer Engine.

Analyzes content for LLM citation propensity, Bottom Line Up Front (BLUF) direct answer clarity,
empirical data point density, RAG vector retrieval chunkability, and provides synthesis of
optimized direct-answer blocks for Google AI Overviews, Perplexity, and SearchGPT.
"""

from __future__ import annotations

import re
from typing import Any, Dict, List, Optional, Tuple

from src.api.schemas import (
    BlufSynthesisRequest,
    BlufSynthesisResponse,
    GeoAuditRequest,
    GeoAuditResponse,
    GeoPlatform,
    GeoPlatformScore,
    GeoStandardsCatalogResponse,
    InformationGainGrade,
    RagChunkAuditRequest,
    RagChunkAuditResponse,
    RagChunkBoundaryRisk,
    RagChunkDiagnostic,
)


class GeoOptimizerEngine:
    """Enterprise engine for Generative Engine Optimization (GEO) and LLM citation mechanics."""

    # Preamble filler clichés penalized by AI Search Engines
    FILLER_CLICHES: List[str] = [
        "in today's digital landscape",
        "in today's fast-paced world",
        "when it comes to",
        "it is widely known that",
        "as we all know",
        "it goes without saying",
        "at the end of the day",
        "in this comprehensive guide",
        "in this article, we will explore",
        "in this post, we will delve into",
        "delve into the world of",
        "dive deep into",
        "without further ado",
        "needle in a haystack",
        "first and foremost",
        "look no further",
        "a dime a dozen",
        "paradigm shift",
        "revolutionize the way",
        "game changer",
        "unlock the potential",
        "buckle up",
    ]

    # Regex patterns for empirical and quantitative data points
    DATA_PATTERNS: List[Tuple[str, str]] = [
        ("percentage", r"\b\d+(?:\.\d+)?%"),
        ("currency", r"[\$€£¥]\s*\d+(?:,\d{3})*(?:\.\d+)?(?:\s*(?:billion|million|trillion|k|m|b))?\b"),
        ("year_anchor", r"\b(?:19|20)\d{2}\b"),
        ("statistic_metric", r"\b\d+(?:,\d{3})*(?:\.\d+)?\s*(?:users|queries|pages|seconds|ms|milliseconds|percent|ratio|factor|x\b|times\b|fold\b|points|GB|MB|TB|Gbps|ms)\b"),
        ("empirical_study", r"\b(?:according to|study by|research by|survey of|data from|reported by|benchmarks? show|findings from|empirical analysis)\b"),
    ]

    # Unanchored pronoun pattern at chunk start
    UNANCHORED_PRONOUN_PATTERN = re.compile(
        r"^\s*(This|These|That|Those|They|Their|It|Its|He|She|We)\b",
        re.IGNORECASE,
    )

    @classmethod
    def audit_content(cls, request: GeoAuditRequest) -> GeoAuditResponse:
        """Audits content for LLM citation propensity, BLUF clarity, and RAG chunkability."""
        content = (request.content or "").strip()
        if not content:
            raise ValueError("Audited content cannot be empty.")

        target_query = (request.target_query or "").strip()
        words = content.split()
        total_word_count = len(words)

        # 1. Preamble filler clichés detection
        detected_fillers: List[str] = []
        lower_content = content.lower()
        for cliché in cls.FILLER_CLICHES:
            if cliché in lower_content:
                detected_fillers.append(cliché)
        has_preamble_filler = len(detected_fillers) > 0

        # 2. BLUF (Bottom Line Up Front) Score Evaluation
        bluf_score = cls._calculate_bluf_score(
            content=content,
            target_query=target_query,
            has_preamble_filler=has_preamble_filler,
            detected_fillers=detected_fillers,
        )

        # 3. Quantitative & Empirical Data Points
        data_points_found = cls._extract_data_points(content)
        empirical_data_points_count = len(data_points_found)
        if total_word_count > 0:
            density_per_1k = round((empirical_data_points_count / total_word_count) * 1000.0, 2)
        else:
            density_per_1k = 0.0

        # 4. Information Gain Grade
        information_gain_grade = cls._classify_information_gain(density_per_1k)

        # 5. Structural Extractability Evaluation
        extractability_score = cls._calculate_extractability_score(content)

        # 6. RAG Semantic Chunk Diagnostics
        chunk_diagnostics = cls._analyze_rag_chunks(content, chunk_size_words=200)

        # 7. Platform Specific Propensity Scoring
        target_platforms = request.platforms or [
            GeoPlatform.GOOGLE_AI_OVERVIEWS,
            GeoPlatform.PERPLEXITY_PRO,
            GeoPlatform.OPENAI_SEARCHGPT,
            GeoPlatform.CLAUDE_SONNET,
            GeoPlatform.GEMINI_PRO,
        ]
        platform_scores = [
            cls._score_platform(
                platform=p,
                bluf_score=bluf_score,
                density_per_1k=density_per_1k,
                extractability_score=extractability_score,
                has_preamble_filler=has_preamble_filler,
                total_words=total_word_count,
            )
            for p in target_platforms
        ]

        # 8. Composite GEO Score
        avg_platform_score = (
            sum(p.citation_propensity_score for p in platform_scores) / len(platform_scores)
            if platform_scores
            else 50.0
        )
        base_composite = (
            (bluf_score * 0.30)
            + (min(100.0, density_per_1k * 7.0) * 0.25)
            + (extractability_score * 0.20)
            + (avg_platform_score * 0.25)
        )
        if has_preamble_filler:
            base_composite -= min(20.0, len(detected_fillers) * 5.0)

        composite_geo_score = round(max(0.0, min(100.0, base_composite)), 1)

        # 9. Recommendations Synthesis
        recommendations = cls._generate_audit_recommendations(
            bluf_score=bluf_score,
            detected_fillers=detected_fillers,
            density_per_1k=density_per_1k,
            extractability_score=extractability_score,
            chunk_diagnostics=chunk_diagnostics,
            composite_geo_score=composite_geo_score,
        )

        summary = (
            f"GEO Audit completed for {total_word_count} words. Composite GEO Score: {composite_geo_score}/100 "
            f"({information_gain_grade.value.upper()} information gain, {empirical_data_points_count} data points, "
            f"{density_per_1k} per 1k words). BLUF Direct Answer score: {bluf_score}/100."
        )

        return GeoAuditResponse(
            url=request.url,
            target_query=request.target_query,
            total_word_count=total_word_count,
            bluf_score=bluf_score,
            has_preamble_filler=has_preamble_filler,
            detected_fillers=detected_fillers,
            data_point_density_per_1k=density_per_1k,
            information_gain_grade=information_gain_grade,
            empirical_data_points_count=empirical_data_points_count,
            structural_extractability_score=extractability_score,
            composite_geo_score=composite_geo_score,
            platform_scores=platform_scores,
            chunks_diagnostics=chunk_diagnostics,
            recommendations=recommendations,
            summary=summary,
        )

    @classmethod
    def synthesize_bluf(cls, request: BlufSynthesisRequest) -> BlufSynthesisResponse:
        """Synthesizes a direct, zero-fluff Bottom Line Up Front (BLUF) answer block."""
        query = (request.query or "").strip()
        if not query:
            raise ValueError("Target query cannot be empty for BLUF synthesis.")

        key_facts = [f.strip() for f in request.key_facts if f and f.strip()]
        if not key_facts:
            raise ValueError("At least one key factual point must be provided.")

        clean_query = query.rstrip("?. ")
        # Construct clean subject-predicate opening
        opening = f"{clean_query} is characterized by "
        facts_joined = "; ".join(key_facts) + "."
        synthesized_raw = f"{opening}{facts_joined}"

        # Truncate to desired word limit while preserving complete sentence structure
        words = synthesized_raw.split()
        if len(words) > request.word_limit:
            synthesized_raw = " ".join(words[: request.word_limit]).rstrip(";, ") + "."

        word_count = len(synthesized_raw.split())

        # Quality scoring
        quality_score = 90.0
        if any(cliché in synthesized_raw.lower() for cliché in cls.FILLER_CLICHES):
            quality_score -= 30.0
        if len(words) > request.word_limit:
            quality_score -= 15.0
        elif word_count < 25:
            quality_score -= 10.0

        recs = [
            "Position this BLUF block directly beneath the primary H1 title or target H2 subheader.",
            "Enclose the block in an HTML <blockquote> or highlight callout box to guide AI scraper parsing.",
            "Avoid introducing transitional conversational filler preceding this direct factual definition.",
        ]

        return BlufSynthesisResponse(
            query=query,
            synthesized_bluf=synthesized_raw,
            word_count=word_count,
            bluf_quality_score=round(max(0.0, min(100.0, quality_score)), 1),
            key_facts_included=len(key_facts),
            recommendations=recs,
        )

    @classmethod
    def audit_rag_chunks(cls, request: RagChunkAuditRequest) -> RagChunkAuditResponse:
        """Segments and audits text for RAG vector embedding integrity and unanchored pronouns."""
        content = (request.content or "").strip()
        if not content:
            raise ValueError("Content for RAG chunk audit cannot be empty.")

        chunks = cls._analyze_rag_chunks(content, chunk_size_words=request.chunk_size_words)
        total_chunks = len(chunks)
        flagged_chunks = [c for c in chunks if c.boundary_risk != RagChunkBoundaryRisk.SAFE]
        avg_words = (
            round(sum(c.word_count for c in chunks) / total_chunks, 1)
            if total_chunks > 0
            else 0.0
        )

        flagged_ratio = len(flagged_chunks) / total_chunks if total_chunks > 0 else 0.0
        readiness_score = round(max(0.0, 100.0 - (flagged_ratio * 70.0)), 1)

        recommendations: List[str] = []
        if flagged_chunks:
            recommendations.append(
                f"Replace ambiguous initial pronouns in {len(flagged_chunks)} chunk(s) with explicit entity nouns "
                "(e.g. change 'This enables...' to 'This optimization framework enables...')."
            )
        if any(c.word_count > (request.chunk_size_words * 1.6) for c in chunks):
            recommendations.append("Split oversized paragraphs exceeding 350 words to prevent vector embedding dilution.")
        if not recommendations:
            recommendations.append("All semantic chunks demonstrate clean entity anchoring and optimal token lengths.")

        summary = (
            f"RAG Chunk Audit evaluated {total_chunks} chunks. {len(flagged_chunks)} chunks flagged with boundary risk. "
            f"Overall RAG Readiness Score: {readiness_score}/100."
        )

        return RagChunkAuditResponse(
            total_chunks=total_chunks,
            flagged_chunks_count=len(flagged_chunks),
            average_chunk_words=avg_words,
            chunks=chunks,
            rag_readiness_score=readiness_score,
            recommendations=recommendations,
            summary=summary,
        )

    @classmethod
    def get_benchmarks(cls) -> GeoStandardsCatalogResponse:
        """Returns the authoritative standards catalog for Generative Engine Optimization."""
        return GeoStandardsCatalogResponse(
            model_benchmarks={
                "google_ai_overviews": {
                    "primary_focus": "BLUF direct answer clarity, bulleted lists, clean H2 question matching",
                    "optimal_answer_length_words": "40-60 words",
                    "preferred_formats": ["ordered_list", "table", "definition_block"],
                },
                "perplexity_pro": {
                    "primary_focus": "Empirical studies, named sources, recent year temporal anchors, quantitative data",
                    "optimal_answer_length_words": "100-250 words",
                    "preferred_formats": ["markdown_table", "metric_comparisons", "cited_statistics"],
                },
                "openai_searchgpt": {
                    "primary_focus": "Conversational clarity, primary entity definitions, authoritative brand citations",
                    "optimal_answer_length_words": "50-120 words",
                    "preferred_formats": ["concise_summary", "structured_faq", "executive_takeaways"],
                },
                "claude_sonnet": {
                    "primary_focus": "Deep analytical rigor, structured logical argumentation, nuanced comparative evaluation, low hyperbole",
                    "optimal_answer_length_words": "80-200 words",
                    "preferred_formats": ["analytical_breakdown", "comparative_table", "logical_proof"],
                },
                "gemini_pro": {
                    "primary_focus": "Multimodal extractability, hierarchical structure, entity relationship mapping, comprehensive coverage",
                    "optimal_answer_length_words": "60-150 words",
                    "preferred_formats": ["structured_hierarchy", "data_table", "executive_summary"],
                },
            },
            filler_phrases=cls.FILLER_CLICHES,
            citation_ranking_factors={
                "information_gain": "Original research, unique metrics, and non-commodity factual insights",
                "bluf_placement": "Direct answers positioned within the top 80 words of the section or page",
                "structural_extractability": "Markdown tables, clear bullet points, and well-nested headings (H1-H3)",
                "rag_chunk_coherence": "Independent chunk comprehension without reliant pronouns or context loss",
            },
            best_practices=[
                "Lead every section with the Bottom Line Up Front (BLUF) before elaborating on context.",
                "Purge all introductory conversational filler clichés (e.g. 'In today's digital landscape...').",
                "Include at least 5-10 verifiable quantitative data points per 1,000 words.",
                "Ensure every semantic section begins with an explicit noun rather than an ambiguous pronoun like 'This' or 'It'.",
                "Format comparative data in Markdown tables to maximize scraper ingestion by AI search engines.",
            ],
        )

    # =========================================================================
    # Internal Calculation & Diagnostic Helpers
    # =========================================================================

    @classmethod
    def _calculate_bluf_score(
        cls,
        content: str,
        target_query: str,
        has_preamble_filler: bool,
        detected_fillers: List[str],
    ) -> float:
        """Calculates Bottom Line Up Front (BLUF) direct answer clarity score (0-100)."""
        # Extract first substantive body paragraph (skipping leading markdown headings)
        body_paragraphs = [p.strip() for p in content.split("\n\n") if p.strip() and not p.strip().startswith("#")]
        if body_paragraphs:
            first_p = body_paragraphs[0]
        else:
            all_paragraphs = [p.strip() for p in content.split("\n\n") if p.strip()]
            if not all_paragraphs:
                return 0.0
            first_p = all_paragraphs[0]

        first_words = first_p.split()
        first_p_len = len(first_words)

        score = 80.0

        # Check if first paragraph has filler clichés
        first_p_lower = first_p.lower()
        fillers_in_first_p = [f for f in detected_fillers if f in first_p_lower]
        if fillers_in_first_p:
            score -= min(40.0, len(fillers_in_first_p) * 20.0)

        # Length evaluation: Ideal direct answer block is 30 to 75 words
        if 30 <= first_p_len <= 75:
            score += 15.0
        elif first_p_len < 20:
            score -= 10.0
        elif first_p_len > 120:
            score -= 15.0

        # Query terms matching in opening paragraph
        if target_query:
            query_tokens = [w.lower() for w in target_query.split() if len(w) > 3]
            if query_tokens:
                matched_tokens = [t for t in query_tokens if t in first_p_lower]
                match_ratio = len(matched_tokens) / len(query_tokens)
                if match_ratio >= 0.75:
                    score += 10.0
                elif match_ratio < 0.3:
                    score -= 15.0

        # Definitional or empirical markers in opening paragraph
        if re.search(r"\b(?:is a|refers to|means|defined as|consists of|achieves|delivers)\b", first_p_lower):
            score += 5.0

        return round(max(0.0, min(100.0, score)), 1)

    @classmethod
    def _extract_data_points(cls, content: str) -> List[str]:
        """Extracts quantitative numbers, percentages, currency, and studies from content."""
        data_points: List[str] = []
        for _, pattern in cls.DATA_PATTERNS:
            matches = re.findall(pattern, content, flags=re.IGNORECASE)
            data_points.extend(matches)
        return data_points

    @classmethod
    def _classify_information_gain(cls, density_per_1k: float) -> InformationGainGrade:
        """Assigns qualitative information gain tier based on quantitative data point density."""
        if density_per_1k >= 12.0:
            return InformationGainGrade.EXCEPTIONAL
        if density_per_1k >= 7.0:
            return InformationGainGrade.STRONG
        if density_per_1k >= 3.5:
            return InformationGainGrade.MODERATE
        if density_per_1k >= 1.5:
            return InformationGainGrade.LOW
        return InformationGainGrade.COMMODITY

    @classmethod
    def _calculate_extractability_score(cls, content: str) -> float:
        """Scores structural extractability for LLM scrapers (tables, lists, headings)."""
        score = 50.0

        # Bullet lists (* or -)
        if re.search(r"(?:^|\n)\s*[-*]\s+", content):
            score += 15.0

        # Numbered lists
        if re.search(r"(?:^|\n)\s*\d+\.\s+", content):
            score += 15.0

        # Markdown tables
        if re.search(r"\|[^\n]+\|\n\|(?:\s*[-:]+\s*\|)+", content):
            score += 20.0

        # Section headings (H2, H3)
        if re.search(r"(?:^|\n)#{2,3}\s+[^\n]+", content):
            score += 10.0

        # Bold emphasis on key terms
        if re.search(r"\*\*[^*]+\*\*", content):
            score += 5.0

        return round(max(0.0, min(100.0, score)), 1)

    @classmethod
    def _analyze_rag_chunks(cls, content: str, chunk_size_words: int = 200) -> List[RagChunkDiagnostic]:
        """Splits content into semantic chunks and evaluates pronoun anchoring and boundary risks."""
        paragraphs = [p.strip() for p in content.split("\n\n") if p.strip()]
        if not paragraphs:
            return []

        chunks: List[RagChunkDiagnostic] = []
        current_heading: Optional[str] = None
        chunk_idx = 0

        for p in paragraphs:
            # Check for Markdown heading
            if p.startswith("#"):
                heading_match = re.match(r"^#+\s*(.+)$", p)
                if heading_match:
                    current_heading = heading_match.group(1).strip()
                continue

            words = p.split()
            word_count = len(words)
            if word_count == 0:
                continue

            estimated_tokens = int(word_count * 1.33)

            # Check for unanchored pronoun
            pronoun_match = cls.UNANCHORED_PRONOUN_PATTERN.match(p)
            starts_with_pronoun = pronoun_match is not None
            detected_pronoun = pronoun_match.group(1) if pronoun_match else None

            # Check for quantitative facts in this chunk
            has_facts = any(re.search(pat, p, flags=re.IGNORECASE) for _, pat in cls.DATA_PATTERNS)

            # Risk assignment
            if starts_with_pronoun and (current_heading is None or word_count < 40):
                boundary_risk = RagChunkBoundaryRisk.HIGH
                recommendation = (
                    f"Replace opening ambiguous pronoun '{detected_pronoun}' with the explicit subject noun "
                    "to preserve semantic integrity when retrieved in isolation."
                )
            elif starts_with_pronoun or estimated_tokens > 600 or estimated_tokens < 30:
                boundary_risk = RagChunkBoundaryRisk.MODERATE
                if starts_with_pronoun:
                    recommendation = f"Clarify initial pronoun '{detected_pronoun}' with specific entity reference."
                elif estimated_tokens > 600:
                    recommendation = "Chunk length is excessive; consider subdividing into smaller contextual units."
                else:
                    recommendation = "Chunk is very short; consider merging with adjacent context."
            else:
                boundary_risk = RagChunkBoundaryRisk.SAFE
                recommendation = None

            chunks.append(
                RagChunkDiagnostic(
                    chunk_index=chunk_idx,
                    word_count=word_count,
                    estimated_tokens=estimated_tokens,
                    starts_with_unanchored_pronoun=starts_with_pronoun,
                    detected_pronoun=detected_pronoun,
                    nearest_heading=current_heading,
                    contains_quantitative_facts=has_facts,
                    boundary_risk=boundary_risk,
                    recommendation=recommendation,
                )
            )
            chunk_idx += 1

        return chunks

    @classmethod
    def _score_platform(
        cls,
        platform: GeoPlatform,
        bluf_score: float,
        density_per_1k: float,
        extractability_score: float,
        has_preamble_filler: bool,
        total_words: int,
    ) -> GeoPlatformScore:
        """Scores citation propensity for a specific AI generative search engine."""
        density_normalized = min(100.0, density_per_1k * 7.5)

        if platform == GeoPlatform.GOOGLE_AI_OVERVIEWS:
            raw_score = (bluf_score * 0.40) + (extractability_score * 0.35) + (density_normalized * 0.25)
            if has_preamble_filler:
                raw_score -= 15.0
            strengths = ["Structured lists and tables aid snippet synthesis", "Direct answer alignment"]
            improvements = ["Eliminate preamble filler phrases", "Adopt explicit H2 question headers"]

        elif platform == GeoPlatform.PERPLEXITY_PRO:
            raw_score = (density_normalized * 0.45) + (extractability_score * 0.25) + (bluf_score * 0.30)
            strengths = ["Quantitative data points boost citation weight", "Factual density"]
            improvements = ["Add more dated temporal anchors (e.g. 2025/2026)", "Cite peer studies or named methodologies"]

        elif platform == GeoPlatform.OPENAI_SEARCHGPT:
            raw_score = (bluf_score * 0.35) + (density_normalized * 0.35) + (extractability_score * 0.30)
            strengths = ["Concise core answer clarity", "Definitional coherence"]
            improvements = ["Frame answers around core entity definitions", "Ensure smooth transitional readability"]

        elif platform == GeoPlatform.CLAUDE_SONNET:
            raw_score = (density_normalized * 0.40) + (bluf_score * 0.30) + (extractability_score * 0.30)
            strengths = ["Analytical nuance", "Low hyperbole"]
            improvements = ["Provide deep empirical justification", "Structure arguments logically with evidence"]

        else:  # GEMINI_PRO
            raw_score = (extractability_score * 0.35) + (bluf_score * 0.35) + (density_normalized * 0.30)
            strengths = ["Multimodal extractability and schema friendliness", "Comprehensive hierarchy"]
            improvements = ["Ensure complete table headers", "Provide unambiguous executive summaries"]

        final_score = round(max(0.0, min(100.0, raw_score)), 1)
        if final_score >= 80.0:
            tier = "High Propensity"
        elif final_score >= 60.0:
            tier = "Moderate Propensity"
        else:
            tier = "Low Propensity"

        return GeoPlatformScore(
            platform=platform,
            citation_propensity_score=final_score,
            ranking_tier=tier,
            key_strengths=strengths,
            improvement_areas=improvements,
        )

    @classmethod
    def _generate_audit_recommendations(
        cls,
        bluf_score: float,
        detected_fillers: List[str],
        density_per_1k: float,
        extractability_score: float,
        chunk_diagnostics: List[RagChunkDiagnostic],
        composite_geo_score: float,
    ) -> List[str]:
        """Generates prioritized, actionable recommendations to improve citation probability."""
        recs: List[str] = []

        if detected_fillers:
            recs.append(
                f"Remove {len(detected_fillers)} conversational filler clichés: "
                f"{', '.join(detected_fillers[:3])}{'...' if len(detected_fillers) > 3 else ''}."
            )

        if bluf_score < 75.0:
            recs.append(
                "Restructure opening section to provide a concise Bottom Line Up Front (BLUF) "
                "within 40-60 words immediately answering the search query."
            )

        if density_per_1k < 6.0:
            recs.append(
                "Increase empirical information gain: embed verified statistics, percentage changes, "
                "or study citations to exceed 6+ quantitative data points per 1,000 words."
            )

        if extractability_score < 70.0:
            recs.append(
                "Enhance structural extractability for AI scrapers: add Markdown tables or bulleted lists "
                "for key takeaways and comparative metrics."
            )

        high_risk_chunks = [c for c in chunk_diagnostics if c.boundary_risk == RagChunkBoundaryRisk.HIGH]
        if high_risk_chunks:
            recs.append(
                f"Resolve {len(high_risk_chunks)} high-risk RAG chunks by replacing ambiguous opening pronouns "
                "('This', 'They', 'It') with explicit subject nouns."
            )

        if composite_geo_score >= 85.0 and not recs:
            recs.append("Content exhibits superior GEO optimization and high citation propensity across all major AI engines.")

        return recs


# Functional aliases
audit_geo_content = GeoOptimizerEngine.audit_content
synthesize_bluf_block = GeoOptimizerEngine.synthesize_bluf
audit_rag_chunking = GeoOptimizerEngine.audit_rag_chunks
get_geo_benchmarks = GeoOptimizerEngine.get_benchmarks
