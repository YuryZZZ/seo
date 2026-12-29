"""Comprehensive Test Suite for Video SEO, VideoObject Schema & Key Moments Engine (TASK-110).

Covers:
- VideoSeoEngine duration parsing & ISO 8601 formatting
- Platform detection (YouTube, Vimeo, Wistia, TikTok, Self-Hosted, Other)
- Thumbnail validation
- Schema.org VideoObject JSON-LD generation with Clip and SeekToAction key moments
- On-page video SEO diagnostics & Google Video Page Indexing eligibility
- Authoritative standards catalog
- FastAPI router endpoints (POST /audit, POST /generate-schema, POST /parse-duration, GET /standards)
- Edge cases, validation failures (HTTP 400/422), and server errors (HTTP 500)
"""

from __future__ import annotations

from unittest.mock import patch
import pytest
from fastapi.testclient import TestClient

from src.api.main import app
from src.api.schemas import (
    VideoAuditRequest,
    VideoClipItem,
    VideoDurationParseRequest,
    VideoPlatform,
    VideoSchemaRequest,
    VideoSeekToAction,
)
from src.api.video_seo_engine import VideoSeoEngine

client = TestClient(app)
engine = VideoSeoEngine()


# ==============================================================================
# Unit Tests: Duration Parsing & Formatting
# ==============================================================================


def test_parse_duration_iso():
    sec, iso_str, display, valid = engine.parse_duration("PT1M33S")
    assert valid is True
    assert sec == 93
    assert iso_str == "PT1M33S"
    assert display == "1m 33s"

    sec, iso_str, display, valid = engine.parse_duration("PT1H23M45S")
    assert valid is True
    assert sec == 5025
    assert iso_str == "PT1H23M45S"
    assert display == "1h 23m 45s"

    sec, iso_str, display, valid = engine.parse_duration("PT15M")
    assert valid is True
    assert sec == 900
    assert iso_str == "PT15M"
    assert display == "15m"

    sec, iso_str, display, valid = engine.parse_duration("PT45S")
    assert valid is True
    assert sec == 45
    assert iso_str == "PT45S"
    assert display == "45s"

    sec, iso_str, display, valid = engine.parse_duration("PT2H")
    assert valid is True
    assert sec == 7200
    assert iso_str == "PT2H"
    assert display == "2h"


def test_parse_duration_timestamps():
    sec, iso_str, display, valid = engine.parse_duration("05:30")
    assert valid is True
    assert sec == 330
    assert iso_str == "PT5M30S"
    assert display == "5m 30s"

    sec, iso_str, display, valid = engine.parse_duration("1:05:20")
    assert valid is True
    assert sec == 3920
    assert iso_str == "PT1H5M20S"
    assert display == "1h 5m 20s"

    sec, iso_str, display, valid = engine.parse_duration("45")
    assert valid is True
    assert sec == 45
    assert iso_str == "PT45S"
    assert display == "45s"


def test_parse_duration_seconds_text():
    sec, iso_str, display, valid = engine.parse_duration("93s")
    assert valid is True
    assert sec == 93
    assert iso_str == "PT1M33S"

    sec, iso_str, display, valid = engine.parse_duration("120 seconds")
    assert valid is True
    assert sec == 120
    assert iso_str == "PT2M"

    sec, iso_str, display, valid = engine.parse_duration("  3600 sec  ")
    assert valid is True
    assert sec == 3600
    assert iso_str == "PT1H"


def test_parse_duration_invalid_and_edge():
    sec, iso_str, display, valid = engine.parse_duration("")
    assert valid is False
    assert sec == 0
    assert iso_str == "PT0S"
    assert display == "0s"

    sec, iso_str, display, valid = engine.parse_duration("not a duration")
    assert valid is False
    assert sec == 0

    assert engine.format_iso_duration(0) == "PT0S"
    assert engine.format_iso_duration(-10) == "PT0S"
    assert engine.format_human_duration(0) == "0s"
    assert engine.format_human_duration(-5) == "0s"


# ==============================================================================
# Unit Tests: Platform Detection & Thumbnail Validation
# ==============================================================================


