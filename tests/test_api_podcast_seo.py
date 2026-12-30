"""Unit and integration tests for Enterprise Podcast & Audio SEO Engine & API Routes.

Targeting 100% statement coverage across:
- src/podcast_seo.py
- src/api/routes/podcast_seo.py
"""

import pytest
from fastapi.testclient import TestClient
from unittest.mock import patch

from src.api.main import app
from src.podcast_seo import EnterprisePodcastAudioSEOEngine
from src.api.schemas import (
    PodcastAudioReadinessTier,
    PodcastChapterInput,
    PodcastClipInput,
    PodcastEnclosureInput,
    PodcastEpisodeAuditRequest,
    PodcastHostInput,
    PodcastRSSCheckRequest,
    PodcastSchemaGenerateRequest,
    PodcastSeriesInput,
    PodcastTranscriptFormat,
    PodcastTranscriptSegmentInput,
    PodcastWebVTTGenerateRequest,
)

client = TestClient(app)
engine = EnterprisePodcastAudioSEOEngine()


# ============================================================================
# 1. Pure Unit Tests: Formatting Utilities
# ============================================================================

def test_format_duration_seconds():
    assert engine.format_duration_seconds(-10) == "00:00"
    assert engine.format_duration_seconds(0) == "00:00"
    assert engine.format_duration_seconds(59) == "00:59"
    assert engine.format_duration_seconds(65) == "01:05"
    assert engine.format_duration_seconds(3665) == "01:01:05"


def test_format_iso8601_duration():
    assert engine.format_iso8601_duration(-5) == "PT0S"
    assert engine.format_iso8601_duration(0) == "PT0S"
    assert engine.format_iso8601_duration(45) == "PT45S"
    assert engine.format_iso8601_duration(120) == "PT2M"
    assert engine.format_iso8601_duration(3665) == "PT1H1M5S"


def test_format_vtt_timestamp():
    assert engine.format_vtt_timestamp(-2.5) == "00:00:00.000"
    assert engine.format_vtt_timestamp(0.0) == "00:00:00.000"
    assert engine.format_vtt_timestamp(65.432) == "00:01:05.432"
    assert engine.format_vtt_timestamp(3665.1) == "01:01:05.100"


# ============================================================================
# 2. Pure Unit Tests: Enclosure Auditing
# ============================================================================

def test_audit_enclosure_none():
    res = engine.audit_enclosure(None)
    assert res.score == 0.0
    assert not res.is_https
    assert not res.valid_mime
    assert len(res.issues) > 0


def test_audit_enclosure_insecure_and_invalid_mime():
    enc = PodcastEnclosureInput(
        url="http://insecure-stream.org/audio.bin",
        length_bytes=1000000,
        mime_type="audio/unknown",
        duration_seconds=100,
    )
    res = engine.audit_enclosure(enc)
    assert not res.is_https
    assert not res.valid_mime
    assert any("insecure" in i for i in res.issues)
    assert any("Invalid audio MIME" in i for i in res.issues)


def test_audit_enclosure_non_recommended_mime_and_low_bitrate():
    # 20,000 bytes over 100 seconds = (20000 * 8) / (100 * 1000) = 1.6 kbps (< 64)
    enc = PodcastEnclosureInput(
        url="https://audio.example.com/episode.wav",
        length_bytes=20000,
        mime_type="audio/wav",
        duration_seconds=100,
    )
    res = engine.audit_enclosure(enc)
    assert res.is_https
    assert res.valid_mime
    assert res.estimated_bitrate_kbps == 1.6
    assert any("limited client compatibility" in w for w in res.warnings)
    assert any("Low audio bitrate" in w for w in res.warnings)


def test_audit_enclosure_high_bitrate_and_invalid_duration():
    # (50_000_000 * 8) / (100 * 1000) = 4000 kbps (> 320)
    enc = PodcastEnclosureInput(
        url="https://audio.example.com/episode.mp3",
        length_bytes=50000000,
        mime_type="audio/mpeg",
        duration_seconds=-10,
    )
    res = engine.audit_enclosure(enc)
    assert any("duration is zero or negative" in i for i in res.issues)


def test_audit_enclosure_missing_duration_and_excessive_bitrate():
    # excessive bitrate with positive duration
    enc_high = PodcastEnclosureInput(
        url="https://audio.example.com/episode.mp3",
        length_bytes=50000000,
        mime_type="audio/mpeg",
        duration_seconds=100,
    )
    res_high = engine.audit_enclosure(enc_high)
    assert any("Excessive audio bitrate" in w for w in res_high.warnings)

    # missing duration
    enc_no_dur = PodcastEnclosureInput(
        url="https://audio.example.com/episode.mp3",
        length_bytes=50000000,
        mime_type="audio/mpeg",
        duration_seconds=None,
    )
    res_no_dur = engine.audit_enclosure(enc_no_dur)
    assert any("duration was not provided" in w for w in res_no_dur.warnings)


