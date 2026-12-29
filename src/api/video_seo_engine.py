"""Video SEO, VideoObject Schema, Key Moments & Video Rich Result Engine.

Implements Google Video Page Indexing compliance, Schema.org VideoObject JSON-LD
synthesis (with Clip and SeekToAction Key Moments), on-page video indexing diagnostics,
and authoritative video SEO guidelines.
"""

from __future__ import annotations

import json
import re
from typing import Any, Dict, List, Optional, Tuple

from src.api.schemas import (
    VideoAuditRequest,
    VideoAuditResponse,
    VideoClipItem,
    VideoDurationParseRequest,
    VideoDurationParseResponse,
    VideoPlatform,
    VideoSchemaRequest,
    VideoSchemaResponse,
    VideoSeekToAction,
    VideoStandardsResponse,
)


class VideoSeoEngine:
    """Core engine for Video SEO auditing, Schema.org VideoObject generation, and standards."""

    # Supported video platforms and URL signatures
    PLATFORM_PATTERNS = {
        VideoPlatform.YOUTUBE: [r"youtube\.com", r"youtu\.be"],
        VideoPlatform.VIMEO: [r"vimeo\.com", r"player\.vimeo\.com"],
        VideoPlatform.WISTIA: [r"wistia\.com", r"wistia\.net", r"fast\.wistia\.net"],
        VideoPlatform.TIKTOK: [r"tiktok\.com"],
    }

    SELF_HOSTED_EXTENSIONS = (
        ".mp4",
        ".webm",
        ".ogv",
        ".m3u8",
        ".mpd",
        ".mov",
        ".avi",
        ".flv",
    )

    # Regex patterns for duration parsing
    ISO_DURATION_REGEX = re.compile(
        r"^PT(?:(?P<hours>\d+)H)?(?:(?P<minutes>\d+)M)?(?:(?P<seconds>\d+(?:\.\d+)?)S)?$",
        re.IGNORECASE,
    )
    TIMESTAMP_REGEX = re.compile(
        r"^(?:(?:(?P<hours>\d{1,2}):)?(?P<minutes>\d{1,2}):)?(?P<seconds>\d{1,2})$"
    )
    SECONDS_REGEX = re.compile(r"^(?P<seconds>\d+)(?:\s*(?:s|sec|seconds))?$", re.IGNORECASE)

    # Minimum Google player display dimensions (CSS pixels)
    MIN_PLAYER_WIDTH = 256
    MIN_PLAYER_HEIGHT = 144

    def parse_duration(self, raw_input: str) -> Tuple[int, str, str, bool]:
        """Parse raw duration string into (seconds, iso_8601, formatted_display, is_valid)."""
        clean = raw_input.strip()
        if not clean:
            return 0, "PT0S", "0s", False

        # 1. Try ISO 8601 duration: e.g. PT1H23M45S, PT15M, PT45S
        iso_match = self.ISO_DURATION_REGEX.match(clean)
        if iso_match:
            h = int(iso_match.group("hours") or 0)
            m = int(iso_match.group("minutes") or 0)
            s = int(float(iso_match.group("seconds") or 0))
            total_seconds = h * 3600 + m * 60 + s
            iso_str = self.format_iso_duration(total_seconds)
            display = self.format_human_duration(total_seconds)
            return total_seconds, iso_str, display, True

        # 2. Try timestamp: HH:MM:SS or MM:SS
        ts_match = self.TIMESTAMP_REGEX.match(clean)
        if ts_match:
            h = int(ts_match.group("hours") or 0) if ts_match.group("hours") else 0
            m = int(ts_match.group("minutes") or 0)
            s = int(ts_match.group("seconds") or 0)
            total_seconds = h * 3600 + m * 60 + s
            iso_str = self.format_iso_duration(total_seconds)
            display = self.format_human_duration(total_seconds)
            return total_seconds, iso_str, display, True

        # 3. Try integer seconds with optional suffix: "93", "93s", "93 seconds"
        sec_match = self.SECONDS_REGEX.match(clean)
        if sec_match:
            total_seconds = int(sec_match.group("seconds"))
            iso_str = self.format_iso_duration(total_seconds)
            display = self.format_human_duration(total_seconds)
            return total_seconds, iso_str, display, True

        return 0, "PT0S", "0s", False

    def format_iso_duration(self, total_seconds: int) -> str:
        """Convert integer seconds into ISO 8601 duration string (PT#H#M#S)."""
        if total_seconds <= 0:
            return "PT0S"
        h = total_seconds // 3600
        remainder = total_seconds % 3600
        m = remainder // 60
        s = remainder % 60

        parts = ["PT"]
        if h > 0:
            parts.append(f"{h}H")
        if m > 0:
            parts.append(f"{m}M")
        if s > 0 or (h == 0 and m == 0):
            parts.append(f"{s}S")
        return "".join(parts)

    def format_human_duration(self, total_seconds: int) -> str:
        """Format seconds into concise readable string (e.g. '1h 23m 45s' or '1m 33s')."""
        if total_seconds <= 0:
            return "0s"
        h = total_seconds // 3600
        remainder = total_seconds % 3600
        m = remainder // 60
        s = remainder % 60

        parts = []
        if h > 0:
            parts.append(f"{h}h")
        if m > 0:
            parts.append(f"{m}m")
        if s > 0 or (h == 0 and m == 0):
            parts.append(f"{s}s")
        return " ".join(parts)

    def detect_platform(
        self, embed_url: Optional[str] = None, content_url: Optional[str] = None
    ) -> str:
        """Detect video hosting platform from embed or media URL."""
        urls = [u for u in [embed_url, content_url] if u]
        if not urls:
            return VideoPlatform.OTHER.value

        for url in urls:
            url_lower = url.lower()
            for platform, patterns in self.PLATFORM_PATTERNS.items():
                for pat in patterns:
                    if re.search(pat, url_lower):
                        return platform.value
            for ext in self.SELF_HOSTED_EXTENSIONS:
                if url_lower.split("?")[0].endswith(ext):
                    return VideoPlatform.SELF_HOSTED.value

        return VideoPlatform.OTHER.value

    def validate_thumbnail_url(self, url: Optional[str]) -> bool:
        """Verify thumbnail URL uses valid HTTP(S) protocol and common image format."""
        if not url:
            return False
        clean = url.strip().lower()
        if not (clean.startswith("http://") or clean.startswith("https://")):
            return False
        # Strip query parameters for extension check
        path = clean.split("?")[0]
        valid_extensions = (".jpg", ".jpeg", ".png", ".webp", ".gif", ".avif")
        return any(path.endswith(ext) for ext in valid_extensions) or "image" in clean

    def generate_schema(self, request: VideoSchemaRequest) -> VideoSchemaResponse:
        """Generate and validate Schema.org VideoObject JSON-LD markup."""
        validation_issues: List[str] = []
        recommendations: List[str] = []

        # 1. Validate mandatory fields per Google guidelines
        if not request.name.strip():
            validation_issues.append("Missing required 'name' (video title).")
        if not request.description.strip():
            validation_issues.append("Missing required 'description'.")
        if not request.thumbnail_url.strip():
            validation_issues.append("Missing required 'thumbnailUrl'.")
        elif not self.validate_thumbnail_url(request.thumbnail_url):
            validation_issues.append(
                f"Invalid 'thumbnailUrl' format ({request.thumbnail_url}). Must be HTTP(S) URL pointing to a valid image."
            )

        if not request.upload_date.strip():
            validation_issues.append("Missing required 'uploadDate'.")
        elif not re.match(r"^\d{4}-\d{2}-\d{2}", request.upload_date.strip()):
            validation_issues.append(
                f"Invalid 'uploadDate' ({request.upload_date}). Must be ISO 8601 format (YYYY-MM-DD or YYYY-MM-DDTHH:MM:SSZ)."
            )

        # Video media link requirement: at least one of contentUrl or embedUrl
        if not request.content_url and not request.embed_url:
            validation_issues.append(
                "Must provide at least one of 'contentUrl' (direct media file) or 'embedUrl' (player page/iframe)."
            )

        # 2. Parse duration
        formatted_duration: Optional[str] = None
        if request.duration:
            _, iso_dur, _, is_valid = self.parse_duration(request.duration)
            if is_valid:
                formatted_duration = iso_dur
            else:
                validation_issues.append(
                    f"Unable to parse duration string: '{request.duration}'. Use ISO 8601 (e.g. PT1M33S) or seconds."
                )
        else:
            recommendations.append(
                "Add 'duration' property in ISO 8601 format to enable video duration badges in Google Search snippets."
            )

        # 3. Assemble JSON-LD object
        json_ld: Dict[str, Any] = {
            "@context": "https://schema.org",
            "@type": "VideoObject",
            "name": request.name.strip(),
            "description": request.description.strip(),
            "thumbnailUrl": [request.thumbnail_url.strip()],
            "uploadDate": request.upload_date.strip(),
        }

        if formatted_duration:
            json_ld["duration"] = formatted_duration
        if request.content_url:
            json_ld["contentUrl"] = request.content_url.strip()
        if request.embed_url:
            json_ld["embedUrl"] = request.embed_url.strip()
        if request.transcript:
            json_ld["transcript"] = request.transcript.strip()
        else:
            recommendations.append(
                "Include 'transcript' text to allow Google to index spoken keywords and semantic concepts."
            )

        if request.expires:
            json_ld["expires"] = request.expires.strip()
        if not request.is_family_friendly:
            json_ld["isFamilyFriendly"] = False

        # Live broadcast
        if request.is_live_broadcast:
            json_ld["publication"] = {
                "@type": "BroadcastEvent",
                "isLiveBroadcast": True,
                "startDate": request.upload_date.strip(),
            }

        # Publisher / Author
        if request.publisher_name:
            publisher_obj: Dict[str, Any] = {
                "@type": "Organization",
                "name": request.publisher_name.strip(),
            }
            if request.publisher_logo:
                publisher_obj["logo"] = {
                    "@type": "ImageObject",
                    "url": request.publisher_logo.strip(),
                }
            json_ld["publisher"] = publisher_obj

        # 4. Handle Key Moments (Clip vs SeekToAction)
        key_moments_type = "None"
        if request.clips:
            key_moments_type = "Clip"
            clips_list: List[Dict[str, Any]] = []
            prev_end = -1
            for clip in request.clips:
                if clip.end_offset <= clip.start_offset:
                    validation_issues.append(
                        f"Clip '{clip.name}' has end_offset ({clip.end_offset}) <= start_offset ({clip.start_offset})."
                    )
                if clip.start_offset < prev_end:
                    recommendations.append(
                        f"Clip '{clip.name}' start_offset ({clip.start_offset}s) overlaps with previous clip end ({prev_end}s)."
                    )
                prev_end = clip.end_offset

                clip_url = clip.url
                if not clip_url:
                    base_url = request.embed_url or request.content_url or ""
                    clip_url = f"{base_url}#t={clip.start_offset}"

                clips_list.append(
                    {
                        "@type": "Clip",
                        "name": clip.name,
                        "startOffset": clip.start_offset,
                        "endOffset": clip.end_offset,
                        "url": clip_url,
                    }
                )
            json_ld["hasPart"] = clips_list
        elif request.seek_to_action:
            key_moments_type = "SeekToAction"
            target_tmpl = request.seek_to_action.target_url_template.strip()
            if "{seek_to_second_number}" not in target_tmpl:
                validation_issues.append(
                    "SeekToAction target_url_template must contain '{seek_to_second_number}' placeholder."
                )
            json_ld["potentialAction"] = {
                "@type": "SeekToAction",
                "target": target_tmpl,
                "startOffset-input": request.seek_to_action.start_offset_input.strip(),
            }
        else:
            recommendations.append(
                "Consider defining 'hasPart' (Clips) or 'potentialAction' (SeekToAction) to unlock Google Key Moments in SERPs."
            )

        rich_result_eligible = len(validation_issues) == 0

        # Build formatted HTML script tag
        script_tag = (
            f'<script type="application/ld+json">\n'
            f"{json.dumps(json_ld, indent=2, ensure_ascii=False)}\n"
            f"</script>"
        )

        return VideoSchemaResponse(
            json_ld=json_ld,
            script_tag=script_tag,
            rich_result_eligible=rich_result_eligible,
            key_moments_type=key_moments_type,
            validation_issues=validation_issues,
            recommendations=recommendations,
        )

    def audit_video(self, request: VideoAuditRequest) -> VideoAuditResponse:
        """Audit on-page video SEO signals and Google Video Page Indexing eligibility."""
        issues: List[str] = []
        recommendations: List[str] = []
        score = 100.0

        # 1. Platform detection
        platform = self.detect_platform(request.embed_url, request.content_url)

        # 2. Google Primary Content Requirement
        primary_eligible = request.is_primary_content
        if not request.is_primary_content:
            score -= 30.0
            issues.append(
                "Google Video Page Indexing requires the video to be the primary content of the page. Secondary/supplementary videos are ineligible for dedicated indexing."
            )
            recommendations.append(
                "Ensure the video is prominent above the fold and the page title/headings match the video topic."
            )

        # 3. Player Dimensions Verification (Min 256x144)
        dimensions_valid = True
        if request.player_width is not None and request.player_height is not None:
            if request.player_width < self.MIN_PLAYER_WIDTH or request.player_height < self.MIN_PLAYER_HEIGHT:
                dimensions_valid = False
                score -= 20.0
                issues.append(
                    f"Video player dimensions ({request.player_width}x{request.player_height}px) fail Google minimum requirement of {self.MIN_PLAYER_WIDTH}x{self.MIN_PLAYER_HEIGHT}px."
                )
                recommendations.append(
                    f"Resize video player container to at least {self.MIN_PLAYER_WIDTH}x{self.MIN_PLAYER_HEIGHT}px (16:9 standard: 640x360 or 1280x720)."
                )
        else:
            score -= 5.0
            recommendations.append(
                "Explicitly declare player width and height to ensure responsive display and prevent layout shifting (CLS)."
            )

        # 4. Thumbnail Validation
        thumbnail_valid = self.validate_thumbnail_url(request.thumbnail_url)
        if not thumbnail_valid:
            score -= 25.0
            issues.append(
                "Missing or invalid thumbnail URL. Google requires a publicly accessible HTTP(S) image in JPG, PNG, WebP, or GIF."
            )
            recommendations.append(
                "Provide a high-resolution 16:9 thumbnail (minimum 60x30px, ideally 1280x720px) without robots.txt disallow rules."
            )

        # 5. Schema Markup Check
        if not request.has_schema:
            score -= 15.0
            issues.append(
                "Missing Schema.org VideoObject structured data. Rich snippets, Key Moments, and Video carousels require JSON-LD markup."
            )
            recommendations.append(
                "Implement VideoObject JSON-LD with title, description, thumbnailUrl, uploadDate, and contentUrl/embedUrl."
            )

        # 6. Transcript & Closed Captions
        if not request.has_transcript and not request.has_captions:
            score -= 10.0
            recommendations.append(
                "Add WebVTT captions or an HTML transcript to facilitate deep semantic indexing of spoken dialogue."
            )

        # 7. Duration check
        if request.duration_seconds is None or request.duration_seconds <= 0:
            score -= 5.0
            recommendations.append(
                "Declare exact duration in seconds and ISO 8601 format to enable duration badges on SERP cards."
            )

        # 8. Key Moments Check
        key_moments_count = len(request.clips)
        if request.duration_seconds and request.duration_seconds > 300 and key_moments_count == 0:
            recommendations.append(
                f"Video is {request.duration_seconds // 60} minutes long. Add Clip segments or SeekToAction to qualify for Google Key Moments."
            )

        # 9. Rich Result Eligibility
        rich_result_eligible = (
            primary_eligible
            and dimensions_valid
            and thumbnail_valid
            and request.has_schema
            and bool(request.video_title.strip())
            and bool(request.embed_url or request.content_url)
        )

        final_score = round(max(0.0, min(100.0, score)), 1)

        # Determine risk band
        if final_score >= 85.0:
            risk_band = "OPTIMAL"
        elif final_score >= 70.0:
            risk_band = "ACCEPTABLE"
        elif final_score >= 50.0:
            risk_band = "DEGRADED"
        else:
            risk_band = "CRITICAL"

        return VideoAuditResponse(
            page_url=request.page_url,
            platform=platform,
            primary_content_eligible=primary_eligible,
            player_dimensions_valid=dimensions_valid,
            thumbnail_valid=thumbnail_valid,
            rich_result_eligible=rich_result_eligible,
            key_moments_count=key_moments_count,
            video_seo_score=final_score,
            risk_band=risk_band,
            issues=issues,
            recommendations=recommendations,
        )

    def parse_duration_request(
        self, request: VideoDurationParseRequest
    ) -> VideoDurationParseResponse:
        """Handle duration parse requests."""
        seconds, iso_dur, display, is_valid = self.parse_duration(request.input_duration)
        return VideoDurationParseResponse(
            input_duration=request.input_duration,
            seconds=seconds,
            iso_8601=iso_dur,
            formatted=display,
            is_valid=is_valid,
        )

    def get_standards(self) -> VideoStandardsResponse:
        """Return authoritative Google Video SEO, Rich Results, and Key Moments standards."""
        return VideoStandardsResponse(
            google_requirements={
                "video_page_indexing": {
                    "rule": "Primary Content Requirement",
                    "description": "Google only indexes videos when they are the primary content on the watch page. Supplementary or background videos are not indexed as dedicated video results.",
                    "player_size_minimum": "256x144 CSS pixels",
                    "position": "Must be prominently displayed above the fold",
                },
                "thumbnail_specifications": {
                    "minimum_resolution": "60x30 pixels",
                    "recommended_resolution": "1280x720 pixels (16:9)",
                    "supported_formats": ["JPEG", "PNG", "WebP", "GIF"],
                    "access": "Must be publicly accessible without authentication or paywalls, and not blocked by robots.txt",
                },
                "mandatory_videoobject_properties": [
                    "name",
                    "description",
                    "thumbnailUrl",
                    "uploadDate",
                    "contentUrl or embedUrl",
                ],
            },
            key_moments_guidelines={
                "strategies": {
                    "Clip": "Use 'hasPart' with Clip objects when you have fixed timestamps for distinct topics or scenes.",
                    "SeekToAction": "Use 'potentialAction' with SeekToAction when your video platform dynamically supports deep linking via URL parameters (e.g. ?t={seek_to_second_number}).",
                },
                "minimum_clips": 3,
                "clip_length_range": "Each clip must be between 3 seconds and duration of video",
                "non_overlapping": "Clips should not overlap and should appear in chronological sequence",
            },
            video_sitemap_rules=[
                "Video sitemaps must use the xmlns:video='http://www.google.com/schemas/sitemap-video/1.1' namespace.",
                "Mandatory elements: <video:thumbnail_loc>, <video:title>, <video:description>, and (<video:content_loc> or <video:player_loc>).",
                "Optional high-value elements: <video:duration>, <video:publication_date>, <video:family_friendly>, <video:tag>.",
                "Ensure <video:thumbnail_loc> matches the thumbnailUrl in Schema.org JSON-LD.",
            ],
            best_practices=[
                "Ensure video content is rendered in raw HTML (not deferred via client-side JavaScript) to guarantee Googlebot visibility.",
                "Host transcripts directly in the DOM or via closed caption WebVTT tracks to maximize entity and NLP keyword indexing.",
                "Avoid autoplay with sound enabled as it harms user experience and Core Web Vitals.",
                "Use responsive HTML5 video containers or CSS aspect-ratio: 16/9 to avoid Cumulative Layout Shift (CLS).",
            ],
        )
