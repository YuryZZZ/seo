"""Enterprise Podcast & Audio SEO, PodcastSeries Schema & Transcript Engine.

Provides deep technical validation and optimization for podcasts and digital audio:
- RSS 2.0 and iTunes namespace compliance auditing
- Cover artwork dimension, aspect ratio & sRGB validation
- Audio enclosure MIME type, HTTPS protocol & bitrate integrity
- Spoken transcript depth, speaker attribution & timestamp cue analysis
- W3C WebVTT transcript file synthesis
- Schema.org PodcastEpisode, PodcastSeries & AudioObject JSON-LD generation
- Platform distribution eligibility checking for Apple Podcasts, Spotify & Google
- Composite 0-100 audio SEO health scoring and prioritized remediation
"""

import json
import re
from typing import Any, Dict, List, Optional, Tuple
import xml.etree.ElementTree as ET

from src.api.schemas import (
    PodcastArtworkAuditResult,
    PodcastAudioReadinessTier,
    PodcastAudioSEOAuditResponse,
    PodcastChapterInput,
    PodcastClipInput,
    PodcastEnclosureAuditResult,
    PodcastEnclosureInput,
    PodcastEpisodeAuditRequest,
    PodcastHostInput,
    PodcastMetadataAuditResult,
    PodcastRSSCheckRequest,
    PodcastRSSCheckResponse,
    PodcastRSSEpisodeSummary,
    PodcastSchemaGenerateRequest,
    PodcastSchemaGenerateResponse,
    PodcastSeriesInput,
    PodcastStandardsResponse,
    PodcastTranscriptAuditResult,
    PodcastTranscriptFormat,
    PodcastTranscriptSegmentInput,
    PodcastWebVTTGenerateRequest,
    PodcastWebVTTGenerateResponse,
)


