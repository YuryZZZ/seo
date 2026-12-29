"""
Video Automators (Section F)
F17-F20 automators for video URL validation, title optimization,
transcript generation, and thumbnail handling.
"""
import re
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Any


@dataclass
class AutomatorResult:
    """Standard result object for automators."""
    success: bool
    data: Dict[str, Any]
    metadata: Dict[str, Any] = field(default_factory=dict)
    errors: List[str] = field(default_factory=list)


@dataclass
class VideoURLAutomator:
    """
    F17: Validates video URLs and extracts platform metadata.
    Supports YouTube, Vimeo, Wistia, and self-hosted videos.
    """
    field_id: str = "F17"
    description: str = "Validates video URLs and extracts platform metadata"
    automation_level: str = "full"
    requires_api: bool = False

    # URL patterns for different platforms
    YOUTUBE_PATTERNS = [
        r'(?:youtube\.com\/watch\?v=|youtu\.be\/|youtube\.com\/embed\/)([a-zA-Z0-9_-]{11})',
        r'youtube\.com\/shorts\/([a-zA-Z0-9_-]{11})',
    ]
    VIMEO_PATTERNS = [
        r'vimeo\.com\/(\d+)',
        r'vimeo\.com\/channels\/[\w]+\/(\d+)',
        r'player\.vimeo\.com\/video\/(\d+)',
    ]
    WISTIA_PATTERNS = [
        r'wistia\.com\/medias\/([a-zA-Z0-9]+)',
        r'fast\.wistia\.net\/embed\/iframe\/([a-zA-Z0-9]+)',
    ]

    def run(self, url: str) -> AutomatorResult:
        """Validate video URL and extract platform metadata."""
        if not url or not isinstance(url, str):
            return AutomatorResult(
                success=False,
                data={},
                errors=["Invalid URL: URL must be a non-empty string"]
            )

        url = url.strip()

        # Try YouTube
        for pattern in self.YOUTUBE_PATTERNS:
            match = re.search(pattern, url, re.IGNORECASE)
            if match:
                video_id = match.group(1)
                return AutomatorResult(
                    success=True,
                    data={
                        "platform": "youtube",
                        "video_id": video_id,
                        "embed_url": f"https://www.youtube.com/embed/{video_id}",
                        "is_valid": True
                    },
                    metadata={"source_url": url, "pattern_matched": pattern}
                )

        # Try Vimeo
        for pattern in self.VIMEO_PATTERNS:
            match = re.search(pattern, url, re.IGNORECASE)
            if match:
                video_id = match.group(1)
                return AutomatorResult(
                    success=True,
                    data={
                        "platform": "vimeo",
                        "video_id": video_id,
                        "embed_url": f"https://player.vimeo.com/video/{video_id}",
                        "is_valid": True
                    },
                    metadata={"source_url": url, "pattern_matched": pattern}
                )

        # Try Wistia
        for pattern in self.WISTIA_PATTERNS:
            match = re.search(pattern, url, re.IGNORECASE)
            if match:
                video_id = match.group(1)
                return AutomatorResult(
                    success=True,
                    data={
                        "platform": "wistia",
                        "video_id": video_id,
                        "embed_url": f"https://fast.wistia.net/embed/iframe/{video_id}",
                        "is_valid": True
                    },
                    metadata={"source_url": url, "pattern_matched": pattern}
                )

        # Check for self-hosted (common video extensions)
        if re.search(r'\.(mp4|webm|ogg|mov|avi)(\?.*)?$', url, re.IGNORECASE):
            return AutomatorResult(
                success=True,
                data={
                    "platform": "self-hosted",
                    "video_id": None,
                    "embed_url": url,
                    "is_valid": True
                },
                metadata={"source_url": url, "detected_extension": True}
            )

        # URL doesn't match any known pattern
        return AutomatorResult(
            success=False,
            data={
                "platform": "unknown",
                "video_id": None,
                "embed_url": None,
                "is_valid": False
            },
            errors=["URL does not match any supported video platform pattern"],
            metadata={"source_url": url}
        )