def test_detect_platform():
    assert (
        engine.detect_platform(embed_url="https://www.youtube.com/embed/dQw4w9WgXcQ")
        == VideoPlatform.YOUTUBE.value
    )
    assert (
        engine.detect_platform(content_url="https://youtu.be/dQw4w9WgXcQ")
        == VideoPlatform.YOUTUBE.value
    )
    assert (
        engine.detect_platform(embed_url="https://player.vimeo.com/video/123456")
        == VideoPlatform.VIMEO.value
    )
    assert (
        engine.detect_platform(embed_url="https://fast.wistia.net/embed/iframe/abc123")
        == VideoPlatform.WISTIA.value
    )
    assert (
        engine.detect_platform(embed_url="https://www.tiktok.com/@user/video/123456789")
        == VideoPlatform.TIKTOK.value
    )
    assert (
        engine.detect_platform(content_url="https://example.com/media/hero.mp4?token=123")
        == VideoPlatform.SELF_HOSTED.value
    )
    assert (
        engine.detect_platform(content_url="https://example.com/stream/index.m3u8")
        == VideoPlatform.SELF_HOSTED.value
    )
    assert (
        engine.detect_platform(content_url="https://example.com/dash/stream.mpd")
        == VideoPlatform.SELF_HOSTED.value
    )
    assert (
        engine.detect_platform(content_url="https://example.com/generic/stream")
        == VideoPlatform.OTHER.value
    )
    assert engine.detect_platform(None, None) == VideoPlatform.OTHER.value


def test_validate_thumbnail_url():
    assert engine.validate_thumbnail_url("https://example.com/thumb.jpg") is True
    assert engine.validate_thumbnail_url("http://example.com/thumb.webp?w=1280") is True
    assert engine.validate_thumbnail_url("https://example.com/api/image/123") is True
    assert engine.validate_thumbnail_url("https://example.com/thumb.png") is True
    assert engine.validate_thumbnail_url("https://example.com/thumb.avif") is True
    assert engine.validate_thumbnail_url("https://example.com/thumb.gif") is True

    assert engine.validate_thumbnail_url(None) is False
    assert engine.validate_thumbnail_url("") is False
    assert engine.validate_thumbnail_url("ftp://example.com/thumb.jpg") is False
    assert engine.validate_thumbnail_url("https://example.com/file.pdf") is False


# ==============================================================================
# Unit Tests: Schema.org VideoObject Generation
# ==============================================================================


def test_generate_schema_with_clips():
    req = VideoSchemaRequest(
        name="How to Build Modern APIs",
        description="Comprehensive tutorial on building scalable FastAPI microservices.",
        thumbnail_url="https://example.com/images/api-tutorial.jpg",
        upload_date="2026-09-01T10:00:00Z",
        duration="PT12M45S",
        content_url="https://example.com/video/api-tutorial.mp4",
        embed_url="https://example.com/player/123",
        clips=[
            VideoClipItem(name="Introduction", start_offset=0, end_offset=120),
            VideoClipItem(
                name="Project Architecture",
                start_offset=120,
                end_offset=450,
                url="https://example.com/player/123#t=120",
            ),
            VideoClipItem(name="Deployment", start_offset=450, end_offset=765),
        ],
        transcript="Welcome to our comprehensive API tutorial where we explore FastAPI.",
        publisher_name="Acme Tech",
        publisher_logo="https://example.com/logo.png",
    )
    resp = engine.generate_schema(req)

    assert resp.rich_result_eligible is True
    assert resp.key_moments_type == "Clip"
    assert len(resp.validation_issues) == 0
    assert resp.json_ld["@type"] == "VideoObject"
    assert resp.json_ld["name"] == "How to Build Modern APIs"
    assert resp.json_ld["duration"] == "PT12M45S"
    assert len(resp.json_ld["hasPart"]) == 3
    assert resp.json_ld["hasPart"][0]["name"] == "Introduction"
    assert resp.json_ld["hasPart"][0]["url"] == "https://example.com/player/123#t=0"
    assert resp.json_ld["hasPart"][1]["url"] == "https://example.com/player/123#t=120"
    assert resp.json_ld["publisher"]["name"] == "Acme Tech"
    assert resp.json_ld["publisher"]["logo"]["url"] == "https://example.com/logo.png"
    assert '<script type="application/ld+json">' in resp.script_tag


