"""
Competitor Semantic Content Gap, Keyword Deficit & Topical Authority Engine.
Part of Enterprise SEO/GEO Platform (TASK-112).
Reference: docs/PROJECT_SPEC.md Section 5 (#5 Competitor Gap Analysis).
"""

import re
from typing import Any, Dict, List, Set, Tuple
from collections import Counter

from src.api.schemas import (
    CompetitorContentItem,
    ContentGapAuditRequest,
    ContentGapAuditResponse,
    ContentGapStandardsResponse,
    ContentGapType,
    DetectedContentGap,
    GapSeverity,
    TargetContentInput,
)

# Standard English stopwords to filter out non-semantic noise
STOPWORDS: Set[str] = {
    "a", "about", "above", "after", "again", "against", "all", "am", "an", "and",
    "any", "are", "aren't", "as", "at", "be", "because", "been", "before", "being",
    "below", "between", "both", "but", "by", "can", "can't", "cannot", "could",
    "couldn't", "did", "didn't", "do", "does", "doesn't", "doing", "don't", "down",
    "during", "each", "few", "for", "from", "further", "had", "hadn't", "has",
    "hasn't", "have", "haven't", "having", "he", "he'd", "he'll", "he's", "her",
    "here", "here's", "hers", "herself", "him", "himself", "his", "how", "how's",
    "i", "i'd", "i'll", "i'm", "i've", "if", "in", "into", "is", "isn't", "it",
    "it's", "its", "itself", "let's", "me", "more", "most", "mustn't", "my",
    "myself", "no", "nor", "not", "of", "off", "on", "once", "only", "or", "other",
    "ought", "our", "ours", "ourselves", "out", "over", "own", "same", "shan't",
    "she", "she'd", "she'll", "she's", "should", "shouldn't", "so", "some", "such",
    "than", "that", "that's", "the", "their", "theirs", "them", "themselves",
    "then", "there", "there's", "these", "they", "they'd", "they'll", "they're",
    "they've", "this", "those", "through", "to", "too", "under", "until", "up",
    "very", "was", "wasn't", "we", "we'd", "we'll", "we're", "we've", "were",
    "weren't", "what", "what's", "when", "when's", "where", "where's", "which",
    "while", "who", "who's", "whom", "why", "why's", "with", "won't", "would",
    "wouldn't", "you", "you'd", "you'll", "you're", "you've", "your", "yours",
    "yourself", "yourselves", "also", "just", "like", "even", "many", "much",
    "will", "get", "use", "make", "one", "two", "see", "well", "way"
}

QUESTION_STARTERS: Tuple[str, ...] = (
    "what", "how", "why", "when", "where", "who", "which", "can", "is", "does", "do",
    "should", "are", "best", "will"
)


