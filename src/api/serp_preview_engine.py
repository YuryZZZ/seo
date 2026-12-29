"""
SERP Snippet Preview, Desktop/Mobile Pixel Truncation & Rich Result CTR Optimization Engine.

Implements Google Search typographical rendering rules:
- Proportional font metrics based on Arial / Roboto:
  * Title: Arial 20px (Desktop threshold: 600px, Mobile threshold: 540px)
  * Meta Description: Arial 14px (Desktop threshold: 960px, Mobile threshold: 680px)
- Word-boundary respectful truncation with ellipsis ("...")
- URL and Breadcrumb formatting
- Rich result badge simulations (Review stars, Product pricing/stock, Dates, FAQs)
- Empirical Organic Click-Through Rate (CTR) scoring model (0-100)
- Automated high-CTR title variations and remediation generator
"""

import re
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Set, Tuple
from urllib.parse import urlparse

from src.api.schemas import (
    BreadcrumbItem,
    CtrFactor,
    CtrScoreTier,
    DeviceSnippetPreview,
    FaqSnippetItem,
    PixelWidthRequest,
    PixelWidthResponse,
    RichSnippetConfig,
    SerpDevice,
    SerpPreviewRequest,
    SerpPreviewResponse,
    SerpStandardsCatalogResponse,
    TitleOptimizeRequest,
    TitleOptimizeResponse,
    TitleVariation,
)