def test_generate_schema_with_seek_to_action():
    req = VideoSchemaRequest(
        name="Keynote Presentation",
        description="Annual developer conference keynote.",
        thumbnail_url="https://example.com/keynote.png",
        upload_date="2026-08-15",
        duration="3600",
        embed_url="https://example.com/watch/keynote",
        seek_to_action=VideoSeekToAction(
            target_url_template="https://example.com/watch/keynote?t={seek_to_second_number}"
        ),
    )
    resp = engine.generate_schema(req)

    assert resp.rich_result_eligible is True
    assert resp.key_moments_type == "SeekToAction"
    assert resp.json_ld["duration"] == "PT1H"
    assert (
        resp.json_ld["potentialAction"]["target"]
        == "https://example.com/watch/keynote?t={seek_to_second_number}"
    )
    assert (
        resp.json_ld["potentialAction"]["startOffset-input"]
        == "required name=seek_to_second_number"
    )


def test_generate_schema_live_broadcast_and_options():
    req = VideoSchemaRequest(
        name="Live Product Launch",
        description="Broadcasting live from the launch venue.",
        thumbnail_url="https://example.com/live.jpg",
        upload_date="2026-09-07T12:00:00Z",
        content_url="https://example.com/live.m3u8",
        is_live_broadcast=True,
        is_family_friendly=False,
        expires="2026-09-10T00:00:00Z",
    )
    resp = engine.generate_schema(req)

    assert resp.rich_result_eligible is True
    assert resp.key_moments_type == "None"
    assert resp.json_ld["publication"]["@type"] == "BroadcastEvent"
    assert resp.json_ld["publication"]["isLiveBroadcast"] is True
    assert resp.json_ld["isFamilyFriendly"] is False
    assert resp.json_ld["expires"] == "2026-09-10T00:00:00Z"


def test_generate_schema_validation_errors():
    # Missing all mandatory properties
    req = VideoSchemaRequest(
        name="   ",
        description="   ",
        thumbnail_url="invalid_thumb",
        upload_date="invalid_date",
        duration="invalid_dur_xyz",
        seek_to_action=VideoSeekToAction(
            target_url_template="https://example.com/watch?param=no_placeholder"
        ),
    )
    resp = engine.generate_schema(req)

    assert resp.rich_result_eligible is False
    assert any("name" in err for err in resp.validation_issues)
    assert any("description" in err for err in resp.validation_issues)
    assert any("thumbnailUrl" in err for err in resp.validation_issues)
    assert any("uploadDate" in err for err in resp.validation_issues)
    assert any("contentUrl" in err for err in resp.validation_issues)
    assert any("duration" in err for err in resp.validation_issues)
    assert any("{seek_to_second_number}" in err for err in resp.validation_issues)


def test_generate_schema_clip_validation_and_overlap():
    req = VideoSchemaRequest(
        name="Tutorial with overlapping and inverted clips",
        description="Testing clip validation rules.",
        thumbnail_url="https://example.com/thumb.jpg",
        upload_date="2026-09-01",
        content_url="https://example.com/video.mp4",
        clips=[
            VideoClipItem(name="Inverted Clip", start_offset=100, end_offset=50),
            VideoClipItem(name="Overlapping Clip", start_offset=40, end_offset=120),
        ],
    )
    resp = engine.generate_schema(req)
    assert resp.rich_result_eligible is False
    assert any("end_offset (50) <= start_offset (100)" in err for err in resp.validation_issues)
    assert any("overlaps with previous clip" in rec for rec in resp.recommendations)


# ==============================================================================
# Unit Tests: Video SEO Audit & Indexing Diagnostic
# ==============================================================================


