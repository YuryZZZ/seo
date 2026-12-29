"""
Enterprise Voice Search Optimization, Conversational AI Assistant, SSML & Speakable Schema Platform.
Provides voice query intent classification, 5W1H conversational query expansion,
speech token phonetic normalization, direct concise answer synthesis (29-35 words),
speech readability diagnostics, W3C SSML 1.1 markup generation, and Google Speakable Schema JSON-LD.
"""

from __future__ import annotations

import json
import math
import re
from typing import Any, Dict, List, Optional, Tuple

try:
    from .api.schemas import (
        VoiceIntentType,
        VoicePlatform,
        SpeakableSelectorType,
        VoiceReadinessTier,
        VoiceAuditRequest,
        VoiceAuditResponse,
        VoiceAnswerRequest,
        VoiceAnswerResponse,
        SpeakableSchemaRequest,
        SpeakableSchemaResponse,
        SsmlGenerateRequest,
        SsmlGenerateResponse,
        VoiceQueryExpandRequest,
        VoiceQueryExpandResponse,
        VoiceStandardsResponse,
    )
except ImportError:  # pragma: no cover
    try:
        from api.schemas import (
            VoiceIntentType,
            VoicePlatform,
            SpeakableSelectorType,
            VoiceReadinessTier,
            VoiceAuditRequest,
            VoiceAuditResponse,
            VoiceAnswerRequest,
            VoiceAnswerResponse,
            SpeakableSchemaRequest,
            SpeakableSchemaResponse,
            SsmlGenerateRequest,
            SsmlGenerateResponse,
            VoiceQueryExpandRequest,
            VoiceQueryExpandResponse,
            VoiceStandardsResponse,
        )
    except ImportError:  # pragma: no cover
        from src.api.schemas import (
            VoiceIntentType,
            VoicePlatform,
            SpeakableSelectorType,
            VoiceReadinessTier,
            VoiceAuditRequest,
            VoiceAuditResponse,
            VoiceAnswerRequest,
            VoiceAnswerResponse,
            SpeakableSchemaRequest,
            SpeakableSchemaResponse,
            SsmlGenerateRequest,
            SsmlGenerateResponse,
            VoiceQueryExpandRequest,
            VoiceQueryExpandResponse,
            VoiceStandardsResponse,
        )


