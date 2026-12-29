"""Next-Gen Image Optimization, Responsive Breakpoints, CLS Attribution & Visual Media SEO Engine.

Provides enterprise-grade image performance analysis, modern format (AVIF/WebP) payload projection,
Cumulative Layout Shift (CLS) unsized media risk attribution, Largest Contentful Paint (LCP) priority loading heuristics,
responsive <picture> syntax synthesis, server-side content negotiation rule generation, and authoritative standards.
"""

from __future__ import annotations

import math
import os
import re
from typing import Any, Dict, List, Optional
from urllib.parse import urlparse

from src.api.schemas import (
    ImageAuditItem,
    ImageAuditRequest,
    ImageAuditResponse,
    ImageFetchPriority,
    ImageFormat,
    ImageLoadingStrategy,
    ImageRiskLevel,
    ImageServerRulesRequest,
    ImageServerRulesResponse,
    ImageStandardsResponse,
    ResponsiveMarkupRequest,
    ResponsiveMarkupResponse,
)


class ImageOptimizerEngine:
    """Enterprise visual media performance, responsive image, and layout shift evaluation engine."""

    # Compression savings projections relative to legacy formats
    SAVINGS_FACTORS: Dict[ImageFormat, float] = {
        ImageFormat.JPEG: 0.50,  # ~50% savings targeting AVIF
        ImageFormat.PNG: 0.45,   # ~45% savings targeting AVIF
        ImageFormat.GIF: 0.80,   # ~80% savings converting animated GIF to video/animated WebP
        ImageFormat.WEBP: 0.20,  # ~20% potential savings upgrading WebP to AVIF
        ImageFormat.AVIF: 0.0,   # Already modern state-of-the-art
        ImageFormat.SVG: 0.0,    # Vector graphic
        ImageFormat.UNKNOWN: 0.35, # Conservative blended estimate
    }

    # Common generic placeholder words in alt text
    GENERIC_ALT_PATTERNS = {
        "image", "photo", "picture", "img", "untitled", "placeholder",
        "graphic", "banner", "screenshot", "icon", "logo", "thumbnail"
    }

    def detect_format(self, url: str, declared_format: ImageFormat = ImageFormat.UNKNOWN) -> ImageFormat:
        """Infer image format from declared format or URL path extension."""
        if declared_format != ImageFormat.UNKNOWN:
            return declared_format

        try:
            path = urlparse(url).path.lower()
        except Exception:
            path = url.lower()

        _, ext = os.path.splitext(path)
        ext = ext.lstrip(".").strip()

        ext_map = {
            "jpg": ImageFormat.JPEG,
            "jpeg": ImageFormat.JPEG,
            "png": ImageFormat.PNG,
            "gif": ImageFormat.GIF,
            "webp": ImageFormat.WEBP,
            "avif": ImageFormat.AVIF,
            "svg": ImageFormat.SVG,
        }
        return ext_map.get(ext, ImageFormat.UNKNOWN)

    def evaluate_single_image(self, item: ImageAuditItem, viewport_width: int = 1200) -> ImageAuditItem:
        """Audit an individual image for format efficiency, CLS risk, LCP heuristics, and a11y."""
        issues: List[str] = list(item.issues)
        detected_fmt = self.detect_format(item.url, item.format)

        # 1. Format & Compression Evaluation
        suggested_fmt: Optional[ImageFormat] = None
        potential_savings = 0

        if detected_fmt in (ImageFormat.JPEG, ImageFormat.PNG):
            suggested_fmt = ImageFormat.AVIF
            issues.append(
                f"Legacy format ({detected_fmt.value.upper()}): Convert to AVIF or WebP for ~40-60% payload reduction."
            )
        elif detected_fmt == ImageFormat.GIF:
            suggested_fmt = ImageFormat.WEBP
            issues.append(
                "Legacy GIF format: Convert animated GIF to HTML5 <video> (MP4/WebM) or animated WebP for up to 80% payload savings."
            )
        elif detected_fmt == ImageFormat.WEBP:
            suggested_fmt = ImageFormat.AVIF
        elif detected_fmt == ImageFormat.UNKNOWN:
            suggested_fmt = ImageFormat.WEBP

        if item.file_size_bytes and item.file_size_bytes > 0:
            factor = self.SAVINGS_FACTORS.get(detected_fmt, 0.0)
            potential_savings = int(item.file_size_bytes * factor)

        # 2. Cumulative Layout Shift (CLS) & Dimensions
        has_both_dims = (item.width is not None and item.width > 0) and (item.height is not None and item.height > 0)
        has_single_dim = (item.width is not None and item.width > 0) ^ (item.height is not None and item.height > 0)

        if has_single_dim:
            issues.append(
                "Incomplete dimension attributes: both width and height must be declared to allow browsers to compute intrinsic aspect ratio."
            )
        elif not has_both_dims and not item.has_aspect_ratio:
            issues.append(
                "Missing explicit HTML width and height attributes or CSS aspect-ratio: browser cannot reserve layout space before download, triggering Cumulative Layout Shift (CLS)."
            )

        # 3. Oversized Image / Viewport Matching Heuristics
        if item.natural_width and item.width and item.width > 0:
            if item.natural_width > 2.2 * item.width:
                issues.append(
                    f"Oversized image delivery: natural width ({item.natural_width}px) is >2x display width ({item.width}px). Serving unnecessarily large asset wastes bandwidth, memory, and decode time."
                )
        elif item.natural_width and item.natural_width > 2.5 * viewport_width:
            issues.append(
                f"Image natural width ({item.natural_width}px) significantly exceeds viewport width ({viewport_width}px). Implement responsive srcset to serve appropriately sized assets."
            )

        # 4. LCP & Priority Loading Heuristics
        if item.is_hero_lcp:
            if item.loading == ImageLoadingStrategy.LAZY:
                issues.append(
                    "Critical LCP Anti-pattern: Above-the-fold hero image is marked with loading='lazy'. This delays image fetch until layout calculation, degrading LCP by 200-800ms."
                )
            if item.fetchpriority != ImageFetchPriority.HIGH:
                issues.append(
                    "Hero image missing fetchpriority='high': explicitly prioritizing the hero asset signals the browser to fetch it concurrently with initial critical resources."
                )
        else:
            if item.loading != ImageLoadingStrategy.LAZY and item.format != ImageFormat.SVG:
                issues.append(
                    "Below-the-fold or non-hero image lacks loading='lazy'. Offscreen images should be deferred to conserve initial connection bandwidth."
                )
            if item.fetchpriority == ImageFetchPriority.HIGH:
                issues.append(
                    "Non-hero image has fetchpriority='high', which unnecessarily competes for network bandwidth with the primary LCP candidate."
                )

        # 5. Accessibility & Image SEO
        if item.is_decorative:
            if item.alt_text and len(item.alt_text.strip()) > 0:
                issues.append(
                    "Decorative image (is_decorative=True) has non-empty alt text. Purely decorative graphics should use alt='' to prevent screen readers from announcing redundant content."
                )
        else:
            if item.alt_text is None:
                issues.append(
                    "Missing alt attribute: WCAG 2.1 a11y violation and missed Google Image search indexing opportunity."
                )
            elif len(item.alt_text.strip()) == 0:
                issues.append(
                    "Empty alt attribute on non-decorative image: provide meaningful descriptive text or set is_decorative=True."
                )
            else:
                alt_clean = item.alt_text.strip().lower()
                alt_tokens = set(re.findall(r"\w+", alt_clean))
                if alt_tokens and alt_tokens.issubset(self.GENERIC_ALT_PATTERNS):
                    issues.append(
                        f"Generic placeholder alt text detected ('{item.alt_text}'). Provide descriptive, context-specific description."
                    )
                elif len(item.alt_text) > 150:
                    issues.append(
                        f"Alt text is excessively verbose ({len(item.alt_text)} characters). Keep alt text succinct (recommended <= 125 characters)."
                    )

        return ImageAuditItem(
            url=item.url,
            format=detected_fmt,
            width=item.width,
            height=item.height,
            natural_width=item.natural_width,
            natural_height=item.natural_height,
            file_size_bytes=item.file_size_bytes,
            alt_text=item.alt_text,
            is_hero_lcp=item.is_hero_lcp,
            loading=item.loading,
            fetchpriority=item.fetchpriority,
            has_aspect_ratio=item.has_aspect_ratio,
            is_decorative=item.is_decorative,
            issues=issues,
            potential_savings_bytes=potential_savings,
            suggested_format=suggested_fmt,
        )

    def audit_images(self, request: ImageAuditRequest) -> ImageAuditResponse:
        """Run comprehensive visual media audit across a collection of page images."""
        audited_images = [
            self.evaluate_single_image(img, request.viewport_width)
            for img in request.images
        ]

        total_images = len(audited_images)
        total_bytes = sum(i.file_size_bytes or 0 for i in audited_images)
        total_potential_savings = sum(i.potential_savings_bytes for i in audited_images)

        potential_savings_percentage = (
            round((total_potential_savings / total_bytes) * 100.0, 2)
            if total_bytes > 0
            else 0.0
        )

        unsized_images_count = sum(
            1 for i in audited_images
            if ((i.width is None or i.width <= 0) or (i.height is None or i.height <= 0))
            and not i.has_aspect_ratio
        )

        hero_unsized_count = sum(
            1 for i in audited_images
            if i.is_hero_lcp and (
                ((i.width is None or i.width <= 0) or (i.height is None or i.height <= 0))
                and not i.has_aspect_ratio
            )
        )

        # CLS Risk Score calculation (0.0 to 100.0)
        if total_images > 0:
            ratio_unsized = unsized_images_count / total_images
            base_cls = ratio_unsized * 70.0
            hero_cls_penalty = hero_unsized_count * 25.0
            cls_risk_score = min(100.0, round(base_cls + hero_cls_penalty, 2))
        else:
            cls_risk_score = 0.0

        hero_lcp_issues_count = sum(
            1 for i in audited_images
            if i.is_hero_lcp and any("LCP" in issue or "fetchpriority" in issue for issue in i.issues)
        )

        alt_issues_count = sum(
            1 for i in audited_images
            if any("alt" in issue.lower() for issue in i.issues)
        )

        # Composite Image Health Score calculation (0.0 to 100.0)
        score = 100.0
        # Deduct for CLS risk
        score -= (cls_risk_score * 0.35)

        # Deduct for hero LCP issues
        score -= min(30.0, hero_lcp_issues_count * 15.0)

        # Deduct for unoptimized payload
        if total_bytes > 0:
            savings_fraction = total_potential_savings / total_bytes
            score -= min(25.0, savings_fraction * 25.0)

        # Deduct for alt text / a11y issues
        if total_images > 0:
            alt_defect_ratio = alt_issues_count / total_images
            score -= (alt_defect_ratio * 15.0)

        image_health_score = max(0.0, min(100.0, round(score, 2)))

        if image_health_score >= 90.0:
            health_status = ImageRiskLevel.OPTIMAL
        elif image_health_score >= 75.0:
            health_status = ImageRiskLevel.ACCEPTABLE
        elif image_health_score >= 50.0:
            health_status = ImageRiskLevel.DEGRADED
        else:
            health_status = ImageRiskLevel.CRITICAL

        # Compile prioritized actionable recommendations
        recommendations: List[str] = []
        if unsized_images_count > 0:
            recommendations.append(
                f"Add explicit width and height attributes or CSS aspect-ratio to {unsized_images_count} image(s) to eliminate Cumulative Layout Shift (CLS)."
            )
        if hero_lcp_issues_count > 0:
            recommendations.append(
                "Optimize LCP hero image(s): remove loading='lazy' and add fetchpriority='high' to accelerate above-the-fold rendering."
            )
        if total_potential_savings > 50_000:
            savings_kb = round(total_potential_savings / 1024, 1)
            recommendations.append(
                f"Convert legacy JPEG/PNG images to modern AVIF and WebP to save approximately {savings_kb} KB ({potential_savings_percentage}% reduction)."
            )
        if alt_issues_count > 0:
            recommendations.append(
                f"Resolve {alt_issues_count} image alt text defect(s) to achieve WCAG 2.1 AA compliance and enhance image search indexing."
            )
        if not recommendations:
            recommendations.append("Visual media configuration conforms to Core Web Vitals and SEO best practices.")

        return ImageAuditResponse(
            page_url=request.page_url,
            total_images=total_images,
            total_bytes=total_bytes,
            total_potential_savings_bytes=total_potential_savings,
            potential_savings_percentage=potential_savings_percentage,
            unsized_images_count=unsized_images_count,
            cls_risk_score=cls_risk_score,
            hero_lcp_issues_count=hero_lcp_issues_count,
            alt_issues_count=alt_issues_count,
            image_health_score=image_health_score,
            health_status=health_status,
            audited_images=audited_images,
            recommendations=recommendations,
        )

    def generate_responsive_markup(self, request: ResponsiveMarkupRequest) -> ResponsiveMarkupResponse:
        """Synthesize standards-compliant HTML <picture> markup with AVIF/WebP sources and responsive breakpoints."""
        base_src = request.src
        base_name, _ = os.path.splitext(base_src)
        w = request.width
        h = request.height

        # Simplify aspect ratio using GCD
        divisor = math.gcd(w, h) if w > 0 and h > 0 else 1
        rw = w // divisor
        rh = h // divisor
        css_aspect_ratio = f"aspect-ratio: {rw} / {rh};"

        # Construct responsive srcset strings
        breakpoints = sorted(list(set(request.breakpoints)))
        avif_entries = []
        webp_entries = []

        for bp in breakpoints:
            avif_entries.append(f"{base_name}-{bp}w.avif {bp}w")
            webp_entries.append(f"{base_name}-{bp}w.webp {bp}w")

        avif_srcset = ", ".join(avif_entries)
        webp_srcset = ", ".join(webp_entries)

        sizes_attr = request.sizes or "(max-width: 768px) 100vw, 1200px"

        loading_attr = 'loading="eager"' if request.is_hero else 'loading="lazy"'
        fetchpriority_attr = 'fetchpriority="high"' if request.is_hero else 'fetchpriority="auto"'
        decoding_attr = 'decoding="async"'

        picture_lines = [
            "<picture>",
            f'  <source type="image/avif" srcset="{avif_srcset}" sizes="{sizes_attr}">',
            f'  <source type="image/webp" srcset="{webp_srcset}" sizes="{sizes_attr}">',
            f'  <img src="{base_src}" alt="{request.alt}" width="{w}" height="{h}" {loading_attr} {fetchpriority_attr} {decoding_attr} style="{css_aspect_ratio} width: 100%; height: auto;">',
            "</picture>",
        ]
        picture_html = "\n".join(picture_lines)

        preload_tag: Optional[str] = None
        if request.is_hero:
            preload_tag = (
                f'<link rel="preload" as="image" href="{base_src}" type="image/avif" '
                f'imagesrcset="{avif_srcset}" imagesizes="{sizes_attr}" fetchpriority="high">'
            )

        return ResponsiveMarkupResponse(
            picture_html=picture_html,
            preload_link_tag=preload_tag,
            css_aspect_ratio=css_aspect_ratio,
            avif_srcset=avif_srcset,
            webp_srcset=webp_srcset,
        )

    def generate_server_rules(self, request: ImageServerRulesRequest) -> ImageServerRulesResponse:
        """Generate server configuration rules for automatic AVIF/WebP content negotiation based on Accept header."""
        server = request.server_type.strip().lower()
        prefix = request.media_path_prefix

        if server == "nginx":
            config = (
                f"# Nginx Content Negotiation for AVIF & WebP with fallback to original\n"
                f"map $http_accept $webp_suffix {{\n"
                f'    default "";\n'
                f'    "~*image/avif" ".avif";\n'
                f'    "~*image/webp" ".webp";\n'
                f"}}\n\n"
                f"location {prefix} {{\n"
                f"    add_header Vary Accept;\n"
                f"    try_files $uri$webp_suffix $uri =404;\n"
                f"    expires 365d;\n"
                f'    add_header Cache-Control "public, max-age=31536000, immutable";\n'
                f"}}\n"
            )
            doc = "Include in Nginx server or http context. Automatically checks for .avif or .webp counterpart."
        elif server == "apache":
            config = (
                f"# Apache .htaccess Content Negotiation for AVIF & WebP\n"
                f"<IfModule mod_rewrite.c>\n"
                f"  RewriteEngine On\n"
                f"  RewriteCond %{{HTTP_ACCEPT}} image/avif\n"
                f"  RewriteCond %{{DOCUMENT_ROOT}}/{prefix.strip('/')}/$1.avif -f\n"
                f"  RewriteRule ^{prefix.strip('/')}/(.*)\\.(jpe?g|png)$ {prefix.strip('/')}/$1.avif [T=image/avif,E=accept:1,L]\n\n"
                f"  RewriteCond %{{HTTP_ACCEPT}} image/webp\n"
                f"  RewriteCond %{{DOCUMENT_ROOT}}/{prefix.strip('/')}/$1.webp -f\n"
                f"  RewriteRule ^{prefix.strip('/')}/(.*)\\.(jpe?g|png)$ {prefix.strip('/')}/$1.webp [T=image/webp,E=accept:1,L]\n"
                f"</IfModule>\n"
                f"<IfModule mod_headers.c>\n"
                f"  Header append Vary Accept env=REDIRECT_accept\n"
                f"</IfModule>\n"
            )
            doc = "Place in document root .htaccess file. Rewrites JPEG/PNG requests to .avif or .webp if client accepts and file exists."
        elif server == "cloudflare":
            config = (
                f"// Cloudflare Worker Content Negotiation\n"
                f"export default {{\n"
                f"  async fetch(request, env) {{\n"
                f"    const url = new URL(request.url);\n"
                f'    if (!url.pathname.startsWith("{prefix}")) {{\n'
                f"      return fetch(request);\n"
                f"    }}\n\n"
                f'    const accept = request.headers.get("Accept") || "";\n'
                f'    let format = "origin";\n'
                f'    if (accept.includes("image/avif")) {{\n'
                f'      format = "avif";\n'
                f'    }} else if (accept.includes("image/webp")) {{\n'
                f'      format = "webp";\n'
                f"    }}\n\n"
                f"    return fetch(request, {{\n"
                f"      cf: {{\n"
                f"        image: {{\n"
                f"          format: format === 'origin' ? undefined : format,\n"
                f"          quality: 85,\n"
                f"          fit: 'scale-down'\n"
                f"        }}\n"
                f"      }}\n"
                f"    }});\n"
                f"  }}\n"
                f"}};\n"
            )
            doc = "Deploy as Cloudflare Worker with Cloudflare Images or Image Resizing enabled."
        else:
            config = f"# Unsupported server type: {request.server_type}. Supported: nginx, apache, cloudflare."
            doc = "Specify one of 'nginx', 'apache', or 'cloudflare'."

        return ImageServerRulesResponse(
            server_type=request.server_type,
            config_content=config,
            documentation=doc,
        )

    def get_standards(self) -> ImageStandardsResponse:
        """Return authoritative standards, Core Web Vitals thresholds, and image format benchmarks."""
        benchmarks = {
            "formats": {
                "AVIF": {
                    "mime_type": "image/avif",
                    "typical_savings_vs_jpeg": "50%",
                    "transparency": True,
                    "animation": True,
                    "browser_support": "Chrome 85+, Firefox 93+, Safari 16.4+, Edge 121+",
                    "recommendation": "Preferred primary format for photographic and rich visual content.",
                },
                "WebP": {
                    "mime_type": "image/webp",
                    "typical_savings_vs_jpeg": "30%",
                    "transparency": True,
                    "animation": True,
                    "browser_support": "Universal (>96% global support)",
                    "recommendation": "Standard universal fallback modern format.",
                },
                "SVG": {
                    "mime_type": "image/svg+xml",
                    "use_case": "Logos, iconography, geometric graphics",
                    "recommendation": "Infinite resolution independence and minimal payload.",
                },
                "JPEG": {
                    "mime_type": "image/jpeg",
                    "status": "Legacy fallback only",
                },
                "PNG": {
                    "mime_type": "image/png",
                    "status": "Legacy fallback; convert to WebP/AVIF lossless.",
                },
                "GIF": {
                    "mime_type": "image/gif",
                    "status": "Deprecated for animations; replace with HTML5 <video> (MP4/WebM).",
                },
            },
            "compression_guidelines": {
                "quality_targets": "AVIF 65-75%, WebP 75-85%, JPEG 80-85%",
                "max_recommended_kb": {
                    "hero_lcp": "150 KB",
                    "thumbnail": "25 KB",
                    "content_body": "75 KB",
                },
            },
        }

        lcp_rules = [
            "Never declare loading='lazy' on hero or likely LCP image assets (causes 200-800ms render delay).",
            "Add fetchpriority='high' to the primary hero image element.",
            "Use <link rel='preload' as='image' ...> in the <head> for hero images discovered late or via CSS background-image.",
            "Pre-connect to third-party image CDNs (<link rel='preconnect' href='https://images.example.com'>).",
            "Ensure image decoding attribute is set to 'async' on non-critical images.",
        ]

        cls_rules = [
            "Always specify explicit HTML width and height attributes on <img> and <video> elements.",
            "Use CSS aspect-ratio (e.g. aspect-ratio: 16 / 9) to reserve layout space in modern fluid grid designs.",
            "Never inject dynamic banner images without pre-allocated container dimensions.",
            "Ensure fallback font or skeleton placeholder matches final image bounding box.",
        ]

        image_seo_guidelines = [
            "Provide descriptive, keyword-aligned alt text for all informational images.",
            "Use alt='' (empty string) or aria-hidden='true' for purely decorative styling elements.",
            "Include high-resolution imagery in XML Image Sitemaps (<image:image> extensions).",
            "Follow Open Graph / Twitter Card dimension specifications (minimum 1200x630px, 1.91:1 aspect ratio).",
            "Use clean, descriptive file names with hyphens rather than generic camera names (e.g. enterprise-seo-audit-dashboard.webp vs IMG_0921.jpg).",
        ]

        return ImageStandardsResponse(
            format_benchmarks=benchmarks,
            lcp_optimization_rules=lcp_rules,
            cls_prevention_rules=cls_rules,
            image_seo_guidelines=image_seo_guidelines,
        )
