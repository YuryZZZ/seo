"""Information Gain, Citational Authority & AI Overview Fact-Density Engine.

Implements patent-aligned Information Gain evaluation (Google Patents US 10,956,521
and US 11,599,576), empirical fact-density extraction, AI synthetic cliché
detection, and comparative corpus differentiation analysis.
"""

from __future__ import annotations

import re
import math
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Set, Tuple

from src.api.schemas import (
    ContentDecayResult,
    CorpusComparisonResult,
    DecayUrgency,
    DocumentFactMetrics,
    FactClaim,
    FluffAuditResult,
    FluffCategory,
    FluffPhraseMatch,
    FreshnessDecayResponse,
    InformationGainAuditResponse,
    InformationGainBand,
    InformationGainCatalogResponse,
    InformationGainCompareResponse,
    OutdatedSignalMatch,
    TopicFreshnessCategory,
)


class InformationGainEngine:
    """Core analytical engine for measuring Information Gain, Fact Density, Freshness, and Quotability."""

    # Query Deserves Freshness (QDF) topic half-life in days
    QDF_HALF_LIFE_DAYS: Dict[TopicFreshnessCategory, int] = {
        TopicFreshnessCategory.BREAKING_NEWS: 7,
        TopicFreshnessCategory.RAPID_EVOLUTION: 90,
        TopicFreshnessCategory.CYCLICAL_ANNUAL: 365,
        TopicFreshnessCategory.EVERGREEN: 1095,
    }

    # Stale temporal phrases mapped to (signal_type, severity, suggested_action)
    STALE_TEMPORAL_PATTERNS: List[Tuple[str, str, str, str]] = [
        (r"\bas of recently\b", "stale_temporal_phrase", "moderate", "Replace vague temporal marker with explicit month and year."),
        (r"\bin recent times\b", "stale_temporal_phrase", "moderate", "Replace with specific dated timeline reference."),
        (r"\bin recent years\b", "stale_temporal_phrase", "advisory", "Specify the exact years (e.g. 2024-2026)."),
        (r"\bat the time of writing\b", "stale_temporal_phrase", "moderate", "Provide the specific publication or audit date."),
        (r"\bupcoming in (201\d|202[0-4])\b", "obsolete_projection", "critical", "Historical projection year has elapsed; report verified actual outcomes."),
        (r"\blooking ahead to (201\d|202[0-4])\b", "obsolete_projection", "critical", "Projection year has passed; update to current horizon."),
        (r"\bnew for (201\d|202[0-4])\b", "obsolete_feature_flag", "critical", "Outdated novelty marker; replace with contemporary standard."),
        (r"\bas we enter (201\d|202[0-4])\b", "obsolete_temporal_phrase", "critical", "Past year transition; update to current year."),
    ]

    # 40+ Recognized Synthetic Boilerplate and Generic Clichés with categories and suggested fixes
    FLUFF_CATALOG: Dict[str, Tuple[FluffCategory, str]] = {
        # Preamble Filler
        "in today's fast-paced digital world": (FluffCategory.PREAMBLE_FILLER, "in modern environments"),
        "in today's digital world": (FluffCategory.PREAMBLE_FILLER, "in modern environments"),
        "in today's fast-paced world": (FluffCategory.PREAMBLE_FILLER, "currently"),
        "in the fast-paced world of": (FluffCategory.PREAMBLE_FILLER, "in contemporary"),
        "in this digital age": (FluffCategory.PREAMBLE_FILLER, "today"),
        "when it comes to": (FluffCategory.PREAMBLE_FILLER, "regarding"),
        "it goes without saying that": (FluffCategory.PREAMBLE_FILLER, "state the point directly without preamble"),
        "at the end of the day": (FluffCategory.PREAMBLE_FILLER, "ultimately"),
        "it is important to remember that": (FluffCategory.PREAMBLE_FILLER, "notably,"),
        "it is worth noting that": (FluffCategory.PREAMBLE_FILLER, "notably,"),
        "it's worth noting that": (FluffCategory.PREAMBLE_FILLER, "notably,"),
        "needless to say": (FluffCategory.PREAMBLE_FILLER, "omit filler and state fact directly"),
        "first and foremost": (FluffCategory.PREAMBLE_FILLER, "primarily"),
        "as we all know": (FluffCategory.PREAMBLE_FILLER, "state fact directly"),
        "it is widely known that": (FluffCategory.PREAMBLE_FILLER, "omit preamble"),
        # Synthetic Transitions
        "delve into": (FluffCategory.SYNTHETIC_TRANSITION, "examine or analyze"),
        "delves into": (FluffCategory.SYNTHETIC_TRANSITION, "examines or analyzes"),
        "delving into": (FluffCategory.SYNTHETIC_TRANSITION, "examining"),
        "dive into": (FluffCategory.SYNTHETIC_TRANSITION, "explore or evaluate"),
        "deep dive into": (FluffCategory.SYNTHETIC_TRANSITION, "detailed analysis of"),
        "let's explore": (FluffCategory.SYNTHETIC_TRANSITION, "state topic directly"),
        "let's take a look": (FluffCategory.SYNTHETIC_TRANSITION, "review"),
        "take a look at": (FluffCategory.SYNTHETIC_TRANSITION, "review or inspect"),
        "without further ado": (FluffCategory.SYNTHETIC_TRANSITION, "omit transition"),
        "buckle up": (FluffCategory.SYNTHETIC_TRANSITION, "omit colloquial filler"),
        "unlock the power of": (FluffCategory.SYNTHETIC_TRANSITION, "leverage or utilize"),
        "unlock the secrets": (FluffCategory.SYNTHETIC_TRANSITION, "explain the mechanisms"),
        "unlocking the potential": (FluffCategory.SYNTHETIC_TRANSITION, "maximizing performance"),
        "harness the power of": (FluffCategory.SYNTHETIC_TRANSITION, "apply or configure"),
        # Superficial Intensifiers
        "game changer": (FluffCategory.SUPERFICIAL_INTENSIFIER, "significant improvement"),
        "game-changer": (FluffCategory.SUPERFICIAL_INTENSIFIER, "major advancement"),
        "game-changing": (FluffCategory.SUPERFICIAL_INTENSIFIER, "transformative"),
        "revolutionary": (FluffCategory.SUPERFICIAL_INTENSIFIER, "high-impact"),
        "seamless integration": (FluffCategory.SUPERFICIAL_INTENSIFIER, "native compatibility"),
        "seamlessly": (FluffCategory.SUPERFICIAL_INTENSIFIER, "automatically"),
        "plethora of": (FluffCategory.SUPERFICIAL_INTENSIFIER, "numerous"),
        "a plethora of": (FluffCategory.SUPERFICIAL_INTENSIFIER, "multiple"),
        "myriad of": (FluffCategory.SUPERFICIAL_INTENSIFIER, "various"),
        "a myriad of": (FluffCategory.SUPERFICIAL_INTENSIFIER, "multiple"),
        "tapestry of": (FluffCategory.SUPERFICIAL_INTENSIFIER, "diversity of"),
        "rich tapestry": (FluffCategory.SUPERFICIAL_INTENSIFIER, "diverse array"),
        "testament to": (FluffCategory.SUPERFICIAL_INTENSIFIER, "evidence of"),
        "a testament to": (FluffCategory.SUPERFICIAL_INTENSIFIER, "demonstrates"),
        "beacon of": (FluffCategory.SUPERFICIAL_INTENSIFIER, "standard for"),
        "pivotal role": (FluffCategory.SUPERFICIAL_INTENSIFIER, "primary function"),
        "crucial role": (FluffCategory.SUPERFICIAL_INTENSIFIER, "essential function"),
        "ever-evolving landscape": (FluffCategory.SUPERFICIAL_INTENSIFIER, "evolving ecosystem"),
        "cutting-edge": (FluffCategory.SUPERFICIAL_INTENSIFIER, "modern or state-of-practice"),
        "state-of-the-art": (FluffCategory.SUPERFICIAL_INTENSIFIER, "contemporary"),
        "groundbreaking": (FluffCategory.SUPERFICIAL_INTENSIFIER, "novel"),
        # Cliché Metaphors
        "double-edged sword": (FluffCategory.CLICHE_METAPHOR, "trade-off"),
        "tip of the iceberg": (FluffCategory.CLICHE_METAPHOR, "initial indicator"),
        "silver bullet": (FluffCategory.CLICHE_METAPHOR, "universal solution"),
        "magic bullet": (FluffCategory.CLICHE_METAPHOR, "panacea"),
        "low-hanging fruit": (FluffCategory.CLICHE_METAPHOR, "immediate priority"),
        "move the needle": (FluffCategory.CLICHE_METAPHOR, "produce measurable impact"),
        "paradigm shift": (FluffCategory.CLICHE_METAPHOR, "structural change"),
        "boil the ocean": (FluffCategory.CLICHE_METAPHOR, "over-expand scope"),
        "in your wheelhouse": (FluffCategory.CLICHE_METAPHOR, "within your expertise"),
    }

    # Stopwords used for n-gram filtering
    STOPWORDS: Set[str] = {
        "a", "about", "above", "after", "again", "against", "all", "am", "an", "and", "any",
        "are", "aren't", "as", "at", "be", "because", "been", "before", "being", "below",
        "between", "both", "but", "by", "can", "can't", "cannot", "could", "couldn't", "did",
        "didn't", "do", "does", "doesn't", "doing", "don't", "down", "during", "each", "few",
        "for", "from", "further", "had", "hadn't", "has", "hasn't", "have", "haven't", "having",
        "he", "he'd", "he'll", "he's", "her", "here", "here's", "hers", "herself", "him",
        "himself", "his", "how", "how's", "i", "i'd", "i'll", "i'm", "i've", "if", "in",
        "into", "is", "isn't", "it", "it's", "its", "itself", "let's", "me", "more", "most",
        "mustn't", "my", "myself", "no", "nor", "not", "of", "off", "on", "once", "only",
        "or", "other", "ought", "our", "ours", "ourselves", "out", "over", "own", "same",
        "shan't", "she", "she'd", "she'll", "she's", "should", "shouldn't", "so", "some",
        "such", "than", "that", "that's", "the", "their", "theirs", "them", "themselves",
        "then", "there", "there's", "these", "they", "they'd", "they'll", "they're", "they've",
        "this", "those", "through", "to", "too", "under", "until", "up", "very", "was",
        "wasn't", "we", "we'd", "we'll", "we're", "we've", "were", "weren't", "what", "what's",
        "when", "when's", "where", "where's", "which", "while", "who", "who's", "whom", "why",
        "why's", "with", "won't", "would", "wouldn't", "you", "you'd", "you'll", "you're",
        "you've", "your", "yours", "yourself", "yourselves"
    }

    # Empirical fact patterns
    RE_PERCENTAGE = re.compile(r"\b\d+(?:\.\d+)?%", re.IGNORECASE)
    RE_CURRENCY = re.compile(
        r"(?:[\$€£¥]\s?\d+(?:,\d{3})*(?:\.\d+)?|\b\d+(?:,\d{3})*(?:\.\d+)?\s?(?:USD|EUR|GBP))\s?(?:billion|million|trillion|k|m|b)?\b",
        re.IGNORECASE,
    )
    RE_NUMERICAL_METRIC = re.compile(
        r"\b\d+(?:,\d{3})*(?:\.\d+)?\s*(?:ms|seconds?|minutes?|hours?|days?|weeks?|months?|years?|kb|mb|gb|tb|tbps|gbps|mbps|ghz|mhz|pixels?|px|fps|queries|requests|users|visitors|pages|points|percent|times|x)\b",
        re.IGNORECASE,
    )
    RE_TEMPORAL_ANCHOR = re.compile(r"\b(?:20[1-3][0-9]|Q[1-4]\s+20[1-3][0-9]|FY\s?20[1-3][0-9])\b", re.IGNORECASE)
    RE_BENCHMARK = re.compile(r"\b(?:increased|decreased|improved|grew|fell|dropped|surpassed|reduced)\s+by\s+\d+(?:\.\d+)?%?\b", re.IGNORECASE)
    RE_STUDY_CITATION = re.compile(
        r"\b(?:according to|conducted by|published in|reported by|found that|study by|research from)\s+([A-Z][A-Za-z0-9\s&]{2,30}(?:Report|Study|Survey|Institute|Lab|Index|Analytics|Research|University|Group))",
        re.IGNORECASE,
    )

    @staticmethod
    def _split_sentences(text: str) -> List[str]:
        """Split text into sentences while handling abbreviations cleanly."""
        cleaned = re.sub(r"(\b(?:e\.g|i\.e|vs|etc|dr|mr|ms|fig|no)\.)", r"\1@@@", text, flags=re.IGNORECASE)
        raw_sentences = re.split(r"(?<=[.!?])\s+", cleaned)
        sentences = []
        for s in raw_sentences:
            restored = s.replace("@@@", "").strip()
            if restored and len(restored) > 5:
                sentences.append(restored)
        return sentences

    @staticmethod
    def _tokenize(text: str) -> List[str]:
        """Extract alphanumeric words in lowercase."""
        return re.findall(r"\b[a-z0-9][a-z0-9-]*[a-z0-9]\b|\b[a-z0-9]\b", text.lower())

    def audit_fluff(self, text: str, sentences: Optional[List[str]] = None) -> FluffAuditResult:
        """Scan text for recognized synthetic clichés and preamble boilerplate."""
        if sentences is None:
            sentences = self._split_sentences(text)

        fluff_matches: List[FluffPhraseMatch] = []
        sentences_with_fluff = 0
        text_lower = text.lower()

        # Check each fluff catalog phrase
        for phrase, (category, replacement) in self.FLUFF_CATALOG.items():
            pattern = re.compile(r"\b" + re.escape(phrase) + r"\b", re.IGNORECASE)
            for m in pattern.finditer(text):
                start = max(0, m.start() - 35)
                end = min(len(text), m.end() + 35)
                snippet = "..." + text[start:end].replace("\n", " ").strip() + "..."
                fluff_matches.append(
                    FluffPhraseMatch(
                        phrase=phrase,
                        category=category,
                        context_snippet=snippet,
                        suggested_replacement=replacement,
                    )
                )

        # Calculate density across sentences
        for s in sentences:
            s_lower = s.lower()
            if any(phrase in s_lower for phrase in self.FLUFF_CATALOG):
                sentences_with_fluff += 1

        total_sentences = len(sentences) if sentences else 1
        density_pct = round((sentences_with_fluff / total_sentences) * 100.0, 2)
        # 100 is completely clean, 0 is heavily inundated
        cleanliness_score = max(0.0, min(100.0, round(100.0 - (density_pct * 1.5) - (len(fluff_matches) * 2.0), 2)))

        return FluffAuditResult(
            fluff_count=len(fluff_matches),
            fluff_density_pct=density_pct,
            fluff_instances=fluff_matches,
            fluff_cleanliness_score=cleanliness_score,
        )

    def extract_facts(self, text: str, sentences: Optional[List[str]] = None) -> DocumentFactMetrics:
        """Extract empirical data points, percentages, currencies, and benchmark citations."""
        if sentences is None:
            sentences = self._split_sentences(text)

        words = self._tokenize(text)
        total_words = len(words)
        total_sentences = len(sentences)

        fact_claims: List[FactClaim] = []
        sentences_with_facts = 0

        # Run extraction patterns
        seen_texts: Set[str] = set()

        for s in sentences:
            has_fact = False

            # Percentages
            for match in self.RE_PERCENTAGE.finditer(s):
                txt = match.group(0)
                if txt not in seen_texts:
                    seen_texts.add(txt)
                    fact_claims.append(FactClaim(claim_type="percentage", extracted_text=txt, confidence=0.95))
                    has_fact = True

            # Currencies
            for match in self.RE_CURRENCY.finditer(s):
                txt = match.group(0)
                if txt not in seen_texts:
                    seen_texts.add(txt)
                    fact_claims.append(FactClaim(claim_type="currency", extracted_text=txt, confidence=0.95))
                    has_fact = True

            # Numerical metrics
            for match in self.RE_NUMERICAL_METRIC.finditer(s):
                txt = match.group(0)
                if txt not in seen_texts:
                    seen_texts.add(txt)
                    fact_claims.append(FactClaim(claim_type="numerical_metric", extracted_text=txt, confidence=0.90))
                    has_fact = True

            # Benchmarks
            for match in self.RE_BENCHMARK.finditer(s):
                txt = match.group(0)
                if txt not in seen_texts:
                    seen_texts.add(txt)
                    fact_claims.append(FactClaim(claim_type="benchmark", extracted_text=txt, confidence=0.92))
                    has_fact = True

            # Study citations
            for match in self.RE_STUDY_CITATION.finditer(s):
                txt = match.group(0)
                if txt not in seen_texts:
                    seen_texts.add(txt)
                    fact_claims.append(FactClaim(claim_type="primary_study", extracted_text=txt, confidence=0.88))
                    has_fact = True

            # Temporal anchors
            for match in self.RE_TEMPORAL_ANCHOR.finditer(s):
                txt = match.group(0)
                if txt not in seen_texts:
                    seen_texts.add(txt)
                    fact_claims.append(FactClaim(claim_type="temporal_anchor", extracted_text=txt, confidence=0.85))
                    has_fact = True

            if has_fact:
                sentences_with_facts += 1

        facts_per_100 = round((len(fact_claims) / (total_words / 100.0)), 2) if total_words > 0 else 0.0
        fact_to_sentence_ratio = round(sentences_with_facts / total_sentences, 4) if total_sentences > 0 else 0.0

        # Compute quotability index (0 - 100)
        # High quotability requires healthy facts per 100 words (target >= 2.0) and good sentence coverage (>= 30%)
        density_factor = min(1.0, facts_per_100 / 2.5) * 50.0
        coverage_factor = min(1.0, fact_to_sentence_ratio / 0.40) * 50.0
        quotability_index = round(density_factor + coverage_factor, 2)

        return DocumentFactMetrics(
            total_words=total_words,
            total_sentences=total_sentences,
            facts_count=len(fact_claims),
            facts_per_100_words=facts_per_100,
            fact_to_sentence_ratio=fact_to_sentence_ratio,
            quotability_index=quotability_index,
            extracted_facts=fact_claims,
        )

    def detect_structured_elements(self, text: str) -> Dict[str, int]:
        """Detect structured formatting elements favored by LLMs and search engines."""
        tables_count = len(re.findall(r"^\|.+\|\s*$", text, re.MULTILINE))
        lists_count = len(re.findall(r"^\s*(?:[-*+]|\d+\.)\s+.+$", text, re.MULTILINE))
        definitions_count = len(re.findall(r"(?:\*\*[A-Z][a-zA-Z\s]{1,30}\*\*:\s+[A-Z]|###?\s*What\s+is)", text))
        code_blocks_count = len(re.findall(r"```[a-zA-Z]*\n[\s\S]*?```", text))

        return {
            "tables": tables_count // 3 if tables_count >= 3 else (1 if tables_count > 0 else 0),
            "list_items": lists_count,
            "definitions": definitions_count,
            "code_blocks": code_blocks_count,
        }

    def compare_corpus(self, target_text: str, competitor_texts: List[str]) -> CorpusComparisonResult:
        """Perform comparative Information Gain analysis against a baseline competitor corpus.

        Implements principles from Google patent US 10,956,521:
        Measures unique vocabulary, novel bigrams, and differentiated concepts that the user
        would NOT find in the competitor baseline.
        """
        target_words = self._tokenize(target_text)
        target_content_words = [w for w in target_words if w not in self.STOPWORDS and len(w) > 2]
        target_vocab: Set[str] = set(target_content_words)

        # Extract target bigrams
        target_bigrams: Set[Tuple[str, str]] = set()
        for i in range(len(target_words) - 1):
            w1, w2 = target_words[i], target_words[i + 1]
            if (w1 not in self.STOPWORDS or w2 not in self.STOPWORDS) and (len(w1) > 2 or len(w2) > 2):
                target_bigrams.add((w1, w2))

        # Build competitor aggregate corpus
        competitor_vocab: Set[str] = set()
        competitor_bigrams: Set[Tuple[str, str]] = set()

        for doc in competitor_texts:
            c_words = self._tokenize(doc)
            c_content_words = [w for w in c_words if w not in self.STOPWORDS and len(w) > 2]
            competitor_vocab.update(c_content_words)
            for i in range(len(c_words) - 1):
                cw1, cw2 = c_words[i], c_words[i + 1]
                if (cw1 not in self.STOPWORDS or cw2 not in self.STOPWORDS) and (len(cw1) > 2 or len(cw2) > 2):
                    competitor_bigrams.add((cw1, cw2))

        # Compute differences
        novel_unigrams = target_vocab - competitor_vocab
        novel_bigrams = target_bigrams - competitor_bigrams

        # Jaccard overlap
        union_vocab = target_vocab.union(competitor_vocab)
        intersection_vocab = target_vocab.intersection(competitor_vocab)
        overlap_ratio = round(len(intersection_vocab) / len(union_vocab), 4) if union_vocab else 0.0

        # Novel information ratio
        novel_info_ratio = round(len(novel_unigrams) / len(target_vocab), 4) if target_vocab else 1.0

        # Bigram novelty ratio
        bigram_novelty_ratio = (
            round(len(novel_bigrams) / len(target_bigrams), 4) if target_bigrams else 1.0
        )

        # Combined Information Gain Score (0 - 100)
        # Patent formula weighting: 50% novel unigrams, 30% novel bigrams, 20% penalty for near-identical overlap
        gain_score = (novel_info_ratio * 55.0) + (bigram_novelty_ratio * 35.0) + ((1.0 - overlap_ratio) * 10.0)
        gain_score = max(0.0, min(100.0, round(gain_score, 2)))

        # Assign band
        if gain_score >= 75.0:
            band = InformationGainBand.EXCEPTIONAL
        elif gain_score >= 60.0:
            band = InformationGainBand.HIGH
        elif gain_score >= 40.0:
            band = InformationGainBand.MODERATE
        else:
            band = InformationGainBand.LOW

        # Extract unique angles: top novel headings or distinctive multi-word phrases
        headings = re.findall(r"^#{1,4}\s+(.+)$", target_text, re.MULTILINE)
        unique_angles = []
        for h in headings:
            h_words = set(self._tokenize(h))
            if any(hw in novel_unigrams for hw in h_words):
                unique_angles.append(h.strip())
        if not unique_angles and novel_unigrams:
            sample_novel = sorted(list(novel_unigrams))[:5]
            unique_angles.append(f"Novel topical terms: {', '.join(sample_novel)}")

        return CorpusComparisonResult(
            baseline_documents_count=len(competitor_texts),
            novel_unigrams_count=len(novel_unigrams),
            novel_bigrams_count=len(novel_bigrams),
            corpus_overlap_ratio=overlap_ratio,
            novel_information_ratio=novel_info_ratio,
            information_gain_score=gain_score,
            information_gain_band=band,
            unique_angles=unique_angles[:6],
        )

    def detect_outdated_signals(self, content: str, reference_year: int = 2026) -> List[OutdatedSignalMatch]:
        """Detect stale temporal phrases and obsolete past years presented in current contexts."""
        signals: List[OutdatedSignalMatch] = []
        seen_texts: Set[str] = set()

        # 1. Stale temporal regex patterns
        for pattern, sig_type, severity, rec_action in self.STALE_TEMPORAL_PATTERNS:
            for match in re.finditer(pattern, content, re.IGNORECASE):
                matched_str = match.group(0)
                if matched_str.lower() in seen_texts:
                    continue
                seen_texts.add(matched_str.lower())

                start = max(0, match.start() - 40)
                end = min(len(content), match.end() + 40)
                snippet = content[start:end].strip().replace("\n", " ")

                signals.append(
                    OutdatedSignalMatch(
                        signal_type=sig_type,
                        matched_text=matched_str,
                        context_snippet=f"...{snippet}..." if start > 0 or end < len(content) else snippet,
                        severity=severity,
                        recommended_action=rec_action,
                    )
                )

        # 2. Obsolete years in temporal contexts (e.g. "in 2020", "since 2019", "for 2021", "as of 2022")
        obsolete_year_cutoff = reference_year - 2
        year_ctx_pattern = r"\b(in|as of|since|for|during)\s+((?:19|20)\d{2})\b"
        for match in re.finditer(year_ctx_pattern, content, re.IGNORECASE):
            prep = match.group(1)
            yr_str = match.group(2)
            yr_int = int(yr_str)
            if 2010 <= yr_int <= obsolete_year_cutoff:
                matched_str = match.group(0)
                if matched_str.lower() in seen_texts:
                    continue
                seen_texts.add(matched_str.lower())

                start = max(0, match.start() - 35)
                end = min(len(content), match.end() + 35)
                snippet = content[start:end].strip().replace("\n", " ")

                signals.append(
                    OutdatedSignalMatch(
                        signal_type="obsolete_year_anchor",
                        matched_text=matched_str,
                        context_snippet=f"...{snippet}..." if start > 0 or end < len(content) else snippet,
                        severity="moderate",
                        recommended_action=f"Data references {yr_int}, which is behind reference year {reference_year}. Verify whether metrics should be updated.",
                    )
                )

        return signals

    def evaluate_content_decay(
        self,
        content: str,
        topic_category: TopicFreshnessCategory = TopicFreshnessCategory.RAPID_EVOLUTION,
        publication_date: Optional[str] = None,
        reference_year: int = 2026,
    ) -> ContentDecayResult:
        """Evaluate mathematical content decay based on QDF half-life and outdated signal heuristics."""
        temporal_anchors = sorted(list(set(re.findall(r"\b(19\d{2}|20\d{2})\b", content))))
        outdated_signals = self.detect_outdated_signals(content, reference_year=reference_year)

        document_age_days: Optional[int] = None
        if publication_date:
            clean_date = publication_date.strip()
            parsed_dt: Optional[datetime] = None
            for fmt in ("%Y-%m-%d", "%Y-%m-%dT%H:%M:%SZ", "%Y-%m-%dT%H:%M:%S%z", "%Y-%m-%d %H:%M:%S", "%Y/%m/%d", "%Y"):
                try:
                    dt = datetime.strptime(clean_date, fmt)
                    if dt.tzinfo is None:
                        dt = dt.replace(tzinfo=timezone.utc)
                    parsed_dt = dt
                    break
                except ValueError:
                    continue
            if parsed_dt:
                now_utc = datetime.now(timezone.utc)
                diff = (now_utc - parsed_dt).total_seconds() / 86400.0
                document_age_days = max(0, int(diff))
        elif temporal_anchors:
            years_int = [int(y) for y in temporal_anchors if 2000 <= int(y) <= 2099]
            if years_int:
                max_year = max(years_int)
                if max_year < reference_year:
                    document_age_days = (reference_year - max_year) * 365

        half_life_days = self.QDF_HALF_LIFE_DAYS.get(topic_category, 90)

        # Exponential decay: Decay% = 100 * (1 - e^(-lambda * age))
        if document_age_days is not None:
            decay_constant = math.log(2) / half_life_days
            decay_percentage = round(100.0 * (1.0 - math.exp(-decay_constant * document_age_days)), 2)
        else:
            decay_percentage = 0.0

        # Outdated signal penalty
        penalty = 0.0
        for sig in outdated_signals:
            if sig.severity == "critical":
                penalty += 25.0
            elif sig.severity == "moderate":
                penalty += 12.0
            else:
                penalty += 5.0
        signal_penalty = min(80.0, penalty)

        # Composite decay risk score
        if document_age_days is not None:
            decay_risk_score = round(min(100.0, (decay_percentage * 0.65) + (signal_penalty * 0.35)), 1)
        else:
            base_score = 10.0 if topic_category != TopicFreshnessCategory.EVERGREEN else 0.0
            decay_risk_score = round(min(100.0, max(base_score, signal_penalty)), 1)

        # Urgency classification
        if decay_risk_score >= 70.0:
            urgency = DecayUrgency.CRITICAL_REFRESH
        elif decay_risk_score >= 40.0:
            urgency = DecayUrgency.SCHEDULED_UPDATE
        elif topic_category == TopicFreshnessCategory.EVERGREEN and decay_risk_score < 35.0:
            urgency = DecayUrgency.EVERGREEN
        elif decay_risk_score < 15.0:
            urgency = DecayUrgency.EVERGREEN
        else:
            urgency = DecayUrgency.STABLE

        reasons: List[str] = []
        if document_age_days is not None and decay_percentage >= 50.0:
            reasons.append(
                f"Document age ({document_age_days} days) exceeds the {half_life_days}-day half-life for {topic_category.value} topics ({decay_percentage}% decay)."
            )
        if any(s.severity == "critical" for s in outdated_signals):
            reasons.append("Contains critical outdated temporal projections or elapsed forward-looking statements.")
        if any(s.signal_type == "obsolete_year_anchor" for s in outdated_signals):
            reasons.append(f"Contains historical year references (<= {reference_year - 2}) in active context.")
        if any(s.signal_type == "stale_temporal_phrase" for s in outdated_signals):
            reasons.append("Uses ambiguous temporal filler ('as of recently', 'in recent times').")
        if not reasons:
            reasons.append("Content exhibits strong temporal freshness with negligible obsolescence markers.")

        return ContentDecayResult(
            decay_risk_score=decay_risk_score,
            urgency=urgency,
            topic_category=topic_category,
            document_age_days=document_age_days,
            half_life_days=half_life_days,
            half_life_decay_percentage=decay_percentage,
            outdated_signals=outdated_signals,
            temporal_anchors_found=temporal_anchors,
            refresh_priority_reasons=reasons,
        )

    def evaluate_freshness_decay_response(
        self,
        content: str,
        topic_category: TopicFreshnessCategory = TopicFreshnessCategory.RAPID_EVOLUTION,
        publication_date: Optional[str] = None,
        reference_year: int = 2026,
    ) -> FreshnessDecayResponse:
        """Generate comprehensive Freshness Decay analysis report with update recommendations."""
        decay = self.evaluate_content_decay(
            content=content,
            topic_category=topic_category,
            publication_date=publication_date,
            reference_year=reference_year,
        )

        words = self._tokenize(content)
        word_count = len(words)
        char_count = len(content)

        recommendations: List[str] = []
        if decay.urgency == DecayUrgency.CRITICAL_REFRESH:
            recommendations.append(
                "Immediate refresh required: Replace obsolete projections and outdated statistics to protect SERP visibility."
            )
        elif decay.urgency == DecayUrgency.SCHEDULED_UPDATE:
            recommendations.append(
                "Schedule a quarterly content review: Update temporal benchmarks, metrics, and references."
            )

        if decay.half_life_decay_percentage >= 50.0:
            recommendations.append(
                f"Topic category '{topic_category.value}' has a {decay.half_life_days}-day half-life. Refresh factual examples and case studies."
            )

        for sig in decay.outdated_signals[:3]:
            recommendations.append(f"Refactor '{sig.matched_text}': {sig.recommended_action}")

        if not recommendations:
            recommendations.append(
                "Content demonstrates high temporal validity. Re-evaluate at standard cadence for this topic."
            )

        summary = (
            f"Content decay risk is {decay.decay_risk_score}/100 ({decay.urgency.value}). "
            f"Identified {len(decay.outdated_signals)} outdated signal(s) across {word_count} words."
        )

        return FreshnessDecayResponse(
            content_length=char_count,
            word_count=word_count,
            topic_category=topic_category,
            decay_risk_score=decay.decay_risk_score,
            urgency=decay.urgency,
            document_age_days=decay.document_age_days,
            decay_details=decay,
            recommendations=recommendations,
            summary=summary,
        )

    def audit_document(
        self,
        content: str,
        title: Optional[str] = None,
        target_query: Optional[str] = None,
        publication_date: Optional[str] = None,
        topic_category: Optional[TopicFreshnessCategory] = None,
        reference_year: int = 2026,
        competitor_corpus: Optional[List[str]] = None,
    ) -> InformationGainAuditResponse:
        """Run complete Information Gain, Fact Density, Freshness, and LLM Quotability audit."""
        sentences = self._split_sentences(content)
        fact_metrics = self.extract_facts(content, sentences=sentences)
        fluff_audit = self.audit_fluff(content, sentences=sentences)
        structured = self.detect_structured_elements(content)

        # Content decay and freshness evaluation
        decay_result: Optional[ContentDecayResult] = None
        has_outdated = len(self.detect_outdated_signals(content, reference_year)) > 0
        if publication_date or topic_category or has_outdated:
            cat = topic_category or TopicFreshnessCategory.RAPID_EVOLUTION
            decay_result = self.evaluate_content_decay(
                content=content,
                topic_category=cat,
                publication_date=publication_date,
                reference_year=reference_year,
            )

        # Comparative corpus if provided
        corpus_comp: Optional[CorpusComparisonResult] = None
        if competitor_corpus and len(competitor_corpus) > 0:
            corpus_comp = self.compare_corpus(content, competitor_corpus)
            info_gain_score = corpus_comp.information_gain_score
            info_gain_band = corpus_comp.information_gain_band
        else:
            # Standalone document information gain heuristic based on fact density and absence of fluff
            # Standalone score: 50% fact quotability, 30% fluff cleanliness, 20% structural richness
            struct_score = min(100.0, (structured["tables"] * 25.0) + (min(structured["list_items"], 10) * 4.0) + (structured["definitions"] * 15.0))
            info_gain_score = round(
                (fact_metrics.quotability_index * 0.50)
                + (fluff_audit.fluff_cleanliness_score * 0.30)
                + (struct_score * 0.20),
                2,
            )
            if info_gain_score >= 80.0:
                info_gain_band = InformationGainBand.EXCEPTIONAL
            elif info_gain_band_score := info_gain_score >= 65.0:
                info_gain_band = InformationGainBand.HIGH
            elif info_gain_score >= 45.0:
                info_gain_band = InformationGainBand.MODERATE
            else:
                info_gain_band = InformationGainBand.LOW

        # LLM Quotability Score: incorporates fact density, zero fluff, and clear structured blocks
        quotability_score = round(
            (fact_metrics.quotability_index * 0.60)
            + (fluff_audit.fluff_cleanliness_score * 0.25)
            + (min(100.0, (structured["definitions"] * 25.0) + (structured["tables"] * 20.0)) * 0.15),
            2,
        )

        # AI Overview Inclusion Probability: Google AIO favors crisp definition/table blocks + empirical stats
        aio_prob = round(
            (quotability_score * 0.55)
            + (info_gain_score * 0.35)
            + (10.0 if structured["tables"] > 0 or structured["definitions"] > 0 else 0.0),
            2,
        )
        aio_prob = max(0.0, min(100.0, aio_prob))

        # Formulate actionable recommendations
        recommendations: List[str] = []
        if fact_metrics.facts_per_100_words < 1.5:
            recommendations.append(
                f"Low factual evidence density ({fact_metrics.facts_per_100_words} facts/100 words). Inject quantitative metrics, specific benchmark numbers, and primary research studies."
            )
        if fluff_audit.fluff_count > 0:
            top_fluff = [f"'{f.phrase}'" for f in fluff_audit.fluff_instances[:3]]
            recommendations.append(
                f"Eliminate {fluff_audit.fluff_count} detected AI boilerplate phrases ({', '.join(top_fluff)}). Replace with direct domain-specific explanations."
            )
        if decay_result and decay_result.urgency in (DecayUrgency.CRITICAL_REFRESH, DecayUrgency.SCHEDULED_UPDATE):
            recommendations.append(
                f"Content exhibits {decay_result.urgency.value} decay risk ({decay_result.decay_risk_score}/100). Refresh {len(decay_result.outdated_signals)} outdated signals and update temporal anchors to {reference_year}."
            )
        if structured["tables"] == 0:
            recommendations.append(
                "Add structured markdown data tables comparing specifications, benchmark results, or feature trade-offs to trigger Google AI Overview tabular extraction."
            )
        if structured["definitions"] == 0:
            recommendations.append(
                "Include concise definition blocks (e.g. 'What is X: [Definition]') in opening sections to serve as zero-click answer snippets."
            )
        if corpus_comp and corpus_comp.information_gain_band in (InformationGainBand.LOW, InformationGainBand.MODERATE):
            recommendations.append(
                f"Document exhibits high overlap ({round(corpus_comp.corpus_overlap_ratio * 100, 1)}%) with competitor consensus. Add proprietary case studies, primary data, and unique counter-intuitive angles."
            )
        if not recommendations:
            recommendations.append(
                "Document meets top-tier Information Gain and Fact-Density criteria. Maintain current empirical rigor and formatting structure."
            )

        return InformationGainAuditResponse(
            title=title,
            target_query=target_query,
            fact_metrics=fact_metrics,
            fluff_audit=fluff_audit,
            quotability_score=quotability_score,
            ai_overview_inclusion_probability=aio_prob,
            information_gain_score=info_gain_score,
            information_gain_band=info_gain_band,
            corpus_comparison=corpus_comp,
            decay_result=decay_result,
            structured_elements_detected=structured,
            actionable_recommendations=recommendations,
        )

    def compare_competitors(
        self,
        target_content: str,
        competitor_contents: List[str],
        target_query: Optional[str] = None,
    ) -> InformationGainCompareResponse:
        """Compare target content against multiple competitor documents."""
        comparison = self.compare_corpus(target_content, competitor_contents)

        target_facts = self.extract_facts(target_content)
        comp_facts = [self.extract_facts(c) for c in competitor_contents]

        avg_comp_words = (
            sum(cf.total_words for cf in comp_facts) / len(comp_facts) if comp_facts else 0.0
        )
        avg_comp_fact_density = (
            sum(cf.facts_per_100_words for cf in comp_facts) / len(comp_facts) if comp_facts else 1.0
        )

        if avg_comp_fact_density > 0:
            advantage = round(target_facts.facts_per_100_words / avg_comp_fact_density, 2)
        elif target_facts.facts_per_100_words > 0:
            advantage = round(max(1.5, target_facts.facts_per_100_words), 2)
        else:
            advantage = 1.0


        # Identify shared consensus topics (words common across all competitors and target)
        target_words_set = set(self._tokenize(target_content)) - self.STOPWORDS
        shared = target_words_set.copy()
        for c in competitor_contents:
            c_set = set(self._tokenize(c)) - self.STOPWORDS
            shared.intersection_update(c_set)

        consensus_topics = [w for w in sorted(list(shared)) if len(w) > 4][:8]

        recommendations = []
        if advantage < 1.0:
            recommendations.append(
                f"Competitors average {round(avg_comp_fact_density, 2)} facts per 100 words vs target {target_facts.facts_per_100_words}. Increase data density to outrank competitors."
            )
        if comparison.information_gain_band in (InformationGainBand.LOW, InformationGainBand.MODERATE):
            recommendations.append(
                "Incorporate novel empirical findings or original tests to differentiate from competitor consensus."
            )
        else:
            recommendations.append(
                "Target achieves strong Information Gain advantage over competitor cohort. Monitor SERP for AI Overview inclusion."
            )

        return InformationGainCompareResponse(
            target_query=target_query,
            competitor_count=len(competitor_contents),
            target_word_count=target_facts.total_words,
            average_competitor_word_count=round(avg_comp_words, 1),
            comparison=comparison,
            fact_density_advantage=advantage,
            shared_consensus_topics=consensus_topics,
            differentiating_facets=comparison.unique_angles,
            recommendations=recommendations,
        )

    def get_catalog(self) -> InformationGainCatalogResponse:
        """Return reference guide on Information Gain patents, clichés, and GEO heuristics."""
        return InformationGainCatalogResponse(
            patent_principles={
                "US_10956521": "Contextual document ranking based on information gain score: assesses additional information provided to user after reviewing prior documents.",
                "US_11599576": "Determines whether a second document provides new factual insights relative to a first document, discounting repetitive consensus text.",
                "Consensus_Discounting": "Search engines down-weight documents that merely regurgitate shared unigram/bigram distributions of top-ranked results.",
                "Originality_Premium": "Content presenting proprietary datasets, novel benchmarks, or primary research receives preferential ranking.",
            },
            fluff_phrase_categories={
                "preamble_filler": [
                    "in today's fast-paced digital world",
                    "when it comes to",
                    "it goes without saying that",
                    "at the end of the day",
                    "first and foremost",
                ],
                "synthetic_transition": [
                    "delve into",
                    "deep dive into",
                    "unlock the power of",
                    "harness the power of",
                    "without further ado",
                ],
                "superficial_intensifier": [
                    "game changer",
                    "revolutionary",
                    "plethora of",
                    "rich tapestry",
                    "crucial role",
                    "cutting-edge",
                ],
                "cliche_metaphor": [
                    "double-edged sword",
                    "tip of the iceberg",
                    "silver bullet",
                    "low-hanging fruit",
                    "paradigm shift",
                ],
            },
            fact_extraction_heuristics={
                "percentages": "Matches exact statistical rates (e.g. 45.2%).",
                "currencies": "Matches financial data in USD, EUR, GBP with scale modifiers (million, billion).",
                "benchmarks": "Matches comparative rate of change statements (increased by 25%).",
                "study_citations": "Matches named academic, corporate, or institutional research reports.",
                "temporal_anchors": "Matches specific year and quarter references (2024-2026, Q3 2025).",
            },
            geo_ai_overview_scoring_criteria={
                "BLUF_direct_answer": "High-density answers placed in the first 60 words.",
                "tabular_data": "Structured markdown comparison tables receive highest extraction rate.",
                "fact_quotability": "Quotable sentences with unambiguous entity-attribute-value triples.",
                "low_fluff_density": "Less than 5% of sentences containing generic filler words.",
            },
            qdf_half_life_benchmarks={
                "breaking_news": {"half_life_days": 7, "description": "High volatility topics decaying exponentially within days"},
                "rapid_evolution": {"half_life_days": 90, "description": "Tech, AI, and SEO domains requiring quarterly updates"},
                "cyclical_annual": {"half_life_days": 365, "description": "Tax laws, annual strategy guides, yearly rankings"},
                "evergreen": {"half_life_days": 1095, "description": "Foundational physics, math, and historical overviews"},
            },
            outdated_signal_patterns={
                "obsolete_projections": "Forward-looking phrasing targeting elapsed years (e.g. 'upcoming in 2022')",
                "stale_temporal_fillers": "Vague temporal references (e.g. 'as of recently', 'in recent times')",
                "obsolete_year_anchors": "Historical years <= reference_year - 2 in present-tense contexts",
            },
            best_practices=[
                "Lead with empirical data points rather than introductory throat-clearing.",
                "Provide proprietary testing data, survey results, or internal engineering metrics.",
                "Format comparisons in markdown tables with clear column headers.",
                "Avoid rhetorical questions and hyperbolic buzzwords.",
                "Cite primary sources with dates and methodological details.",
                "Establish explicit publication and last-updated timestamps to maintain QDF freshness trust.",
                "Conduct quarterly audits on rapid-evolution technical content to purge elapsed temporal anchors.",
            ],
        )

