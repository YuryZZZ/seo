"""Enterprise Content Audit, Quality Scoring, and Compliance Engine (TASK-078).

Provides automated multi-dimensional evaluation of SEO articles, landing pages,
and generative AI content outputs against Google Search and AI answer engine criteria.

Evaluated dimensions:
1. On-Page SEO (Title, Meta description, H1-H3 hierarchy, keyword density, media, links)
2. GEO Readiness (BLUF / direct answers, FAQ Q&A pairs, snippet bait lists, quantitative data)
3. Readability & UX (Flesch Reading Ease, average sentence length, subheading frequency)
4. Technical Schema & Semantic Markup (Schema.org JSON-LD validity, required fields, canonical URLs)
"""

from datetime import datetime, timezone
import html
import json
import math
import re
from typing import Any, Dict, List, Optional, Set, Tuple, Union
from uuid import UUID

from src.api.schemas import (
    AuditRecommendation,
    AuditReport,
    AuditScoreBreakdown,
    AuditSeverity,
    ContentAuditRequest,
    JobResponse,
    RowPayloadResponse,
)


class ContentAuditEngine:
    """Automated SEO & GEO quality audit and scoring engine."""

    # Weights for composite score
    WEIGHT_ON_PAGE_SEO = 0.30
    WEIGHT_GEO_READINESS = 0.30
    WEIGHT_READABILITY = 0.20
    WEIGHT_TECHNICAL_SCHEMA = 0.20

    @classmethod
    def audit_content(
        cls,
        request: ContentAuditRequest,
        job_id: Optional[UUID] = None,
        target_domain: Optional[str] = None,
    ) -> AuditReport:
        """Perform a full multi-dimensional audit of arbitrary content."""
        content = request.content or ""
        title = (request.seo_title or "").strip()
        meta_desc = (request.meta_description or "").strip()
        keyword = (request.focus_keyword or "").strip().lower()
        canonical_url = (request.canonical_url or "").strip()
        schema = request.schema_markup

        passed_checks: List[str] = []
        recommendations: List[AuditRecommendation] = []

        # 1. Evaluate Text Metrics
        words, sentences, syllables, clean_text = cls._analyze_text(content)
        word_count = len(words)
        flesch_score = cls._calc_flesch_reading_ease(words, sentences, syllables)

        # 2. Evaluate Dimensions
        seo_score = cls._eval_on_page_seo(
            title, meta_desc, keyword, content, clean_text, words, passed_checks, recommendations
        )
        geo_score = cls._eval_geo_readiness(
            content, clean_text, words, passed_checks, recommendations
        )
        readability_score = cls._eval_readability(
            flesch_score, words, sentences, content, passed_checks, recommendations
        )
        schema_score = cls._eval_technical_schema(
            schema, canonical_url, passed_checks, recommendations
        )

        # 3. Calculate Weighted Composite Score & Grade
        overall_score = round(
            cls.WEIGHT_ON_PAGE_SEO * seo_score
            + cls.WEIGHT_GEO_READINESS * geo_score
            + cls.WEIGHT_READABILITY * readability_score
            + cls.WEIGHT_TECHNICAL_SCHEMA * schema_score,
            1,
        )
        overall_score = max(0.0, min(100.0, overall_score))
        letter_grade = cls._assign_grade(overall_score)

        scores = AuditScoreBreakdown(
            on_page_seo=round(seo_score, 1),
            geo_readiness=round(geo_score, 1),
            readability=round(readability_score, 1),
            technical_schema=round(schema_score, 1),
            overall_score=overall_score,
            letter_grade=letter_grade,
        )

        return AuditReport(
            job_id=job_id,
            target_domain=target_domain,
            focus_keyword=request.focus_keyword,
            word_count=word_count,
            flesch_reading_ease=round(flesch_score, 1),
            scores=scores,
            passed_checks=passed_checks,
            recommendations=recommendations,
            audited_at=datetime.now(timezone.utc),
        )

    @classmethod
    def audit_job(cls, job: Union[JobResponse, Dict[str, Any]]) -> AuditReport:
        """Extract job payload and execute comprehensive audit report."""
        job_id: Optional[UUID] = None
        target_domain: Optional[str] = None
        status = "unknown"
        result_data: Dict[str, Any] = {}

        if isinstance(job, JobResponse):
            job_id = job.job_id
            target_domain = job.target_domain
            status = job.status
            if job.result:
                result_data = (
                    job.result.model_dump()
                    if hasattr(job.result, "model_dump")
                    else dict(job.result)
                )
        elif isinstance(job, dict):
            raw_id = job.get("job_id")
            if raw_id:
                job_id = UUID(str(raw_id))
            target_domain = job.get("target_domain")
            status = str(job.get("status", "unknown"))
            raw_res = job.get("result") or {}
            result_data = (
                raw_res.model_dump()
                if hasattr(raw_res, "model_dump")
                else dict(raw_res)
            )
        else:
            raise ValueError(f"Expected JobResponse or dict, got {type(job)}")

        if status != "completed" or not result_data:
            raise ValueError(
                f"Cannot audit job {job_id}: Job status is '{status}' and has no completed result payload"
            )

        content = result_data.get("post_content") or ""
        seo_title = result_data.get("seo_title") or result_data.get("post_title")
        meta_desc = result_data.get("meta_description") or result_data.get("post_excerpt")
        focus_keyword = result_data.get("focus_keyword")
        canonical_url = result_data.get("canonical_url")
        schema_markup = result_data.get("schema_markup")

        # Merge BLUF and snippet bait if present in result but missing from post_content
        extra_blocks = []
        if result_data.get("bluf_paragraph") and result_data["bluf_paragraph"] not in content:
            extra_blocks.append(f"> **BLUF:** {result_data['bluf_paragraph']}\n\n")
        if result_data.get("snippet_bait_block") and result_data["snippet_bait_block"] not in content:
            extra_blocks.append(f"{result_data['snippet_bait_block']}\n\n")
        if result_data.get("paa_extraction") and not re.search(r"##\s+(?:FAQ|Frequently Asked Questions)", content, re.IGNORECASE):
            faq_lines = ["## Frequently Asked Questions\n"]
            for item in result_data["paa_extraction"]:
                if isinstance(item, dict) and item.get("question") and item.get("answer"):
                    faq_lines.append(f"### {item['question']}\n{item['answer']}\n")
            extra_blocks.append("\n".join(faq_lines))

        full_content = "".join(extra_blocks) + content

        req = ContentAuditRequest(
            topic=result_data.get("post_title"),
            content=full_content,
            seo_title=seo_title,
            meta_description=meta_desc,
            focus_keyword=focus_keyword,
            canonical_url=canonical_url,
            schema_markup=schema_markup,
        )

        return cls.audit_content(req, job_id=job_id, target_domain=target_domain)

    # -------------------------------------------------------------------------
    # Dimension Evaluators
    # -------------------------------------------------------------------------

    @classmethod
    def _eval_on_page_seo(
        cls,
        title: str,
        meta_desc: str,
        keyword: str,
        raw_content: str,
        clean_text: str,
        words: List[str],
        passed_checks: List[str],
        recommendations: List[AuditRecommendation],
    ) -> float:
        score = 0.0

        # Title Tag (max 25 pts)
        if not title:
            recommendations.append(
                AuditRecommendation(
                    id="SEO-001",
                    category="on_page_seo",
                    severity=AuditSeverity.CRITICAL,
                    title="Missing SEO Title",
                    message="The document has no SEO title specified.",
                    remediation="Add an SEO title between 50 and 60 characters that incorporates your focus keyword.",
                )
            )
        else:
            title_len = len(title)
            if 45 <= title_len <= 65:
                score += 15.0
                passed_checks.append("Optimal title tag length (45-65 chars)")
            elif 30 <= title_len <= 75:
                score += 10.0
                recommendations.append(
                    AuditRecommendation(
                        id="SEO-002",
                        category="on_page_seo",
                        severity=AuditSeverity.OPTIMIZATION,
                        title="Suboptimal Title Length",
                        message=f"Title length is {title_len} characters. Target is 45-65 characters.",
                        remediation="Refine title length to prevent SERP truncation on mobile and desktop.",
                    )
                )
            else:
                score += 5.0
                recommendations.append(
                    AuditRecommendation(
                        id="SEO-003",
                        category="on_page_seo",
                        severity=AuditSeverity.WARNING,
                        title="Extreme Title Length",
                        message=f"Title length is {title_len} characters, which is outside safe bounds.",
                        remediation="Rewrite title to between 45 and 65 characters.",
                    )
                )

            if keyword and keyword in title.lower():
                score += 10.0
                passed_checks.append("Focus keyword found in title tag")
            elif keyword:
                recommendations.append(
                    AuditRecommendation(
                        id="SEO-004",
                        category="on_page_seo",
                        severity=AuditSeverity.WARNING,
                        title="Keyword Missing from Title",
                        message=f"Focus keyword '{keyword}' was not found in the title.",
                        remediation="Include the primary focus keyword naturally near the front of the title tag.",
                    )
                )

        # Meta Description (max 20 pts)
        if not meta_desc:
            recommendations.append(
                AuditRecommendation(
                    id="SEO-005",
                    category="on_page_seo",
                    severity=AuditSeverity.CRITICAL,
                    title="Missing Meta Description",
                    message="The document is missing a meta description.",
                    remediation="Add a compelling meta description between 120 and 160 characters with a clear call-to-action.",
                )
            )
        else:
            desc_len = len(meta_desc)
            if 120 <= desc_len <= 160:
                score += 12.0
                passed_checks.append("Optimal meta description length (120-160 chars)")
            elif 80 <= desc_len <= 180:
                score += 8.0
                recommendations.append(
                    AuditRecommendation(
                        id="SEO-006",
                        category="on_page_seo",
                        severity=AuditSeverity.OPTIMIZATION,
                        title="Suboptimal Meta Description Length",
                        message=f"Meta description is {desc_len} characters (ideal: 120-160 chars).",
                        remediation="Adjust meta description length to avoid SERP snippets being truncated.",
                    )
                )
            else:
                score += 4.0
                recommendations.append(
                    AuditRecommendation(
                        id="SEO-007",
                        category="on_page_seo",
                        severity=AuditSeverity.WARNING,
                        title="Meta Description Out of Bounds",
                        message=f"Meta description length ({desc_len} chars) is too short or excessively long.",
                        remediation="Revise meta description to standard 120-160 characters.",
                    )
                )

            if keyword and keyword in meta_desc.lower():
                score += 8.0
                passed_checks.append("Focus keyword found in meta description")
            elif keyword:
                recommendations.append(
                    AuditRecommendation(
                        id="SEO-008",
                        category="on_page_seo",
                        severity=AuditSeverity.OPTIMIZATION,
                        title="Keyword Missing from Meta Description",
                        message=f"Focus keyword '{keyword}' was not found in the meta description.",
                        remediation="Incorporate your focus keyword naturally into the meta description to improve SERP click-through rate.",
                    )
                )

        # Headings Hierarchy (max 25 pts)
        h1_matches = re.findall(r"(?:^#\s+[^\n]+|<h1[^>]*>.*?</h1>)", raw_content, re.IGNORECASE | re.MULTILINE)
        h2_matches = re.findall(r"(?:^##\s+[^\n]+|<h2[^>]*>.*?</h2>)", raw_content, re.IGNORECASE | re.MULTILINE)

        if len(h1_matches) == 1:
            score += 10.0
            passed_checks.append("Single H1 heading found")
        elif len(h1_matches) == 0:
            recommendations.append(
                AuditRecommendation(
                    id="SEO-009",
                    category="on_page_seo",
                    severity=AuditSeverity.CRITICAL,
                    title="Missing H1 Heading",
                    message="No H1 heading was found in the content body.",
                    remediation="Add exactly one top-level H1 tag representing the primary article topic.",
                )
            )
        else:
            score += 5.0
            recommendations.append(
                AuditRecommendation(
                    id="SEO-010",
                    category="on_page_seo",
                    severity=AuditSeverity.WARNING,
                    title="Multiple H1 Headings",
                    message=f"Found {len(h1_matches)} H1 headings. Standard practice recommends exactly one H1 per page.",
                    remediation="Consolidate duplicate H1 tags into H2 subheadings.",
                )
            )

        if len(h2_matches) >= 2:
            score += 10.0
            passed_checks.append(f"Strong heading structure ({len(h2_matches)} H2 subheadings)")
        elif len(h2_matches) == 1:
            score += 6.0
            recommendations.append(
                AuditRecommendation(
                    id="SEO-011",
                    category="on_page_seo",
                    severity=AuditSeverity.OPTIMIZATION,
                    title="Limited Subheadings",
                    message="Only 1 H2 subheading was detected. Long-form content benefits from multiple thematic sections.",
                    remediation="Break content into at least 2 to 4 distinct H2 subheadings.",
                )
            )
        else:
            recommendations.append(
                AuditRecommendation(
                    id="SEO-012",
                    category="on_page_seo",
                    severity=AuditSeverity.WARNING,
                    title="Missing H2 Subheadings",
                    message="No H2 subheadings detected in content.",
                    remediation="Structure content with clear H2 sections to facilitate scanning and topical depth.",
                )
            )

        # Keyword in at least one H2
        if keyword and any(keyword in h.lower() for h in h2_matches):
            score += 5.0
            passed_checks.append("Focus keyword present in H2 subheading")
        elif keyword and h2_matches:
            recommendations.append(
                AuditRecommendation(
                    id="SEO-013",
                    category="on_page_seo",
                    severity=AuditSeverity.OPTIMIZATION,
                    title="Keyword Absent from H2 Subheadings",
                    message=f"Focus keyword '{keyword}' was not found in any H2 subheading.",
                    remediation="Incorporate the primary or secondary keyword in at least one H2 heading.",
                )
            )

        # Keyword Density & Early Placement (max 15 pts)
        if keyword and words:
            kw_words = keyword.split()
            kw_count = clean_text.lower().count(keyword)
            # Density approx: (keyword_count * words_in_kw) / total_words
            density = (kw_count * len(kw_words)) / len(words) * 100.0

            if 0.6 <= density <= 2.5:
                score += 8.0
                passed_checks.append(f"Ideal keyword density ({density:.2f}%)")
            elif density < 0.6:
                score += 4.0
                recommendations.append(
                    AuditRecommendation(
                        id="SEO-014",
                        category="on_page_seo",
                        severity=AuditSeverity.OPTIMIZATION,
                        title="Low Keyword Density",
                        message=f"Keyword density is {density:.2f}% ({kw_count} occurrences).",
                        remediation=f"Naturally weave the focus keyword '{keyword}' into body paragraphs where relevant.",
                    )
                )
            else:
                score += 2.0
                recommendations.append(
                    AuditRecommendation(
                        id="SEO-015",
                        category="on_page_seo",
                        severity=AuditSeverity.WARNING,
                        title="High Keyword Density (Possible Stuffing)",
                        message=f"Keyword density is {density:.2f}%, which may trigger search spam filters.",
                        remediation="Reduce exact-match keyword repetitions and replace with synonyms or LSI terms.",
                    )
                )

            # Keyword in first 100 words
            first_100_words = " ".join(words[:100]).lower()
            if keyword in first_100_words:
                score += 7.0
                passed_checks.append("Focus keyword introduced in first 100 words")
            else:
                recommendations.append(
                    AuditRecommendation(
                        id="SEO-016",
                        category="on_page_seo",
                        severity=AuditSeverity.OPTIMIZATION,
                        title="Keyword Missing from Intro",
                        message="Focus keyword was not found in the opening 100 words.",
                        remediation="Introduce your primary focus keyword in the opening paragraph for immediate topical relevance.",
                    )
                )
        else:
            score += 7.0

        # Links and Visual Media (max 15 pts)
        has_links = bool(re.search(r"\[.+?\]\(https?://[^\)]+\)|<a\s+[^>]*href=['\"]https?://", raw_content))
        if has_links:
            score += 8.0
            passed_checks.append("Hyperlinks present in content")
        else:
            recommendations.append(
                AuditRecommendation(
                    id="SEO-017",
                    category="on_page_seo",
                    severity=AuditSeverity.OPTIMIZATION,
                    title="No Outbound or Internal Links",
                    message="No markdown or HTML hyperlinks detected.",
                    remediation="Add contextual internal links to related topic pages and external authoritative citations.",
                )
            )

        has_images = bool(re.search(r"!\[.*?\]\(.+?\)|<img\s+[^>]*alt=['\"][^'\"]+['\"]", raw_content))
        if has_images:
            score += 7.0
            passed_checks.append("Images with alt text detected")
        else:
            recommendations.append(
                AuditRecommendation(
                    id="SEO-018",
                    category="on_page_seo",
                    severity=AuditSeverity.OPTIMIZATION,
                    title="No Images with Alt Attributes",
                    message="No images with accessible alt text found.",
                    remediation="Embed descriptive diagrams, infographics, or illustrative images with keyword-rich alt text.",
                )
            )

        return min(100.0, score)

    @classmethod
    def _eval_geo_readiness(
        cls,
        raw_content: str,
        clean_text: str,
        words: List[str],
        passed_checks: List[str],
        recommendations: List[AuditRecommendation],
    ) -> float:
        """Evaluates readiness for Generative AI search engines (Perplexity, ChatGPT, Gemini, SGE)."""
        score = 0.0

        # 1. BLUF / Direct Answer (max 30 pts)
        # Check for BLUF marker or blockquote in the first 250 words
        first_250_words = " ".join(words[:250]).lower()
        has_bluf_marker = bool(re.search(r"(?:bluf|bottom line up front|quick answer|summary|key takeaway):", raw_content[:1500], re.IGNORECASE))
        has_early_blockquote = bool(re.search(r"^>\s+[^\n]+", raw_content[:1500], re.MULTILINE))

        if has_bluf_marker or has_early_blockquote:
            score += 30.0
            passed_checks.append("Direct answer / BLUF block detected in header")
        else:
            # Check if opening paragraph provides a concise declarative definition
            first_p = clean_text[:400]
            if re.search(r"\b(?:is defined as|refers to|is the process of|means that)\b", first_p, re.IGNORECASE):
                score += 20.0
                passed_checks.append("Opening paragraph provides declarative definition")
            else:
                score += 5.0
                recommendations.append(
                    AuditRecommendation(
                        id="GEO-001",
                        category="geo_readiness",
                        severity=AuditSeverity.WARNING,
                        title="Missing Direct Answer / BLUF Block",
                        message="AI answer engines prefer documents providing an explicit direct summary in the first 200 words.",
                        remediation="Add a 2-3 sentence BLUF (Bottom Line Up Front) summary block right below your H1.",
                    )
                )

        # 2. Structured FAQ / Q&A Section (max 25 pts)
        has_faq_heading = bool(re.search(r"(?:^##?\s+(?:FAQ|Frequently Asked Questions)|<h[23][^>]*>.*?(?:FAQ|Frequently Asked Questions).*?</h[23]>)", raw_content, re.IGNORECASE | re.MULTILINE))
        q_count = len(re.findall(r"(?:^###?\s+(?:What|How|Why|When|Where|Can|Is|Which)[^\n]+\?|<h[34][^>]*>[^<]+\?</h3>)", raw_content, re.IGNORECASE | re.MULTILINE))

        if has_faq_heading and q_count >= 2:
            score += 25.0
            passed_checks.append(f"Structured FAQ section with {q_count} Q&A pairs")
        elif has_faq_heading or q_count >= 1:
            score += 15.0
            passed_checks.append("Partial Q&A section detected")
            recommendations.append(
                AuditRecommendation(
                    id="GEO-002",
                    category="geo_readiness",
                    severity=AuditSeverity.OPTIMIZATION,
                    title="Expand FAQ Coverage",
                    message="Detected limited Q&A pairs. AI engines prioritize pages addressing multiple conversational user queries.",
                    remediation="Add at least 3-5 high-intent conversational questions in your FAQ section.",
                )
            )
        else:
            recommendations.append(
                AuditRecommendation(
                    id="GEO-003",
                    category="geo_readiness",
                    severity=AuditSeverity.WARNING,
                    title="Missing FAQ / PAA Section",
                    message="No FAQ heading or question-style subheadings found in content.",
                    remediation="Incorporate a 'Frequently Asked Questions' section with concise, factual answers targeting People Also Ask queries.",
                )
            )

        # 3. Snippet Bait & Structured Formats (max 25 pts)
        has_ordered_list = bool(re.search(r"(?:^\s*\d+\.\s+[^\n]+|<ol>[\s\S]*?</ol>)", raw_content, re.MULTILINE))
        has_unordered_list = bool(re.search(r"(?:^\s*[\*\-]\s+[^\n]+|<ul>[\s\S]*?</ul>)", raw_content, re.MULTILINE))
        has_table = bool(re.search(r"(?:\|[^\n]+\|\n\|[\:\-\s\|]+\||\<table[\s\S]*?\</table\>)", raw_content))

        structures_found = sum([has_ordered_list, has_unordered_list, has_table])
        if structures_found >= 2:
            score += 25.0
            passed_checks.append("Rich snippet bait formats (lists and/or tables present)")
        elif structures_found == 1:
            score += 18.0
            passed_checks.append("Single structured list or table detected")
            recommendations.append(
                AuditRecommendation(
                    id="GEO-004",
                    category="geo_readiness",
                    severity=AuditSeverity.OPTIMIZATION,
                    title="Enrich Snippet Bait Formats",
                    message="Content has one list structure. Adding comparison tables or step-by-step numbered guides increases AI citation probability.",
                    remediation="Include comparison tables, step-by-step procedural guides, or bulleted feature highlights.",
                )
            )
        else:
            recommendations.append(
                AuditRecommendation(
                    id="GEO-005",
                    category="geo_readiness",
                    severity=AuditSeverity.WARNING,
                    title="Missing Snippet Bait Structures",
                    message="No tables, numbered lists, or bulleted key points detected.",
                    remediation="Convert dense text paragraphs into structured bullet points or comparison tables for easy extraction by AI crawlers.",
                )
            )

        # 4. Quantitative Citations & Data Points (max 20 pts)
        # Search for metrics: percentages (85%), currency ($100), year dates (2026), statistics (e.g. 3.5x, 10ms)
        stats_matches = re.findall(r"\b(?:\d+(?:\.\d+)?%|\$\d+(?:,\d+)*(?:\.\d+)?|\b20\d{2}\b|\d+(?:\.\d+)?(?:x|ms|s|kb|mb|gb|fps))\b", clean_text, re.IGNORECASE)
        stat_count = len(stats_matches)

        if stat_count >= 4:
            score += 20.0
            passed_checks.append(f"High quantitative data density ({stat_count} metrics/citations)")
        elif stat_count >= 1:
            score += 12.0
            passed_checks.append(f"Basic data points detected ({stat_count} metrics)")
            recommendations.append(
                AuditRecommendation(
                    id="GEO-006",
                    category="geo_readiness",
                    severity=AuditSeverity.OPTIMIZATION,
                    title="Enhance Quantitative Evidence",
                    message="Generative search systems heavily favor content with empirical benchmarks, percentages, and verifiable metrics.",
                    remediation="Add statistical figures, benchmark results, percentage improvements, or survey findings to support your claims.",
                )
            )
        else:
            recommendations.append(
                AuditRecommendation(
                    id="GEO-007",
                    category="geo_readiness",
                    severity=AuditSeverity.WARNING,
                    title="No Quantitative Data or Statistics",
                    message="No metrics, percentages, dates, or benchmark statistics detected.",
                    remediation="Ground your content with verifiable figures, empirical data, and quantitative case study results.",
                )
            )

        return min(100.0, score)

    @classmethod
    def _eval_readability(
        cls,
        flesch_score: float,
        words: List[str],
        sentences: List[str],
        raw_content: str,
        passed_checks: List[str],
        recommendations: List[AuditRecommendation],
    ) -> float:
        score = 0.0
        word_count = len(words)
        sentence_count = max(1, len(sentences))
        avg_sentence_len = word_count / sentence_count

        # 1. Flesch Reading Ease (max 40 pts)
        if 60.0 <= flesch_score <= 85.0:
            score += 40.0
            passed_checks.append(f"Optimal Flesch Reading Ease ({flesch_score:.1f} - Plain English)")
        elif 50.0 <= flesch_score < 60.0 or 85.0 < flesch_score <= 95.0:
            score += 30.0
            passed_checks.append(f"Acceptable reading ease ({flesch_score:.1f})")
            recommendations.append(
                AuditRecommendation(
                    id="READ-001",
                    category="readability",
                    severity=AuditSeverity.OPTIMIZATION,
                    title="Fine-Tune Reading Ease",
                    message=f"Flesch Reading Ease is {flesch_score:.1f}. Target between 60.0 and 80.0 for mainstream accessibility.",
                    remediation="Simplify multi-syllable terms or break up complex compound sentences.",
                )
            )
        elif 30.0 <= flesch_score < 50.0:
            score += 20.0
            recommendations.append(
                AuditRecommendation(
                    id="READ-002",
                    category="readability",
                    severity=AuditSeverity.WARNING,
                    title="Difficult Readability Level",
                    message=f"Flesch score is {flesch_score:.1f} (College level). Content may fatigue casual searchers.",
                    remediation="Shorten sentences and replace academic jargon with clear, direct phrasing.",
                )
            )
        else:
            score += 10.0
            recommendations.append(
                AuditRecommendation(
                    id="READ-003",
                    category="readability",
                    severity=AuditSeverity.CRITICAL,
                    title="Extreme Readability Issue",
                    message=f"Flesch Reading Ease is {flesch_score:.1f} (Very Difficult).",
                    remediation="Perform substantial structural rewriting to clarify concepts and shorten paragraph structure.",
                )
            )

        # 2. Average Sentence Length (max 30 pts)
        if 10.0 <= avg_sentence_len <= 20.0:
            score += 30.0
            passed_checks.append(f"Ideal average sentence length ({avg_sentence_len:.1f} words)")
        elif 20.0 < avg_sentence_len <= 25.0:
            score += 20.0
            recommendations.append(
                AuditRecommendation(
                    id="READ-004",
                    category="readability",
                    severity=AuditSeverity.OPTIMIZATION,
                    title="Slightly Long Sentences",
                    message=f"Average sentence length is {avg_sentence_len:.1f} words (ideal: 12-18 words).",
                    remediation="Split long compound clauses into concise, independent sentences.",
                )
            )
        else:
            score += 10.0
            recommendations.append(
                AuditRecommendation(
                    id="READ-005",
                    category="readability",
                    severity=AuditSeverity.WARNING,
                    title="Excessively Long Sentences",
                    message=f"Average sentence length is {avg_sentence_len:.1f} words, creating cognitive strain for readers.",
                    remediation="Break up sentences exceeding 25 words with full stops and transitional words.",
                )
            )

        # 3. Subheading Distribution (max 30 pts)
        headings = re.findall(r"(?:^##?\s+[^\n]+|<h[23][^>]*>.*?</h[23]>)", raw_content, re.IGNORECASE | re.MULTILINE)
        if word_count < 200:
            score += 30.0
        elif headings:
            words_per_section = word_count / len(headings)
            if words_per_section <= 350:
                score += 30.0
                passed_checks.append(f"Excellent heading frequency (every ~{int(words_per_section)} words)")
            elif words_per_section <= 500:
                score += 20.0
                passed_checks.append("Acceptable heading frequency")
                recommendations.append(
                    AuditRecommendation(
                        id="READ-006",
                        category="readability",
                        severity=AuditSeverity.OPTIMIZATION,
                        title="Subheading Spacing",
                        message=f"Average section length between headings is {int(words_per_section)} words (ideal <= 300).",
                        remediation="Insert additional H2/H3 subheadings to break up extended walls of text.",
                    )
                )
            else:
                score += 10.0
                recommendations.append(
                    AuditRecommendation(
                        id="READ-007",
                        category="readability",
                        severity=AuditSeverity.WARNING,
                        title="Infrequent Subheadings",
                        message=f"Subheadings are spaced {int(words_per_section)} words apart.",
                        remediation="Add subheadings at least every 300 words to improve visual scannability.",
                    )
                )
        else:
            score += 5.0
            recommendations.append(
                AuditRecommendation(
                    id="READ-008",
                    category="readability",
                    severity=AuditSeverity.WARNING,
                    title="No Headings in Long Content",
                    message=f"Document contains {word_count} words without any subheadings.",
                    remediation="Introduce descriptive subheadings throughout the article.",
                )
            )

        return min(100.0, score)

    @classmethod
    def _eval_technical_schema(
        cls,
        schema: Optional[Dict[str, Any]],
        canonical_url: str,
        passed_checks: List[str],
        recommendations: List[AuditRecommendation],
    ) -> float:
        score = 0.0

        # 1. Canonical URL (max 20 pts)
        if canonical_url:
            if canonical_url.startswith("https://") and len(canonical_url) > 10:
                score += 20.0
                passed_checks.append("Valid HTTPS canonical URL specified")
            elif canonical_url.startswith("http://"):
                score += 10.0
                recommendations.append(
                    AuditRecommendation(
                        id="TECH-001",
                        category="technical_schema",
                        severity=AuditSeverity.WARNING,
                        title="Non-HTTPS Canonical URL",
                        message=f"Canonical URL '{canonical_url}' is not using secure HTTPS protocol.",
                        remediation="Update canonical URL to use 'https://'.",
                    )
                )
            else:
                score += 5.0
                recommendations.append(
                    AuditRecommendation(
                        id="TECH-002",
                        category="technical_schema",
                        severity=AuditSeverity.WARNING,
                        title="Malformed Canonical URL",
                        message=f"Canonical URL '{canonical_url}' does not look like a valid absolute URL.",
                        remediation="Provide an absolute canonical URL (e.g. 'https://example.com/path').",
                    )
                )
        else:
            recommendations.append(
                AuditRecommendation(
                    id="TECH-003",
                    category="technical_schema",
                    severity=AuditSeverity.WARNING,
                    title="Missing Canonical URL",
                    message="No canonical URL defined.",
                    remediation="Specify a self-referential canonical URL to avoid duplicate content penalties.",
                )
            )

        # 2. Schema.org Markup (max 80 pts)
        if not schema or not isinstance(schema, dict):
            recommendations.append(
                AuditRecommendation(
                    id="TECH-004",
                    category="technical_schema",
                    severity=AuditSeverity.CRITICAL,
                    title="Missing Schema.org Structured Data",
                    message="No Schema.org JSON-LD structured data provided.",
                    remediation="Inject valid JSON-LD schema (Article, BlogPosting, or Product) into the document.",
                )
            )
            return score

        # Has @context? (20 pts)
        ctx = str(schema.get("@context", "")).rstrip("/")
        if "schema.org" in ctx:
            score += 20.0
            passed_checks.append("Valid Schema.org context definition")
        else:
            recommendations.append(
                AuditRecommendation(
                    id="TECH-005",
                    category="technical_schema",
                    severity=AuditSeverity.WARNING,
                    title="Invalid Schema Context",
                    message=f"Schema @context '{ctx}' is invalid or missing.",
                    remediation="Set @context to 'https://schema.org'.",
                )
            )

        # Schema Types (30 pts)
        schema_type = schema.get("@type")
        graph = schema.get("@graph")
        types_found: Set[str] = set()
        if schema_type:
            types_found.add(str(schema_type))
        if isinstance(graph, list):
            for node in graph:
                if isinstance(node, dict) and "@type" in node:
                    types_found.add(str(node["@type"]))

        valid_article_types = {"Article", "BlogPosting", "NewsArticle", "WebPage", "TechArticle", "HowTo", "FAQPage"}
        if types_found & valid_article_types:
            score += 30.0
            passed_checks.append(f"Recognized Schema.org entities ({', '.join(types_found)})")
        else:
            score += 10.0
            recommendations.append(
                AuditRecommendation(
                    id="TECH-006",
                    category="technical_schema",
                    severity=AuditSeverity.WARNING,
                    title="Generic or Unrecognized Schema Type",
                    message=f"Found schema types: {types_found or 'None'}.",
                    remediation="Use specialized Article, BlogPosting, or FAQPage types for rich SERP enhancements.",
                )
            )

        # Required Properties (30 pts)
        # Check for headline/name and author/publisher
        has_headline = False
        has_author = False

        nodes_to_inspect = [schema]
        if isinstance(graph, list):
            nodes_to_inspect.extend([n for n in graph if isinstance(n, dict)])

        for n in nodes_to_inspect:
            if n.get("headline") or n.get("name"):
                has_headline = True
            if n.get("author") or n.get("publisher"):
                has_author = True

        if has_headline and has_author:
            score += 30.0
            passed_checks.append("Required Schema.org properties present (headline, author/publisher)")
        elif has_headline or has_author:
            score += 15.0
            recommendations.append(
                AuditRecommendation(
                    id="TECH-007",
                    category="technical_schema",
                    severity=AuditSeverity.OPTIMIZATION,
                    title="Incomplete Schema Entity Properties",
                    message="Schema is missing either 'headline' or 'author'/'publisher' attributes.",
                    remediation="Populate both headline and author/publisher entities in JSON-LD for rich snippet eligibility.",
                )
            )
        else:
            recommendations.append(
                AuditRecommendation(
                    id="TECH-008",
                    category="technical_schema",
                    severity=AuditSeverity.WARNING,
                    title="Missing Core Schema Fields",
                    message="Neither headline nor author properties found in Schema graph.",
                    remediation="Ensure required Google Rich Result attributes (headline, image, author, datePublished) are populated.",
                )
            )

        return min(100.0, score)

    # -------------------------------------------------------------------------
    # Text Analysis Helpers
    # -------------------------------------------------------------------------

    @classmethod
    def _analyze_text(cls, content: str) -> Tuple[List[str], List[str], int, str]:
        """Strip markup, tokenize words and sentences, count syllables."""
        # 1. Strip HTML tags
        text = re.sub(r"<[^>]+>", " ", content)
        # 2. Strip Markdown code blocks & frontmatter
        text = re.sub(r"^---[\s\S]*?---\n", " ", text)
        text = re.sub(r"```[\s\S]*?```", " ", text)
        # 3. Strip Markdown links [text](url) -> text
        text = re.sub(r"\[([^\]]+)\]\([^\)]+\)", r"\1", text)
        # 4. Strip Markdown headings and blockquotes markers
        text = re.sub(r"^[#>\*\-\+\d\.]+\s+", " ", text, flags=re.MULTILINE)
        # Unescape HTML entities
        text = html.unescape(text)

        # Words
        words = re.findall(r"\b[a-zA-Z0-9_\'-]+\b", text)
        clean_words = [w for w in words if any(c.isalnum() for c in w)]

        # Sentences: split on terminal punctuation OR line breaks
        raw_sentences = re.split(r"(?:[.!?]+(?:\s+|$)|[\n\r]+)", text)
        sentences = [s.strip() for s in raw_sentences if len(s.strip().split()) >= 2]
        if not sentences and clean_words:
            sentences = [" ".join(clean_words)]

        # Syllables
        syllable_count = sum(cls._count_word_syllables(w) for w in clean_words)

        return clean_words, sentences, syllable_count, text

    @classmethod
    def _count_word_syllables(cls, word: str) -> int:
        """Estimate syllable count of an English word."""
        w = word.lower().strip()
        if len(w) <= 3:
            return 1
        # Remove trailing silent e, es, ed
        w = re.sub(r"(?:(?:es|ed|e)$)", "", w)
        # Count vowel groups
        vowel_groups = re.findall(r"[aeiouy]+", w)
        return max(1, len(vowel_groups))

    @classmethod
    def _calc_flesch_reading_ease(
        cls, words: List[str], sentences: List[str], syllables: int
    ) -> float:
        """Calculate Flesch Reading Ease score: 206.835 - 1.015*(words/sentences) - 84.6*(syllables/words)."""
        w_count = len(words)
        s_count = max(1, len(sentences))
        if w_count == 0:
            return 0.0

        score = 206.835 - (1.015 * (w_count / s_count)) - (84.6 * (syllables / w_count))
        return max(0.0, min(100.0, score))

    @classmethod
    def _assign_grade(cls, score: float) -> str:
        """Assign standard letter grade based on composite score."""
        if score >= 95.0:
            return "A+"
        elif score >= 90.0:
            return "A"
        elif score >= 80.0:
            return "B"
        elif score >= 70.0:
            return "C"
        elif score >= 60.0:
            return "D"
        else:
            return "F"