def test_audit_video_optimal():
    req = VideoAuditRequest(
        page_url="https://example.com/watch/api-mastery",
        video_title="Mastering FastAPI & Python Microservices",
        video_description="Comprehensive video guide with code examples.",
        duration_seconds=900,
        thumbnail_url="https://example.com/thumbs/mastery.jpg",
        player_width=1280,
        player_height=720,
        is_primary_content=True,
        has_schema=True,
        has_transcript=True,
        has_captions=True,
        embed_url="https://www.youtube.com/embed/xyz123",
        clips=[
            VideoClipItem(name="Part 1", start_offset=0, end_offset=300),
            VideoClipItem(name="Part 2", start_offset=300, end_offset=600),
            VideoClipItem(name="Part 3", start_offset=600, end_offset=900),
        ],
    )
    resp = engine.audit_video(req)

    assert resp.platform == VideoPlatform.YOUTUBE.value
    assert resp.primary_content_eligible is True
    assert resp.player_dimensions_valid is True
    assert resp.thumbnail_valid is True
    assert resp.rich_result_eligible is True
    assert resp.key_moments_count == 3
    assert resp.video_seo_score >= 85.0
    assert resp.risk_band == "OPTIMAL"
    assert len(resp.issues) == 0


def test_audit_video_penalties_and_critical():
    req = VideoAuditRequest(
        page_url="https://example.com/blog/article-with-tiny-video",
        video_title="Supplementary Snippet",
        video_description="Small background video",
        duration_seconds=0,
        thumbnail_url="invalid_thumb_url",
        player_width=150,
        player_height=100,  # Below 256x144
        is_primary_content=False,  # Fails primary requirement
        has_schema=False,
        has_transcript=False,
        has_captions=False,
        embed_url=None,
        content_url=None,
    )
    resp = engine.audit_video(req)

    assert resp.primary_content_eligible is False
    assert resp.player_dimensions_valid is False
    assert resp.thumbnail_valid is False
    assert resp.rich_result_eligible is False
    assert resp.video_seo_score < 50.0
    assert resp.risk_band == "CRITICAL"
    assert len(resp.issues) >= 4


def test_audit_video_bands_and_recommendations():
    # Long video without clips triggers recommendation
    req = VideoAuditRequest(
        page_url="https://example.com/watch/long-movie",
        video_title="Documentary on Search Engines",
        duration_seconds=1200,
        thumbnail_url="https://example.com/doc.webp",
        player_width=640,
        player_height=360,
        is_primary_content=True,
        has_schema=True,
        has_transcript=False,
        has_captions=False,
        embed_url="https://player.vimeo.com/video/987654",
    )
    resp = engine.audit_video(req)

    assert resp.platform == VideoPlatform.VIMEO.value
    assert resp.primary_content_eligible is True
    assert resp.risk_band in ["ACCEPTABLE", "OPTIMAL", "DEGRADED"]
    assert any("Key Moments" in rec for rec in resp.recommendations)

    # Missing player width and height
    req_no_dim = VideoAuditRequest(
        page_url="https://example.com/watch/responsive-video",
        video_title="Responsive Stream",
        duration_seconds=180,
        thumbnail_url="https://example.com/stream.jpg",
        is_primary_content=True,
        has_schema=True,
        has_transcript=True,
        has_captions=True,
        content_url="https://example.com/media/stream.mp4",
    )
    resp_no_dim = engine.audit_video(req_no_dim)
    assert resp_no_dim.platform == VideoPlatform.SELF_HOSTED.value
    assert any("player width and height" in rec for rec in resp_no_dim.recommendations)


def test_get_standards():
    standards = engine.get_standards()
    assert "video_page_indexing" in standards.google_requirements
    assert "Clip" in standards.key_moments_guidelines["strategies"]
    assert len(standards.video_sitemap_rules) > 0
    assert len(standards.best_practices) > 0


# ==============================================================================
# Integration Tests: FastAPI Endpoints
# ==============================================================================


def test_endpoint_parse_duration():
    payload = {"input_duration": "PT5M42S"}
    response = client.post("/api/v1/video-seo/parse-duration", json=payload)
    assert response.status_code == 200
    data = response.json()
    assert data["seconds"] == 342
    assert data["iso_8601"] == "PT5M42S"
    assert data["formatted"] == "5m 42s"
    assert data["is_valid"] is True


def test_endpoint_parse_duration_invalid_string():
    payload = {"input_duration": "completely_invalid"}
    response = client.post("/api/v1/video-seo/parse-duration", json=payload)
    assert response.status_code == 200
    data = response.json()
    assert data["is_valid"] is False
    assert data["seconds"] == 0