def test_audit_enclosure_perfect():
    # 28,800,000 bytes over 1800s (30m) = (28800000 * 8) / (1800 * 1000) = 128 kbps
    enc = PodcastEnclosureInput(
        url="https://cdn.example.com/episodes/ep101.mp3",
        length_bytes=28800000,
        mime_type="audio/mpeg",
        duration_seconds=1800,
    )
    res = engine.audit_enclosure(enc)
    assert res.score == 100.0
    assert res.is_https
    assert res.valid_mime
    assert res.estimated_bitrate_kbps == 128.0
    assert res.duration_formatted == "30:00"
    assert len(res.issues) == 0
    assert len(res.warnings) == 0


# ============================================================================
# 3. Pure Unit Tests: Artwork Auditing
# ============================================================================

def test_audit_artwork_missing():
    res = engine.audit_artwork(None, None, None)
    assert res.score == 0.0
    assert not res.is_square
    assert not res.meets_minimum_resolution
    assert len(res.issues) > 0

    res2 = engine.audit_artwork(1400, 1400, "   ")
    assert res2.score == 0.0


def test_audit_artwork_insecure_and_missing_dimensions():
    res = engine.audit_artwork(None, None, "http://insecure-cdn.com/art.jpg")
    assert res.score < 60.0
    assert any("does not use HTTPS" in w for w in res.warnings)
    assert any("pixel dimensions were not specified" in w for w in res.warnings)


def test_audit_artwork_non_square_and_under_minimum():
    res = engine.audit_artwork(1200, 800, "https://cdn.example.com/art.jpg")
    assert not res.is_square
    assert not res.meets_minimum_resolution
    assert any("not square" in i for i in res.issues)
    assert any("below the 1400x1400px" in i for i in res.issues)


def test_audit_artwork_exceeds_maximum():
    res = engine.audit_artwork(3500, 3500, "https://cdn.example.com/art.jpg")
    assert res.is_square
    assert res.meets_minimum_resolution
    assert not res.meets_maximum_resolution
    assert any("exceeds the 3000x3000px" in w for w in res.warnings)


def test_audit_artwork_perfect():
    res = engine.audit_artwork(2000, 2000, "https://cdn.example.com/art.jpg")
    assert res.score == 100.0
    assert res.is_square
    assert res.meets_minimum_resolution
    assert res.meets_maximum_resolution
    assert len(res.issues) == 0
    assert len(res.warnings) == 0


# ============================================================================
# 4. Pure Unit Tests: Transcript Auditing
# ============================================================================

def test_audit_transcript_empty():
    res = engine.audit_transcript(None, [], ["SEO", "Google"])
    assert res.score == 15.0
    assert res.word_count == 0
    assert not res.has_timestamps
    assert not res.has_speaker_labels
    assert res.keyword_mentions["SEO"] == 0
    assert len(res.warnings) > 0


def test_audit_transcript_short_and_filler_words():
    # Under 300 words with excessive filler words
    filler_heavy_text = (
        "Host: Um, like, you know, sort of, kind of, basically, literally, actually, right. "
        "We are, like, talking about search engines today. Um, right, you know."
    )
    res = engine.audit_transcript(filler_heavy_text, [], ["search engines"])
    assert res.word_count < 300
    assert not res.has_timestamps
    assert res.has_speaker_labels
    assert "Host" in res.detected_speakers
    assert res.keyword_mentions["search engines"] == 1
    assert any("very short" in w for w in res.warnings)
    assert any("lacks timestamped cue segments" in w for w in res.warnings)
    assert any("conversational filler word density" in w for w in res.warnings)


def test_audit_transcript_moderate_length_with_segments_no_speakers():
    # 350 words, segments without speakers
    words_350 = " ".join(["knowledge"] * 350)
    segs = [
        PodcastTranscriptSegmentInput(start_time=0.0, end_time=30.0, speaker=None, text=words_350),
    ]
    res = engine.audit_transcript(None, segs, ["knowledge"])
    assert 300 <= res.word_count < 1000
    assert res.has_timestamps
    assert not res.has_speaker_labels
    assert res.keyword_mentions["knowledge"] == 350
    assert any("Target at least 1,500+ words" in w for w in res.warnings)
    assert any("No speaker labels identified" in w for w in res.warnings)


def test_audit_transcript_full_depth():
    words_1600 = " ".join(["enterprise"] * 1600)
    segs = [
        PodcastTranscriptSegmentInput(
            start_time=0.0,
            end_time=60.0,
            speaker="Alice Developer",
            text="Alice Developer: In this episode we analyze modern search architecture. " + words_1600,
        ),
        PodcastTranscriptSegmentInput(
            start_time=60.0,
            end_time=120.0,
            speaker="Bob Engineer",
            text="Bob Engineer: That sounds excellent Alice.",
        ),
    ]
    res = engine.audit_transcript(None, segs, ["enterprise", "architecture"])
    assert res.score == 100.0
    assert res.word_count > 1500
    assert res.has_timestamps
    assert res.has_speaker_labels
    assert "Alice Developer" in res.detected_speakers
    assert "Bob Engineer" in res.detected_speakers
    assert res.keyword_mentions["enterprise"] == 1600
    assert res.keyword_mentions["architecture"] == 1
    assert len(res.warnings) == 0


# ============================================================================
# 5. Pure Unit Tests: Metadata Auditing
# ============================================================================