class SerpPreviewEngine:
    """
    High-performance, pure-Python SERP snippet simulation and typographical engine.
    Calculates exact Arial proportional pixel widths, simulates Google Desktop and Mobile
    SERP viewports, models rich snippet elements, and evaluates organic CTR propensity.
    """

    # Authoritative pixel thresholds for Google SERP
    DESKTOP_TITLE_MAX_PX = 600.0
    MOBILE_TITLE_MAX_PX = 540.0
    DESKTOP_DESC_MAX_PX = 960.0
    MOBILE_DESC_MAX_PX = 680.0

    # Base font sizes
    TITLE_FONT_SIZE = 20
    DESC_FONT_SIZE = 14

    # Arial 20px glyph character width table (in pixels)
    # Calibrated against standard browser rendering of Arial at 20px
    ARIAL_20PX_WIDTHS: Dict[str, float] = {
        # Lowercase
        "a": 11.0, "b": 11.0, "c": 10.0, "d": 11.0, "e": 11.0, "f": 6.0, "g": 11.0,
        "h": 11.0, "i": 4.5, "j": 4.5, "k": 10.0, "l": 4.5, "m": 16.5, "n": 11.0,
        "o": 11.0, "p": 11.0, "q": 11.0, "r": 6.5, "s": 10.0, "t": 6.0, "u": 11.0,
        "v": 10.0, "w": 14.5, "x": 10.0, "y": 10.0, "z": 10.0,
        # Uppercase
        "A": 13.5, "B": 13.5, "C": 14.5, "D": 14.5, "E": 13.5, "F": 12.0, "G": 15.5,
        "H": 14.5, "I": 5.5, "J": 10.0, "K": 13.5, "L": 11.0, "M": 16.5, "N": 14.5,
        "O": 15.5, "P": 13.5, "Q": 15.5, "R": 14.5, "S": 13.5, "T": 12.0, "U": 14.5,
        "V": 13.5, "W": 19.5, "X": 13.5, "Y": 13.5, "Z": 12.0,
        # Numbers
        "0": 11.0, "1": 11.0, "2": 11.0, "3": 11.0, "4": 11.0,
        "5": 11.0, "6": 11.0, "7": 11.0, "8": 11.0, "9": 11.0,
        # Common Punctuation & Symbols
        " ": 5.5, ".": 5.5, ",": 5.5, ":": 5.5, ";": 5.5, "!": 5.5, "?": 11.0,
        "'": 4.0, "\"": 7.0, "`": 5.5, "^": 9.0, "~": 11.5, "-": 7.0, "–": 11.0, "—": 20.0,
        "_": 11.0, "/": 6.0, "\\": 6.0, "|": 5.5, "(": 6.5, ")": 6.5, "[": 6.5, "]": 6.5,
        "{": 6.5, "}": 6.5, "<": 11.5, ">": 11.5, "=": 11.5, "+": 11.5, "*": 8.0,
        "&": 13.5, "%": 17.5, "$": 11.0, "€": 11.0, "£": 11.0, "¥": 11.0, "@": 20.0,
        "#": 11.0, "•": 7.0, "·": 5.5, "›": 7.0, "»": 11.0, "«": 11.0,
    }

    # Default widths for unmapped characters
    DEFAULT_ASCII_WIDTH = 11.0
    DEFAULT_WIDE_CHAR_WIDTH = 20.0

    # High CTR Trigger & Power Words
    POWER_WORDS: Set[str] = {
        "best", "ultimate", "complete", "definitive", "guide", "review", "reviews",
        "proven", "checklist", "free", "fast", "easy", "step-by-step", "simple",
        "expert", "top", "essential", "strategies", "secrets", "framework", "tutorial",
        "examples", "case study", "vs", "versus", "template", "templates", "works",
        "how to", "why", "what is",
    }

    def __init__(self):
        pass

    def calculate_pixel_width(self, text: str, font_size: int = 20) -> float:
        """
        Calculates proportional pixel width for a text string using Arial metrics.
        Scales linearly with the requested font size (base = 20px).
        """
        if not text:
            return 0.0

        scale = font_size / self.TITLE_FONT_SIZE
        total_px = 0.0

        for char in text:
            if char in self.ARIAL_20PX_WIDTHS:
                char_px = self.ARIAL_20PX_WIDTHS[char]
            elif ord(char) > 127:
                # Non-ASCII or CJK or emoji characters are wider
                char_px = self.DEFAULT_WIDE_CHAR_WIDTH
            else:
                char_px = self.DEFAULT_ASCII_WIDTH

            total_px += char_px

        return round(total_px * scale, 1)

    def truncate_to_pixel_width(
        self,
        text: str,
        max_px: float,
        font_size: int = 20,
        ellipsis: str = "...",
    ) -> Tuple[str, bool, float]:
        """
        Truncates text so that rendered width including ellipsis does not exceed max_px.
        Prefers word-boundary truncation; falls back to character truncation if needed.
        Returns: (rendered_text, is_truncated, final_pixel_width).
        """
        clean_text = text.strip() if text else ""
        if not clean_text:
            return ("", False, 0.0)

        total_px = self.calculate_pixel_width(clean_text, font_size=font_size)
        if total_px <= max_px:
            return (clean_text, False, total_px)

        ellipsis_px = self.calculate_pixel_width(ellipsis, font_size=font_size)
        available_px = max_px - ellipsis_px
        if available_px <= 0:
            return (ellipsis, True, ellipsis_px)

        # Walk characters to find character cutoff point
        current_px = 0.0
        cutoff_char_idx = 0
        scale = font_size / self.TITLE_FONT_SIZE

        for idx, char in enumerate(clean_text):
            if char in self.ARIAL_20PX_WIDTHS:
                char_px = self.ARIAL_20PX_WIDTHS[char]
            elif ord(char) > 127:
                char_px = self.DEFAULT_WIDE_CHAR_WIDTH
            else:
                char_px = self.DEFAULT_ASCII_WIDTH

            char_px *= scale
            if current_px + char_px > available_px:
                break
            current_px += char_px
            cutoff_char_idx = idx + 1

        preliminary_cut = clean_text[:cutoff_char_idx].rstrip()

        # Word-boundary check: if we truncated mid-word, try snapping to last space
        last_space = preliminary_cut.rfind(" ")
        if last_space != -1 and last_space >= len(clean_text) * 0.4:
            candidate_cut = preliminary_cut[:last_space].rstrip()
            # If candidate cut is not too short, use it
            if len(candidate_cut) >= 10:
                preliminary_cut = candidate_cut

        # Strip trailing punctuation before appending ellipsis
        preliminary_cut = preliminary_cut.rstrip(" ,;:-|/–—")
        rendered = preliminary_cut + ellipsis
        rendered_px = self.calculate_pixel_width(rendered, font_size=font_size)

        return (rendered, True, rendered_px)

    def format_visible_url(
        self,
        url: str,
        breadcrumbs: Optional[List[BreadcrumbItem]] = None,
    ) -> str:
        """
        Formats URL into Google-style display string or breadcrumbs hierarchy.
        """
        if breadcrumbs and len(breadcrumbs) > 0:
            crumb_names = [b.name.strip() for b in breadcrumbs if b.name and b.name.strip()]
            if crumb_names:
                return " › ".join(crumb_names)

        # Fallback to parsed URL path
        try:
            parsed = urlparse(url)
            domain = parsed.netloc or parsed.path.split("/")[0]
            if domain.startswith("www."):
                domain = domain[4:]

            path_parts = [p for p in parsed.path.strip("/").split("/") if p]
            if not path_parts:
                return domain

            # Clean slugs into friendly names
            clean_crumbs = [domain]
            for part in path_parts:
                # Replace hyphens with spaces or keep short
                slug = part.replace("-", " ").replace("_", " ").title()
                clean_crumbs.append(slug)

            return " › ".join(clean_crumbs[:4])
        except Exception:
            return url

    def build_rich_elements(self, rich: Optional[RichSnippetConfig]) -> List[str]:
        """
        Constructs user-visible badge strings for rich snippet elements.
        """
        elements: List[str] = []
        if not rich:
            return elements

        # 1. Star Rating
        if rich.rating_value is not None and rich.rating_value > 0:
            stars = "★" * int(round(rich.rating_value)) + "☆" * (5 - int(round(rich.rating_value)))
            rev_str = f" ({rich.review_count:,} reviews)" if rich.review_count is not None else ""
            elements.append(f"{stars} {rich.rating_value:.1f}{rev_str}")

        # 2. Product Price & Availability
        if rich.price is not None:
            curr = rich.currency or "$"
            stock_status = f" · {rich.availability}" if rich.availability else ""
            elements.append(f"{curr}{rich.price:.2f}{stock_status}")

        # 3. Publication Date
        if rich.published_date:
            elements.append(f"Published: {rich.published_date}")

        # 4. FAQ preview
        if rich.faq_items and len(rich.faq_items) > 0:
            q_count = len(rich.faq_items)
            elements.append(f"FAQ Rich Snippet ({q_count} questions)")

        return elements

    def score_ctr(
        self,
        title: str,
        description: Optional[str],
        desktop_title_px: float,
        desktop_title_truncated: bool,
        mobile_title_truncated: bool,
        rich: Optional[RichSnippetConfig] = None,
        brand_name: Optional[str] = None,
    ) -> Tuple[float, CtrScoreTier, List[CtrFactor], List[str]]:
        """
        Evaluates organic click-through propensity based on empirical SERP signals.
        Returns: (score, tier, factors, suggestions).
        """
        base_score = 50.0
        factors: List[CtrFactor] = []
        suggestions: List[str] = []

        title_lower = title.lower()

        # 1. Truncation Penalties
        if desktop_title_truncated:
            delta = -12.0
            base_score += delta
            factors.append(CtrFactor(
                factor_name="Desktop Title Truncation",
                impact="negative",
                score_delta=delta,
                description=f"Title exceeds desktop boundary ({desktop_title_px:.1f}px > {self.DESKTOP_TITLE_MAX_PX}px), cutting off key value messaging.",
            ))
            suggestions.append(f"Shorten title to under {self.DESKTOP_TITLE_MAX_PX}px for desktop (currently {desktop_title_px:.1f}px).")
        else:
            if 450.0 <= desktop_title_px <= self.DESKTOP_TITLE_MAX_PX:
                delta = 6.0
                base_score += delta
                factors.append(CtrFactor(
                    factor_name="Optimal Title Pixel Coverage",
                    impact="positive",
                    score_delta=delta,
                    description="Title effectively occupies the available desktop SERP visual real estate without truncating.",
                ))

        if mobile_title_truncated:
            delta = -8.0
            base_score += delta
            factors.append(CtrFactor(
                factor_name="Mobile Title Truncation",
                impact="negative",
                score_delta=delta,
                description=f"Title truncates on mobile devices (exceeds {self.MOBILE_TITLE_MAX_PX}px).",
            ))
            suggestions.append(f"Consider a concise title variant under {self.MOBILE_TITLE_MAX_PX}px for optimal mobile CTR.")

        # 2. Too Short Title Penalty
        if desktop_title_px < 260.0:
            delta = -10.0
            base_score += delta
            factors.append(CtrFactor(
                factor_name="Undersized Title Tag",
                impact="negative",
                score_delta=delta,
                description=f"Title is very short ({desktop_title_px:.1f}px), underutilizing SERP visual presence and click potential.",
            ))
            suggestions.append("Expand title tag with secondary keywords, value proposition, or brand name.")

        # 3. Numbers & Statistics
        if re.search(r"\b\d+\b", title):
            delta = 8.0
            base_score += delta
            factors.append(CtrFactor(
                factor_name="Numeric Hook Included",
                impact="positive",
                score_delta=delta,
                description="Inclusion of numbers or statistics in title increases visual scannability and boosts CTR.",
            ))
        else:
            suggestions.append("Incorporate specific numbers (e.g. '7 Proven Tips', 'Top 10 Tools') to elevate click attraction.")

        # 4. Freshness Year Anchor
        current_year = datetime.now(timezone.utc).year
        target_years = {str(current_year), str(current_year + 1), str(current_year - 1)}
        found_year = any(yr in title for yr in target_years)
        if found_year:
            delta = 8.0
            base_score += delta
            factors.append(CtrFactor(
                factor_name="Freshness Year Anchor",
                impact="positive",
                score_delta=delta,
                description=f"Contains temporal anchor ({', '.join(target_years)}), signaling up-to-date content to searchers.",
            ))
        else:
            suggestions.append(f"Consider appending the current year '[{current_year}]' to highlight freshness.")

        # 5. Brackets & Parentheses
        if re.search(r"[\[\(\{].*?[\]\)\}]", title):
            delta = 6.0
            base_score += delta
            factors.append(CtrFactor(
                factor_name="Curiosity Brackets / Parentheses",
                impact="positive",
                score_delta=delta,
                description="Bracketed qualifiers (e.g. '[Case Study]', '(Free Template)') break visual monotony.",
            ))

        # 6. Power & Trigger Words
        found_power_words = [pw for pw in self.POWER_WORDS if re.search(r"\b" + re.escape(pw) + r"\b", title_lower)]
        if found_power_words:
            delta = min(10.0, len(found_power_words) * 4.0)
            base_score += delta
            factors.append(CtrFactor(
                factor_name="Emotional & Authority Power Words",
                impact="positive",
                score_delta=delta,
                description=f"Identified high-performing CTR power words: {', '.join(found_power_words[:3])}.",
            ))
        else:
            suggestions.append("Inject compelling power words like 'Ultimate', 'Proven', 'Step-by-Step', or 'Definitive'.")

        # 7. Brand Separation
        if brand_name and brand_name.lower() in title_lower:
            if any(sep in title for sep in [" | ", " - ", " – ", " — ", " : "]):
                delta = 4.0
                base_score += delta
                factors.append(CtrFactor(
                    factor_name="Clean Brand Formatting",
                    impact="positive",
                    score_delta=delta,
                    description="Brand name is cleanly separated at the end of the title tag.",
                ))
        elif any(sep in title for sep in [" | ", " - ", " – ", " — "]):
            delta = 3.0
            base_score += delta
            factors.append(CtrFactor(
                factor_name="Structured Delimiter Present",
                impact="positive",
                score_delta=delta,
                description="Uses standard title delimiter to separate headline from entity or brand.",
            ))

        # 8. ALL CAPS Spam
        words = title.split()
        caps_words = [w for w in words if len(w) >= 3 and w.isupper() and w not in {"SEO", "GEO", "AI", "API", "URL", "CTR", "CSS", "HTML", "JSON", "PPC", "B2B", "B2C", "SaaS"}]
        if len(caps_words) >= 2:
            delta = -10.0
            base_score += delta
            factors.append(CtrFactor(
                factor_name="Excessive ALL-CAPS Words",
                impact="negative",
                score_delta=delta,
                description=f"ALL-CAPS words ({', '.join(caps_words)}) resemble clickbait/spam and reduce user trust.",
            ))
            suggestions.append("Avoid excessive ALL-CAPS words in the title tag.")

        # 9. Excessive Punctuation
        if re.search(r"[!?]{2,}", title):
            delta = -8.0
            base_score += delta
            factors.append(CtrFactor(
                factor_name="Excessive Punctuation Spam",
                impact="negative",
                score_delta=delta,
                description="Contains consecutive punctuation marks ('!!' or '??') which trigger spam filters.",
            ))
            suggestions.append("Remove repetitive exclamation or question marks.")

        # 10. Keyword Stuffing Check
        lower_tokens = re.findall(r"\b[a-z]{3,}\b", title_lower)
        token_counts: Dict[str, int] = {}
        for tok in lower_tokens:
            if tok not in {"and", "the", "for", "with", "from", "how", "what", "why"}:
                token_counts[tok] = token_counts.get(tok, 0) + 1
        stuffed_tokens = [tok for tok, cnt in token_counts.items() if cnt >= 3]
        if stuffed_tokens:
            delta = -12.0
            base_score += delta
            factors.append(CtrFactor(
                factor_name="Keyword Repetition / Stuffing",
                impact="negative",
                score_delta=delta,
                description=f"Repetitive word usage ({', '.join(stuffed_tokens)}) harms readability and signals spam.",
            ))
            suggestions.append(f"Eliminate repeated keywords like '{stuffed_tokens[0]}' in title.")

        # 11. Meta Description Evaluation
        if not description or not description.strip():
            delta = -15.0
            base_score += delta
            factors.append(CtrFactor(
                factor_name="Missing Meta Description",
                impact="negative",
                score_delta=delta,
                description="Page lacks a custom meta description; search engines will extract an arbitrary text snippet.",
            ))
            suggestions.append("Add a targeted meta description (between 120 and 155 characters / 600-900px).")
        else:
            desc_px = self.calculate_pixel_width(description, font_size=self.DESC_FONT_SIZE)
            if desc_px > self.DESKTOP_DESC_MAX_PX:
                delta = -5.0
                base_score += delta
                factors.append(CtrFactor(
                    factor_name="Desktop Description Truncation",
                    impact="negative",
                    score_delta=delta,
                    description=f"Meta description exceeds desktop snippet limit ({desc_px:.1f}px > {self.DESKTOP_DESC_MAX_PX}px).",
                ))
                suggestions.append(f"Trim meta description to under {self.DESKTOP_DESC_MAX_PX}px for desktop.")
            elif desc_px >= 400.0:
                delta = 5.0
                base_score += delta
                factors.append(CtrFactor(
                    factor_name="Comprehensive Meta Description",
                    impact="positive",
                    score_delta=delta,
                    description="Meta description has strong informative depth without premature truncation.",
                ))

        # 12. Rich Result Enhancements
        if rich:
            if rich.rating_value and rich.rating_value > 0:
                delta = 10.0
                base_score += delta
                factors.append(CtrFactor(
                    factor_name="Star Rating Schema Present",
                    impact="positive",
                    score_delta=delta,
                    description=f"AggregateRating stars ({rich.rating_value:.1f}/5.0) provide major visual dominance.",
                ))
            if rich.price is not None:
                delta = 6.0
                base_score += delta
                factors.append(CtrFactor(
                    factor_name="Product Price / Offer Badge",
                    impact="positive",
                    score_delta=delta,
                    description="Commercial pricing information signals transparency to high-intent searchers.",
                ))
            if rich.breadcrumbs and len(rich.breadcrumbs) > 0:
                delta = 4.0
                base_score += delta
                factors.append(CtrFactor(
                    factor_name="Breadcrumb Hierarchy Schema",
                    impact="positive",
                    score_delta=delta,
                    description="Clean breadcrumb navigation path improves trust and structure readability.",
                ))
            if rich.faq_items and len(rich.faq_items) > 0:
                delta = 6.0
                base_score += delta
                factors.append(CtrFactor(
                    factor_name="FAQ Rich Accordion Dropdown",
                    impact="positive",
                    score_delta=delta,
                    description=f"FAQ rich schema ({len(rich.faq_items)} items) expands SERP vertical footprint.",
                ))

        # Final score bounding
        final_score = max(0.0, min(100.0, round(base_score, 1)))

        if final_score >= 80.0:
            tier = CtrScoreTier.EXCELLENT
        elif final_score >= 65.0:
            tier = CtrScoreTier.GOOD
        elif final_score >= 50.0:
            tier = CtrScoreTier.AVERAGE
        else:
            tier = CtrScoreTier.POOR

        return (final_score, tier, factors, suggestions)

    def generate_preview(self, req: SerpPreviewRequest) -> SerpPreviewResponse:
        """
        Executes full SERP preview analysis for desktop and mobile viewports.
        """
        raw_title = req.title.strip()
        raw_desc = (req.description or "").strip()

        # Desktop Preview
        dt_title, dt_trunc, dt_px = self.truncate_to_pixel_width(
            raw_title,
            max_px=self.DESKTOP_TITLE_MAX_PX,
            font_size=self.TITLE_FONT_SIZE,
        )
        dt_desc, dd_trunc, dd_px = self.truncate_to_pixel_width(
            raw_desc,
            max_px=self.DESKTOP_DESC_MAX_PX,
            font_size=self.DESC_FONT_SIZE,
        )

        # Mobile Preview
        mb_title, mb_trunc, mb_px = self.truncate_to_pixel_width(
            raw_title,
            max_px=self.MOBILE_TITLE_MAX_PX,
            font_size=self.TITLE_FONT_SIZE,
        )
        mb_desc, md_trunc, md_px = self.truncate_to_pixel_width(
            raw_desc,
            max_px=self.MOBILE_DESC_MAX_PX,
            font_size=self.DESC_FONT_SIZE,
        )

        # Formatting visible URLs & Breadcrumbs
        crumbs = req.rich_snippet.breadcrumbs if req.rich_snippet else None
        visible_url = self.format_visible_url(req.url, breadcrumbs=crumbs)
        rich_elements = self.build_rich_elements(req.rich_snippet)

        desktop_preview = DeviceSnippetPreview(
            device=SerpDevice.DESKTOP,
            title_pixel_width=dt_px,
            title_max_pixels=self.DESKTOP_TITLE_MAX_PX,
            title_truncated=dt_trunc,
            rendered_title=dt_title,
            description_pixel_width=dd_px,
            description_max_pixels=self.DESKTOP_DESC_MAX_PX,
            description_truncated=dd_trunc,
            rendered_description=dt_desc,
            visible_url=visible_url,
            rich_elements_rendered=rich_elements,
        )

        mobile_preview = DeviceSnippetPreview(
            device=SerpDevice.MOBILE,
            title_pixel_width=mb_px,
            title_max_pixels=self.MOBILE_TITLE_MAX_PX,
            title_truncated=mb_trunc,
            rendered_title=mb_title,
            description_pixel_width=md_px,
            description_max_pixels=self.MOBILE_DESC_MAX_PX,
            description_truncated=md_trunc,
            rendered_description=mb_desc,
            visible_url=visible_url,
            rich_elements_rendered=rich_elements,
        )

        ctr_score, ctr_tier, factors, suggestions = self.score_ctr(
            title=raw_title,
            description=raw_desc,
            desktop_title_px=dt_px,
            desktop_title_truncated=dt_trunc,
            mobile_title_truncated=mb_trunc,
            rich=req.rich_snippet,
            brand_name=req.brand_name,
        )

        # Build summary
        summary = (
            f"SERP Preview Audit: CTR Score is {ctr_score}/100 ({ctr_tier.value.upper()}). "
            f"Title measures {dt_px:.1f}px (Desktop {'TRUNCATED' if dt_trunc else 'Fits'}, "
            f"Mobile {'TRUNCATED' if mb_trunc else 'Fits'}). "
            f"{len(rich_elements)} rich result element(s) detected."
        )

        return SerpPreviewResponse(
            desktop_preview=desktop_preview,
            mobile_preview=mobile_preview,
            ctr_score=ctr_score,
            ctr_tier=ctr_tier,
            factors=factors,
            remediation_suggestions=suggestions,
            summary=summary,
        )

    def optimize_title(self, req: TitleOptimizeRequest) -> TitleOptimizeResponse:
        """
        Generates optimized, high-CTR title variations tailored to fit pixel boundaries.
        """
        original = req.title.strip()
        orig_px = self.calculate_pixel_width(original, font_size=self.TITLE_FONT_SIZE)
        current_year = datetime.now(timezone.utc).year

        brand = req.brand_name.strip() if req.brand_name else ""
        keyword = req.target_keyword.strip() if req.target_keyword else ""

        # Base target pixel limit
        limit_px = req.target_pixel_limit or (
            self.MOBILE_TITLE_MAX_PX if req.device == SerpDevice.MOBILE else self.DESKTOP_TITLE_MAX_PX
        )

        variations: List[TitleVariation] = []
        recommendations: List[str] = []

        # Helper to register variant
        def add_variant(t_text: str, strategy: str):
            clean_t = t_text.strip()
            # If exceeds limit, gracefully truncate
            cut_t, _, final_px = self.truncate_to_pixel_width(
                clean_t,
                max_px=limit_px,
                font_size=self.TITLE_FONT_SIZE,
            )
            cut_t = cut_t.rstrip(" .")
            px_val = self.calculate_pixel_width(cut_t, font_size=self.TITLE_FONT_SIZE)
            variations.append(TitleVariation(
                title=cut_t,
                pixel_width=px_val,
                fits_desktop=px_val <= self.DESKTOP_TITLE_MAX_PX,
                fits_mobile=px_val <= self.MOBILE_TITLE_MAX_PX,
                strategy=strategy,
            ))

        # 1. Front-Loaded Keyword Strategy
        if keyword:
            kw_title = keyword.title()
            brand_suffix = f" | {brand}" if brand else ""
            add_variant(f"{kw_title}: Complete Guide & Checklist{brand_suffix}", "Front-Loaded Keyword + Authority Anchor")
        else:
            add_variant(f"{original} - Complete Guide", "Authority Expansion")

        # 2. Year & Freshness Bracket Strategy
        base_core = original.split("|")[0].split("-")[0].strip()
        add_variant(f"{base_core} [{current_year} Guide]", "Freshness Year Bracket")

        # 3. Numeric & High-CTR Hook
        if not re.search(r"\b\d+\b", base_core):
            add_variant(f"Top 10 Ways to Master {base_core}", "Numbered Listicle Hook")
        else:
            add_variant(f"{base_core} (Proven Strategies)", "Curiosity Qualifier Hook")

        # 4. Ultra-Compact Mobile-Safe Strategy
        mobile_limit = self.MOBILE_TITLE_MAX_PX
        compact_t, _, compact_px = self.truncate_to_pixel_width(
            original,
            max_px=mobile_limit,
            font_size=self.TITLE_FONT_SIZE,
            ellipsis="",
        )
        compact_t = compact_t.rstrip(" -|/:")
        px_val = self.calculate_pixel_width(compact_t, font_size=self.TITLE_FONT_SIZE)
        variations.append(TitleVariation(
            title=compact_t,
            pixel_width=px_val,
            fits_desktop=px_val <= self.DESKTOP_TITLE_MAX_PX,
            fits_mobile=px_val <= self.MOBILE_TITLE_MAX_PX,
            strategy="Strict Mobile-Safe Boundary Trimming",
        ))

        # Recommendations
        recommendations.append(f"Target a title length between 480px and {self.DESKTOP_TITLE_MAX_PX}px for desktop maximum visual impact.")
        recommendations.append(f"Ensure the core unique selling proposition appears within the first {self.MOBILE_TITLE_MAX_PX}px for mobile visitors.")
        if brand:
            recommendations.append(f"Place brand '{brand}' at the very end using a clean pipe '|' or dash '-' delimiter.")

        return TitleOptimizeResponse(
            original_title=original,
            original_pixel_width=orig_px,
            variations=variations,
            recommendations=recommendations,
        )

    def get_standards_catalog(self) -> SerpStandardsCatalogResponse:
        """
        Returns authoritative Google SERP typographical specifications and benchmarks.
        """
        return SerpStandardsCatalogResponse(
            pixel_limits={
                "desktop": {
                    "title_max_pixels": self.DESKTOP_TITLE_MAX_PX,
                    "title_recommended_min_pixels": 450.0,
                    "description_max_pixels": self.DESKTOP_DESC_MAX_PX,
                    "description_recommended_min_pixels": 600.0,
                },
                "mobile": {
                    "title_max_pixels": self.MOBILE_TITLE_MAX_PX,
                    "title_recommended_min_pixels": 380.0,
                    "description_max_pixels": self.MOBILE_DESC_MAX_PX,
                    "description_recommended_min_pixels": 450.0,
                },
            },
            ctr_power_words=sorted(list(self.POWER_WORDS)),
            ctr_penalties={
                "desktop_title_truncation": "-12 points. Abruptly cut titles prevent searchers from reading the key hook or benefit.",
                "mobile_title_truncation": "-8 points. Over 60% of search queries occur on mobile where truncation is harsher.",
                "undersized_title": "-10 points. Titles under 260px underutilize SERP pixel real estate.",
                "missing_meta_description": "-15 points. Without an explicit description, Google pulls automated snippets that may be unengaging.",
                "all_caps_spam": "-10 points. ALL-CAPS words trigger spam resistance and decrease trust.",
                "keyword_stuffing": "-12 points. Repeating the same keyword 3+ times depresses readability and triggers algorithmic filtering.",
                "punctuation_spam": "-8 points. Repetitive exclamation points (!!) reduce professional credibility.",
            },
            rich_snippet_types={
                "AggregateRating": "Displays star graphics (★) and total reviews count directly under the title.",
                "Product / Offer": "Displays product price, currency, and real-time inventory availability status.",
                "BreadcrumbList": "Replaces raw URL paths with structured hierarchical navigation trails.",
                "FAQPage": "Expands vertical SERP footprint with expandable question/answer accordions.",
                "Article / Date": "Displays published or last-modified timestamps indicating freshness.",
            },
            best_practices=[
                "Front-load the primary focus keyword within the first 35-40 characters (approx 300px).",
                "Keep title length strictly under 600px for desktop and under 540px for mobile to prevent unsightly '...' truncation.",
                "Use bracketed qualifiers like [2026], [Guide], or (Free Template) to boost CTR by up to 38%.",
                "Ensure every target page has a dedicated meta description between 120-155 characters (under 960px).",
                "Implement Schema.org JSON-LD to unlock rich result star ratings and pricing badges.",
            ],
        )


# Functional aliases
_default_engine = SerpPreviewEngine()


def generate_serp_preview(req: SerpPreviewRequest) -> SerpPreviewResponse:
    """Convenience functional wrapper for SerpPreviewEngine.generate_preview."""
    return _default_engine.generate_preview(req)


def optimize_serp_title(req: TitleOptimizeRequest) -> TitleOptimizeResponse:
    """Convenience functional wrapper for SerpPreviewEngine.optimize_title."""
    return _default_engine.optimize_title(req)


def measure_pixel_width(req: PixelWidthRequest) -> PixelWidthResponse:
    """Convenience functional wrapper for measuring text pixel width."""
    px = _default_engine.calculate_pixel_width(req.text, font_size=req.font_size)
    char_count = len(req.text)
    avg_px = round(px / char_count, 2) if char_count > 0 else 0.0
    return PixelWidthResponse(
        text=req.text,
        font_size=req.font_size,
        pixel_width=px,
        character_count=char_count,
        average_pixels_per_char=avg_px,
    )


def get_serp_standards() -> SerpStandardsCatalogResponse:
    """Convenience functional wrapper for retrieving SERP standards catalog."""
    return _default_engine.get_standards_catalog()
