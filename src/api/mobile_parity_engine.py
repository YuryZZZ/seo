"""Mobile-First Indexing & Responsive Web Design (RWD) Parity Engine.

Evaluates HTML for Google Mobile-First Indexing compliance, viewport configurations,
WCAG 2.1 touch ergonomics, intrusive interstitials, responsive tables/images,
and desktop-to-mobile content/metadata/schema parity.
"""

from datetime import datetime, timezone
import re
from typing import Any, Dict, List, Optional
from bs4 import BeautifulSoup

from src.api.schemas import (
    MobileAuditRequest,
    MobileAuditResponse,
    MobileFixRequest,
    MobileFixResponse,
    MobileIssue,
    MobileIssueSeverity,
    MobileParityAudit,
    MobileParityRequest,
    MobileParityResponse,
    MobileStandardsResponse,
    MobileUsabilityAudit,
    ViewportMeta,
)


class MobileParityEngine:
    """Core evaluation engine for Mobile-First Indexing and Viewport Parity."""

    def __init__(self) -> None:
        """Initialize parser patterns and standards catalogs."""
        self._viewport_directive_regex = re.compile(r"([a-zA-Z\-]+)\s*=\s*([a-zA-Z0-9\.\-]+)")

    def parse_viewport(self, html: str) -> ViewportMeta:
        """Extract and validate HTML <meta name="viewport"> tag attributes.

        Args:
            html: HTML document string to analyze.

        Returns:
            ViewportMeta containing parsed directives and compliance status.
        """
        if not html or not isinstance(html, str):
            return ViewportMeta(has_viewport_tag=False, is_compliant=False)

        soup = BeautifulSoup(html, "html.parser")
        meta_tag = soup.find("meta", attrs={"name": lambda v: v and v.strip().lower() == "viewport"})
        if not meta_tag:
            meta_tag = soup.find(lambda tag: tag.name == "meta" and tag.get("name", "").strip().lower() == "viewport")

        if not meta_tag or not meta_tag.get("content"):
            return ViewportMeta(has_viewport_tag=False, is_compliant=False)

        raw_content = meta_tag.get("content", "").strip()
        width: Optional[str] = None
        initial_scale: Optional[float] = None
        maximum_scale: Optional[float] = None
        minimum_scale: Optional[float] = None
        user_scalable: Optional[bool] = None
        viewport_fit: Optional[str] = None

        directives = [part.strip() for part in raw_content.split(",") if part.strip()]
        for directive in directives:
            match = self._viewport_directive_regex.match(directive)
            if not match:
                clean_dir = directive.lower().replace('"', '').replace("'", "").replace(" ", "")
                if clean_dir in ("width=device-width", "device-width"):
                    width = "device-width"
                continue

            key, val = match.group(1).lower(), match.group(2).lower()
            if key == "width":
                width = val
            elif key == "initial-scale":
                try:
                    initial_scale = float(val)
                except ValueError:
                    pass
            elif key == "maximum-scale":
                try:
                    maximum_scale = float(val)
                except ValueError:
                    pass
            elif key == "minimum-scale":
                try:
                    minimum_scale = float(val)
                except ValueError:
                    pass
            elif key == "user-scalable":
                if val in ("no", "0"):
                    user_scalable = False
                elif val in ("yes", "1"):
                    user_scalable = True
            elif key == "viewport-fit":
                viewport_fit = val

        # Check compliance against Google Mobile-First and WCAG criteria:
        # 1. width must be device-width
        # 2. initial-scale should be ~1.0
        # 3. user-scalable must not be disabled (user_scalable=False or maximum_scale < 2.0)
        is_compliant = True
        if not width or width.lower() != "device-width":
            is_compliant = False
        if initial_scale is not None and not (0.9 <= initial_scale <= 1.1):
            is_compliant = False
        if user_scalable is False:
            is_compliant = False
        if maximum_scale is not None and maximum_scale < 2.0:
            is_compliant = False

        return ViewportMeta(
            raw_content=raw_content,
            has_viewport_tag=True,
            width=width,
            initial_scale=initial_scale,
            maximum_scale=maximum_scale,
            minimum_scale=minimum_scale,
            user_scalable=user_scalable,
            viewport_fit=viewport_fit,
            is_compliant=is_compliant,
        )

    def audit_usability(self, html: str) -> MobileUsabilityAudit:
        """Audit mobile HTML ergonomics, touch targets, tables, and popups.

        Args:
            html: HTML document string to analyze.

        Returns:
            MobileUsabilityAudit containing score, elements details, and issue list.
        """
        if not html or not isinstance(html, str) or not html.strip():
            raise ValueError("HTML content cannot be empty")

        soup = BeautifulSoup(html, "html.parser")
        viewport = self.parse_viewport(html)
        issues: List[MobileIssue] = []
        score = 100.0

        # 1. Viewport Meta Tag Audits
        if not viewport.has_viewport_tag:
            score -= 40.0
            issues.append(
                MobileIssue(
                    code="VIEWPORT_MISSING",
                    severity=MobileIssueSeverity.CRITICAL,
                    title="Missing Viewport Meta Tag",
                    description="The page lacks a <meta name='viewport'> tag, forcing mobile browsers to render a 980px desktop view.",
                    recommendation="Add <meta name='viewport' content='width=device-width, initial-scale=1.0'> to <head>.",
                )
            )
        else:
            if viewport.width and viewport.width.lower() != "device-width":
                score -= 25.0
                issues.append(
                    MobileIssue(
                        code="VIEWPORT_FIXED_WIDTH",
                        severity=MobileIssueSeverity.CRITICAL,
                        title="Fixed Viewport Width Configured",
                        description=f"Viewport width is set to '{viewport.width}' instead of 'device-width', causing horizontal overflow.",
                        recommendation="Set width=device-width in the viewport meta tag.",
                    )
                )
            if viewport.user_scalable is False or (viewport.maximum_scale is not None and viewport.maximum_scale < 2.0):
                score -= 15.0
                issues.append(
                    MobileIssue(
                        code="VIEWPORT_ZOOM_DISABLED",
                        severity=MobileIssueSeverity.WARNING,
                        title="Pinch-to-Zoom Disabled",
                        description="Disabling pinch-to-zoom violates WCAG 2.1 AA (1.4.4 Resize Text) and hinders visually impaired users.",
                        recommendation="Remove user-scalable=no and allow maximum-scale >= 2.0 or omit maximum-scale.",
                    )
                )
            if viewport.initial_scale is not None and not (0.9 <= viewport.initial_scale <= 1.1):
                score -= 10.0
                issues.append(
                    MobileIssue(
                        code="VIEWPORT_SCALE_SUBOPTIMAL",
                        severity=MobileIssueSeverity.WARNING,
                        title="Suboptimal Initial Scale",
                        description=f"Initial scale is set to {viewport.initial_scale}, which may disorient mobile visitors on load.",
                        recommendation="Set initial-scale=1.0 in the viewport meta tag.",
                    )
                )

        # 2. Touch Target Ergonomics Audit (48x48 CSS px standard)
        small_targets: List[Dict[str, Any]] = []
        interactive_tags = soup.find_all(["button", "a", "input", "select", "textarea"])
        for el in interactive_tags:
            style = el.get("style", "").lower()
            classes = " ".join(el.get("class", [])).lower()
            text_snippet = el.get_text(strip=True)[:30] or el.get("aria-label", "") or el.get("name", "")

            is_small = False
            detected_dim = ""

            w_match = re.search(r"width\s*:\s*(\d+)px", style)
            h_match = re.search(r"height\s*:\s*(\d+)px", style)
            if w_match and int(w_match.group(1)) < 48:
                is_small = True
                detected_dim += f"width: {w_match.group(1)}px "
            if h_match and int(h_match.group(1)) < 48:
                is_small = True
                detected_dim += f"height: {h_match.group(1)}px"

            if any(k in classes for k in ["btn-xs", "small-btn", "touch-target-small", "icon-btn-tiny"]):
                is_small = True
                detected_dim += "[tiny-button-class]"

            if is_small:
                small_targets.append(
                    {
                        "tag": el.name,
                        "text": text_snippet,
                        "class": classes,
                        "detected_dimension": detected_dim.strip(),
                    }
                )

        small_count = len(small_targets)
        if small_count > 0:
            penalty = min(25.0, small_count * 5.0)
            score -= penalty
            issues.append(
                MobileIssue(
                    code="TOUCH_TARGET_TOO_SMALL",
                    severity=MobileIssueSeverity.WARNING,
                    title=f"Undersized Touch Targets Detected ({small_count} items)",
                    description="Interactive elements (buttons, links, form inputs) smaller than 48x48 CSS pixels cause tap errors.",
                    recommendation="Ensure interactive touch targets are at least 48x48px with at least 8px spacing.",
                )
            )

        # 3. Intrusive Interstitials & Overlay Detection
        intrusive_count = 0
        overlay_elements = soup.find_all(
            lambda tag: tag.has_attr("class")
            and any(
                c in " ".join(tag.get("class", [])).lower()
                for c in [
                    "modal-overlay",
                    "interstitial",
                    "popup-overlay",
                    "subscribe-modal",
                    "fullscreen-modal",
                    "lead-capture-modal",
                ]
            )
        )
        for tag in soup.find_all(["div", "section", "aside"]):
            style = tag.get("style", "").lower()
            if "position: fixed" in style and ("width: 100%" in style or "height: 100%" in style):
                intrusive_count += 1

        intrusive_count += len(overlay_elements)
        if intrusive_count > 0:
            score -= 20.0
            issues.append(
                MobileIssue(
                    code="INTRUSIVE_INTERSTITIAL_DETECTED",
                    severity=MobileIssueSeverity.CRITICAL,
                    title="Intrusive Full-Screen Interstitial Detected",
                    description="Full-screen or high-coverage modal overlays trigger Google's Intrusive Interstitial penalty on mobile.",
                    recommendation="Use modest inline banners or defer popups until deliberate user engagement.",
                )
            )

        # 4. Responsive Tables Audit
        unresponsive_tables = 0
        tables = soup.find_all("table")
        for tbl in tables:
            parent = tbl.parent
            parent_style = parent.get("style", "").lower() if parent else ""
            parent_class = " ".join(parent.get("class", [])).lower() if parent else ""

            is_wrapped = (
                "overflow-x: auto" in parent_style
                or "overflow: auto" in parent_style
                or "table-responsive" in parent_class
                or "overflow-x-auto" in parent_class
            )
            if not is_wrapped:
                unresponsive_tables += 1

        if unresponsive_tables > 0:
            score -= min(20.0, unresponsive_tables * 10.0)
            issues.append(
                MobileIssue(
                    code="UNRESPONSIVE_TABLE_DETECTED",
                    severity=MobileIssueSeverity.WARNING,
                    title=f"Unresponsive Data Tables Detected ({unresponsive_tables} tables)",
                    description="Wide data tables without horizontal overflow wrappers will break the mobile viewport layout.",
                    recommendation="Wrap tables in a <div style='overflow-x: auto;'> or .table-responsive container.",
                )
            )

        # 5. Responsive Images Ratio
        images = soup.find_all("img")
        responsive_img_count = 0
        total_images = len(images)
        if total_images > 0:
            for img in images:
                is_responsive = False
                if img.get("srcset"):
                    is_responsive = True
                elif img.parent and img.parent.name == "picture":
                    is_responsive = True
                else:
                    classes = " ".join(img.get("class", [])).lower()
                    style = img.get("style", "").lower()
                    if any(c in classes for c in ["img-fluid", "responsive", "w-full", "max-w-full"]):
                        is_responsive = True
                    elif "max-width: 100%" in style or "width: 100%" in style:
                        is_responsive = True

                if is_responsive:
                    responsive_img_count += 1

            responsive_ratio = round(responsive_img_count / total_images, 2)
            if responsive_ratio < 0.7:
                score -= 15.0
                issues.append(
                    MobileIssue(
                        code="UNRESPONSIVE_IMAGES",
                        severity=MobileIssueSeverity.WARNING,
                        title=f"Suboptimal Responsive Images ({int(responsive_ratio * 100)}% responsive)",
                        description="Rigid or non-fluid images without srcset or max-width:100% risk viewport overflow or wasted bandwidth.",
                        recommendation="Implement srcset, <picture>, or apply 'max-width: 100%; height: auto;' in CSS.",
                    )
                )
        else:
            responsive_ratio = 1.0

        final_score = max(0.0, min(100.0, round(score, 1)))

        return MobileUsabilityAudit(
            viewport=viewport,
            usability_score=final_score,
            small_touch_targets_count=small_count,
            touch_target_details=small_targets[:10],
            intrusive_interstitials_count=intrusive_count,
            unresponsive_tables_count=unresponsive_tables,
            responsive_images_ratio=responsive_ratio,
            issues=issues,
        )

    def audit_parity(self, desktop_html: str, mobile_html: str) -> MobileParityAudit:
        """Evaluate parity between desktop and mobile HTML documents.

        Args:
            desktop_html: Desktop version HTML string.
            mobile_html: Mobile version HTML string.

        Returns:
            MobileParityAudit comparing content, metadata, schema, and links.
        """
        if (
            not desktop_html
            or not isinstance(desktop_html, str)
            or not desktop_html.strip()
            or not mobile_html
            or not isinstance(mobile_html, str)
            or not mobile_html.strip()
        ):
            raise ValueError("Both desktop_html and mobile_html must be non-empty")

        soup_d = BeautifulSoup(desktop_html, "html.parser")
        soup_m = BeautifulSoup(mobile_html, "html.parser")
        issues: List[MobileIssue] = []
        score = 100.0

        # Extract Schema.org JSON-LD structured data BEFORE decomposing scripts
        schemas_d = len(soup_d.find_all("script", attrs={"type": "application/ld+json"}))
        schemas_m = len(soup_m.find_all("script", attrs={"type": "application/ld+json"}))

        # 1. Content Word Count (decompose scripts/styles now for clean text calculation)
        for s in soup_d(["script", "style", "noscript", "svg"]):
            s.decompose()
        for s in soup_m(["script", "style", "noscript", "svg"]):
            s.decompose()

        text_d = soup_d.get_text(separator=" ", strip=True)
        text_m = soup_m.get_text(separator=" ", strip=True)
        words_d = len(re.findall(r"\b\w+\b", text_d))
        words_m = len(re.findall(r"\b\w+\b", text_m))

        parity_ratio = round(words_m / max(1, words_d), 2)
        if parity_ratio < 0.75:
            score -= 25.0
            issues.append(
                MobileIssue(
                    code="CONTENT_DEFICIT_MOBILE",
                    severity=MobileIssueSeverity.WARNING,
                    title=f"Significant Mobile Content Deficit ({int(parity_ratio * 100)}% of desktop)",
                    description="Mobile page contains significantly less textual content than desktop, harming ranking under Mobile-First Indexing.",
                    recommendation="Ensure primary editorial content and FAQs are identically accessible on mobile devices.",
                )
            )

        # 2. Heading Structure (H1-H6)
        headings_d = len(soup_d.find_all(["h1", "h2", "h3", "h4", "h5", "h6"]))
        headings_m = len(soup_m.find_all(["h1", "h2", "h3", "h4", "h5", "h6"]))
        if headings_m < headings_d * 0.7:
            score -= 15.0
            issues.append(
                MobileIssue(
                    code="HEADINGS_DEFICIT_MOBILE",
                    severity=MobileIssueSeverity.WARNING,
                    title="Missing Headings on Mobile",
                    description=f"Mobile version has {headings_m} headings vs {headings_d} on desktop, weakening topical relevance.",
                    recommendation="Retain identical H1-H3 heading hierarchies across both desktop and mobile viewports.",
                )
            )

        # 3. Schema.org JSON-LD Structured Data
        if schemas_d > 0 and schemas_m < schemas_d:
            score -= 30.0
            issues.append(
                MobileIssue(
                    code="SCHEMA_MISSING_MOBILE",
                    severity=MobileIssueSeverity.CRITICAL,
                    title="Structured Data Missing on Mobile",
                    description=f"Desktop contains {schemas_d} JSON-LD blocks but mobile contains only {schemas_m}. Mobile-First crawler will omit rich snippets.",
                    recommendation="Render all Schema.org JSON-LD markup on mobile versions identically to desktop.",
                )
            )

        # 4. Internal Linking & Crawl Equity
        links_d = len([a for a in soup_d.find_all("a", href=True) if not a["href"].startswith("http") or "example.com" in a["href"]])
        links_m = len([a for a in soup_m.find_all("a", href=True) if not a["href"].startswith("http") or "example.com" in a["href"]])
        if links_d > 5 and links_m < links_d * 0.6:
            score -= 15.0
            issues.append(
                MobileIssue(
                    code="INTERNAL_LINKS_REDUCED_MOBILE",
                    severity=MobileIssueSeverity.WARNING,
                    title="Internal Links Truncated on Mobile",
                    description=f"Mobile version features {links_m} links vs {links_d} on desktop, impairing PageRank distribution.",
                    recommendation="Ensure critical contextual navigation links and footer navigation are accessible on mobile.",
                )
            )

        # 5. Metadata Parity: Title, Description, Canonical, Robots
        def _get_title(soup: BeautifulSoup) -> str:
            t = soup.find("title")
            return t.get_text(strip=True).lower() if t else ""

        def _get_meta_desc(soup: BeautifulSoup) -> str:
            m = soup.find("meta", attrs={"name": lambda v: v and v.strip().lower() == "description"})
            return m.get("content", "").strip().lower() if m else ""

        def _get_canonical(soup: BeautifulSoup) -> str:
            c = soup.find("link", attrs={"rel": lambda v: v and "canonical" in v.lower()})
            return c.get("href", "").strip().rstrip("/").lower() if c else ""

        def _get_robots(soup: BeautifulSoup) -> str:
            r = soup.find("meta", attrs={"name": lambda v: v and v.strip().lower() in ["robots", "googlebot"]})
            return r.get("content", "").strip().lower() if r else ""

        title_match = _get_title(soup_d) == _get_title(soup_m)
        desc_match = _get_meta_desc(soup_d) == _get_meta_desc(soup_m)
        canonical_match = _get_canonical(soup_d) == _get_canonical(soup_m)
        robots_match = _get_robots(soup_d) == _get_robots(soup_m)

        if not title_match:
            score -= 20.0
            issues.append(
                MobileIssue(
                    code="TITLE_PARITY_MISMATCH",
                    severity=MobileIssueSeverity.CRITICAL,
                    title="Title Tag Mismatch Between Viewports",
                    description="Desktop and mobile title tags differ, causing ranking fluctuations.",
                    recommendation="Synchronize <title> tags identically across desktop and mobile versions.",
                )
            )
        if not desc_match:
            score -= 15.0
            issues.append(
                MobileIssue(
                    code="META_DESCRIPTION_MISMATCH",
                    severity=MobileIssueSeverity.WARNING,
                    title="Meta Description Mismatch Between Viewports",
                    description="Mobile meta description diverges from desktop, causing inconsistent SERP snippets.",
                    recommendation="Synchronize meta description tags identically across viewports.",
                )
            )
        if not canonical_match:
            score -= 30.0
            issues.append(
                MobileIssue(
                    code="CANONICAL_PARITY_MISMATCH",
                    severity=MobileIssueSeverity.CRITICAL,
                    title="Canonical URL Target Mismatch",
                    description="Canonical link points to conflicting targets between desktop and mobile.",
                    recommendation="Point canonical tag to the self-same authoritative URL across all viewports.",
                )
            )
        if not robots_match:
            score -= 25.0
            issues.append(
                MobileIssue(
                    code="ROBOTS_DIRECTIVE_MISMATCH",
                    severity=MobileIssueSeverity.CRITICAL,
                    title="Robots Indexing Directives Mismatch",
                    description="Robots directives (e.g. noindex, nofollow) disagree between desktop and mobile.",
                    recommendation="Ensure identical robots indexing directives across both viewports.",
                )
            )

        metadata_parity = {
            "title_match": title_match,
            "meta_description_match": desc_match,
            "canonical_match": canonical_match,
            "robots_match": robots_match,
        }

        final_score = max(0.0, min(100.0, round(score, 1)))

        return MobileParityAudit(
            parity_score=final_score,
            desktop_word_count=words_d,
            mobile_word_count=words_m,
            content_parity_ratio=parity_ratio,
            desktop_headings_count=headings_d,
            mobile_headings_count=headings_m,
            desktop_schemas_count=schemas_d,
            mobile_schemas_count=schemas_m,
            desktop_links_count=links_d,
            mobile_links_count=links_m,
            metadata_parity=metadata_parity,
            issues=issues,
        )

    def audit_resource(self, request: MobileAuditRequest) -> MobileAuditResponse:
        """Run comprehensive Mobile-First Indexing and usability evaluation.

        Args:
            request: MobileAuditRequest with mobile HTML and optional desktop HTML.

        Returns:
            MobileAuditResponse with usability, parity, score, and recommendations.
        """
        usability = self.audit_usability(request.html)
        parity: Optional[MobileParityAudit] = None

        if request.desktop_html:
            parity = self.audit_parity(request.desktop_html, request.html)
            composite_score = round(0.5 * usability.usability_score + 0.5 * parity.parity_score, 1)
        else:
            composite_score = usability.usability_score

        has_critical = any(i.severity == MobileIssueSeverity.CRITICAL for i in usability.issues)
        if parity:
            has_critical = has_critical or any(i.severity == MobileIssueSeverity.CRITICAL for i in parity.issues)

        mobile_ready = (
            usability.viewport.is_compliant
            and composite_score >= 80.0
            and not has_critical
        )

        all_issues = list(usability.issues)
        if parity:
            all_issues.extend(parity.issues)

        recs: List[str] = []
        for issue in all_issues:
            if issue.recommendation and issue.recommendation not in recs:
                recs.append(issue.recommendation)

        if not recs and mobile_ready:
            recs.append("Page fully satisfies Google Mobile-First Indexing and WCAG 2.1 touch ergonomics standards.")

        return MobileAuditResponse(
            url=request.url,
            usability=usability,
            parity=parity,
            composite_score=composite_score,
            mobile_ready=mobile_ready,
            all_issues=all_issues,
            summary_recommendations=recs,
            audited_at=datetime.now(timezone.utc),
        )

    @classmethod
    def audit(cls, request: MobileAuditRequest) -> MobileAuditResponse:
        """Classmethod entry point for auditing single or dual page mobile readiness."""
        return cls().audit_resource(request)

    @classmethod
    def audit_parity_endpoint(cls, request: MobileParityRequest) -> MobileParityResponse:
        """Classmethod entry point for direct viewport parity audit."""
        engine = cls()
        parity_audit = engine.audit_parity(request.desktop_html, request.mobile_html)
        recs: List[str] = [i.recommendation for i in parity_audit.issues if i.recommendation]
        if not recs and parity_audit.parity_score >= 90.0:
            recs.append("Desktop and mobile versions maintain excellent content and metadata parity.")

        return MobileParityResponse(
            url=request.url,
            parity=parity_audit,
            issues=parity_audit.issues,
            recommendations=recs,
            audited_at=datetime.now(timezone.utc),
        )

    @classmethod
    def generate_fixes(cls, request: MobileFixRequest) -> MobileFixResponse:
        """Generate production-ready viewport meta tags, responsive CSS, and wrappers.

        Args:
            request: MobileFixRequest with desired fix modules.

        Returns:
            MobileFixResponse containing HTML tags, CSS rules, and code snippets.
        """
        viewport_tag = '<meta name="viewport" content="width=device-width, initial-scale=1.0">'

        css_lines: List[str] = [
            "/* ==========================================================================",
            "   Mobile-First Responsive Web Design & Touch Ergonomics Stylesheet",
            "   ========================================================================== */",
        ]

        if request.include_touch_targets:
            css_lines.extend([
                "",
                "/* WCAG 2.1 AA Compliant Touch Targets (Minimum 48x48px) */",
                "button, a.btn, input[type='button'], input[type='submit'], .touch-target {",
                "  min-width: 48px;",
                "  min-height: 48px;",
                "  display: inline-flex;",
                "  align-items: center;",
                "  justify-content: center;",
                "  margin: 4px 0;",
                "  touch-action: manipulation;",
                "}",
            ])

        if request.include_responsive_tables:
            css_lines.extend([
                "",
                "/* Responsive Horizontal Scroll Wrapper for Wide Data Tables */",
                ".table-responsive {",
                "  width: 100%;",
                "  overflow-x: auto;",
                "  -webkit-overflow-scrolling: touch;",
                "  margin-bottom: 1.5rem;",
                "}",
                ".table-responsive table {",
                "  width: 100%;",
                "  border-collapse: collapse;",
                "}",
            ])

        if request.include_responsive_media:
            css_lines.extend([
                "",
                "/* Fluid Media & Responsive Image Rules */",
                "img, picture, video, canvas, svg {",
                "  max-width: 100%;",
                "  height: auto;",
                "  display: block;",
                "}",
            ])

        css_rules = "\n".join(css_lines)

        wrapper_example = (
            "<!-- Responsive Table Example -->\n"
            '<div class="table-responsive">\n'
            '  <table class="table">\n'
            "    <thead>\n"
            "      <tr><th>Feature</th><th>Desktop</th><th>Mobile</th></tr>\n"
            "    </thead>\n"
            "    <tbody>\n"
            "      <tr><td>Viewport</td><td>1920x1080</td><td>390x844</td></tr>\n"
            "    </tbody>\n"
            "  </table>\n"
            "</div>\n\n"
            "<!-- Compliant Touch Target Example -->\n"
            '<button type="button" class="touch-target btn-primary">\n'
            "  <span>Submit Inquiry</span>\n"
            "</button>"
        )

        return MobileFixResponse(
            viewport_html_tag=viewport_tag,
            css_rules=css_rules,
            html_wrapper_example=wrapper_example,
        )

    @classmethod
    def get_standards(cls) -> MobileStandardsResponse:
        """Return authoritative Mobile-First Indexing and WCAG 2.1 touch standards."""
        viewport_standards = {
            "canonical_tag": '<meta name="viewport" content="width=device-width, initial-scale=1.0">',
            "prohibited_directives": [
                "user-scalable=no",
                "user-scalable=0",
                "maximum-scale=1.0",
                "width=320",
                "width=1024",
            ],
            "allowed_directives": [
                "width=device-width",
                "initial-scale=1.0",
                "viewport-fit=cover",
            ],
        }

        touch_benchmarks = {
            "minimum_target_size": "48x48 CSS pixels",
            "ios_human_interface_minimum": "44x44 points",
            "minimum_spacing": "8 CSS pixels between neighboring interactive targets",
            "standard_reference": "WCAG 2.1 Success Criterion 2.5.5 Target Size",
        }

        parity_checklist = [
            "Content Parity: Body text and multimedia must be equivalent across viewports.",
            "Metadata Parity: <title> and meta description must match identically.",
            "Directives Parity: Robots tags (noindex/nofollow) must agree on desktop and mobile.",
            "Canonical Parity: Canonical URLs must point to identical authoritative endpoints.",
            "Structured Data: Schema.org JSON-LD scripts must be present on mobile DOM.",
            "Internal Links: Core contextual links must be crawlable by Googlebot Smartphone.",
        ]

        anti_patterns = [
            {
                "name": "Intrusive Interstitials",
                "risk": "Search ranking demotion by Google Mobile-Friendly algorithm.",
                "solution": "Use subtle native banners that do not obscure primary content.",
            },
            {
                "name": "Disabling Pinch-to-Zoom",
                "risk": "WCAG 2.1 AA non-compliance and poor accessibility.",
                "solution": "Remove user-scalable=no and allow user resizing.",
            },
            {
                "name": "Truncated Mobile Content",
                "risk": "Lost keyword topical authority under 100% Mobile-First Indexing.",
                "solution": "Serve complete editorial content to mobile visitors using responsive layouts.",
            },
            {
                "name": "Missing Mobile Schema.org",
                "risk": "Loss of Google Rich Results and Knowledge Graph presence.",
                "solution": "Render identical structured data on both mobile and desktop views.",
            },
        ]

        return MobileStandardsResponse(
            viewport_standards=viewport_standards,
            touch_target_benchmarks=touch_benchmarks,
            parity_checklist=parity_checklist,
            anti_patterns_guide=anti_patterns,
        )
