"""
Topic Hierarchy & Semantic Content Outline Architect Engine (TASK-084).

Pure Python implementation for generating search-intent-driven, GEO-optimized,
and structured heading hierarchies with snippet bait injection and word count budgeting.
"""

from datetime import datetime, timezone
import math
import re
from typing import Any, Dict, List, Optional, Set, Tuple

from src.api.schemas import (
    HeadingLevel,
    OutlineGenerateRequest,
    OutlineGenerateResponse,
    OutlineHeadingNode,
    OutlineScoreRequest,
    OutlineScoreResponse,
    SearchIntent,
    SnippetBaitSpec,
    SnippetBaitType,
)


QUESTION_PREFIXES = {
    "what", "why", "how", "can", "does", "do", "is", "are", "which",
    "when", "where", "who", "should", "will", "could", "would",
}


TEMPLATES: Dict[str, List[Dict[str, Any]]] = {
    "informational": [
        {
            "title": "What Is {keyword}?",
            "level": HeadingLevel.H2,
            "is_question": True,
            "weight": 0.15,
            "bait_type": SnippetBaitType.DEFINITION_PARAGRAPH,
            "subheadings": [
                {"title": "Core Definition and Terminology", "level": HeadingLevel.H3, "is_question": False, "weight": 0.05},
                {"title": "Why Does {keyword} Matter in {year}?", "level": HeadingLevel.H3, "is_question": True, "weight": 0.05},
            ],
        },
        {
            "title": "How Does {keyword} Work?",
            "level": HeadingLevel.H2,
            "is_question": True,
            "weight": 0.20,
            "bait_type": SnippetBaitType.ORDERED_STEPS,
            "subheadings": [
                {"title": "Key Mechanics & Architecture", "level": HeadingLevel.H3, "is_question": False, "weight": 0.08},
                {"title": "Primary Use Cases & Applications", "level": HeadingLevel.H3, "is_question": False, "weight": 0.07},
            ],
        },
        {
            "title": "What Are the Key Benefits of {keyword}?",
            "level": HeadingLevel.H2,
            "is_question": True,
            "weight": 0.18,
            "bait_type": SnippetBaitType.BULLET_LIST,
            "subheadings": [
                {"title": "Efficiency and Performance Gains", "level": HeadingLevel.H3, "is_question": False, "weight": 0.06},
                {"title": "Long-Term Strategic Value", "level": HeadingLevel.H3, "is_question": False, "weight": 0.06},
            ],
        },
        {
            "title": "Step-by-Step Implementation Guide for {keyword}",
            "level": HeadingLevel.H2,
            "is_question": False,
            "weight": 0.22,
            "bait_type": SnippetBaitType.ORDERED_STEPS,
            "subheadings": [
                {"title": "Phase 1: Initial Discovery & Planning", "level": HeadingLevel.H3, "is_question": False, "weight": 0.06},
                {"title": "Phase 2: Execution & Integration", "level": HeadingLevel.H3, "is_question": False, "weight": 0.08},
                {"title": "Phase 3: Continuous Monitoring & Optimization", "level": HeadingLevel.H3, "is_question": False, "weight": 0.08},
            ],
        },
        {
            "title": "Frequently Asked Questions About {keyword}",
            "level": HeadingLevel.H2,
            "is_question": True,
            "weight": 0.15,
            "bait_type": SnippetBaitType.FAQ_ACCORDION,
            "subheadings": [
                {"title": "How Long Does It Take to See Results?", "level": HeadingLevel.H3, "is_question": True, "weight": 0.05},
                {"title": "What Are the Common Pitfalls to Avoid?", "level": HeadingLevel.H3, "is_question": True, "weight": 0.05},
            ],
        },
    ],
    "commercial": [
        {
            "title": "What to Look for When Evaluating {keyword} Solutions?",
            "level": HeadingLevel.H2,
            "is_question": True,
            "weight": 0.15,
            "bait_type": SnippetBaitType.BULLET_LIST,
            "subheadings": [
                {"title": "Critical Feature Checklist", "level": HeadingLevel.H3, "is_question": False, "weight": 0.05},
                {"title": "Pricing Models & ROI Expectations", "level": HeadingLevel.H3, "is_question": False, "weight": 0.05},
            ],
        },
        {
            "title": "How Do the Leading {keyword} Tools Compare?",
            "level": HeadingLevel.H2,
            "is_question": True,
            "weight": 0.30,
            "bait_type": SnippetBaitType.COMPARISON_TABLE,
            "subheadings": [
                {"title": "Side-by-Side Feature Matrix", "level": HeadingLevel.H3, "is_question": False, "weight": 0.10},
                {"title": "Strengths, Weaknesses, and Trade-offs", "level": HeadingLevel.H3, "is_question": False, "weight": 0.10},
            ],
        },
        {
            "title": "Which {keyword} Solution Fits Your Specific Needs?",
            "level": HeadingLevel.H2,
            "is_question": True,
            "weight": 0.20,
            "bait_type": SnippetBaitType.DEFINITION_PARAGRAPH,
            "subheadings": [
                {"title": "Best for Enterprise Workflows", "level": HeadingLevel.H3, "is_question": False, "weight": 0.07},
                {"title": "Best for High-Growth Startups", "level": HeadingLevel.H3, "is_question": False, "weight": 0.07},
            ],
        },
        {
            "title": "How to Conduct a Proof of Concept (PoC)",
            "level": HeadingLevel.H2,
            "is_question": True,
            "weight": 0.15,
            "bait_type": SnippetBaitType.ORDERED_STEPS,
            "subheadings": [
                {"title": "Defining Success Metrics", "level": HeadingLevel.H3, "is_question": False, "weight": 0.05},
                {"title": "Stakeholder Buy-In Checklist", "level": HeadingLevel.H3, "is_question": False, "weight": 0.05},
            ],
        },
        {
            "title": "Buyer FAQ for {keyword}",
            "level": HeadingLevel.H2,
            "is_question": False,
            "weight": 0.10,
            "bait_type": SnippetBaitType.FAQ_ACCORDION,
            "subheadings": [
                {"title": "What Is the Average Implementation Timeline?", "level": HeadingLevel.H3, "is_question": True, "weight": 0.04},
                {"title": "Are There Hidden Maintenance Costs?", "level": HeadingLevel.H3, "is_question": True, "weight": 0.04},
            ],
        },
    ],
    "transactional": [
        {
            "title": "How to Get Started with {keyword} Today",
            "level": HeadingLevel.H2,
            "is_question": True,
            "weight": 0.15,
            "bait_type": SnippetBaitType.DEFINITION_PARAGRAPH,
            "subheadings": [
                {"title": "Prerequisites & Account Setup", "level": HeadingLevel.H3, "is_question": False, "weight": 0.05},
            ],
        },
        {
            "title": "Step-by-Step Purchase & Setup Instructions",
            "level": HeadingLevel.H2,
            "is_question": False,
            "weight": 0.30,
            "bait_type": SnippetBaitType.ORDERED_STEPS,
            "subheadings": [
                {"title": "Step 1: Selecting the Ideal Tier", "level": HeadingLevel.H3, "is_question": False, "weight": 0.08},
                {"title": "Step 2: Configuring Essential Integrations", "level": HeadingLevel.H3, "is_question": False, "weight": 0.10},
                {"title": "Step 3: Verification & Go-Live", "level": HeadingLevel.H3, "is_question": False, "weight": 0.08},
            ],
        },
        {
            "title": "What Pricing Options and Guarantees Apply?",
            "level": HeadingLevel.H2,
            "is_question": True,
            "weight": 0.20,
            "bait_type": SnippetBaitType.COMPARISON_TABLE,
            "subheadings": [
                {"title": "Transparent Cost Breakdown", "level": HeadingLevel.H3, "is_question": False, "weight": 0.07},
                {"title": "SLA & Satisfaction Guarantee", "level": HeadingLevel.H3, "is_question": False, "weight": 0.06},
            ],
        },
        {
            "title": "Why Choose Our {keyword} Platform?",
            "level": HeadingLevel.H2,
            "is_question": True,
            "weight": 0.15,
            "bait_type": SnippetBaitType.BULLET_LIST,
            "subheadings": [
                {"title": "Enterprise Security & Compliance", "level": HeadingLevel.H3, "is_question": False, "weight": 0.05},
                {"title": "24/7 Priority Support", "level": HeadingLevel.H3, "is_question": False, "weight": 0.05},
            ],
        },
        {
            "title": "Immediate Onboarding Questions Answered",
            "level": HeadingLevel.H2,
            "is_question": False,
            "weight": 0.10,
            "bait_type": SnippetBaitType.FAQ_ACCORDION,
            "subheadings": [
                {"title": "Can I Upgrade or Downgrade Anytime?", "level": HeadingLevel.H3, "is_question": True, "weight": 0.04},
                {"title": "How Secure Is My Data?", "level": HeadingLevel.H3, "is_question": True, "weight": 0.04},
            ],
        },
    ],
}