def test_audit_metadata_anti_patterns():
    # Title with episode number prefix and short description without links
    title = "Episode 42: What is Artificial Intelligence?"
    desc = "Short summary of the show notes."
    res = engine.audit_metadata(title, desc)
    assert res.has_episode_number_in_title
    assert res.optimized_title == "What is Artificial Intelligence?"
    assert not res.has_show_notes_links
    assert any("Title contains episode number prefix" in w for w in res.warnings)
    assert any("description is under 80 characters" in w for w in res.warnings)
    assert any("Show notes lack external resource links" in w for w in res.warnings)


def test_audit_metadata_length_extremes():
    # Very short title and long title
    short_res = engine.audit_metadata("AI", "Detailed description with link: https://example.com/resources and thorough show notes.")
    assert any("Title is very brief" in w for w in short_res.warnings)

    long_title = "A" * 105
    long_res = engine.audit_metadata(long_title, "Detailed description with link: https://example.com/resources and thorough show notes.")
    assert any("Title is long" in w for w in long_res.warnings)


def test_audit_metadata_clean_and_optimal():
    title = "Scaling Search Systems with Modern Neural Architectures"
    desc = (
        "In this comprehensive episode, we dive into neural search algorithms, index design, and modern vector databases. "
        "Find the complete source code and slides at https://example.com/podcast/ep42 and follow us on Twitter."
    )
    res = engine.audit_metadata(title, desc)
    assert res.score == 100.0
    assert not res.has_episode_number_in_title
    assert res.has_show_notes_links
    assert len(res.warnings) == 0


# ============================================================================
# 6. Multi-Dimensional Composite Audit & Scoring Tiers
# ============================================================================

def test_audit_episode_optimal_tier():
    req = PodcastEpisodeAuditRequest(
        title="Modern Voice Search and Real-Time Audio Indexing",
        description=(
            "Detailed discussion on how voice search and podcast indexing work in 2026. "
            "Learn more at https://example.com/voice-search and https://example.com/resources."
        ),
        published_date="2026-09-07T10:00:00Z",
        episode_number=5,
        season_number=1,
        canonical_url="https://example.com/podcast/ep5",
        series=PodcastSeriesInput(
            title="The Engineering Podcast",
            description="A deep technical podcast covering modern software architectures.",
            feed_url="https://example.com/podcast/feed.xml",
            website_url="https://example.com/podcast",
            author="Engineering Media",
            category="Technology",
            artwork_url="https://example.com/podcast/art.png",
            artwork_width=2000,
            artwork_height=2000,
        ),
        enclosure=PodcastEnclosureInput(
            url="https://cdn.example.com/audio/ep5.mp3",
            length_bytes=28800000,
            mime_type="audio/mpeg",
            duration_seconds=1800,
        ),
        artwork_url="https://cdn.example.com/audio/ep5_art.png",
        artwork_width=2000,
        artwork_height=2000,
        hosts=[
            PodcastHostInput(name="Dr. Jane Doe", role="Host", bio="AI Researcher", same_as=["https://linkedin.com/in/janedoe"])
        ],
        transcript_text=" ".join(["audio"] * 1600),
        transcript_segments=[
            PodcastTranscriptSegmentInput(start_time=0.0, end_time=10.0, speaker="Dr. Jane Doe", text="Hello and welcome.")
        ],
        clips=[PodcastClipInput(title="Highlights", start_seconds=10, end_seconds=30)],
        target_keywords=["voice search", "audio indexing"],
    )

    res = engine.audit_episode(req)
    assert res.composite_score >= 85.0
    assert res.readiness_tier == PodcastAudioReadinessTier.OPTIMAL
    assert res.apple_podcasts_eligible
    assert res.spotify_eligible
    assert res.google_podcasts_eligible


def test_audit_episode_acceptable_tier():
    # Missing canonical URL and some warnings
    req = PodcastEpisodeAuditRequest(
        title="Ep 4: Scalable Microservices Architecture Overview",
        description="Detailed discussion on microservices architecture. Check out our github at https://github.com/example/repo.",
        published_date="2026-09-07T10:00:00Z",
        canonical_url=None,  # missing canonical URL
        series=PodcastSeriesInput(
            title="Tech Show",
            description="General technology discussions.",
            feed_url="https://example.com/feed.xml",
            website_url="https://example.com",
            author="Tech Group",
        ),
        enclosure=PodcastEnclosureInput(
            url="https://cdn.example.com/ep4.mp3",
            length_bytes=20000000,
            mime_type="audio/mpeg",
            duration_seconds=1200,
        ),
        artwork_url="https://cdn.example.com/art.jpg",
        artwork_width=1800,
        artwork_height=1800,
        transcript_text=" ".join(["microservices"] * 800),
    )

    res = engine.audit_episode(req)
    assert 70.0 <= res.composite_score < 85.0
    assert res.readiness_tier == PodcastAudioReadinessTier.ACCEPTABLE
    assert any("[RECOMMENDATION] Specify a canonical webpage URL" in r for r in res.prioritized_recommendations)