class VoiceSearchOptimizer:
    """
    Legacy prototype module for optimizing content for Voice Search and Conversational AI.
    Preserved for 100% backward compatibility.
    """

    def __init__(self):
        self.question_modifiers = ["who", "what", "where", "when", "why", "how", "can", "do", "does", "is", "are"]
        self.action_modifiers = ["best", "near me", "review", "price", "buy", "how to"]

    def analyze_voice_queries(self, keyword: str) -> List[str]:
        """Generates conversational, long-tail queries typical of voice search."""
        queries = []
        keyword_lower = keyword.lower()
        templates = [
            f"what is the best {keyword_lower}",
            f"how do I use {keyword_lower}",
            f"where can I find {keyword_lower} near me",
            f"why is {keyword_lower} important",
            f"can you tell me about {keyword_lower}",
            f"how much does {keyword_lower} cost",
            f"what are the benefits of {keyword_lower}",
        ]
        queries.extend(templates)
        return queries

    def extract_question_keywords(self, keyword: str) -> Dict[str, List[str]]:
        """Extracts and categorizes question-based variations using who/what/where/when/why/how."""
        categorized = {modifier: [] for modifier in self.question_modifiers}
        keyword_clean = keyword.lower()
        categorized["what"].append(f"what is {keyword_clean}")
        categorized["how"].append(f"how to do {keyword_clean}")
        categorized["where"].append(f"where to get {keyword_clean}")
        categorized["why"].append(f"why use {keyword_clean}")
        categorized["when"].append(f"when to use {keyword_clean}")
        categorized["who"].append(f"who needs {keyword_clean}")
        categorized["can"].append(f"can {keyword_clean} help me")
        return {k: v for k, v in categorized.items() if v}

    def optimize_for_voice_answer(self, content: str, question: str) -> Dict[str, Any]:
        """Formats content into a direct, concise answer suitable for voice assistants."""
        words = content.split()
        concise_answer = " ".join(words[:35])
        if len(words) > 35:
            concise_answer = concise_answer.rstrip(".,;") + "..."
        word_count = len(concise_answer.split())
        return {
            "question": question,
            "direct_answer": concise_answer,
            "word_count": word_count,
            "readability": "Conversational",
            "is_optimal_length": 20 <= word_count <= 40,
        }

    def create_conversational_content(self, content: str) -> str:
        """Converts formal/written content into a more natural, conversational tone."""
        replacements = {
            r"\bfurthermore\b": "and",
            r"\bhowever\b": "but",
            r"\btherefore\b": "so",
            r"\bit is recommended\b": "you should",
            r"\bone must\b": "you need to",
            r"\badditionally\b": "also",
            r"\bin order to\b": "to",
            r"\butilize\b": "use",
        }
        conversational = content
        for formal, informal in replacements.items():
            conversational = re.sub(formal, informal, conversational, flags=re.IGNORECASE)
        return conversational

    def format_for_speakable_schema(self, content: str = None, css_selectors: List[str] = None) -> str:
        """Generates JSON-LD Speakable markup."""
        speakable_data = {
            "@context": "https://schema.org/",
            "@type": "WebPage",
            "speakable": {
                "@type": "SpeakableSpecification",
            },
        }
        if css_selectors:
            speakable_data["speakable"]["cssSelector"] = css_selectors
        else:
            speakable_data["speakable"]["cssSelector"] = ["#voice-answer", ".featured-snippet", "headline", "summary"]
        return json.dumps(speakable_data, indent=2)

    def analyze_voice_serp(self, keyword: str) -> Dict[str, Any]:
        """Simulates analysis of the SERP for voice-search opportunities."""
        is_local = any(modifier in keyword.lower() for modifier in ["near me", "in", "city", "local"])
        is_question = any(keyword.lower().startswith(q) for q in self.question_modifiers)
        return {
            "keyword": keyword,
            "has_featured_snippet": True,
            "featured_snippet_type": "paragraph" if not is_local else "list",
            "has_local_pack": is_local,
            "has_people_also_ask": True,
            "voice_search_readiness_score": 90 if is_question else 75,
            "recommendation": (
                "Target the paragraph featured snippet with a 30-word direct answer."
                if not is_local
                else "Ensure Google Business Profile is fully optimized for local voice queries."
            ),
        }

    def get_voice_search_report(self, keyword: str, sample_content: str = "") -> Dict[str, Any]:
        """Compiles a comprehensive voice search optimization report."""
        report = {
            "keyword": keyword,
            "voice_queries": self.analyze_voice_queries(keyword),
            "question_variations": self.extract_question_keywords(keyword),
            "serp_analysis": self.analyze_voice_serp(keyword),
            "schema_markup": json.loads(self.format_for_speakable_schema()),
        }
        if sample_content:
            main_question = report["voice_queries"][0] if report["voice_queries"] else f"What is {keyword}?"
            report["content_optimization"] = self.optimize_for_voice_answer(sample_content, main_question)
            report["conversational_version"] = self.create_conversational_content(sample_content)
        return report