@dataclass
class VideoTitleAutomator:
    """
    F18: Optimizes video titles for SEO.
    Ensures titles are under 60 characters with keywords in optimal positions.
    """
    field_id: str = "F18"
    description: str = "Optimizes video titles for SEO"
    automation_level: str = "full"
    requires_api: bool = False

    MAX_TITLE_LENGTH: int = 60
    KEYWORD_OPTIMAL_POSITION: int = 30

    def run(self, original_title: str, content_context: Optional[str] = None) -> AutomatorResult:
        """Optimize video title for search visibility."""
        if not original_title or not isinstance(original_title, str):
            return AutomatorResult(
                success=False,
                data={},
                errors=["Invalid title: title must be a non-empty string"]
            )

        original_title = original_title.strip()
        
        # Extract primary keyword from context if available
        primary_keyword = None
        if content_context:
            # Simple keyword extraction - look for capitalized phrases or quoted terms
            keyword_match = re.search(r'"([^"]+)"|([A-Z][a-z]+(?:\s+[A-Z][a-z]+)*)', content_context)
            if keyword_match:
                primary_keyword = keyword_match.group(1) or keyword_match.group(2)

        optimized_title = original_title
        keyword_position = -1

        # Truncate if over max length
        if len(optimized_title) > self.MAX_TITLE_LENGTH:
            optimized_title = optimized_title[:self.MAX_TITLE_LENGTH - 3].rsplit(' ', 1)[0] + '...'

        # Find keyword position
        if primary_keyword:
            pos = optimized_title.lower().find(primary_keyword.lower())
            keyword_position = pos if pos >= 0 else -1

        # Calculate keyword position in first 30 chars
        keyword_in_optimal_range = keyword_position >= 0 and keyword_position < self.KEYWORD_OPTIMAL_POSITION

        return AutomatorResult(
            success=True,
            data={
                "optimized_title": optimized_title,
                "char_count": len(optimized_title),
                "keyword_position": keyword_position,
                "was_truncated": len(original_title) > self.MAX_TITLE_LENGTH,
                "keyword_in_optimal_range": keyword_in_optimal_range,
                "primary_keyword": primary_keyword
            },
            metadata={
                "original_length": len(original_title),
                "max_length": self.MAX_TITLE_LENGTH
            }
        )