def test_audit_episode_degraded_tier():
    # Partially filled metadata, moderate transcript, non-square artwork
    req = PodcastEpisodeAuditRequest(
        title="Podcast Chat on Architecture",
        description="A chat without any web links, but sufficiently long to pass the minimum description length.",
        enclosure=PodcastEnclosureInput(
            url="https://cdn.example.com/ep.mp3",
            length_bytes=1000000,
            mime_type="audio/mpeg",
            duration_seconds=100,
        ),
        artwork_url="https://cdn.example.com/art.jpg",
        artwork_width=1000,
        artwork_height=800,
        transcript_text=" ".join(["audio"] * 400),
    )
    res = engine.audit_episode(req)
    assert 50.0 <= res.composite_score < 70.0
    assert res.readiness_tier == PodcastAudioReadinessTier.DEGRADED
    assert not res.apple_podcasts_eligible
    assert not res.spotify_eligible



def test_audit_episode_critical_tier():
    # Missing enclosure, missing artwork, missing transcript, missing series
    req = PodcastEpisodeAuditRequest(
        title="Hi",
        description="Very short",
    )
    res = engine.audit_episode(req)
    assert res.composite_score < 50.0
    assert res.readiness_tier == PodcastAudioReadinessTier.CRITICAL
    assert not res.apple_podcasts_eligible
    assert not res.spotify_eligible
    assert not res.google_podcasts_eligible
    assert any("[CRITICAL]" in r for r in res.prioritized_recommendations)


def test_audit_episode_series_incomplete_fields():
    # Series provided but missing feed_url, website_url, and author
    req = PodcastEpisodeAuditRequest(
        title="Architecture Discussion on Distributed Systems",
        description="Deep dive with links at https://example.com/systems.",
        series=PodcastSeriesInput(
            title="Systems Cast",
            description="A show about computer science.",
            feed_url=None,
            website_url=None,
            author=None,
        ),
        enclosure=PodcastEnclosureInput(
            url="https://cdn.example.com/ep.mp3",
            duration_seconds=500,
        ),
        artwork_url="https://cdn.example.com/art.png",
        artwork_width=1500,
        artwork_height=1500,
    )
    res = engine.audit_episode(req)
    assert res.composite_score > 0.0


# ============================================================================
# 7. Pure Unit Tests: Schema.org Generation
# ============================================================================

def test_generate_schema_complete():
    req = PodcastSchemaGenerateRequest(
        episode_title="Scaling Databases in 2026",
        episode_description="A technical deep-dive into high-throughput storage.",
        published_date="2026-09-07T12:00:00Z",
        duration_seconds=3665,
        audio_url="https://cdn.example.com/ep1.mp3",
        audio_mime_type="audio/mpeg",
        canonical_url="https://example.com/podcast/ep1",
        series_title="Modern Architecture Show",
        series_url="https://example.com/podcast",
        series_description="Software design principles.",
        episode_number=1,
        season_number=2,
        transcript_url="https://example.com/transcripts/ep1.vtt",
        artwork_url="https://example.com/art.png",
        hosts=["Dr. Sarah Connor", "Kyle Reese"],
        include_script_tag=True,
    )
    res = engine.generate_schema(req)
    assert res.schema_payload["@type"] == "PodcastEpisode"
    assert res.schema_payload["name"] == "Scaling Databases in 2026"
    assert res.schema_payload["timeRequired"] == "PT1H1M5S"
    assert res.schema_payload["associatedMedia"]["@type"] == "AudioObject"
    assert res.schema_payload["partOfSeries"]["name"] == "Modern Architecture Show"
    assert res.schema_payload["partOfSeason"]["seasonNumber"] == 2
    assert res.schema_payload["transcript"] == "https://example.com/transcripts/ep1.vtt"
    assert len(res.schema_payload["actor"]) == 2
    assert '<script type="application/ld+json">' in res.formatted_snippet
    assert len(res.validation_warnings) == 0


def test_generate_schema_warnings_and_raw_snippet():
    req = PodcastSchemaGenerateRequest(
        episode_title="Introductory Thoughts",
        episode_description="Short episode description.",
        published_date="2026-09-07T12:00:00Z",
        duration_seconds=None,
        audio_url="http://insecure.example.com/audio.mp3",
        audio_mime_type="audio/mpeg",
        canonical_url="https://example.com/ep",
        series_title=None,
        transcript_text="Raw transcript text here.",
        include_script_tag=False,
    )
    res = engine.generate_schema(req)
    assert any("should use secure HTTPS" in w for w in res.validation_warnings)
    assert any("Duration in seconds was not specified" in w for w in res.validation_warnings)
    assert any("series title not provided" in w for w in res.validation_warnings)
    assert "<script" not in res.formatted_snippet
    assert res.schema_payload["transcript"] == "Raw transcript text here."


# ============================================================================
# 8. Pure Unit Tests: WebVTT Generation
# ============================================================================

def test_generate_webvtt():
    req = PodcastWebVTTGenerateRequest(
        title="Episode 1: The First Interview",
        segments=[
            PodcastTranscriptSegmentInput(
                start_time=0.0,
                end_time=5.25,
                speaker="Host Alice",
                text="Welcome to the broadcast.",
            ),
            PodcastTranscriptSegmentInput(
                start_time=5.25,
                end_time=12.5,
                speaker=None,
                text="Music interlude.",
            ),
        ],
    )
    res = engine.generate_webvtt(req)
    assert res.segment_count == 2
    assert res.duration_seconds == 12.5
    assert "WEBVTT" in res.webvtt_content
    assert "NOTE Title: Episode 1: The First Interview" in res.webvtt_content
    assert "00:00:00.000 --> 00:00:05.250" in res.webvtt_content
    assert "<v Host Alice>Welcome to the broadcast." in res.webvtt_content
    assert "Music interlude." in res.webvtt_content