class OutlineEngine:
    """Enterprise Content Outline & Semantic Heading Architect Engine."""

    @classmethod
    def is_question_heading(cls, text: str) -> bool:
        """Determines if a heading title represents an explicit question."""
        if not text or not isinstance(text, str):
            return False
        cleaned = text.strip()
        if cleaned.endswith("?"):
            return True
        first_word = re.split(r"\s+", cleaned)[0].lower().rstrip("?:,.")
        return first_word in QUESTION_PREFIXES

    @classmethod
    def craft_title_and_meta(
        cls,
        topic: str,
        keyword: str,
        intent: SearchIntent,
        audience: Optional[str] = None,
    ) -> Tuple[str, str]:
        """Craft an optimized H1 headline and meta description."""
        year = datetime.now().year
        clean_keyword = keyword.strip().title()

        if intent == SearchIntent.COMMERCIAL:
            h1 = f"Best {clean_keyword} Solutions for {year}: In-Depth Comparison & Buyer's Guide"
            meta = (
                f"Compare the top {clean_keyword.lower()} options for {year}. Discover key features, "
                f"pricing, pros & cons, and actionable evaluation criteria for {audience or 'teams'}."
            )
        elif intent == SearchIntent.TRANSACTIONAL:
            h1 = f"Get Started with {clean_keyword}: Complete Implementation & Pricing Guide"
            meta = (
                f"Streamline your {clean_keyword.lower()} onboarding today. Follow our step-by-step setup, "
                f"explore transparent tiers, and launch fast with enterprise-grade reliability."
            )
        elif intent == SearchIntent.NAVIGATIONAL:
            h1 = f"{clean_keyword} Portal & Official Resource Guide"
            meta = (
                f"Direct access guide and navigation index for {clean_keyword.lower()}. "
                f"Find documentation, login portals, and verified resource links."
            )
        else:  # INFORMATIONAL
            h1 = f"The Definitive Guide to {clean_keyword} ({year}): Architecture, Strategy & Best Practices"
            meta = (
                f"Master {clean_keyword.lower()} with our complete guide. Explore definitions, core mechanics, "
                f"proven step-by-step workflows, and expert answers for {audience or 'practitioners'}."
            )

        return h1, meta

    @classmethod
    def generate_outline(cls, request: OutlineGenerateRequest) -> OutlineGenerateResponse:
        """
        Generate an authoritative, GEO-ready semantic content outline with snippet baits,
        proportional word count budgets, and writing prompts.
        """
        intent_key = request.search_intent.value.lower()
        template = TEMPLATES.get(intent_key, TEMPLATES["informational"])
        year = str(datetime.now().year)

        h1_title, meta_desc = cls.craft_title_and_meta(
            topic=request.topic,
            keyword=request.primary_keyword,
            intent=request.search_intent,
            audience=request.target_audience,
        )

        # Root H1 node (covers title and intro)
        intro_words = max(100, int(request.target_word_count * 0.10))
        remaining_words = request.target_word_count - intro_words

        heading_nodes: List[OutlineHeadingNode] = []
        snippet_baits: List[SnippetBaitSpec] = []

        for sec in template:
            # Skip comparison table if requested not to include
            if sec.get("bait_type") == SnippetBaitType.COMPARISON_TABLE and not request.include_comparison_table:
                continue
            # Skip FAQ if requested not to include
            if sec.get("bait_type") == SnippetBaitType.FAQ_ACCORDION and not request.include_faq:
                continue

            sec_title = sec["title"].format(keyword=request.primary_keyword.title(), year=year)
            is_q = cls.is_question_heading(sec_title)
            sec_weight = sec.get("weight", 0.20)
            sec_words = max(80, int(remaining_words * sec_weight))

            bait_spec: Optional[SnippetBaitSpec] = None
            if "bait_type" in sec:
                b_type = sec["bait_type"]
                desc = cls._generate_bait_description(b_type, sec_title, request.primary_keyword)
                bait_spec = SnippetBaitSpec(
                    bait_type=b_type,
                    placement_heading=sec_title,
                    description=desc,
                    target_query=sec_title if is_q else f"How to {sec_title}",
                )
                snippet_baits.append(bait_spec)

            sub_nodes: List[OutlineHeadingNode] = []
            for sub in sec.get("subheadings", []):
                sub_title = sub["title"].format(keyword=request.primary_keyword.title(), year=year)
                sub_q = cls.is_question_heading(sub_title)
                sub_weight = sub.get("weight", 0.05)
                sub_words = max(50, int(remaining_words * sub_weight))

                sub_nodes.append(
                    OutlineHeadingNode(
                        level=sub["level"],
                        title=sub_title,
                        is_question=sub_q,
                        target_word_count=sub_words,
                        target_keywords=[request.primary_keyword] if request.primary_keyword.lower() in sub_title.lower() else [],
                        snippet_bait=None,
                        subheadings=[],
                    )
                )

            heading_nodes.append(
                OutlineHeadingNode(
                    level=sec["level"],
                    title=sec_title,
                    is_question=is_q,
                    target_word_count=sec_words,
                    target_keywords=[request.primary_keyword] if request.primary_keyword.lower() in sec_title.lower() else [],
                    snippet_bait=bait_spec,
                    subheadings=sub_nodes,
                )
            )

        # Incorporate competitor heading gaps if provided
        if request.competitor_headings:
            comp_h3s: List[OutlineHeadingNode] = []
            for ch in request.competitor_headings[:3]:
                comp_h3s.append(
                    OutlineHeadingNode(
                        level=HeadingLevel.H3,
                        title=ch,
                        is_question=cls.is_question_heading(ch),
                        target_word_count=120,
                        target_keywords=[],
                        snippet_bait=None,
                        subheadings=[],
                    )
                )
            if comp_h3s:
                heading_nodes.append(
                    OutlineHeadingNode(
                        level=HeadingLevel.H2,
                        title=f"Advanced Considerations for {request.primary_keyword.title()}",
                        is_question=False,
                        target_word_count=360,
                        target_keywords=[request.primary_keyword],
                        snippet_bait=None,
                        subheadings=comp_h3s,
                    )
                )

        # Score the generated outline
        score_res = cls.score_headings_internal(
            headings=[h.title for h in heading_nodes] + [sub.title for h in heading_nodes for sub in h.subheadings],
            primary_keyword=request.primary_keyword,
            h1_title=h1_title,
            snippet_baits=snippet_baits,
        )

        # Render Markdown Brief
        markdown_brief = cls.render_markdown_brief(
            h1=h1_title,
            meta_description=meta_desc,
            headings=heading_nodes,
            snippet_baits=snippet_baits,
            primary_keyword=request.primary_keyword,
            secondary_keywords=request.secondary_keywords,
            total_target_words=request.target_word_count,
            quality_score=score_res.quality_score,
            audience=request.target_audience,
        )

        return OutlineGenerateResponse(
            topic=request.topic,
            primary_keyword=request.primary_keyword,
            title=h1_title,
            meta_description=meta_desc,
            headings=heading_nodes,
            snippet_baits=snippet_baits,
            total_target_words=request.target_word_count,
            outline_quality_score=score_res.quality_score,
            markdown_outline=markdown_brief,
            generated_at=datetime.now(timezone.utc),
        )

    @classmethod
    def _generate_bait_description(cls, bait_type: SnippetBaitType, heading: str, keyword: str) -> str:
        """Helper to create actionable writing prompts for snippet bait types."""
        if bait_type == SnippetBaitType.DEFINITION_PARAGRAPH:
            return (
                f"Write a 45-60 word authoritative answer directly answering '{heading}'. "
                f"Start with '{keyword.title()} is...' without introductory fluff."
            )
        elif bait_type == SnippetBaitType.COMPARISON_TABLE:
            return (
                "Provide a clean 4-6 row markdown comparison table evaluating key criteria, "
                "performance benchmarks, and target tier suitability."
            )
        elif bait_type == SnippetBaitType.ORDERED_STEPS:
            return (
                "Format as a numbered step-by-step ordered list (Step 1, Step 2, Step 3) "
                "with imperative action verbs at the beginning of each line."
            )
        elif bait_type == SnippetBaitType.BULLET_LIST:
            return (
                "Provide an unnumbered bullet list of 5-7 high-impact takeaways, "
                "with bolded lead-in keywords for rapid skimmability."
            )
        elif bait_type == SnippetBaitType.FAQ_ACCORDION:
            return (
                "Include 3-5 concise Q&A pairs directly mapped to People Also Ask queries, "
                "with 2-3 sentence authoritative direct answers."
            )
        return "Target direct answer snippet optimization."

    @classmethod
    def score_headings_internal(
        cls,
        headings: List[str],
        primary_keyword: str,
        h1_title: Optional[str] = None,
        snippet_baits: Optional[List[SnippetBaitSpec]] = None,
    ) -> OutlineScoreResponse:
        """Core scoring logic for heading structure."""
        issues: List[str] = []
        recommendations: List[str] = []

        total_headings = len(headings)
        if total_headings == 0:
            return OutlineScoreResponse(
                quality_score=0.0,
                question_percentage=0.0,
                heading_count=0,
                issues=["No headings provided in outline."],
                recommendations=["Generate at least 4-8 structured H2/H3 headings."],
            )

        # 1. Heading Count & Depth (25 pts)
        depth_score = 25.0
        if total_headings < 3:
            depth_score = 10.0
            issues.append(f"Insufficient heading count ({total_headings}). Minimum recommended is 4.")
            recommendations.append("Expand the outline with dedicated H2 sections and subtopic H3s.")
        elif total_headings < 6:
            depth_score = 18.0
        elif total_headings > 25:
            depth_score = 20.0
            issues.append(f"Very high heading count ({total_headings}) may fragment user attention.")

        # 2. Question Percentage (25 pts)
        question_count = sum(1 for h in headings if cls.is_question_heading(h))
        question_pct = round((question_count / total_headings) * 100.0, 1)

        q_score = 25.0
        if question_pct < 20.0:
            q_score = 10.0
            issues.append(f"Low question-based heading percentage ({question_pct}%). Google PAA/GEO prefers questions.")
            recommendations.append("Rephrase key informational H2s into questions ('What is...', 'How does...').")
        elif question_pct < 40.0:
            q_score = 18.0
            recommendations.append("Increase question headings to >=40% to maximize AI Overview snippet capture.")

        # 3. Keyword Distribution (25 pts)
        kw_score = 25.0
        kw_clean = primary_keyword.strip().lower()
        kw_found_in_h1 = (kw_clean in h1_title.lower()) if h1_title else False
        kw_found_in_sub = any(kw_clean in h.lower() for h in headings)

        if not kw_found_in_sub and not kw_found_in_h1:
            kw_score = 5.0
            issues.append(f"Primary keyword '{primary_keyword}' is completely missing from all headings.")
            recommendations.append(f"Include exact or semantic variations of '{primary_keyword}' in key headings.")
        elif not kw_found_in_sub:
            kw_score = 15.0
            recommendations.append(f"Include '{primary_keyword}' in at least one H2 section for strong topical relevance.")

        # 4. Snippet Bait Variety & Density (25 pts)
        bait_score = 25.0
        if snippet_baits is not None:
            bait_types = {b.bait_type for b in snippet_baits}
            if len(bait_types) == 0:
                bait_score = 5.0
                issues.append("No snippet bait structures designated.")
                recommendations.append("Assign definition paragraphs, comparison tables, or ordered step baits.")
            elif len(bait_types) == 1:
                bait_score = 15.0
                recommendations.append("Diversify snippet bait types across sections for broader SERP feature eligibility.")
        else:
            # Heuristic check on heading text
            has_table = any("compare" in h.lower() or "vs" in h.lower() for h in headings)
            has_steps = any("step" in h.lower() or "how to" in h.lower() for h in headings)
            has_faq = any("faq" in h.lower() or "questions" in h.lower() for h in headings)
            found_features = sum([has_table, has_steps, has_faq])
            if found_features == 0:
                bait_score = 10.0
                recommendations.append("Include comparison, step-by-step, or FAQ headings for rich snippet bait.")
            elif found_features == 1:
                bait_score = 18.0

        total_score = round(min(100.0, max(0.0, depth_score + q_score + kw_score + bait_score)), 1)

        return OutlineScoreResponse(
            quality_score=total_score,
            question_percentage=question_pct,
            heading_count=total_headings,
            issues=issues,
            recommendations=recommendations,
        )

    @classmethod
    def score_outline(cls, request: OutlineScoreRequest) -> OutlineScoreResponse:
        """Public score endpoint evaluation."""
        return cls.score_headings_internal(
            headings=request.headings,
            primary_keyword=request.primary_keyword,
        )

    @classmethod
    def render_markdown_brief(
        cls,
        h1: str,
        meta_description: str,
        headings: List[OutlineHeadingNode],
        snippet_baits: List[SnippetBaitSpec],
        primary_keyword: str,
        secondary_keywords: List[str],
        total_target_words: int,
        quality_score: float,
        audience: Optional[str] = None,
    ) -> str:
        """Export comprehensive Markdown content brief."""
        lines: List[str] = [
            f"# {h1}",
            "",
            "> **SEO & Content Brief Metadata**",
            f"> - **Primary Keyword**: `{primary_keyword}`",
            f"> - **Total Word Count Target**: `{total_target_words} words`",
            f"> - **GEO / Outline Quality Score**: `{quality_score} / 100.0`",
            f"> - **Target Audience**: {audience or 'Enterprise practitioners & leaders'}",
            f"> - **Meta Description**: {meta_description}",
            "",
        ]

        if secondary_keywords:
            lines.append("### Secondary Keywords & LSI Terms to Include:")
            for sk in secondary_keywords:
                lines.append(f"- [ ] `{sk}`")
            lines.append("")

        lines.append("---")
        lines.append("## Content Outline & Structural Guidelines")
        lines.append("")

        for h2 in headings:
            q_badge = " *(PAA / Question)*" if h2.is_question else ""
            lines.append(f"## {h2.title}{q_badge}")
            lines.append(f"**Target Word Budget**: ~{h2.target_word_count} words")

            if h2.snippet_bait:
                lines.append(f"> 🎯 **Snippet Bait [{h2.snippet_bait.bait_type.value}]**")
                lines.append(f"> {h2.snippet_bait.description}")
                lines.append("")

            for h3 in h2.subheadings:
                h3_q = " *(Question)*" if h3.is_question else ""
                lines.append(f"### {h3.title}{h3_q}")
                lines.append(f"*Sub-budget*: ~{h3.target_word_count} words")
                lines.append("")

            lines.append("")

        return "\n".join(lines)

    @classmethod
    def get_templates(cls) -> Dict[str, Any]:
        """Return available structural templates and snippet bait definitions."""
        return {
            "supported_intents": [intent.value for intent in SearchIntent],
            "templates_count": len(TEMPLATES),
            "snippet_bait_types": [s.value for s in SnippetBaitType],
            "sample_templates": {k: [h["title"] for h in v] for k, v in TEMPLATES.items()},
        }


SemanticOutlineEngine = OutlineEngine