def test_endpoint_parse_duration_empty_validation():
    payload = {"input_duration": "   "}
    response = client.post("/api/v1/video-seo/parse-duration", json=payload)
    assert response.status_code == 400
    assert "cannot be empty" in response.json()["detail"]


def test_endpoint_generate_schema_success():
    payload = {
        "name": "Kubernetes Cluster Architecture",
        "description": "Deep dive into control plane components and worker nodes.",
        "thumbnail_url": "https://example.com/k8s-thumb.jpg",
        "upload_date": "2026-09-05",
        "duration": "PT45M",
        "content_url": "https://example.com/k8s.mp4",
        "clips": [
            {"name": "Control Plane", "start_offset": 0, "end_offset": 600},
            {"name": "Worker Nodes", "start_offset": 600, "end_offset": 1800},
            {"name": "Networking", "start_offset": 1800, "end_offset": 2700},
        ],
    }
    response = client.post("/api/v1/video-seo/generate-schema", json=payload)
    assert response.status_code == 200
    data = response.json()
    assert data["rich_result_eligible"] is True
    assert data["key_moments_type"] == "Clip"
    assert data["json_ld"]["name"] == "Kubernetes Cluster Architecture"


def test_endpoint_generate_schema_validation_empty_fields():
    # Empty name
    payload = {
        "name": "   ",
        "description": "Valid description",
        "thumbnail_url": "https://example.com/thumb.jpg",
        "upload_date": "2026-09-01",
    }
    response = client.post("/api/v1/video-seo/generate-schema", json=payload)
    assert response.status_code == 400
    assert "name cannot be empty" in response.json()["detail"]

    # Empty description
    payload["name"] = "Valid Name"
    payload["description"] = "  "
    response = client.post("/api/v1/video-seo/generate-schema", json=payload)
    assert response.status_code == 400
    assert "description cannot be empty" in response.json()["detail"]

    # Empty thumbnail
    payload["description"] = "Valid description"
    payload["thumbnail_url"] = "  "
    response = client.post("/api/v1/video-seo/generate-schema", json=payload)
    assert response.status_code == 400
    assert "thumbnail_url cannot be empty" in response.json()["detail"]

    # Empty upload date
    payload["thumbnail_url"] = "https://example.com/thumb.jpg"
    payload["upload_date"] = "  "
    response = client.post("/api/v1/video-seo/generate-schema", json=payload)
    assert response.status_code == 400
    assert "upload_date cannot be empty" in response.json()["detail"]


def test_endpoint_audit_video_success():
    payload = {
        "page_url": "https://example.com/tech-talk",
        "video_title": "AI in 2026",
        "video_description": "Tech talk on LLM agents",
        "duration_seconds": 1800,
        "thumbnail_url": "https://example.com/thumb.png",
        "player_width": 1920,
        "player_height": 1080,
        "is_primary_content": True,
        "has_schema": True,
        "has_transcript": True,
        "has_captions": True,
        "embed_url": "https://www.youtube.com/embed/agentic2026",
    }
    response = client.post("/api/v1/video-seo/audit", json=payload)
    assert response.status_code == 200
    data = response.json()
    assert data["page_url"] == "https://example.com/tech-talk"
    assert data["platform"] == VideoPlatform.YOUTUBE.value
    assert data["video_seo_score"] >= 90.0
    assert data["risk_band"] == "OPTIMAL"


def test_endpoint_audit_video_empty_validation():
    # Empty page_url
    payload = {"page_url": "  ", "video_title": "Some Video"}
    response = client.post("/api/v1/video-seo/audit", json=payload)
    assert response.status_code == 400
    assert "page_url cannot be empty" in response.json()["detail"]

    # Empty video_title
    payload = {"page_url": "https://example.com/video", "video_title": "  "}
    response = client.post("/api/v1/video-seo/audit", json=payload)
    assert response.status_code == 400
    assert "video_title cannot be empty" in response.json()["detail"]


def test_endpoint_get_standards():
    response = client.get("/api/v1/video-seo/standards")
    assert response.status_code == 200
    data = response.json()
    assert "video_page_indexing" in data["google_requirements"]
    assert "strategies" in data["key_moments_guidelines"]