# ============================================================================
# 9. Pure Unit Tests: Standards Catalog
# ============================================================================

def test_get_standards():
    standards = engine.get_standards()
    assert "apple_podcasts_spec" in standards.model_dump()
    assert "spotify_spec" in standards.model_dump()
    assert "google_audio_spec" in standards.model_dump()
    assert "schema_org_podcast_spec" in standards.model_dump()


# ============================================================================
# 10. FastAPI Route Integration & HTTP Tests
# ============================================================================

def test_route_audit_success():
    payload = {
        "title": "Scaling Search Systems with Modern Neural Architectures",
        "description": "Comprehensive show notes at https://example.com/episodes/123 with full details.",
        "canonical_url": "https://example.com/episodes/123",
        "enclosure": {
            "url": "https://cdn.example.com/ep123.mp3",
            "length_bytes": 28800000,
            "mime_type": "audio/mpeg",
            "duration_seconds": 1800,
        },
        "artwork_url": "https://cdn.example.com/art.jpg",
        "artwork_width": 2000,
        "artwork_height": 2000,
    }
    response = client.post("/api/v1/podcast/audit", json=payload)
    assert response.status_code == 200
    data = response.json()
    assert "composite_score" in data
    assert "readiness_tier" in data
    assert "enclosure_audit" in data


def test_route_audit_exception():
    with patch.object(EnterprisePodcastAudioSEOEngine, "audit_episode", side_effect=ValueError("Engine Failure")):
        payload = {
            "title": "Failing Episode",
            "description": "Valid show notes with links https://example.com.",
        }
        response = client.post("/api/v1/podcast/audit", json=payload)
        assert response.status_code == 400
        assert "Engine Failure" in response.json()["detail"]


def test_route_generate_schema_success():
    payload = {
        "episode_title": "AI Architectures",
        "episode_description": "Technical discussion about machine learning infrastructure.",
        "published_date": "2026-09-07T12:00:00Z",
        "duration_seconds": 1200,
        "audio_url": "https://cdn.example.com/ai.mp3",
        "canonical_url": "https://example.com/podcast/ai",
    }
    response = client.post("/api/v1/podcast/generate-schema", json=payload)
    assert response.status_code == 200
    data = response.json()
    assert "schema_payload" in data
    assert "formatted_snippet" in data


def test_route_generate_schema_exception():
    payload = {
        "episode_title": "AI Architectures",
        "episode_description": "Technical discussion about machine learning infrastructure.",
        "published_date": "2026-09-07T12:00:00Z",
        "audio_url": "https://cdn.example.com/ai.mp3",
        "canonical_url": "https://example.com/podcast/ai",
    }
    with patch.object(EnterprisePodcastAudioSEOEngine, "generate_schema", side_effect=ValueError("Invalid schema input")):
        response_400 = client.post("/api/v1/podcast/generate-schema", json=payload)
        assert response_400.status_code == 400
        assert "Invalid schema input" in response_400.json()["detail"]

    with patch.object(
        EnterprisePodcastAudioSEOEngine,
        "generate_schema",
        side_effect=RuntimeError("DB_PASSWORD=SECRET_SCHEMA_ERR internal trace"),
    ):
        response = client.post("/api/v1/podcast/generate-schema", json=payload)
        assert response.status_code == 500
        assert response.json()["detail"] == "Failed to generate podcast schema."
        assert "SECRET_SCHEMA_ERR" not in response.text
        assert "DB_PASSWORD" not in response.text


def test_route_generate_webvtt_success():
    payload = {
        "title": "Interview with AI Expert",
        "segments": [
            {
                "start_time": 0.0,
                "end_time": 10.0,
                "speaker": "Host",
                "text": "Hello world.",
            }
        ],
    }
    response = client.post("/api/v1/podcast/generate-webvtt", json=payload)
    assert response.status_code == 200
    data = response.json()
    assert "webvtt_content" in data
    assert data["segment_count"] == 1


def test_route_generate_webvtt_exception():
    payload = {
        "title": "Error Episode",
        "segments": [
            {
                "start_time": 0.0,
                "end_time": 10.0,
                "text": "Hello world.",
            }
        ],
    }
    with patch.object(EnterprisePodcastAudioSEOEngine, "generate_webvtt", side_effect=ValueError("Invalid WebVTT segment")):
        response_400 = client.post("/api/v1/podcast/generate-webvtt", json=payload)
        assert response_400.status_code == 400
        assert "Invalid WebVTT segment" in response_400.json()["detail"]

    with patch.object(
        EnterprisePodcastAudioSEOEngine,
        "generate_webvtt",
        side_effect=RuntimeError("DB_PASSWORD=SECRET_WEBVTT_ERR internal trace"),
    ):
        response = client.post("/api/v1/podcast/generate-webvtt", json=payload)
        assert response.status_code == 500
        assert response.json()["detail"] == "Failed to generate podcast WebVTT."
        assert "SECRET_WEBVTT_ERR" not in response.text
        assert "DB_PASSWORD" not in response.text