class ContentGapEngine:
    """
    Enterprise-grade engine for competitor semantic gap identification,
    keyword deficit quantification, and topical authority opportunity scoring.
    """

    @staticmethod
    def tokenize(text: str) -> List[str]:
        """Normalize and tokenize text into clean lowercase words."""
        cleaned = re.sub(r"[^a-zA-Z0-9\s-]", " ", text.lower())
        tokens = [t.strip("-") for t in cleaned.split() if t.strip("-")]
        return tokens

    @staticmethod
    def count_words(text: str) -> int:
        """Calculate accurate word count for article text."""
        return len(text.split())

    @classmethod
    def extract_ngrams(cls, text: str) -> Counter:
        """Extract unigrams, bigrams, and trigrams within sentence boundaries excluding stopword-only phrases."""
        sentences = re.split(r"[\n\r.!?|;]+", text)
        counts: Counter = Counter()

        for sentence in sentences:
            tokens = cls.tokenize(sentence)
            if not tokens:
                continue

            # Unigrams
            for t in tokens:
                if len(t) > 2 and t not in STOPWORDS and not t.isdigit():
                    counts[t] += 1

            # Bigrams (both words must be non-stopwords and distinct)
            for i in range(len(tokens) - 1):
                w1, w2 = tokens[i], tokens[i + 1]
                if (
                    w1 not in STOPWORDS
                    and w2 not in STOPWORDS
                    and w1 != w2
                    and len(w1) > 2
                    and len(w2) > 2
                    and not w1.isdigit()
                    and not w2.isdigit()
                ):
                    bigram = f"{w1} {w2}"
                    counts[bigram] += 1

            # Trigrams (endpoints must be non-stopwords, all 3 words distinct)
            for i in range(len(tokens) - 2):
                w1, w2, w3 = tokens[i], tokens[i + 1], tokens[i + 2]
                if (
                    w1 not in STOPWORDS
                    and w3 not in STOPWORDS
                    and len({w1, w2, w3}) == 3
                    and len(w1) > 2
                    and len(w3) > 2
                    and not w1.isdigit()
                    and not w3.isdigit()
                ):
                    trigram = f"{w1} {w2} {w3}"
                    counts[trigram] += 1

        return counts

    @classmethod
    def count_phrase_occurrences(cls, text: str, phrase: str) -> int:
        """Count case-insensitive occurrences of a phrase in text as whole tokens."""
        phrase_tokens = cls.tokenize(phrase)
        if not phrase_tokens:
            return 0
        text_tokens = cls.tokenize(text)
        n = len(phrase_tokens)
        occurrences = 0
        for i in range(len(text_tokens) - n + 1):
            if text_tokens[i:i + n] == phrase_tokens:
                occurrences += 1
        return occurrences

    @classmethod
    def audit_content_gaps(cls, request: ContentGapAuditRequest) -> ContentGapAuditResponse:
        """
        Execute full competitor semantic gap analysis, comparing the candidate
        target content against top-ranking competitor documents.
        """
        if not request.focus_keyword.strip():
            raise ValueError("Focus keyword cannot be empty.")

        if not request.competitors:
            raise ValueError("At least one competitor document must be provided.")

        target = request.target
        target_combined_text = f"{target.title or ''}. {'. '.join(target.headings)}. {target.body_text}".strip()
        target_word_count = cls.count_words(target.body_text)

        total_competitors = len(request.competitors)
        comp_word_counts: List[int] = []
        comp_ngram_counters: List[Counter] = []
        comp_headings_all: List[List[str]] = []

        for comp in request.competitors:
            wc = comp.word_count if comp.word_count is not None else cls.count_words(comp.body_text)
            comp_word_counts.append(wc)
            combined_comp_text = f"{comp.title or ''}. {'. '.join(comp.headings)}. {comp.body_text}".strip()
            comp_ngram_counters.append(cls.extract_ngrams(combined_comp_text))
            comp_headings_all.append([h.strip() for h in comp.headings if h.strip()])

        competitor_avg_word_count = int(sum(comp_word_counts) / total_competitors) if total_competitors > 0 else 0

        word_count_deficit_pct = 0.0
        if competitor_avg_word_count > 0:
            word_count_deficit_pct = round(
                ((target_word_count - competitor_avg_word_count) / competitor_avg_word_count) * 100.0, 1
            )

        # 1. Aggregate competitor phrases and calculate consensus
        phrase_competitor_presence: Counter = Counter()
        phrase_total_occurrences: Counter = Counter()

        for counter in comp_ngram_counters:
            for phrase, count in counter.items():
                phrase_competitor_presence[phrase] += 1
                phrase_total_occurrences[phrase] += count

        detected_gaps: List[DetectedContentGap] = []
        seen_gap_terms: Set[str] = set()

        # Collect all competitor headings to check for topic promotion
        all_comp_headings_flat = [h.lower() for sublist in comp_headings_all for h in sublist]

        # 2. Evaluate candidate phrases meeting minimum consensus threshold
        min_consensus = request.min_consensus_pct
        for phrase, comp_count in phrase_competitor_presence.items():
            consensus_pct = round((comp_count / total_competitors) * 100.0, 1)
            if consensus_pct < min_consensus:
                continue

            avg_occurrences = round(phrase_total_occurrences[phrase] / total_competitors, 1)
            target_occurrences = cls.count_phrase_occurrences(target_combined_text, phrase)

            # Check if phrase is present in competitor headings
            is_in_headings = any(phrase in h for h in all_comp_headings_flat)

            if target_occurrences == 0:
                # Completely missing concept
                if is_in_headings or consensus_pct >= 75.0:
                    gap_type = ContentGapType.MISSING_CRITICAL_TOPIC
                    severity = GapSeverity.HIGH
                    rec_action = f"Add a dedicated H2 section or paragraph thoroughly explaining '{phrase}'."
                else:
                    gap_type = ContentGapType.KEYWORD_DEFICIT
                    severity = GapSeverity.MEDIUM if consensus_pct >= 60.0 else GapSeverity.LOW
                    rec_action = f"Naturally incorporate '{phrase}' {max(2, int(avg_occurrences))} times across body content."

                opp_score = round(
                    min(100.0, consensus_pct * 0.65 + (20.0 if severity == GapSeverity.HIGH else 10.0) + min(15.0, avg_occurrences * 2.0)),
                    1,
                )

                detected_gaps.append(
                    DetectedContentGap(
                        gap_type=gap_type,
                        term_or_topic=phrase,
                        severity=severity,
                        competitor_consensus_pct=consensus_pct,
                        target_occurrences=target_occurrences,
                        competitor_avg_occurrences=avg_occurrences,
                        opportunity_score=opp_score,
                        recommended_action=rec_action,
                    )
                )
                seen_gap_terms.add(phrase)

            elif target_occurrences < (avg_occurrences * 0.4) and avg_occurrences >= 3.0:
                # Under-represented keyword
                gap_type = ContentGapType.KEYWORD_DEFICIT
                severity = GapSeverity.LOW
                rec_action = f"Expand discussion of '{phrase}' from {target_occurrences} to match competitor average of ~{int(avg_occurrences)} mentions."
                opp_score = round(min(80.0, consensus_pct * 0.5 + 10.0), 1)

                detected_gaps.append(
                    DetectedContentGap(
                        gap_type=gap_type,
                        term_or_topic=phrase,
                        severity=severity,
                        competitor_consensus_pct=consensus_pct,
                        target_occurrences=target_occurrences,
                        competitor_avg_occurrences=avg_occurrences,
                        opportunity_score=opp_score,
                        recommended_action=rec_action,
                    )
                )
                seen_gap_terms.add(phrase)

        # 3. Heading & Question Gaps
        target_headings_lower = [h.lower() for h in target.headings]
        target_body_lower = target.body_text.lower()

        for heading in all_comp_headings_flat:
            heading_clean = heading.strip("?.: ").strip()
            if not heading_clean or heading_clean in seen_gap_terms:
                continue

            # Check if this heading is an interrogative question
            words = heading_clean.split()
            first_word = words[0]
            is_question = first_word in QUESTION_STARTERS or "?" in heading

            if is_question:
                # Check if competitors commonly answer this question
                matching_comps = sum(
                    1 for sublist in comp_headings_all if any(heading_clean in h.lower() for h in sublist)
                )
                comp_consensus = round((matching_comps / total_competitors) * 100.0, 1) if total_competitors > 0 else 0.0

                # Check if target addresses this question in headings or body
                target_has_question = any(heading_clean in th for th in target_headings_lower) or (
                    heading_clean in target_body_lower
                )

                if not target_has_question and comp_consensus >= min(min_consensus, 40.0):
                    opp_score = round(min(95.0, comp_consensus * 0.75 + 20.0), 1)
                    detected_gaps.append(
                        DetectedContentGap(
                            gap_type=ContentGapType.QUESTION_GAP,
                            term_or_topic=heading.strip(),
                            severity=GapSeverity.HIGH if comp_consensus >= 60.0 else GapSeverity.MEDIUM,
                            competitor_consensus_pct=comp_consensus,
                            target_occurrences=0,
                            competitor_avg_occurrences=1.0,
                            opportunity_score=opp_score,
                            recommended_action=f"Add H2 or H3 heading '{heading.strip().title()}' with a concise direct BLUF answer.",
                        )
                    )
                    seen_gap_terms.add(heading_clean)

        # 4. Structural Gaps (Tables and Lists)
        # Check if competitors use Markdown or HTML tables
        comp_has_table = sum(1 for c in request.competitors if "|" in c.body_text or "<table" in c.body_text)
        table_consensus = round((comp_has_table / total_competitors) * 100.0, 1)
        target_has_table = "|" in target.body_text or "<table" in target.body_text

        if table_consensus >= 50.0 and not target_has_table:
            detected_gaps.append(
                DetectedContentGap(
                    gap_type=ContentGapType.STRUCTURAL_DEFICIT,
                    term_or_topic="Comparison / Data Table",
                    severity=GapSeverity.MEDIUM,
                    competitor_consensus_pct=table_consensus,
                    target_occurrences=0,
                    competitor_avg_occurrences=1.0,
                    opportunity_score=70.0,
                    recommended_action="Add a structured comparison or specification table to improve information scannability and Featured Snippet eligibility.",
                )
            )

        # Check if competitors use formatted lists
        comp_has_list = sum(
            1 for c in request.competitors if re.search(r"(\n\s*[-*•]\s+|\n\s*\d+\.\s+|<ul|<ol)", c.body_text)
        )
        list_consensus = round((comp_has_list / total_competitors) * 100.0, 1)
        target_has_list = bool(re.search(r"(\n\s*[-*•]\s+|\n\s*\d+\.\s+|<ul|<ol)", target.body_text))

        if list_consensus >= 60.0 and not target_has_list:
            detected_gaps.append(
                DetectedContentGap(
                    gap_type=ContentGapType.STRUCTURAL_DEFICIT,
                    term_or_topic="Bullet / Numbered Step List",
                    severity=GapSeverity.MEDIUM,
                    competitor_consensus_pct=list_consensus,
                    target_occurrences=0,
                    competitor_avg_occurrences=1.0,
                    opportunity_score=65.0,
                    recommended_action="Convert long narrative blocks into concise ordered steps or bullet lists for enhanced extractability.",
                )
            )

        # 5. Freshness / Temporal Anchors
        comp_has_year = sum(1 for c in request.competitors if re.search(r"\b202[4-7]\b", c.body_text))
        year_consensus = round((comp_has_year / total_competitors) * 100.0, 1)
        target_has_year = bool(re.search(r"\b202[4-7]\b", target.body_text))

        if year_consensus >= 50.0 and not target_has_year:
            detected_gaps.append(
                DetectedContentGap(
                    gap_type=ContentGapType.FRESHNESS_DEFICIT,
                    term_or_topic="Current Year Temporal Anchor",
                    severity=GapSeverity.LOW,
                    competitor_consensus_pct=year_consensus,
                    target_occurrences=0,
                    competitor_avg_occurrences=1.0,
                    opportunity_score=60.0,
                    recommended_action="Incorporate up-to-date calendar year benchmarks and recent case examples to satisfy Google Query Deserves Freshness (QDF).",
                )
            )

        # Sort gaps by opportunity_score descending
        detected_gaps.sort(key=lambda g: g.opportunity_score, reverse=True)

        # 6. Topical Completeness Scoring (0 to 100)
        base_score = 100.0
        for gap in detected_gaps:
            if gap.severity == GapSeverity.HIGH:
                base_score -= 6.0
            elif gap.severity == GapSeverity.MEDIUM:
                base_score -= 3.0
            else:
                base_score -= 1.0

        if word_count_deficit_pct < -20.0:
            deficit_penalty = min(25.0, abs(word_count_deficit_pct) * 0.25)
            base_score -= deficit_penalty

        topical_completeness_score = round(max(10.0, min(100.0, base_score)), 1)

        # 7. Suggested Headings
        suggested_headings: List[str] = []
        for gap in detected_gaps:
            if gap.gap_type in (ContentGapType.MISSING_CRITICAL_TOPIC, ContentGapType.QUESTION_GAP):
                term = gap.term_or_topic.strip()
                if gap.gap_type == ContentGapType.QUESTION_GAP:
                    heading_text = term.title() if not term.endswith("?") else term[0].upper() + term[1:]
                else:
                    heading_text = f"Key Considerations for {term.title()}"
                if heading_text not in suggested_headings:
                    suggested_headings.append(heading_text)
            if len(suggested_headings) >= 5:
                break

        # Fallback heading if none suggested
        if not suggested_headings:
            suggested_headings.append(f"Essential Guide to {request.focus_keyword.title()}")

        # 8. Priority Recommendations
        priority_recs: List[str] = []
        if word_count_deficit_pct < -25.0:
            priority_recs.append(
                f"Target content has a {abs(word_count_deficit_pct)}% word count deficit compared to competitors (~{competitor_avg_word_count} words). Expand depth across missed subtopics."
            )

        high_gaps = [g for g in detected_gaps if g.severity == GapSeverity.HIGH]
        if high_gaps:
            topics_str = ", ".join(f"'{g.term_or_topic}'" for g in high_gaps[:3])
            priority_recs.append(
                f"Bridge {len(high_gaps)} critical topical gap(s) including {topics_str} to establish baseline topical parity."
            )

        structural_gaps = [g for g in detected_gaps if g.gap_type == ContentGapType.STRUCTURAL_DEFICIT]
        for sg in structural_gaps:
            priority_recs.append(sg.recommended_action)

        if not priority_recs:
            priority_recs.append("Topical coverage is strong. Focus on Information Gain and original research.")

        return ContentGapAuditResponse(
            focus_keyword=request.focus_keyword,
            target_word_count=target_word_count,
            competitor_avg_word_count=competitor_avg_word_count,
            word_count_deficit_pct=word_count_deficit_pct,
            topical_completeness_score=topical_completeness_score,
            total_gaps_identified=len(detected_gaps),
            gaps=detected_gaps,
            suggested_headings=suggested_headings,
            priority_recommendations=priority_recs,
        )

    @classmethod
    def get_standards(cls) -> ContentGapStandardsResponse:
        """Expose authoritative information retrieval and topical authority standards."""
        return ContentGapStandardsResponse(
            gap_taxonomy={
                "MISSING_CRITICAL_TOPIC": {
                    "definition": "Key topical concept or entity present in >=75% of ranking competitors or prominent in competitor headings, but omitted from target content.",
                    "severity": "HIGH",
                    "impact": "Suppresses search engine perception of comprehensive topical authority and search intent satisfaction.",
                },
                "KEYWORD_DEFICIT": {
                    "definition": "Relevant supporting phrases present across >=50% of competitors with multi-mention density, but omitted or severely under-represented in target.",
                    "severity": "MEDIUM_TO_LOW",
                    "impact": "Reduces ranking footprint for long-tail query variations and LSI semantic associations.",
                },
                "QUESTION_GAP": {
                    "definition": "Interrogative questions answered directly by multiple competitors that are absent from target page headings and body text.",
                    "severity": "HIGH_TO_MEDIUM",
                    "impact": "Disqualifies page from People Also Ask (PAA) expansion accordions and voice search direct answers.",
                },
                "STRUCTURAL_DEFICIT": {
                    "definition": "Absence of structured HTML elements (tables, comparison matrices, numbered lists) present across competitor content.",
                    "severity": "MEDIUM",
                    "impact": "Harms user readability, dwell time, and Google Featured Snippet table/list eligibility.",
                },
                "FRESHNESS_DEFICIT": {
                    "definition": "Absence of current year temporal anchors, modern case studies, or up-to-date benchmarks present in competitor content.",
                    "severity": "LOW",
                    "impact": "Triggers content decay penalties under Google Query Deserves Freshness (QDF) algorithms.",
                },
            },
            consensus_thresholds={
                "high_priority_consensus_pct": 75.0,
                "medium_priority_consensus_pct": 50.0,
                "min_word_count_tolerance_pct": -20.0,
            },
            ranking_impact_principles=[
                "Google Helpful Content System prioritizes depth, first-hand experience, and comprehensive satisfaction of user search intent.",
                "Topical Authority (Koray Tuğberk GÜBÜR framework) requires addressing all contextually relevant sub-attributes of the central entity.",
                "BM25 and TF-IDF document scoring penalize pages lacking co-occurring lexical terms common across authoritative corpus documents.",
                "Information Gain patent (US 10,956,521) requires meeting baseline consensus before novel unique value is rewarded.",
            ],
        )
