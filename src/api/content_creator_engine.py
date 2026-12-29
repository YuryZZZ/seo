"""Enterprise Content Creation, Programmatic Brief-to-Draft Synthesis & Readability Engine.

Satisfies docs/PROJECT_SPEC.md Section 5 Phase 8 (CONTENT CREATION).
"""

from __future__ import annotations

import re
from typing import Any, Dict, List, Optional, Set, Tuple

from src.api.schemas import (
    ArticleBriefRequest,
    ArticleDraftResponse,
    ArticleSectionPrompt,
    ContentCreatorStandardsResponse,
    ContentTone,
    MetaDescriptionCandidate,
    MetadataGenerationRequest,
    MetadataGenerationResponse,
    ReadabilityAuditRequest,
    ReadabilityAuditResponse,
    ReadabilityScore,
    TitleCandidate,
)


class ContentCreatorEngine:
    """Engine for programmatic SEO/GEO article synthesis, readability auditing, and metadata generation."""

    # Authoritative English transition words and logical connectors
    TRANSITION_PHRASES: Set[str] = {
        "however", "therefore", "furthermore", "moreover", "consequently",
        "in addition", "additionally", "as a result", "for example", "for instance",
        "specifically", "in contrast", "on the other hand", "meanwhile", "nevertheless",
        "subsequently", "in particular", "similarly", "first", "second", "third",
        "finally", "in summary", "to illustrate", "importantly", "notably"
    }

    # Common auxiliary verbs for passive voice detection
    AUXILIARY_VERBS: Set[str] = {
        "am", "is", "are", "was", "were", "be", "being", "been"
    }

    # Irregular past participles commonly used in passive voice
    IRREGULAR_PARTICIPLES: Set[str] = {
        "built", "written", "given", "taken", "seen", "done", "made", "known",
        "found", "chosen", "driven", "drawn", "spoken", "broken", "shown",
        "grown", "thrown", "bought", "brought", "caught", "taught", "thought",
        "understood", "kept", "left", "felt", "held", "led", "sent", "set", "run"
    }

    # High-CTR power words for SEO title optimization
    POWER_WORDS: Set[str] = {
        "ultimate", "proven", "guide", "essential", "complete", "strategies",
        "framework", "actionable", "best", "effective", "practical", "master",
        "blueprint", "handbook", "step-by-step", "definitive", "advanced", "checklist"
    }

    # Call-to-action action verbs for meta descriptions
    CTA_VERBS: Set[str] = {
        "discover", "learn", "explore", "find", "get", "master", "read",
        "see", "uncover", "start", "boost", "improve", "optimize", "check"
    }

    @staticmethod
    def count_syllables(word: str) -> int:
        """Count approximate syllables in an English word using phonetic heuristics."""
        clean = re.sub(r"[^a-zA-Z]", "", word.lower())
        if not clean:
            return 0
        if len(clean) <= 3:
            return 1

        # Count vowel groups
        vowel_groups = re.findall(r"[aeiouy]+", clean)
        count = len(vowel_groups)

        # Silent trailing 'e'
        if clean.endswith("e") and not clean.endswith("le") and len(clean) > 2:
            count -= 1

        # Trailing 'ed' or 'es' that typically doesn't add a syllable
        if (clean.endswith("ed") and not clean.endswith(("ted", "ded"))) or \
           (clean.endswith("es") and not clean.endswith(("ses", "zes", "ches", "shes"))):
            count -= 1

        return max(1, count)

    @classmethod
    def calculate_readability(cls, content: str) -> ReadabilityScore:
        """Calculate comprehensive readability and editorial health metrics for text."""
        # Clean markdown formatting for accurate reading metrics
        clean_text = re.sub(r"#+\s+", "", content)  # Headings
        clean_text = re.sub(r"\*\*|\*|__|_|`", "", clean_text)  # Bold/Italic/Code
        clean_text = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", clean_text)  # Links

        # Paragraph tokenization
        paragraphs = [p.strip() for p in re.split(r"\n\s*\n+", clean_text) if p.strip()]
        paragraph_count = len(paragraphs)

        # Sentence tokenization
        raw_sentences = re.split(r"[.!?]+(?:\s+|$)", clean_text)
        sentences = [s.strip() for s in raw_sentences if s.strip() and re.search(r"\w", s)]
        sentence_count = len(sentences)

        # Word tokenization
        words = re.findall(r"\b[a-zA-Z0-9'-]+\b", clean_text)
        word_count = len(words)

        if word_count == 0 or sentence_count == 0:
            return ReadabilityScore(
                flesch_reading_ease=0.0,
                flesch_kincaid_grade_level=0.0,
                reading_ease_band="Very Confusing",
                sentence_count=0,
                word_count=0,
                avg_words_per_sentence=0.0,
                long_sentences_count=0,
                paragraph_count=paragraph_count,
                avg_sentences_per_paragraph=0.0,
                passive_voice_pct=0.0,
                transition_word_pct=0.0,
            )

        avg_words_per_sentence = word_count / sentence_count
        avg_sentences_per_paragraph = sentence_count / max(paragraph_count, 1)

        # Long sentences count (>25 words)
        long_sentences_count = sum(
            1 for s in sentences if len(re.findall(r"\b[a-zA-Z0-9'-]+\b", s)) > 25
        )

        # Total syllables
        total_syllables = sum(cls.count_syllables(w) for w in words)
        avg_syllables_per_word = total_syllables / word_count

        # Flesch Reading Ease
        fre = 206.835 - (1.015 * avg_words_per_sentence) - (84.6 * avg_syllables_per_word)
        fre = round(max(-100.0, min(150.0, fre)), 1)

        # Flesch-Kincaid Grade Level
        fkgl = (0.39 * avg_words_per_sentence) + (11.8 * avg_syllables_per_word) - 15.59
        fkgl = round(max(0.0, fkgl), 1)

        # Reading ease classification band
        if fre >= 90.0:
            band = "Very Easy"
        elif fre >= 80.0:
            band = "Easy"
        elif fre >= 70.0:
            band = "Fairly Easy"
        elif fre >= 60.0:
            band = "Standard"
        elif fre >= 50.0:
            band = "Fairly Difficult"
        elif fre >= 30.0:
            band = "Difficult"
        else:
            band = "Very Confusing"

        # Passive voice detection
        passive_sentences = 0
        transition_sentences = 0

        for sentence in sentences:
            s_lower = sentence.lower()
            s_tokens = re.findall(r"\b[a-z'-]+\b", s_lower)

            # Check for transition word / phrase
            has_transition = False
            for phrase in cls.TRANSITION_PHRASES:
                if phrase in s_lower:
                    has_transition = True
                    break
            if has_transition:
                transition_sentences += 1

            # Check for passive voice pattern: auxiliary + participle
            is_passive = False
            for i in range(len(s_tokens) - 1):
                if s_tokens[i] in cls.AUXILIARY_VERBS:
                    # Check next token or token after an adverb (e.g., "was quickly completed")
                    candidate_participles = []
                    if i + 1 < len(s_tokens):
                        candidate_participles.append(s_tokens[i + 1])
                    if i + 2 < len(s_tokens) and s_tokens[i + 1].endswith("ly"):
                        candidate_participles.append(s_tokens[i + 2])

                    for cand in candidate_participles:
                        if cand.endswith("ed") or cand.endswith("en") or cand in cls.IRREGULAR_PARTICIPLES:
                            is_passive = True
                            break
                if is_passive:
                    break

            if is_passive:
                passive_sentences += 1

        passive_voice_pct = round((passive_sentences / sentence_count) * 100.0, 1)
        transition_word_pct = round((transition_sentences / sentence_count) * 100.0, 1)

        return ReadabilityScore(
            flesch_reading_ease=fre,
            flesch_kincaid_grade_level=fkgl,
            reading_ease_band=band,
            sentence_count=sentence_count,
            word_count=word_count,
            avg_words_per_sentence=round(avg_words_per_sentence, 1),
            long_sentences_count=long_sentences_count,
            paragraph_count=paragraph_count,
            avg_sentences_per_paragraph=round(avg_sentences_per_paragraph, 1),
            passive_voice_pct=passive_voice_pct,
            transition_word_pct=transition_word_pct,
        )

    @classmethod
    def audit_readability(cls, request: ReadabilityAuditRequest) -> ReadabilityAuditResponse:
        """Audit content readability and generate actionable editorial recommendations."""
        score = cls.calculate_readability(request.content)
        recs: List[str] = []

        if score.flesch_reading_ease < 60.0:
            recs.append(
                f"Flesch Reading Ease is low ({score.flesch_reading_ease:.1f}). "
                f"Simplify complex vocabulary and shorten sentences to reach the optimal 60.0-70.0 range."
            )
        elif score.flesch_reading_ease > 85.0:
            recs.append(
                f"Flesch Reading Ease is very high ({score.flesch_reading_ease:.1f}). "
                f"Ensure the copy conveys sufficient technical depth and authoritative domain terminology."
            )

        if score.long_sentences_count > 0:
            recs.append(
                f"Detected {score.long_sentences_count} long sentences (>25 words). "
                f"Split these into concise statements to maximize mobile scannability."
            )

        if score.avg_sentences_per_paragraph > 4.5:
            recs.append(
                f"Average paragraph length ({score.avg_sentences_per_paragraph:.1f} sentences) is dense. "
                f"Limit paragraphs to 2-4 sentences to avoid visual wall-of-text fatigue."
            )

        if score.passive_voice_pct > 15.0:
            recs.append(
                f"Passive voice usage ({score.passive_voice_pct:.1f}%) exceeds the 15% threshold. "
                f"Convert passive statements to active voice to strengthen narrative authority."
            )

        if score.transition_word_pct < 20.0:
            recs.append(
                f"Transition word density ({score.transition_word_pct:.1f}%) is below recommended 20%. "
                f"Incorporate logical connectors (e.g., 'furthermore', 'however', 'consequently') to improve flow."
            )

        if not recs:
            recs.append(
                "Editorial readability and stylistic metrics meet all enterprise publishing benchmarks."
            )

        return ReadabilityAuditResponse(
            readability=score,
            recommendations=recs,
        )

    @classmethod
    def generate_metadata(cls, request: MetadataGenerationRequest) -> MetadataGenerationResponse:
        """Generate high-CTR SEO title and meta description candidates."""
        kw = request.primary_keyword.strip()
        kw_title = kw.title()
        current_year = "2026"
        brand_suffix = f" | {request.brand_name.strip()}" if request.brand_name else ""

        # Title candidates
        title_templates = [
            f"{kw_title}: The Ultimate Step-by-Step Guide ({current_year}){brand_suffix}",
            f"How to Master {kw_title}: Proven Strategies & Frameworks{brand_suffix}",
            f"{kw_title} Explained: Best Practices & Essential Tips{brand_suffix}",
            f"The Complete Blueprint for {kw_title} Success{brand_suffix}",
        ]

        title_candidates: List[TitleCandidate] = []
        for t in title_templates:
            # Arial 20px average ~10.5px per character
            char_count = len(t)
            est_pixel_width = int(char_count * 10.5)
            power_found = [pw for pw in cls.POWER_WORDS if re.search(rf"\b{pw}\b", t, re.IGNORECASE)]
            title_candidates.append(
                TitleCandidate(
                    title=t,
                    char_count=char_count,
                    estimated_pixel_width=est_pixel_width,
                    power_words=power_found,
                )
            )

        # Meta description candidates
        summary_context = request.content_summary.strip()
        if not summary_context:
            summary_context = f"Learn actionable strategies, key frameworks, and expert tips to excel at {kw}."

        desc_templates = [
            f"Discover how to master {kw}. {summary_context} Explore our comprehensive guide to boost your results today.",
            f"Looking to optimize {kw}? Learn proven techniques, avoid common pitfalls, and master best practices with our step-by-step walkthrough.",
            f"Master {kw} with our complete expert blueprint. Uncover actionable insights, industry benchmarks, and implementation strategies now.",
        ]

        meta_candidates: List[MetaDescriptionCandidate] = []
        for d in desc_templates:
            char_count = len(d)
            has_kw = bool(re.search(rf"\b{re.escape(kw)}\b", d, re.IGNORECASE))
            has_cta = any(bool(re.search(rf"\b{cta}\b", d, re.IGNORECASE)) for cta in cls.CTA_VERBS)
            meta_candidates.append(
                MetaDescriptionCandidate(
                    description=d,
                    char_count=char_count,
                    contains_keyword=has_kw,
                    contains_cta=has_cta,
                )
            )

        return MetadataGenerationResponse(
            primary_keyword=kw,
            title_candidates=title_candidates,
            meta_description_candidates=meta_candidates,
        )

    @classmethod
    def synthesize_draft(cls, request: ArticleBriefRequest) -> ArticleDraftResponse:
        """Synthesize a complete programmatic article draft from an editorial brief."""
        kw = request.primary_keyword.strip()
        kw_title = kw.title()

        # Metadata generation
        meta_res = cls.generate_metadata(
            MetadataGenerationRequest(
                primary_keyword=kw,
                secondary_keywords=request.secondary_keywords,
            )
        )
        selected_title = meta_res.title_candidates[0].title
        selected_meta = meta_res.meta_description_candidates[0].description

        # BLUF Direct Answer synthesis (under 55 words, fact-dense for GEO / AI Overviews)
        bluf_summary = (
            f"{kw_title} is a vital strategic discipline designed to maximize operational efficiency and competitive advantage. "
            f"By aligning structured methodologies with data-driven best practices, practitioners can eliminate bottlenecks, "
            f"scale predictable performance, and achieve measurable authority."
        )

        # Assemble article content
        lines: List[str] = [
            f"# {selected_title}",
            "",
            f"> **Bottom Line Up Front (BLUF):** {bluf_summary}",
            "",
        ]

        # Executive Key Takeaways Block
        if request.include_key_takeaways:
            lines.extend([
                "## Key Takeaways",
                "",
                f"- **Core Purpose:** {kw_title} establishes systematic reliability across key search and discovery touchpoints.",
                f"- **Primary Advantage:** Adopting structured workflows accelerates execution while minimizing costly implementation mistakes.",
                f"- **Strategic Impact:** Integrating secondary semantic entities reinforces topical relevance and algorithmic comprehension.",
                f"- **Execution Priority:** Prioritize user-first readability and clear information architecture for sustainable growth.",
                "",
            ])

        # Prepare sections
        sections = list(request.sections)
        if not sections:
            # Synthesize default comprehensive sections
            sections = [
                ArticleSectionPrompt(
                    heading=f"Understanding {kw_title}: Fundamentals and Strategic Scope",
                    level=2,
                    key_points=[
                        f"Core principles underpinning {kw}",
                        "Why modern search engines and AI models prioritize comprehensive coverage",
                        "Aligning tactical execution with user search intent",
                    ],
                    target_keywords=request.secondary_keywords[:2] if request.secondary_keywords else [kw],
                ),
                ArticleSectionPrompt(
                    heading=f"Key Benefits and Value Drivers of {kw_title}",
                    level=2,
                    key_points=[
                        "Quantifiable efficiency improvements and performance benchmarks",
                        "Mitigating operational risk through standardized protocols",
                        "Building durable topical authority across your content ecosystem",
                    ],
                    target_keywords=request.secondary_keywords[2:4] if len(request.secondary_keywords) > 2 else [kw],
                ),
                ArticleSectionPrompt(
                    heading=f"Step-by-Step Implementation Framework for {kw_title}",
                    level=2,
                    key_points=[
                        "Initial discovery, technical preflight, and asset auditing",
                        "Phased deployment with rigorous validation milestones",
                        "Continuous monitoring, feedback loops, and iterative refinement",
                    ],
                    target_keywords=request.secondary_keywords[4:6] if len(request.secondary_keywords) > 4 else [kw],
                ),
                ArticleSectionPrompt(
                    heading="Common Mistakes to Avoid and Expert Recommendations",
                    level=2,
                    key_points=[
                        "Overlooking structural hierarchy and heading parity",
                        "Neglecting mobile scannability and quantitative readability scores",
                        "Failing to document and enforce repeatable governance standards",
                    ],
                    target_keywords=request.secondary_keywords[:1] if request.secondary_keywords else [kw],
                ),
            ]

        # Draft each section
        for sec in sections:
            prefix = "#" * sec.level
            lines.append(f"{prefix} {sec.heading}")
            lines.append("")

            # Section introductory paragraph weaving keywords
            kw_mentions = ", ".join(sec.target_keywords) if sec.target_keywords else kw
            lines.append(
                f"Successfully executing {sec.heading.lower()} requires a structured methodology centered on {kw}. "
                f"Specifically, practitioners must focus on key components such as {kw_mentions} to guarantee consistency "
                f"and sustained performance across all operational environments."
            )
            lines.append("")

            # Key points discussion
            if sec.key_points:
                lines.append(
                    "To achieve optimal results, consider the following fundamental considerations:"
                )
                lines.append("")
                for kp in sec.key_points:
                    lines.append(
                        f"- **{kp}:** Furthermore, rigorous adherence to this principle ensures that the broader {kw} "
                        f"framework remains resilient, scalable, and fully aligned with reader expectations."
                    )
                lines.append("")

            lines.append(
                f"Consequently, integrating these structured practices into your daily workflow fosters high-velocity execution "
                f"while safeguarding long-term content authority."
            )
            lines.append("")

        # FAQ Section synthesis
        faqs: List[Dict[str, str]] = []
        if request.include_faq:
            faq_questions = list(request.faq_questions)
            if not faq_questions:
                faq_questions = [
                    f"What is {kw} and why is it essential?",
                    f"How do you implement {kw} effectively?",
                    f"What common mistakes should you avoid with {kw}?",
                ]

            lines.append("## Frequently Asked Questions")
            lines.append("")

            for q in faq_questions:
                ans = (
                    f"{kw_title} represents a foundational process that drives reliable outcomes. "
                    f"To implement it successfully, establish clear benchmarks, maintain consistent documentation, "
                    f"and avoid rushed deployments without adequate validation."
                )
                faqs.append({"question": q, "answer": ans})
                lines.append(f"### {q}")
                lines.append("")
                lines.append(ans)
                lines.append("")

        # Conclusion & Next Steps
        lines.extend([
            "## Conclusion and Next Steps",
            "",
            f"Mastering {kw} demands a disciplined balance between technical precision and engaging, accessible communication. "
            f"By establishing clear structural outlines, monitoring quantitative readability metrics, and prioritizing user value, "
            f"organizations can capture sustainable visibility across both traditional search engines and emerging AI answer engines.",
            "",
            "Begin by conducting a comprehensive audit of your current assets, implementing the core recommendations above, "
            "and continuously iterating based on empirical performance data.",
            "",
        ])

        full_markdown = "\n".join(lines)

        # Quantitative metrics
        readability = cls.calculate_readability(full_markdown)
        word_count = readability.word_count
        reading_time = round(word_count / 225.0, 1)

        # Keyword usage map
        all_keywords = [kw] + [sk for sk in request.secondary_keywords if sk]
        keyword_usage: Dict[str, int] = {}
        for k in all_keywords:
            pattern = rf"\b{re.escape(k.strip())}\b"
            keyword_usage[k] = len(re.findall(pattern, full_markdown, re.IGNORECASE))

        return ArticleDraftResponse(
            selected_title=selected_title,
            title_candidates=[tc.title for tc in meta_res.title_candidates],
            selected_meta_description=selected_meta,
            meta_description_candidates=[mc.description for mc in meta_res.meta_description_candidates],
            bluf_summary=bluf_summary,
            markdown_content=full_markdown,
            word_count=word_count,
            reading_time_minutes=reading_time,
            readability=readability,
            keyword_usage=keyword_usage,
            faqs=faqs,
        )

    @classmethod
    def get_standards(cls) -> ContentCreatorStandardsResponse:
        """Return authoritative standards and benchmarks for content creation and readability."""
        return ContentCreatorStandardsResponse(
            readability_benchmarks={
                "flesch_reading_ease": {
                    "target_range": "60.0 - 70.0",
                    "description": "Standard adult reading level; balances professional authority with effortless scannability",
                },
                "flesch_kincaid_grade_level": {
                    "target_range": "7.0 - 9.0",
                    "description": "7th to 9th grade reading level for broad consumer and technical accessibility",
                },
                "sentence_length": {
                    "optimal_mean": "15 - 20 words",
                    "hard_ceiling": "25 words (sentences >25 words should be split)",
                },
                "paragraph_length": {
                    "optimal_mean": "2 - 4 sentences",
                    "hard_ceiling": "5 sentences to avoid visual wall-of-text on mobile devices",
                },
                "passive_voice": {
                    "threshold_ceiling": "< 10-15% of all sentences",
                },
                "transition_words": {
                    "target_floor": ">= 20-30% of all sentences containing logical connectors",
                },
            },
            heading_guidelines={
                "h1_title": "Exactly one H1 per article; include primary keyword near front; 50-60 characters",
                "h2_hierarchy": "Logical thematic divisions; incorporate semantic entities; maintain parallel grammar",
                "h3_subsections": "Break down complex topics into digestible components",
                "scannability": "Readers should understand 80% of article narrative purely by skimming headings",
            },
            seo_title_meta_rules={
                "title_tag": {
                    "pixel_budget": "Under 580-600px desktop (~50-60 characters)",
                    "elements": "Primary keyword, power word, brand suffix",
                },
                "meta_description": {
                    "character_budget": "150-160 characters",
                    "elements": "Primary keyword, compelling benefit, direct call-to-action verb",
                },
            },
            geo_bluf_principles=[
                "Place Bottom Line Up Front (BLUF) direct answers within the first 100 words",
                "Answer the user query in under 55-58 words (~300 characters) for optimal LLM RAG extraction",
                "Include empirical facts, statistics, or unambiguous definitions",
                "Avoid conversational filler clichés (e.g. 'In today's fast-paced world')",
                "Structure key comparisons using Markdown tables and bulleted lists",
            ],
        )