def test_route_standards_success():
    response = client.get("/api/v1/podcast/standards")
    assert response.status_code == 200
    data = response.json()
    assert "apple_podcasts_spec" in data
    assert "spotify_spec" in data


def test_route_standards_exception():
    with patch.object(EnterprisePodcastAudioSEOEngine, "get_standards", side_effect=Exception("Standards DB Error")):
        response = client.get("/api/v1/podcast/standards")
        assert response.status_code == 500
        assert response.json()["detail"] == "Failed to retrieve podcast SEO standards."
        assert "Standards DB Error" not in response.text


# ============================================================================
# 11. RSS 2.0 + iTunes + Podcast Index + Color Space + Transcript Format/Chapters
# ============================================================================

def test_parse_duration_str():
    assert engine.parse_duration_str(None) is None
    assert engine.parse_duration_str("   ") is None
    assert engine.parse_duration_str("1800") == 1800
    assert engine.parse_duration_str("30:15") == 1815
    assert engine.parse_duration_str("01:02:03") == 3723
    assert engine.parse_duration_str("10:75") is None
    assert engine.parse_duration_str("01:70:10") is None
    assert engine.parse_duration_str("1:2:3:4") is None
    assert engine.parse_duration_str("abc") is None


def test_check_rss_autodiscovery():
    assert engine.check_rss_autodiscovery(None) is None
    html_ok = '<html><head><link rel="alternate" type="application/rss+xml" title="Podcast Feed" href="https://example.com/feed.xml"></head></html>'
    assert engine.check_rss_autodiscovery(html_ok) is True
    html_missing = '<html><head><link rel="stylesheet" href="/style.css"></head></html>'
    assert engine.check_rss_autodiscovery(html_missing) is False


def test_audit_artwork_color_space():
    res_cmyk = engine.audit_artwork(2000, 2000, "https://cdn.example.com/art.jpg", color_space="CMYK")
    assert res_cmyk.color_space_compliant is False
    assert any("RGB or sRGB" in i for i in res_cmyk.issues)

    res_srgb = engine.audit_artwork(2000, 2000, "https://cdn.example.com/art.jpg", color_space="sRGB")
    assert res_srgb.color_space_compliant is True
    assert res_srgb.score == 100.0


def test_transcript_formats_speakers_density_and_chapters():
    vtt_text = "WEBVTT\n\n00:00:00.000 --> 00:00:05.000\n<v Dr Jane>Welcome to semantic search architecture.\n"
    res_vtt = engine.audit_transcript(
        vtt_text,
        [],
        ["semantic search"],
        chapters=[PodcastChapterInput(title="Intro", start_seconds=0)],
    )
    assert res_vtt.detected_format == PodcastTranscriptFormat.VTT
    assert res_vtt.has_timestamps is True
    assert res_vtt.has_chapters is True
    assert res_vtt.chapter_count == 1
    assert "Dr Jane" in res_vtt.detected_speakers
    assert res_vtt.keyword_density_pct > 0.0

    srt_text = "1\n00:00:00,000 --> 00:00:04,000\n[Host Bob] Hello podcast listeners.\n"
    res_srt = engine.audit_transcript(srt_text, [], ["podcast"])
    assert res_srt.detected_format == PodcastTranscriptFormat.SRT
    assert "Host Bob" in res_srt.detected_speakers

    html_text = "<p>00:00 Intro</p><p>05:30 Core Topic</p>"
    res_html = engine.audit_transcript(html_text, [], ["Topic"])
    assert res_html.detected_format == PodcastTranscriptFormat.HTML
    assert res_html.has_chapters is True
    assert res_html.chapter_count == 2

    res_override = engine.audit_transcript("Plain words", [], [], transcript_format=PodcastTranscriptFormat.TEXT)
    assert res_override.detected_format == PodcastTranscriptFormat.TEXT


def test_audit_episode_autodiscovery_and_platforms():
    req = PodcastEpisodeAuditRequest(
        title="Enterprise Audio SEO & Distribution Architecture",
        description="Complete show notes with resource links https://example.com/notes and chapter markers.\n00:00 Intro",
        canonical_url="https://example.com/podcast/ep10",
        series=PodcastSeriesInput(
            title="Search Architecture Weekly",
            description="Deep technical podcast covering search engineering.",
            feed_url="https://example.com/feed.xml",
            website_url="https://example.com/podcast",
            author="Search Engineering",
            owner_email="podcast@example.com",
        ),
        enclosure=PodcastEnclosureInput(
            url="https://cdn.example.com/ep10.mp3",
            length_bytes=19200000,
            mime_type="audio/mpeg",
            duration_seconds=1200,
        ),
        artwork_url="https://cdn.example.com/art.png",
        artwork_width=2000,
        artwork_height=2000,
        artwork_color_space="sRGB",
        hosts=[PodcastHostInput(name="Alice Host")],
        transcript_text="Alice Host: " + " ".join(["audio"] * 1500),
        transcript_segments=[PodcastTranscriptSegmentInput(start_time=0.0, end_time=10.0, speaker="Alice Host", text="Welcome.")],
        page_html="<html><head><title>Episode</title></head></html>",
    )
    res = engine.audit_episode(req)
    assert res.youtube_podcasts_eligible is True
    assert res.pocket_casts_eligible is True
    assert res.amazon_music_eligible is True
    assert res.rss_autodiscovery_valid is False
    assert any("application/rss+xml" in r for r in res.prioritized_recommendations)