class EnterprisePodcastAudioSEOEngine:
    """Enterprise-grade Podcast & Audio SEO Engine for discoverability across search engines & directories."""

    VALID_AUDIO_MIMES = {
        "audio/mpeg",
        "audio/mp4",
        "audio/aac",
        "audio/ogg",
        "audio/x-m4a",
        "audio/wav",
    }

    RECOMMENDED_AUDIO_MIMES = {
        "audio/mpeg",
        "audio/x-m4a",
        "audio/mp4",
    }

    VALID_COLOR_SPACES = {"rgb", "srgb"}

    VALID_EXPLICIT_VALUES = {"true", "false", "yes", "no", "clean"}

    ITUNES_NS = "http://www.itunes.com/dtds/podcast-1.0.dtd"
    PODCAST_INDEX_NS = "https://podcastindex.org/namespace/1.0"

    PODCAST_INDEX_KNOWN_TAGS = (
        "locked",
        "guid",
        "transcript",
        "chapters",
        "person",
        "funding",
        "soundbite",
        "value",
    )

    FILLER_WORDS = {
        "um",
        "uh",
        "like",
        "you know",
        "sort of",
        "kind of",
        "basically",
        "literally",
        "actually",
        "right",
    }

    EPISODE_NUMBER_TITLE_PATTERN = re.compile(
        r"^(?:(?:Ep|Episode|#)\s*\d+[\s:.\-—|]+|[0-9]+\s*[-:—|]\s*)",
        re.IGNORECASE,
    )

    URL_PATTERN = re.compile(r"https?://[^\s]+", re.IGNORECASE)
    EMAIL_PATTERN = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
    CHAPTER_TIMESTAMP_PATTERN = re.compile(
        r"(?:^|\n)\s*(?:\[)?(?:\d{1,2}:)?\d{1,2}:\d{2}(?:\])?\s+[-—–]?\s*[A-Za-z0-9]",
        re.MULTILINE,
    )
    RSS_LINK_TAG_PATTERN = re.compile(r"<link\b[^>]*>", re.IGNORECASE)

    @staticmethod
    def parse_duration_str(duration_raw: Optional[str]) -> Optional[int]:
        """Parse iTunes duration values ('HH:MM:SS', 'MM:SS', or integer seconds) into total seconds."""
        if not duration_raw or not duration_raw.strip():
            return None
        cleaned = duration_raw.strip()
        if cleaned.isdigit():
            val = int(cleaned)
            return val if val >= 0 else None
        parts = cleaned.split(":")
        if len(parts) not in (2, 3) or not all(p.isdigit() for p in parts):
            return None
        nums = [int(p) for p in parts]
        if len(nums) == 2:
            minutes, seconds = nums
            if seconds >= 60:
                return None
            return minutes * 60 + seconds
        hours, minutes, seconds = nums
        if minutes >= 60 or seconds >= 60:
            return None
        return hours * 3600 + minutes * 60 + seconds

    @classmethod
    def check_rss_autodiscovery(cls, page_html: Optional[str]) -> Optional[bool]:
        """Check webpage HTML for <link rel='alternate' type='application/rss+xml'>."""
        if page_html is None:
            return None
        for tag in cls.RSS_LINK_TAG_PATTERN.findall(page_html):
            lower_tag = tag.lower()
            has_alternate = 'rel="alternate"' in lower_tag or "rel='alternate'" in lower_tag
            has_rss_type = 'type="application/rss+xml"' in lower_tag or "type='application/rss+xml'" in lower_tag
            has_href = "href=" in lower_tag
            if has_alternate and has_rss_type and has_href:
                return True
        return False

    @staticmethod
    def _classify_tier(score: float) -> PodcastAudioReadinessTier:
        if score >= 85.0:
            return PodcastAudioReadinessTier.OPTIMAL
        if score >= 70.0:
            return PodcastAudioReadinessTier.ACCEPTABLE
        if score >= 50.0:
            return PodcastAudioReadinessTier.DEGRADED
        return PodcastAudioReadinessTier.CRITICAL

    @staticmethod
    def format_duration_seconds(seconds: int) -> str:
        """Format duration in seconds to standard HH:MM:SS or MM:SS."""
        if seconds < 0:
            seconds = 0
        h = seconds // 3600
        m = (seconds % 3600) // 60
        s = seconds % 60
        if h > 0:
            return f"{h:02d}:{m:02d}:{s:02d}"
        return f"{m:02d}:{s:02d}"

    @staticmethod
    def format_iso8601_duration(seconds: int) -> str:
        """Format duration in seconds to ISO 8601 duration string (e.g., PT1H23M45S)."""
        if seconds <= 0:
            return "PT0S"
        h = seconds // 3600
        m = (seconds % 3600) // 60
        s = seconds % 60
        parts = ["PT"]
        if h > 0:
            parts.append(f"{h}H")
        if m > 0:
            parts.append(f"{m}M")
        if s > 0 or (h == 0 and m == 0):
            parts.append(f"{s}S")
        return "".join(parts)

    @staticmethod
    def format_vtt_timestamp(seconds: float) -> str:
        """Format floating seconds into WebVTT timestamp (HH:MM:SS.mmm)."""
        if seconds < 0.0:
            seconds = 0.0
        total_ms = int(round(seconds * 1000))
        h = total_ms // 3600000
        m = (total_ms % 3600000) // 60000
        s = (total_ms % 60000) // 1000
        ms = total_ms % 1000
        return f"{h:02d}:{m:02d}:{s:02d}.{ms:03d}"

    def audit_enclosure(self, enclosure: Optional[PodcastEnclosureInput]) -> PodcastEnclosureAuditResult:
        """Audit the audio enclosure file against distribution standards."""
        if not enclosure:
            return PodcastEnclosureAuditResult(
                score=0.0,
                is_https=False,
                valid_mime=False,
                estimated_bitrate_kbps=None,
                duration_formatted=None,
                warnings=[],
                issues=[
                    "No audio enclosure provided. Episodes without audio enclosures cannot be indexed or played in podcast clients."
                ],
            )

        score = 100.0
        warnings: List[str] = []
        issues: List[str] = []

        # Protocol check
        is_https = enclosure.url.strip().lower().startswith("https://")
        if not is_https:
            score -= 35.0
            issues.append("Audio enclosure URL is insecure (HTTP). Apple Podcasts and Google require HTTPS audio streams.")

        # MIME type check
        mime = enclosure.mime_type.strip().lower()
        valid_mime = mime in self.VALID_AUDIO_MIMES
        if not valid_mime:
            score -= 40.0
            issues.append(f"Invalid audio MIME type '{enclosure.mime_type}'. Supported formats: audio/mpeg, audio/mp4, audio/aac.")
        elif mime not in self.RECOMMENDED_AUDIO_MIMES:
            score -= 10.0
            warnings.append(
                f"Audio MIME type '{enclosure.mime_type}' has limited client compatibility. Recommended: audio/mpeg (MP3) or audio/x-m4a (AAC)."
            )

        # Bitrate check
        estimated_bitrate_kbps: Optional[float] = None
        if enclosure.length_bytes and enclosure.duration_seconds and enclosure.duration_seconds > 0:
            # (bytes * 8) / (seconds * 1000) = kbps
            estimated_bitrate_kbps = round((enclosure.length_bytes * 8) / (enclosure.duration_seconds * 1000), 1)
            if estimated_bitrate_kbps < 64.0:
                score -= 15.0
                warnings.append(
                    f"Low audio bitrate ({estimated_bitrate_kbps} kbps). Spoken word content is recommended at 96-128 kbps."
                )
            elif estimated_bitrate_kbps > 320.0:
                score -= 10.0
                warnings.append(
                    f"Excessive audio bitrate ({estimated_bitrate_kbps} kbps). High file sizes burden mobile data and slow down indexing."
                )

        # Duration check
        duration_formatted: Optional[str] = None
        if enclosure.duration_seconds is not None:
            if enclosure.duration_seconds <= 0:
                score -= 15.0
                issues.append("Audio duration is zero or negative. Valid episode duration is required.")
            else:
                duration_formatted = self.format_duration_seconds(enclosure.duration_seconds)
        else:
            score -= 10.0
            warnings.append("Episode duration was not provided in enclosure metadata.")

        return PodcastEnclosureAuditResult(
            score=max(0.0, min(100.0, round(score, 1))),
            is_https=is_https,
            valid_mime=valid_mime,
            estimated_bitrate_kbps=estimated_bitrate_kbps,
            duration_formatted=duration_formatted,
            warnings=warnings,
            issues=issues,
        )

    def audit_artwork(
        self,
        width: Optional[int],
        height: Optional[int],
        artwork_url: Optional[str],
        color_space: Optional[str] = None,
    ) -> PodcastArtworkAuditResult:
        """Audit podcast cover art against Apple, Spotify & Google directory criteria."""
        if not artwork_url or not artwork_url.strip():
            return PodcastArtworkAuditResult(
                score=0.0,
                width=None,
                height=None,
                is_square=False,
                meets_minimum_resolution=False,
                meets_maximum_resolution=False,
                color_space_compliant=None,
                warnings=[],
                issues=["Cover artwork is missing. Apple Podcasts, Spotify, and Google require artwork for directory indexing."],
            )

        score = 100.0
        warnings: List[str] = []
        issues: List[str] = []

        if not artwork_url.strip().lower().startswith("https://"):
            score -= 20.0
            warnings.append("Artwork URL does not use HTTPS. Secure image delivery is recommended.")

        color_space_compliant: Optional[bool] = None
        if color_space and color_space.strip():
            cs = color_space.strip().lower()
            color_space_compliant = cs in self.VALID_COLOR_SPACES
            if not color_space_compliant:
                score -= 25.0
                issues.append(
                    f"Artwork color space '{color_space}' is unsupported; Apple Podcasts and Spotify require RGB or sRGB."
                )

        if width is None or height is None:
            score -= 40.0
            return PodcastArtworkAuditResult(
                score=max(0.0, min(100.0, round(score, 1))),
                width=None,
                height=None,
                is_square=False,
                meets_minimum_resolution=False,
                meets_maximum_resolution=False,
                color_space_compliant=color_space_compliant,
                warnings=warnings + ["Artwork pixel dimensions were not specified. Minimum 1400x1400px square artwork is required."],
                issues=issues,
            )

        # Square aspect ratio check
        is_square = abs(width - height) <= 2
        if not is_square:
            score -= 40.0
            issues.append(
                f"Artwork is not square ({width}x{height}px). Apple Podcasts and Spotify require strict 1:1 square artwork."
            )

        # Minimum resolution check (1400x1400)
        meets_minimum = width >= 1400 and height >= 1400
        if not meets_minimum:
            score -= 35.0
            issues.append(
                f"Artwork resolution ({width}x{height}px) is below the 1400x1400px minimum threshold for podcast directory acceptance."
            )

        # Maximum resolution check (3000x3000)
        meets_maximum = width <= 3000 and height <= 3000
        if not meets_maximum:
            score -= 15.0
            warnings.append(
                f"Artwork resolution ({width}x{height}px) exceeds the 3000x3000px maximum recommendation, which may cause display lag."
            )

        return PodcastArtworkAuditResult(
            score=max(0.0, min(100.0, round(score, 1))),
            width=width,
            height=height,
            is_square=is_square,
            meets_minimum_resolution=meets_minimum,
            meets_maximum_resolution=meets_maximum,
            color_space_compliant=color_space_compliant,
            warnings=warnings,
            issues=issues,
        )

    @staticmethod
    def detect_transcript_format(
        transcript_text: Optional[str],
        explicit_format: Optional[PodcastTranscriptFormat] = None,
    ) -> PodcastTranscriptFormat:
        """Detect transcript format (VTT, SRT, HTML, or plain text)."""
        if explicit_format is not None:
            return explicit_format
        if not transcript_text or not transcript_text.strip():
            return PodcastTranscriptFormat.UNKNOWN
        stripped = transcript_text.strip()
        if stripped.upper().startswith("WEBVTT"):
            return PodcastTranscriptFormat.VTT
        if re.search(r"\d{2}:\d{2}:\d{2},\d{3}\s*-->\s*\d{2}:\d{2}:\d{2},\d{3}", stripped):
            return PodcastTranscriptFormat.SRT
        if re.search(r"<(?:p|div|span|article|section|br)\b[^>]*>", stripped, re.IGNORECASE):
            return PodcastTranscriptFormat.HTML
        return PodcastTranscriptFormat.TEXT

    def audit_transcript(
        self,
        transcript_text: Optional[str],
        segments: List[PodcastTranscriptSegmentInput],
        target_keywords: List[str],
        transcript_format: Optional[PodcastTranscriptFormat] = None,
        chapters: Optional[List[PodcastChapterInput]] = None,
        description_text: Optional[str] = None,
    ) -> PodcastTranscriptAuditResult:
        """Audit spoken transcript completeness, format, timestamps, speaker turns, chapters and keyword density."""
        # Combine text
        combined_text_parts: List[str] = []
        if transcript_text and transcript_text.strip():
            combined_text_parts.append(transcript_text.strip())
        for seg in segments:
            if seg.text.strip():
                combined_text_parts.append(seg.text.strip())

        full_text = " ".join(combined_text_parts).strip()
        words = re.findall(r"\b\w+\b", full_text)
        word_count = len(words)

        detected_format = self.detect_transcript_format(transcript_text, transcript_format)
        if detected_format == PodcastTranscriptFormat.UNKNOWN and segments:
            detected_format = PodcastTranscriptFormat.VTT

        # Chapter navigation detection from explicit chapters or timestamp lines
        chapter_count = len(chapters) if chapters else 0
        if chapter_count == 0:
            raw_source = "\n".join(p for p in [transcript_text or "", description_text or ""] if p)
            chapter_source = re.sub(r"<[^>]+>", "\n", raw_source)
            chapter_count = len(self.CHAPTER_TIMESTAMP_PATTERN.findall(chapter_source))
        has_chapters = chapter_count > 0

        if word_count == 0:
            return PodcastTranscriptAuditResult(
                score=15.0,
                word_count=0,
                detected_format=detected_format,
                has_timestamps=False,
                has_speaker_labels=False,
                detected_speakers=[],
                keyword_mentions={k: 0 for k in target_keywords},
                keyword_density_pct=0.0,
                has_chapters=has_chapters,
                chapter_count=chapter_count,
                segment_count=0,
                filler_word_count=0,
                warnings=[
                    "No episode transcript provided. Search engines and AI voice assistants rely heavily on full transcripts for spoken keyword indexing."
                ],
            )

        score = 100.0
        warnings: List[str] = []

        # Length evaluation
        if word_count < 300:
            score -= 30.0
            warnings.append(f"Transcript is very short ({word_count} words). Comprehensive transcripts provide richer topical depth.")
        elif word_count < 1000:
            score -= 15.0
            warnings.append(f"Transcript contains {word_count} words. Target at least 1,500+ words for full episode coverage.")

        # Timestamp cue segments evaluation
        has_timestamps = len(segments) > 0 or detected_format in (PodcastTranscriptFormat.VTT, PodcastTranscriptFormat.SRT)
        if not has_timestamps:
            score -= 20.0
            warnings.append("Transcript lacks timestamped cue segments. Timestamps enable interactive audio player navigation.")

        # Speaker label detection ('Speaker:', '[Speaker]', '<v Speaker>')
        speakers_set = set()
        for seg in segments:
            if seg.speaker and seg.speaker.strip():
                speakers_set.add(seg.speaker.strip())

        for pattern in (
            r"^(?:[A-Z][a-zA-Z\s]{1,25}):",
            r"\[([A-Z][a-zA-Z\s]{1,25})\]",
            r"<v\s+([^>]+)>",
        ):
            for match in re.findall(pattern, full_text, re.MULTILINE):
                clean_speaker = match.rstrip(":").strip()
                if clean_speaker:
                    speakers_set.add(clean_speaker)

        detected_speakers = sorted(list(speakers_set))
        has_speaker_labels = len(detected_speakers) > 0
        if not has_speaker_labels:
            score -= 15.0
            warnings.append("No speaker labels identified in transcript. Attributing spoken dialogue enhances readability and E-E-A-T.")

        # Keyword mentions & density
        keyword_mentions: Dict[str, int] = {}
        total_kw_hits = 0
        for kw in target_keywords:
            pattern = re.compile(rf"\b{re.escape(kw.strip())}\b", re.IGNORECASE)
            hits = len(pattern.findall(full_text))
            keyword_mentions[kw] = hits
            total_kw_hits += hits

        keyword_density_pct = round((total_kw_hits / word_count) * 100.0, 2) if word_count > 0 else 0.0

        # Filler words count
        filler_count = 0
        lower_full_text = full_text.lower()
        for filler in self.FILLER_WORDS:
            filler_pattern = re.compile(rf"\b{re.escape(filler)}\b")
            filler_count += len(filler_pattern.findall(lower_full_text))

        filler_ratio = filler_count / word_count
        if filler_ratio > 0.05:
            score -= 10.0
            warnings.append(
                f"High conversational filler word density ({round(filler_ratio * 100, 1)}%). Editing out excessive filler words improves transcript readability."
            )

        return PodcastTranscriptAuditResult(
            score=max(0.0, min(100.0, round(score, 1))),
            word_count=word_count,
            detected_format=detected_format,
            has_timestamps=has_timestamps,
            has_speaker_labels=has_speaker_labels,
            detected_speakers=detected_speakers,
            keyword_mentions=keyword_mentions,
            keyword_density_pct=keyword_density_pct,
            has_chapters=has_chapters,
            chapter_count=chapter_count,
            segment_count=len(segments),
            filler_word_count=filler_count,
            warnings=warnings,
        )

    def audit_metadata(self, title: str, description: str) -> PodcastMetadataAuditResult:
        """Audit title, description, and show notes formatting against Apple and SEO guidelines."""
        score = 100.0
        warnings: List[str] = []

        title_char_count = len(title.strip())
        desc_char_count = len(description.strip())

        # Apple anti-pattern: Episode number in title
        has_ep_num = bool(self.EPISODE_NUMBER_TITLE_PATTERN.search(title.strip()))
        optimized_title: Optional[str] = None

        if has_ep_num:
            score -= 20.0
            optimized_title = self.EPISODE_NUMBER_TITLE_PATTERN.sub("", title.strip()).strip()
            warnings.append(
                "Title contains episode number prefix (e.g. 'Episode 10:'). Apple Podcasts explicitly recommends clean titles without episode number prefixes."
            )

        if title_char_count < 15:
            score -= 20.0
            warnings.append("Title is very brief (<15 characters). Include topic-defining keywords for search discovery.")
        elif title_char_count > 100:
            score -= 10.0
            warnings.append("Title is long (>100 characters) and may be truncated on mobile directory lock screens.")

        if desc_char_count < 80:
            score -= 25.0
            warnings.append("Episode description is under 80 characters. Detailed show notes significantly boost organic discovery.")

        has_links = bool(self.URL_PATTERN.search(description))
        if not has_links:
            score -= 10.0
            warnings.append("Show notes lack external resource links. Link to source materials, guest bios, and discussed URLs.")

        return PodcastMetadataAuditResult(
            score=max(0.0, min(100.0, round(score, 1))),
            title_char_count=title_char_count,
            has_episode_number_in_title=has_ep_num,
            description_char_count=desc_char_count,
            has_show_notes_links=has_links,
            optimized_title=optimized_title,
            warnings=warnings,
        )

    def audit_episode(self, request: PodcastEpisodeAuditRequest) -> PodcastAudioSEOAuditResponse:
        """Run complete multi-dimensional audit for a podcast episode and its audio discovery readiness."""
        # Enclosure audit
        enclosure_audit = self.audit_enclosure(request.enclosure)

        # Artwork audit (evaluate episode-level artwork if provided, fallback to series artwork)
        art_url = request.artwork_url or (request.series.artwork_url if request.series else None)
        art_w = request.artwork_width or (request.series.artwork_width if request.series else None)
        art_h = request.artwork_height or (request.series.artwork_height if request.series else None)
        artwork_audit = self.audit_artwork(art_w, art_h, art_url, color_space=request.artwork_color_space)

        # Transcript & chapters audit
        transcript_audit = self.audit_transcript(
            request.transcript_text,
            request.transcript_segments,
            request.target_keywords,
            transcript_format=request.transcript_format,
            chapters=request.chapters,
            description_text=request.description,
        )

        # Metadata audit
        metadata_audit = self.audit_metadata(request.title, request.description)

        # RSS autodiscovery link check (when page_html is supplied)
        rss_autodiscovery_valid = self.check_rss_autodiscovery(request.page_html)

        # Series & Distribution Completeness Factor (15%)
        series_score = 100.0
        if not request.series:
            series_score -= 50.0
        else:
            if not request.series.feed_url:
                series_score -= 20.0
            if not request.series.website_url:
                series_score -= 15.0
            if not request.series.author:
                series_score -= 10.0

        if not request.canonical_url:
            series_score -= 15.0

        if not request.hosts and not request.guests:
            series_score -= 15.0

        series_factor_score = max(0.0, min(100.0, series_score))

        # Weighted Composite Score:
        # Enclosure: 25%, Transcript: 25%, Metadata: 20%, Artwork: 15%, Series/Distribution: 15%
        composite = (
            (enclosure_audit.score * 0.25)
            + (transcript_audit.score * 0.25)
            + (metadata_audit.score * 0.20)
            + (artwork_audit.score * 0.15)
            + (series_factor_score * 0.15)
        )
        composite_score = round(max(0.0, min(100.0, composite)), 1)

        # Readiness Tier
        readiness_tier = self._classify_tier(composite_score)

        # Platform Distribution Eligibility Checks
        apple_podcasts_eligible = (
            enclosure_audit.is_https
            and enclosure_audit.valid_mime
            and len(enclosure_audit.issues) == 0
            and artwork_audit.is_square
            and artwork_audit.meets_minimum_resolution
            and len(artwork_audit.issues) == 0
        )

        duration_valid = (
            request.enclosure is not None
            and request.enclosure.duration_seconds is not None
            and request.enclosure.duration_seconds > 0
        )
        spotify_eligible = apple_podcasts_eligible and duration_valid

        google_podcasts_eligible = (
            composite_score >= 50.0
            and bool(request.canonical_url or (request.series and request.series.website_url))
        )

        has_feed = bool(request.series and request.series.feed_url)
        youtube_podcasts_eligible = apple_podcasts_eligible and has_feed
        pocket_casts_eligible = enclosure_audit.valid_mime and len(enclosure_audit.issues) == 0 and has_feed
        amazon_music_eligible = apple_podcasts_eligible and has_feed and bool(request.series and request.series.owner_email)

        distribution_checks = {
            "apple_podcasts": apple_podcasts_eligible,
            "spotify": spotify_eligible,
            "youtube_podcasts": youtube_podcasts_eligible,
            "pocket_casts": pocket_casts_eligible,
            "amazon_music": amazon_music_eligible,
        }

        # Prioritized recommendations
        prioritized_recommendations: List[str] = []
        # Issues first
        for issue in enclosure_audit.issues + artwork_audit.issues:
            prioritized_recommendations.append(f"[CRITICAL] {issue}")

        # High priority warnings
        for warning in (
            metadata_audit.warnings
            + enclosure_audit.warnings
            + artwork_audit.warnings
            + transcript_audit.warnings
        ):
            prioritized_recommendations.append(f"[RECOMMENDATION] {warning}")

        if not request.canonical_url:
            prioritized_recommendations.append(
                "[RECOMMENDATION] Specify a canonical webpage URL for this episode to enable Google Search audio snippet indexing."
            )

        if rss_autodiscovery_valid is False:
            prioritized_recommendations.append(
                "[RECOMMENDATION] Add <link rel=\"alternate\" type=\"application/rss+xml\" href=\"...\"> in the episode webpage <head> for RSS autodiscovery."
            )

        return PodcastAudioSEOAuditResponse(
            composite_score=composite_score,
            readiness_tier=readiness_tier,
            apple_podcasts_eligible=apple_podcasts_eligible,
            spotify_eligible=spotify_eligible,
            google_podcasts_eligible=google_podcasts_eligible,
            youtube_podcasts_eligible=youtube_podcasts_eligible,
            pocket_casts_eligible=pocket_casts_eligible,
            amazon_music_eligible=amazon_music_eligible,
            rss_autodiscovery_valid=rss_autodiscovery_valid,
            distribution_checks=distribution_checks,
            enclosure_audit=enclosure_audit,
            artwork_audit=artwork_audit,
            transcript_audit=transcript_audit,
            metadata_audit=metadata_audit,
            prioritized_recommendations=prioritized_recommendations,
        )

    def audit_rss_feed(self, request: PodcastRSSCheckRequest) -> PodcastRSSCheckResponse:
        """Audit a Podcast RSS 2.0 XML feed for Apple Podcasts (itunes:*) and Podcast Index (podcast:*) compliance."""
        raw_xml = request.rss_xml.strip()
        rss_autodiscovery = self.check_rss_autodiscovery(request.page_html)

        # Guard against DTD/XXE declarations in untrusted XML
        if re.search(r"<!(?:DOCTYPE|ENTITY)\b", raw_xml, re.IGNORECASE):
            return PodcastRSSCheckResponse(
                score=0.0,
                readiness_tier=PodcastAudioReadinessTier.CRITICAL,
                is_valid_xml=False,
                has_itunes_namespace=False,
                has_podcast_index_namespace=False,
                has_explicit_tag=False,
                explicit_valid=False,
                owner_email_valid=False,
                has_rss_autodiscovery_link=rss_autodiscovery,
                guid_all_unique=False,
                episode_count=0,
                issues=["XML contains forbidden DOCTYPE or ENTITY declaration."],
                recommendations=["Remove DTD/ENTITY declarations from RSS feed XML before submission."],
            )

        try:
            root = ET.fromstring(raw_xml)
        except ET.ParseError as exc:
            return PodcastRSSCheckResponse(
                score=0.0,
                readiness_tier=PodcastAudioReadinessTier.CRITICAL,
                is_valid_xml=False,
                has_itunes_namespace=False,
                has_podcast_index_namespace=False,
                has_explicit_tag=False,
                explicit_valid=False,
                owner_email_valid=False,
                has_rss_autodiscovery_link=rss_autodiscovery,
                guid_all_unique=False,
                episode_count=0,
                issues=[f"Invalid RSS XML syntax: {exc}"],
                recommendations=["Fix malformed XML syntax in RSS 2.0 feed."],
            )

        channel = root.find("channel")
        if channel is None:
            return PodcastRSSCheckResponse(
                score=10.0,
                readiness_tier=PodcastAudioReadinessTier.CRITICAL,
                is_valid_xml=True,
                has_itunes_namespace=False,
                has_podcast_index_namespace=False,
                has_explicit_tag=False,
                explicit_valid=False,
                owner_email_valid=False,
                has_rss_autodiscovery_link=rss_autodiscovery,
                guid_all_unique=False,
                episode_count=0,
                issues=["RSS feed is missing mandatory <channel> element."],
                recommendations=["Wrap feed metadata and items inside a valid <rss version='2.0'><channel> element."],
            )

        score = 100.0
        issues: List[str] = []
        warnings: List[str] = []

        if root.tag != "rss" or root.attrib.get("version") != "2.0":
            score -= 10.0
            warnings.append("Root element should be <rss version=\"2.0\">.")

        itunes_prefix = f"{{{self.ITUNES_NS}}}"
        podcast_prefix = f"{{{self.PODCAST_INDEX_NS}}}"
        all_tags = [elem.tag for elem in root.iter()]
        has_itunes_ns = (
            self.ITUNES_NS in raw_xml
            or any(t.startswith(itunes_prefix) for t in all_tags)
        )
        has_podcast_ns = (
            self.PODCAST_INDEX_NS in raw_xml
            or any(t.startswith(podcast_prefix) for t in all_tags)
        )
        if not has_itunes_ns:
            score -= 15.0
            issues.append("Missing Apple Podcasts namespace (xmlns:itunes=\"http://www.itunes.com/dtds/podcast-1.0.dtd\").")

        # Channel title & description
        title_el = channel.find("title")
        channel_title = title_el.text.strip() if title_el is not None and title_el.text else None
        if not channel_title:
            score -= 15.0
            issues.append("Channel is missing <title>.")

        # Explicit tag
        explicit_el = channel.find(f"{itunes_prefix}explicit")
        has_explicit = explicit_el is not None and bool(explicit_el.text and explicit_el.text.strip())
        explicit_valid = False
        if not has_explicit:
            score -= 10.0
            issues.append("Missing mandatory <itunes:explicit> tag in <channel>.")
        else:
            exp_val = explicit_el.text.strip().lower()
            explicit_valid = exp_val in self.VALID_EXPLICIT_VALUES
            if not explicit_valid:
                score -= 10.0
                issues.append(f"Invalid <itunes:explicit> value '{explicit_el.text.strip()}'. Expected true/false/yes/no/clean.")

        # Category tags
        categories: List[str] = []
        for cat_el in channel.findall(f"{itunes_prefix}category"):
            cat_text = cat_el.attrib.get("text", "").strip()
            if cat_text:
                categories.append(cat_text)
        if not categories:
            score -= 10.0
            issues.append("Missing <itunes:category> tag; Apple Podcasts requires at least one category.")

        # Owner email
        owner_el = channel.find(f"{itunes_prefix}owner")
        email_el = owner_el.find(f"{itunes_prefix}email") if owner_el is not None else None
        owner_email = email_el.text.strip() if email_el is not None and email_el.text else None
        owner_email_valid = bool(owner_email and self.EMAIL_PATTERN.match(owner_email))
        if not owner_email_valid:
            score -= 10.0
            warnings.append("Missing or invalid <itunes:owner><itunes:email> contact address.")

        # Channel artwork
        image_el = channel.find(f"{itunes_prefix}image")
        artwork_href = image_el.attrib.get("href", "").strip() if image_el is not None else None
        artwork_audit = self.audit_artwork(
            request.artwork_width,
            request.artwork_height,
            artwork_href,
            color_space=request.artwork_color_space,
        )
        if artwork_audit.issues:
            score -= 15.0
            issues.extend(artwork_audit.issues)
        elif artwork_audit.warnings:
            score -= 5.0
            warnings.extend(artwork_audit.warnings)

        # Podcast Index tags across channel & feed
        podcast_index_tags_detected: List[str] = []
        for tag_name in self.PODCAST_INDEX_KNOWN_TAGS:
            if any(t == f"{podcast_prefix}{tag_name}" for t in all_tags):
                podcast_index_tags_detected.append(f"podcast:{tag_name}")

        if not has_podcast_ns:
            warnings.append("Podcast Index namespace (podcast:*) not declared; add podcast:locked and podcast:guid for modern directory portability.")

        # Episodes / <item> inspection
        items = channel.findall("item")
        seen_guids: Dict[str, int] = {}
        raw_item_guids: List[Optional[str]] = []
        for item in items:
            guid_el = item.find("guid")
            g_val = guid_el.text.strip() if guid_el is not None and guid_el.text else None
            raw_item_guids.append(g_val)
            if g_val:
                seen_guids[g_val] = seen_guids.get(g_val, 0) + 1

        episodes: List[PodcastRSSEpisodeSummary] = []
        guid_all_unique = len(items) > 0
        if len(items) == 0:
            score -= 20.0
            issues.append("RSS feed contains 0 <item> episodes.")

        for idx, item in enumerate(items):
            ep_issues: List[str] = []
            ep_warnings: List[str] = []

            ep_title_el = item.find("title")
            ep_title = ep_title_el.text.strip() if ep_title_el is not None and ep_title_el.text else f"Episode #{idx + 1}"

            g_val = raw_item_guids[idx]
            is_unique = bool(g_val and seen_guids.get(g_val, 0) == 1)
            if not g_val:
                guid_all_unique = False
                ep_issues.append("Missing <guid> element.")
            elif seen_guids[g_val] > 1:
                guid_all_unique = False
                ep_issues.append(f"Duplicate <guid> '{g_val}' found across episodes.")

            enc_el = item.find("enclosure")
            enc_url = enc_el.attrib.get("url", "").strip() if enc_el is not None else None
            enc_type = enc_el.attrib.get("type", "").strip() if enc_el is not None else None
            enc_len_raw = enc_el.attrib.get("length", "").strip() if enc_el is not None else None
            enc_len = int(enc_len_raw) if enc_len_raw and enc_len_raw.isdigit() else None

            if enc_el is None or not enc_url:
                ep_issues.append("Missing <enclosure> audio URL.")
            else:
                if not enc_url.lower().startswith("https://"):
                    ep_issues.append("Enclosure URL is not HTTPS.")
                if not enc_type or enc_type.lower() not in self.VALID_AUDIO_MIMES:
                    ep_issues.append(f"Invalid or missing enclosure MIME type '{enc_type}'.")
                if enc_len is None or enc_len <= 0:
                    ep_warnings.append("Enclosure 'length' attribute missing or non-positive byte count.")

            dur_el = item.find(f"{itunes_prefix}duration")
            dur_raw = dur_el.text.strip() if dur_el is not None and dur_el.text else None
            dur_sec = self.parse_duration_str(dur_raw)
            if dur_raw and dur_sec is None:
                ep_warnings.append(f"Unparseable <itunes:duration> '{dur_raw}'.")
            elif not dur_raw:
                ep_warnings.append("Missing <itunes:duration> tag.")

            has_ep_transcript = item.find(f"{podcast_prefix}transcript") is not None
            has_ep_chapters = item.find(f"{podcast_prefix}chapters") is not None

            if ep_issues:
                score -= min(15.0, 5.0 * len(ep_issues))

            episodes.append(
                PodcastRSSEpisodeSummary(
                    title=ep_title,
                    guid=g_val,
                    guid_unique=is_unique,
                    enclosure_url=enc_url,
                    enclosure_type=enc_type,
                    enclosure_length_bytes=enc_len,
                    duration_raw=dur_raw,
                    duration_seconds=dur_sec,
                    has_podcast_transcript=has_ep_transcript,
                    has_podcast_chapters=has_ep_chapters,
                    issues=ep_issues,
                    warnings=ep_warnings,
                )
            )

        if rss_autodiscovery is False:
            score -= 5.0
            warnings.append("Webpage HTML is missing <link rel=\"alternate\" type=\"application/rss+xml\" href=\"...\"> autodiscovery tag.")

        final_score = max(0.0, min(100.0, round(score, 1)))
        readiness_tier = self._classify_tier(final_score)

        all_ep_enclosures_ok = len(episodes) > 0 and all(
            bool(ep.enclosure_url and ep.enclosure_url.lower().startswith("https://") and ep.enclosure_type and ep.enclosure_type.lower() in self.VALID_AUDIO_MIMES)
            for ep in episodes
        )
        artwork_ok = bool(artwork_href and len(artwork_audit.issues) == 0)
        apple_ok = has_itunes_ns and explicit_valid and bool(categories) and guid_all_unique and all_ep_enclosures_ok and artwork_ok
        spotify_ok = all_ep_enclosures_ok and guid_all_unique and artwork_ok and all(ep.duration_seconds and ep.duration_seconds > 0 for ep in episodes)
        youtube_ok = apple_ok and bool(channel_title)
        pocket_casts_ok = all_ep_enclosures_ok and guid_all_unique
        amazon_music_ok = apple_ok and owner_email_valid

        distribution_eligibility = {
            "apple_podcasts": apple_ok,
            "spotify": spotify_ok,
            "youtube_podcasts": youtube_ok,
            "pocket_casts": pocket_casts_ok,
            "amazon_music": amazon_music_ok,
        }

        recommendations: List[str] = [f"[CRITICAL] {i}" for i in issues]
        recommendations.extend(f"[RECOMMENDATION] {w}" for w in warnings)

        return PodcastRSSCheckResponse(
            score=final_score,
            readiness_tier=readiness_tier,
            is_valid_xml=True,
            has_itunes_namespace=has_itunes_ns,
            has_podcast_index_namespace=has_podcast_ns,
            channel_title=channel_title,
            has_explicit_tag=has_explicit,
            explicit_valid=explicit_valid,
            categories=categories,
            owner_email=owner_email,
            owner_email_valid=owner_email_valid,
            artwork_audit=artwork_audit,
            has_rss_autodiscovery_link=rss_autodiscovery,
            guid_all_unique=guid_all_unique,
            episode_count=len(episodes),
            episodes=episodes,
            podcast_index_tags_detected=podcast_index_tags_detected,
            distribution_eligibility=distribution_eligibility,
            issues=issues,
            warnings=warnings,
            recommendations=recommendations,
        )

    def _build_series_schema(self, request: PodcastSchemaGenerateRequest) -> Optional[Dict[str, Any]]:
        """Build standalone Schema.org PodcastSeries JSON-LD object when series metadata is supplied."""
        if not request.series_title:
            return None
        series_obj: Dict[str, Any] = {
            "@context": "https://schema.org",
            "@type": "PodcastSeries",
            "name": request.series_title.strip(),
        }
        if request.series_url:
            series_obj["url"] = request.series_url.strip()
        if request.series_description:
            series_obj["description"] = request.series_description.strip()
        if request.rss_feed_url:
            series_obj["webFeed"] = request.rss_feed_url.strip()
        if request.artwork_url:
            series_obj["image"] = request.artwork_url.strip()
        if request.hosts:
            series_obj["author"] = [
                {"@type": "Person", "name": h.strip()} for h in request.hosts if h.strip()
            ]
        return series_obj

    def generate_schema(self, request: PodcastSchemaGenerateRequest) -> PodcastSchemaGenerateResponse:
        """Generate Schema.org PodcastEpisode & PodcastSeries JSON-LD structured data."""
        validation_warnings: List[str] = []

        if not request.audio_url.strip().lower().startswith("https://"):
            validation_warnings.append("Audio URL should use secure HTTPS protocol.")

        series_schema = self._build_series_schema(request)

        if request.schema_type == "PodcastSeries":
            if series_schema is None:
                validation_warnings.append("Podcast series title not provided; falling back to episode title for PodcastSeries.")
                series_schema = {
                    "@context": "https://schema.org",
                    "@type": "PodcastSeries",
                    "name": request.episode_title.strip(),
                    "description": request.episode_description.strip(),
                    "url": request.canonical_url.strip(),
                }
            raw_json = json.dumps(series_schema, indent=2, ensure_ascii=False)
            formatted_snippet = (
                f'<script type="application/ld+json">\n{raw_json}\n</script>'
                if request.include_script_tag
                else raw_json
            )
            return PodcastSchemaGenerateResponse(
                schema_payload=series_schema,
                series_schema_payload=None,
                formatted_snippet=formatted_snippet,
                validation_warnings=validation_warnings,
            )

        schema_payload: Dict[str, Any] = {
            "@context": "https://schema.org",
            "@type": "PodcastEpisode",
            "name": request.episode_title.strip(),
            "description": request.episode_description.strip(),
            "datePublished": request.published_date.strip(),
            "url": request.canonical_url.strip(),
        }

        # Duration
        if request.duration_seconds and request.duration_seconds > 0:
            schema_payload["timeRequired"] = self.format_iso8601_duration(request.duration_seconds)
        else:
            validation_warnings.append("Duration in seconds was not specified. 'timeRequired' omitted.")

        # AudioObject enclosure
        audio_object: Dict[str, Any] = {
            "@type": "AudioObject",
            "contentUrl": request.audio_url.strip(),
            "encodingFormat": request.audio_mime_type.strip(),
        }
        if request.duration_seconds and request.duration_seconds > 0:
            audio_object["duration"] = self.format_iso8601_duration(request.duration_seconds)
        schema_payload["associatedMedia"] = audio_object

        # Series metadata
        if request.series_title:
            series_obj: Dict[str, Any] = {
                "@type": "PodcastSeries",
                "name": request.series_title.strip(),
            }
            if request.series_url:
                series_obj["url"] = request.series_url.strip()
            if request.series_description:
                series_obj["description"] = request.series_description.strip()
            if request.rss_feed_url:
                series_obj["webFeed"] = request.rss_feed_url.strip()
            schema_payload["partOfSeries"] = series_obj
        else:
            validation_warnings.append("Podcast series title not provided. 'partOfSeries' omitted.")

        # Episode & Season numbers
        if request.episode_number is not None:
            schema_payload["episodeNumber"] = request.episode_number
        if request.season_number is not None:
            schema_payload["partOfSeason"] = {
                "@type": "PodcastSeason",
                "seasonNumber": request.season_number,
            }

        # Artwork image
        if request.artwork_url:
            schema_payload["image"] = request.artwork_url.strip()

        # Transcript
        if request.transcript_url:
            schema_payload["transcript"] = request.transcript_url.strip()
        elif request.transcript_text:
            schema_payload["transcript"] = request.transcript_text.strip()

        # Hosts / Actors
        if request.hosts:
            schema_payload["actor"] = [
                {"@type": "Person", "name": h.strip()} for h in request.hosts if h.strip()
            ]

        # Chapters as Schema.org Clip items
        if request.chapters:
            schema_payload["hasPart"] = [
                {
                    "@type": "Clip",
                    "name": ch.title.strip(),
                    "startOffset": ch.start_seconds,
                    **({"url": ch.url.strip()} if ch.url else {}),
                }
                for ch in request.chapters
            ]

        raw_json = json.dumps(schema_payload, indent=2, ensure_ascii=False)
        if request.include_script_tag:
            formatted_snippet = f'<script type="application/ld+json">\n{raw_json}\n</script>'
        else:
            formatted_snippet = raw_json

        return PodcastSchemaGenerateResponse(
            schema_payload=schema_payload,
            series_schema_payload=series_schema,
            formatted_snippet=formatted_snippet,
            validation_warnings=validation_warnings,
        )

    def generate_webvtt(self, request: PodcastWebVTTGenerateRequest) -> PodcastWebVTTGenerateResponse:
        """Synthesize standard W3C WebVTT transcript file content."""
        lines = ["WEBVTT", f"NOTE Title: {request.title.strip()}", ""]

        max_timestamp = 0.0
        for idx, seg in enumerate(request.segments, 1):
            start_str = self.format_vtt_timestamp(seg.start_time)
            end_str = self.format_vtt_timestamp(seg.end_time)
            lines.append(str(idx))
            lines.append(f"{start_str} --> {end_str}")
            if seg.speaker and seg.speaker.strip():
                lines.append(f"<v {seg.speaker.strip()}>{seg.text.strip()}")
            else:
                lines.append(seg.text.strip())
            lines.append("")
            if seg.end_time > max_timestamp:
                max_timestamp = seg.end_time

        webvtt_content = "\n".join(lines).strip() + "\n"

        return PodcastWebVTTGenerateResponse(
            webvtt_content=webvtt_content,
            segment_count=len(request.segments),
            duration_seconds=round(max_timestamp, 3),
        )

    def get_standards(self) -> PodcastStandardsResponse:
        """Authoritative standards catalog for podcast delivery, RSS & search engine indexing."""
        return PodcastStandardsResponse(
            apple_podcasts_spec={
                "feed_format": "RSS 2.0 with iTunes podcast extension namespace",
                "enclosure_types": ["audio/mpeg", "audio/mp4", "audio/aac"],
                "artwork": {
                    "aspect_ratio": "1:1 square",
                    "minimum_dimensions": "1400x1400px",
                    "maximum_dimensions": "3000x3000px",
                    "color_space": "sRGB",
                    "formats": ["JPEG", "PNG"],
                },
                "title_guidelines": "Clean titles without episode number prefixes; use <itunes:episode> tag instead",
                "mandatory_tags": [
                    "<title>",
                    "<description>",
                    "<itunes:image>",
                    "<itunes:category>",
                    "<itunes:explicit>",
                    "<enclosure>",
                    "<guid>",
                ],
            },
            spotify_spec={
                "delivery_protocol": "HTTPS RSS feed or direct Spotify for Podcasters API",
                "audio_formats": ["MP3 (audio/mpeg) @ 96-320 kbps", "M4A (audio/mp4) with AAC-LC"],
                "file_size_limit": "200 MB maximum per audio enclosure episode file",
                "artwork_requirements": "1400x1400 to 3000x3000px square JPEG or PNG in RGB",
                "transcripts": "Support for WebVTT (.vtt) and SRT (.srt) closed-caption formats",
            },
            google_audio_spec={
                "indexability_guidelines": "Episodes must be exposed on an HTML webpage with link to audio enclosure",
                "structured_data": "Schema.org/PodcastEpisode with associatedMedia AudioObject",
                "canonicalization": "Webpage canonical URL must match episode landing page and reference RSS feed via <link rel='alternate'>",
                "transcript_benefits": "Enables audio search snippets, Google Assistant voice actions, and AI Overview citations",
            },
            schema_org_podcast_spec={
                "primary_types": ["PodcastSeries", "PodcastEpisode", "PodcastSeason", "AudioObject"],
                "key_properties": [
                    "associatedMedia (AudioObject)",
                    "partOfSeries (PodcastSeries)",
                    "timeRequired (ISO 8601 duration)",
                    "transcript (URL or text)",
                    "actor / creator (Person)",
                ],
            },
            podcast_index_spec={
                "namespace": self.PODCAST_INDEX_NS,
                "key_tags": [
                    "podcast:locked",
                    "podcast:guid",
                    "podcast:transcript",
                    "podcast:chapters",
                    "podcast:person",
                    "podcast:funding",
                    "podcast:soundbite",
                ],
            },
            distribution_platforms_spec={
                "youtube_podcasts": "Valid RSS 2.0 feed with HTTPS enclosures and 1400-3000px square artwork",
                "pocket_casts": "Valid RSS 2.0 feed with unique episode GUIDs and supported audio MIME enclosures",
                "amazon_music": "Valid Apple/iTunes RSS compliance plus verifiable <itunes:owner><itunes:email>",
                "html_autodiscovery": "<link rel='alternate' type='application/rss+xml' title='...' href='...'>",
            },
        )