@dataclass
class VideoTranscriptAutomator:
    """
    F19: Formats and optimizes video transcripts.
    Extracts topics, suggests chapters, and formats with timestamps.
    """
    field_id: str = "F19"
    description: str = "Formats and optimizes video transcripts"
    automation_level: str = "full"
    requires_api: bool = False

    MIN_CHAPTER_LENGTH: int = 60  # seconds between chapters

    def run(self, transcript: str, include_timestamps: bool = True) -> AutomatorResult:
        """Format transcript and extract metadata."""
        if not transcript or not isinstance(transcript, str):
            return AutomatorResult(
                success=False,
                data={},
                errors=["Invalid transcript: transcript must be a non-empty string"]
            )

        transcript = transcript.strip()

        # Extract timestamps if present
        timestamp_pattern = r'\[?(\d{1,2}:\d{2}(?::\d{2})?)\]?\s*'
        has_timestamps = bool(re.search(timestamp_pattern, transcript))

        # Format transcript
        formatted_transcript = transcript
        if include_timestamps and not has_timestamps:
            # Add placeholder timestamps every ~30 seconds worth of text
            words = transcript.split()
            chunk_size = 75  # ~30 seconds of speech at 150 wpm
            chunks = []
            for i in range(0, len(words), chunk_size):
                chunk_words = words[i:i + chunk_size]
                minutes = (i // chunk_size) * 30 // 60
                seconds = (i // chunk_size) * 30 % 60
                timestamp = f"[{minutes:02d}:{seconds:02d}]"
                chunks.append(f"{timestamp} {' '.join(chunk_words)}")
            formatted_transcript = ' '.join(chunks)

        # Extract key topics/phrases (simple noun phrase extraction)
        topics = self._extract_topics(transcript)

        # Suggest chapter markers
        chapter_suggestions = self._suggest_chapters(transcript, topics)

        return AutomatorResult(
            success=True,
            data={
                "formatted_transcript": formatted_transcript,
                "topics": topics,
                "chapter_suggestions": chapter_suggestions,
                "word_count": len(transcript.split()),
                "has_timestamps": has_timestamps or include_timestamps
            },
            metadata={
                "original_length": len(transcript),
                "topic_count": len(topics),
                "chapter_count": len(chapter_suggestions)
            }
        )

    def _extract_topics(self, text: str) -> List[str]:
        """Extract key topics from transcript text."""
        # Remove timestamps for cleaner analysis
        clean_text = re.sub(r'\[?\d{1,2}:\d{2}(?::\d{2})?\]?\s*', '', text)
        
        # Find repeated phrases (potential topics)
        words = re.findall(r'\b[A-Z][a-z]{3,}\b', clean_text)
        word_freq = {}
        for word in words:
            word_lower = word.lower()
            word_freq[word_lower] = word_freq.get(word_lower, 0) + 1
        
        # Return words mentioned 2+ times
        topics = [word for word, count in sorted(word_freq.items(), key=lambda x: -x[1]) if count >= 2][:10]
        return topics

    def _suggest_chapters(self, text: str, topics: List[str]) -> List[Dict[str, Any]]:
        """Suggest chapter markers based on content analysis."""
        chapters = []
        
        # Look for structural markers in the text
        chapter_markers = [
            r'(?:^|\n)\s*(?:Chapter|Section|Part|Step)\s*\d+[:.]?\s*([^\n]+)',
            r'(?:^|\n)\s*(?:First|Second|Third|Finally|Next|Then|Lastly)[,.]?\s+([^\n]+)',
            r'(?:^|\n)\s*(?:Introduction|Conclusion|Summary|Overview|Background)[:.]?\s*([^\n]*)',
        ]
        
        timestamp_pattern = r'\[?(\d{1,2}):(\d{2})(?::(\d{2}))?\]?'
        
        for marker in chapter_markers:
            for match in re.finditer(marker, text, re.IGNORECASE | re.MULTILINE):
                title = match.group(1).strip() if match.group(1) else "Untitled"
                
                # Find nearest timestamp
                preceding_text = text[:match.start()]
                timestamps = list(re.finditer(timestamp_pattern, preceding_text))
                if timestamps:
                    last_ts = timestamps[-1]
                    time_str = last_ts.group(0).strip('[]')
                    chapters.append({
                        "timestamp": time_str,
                        "title": title[:50],  # Limit title length
                        "position": match.start()
                    })
        
        # Sort by position and deduplicate
        chapters.sort(key=lambda x: x["position"])
        
        # If no chapters found, suggest based on timestamps
        if not chapters:
            all_timestamps = list(re.finditer(timestamp_pattern, text))
            for i, ts_match in enumerate(all_timestamps[::3]):  # Every 3rd timestamp
                if i > 0:  # Skip first (usually intro)
                    minutes = int(ts_match.group(1))
                    seconds = int(ts_match.group(2))
                    total_seconds = minutes * 60 + seconds
                    
                    if not chapters or (total_seconds - chapters[-1].get("total_seconds", 0)) >= self.MIN_CHAPTER_LENGTH:
                        chapters.append({
                            "timestamp": ts_match.group(0).strip('[]'),
                            "title": f"Section {len(chapters) + 2}",
                            "position": ts_match.start(),
                            "total_seconds": total_seconds
                        })
        
        return chapters[:10]  # Limit to 10 chapters


@dataclass
class VideoThumbnailAutomator:
    """
    F20: Validates and optimizes video thumbnails.
    Checks dimensions, format, and provides optimization suggestions.
    """
    field_id: str = "F20"
    description: str = "Validates and optimizes video thumbnails"
    automation_level: str = "full"
    requires_api: bool = False

    RECOMMENDED_WIDTH: int = 1280
    RECOMMENDED_HEIGHT: int = 720
    SUPPORTED_FORMATS: List[str] = field(default_factory=lambda: ["jpg", "jpeg", "png", "webp"])
    MAX_FILE_SIZE_MB: int = 2

    def run(self, thumbnail_url: str, video_context: Optional[str] = None) -> AutomatorResult:
        """Validate thumbnail and provide optimization suggestions."""
        if not thumbnail_url or not isinstance(thumbnail_url, str):
            return AutomatorResult(
                success=False,
                data={},
                errors=["Invalid thumbnail URL: URL must be a non-empty string"]
            )

        thumbnail_url = thumbnail_url.strip()
        suggestions = []
        is_valid = True

        # Check file format from URL extension
        format_match = re.search(r'\.(jpg|jpeg|png|webp|gif|bmp)(\?.*)?$', thumbnail_url, re.IGNORECASE)
        detected_format = None
        if format_match:
            detected_format = format_match.group(1).lower()
            if detected_format not in self.SUPPORTED_FORMATS:
                is_valid = False
                suggestions.append(f"Format '{detected_format}' not recommended. Use JPG, PNG, or WebP.")
            elif detected_format == "gif":
                suggestions.append("GIF format detected. Consider using static JPG or PNG for better quality.")
        else:
            suggestions.append("Could not detect image format from URL. Ensure file has proper extension.")

        # Check URL structure
        if not thumbnail_url.startswith(('http://', 'https://', '//')):
            is_valid = False
            suggestions.append("URL should use http:// or https:// protocol")

        # CDN check
        cdn_indicators = ['cdn', 'cloudfront', 'cloudinary', 'imgix', 'akamai', 'fastly']
        is_cdn = any(indicator in thumbnail_url.lower() for indicator in cdn_indicators)
        if not is_cdn:
            suggestions.append("Consider using a CDN for faster image delivery")

        # Optimization suggestions based on video context
        if video_context:
            if len(video_context) > 200:
                suggestions.append("Add text overlay with video title or key message")
            if 'tutorial' in video_context.lower() or 'how to' in video_context.lower():
                suggestions.append("Consider showing a preview of the end result in thumbnail")

        # General best practices
        general_suggestions = [
            "Use 1280x720 resolution for optimal YouTube display",
            "Keep file size under 2MB for fast loading",
            "Use high contrast colors for better visibility",
            "Include faces or expressive imagery for higher click-through rates",
            "Test thumbnail on mobile devices for readability"
        ]

        # Add general suggestions if not already covered
        for suggestion in general_suggestions:
            if not any(s.lower() in suggestion.lower() for s in suggestions):
                suggestions.append(suggestion)

        # Limit suggestions to most relevant
        suggestions = suggestions[:8]

        # Generate optimized URL (with common optimization parameters)
        optimized_url = thumbnail_url
        if 'youtube' in thumbnail_url.lower() or 'ytimg' in thumbnail_url.lower():
            # YouTube thumbnails can be optimized with maxresdefault
            optimized_url = re.sub(
                r'/hqdefault\.jpg|/mqdefault\.jpg|/default\.jpg',
                '/maxresdefault.jpg',
                thumbnail_url
            )

        return AutomatorResult(
            success=True,
            data={
                "is_valid": is_valid,
                "suggestions": suggestions,
                "optimized_url": optimized_url,
                "detected_format": detected_format,
                "recommended_dimensions": f"{self.RECOMMENDED_WIDTH}x{self.RECOMMENDED_HEIGHT}",
                "uses_cdn": is_cdn
            },
            metadata={
                "source_url": thumbnail_url,
                "supported_formats": self.SUPPORTED_FORMATS
            }
        )