def test_generate_schema_series_and_chapters():
    req_series = PodcastSchemaGenerateRequest(
        schema_type="PodcastSeries",
        episode_title="Fallback Show Name",
        episode_description="Show description",
        published_date="2026-09-07T12:00:00Z",
        audio_url="https://cdn.example.com/ep1.mp3",
        canonical_url="https://example.com/podcast",
        series_title="Engineering Podcast",
        series_url="https://example.com/podcast",
        series_description="Deep engineering talks.",
        rss_feed_url="https://example.com/feed.xml",
        artwork_url="https://example.com/art.png",
        hosts=["Host One"],
        include_script_tag=True,
    )
    res_series = engine.generate_schema(req_series)
    assert res_series.schema_payload["@type"] == "PodcastSeries"
    assert res_series.schema_payload["webFeed"] == "https://example.com/feed.xml"
    assert res_series.series_schema_payload is None

    req_series_fallback = PodcastSchemaGenerateRequest(
        schema_type="PodcastSeries",
        episode_title="Fallback Show Name",
        episode_description="Show description text here.",
        published_date="2026-09-07T12:00:00Z",
        audio_url="https://cdn.example.com/ep1.mp3",
        canonical_url="https://example.com/podcast",
        series_title=None,
        include_script_tag=False,
    )
    res_fb = engine.generate_schema(req_series_fallback)
    assert res_fb.schema_payload["@type"] == "PodcastSeries"
    assert res_fb.schema_payload["name"] == "Fallback Show Name"
    assert any("falling back" in w for w in res_fb.validation_warnings)

    req_ep_chapters = PodcastSchemaGenerateRequest(
        schema_type="PodcastEpisode",
        episode_title="Chapters & WebFeed Episode",
        episode_description="Episode with chapters and series webFeed.",
        published_date="2026-09-07T12:00:00Z",
        duration_seconds=900,
        audio_url="https://cdn.example.com/ep2.mp3",
        canonical_url="https://example.com/podcast/ep2",
        series_title="Engineering Podcast",
        rss_feed_url="https://example.com/feed.xml",
        chapters=[PodcastChapterInput(title="Opening", start_seconds=0, url="https://example.com/podcast/ep2#t=0")],
        include_script_tag=False,
    )
    res_ep = engine.generate_schema(req_ep_chapters)
    assert res_ep.schema_payload["partOfSeries"]["webFeed"] == "https://example.com/feed.xml"
    assert res_ep.schema_payload["hasPart"][0]["@type"] == "Clip"
    assert res_ep.series_schema_payload is not None