class EnterpriseVoiceSearchEngine:
    """
    Enterprise-grade engine for Voice Search Optimization, Conversational AI Assistants,
    Speech Readability, W3C SSML 1.1 Generation, and Google SpeakableSchema.
    """

    CONVERSATIONAL_REPLACEMENTS: Dict[str, str] = {
        r"\bfurthermore\b": "also",
        r"\bmoreover\b": "plus",
        r"\bhowever\b": "but",
        r"\btherefore\b": "so",
        r"\bthus\b": "so",
        r"\bhence\b": "so",
        r"\bit is recommended (?:that you|to)\b": "you should",
        r"\bit is recommended\b": "you should",
        r"\bit is imperative (?:that you|to)\b": "you must",
        r"\bone must\b": "you need to",
        r"\badditionally\b": "also",
        r"\bin order to\b": "to",
        r"\butilize\b": "use",
        r"\bcommence\b": "start",
        r"\bterminate\b": "end",
        r"\bsubsequently\b": "then",
        r"\bconsequently\b": "as a result",
        r"\bin the event that\b": "if",
        r"\bprior to\b": "before",
        r"\bwith respect to\b": "about",
        r"\bin light of\b": "because of",
    }

    PHONETIC_EXPANSIONS: List[Tuple[str, str]] = [
        (r"\$(\d+(?:\.\d{2})?)\s*M\b", r"\1 million dollars"),
        (r"\$(\d+(?:\.\d{2})?)\s*B\b", r"\1 billion dollars"),
        (r"\$(\d+(?:\.\d{2})?)\s*K\b", r"\1 thousand dollars"),
        (r"\$(\d+)", r"\1 dollars"),
        (r"(\d+)%", r"\1 percent"),
        (r"\bAI\b", "A I"),
        (r"\bSEO\b", "S E O"),
        (r"\bGEO\b", "G E O"),
        (r"\bSERP\b", "S E R P"),
        (r"\bFAQ\b", "F A Q"),
        (r"\bURL\b", "U R L"),
        (r"\bAPI\b", "A P I"),
        (r"\bCTR\b", "C T R"),
        (r"\bINP\b", "I N P"),
        (r"\bLCP\b", "L C P"),
        (r"\bCLS\b", "C L S"),
        (r"\be\.g\.,?\s*", "for example, "),
        (r"\be\.g\.", "for example"),
        (r"\bi\.e\.,?\s*", "that is, "),
        (r"\bi\.e\.", "that is"),
        (r"\betc\.,?\s*", "and so on, "),
        (r"\betc\.", "and so on"),
        (r"\bvs\.?\s*", "versus "),
        (r"\bvs\b", "versus"),
    ]

    QUESTION_WORDS = ["who", "what", "where", "when", "why", "how", "can", "could", "should", "is", "are", "do", "does"]

    LOCAL_TRIGGERS = [
        "near me", "nearby", "closest", "in the area", "directions to", "where is",
        "open now", "hours of", "phone number for", "address for", "store near",
    ]

    ACTION_TRIGGERS = [
        "buy", "order", "purchase", "call", "schedule", "book", "hire",
        "reserve", "download", "install", "price of", "cost of", "how much",
    ]

    COMPARISON_TRIGGERS = [
        "vs", "versus", "difference between", "better than", "or",
        "compared to", "compare", "alternative to", "best of",
    ]

    NAVIGATIONAL_TRIGGERS = [
        "login", "log in", "sign in", "portal", "website", "homepage",
        "official page", "dashboard", "account page", "app",
    ]

    @classmethod
    def classify_intent(cls, query: str) -> VoiceIntentType:
        """Determines the voice query intent."""
        if not query:
            return VoiceIntentType.INFORMATIONAL_QUESTION
        q_lower = query.lower().strip()

        # Check local triggers first
        for loc in cls.LOCAL_TRIGGERS:
            if loc in q_lower:
                return VoiceIntentType.LOCAL_DISCOVERY

        # Check action / transaction
        for act in cls.ACTION_TRIGGERS:
            if re.search(r"\b" + re.escape(act) + r"\b", q_lower):
                return VoiceIntentType.ACTION_TRANSACTION

        # Check comparison
        for comp in cls.COMPARISON_TRIGGERS:
            if re.search(r"\b" + re.escape(comp) + r"\b", q_lower):
                return VoiceIntentType.COMPARISON

        # Check navigational
        for nav in cls.NAVIGATIONAL_TRIGGERS:
            if re.search(r"\b" + re.escape(nav) + r"\b", q_lower):
                return VoiceIntentType.NAVIGATIONAL

        # Default to informational question
        return VoiceIntentType.INFORMATIONAL_QUESTION

    @classmethod
    def count_syllables(cls, word: str) -> int:
        """Estimates syllable count using phonetic heuristics."""
        word_clean = re.sub(r"[^a-zA-Z]", "", word).lower()
        if not word_clean:
            return 1
        if len(word_clean) <= 3:
            return 1

        # Count vowel groups
        vowels = "aeiouy"
        count = 0
        prev_is_vowel = False
        for char in word_clean:
            is_vowel = char in vowels
            if is_vowel and not prev_is_vowel:
                count += 1
            prev_is_vowel = is_vowel

        # Silent e at end
        if word_clean.endswith("e") and not word_clean.endswith("le") and count > 1:
            count -= 1

        return max(1, count)

    @classmethod
    def rewrite_conversational(cls, text: str) -> str:
        """Converts formal writing into spoken conversational style."""
        rewritten = text
        for formal_pattern, replacement in cls.CONVERSATIONAL_REPLACEMENTS.items():
            rewritten = re.sub(formal_pattern, replacement, rewritten, flags=re.IGNORECASE)
        return rewritten

    @classmethod
    def normalize_spoken_text(cls, text: str) -> str:
        """Normalizes numbers, currencies, percentages, and abbreviations for TTS."""
        normalized = text
        for pattern, replacement in cls.PHONETIC_EXPANSIONS:
            normalized = re.sub(pattern, replacement, normalized, flags=re.IGNORECASE)
        return normalized

    @classmethod
    def split_sentences(cls, text: str) -> List[str]:
        """Splits text into cleaned sentences."""
        raw_sentences = re.split(r"(?<=[.!?])\s+", text.strip())
        return [s.strip() for s in raw_sentences if s.strip()]

    @classmethod
    def calculate_speech_readability(cls, text: str) -> Dict[str, Any]:
        """Calculates Flesch-Kincaid Grade Level and cadence metrics for speech."""
        sentences = cls.split_sentences(text)
        if not sentences:
            return {
                "total_words": 0,
                "average_sentence_length": 0.0,
                "flesch_kincaid_grade": 0.0,
                "phonetic_difficulty_score": 0.0,
                "run_on_sentence_count": 0,
                "polysyllabic_words_count": 0,
                "conversational_tone_score": 50.0,
            }

        words = re.findall(r"\b[a-zA-Z0-9'-]+\b", text)
        total_words = len(words)
        if total_words == 0:
            return {
                "total_words": 0,
                "average_sentence_length": 0.0,
                "flesch_kincaid_grade": 0.0,
                "phonetic_difficulty_score": 0.0,
                "run_on_sentence_count": 0,
                "polysyllabic_words_count": 0,
                "conversational_tone_score": 50.0,
            }

        sentence_count = len(sentences)
        avg_sentence_len = total_words / max(1, sentence_count)

        syllable_counts = [cls.count_syllables(w) for w in words]
        total_syllables = sum(syllable_counts)
        avg_syllables_per_word = total_syllables / total_words

        # Flesch-Kincaid Grade Level: 0.39 * (words / sentences) + 11.8 * (syllables / words) - 15.59
        fk_grade = 0.39 * avg_sentence_len + 11.8 * avg_syllables_per_word - 15.59
        fk_grade = max(0.0, round(fk_grade, 2))

        # Count run-on sentences (>28 words)
        run_on_count = sum(1 for s in sentences if len(s.split()) > 28)

        # Count polysyllabic words (>= 4 syllables)
        polysyllabic_count = sum(1 for s in syllable_counts if s >= 4)

        # Phonetic difficulty score (0 to 100)
        poly_density = (polysyllabic_count / total_words) * 100.0
        run_on_density = (run_on_count / sentence_count) * 100.0
        phonetic_difficulty = min(100.0, round(avg_syllables_per_word * 25.0 + poly_density * 2.0 + run_on_density * 0.3, 1))

        # Conversational tone score (0 to 100)
        lower_text = text.lower()
        conversational_markers = [
            r"\byou\b", r"\byour\b", r"\byou're\b", r"\byou'll\b", r"\bwe\b", r"\bour\b",
            r"\bwe're\b", r"\bit's\b", r"\bdon't\b", r"\bcan't\b", r"\bhere's\b", r"\bthere's\b",
        ]
        marker_hits = sum(len(re.findall(pat, lower_text)) for pat in conversational_markers)
        marker_density = (marker_hits / total_words) * 100.0
        conversational_score = min(100.0, round(50.0 + marker_density * 8.0, 1))

        return {
            "total_words": total_words,
            "average_sentence_length": round(avg_sentence_len, 1),
            "flesch_kincaid_grade": fk_grade,
            "phonetic_difficulty_score": phonetic_difficulty,
            "run_on_sentence_count": run_on_count,
            "polysyllabic_words_count": polysyllabic_count,
            "conversational_tone_score": conversational_score,
        }

    @classmethod
    def extract_direct_answer(
        cls,
        content: str,
        question: str,
        max_words: int = 35,
        conversational_rewrite: bool = True,
        expand_speech_tokens: bool = True,
    ) -> VoiceAnswerResponse:
        """Extracts and formats an optimal direct voice answer (20-40 words, ideal 29-35)."""
        clean_text = content.strip()
        conv_text = cls.rewrite_conversational(clean_text) if conversational_rewrite else clean_text
        norm_text = cls.normalize_spoken_text(conv_text) if expand_speech_tokens else conv_text

        sentences = cls.split_sentences(conv_text)
        candidate_words: List[str] = []

        if sentences:
            # Greedily take full sentences up to max_words
            for s in sentences:
                s_words = s.split()
                if not candidate_words:
                    candidate_words.extend(s_words)
                elif len(candidate_words) + len(s_words) <= max_words:
                    candidate_words.extend(s_words)
                else:
                    break

        if not candidate_words:
            candidate_words = conv_text.split()[:max_words]

        # Truncate if exceeds max_words
        if len(candidate_words) > max_words:
            truncated = " ".join(candidate_words[:max_words]).rstrip(".,;:") + "..."
        else:
            truncated = " ".join(candidate_words)
            if not truncated.endswith((".", "!", "?")):
                truncated += "."

        word_count = len(truncated.split())
        is_optimal = 20 <= word_count <= 40
        speech_duration = round(word_count / 2.5, 1)

        return VoiceAnswerResponse(
            question=question,
            direct_answer=truncated,
            word_count=word_count,
            is_optimal_length=is_optimal,
            speech_duration_seconds=speech_duration,
            conversational_text=conv_text,
            normalized_speech_text=norm_text,
        )

    @classmethod
    def generate_speakable_schema(
        cls,
        url: str,
        page_title: str,
        headline: Optional[str] = None,
        css_selectors: Optional[List[str]] = None,
        xpaths: Optional[List[str]] = None,
        selector_type: SpeakableSelectorType = SpeakableSelectorType.CSS_SELECTOR,
    ) -> SpeakableSchemaResponse:
        """Generates Google-compliant Schema.org SpeakableSpecification markup."""
        warnings: List[str] = []
        applied_selectors: List[str] = []

        if selector_type == SpeakableSelectorType.CSS_SELECTOR:
            if css_selectors:
                applied_selectors = [s.strip() for s in css_selectors if s.strip()]
            else:
                applied_selectors = ["#voice-answer", ".speakable-summary", "h1", "article > p:first-of-type"]

            if len(applied_selectors) > 5:
                warnings.append("Google recommends limiting speakable cssSelector targets to 2-4 primary sections.")

            speakable_block = {
                "@type": "SpeakableSpecification",
                "cssSelector": applied_selectors,
            }
        else:
            if xpaths:
                applied_selectors = [x.strip() for x in xpaths if x.strip()]
            else:
                applied_selectors = ["/html/head/title", "//*[@id='voice-answer']", "//article/p[1]"]

            if len(applied_selectors) > 5:
                warnings.append("Google recommends limiting speakable xpath targets to 2-4 primary sections.")

            speakable_block = {
                "@type": "SpeakableSpecification",
                "xpath": applied_selectors,
            }

        effective_headline = headline or page_title

        schema_json = {
            "@context": "https://schema.org",
            "@type": "WebPage",
            "name": page_title,
            "headline": effective_headline,
            "url": url,
            "speakable": speakable_block,
        }

        markup_string = (
            '<script type="application/ld+json">\n'
            + json.dumps(schema_json, indent=2)
            + "\n</script>"
        )

        is_compliant = len(applied_selectors) > 0 and len(warnings) == 0

        return SpeakableSchemaResponse(
            schema_json_ld=schema_json,
            schema_markup_string=markup_string,
            used_selectors=applied_selectors,
            selector_type=selector_type,
            google_speakable_compliant=is_compliant,
            validation_warnings=warnings,
        )

    @classmethod
    def generate_ssml(
        cls,
        text: str,
        speaking_rate: str = "medium",
        pitch: str = "medium",
        add_sentence_breaks: bool = True,
        break_time_ms: int = 350,
        emphasize_keywords: Optional[List[str]] = None,
    ) -> SsmlGenerateResponse:
        """Generates W3C SSML 1.1 markup with prosody, pauses, and emphasis."""
        valid_rates = {"x-slow", "slow", "medium", "fast", "x-fast"}
        valid_pitches = {"x-low", "low", "medium", "high", "x-high"}

        effective_rate = speaking_rate if speaking_rate in valid_rates else "medium"
        effective_pitch = pitch if pitch in valid_pitches else "medium"

        clean_text = text.strip()
        sentences = cls.split_sentences(clean_text)
        if not sentences:
            sentences = [clean_text] if clean_text else [""]

        words = clean_text.split()
        total_words = len(words)

        rate_multipliers = {
            "x-slow": 0.6,
            "slow": 0.8,
            "medium": 1.0,
            "fast": 1.25,
            "x-fast": 1.5,
        }
        multiplier = rate_multipliers.get(effective_rate, 1.0)
        base_seconds = (total_words / 2.5) / multiplier
        pauses_seconds = ((len(sentences) - 1) * (break_time_ms / 1000.0)) if add_sentence_breaks else 0.0
        total_duration = round(base_seconds + pauses_seconds, 1)

        ssml_sentences = []
        for s in sentences:
            s_content = s
            if emphasize_keywords:
                for kw in emphasize_keywords:
                    if kw.strip():
                        pat = re.compile(r"\b(" + re.escape(kw.strip()) + r")\b", re.IGNORECASE)
                        s_content = pat.sub(r'<emphasis level="moderate">\1</emphasis>', s_content)
            ssml_sentences.append(f"<s>{s_content}</s>")

        break_tag = f'<break time="{break_time_ms}ms"/>\n      ' if add_sentence_breaks else "\n      "
        joined_sentences = break_tag.join(ssml_sentences)

        ssml_markup = (
            "<speak>\n"
            f'  <prosody rate="{effective_rate}" pitch="{effective_pitch}">\n'
            "    <p>\n"
            f"      {joined_sentences}\n"
            "    </p>\n"
            "  </prosody>\n"
            "</speak>"
        )

        return SsmlGenerateResponse(
            ssml_markup=ssml_markup,
            plain_text=clean_text,
            estimated_audio_duration_seconds=total_duration,
            sentence_count=len(sentences),
            speaking_rate=effective_rate,
        )

    @classmethod
    def expand_queries(
        cls,
        keyword: str,
        include_assistant_triggers: bool = True,
        include_local_variations: bool = True,
        include_comparison_queries: bool = True,
    ) -> VoiceQueryExpandResponse:
        """Expands a root topic into conversational questions, assistant triggers, and local variants."""
        kw_clean = keyword.strip()
        kw_lower = kw_clean.lower()

        question_groups: Dict[str, List[str]] = {
            "what": [
                f"what is {kw_lower}",
                f"what are the key benefits of {kw_lower}",
                f"what does {kw_lower} mean",
            ],
            "how": [
                f"how does {kw_lower} work",
                f"how do I use {kw_lower}",
                f"how to get started with {kw_lower}",
            ],
            "why": [
                f"why is {kw_lower} important",
                f"why should I choose {kw_lower}",
            ],
            "where": [
                f"where can I find {kw_lower}",
                f"where is {kw_lower} used",
            ],
            "when": [
                f"when should you use {kw_lower}",
                f"when is {kw_lower} needed",
            ],
            "who": [
                f"who needs {kw_lower}",
                f"who provides the best {kw_lower}",
            ],
            "can": [
                f"can {kw_lower} help my business",
                f"can I do {kw_lower} myself",
            ],
        }

        assistant_queries: List[str] = []
        if include_assistant_triggers:
            assistant_queries = [
                f"Hey Google, what is {kw_lower}?",
                f"Hey Google, how does {kw_lower} work?",
                f"Alexa, tell me about {kw_lower}",
                f"Alexa, find the best {kw_lower}",
                f"Siri, where can I learn {kw_lower}?",
            ]

        local_queries: List[str] = []
        if include_local_variations:
            local_queries = [
                f"find {kw_lower} near me",
                f"best {kw_lower} service nearby",
                f"top rated {kw_lower} open now",
                f"where can I get {kw_lower} in my area",
            ]

        action_queries: List[str] = [
            f"how much does {kw_lower} cost",
            f"buy {kw_lower} online",
            f"schedule {kw_lower} consultation",
            f"pricing for {kw_lower}",
        ]

        comparison_queries: List[str] = []
        if include_comparison_queries:
            comparison_queries = [
                f"{kw_lower} vs alternatives",
                f"what is the difference between {kw_lower} and competitors",
                f"is {kw_lower} better than traditional options",
            ]

        total = sum(len(v) for v in question_groups.values()) + len(assistant_queries) + len(local_queries) + len(action_queries) + len(comparison_queries)

        return VoiceQueryExpandResponse(
            keyword=kw_clean,
            total_queries=total,
            question_queries=question_groups,
            assistant_queries=assistant_queries,
            local_queries=local_queries,
            action_queries=action_queries,
            comparison_queries=comparison_queries,
        )

    @classmethod
    def audit_voice_readiness(
        cls,
        content: str,
        target_query: Optional[str] = None,
        css_selectors: Optional[List[str]] = None,
        target_platform: VoicePlatform = VoicePlatform.GOOGLE_ASSISTANT,
    ) -> VoiceAuditResponse:
        """Audits content for speech readiness, voice intent, cadence, and Schema.org compliance."""
        intent = cls.classify_intent(target_query or content[:100])
        readability = cls.calculate_speech_readability(content)

        sentences = cls.split_sentences(content)
        # Direct answer evaluation (lead answer across first 1-2 sentences up to 40 words)
        direct_sentences: List[str] = []
        direct_words_count = 0
        for s in sentences[:2]:
            sw = len(s.split())
            if not direct_sentences:
                direct_sentences.append(s)
                direct_words_count += sw
            elif direct_words_count + sw <= 42:
                direct_sentences.append(s)
                direct_words_count += sw
            else:
                break

        has_direct_answer = 18 <= direct_words_count <= 48
        direct_word_count = direct_words_count

        # Recommended CSS selectors
        selectors = css_selectors or ["#voice-answer", ".speakable-summary", "h1", "article p:first-of-type"]

        fk = readability["flesch_kincaid_grade"]

        # Composite Voice Readiness Scoring (0 to 100)
        if readability["total_words"] == 0:
            score_direct = 0.0
            score_readability = 0.0
            score_phonetic = 0.0
            score_conv = 0.0
            score_schema = 0.0
            composite_score = 0.0
        else:
            # Factor 1: Direct Answer Length & Presence (25%)
            if has_direct_answer:
                if 25 <= direct_words_count <= 38:
                    score_direct = 25.0
                else:
                    score_direct = 20.0
            else:
                score_direct = 10.0 if direct_words_count > 0 else 0.0

            # Factor 2: Flesch-Kincaid Speech Readability Grade (25%)
            # Optimal speech grade is <= 8.5 (plain conversational language)
            if fk <= 8.5:
                score_readability = 25.0
            elif 8.5 < fk <= 10.5:
                score_readability = 20.0
            elif 10.5 < fk <= 12.5:
                score_readability = 14.0
            else:
                score_readability = 8.0

            # Factor 3: Phonetic Ease / Low Penalty (20%)
            p_diff = readability["phonetic_difficulty_score"]
            score_phonetic = max(0.0, 20.0 - (p_diff * 0.2))

            # Factor 4: Conversational Tone (15%)
            conv_score = readability["conversational_tone_score"]
            score_conv = (conv_score / 100.0) * 15.0

            # Factor 5: Speakable Selectors / Structure (15%)
            score_schema = 15.0 if selectors else 5.0

            composite_score = round(score_direct + score_readability + score_phonetic + score_conv + score_schema, 1)
            composite_score = min(100.0, max(0.0, composite_score))

        # Readiness Tier
        if composite_score >= 85.0:
            tier = VoiceReadinessTier.OPTIMAL
        elif composite_score >= 70.0:
            tier = VoiceReadinessTier.ACCEPTABLE
        elif composite_score >= 50.0:
            tier = VoiceReadinessTier.DEGRADED
        else:
            tier = VoiceReadinessTier.CRITICAL

        # Prioritized Recommendations
        recs: List[str] = []
        if not has_direct_answer:
            recs.append("Open with a 29-35 word direct answer (BLUF) answering the core voice question immediately.")
        elif direct_words_count > 40:
            recs.append(f"Shorten the lead answer from {direct_words_count} words to the optimal 29-35 word window.")
        elif direct_words_count < 22:
            recs.append("Expand the introductory answer with factual context to reach at least 25 words.")

        if fk > 9.0:
            recs.append(f"Lower reading grade level from {fk} to 7.0-8.0 by shortening complex sentences.")

        if readability["run_on_sentence_count"] > 0:
            recs.append(f"Break up {readability['run_on_sentence_count']} run-on sentence(s) exceeding 28 words for natural breathing pauses.")

        if readability["polysyllabic_words_count"] > 3:
            recs.append("Replace heavy polysyllabic jargon with common conversational synonyms.")

        if not css_selectors:
            recs.append("Implement Schema.org SpeakableSpecification markup targeting your primary answer block.")

        if not recs:
            recs.append("Content is exceptionally well-optimized for Google Assistant, Siri, and voice search AI.")

        return VoiceAuditResponse(
            voice_intent=intent,
            voice_readiness_score=composite_score,
            readiness_tier=tier,
            total_words=readability["total_words"],
            average_sentence_length=readability["average_sentence_length"],
            flesch_kincaid_grade=readability["flesch_kincaid_grade"],
            phonetic_difficulty_score=readability["phonetic_difficulty_score"],
            run_on_sentence_count=readability["run_on_sentence_count"],
            polysyllabic_words_count=readability["polysyllabic_words_count"],
            conversational_tone_score=readability["conversational_tone_score"],
            has_direct_answer=has_direct_answer,
            direct_answer_word_count=direct_word_count,
            speakable_css_selectors=selectors,
            prioritized_recommendations=recs,
        )

    @classmethod
    def get_standards(cls) -> VoiceStandardsResponse:
        """Returns authoritative voice search and conversational AI benchmarks."""
        return VoiceStandardsResponse(
            optimal_answer_length={
                "target_word_count": "29-35 words",
                "acceptable_range_words": "20-40 words",
                "character_budget": "150-300 characters",
                "sentence_count": "1-2 sentences",
                "playback_duration": "4.0 - 7.5 seconds",
            },
            supported_platforms=[
                "Google Assistant (Smart Displays & Speakers)",
                "Apple Siri (iPhone, HomePod, CarPlay)",
                "Amazon Alexa (Echo Devices, Smart Home)",
                "ChatGPT Voice Mode (OpenAI GPT-4o)",
                "Gemini Live (Android, Pixel Buds, Gemini App)",
            ],
            speakable_spec_rules={
                "context": "https://schema.org",
                "type": "SpeakableSpecification",
                "recommended_targets": ["#voice-answer", ".featured-snippet", "h1", ".summary"],
                "target_limit": "2-4 sections max per page",
                "content_restriction": "Must reflect key headlines and concise summaries, not entire articles",
                "google_guideline": "Eligible for Google Assistant audio news and conversational search readouts",
            },
            ssml_specifications={
                "standard": "W3C Speech Synthesis Markup Language (SSML) Version 1.1",
                "core_tags": ["<speak>", "<p>", "<s>", "<prosody>", "<emphasis>", "<break>"],
                "prosody_rates": ["x-slow", "slow", "medium", "fast", "x-fast"],
                "break_durations": "250ms - 500ms between sentences, 100ms between clauses",
            },
            readability_benchmarks={
                "target_flesch_kincaid_grade": "6.0 - 8.0 (middle school level)",
                "max_sentence_words": 28,
                "ideal_sentence_words": "12-18 words",
                "acronym_rule": "Expand with phonetic letter spacing or full words (e.g., A I instead of AI)",
                "currency_rule": "Spell out amounts and currencies for TTS synthesizers",
            },
        )