def test_audit_video_acceptable_and_degraded_bands():
    # Score in ACCEPTABLE band (70.0 - 84.9)
    # Start at 100, missing schema (-15), missing player dim (-5) -> 80.0
    req_acceptable = VideoAuditRequest(
        page_url="https://example.com/acceptable-video",
        video_title="Acceptable Quality Video",
        duration_seconds=120,
        thumbnail_url="https://example.com/thumb.jpg",
        is_primary_content=True,
        has_schema=False,
        has_transcript=True,
        has_captions=True,
        content_url="https://example.com/media.mp4",
    )
    resp_acc = engine.audit_video(req_acceptable)
    assert resp_acc.video_seo_score == 80.0
    assert resp_acc.risk_band == "ACCEPTABLE"

    # Score in DEGRADED band (50.0 - 69.9)
    # Start at 100, missing schema (-15), missing transcript/captions (-10), missing player dim (-5), missing duration (-5) -> 65.0
    req_degraded = VideoAuditRequest(
        page_url="https://example.com/degraded-video",
        video_title="Degraded Quality Video",
        thumbnail_url="https://example.com/thumb.jpg",
        is_primary_content=True,
        has_schema=False,
        has_transcript=False,
        has_captions=False,
        embed_url="https://www.youtube.com/embed/test",
    )
    resp_deg = engine.audit_video(req_degraded)
    assert resp_deg.video_seo_score == 65.0
    assert resp_deg.risk_band == "DEGRADED"


def test_generate_schema_publisher_without_logo_and_empty_fields():
    req = VideoSchemaRequest(
        name="Tech Talk",
        description="Engineering discussion",
        thumbnail_url="",
        upload_date="",
        publisher_name="Solo Creator",
        content_url="https://example.com/talk.mp4",
    )
    resp = engine.generate_schema(req)
    assert resp.rich_result_eligible is False
    assert any("thumbnailUrl" in err for err in resp.validation_issues)
    assert any("uploadDate" in err for err in resp.validation_issues)
    assert resp.json_ld["publisher"]["name"] == "Solo Creator"
    assert "logo" not in resp.json_ld["publisher"]


# ==============================================================================
# Error Handling: 500 Server Errors
# ==============================================================================


def test_endpoint_audit_video_500():
    from src.api.routes import video_seo as video_seo_module

    with patch.object(
        video_seo_module.engine, "audit_video", side_effect=RuntimeError("Database failure")
    ):
        payload = {"page_url": "https://example.com", "video_title": "Title"}
        response = client.post("/api/v1/video-seo/audit", json=payload)
        assert response.status_code == 500
        assert "Video SEO audit failed" in response.json()["detail"]


def test_endpoint_generate_schema_500():
    from src.api.routes import video_seo as video_seo_module

    with patch.object(
        video_seo_module.engine,
        "generate_schema",
        side_effect=RuntimeError("JSON encoding crash"),
    ):
        payload = {
            "name": "Title",
            "description": "Desc",
            "thumbnail_url": "https://example.com/img.jpg",
            "upload_date": "2026-09-01",
        }
        response = client.post("/api/v1/video-seo/generate-schema", json=payload)
        assert response.status_code == 500
        assert "VideoObject schema generation failed" in response.json()["detail"]


def test_endpoint_parse_duration_500():
    from src.api.routes import video_seo as video_seo_module

    with patch.object(
        video_seo_module.engine,
        "parse_duration_request",
        side_effect=RuntimeError("Regex crash"),
    ):
        payload = {"input_duration": "PT10M"}
        response = client.post("/api/v1/video-seo/parse-duration", json=payload)
        assert response.status_code == 500
        assert "Duration parsing failed" in response.json()["detail"]


def test_endpoint_get_standards_500():
    from src.api.routes import video_seo as video_seo_module

    with patch.object(
        video_seo_module.engine,
        "get_standards",
        side_effect=RuntimeError("Catalog lookup crash"),
    ):
        response = client.get("/api/v1/video-seo/standards")
        assert response.status_code == 500
        assert "Failed to retrieve video SEO standards" in response.json()["detail"]