def test_audit_rss_feed_edge_cases_and_valid():
    # DTD/XXE forbidden
    res_dtd = engine.audit_rss_feed(PodcastRSSCheckRequest(rss_xml='<!DOCTYPE rss><rss version="2.0"><channel/></rss>'))
    assert not res_dtd.is_valid_xml
    assert any("DOCTYPE" in i for i in res_dtd.issues)

    # Malformed XML
    res_bad_xml = engine.audit_rss_feed(PodcastRSSCheckRequest(rss_xml="<rss><channel></rss>"))
    assert not res_bad_xml.is_valid_xml
    assert any("Invalid RSS XML" in i for i in res_bad_xml.issues)

    # Missing <channel>
    res_no_chan = engine.audit_rss_feed(PodcastRSSCheckRequest(rss_xml='<rss version="2.0"><other/></rss>'))
    assert res_no_chan.is_valid_xml
    assert any("missing mandatory <channel>" in i for i in res_no_chan.issues)

    # Minimal invalid channel (missing itunes ns, title, explicit, category, owner, artwork, 0 items)
    res_empty_chan = engine.audit_rss_feed(
        PodcastRSSCheckRequest(
            rss_xml='<feed version="1.0"><channel><description>Minimal</description></channel></feed>',
            page_html="<html><head></head></html>",
        )
    )
    assert res_empty_chan.episode_count == 0
    assert res_empty_chan.has_rss_autodiscovery_link is False
    assert any("Missing Apple Podcasts namespace" in i for i in res_empty_chan.issues)

    # Valid RSS 2.0 + itunes + podcast namespaces with duplicate/missing GUID and invalid enclosure/duration branches
    rss_mixed = """<?xml version="1.0" encoding="UTF-8"?>
    <rss version="2.0" xmlns:itunes="http://www.itunes.com/dtds/podcast-1.0.dtd" xmlns:podcast="https://podcastindex.org/namespace/1.0">
      <channel>
        <title>Mixed Feed</title>
        <itunes:explicit>maybe</itunes:explicit>
        <itunes:image href="https://cdn.example.com/art.jpg"/>
        <podcast:locked>yes</podcast:locked>
        <podcast:guid>917393e3-1b1e-5cef-ace4-edaa54e1f810</podcast:guid>
        <item>
          <title>Ep 1</title>
          <guid>dup-guid</guid>
          <enclosure url="http://insecure.example.com/a.bin" type="text/plain" length="0"/>
          <itunes:duration>bad-dur</itunes:duration>
          <podcast:transcript url="https://example.com/ep1.vtt" type="text/vtt"/>
          <podcast:chapters url="https://example.com/ep1-chapters.json" type="application/json+chapters"/>
        </item>
        <item>
          <title>Ep 2</title>
          <guid>dup-guid</guid>
        </item>
        <item>
          <title>Ep 3</title>
        </item>
      </channel>
    </rss>"""
    res_mixed = engine.audit_rss_feed(
        PodcastRSSCheckRequest(
            rss_xml=rss_mixed,
            artwork_width=2000,
            artwork_height=2000,
            artwork_color_space="sRGB",
        )
    )
    assert res_mixed.has_itunes_namespace is True
    assert res_mixed.has_podcast_index_namespace is True
    assert not res_mixed.explicit_valid
    assert not res_mixed.guid_all_unique
    assert "podcast:locked" in res_mixed.podcast_index_tags_detected
    assert res_mixed.episodes[0].has_podcast_transcript is True
    assert res_mixed.episodes[0].has_podcast_chapters is True

    # Fully compliant RSS 2.0 feed
    rss_valid = """<?xml version="1.0" encoding="UTF-8"?>
    <rss version="2.0" xmlns:itunes="http://www.itunes.com/dtds/podcast-1.0.dtd" xmlns:podcast="https://podcastindex.org/namespace/1.0">
      <channel>
        <title>Enterprise Search Podcast</title>
        <itunes:explicit>false</itunes:explicit>
        <itunes:category text="Technology"/>
        <itunes:owner><itunes:email>owner@example.com</itunes:email></itunes:owner>
        <itunes:image href="https://cdn.example.com/cover.jpg"/>
        <podcast:locked>yes</podcast:locked>
        <podcast:guid>917393e3-1b1e-5cef-ace4-edaa54e1f810</podcast:guid>
        <item>
          <title>Semantic Search &amp; Audio SEO</title>
          <guid>ep-001</guid>
          <enclosure url="https://cdn.example.com/ep1.mp3" type="audio/mpeg" length="19200000"/>
          <itunes:duration>25:00</itunes:duration>
          <podcast:transcript url="https://example.com/ep1.vtt" type="text/vtt"/>
        </item>
      </channel>
    </rss>"""
    res_valid = engine.audit_rss_feed(
        PodcastRSSCheckRequest(
            rss_xml=rss_valid,
            artwork_width=2000,
            artwork_height=2000,
            artwork_color_space="sRGB",
            page_html='<link rel="alternate" type="application/rss+xml" href="https://example.com/feed.xml">',
        )
    )
    assert res_valid.score >= 85.0
    assert res_valid.readiness_tier == PodcastAudioReadinessTier.OPTIMAL
    assert res_valid.distribution_eligibility["apple_podcasts"] is True
    assert res_valid.distribution_eligibility["spotify"] is True
    assert res_valid.distribution_eligibility["youtube_podcasts"] is True
    assert res_valid.distribution_eligibility["pocket_casts"] is True
    assert res_valid.distribution_eligibility["amazon_music"] is True

    # Artwork warning branch in RSS feed (missing dimensions)
    res_art_warn = engine.audit_rss_feed(PodcastRSSCheckRequest(rss_xml=rss_valid))
    assert res_art_warn.artwork_audit is not None
    assert len(res_art_warn.artwork_audit.warnings) > 0


def test_get_standards_extended():
    standards = engine.get_standards()
    assert "podcast:locked" in standards.podcast_index_spec["key_tags"]
    assert "youtube_podcasts" in standards.distribution_platforms_spec


def test_route_rss_check_success():
    rss_xml = """<?xml version="1.0" encoding="UTF-8"?>
    <rss version="2.0" xmlns:itunes="http://www.itunes.com/dtds/podcast-1.0.dtd">
      <channel>
        <title>API RSS Test Show</title>
        <itunes:explicit>false</itunes:explicit>
        <itunes:category text="Technology"/>
        <itunes:owner><itunes:email>host@example.com</itunes:email></itunes:owner>
        <itunes:image href="https://cdn.example.com/cover.jpg"/>
        <item>
          <title>Ep 1</title>
          <guid>ep-1</guid>
          <enclosure url="https://cdn.example.com/ep1.mp3" type="audio/mpeg" length="12000000"/>
          <itunes:duration>15:00</itunes:duration>
        </item>
      </channel>
    </rss>"""
    response = client.post(
        "/api/v1/podcast/rss-check",
        json={"rss_xml": rss_xml, "artwork_width": 1800, "artwork_height": 1800, "artwork_color_space": "sRGB"},
    )
    assert response.status_code == 200
    data = response.json()
    assert data["is_valid_xml"] is True
    assert data["episode_count"] == 1
    assert data["distribution_eligibility"]["apple_podcasts"] is True


def test_route_rss_check_exception():
    with patch.object(EnterprisePodcastAudioSEOEngine, "audit_rss_feed", side_effect=ValueError("RSS Parse Failure")):
        response = client.post("/api/v1/podcast/rss-check", json={"rss_xml": "<rss version='2.0'></rss>"})
        assert response.status_code == 400
        assert "RSS Parse Failure" in response.json()["detail"]
