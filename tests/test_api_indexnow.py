"""
Unit and Integration Tests for IndexNow Real-Time Search Engine Push Notification Dispatcher Engine (TASK-089).
"""

from unittest.mock import patch
import pytest
from fastapi.testclient import TestClient

from src.api.indexnow_engine import IndexNowEngine
from src.api.main import app
from src.api.schemas import (
    IndexNowSubmissionRequest,
    IndexNowTargetEngine,
)

client = TestClient(app)


# ==============================================================================
# 1. Unit Tests for IndexNowEngine
# ==============================================================================

class TestIndexNowEngineUnit:
    """Unit test suite for IndexNowEngine protocol implementation and validation."""

    def test_normalize_host(self):
        """Test normalization of hostnames across protocols, slashes, and paths."""
        assert IndexNowEngine.normalize_host("https://example.com/") == "example.com"
        assert IndexNowEngine.normalize_host("HTTP://WWW.EXAMPLE.COM/blog/post") == "www.example.com"
        assert IndexNowEngine.normalize_host("sub.domain.org:8080/path?query=1") == "sub.domain.org:8080"
        assert IndexNowEngine.normalize_host("   MySite.co.uk   ") == "mysite.co.uk"
        assert IndexNowEngine.normalize_host("") == ""

    def test_validate_host(self):
        """Test RFC host validation."""
        assert IndexNowEngine.validate_host("example.com") is True
        assert IndexNowEngine.validate_host("blog.example.co.uk") is True
        assert IndexNowEngine.validate_host("localhost") is True
        assert IndexNowEngine.validate_host("https://example.com") is True

        # Invalid hosts
        assert IndexNowEngine.validate_host("-badhost.com") is False
        assert IndexNowEngine.validate_host("invalid host with spaces.com") is False
        assert IndexNowEngine.validate_host("") is False
        assert IndexNowEngine.validate_host("a" * 260 + ".com") is False

    def test_validate_key_format(self):
        """Test key format validation (8-128 hex or alphanumeric characters)."""
        assert IndexNowEngine.validate_key_format("abcdef1234567890") is True
        assert IndexNowEngine.validate_key_format("my-custom_key123") is True
        assert IndexNowEngine.validate_key_format("a" * 8) is True
        assert IndexNowEngine.validate_key_format("b" * 128) is True

        # Invalid keys
        assert IndexNowEngine.validate_key_format("short") is False  # < 8 chars
        assert IndexNowEngine.validate_key_format("c" * 129) is False  # > 128 chars
        assert IndexNowEngine.validate_key_format("invalid@key#value") is False  # special chars
        assert IndexNowEngine.validate_key_format("") is False
        assert IndexNowEngine.validate_key_format(None) is False  # type: ignore

    def test_generate_key(self):
        """Test cryptographically secure key generation."""
        key_32 = IndexNowEngine.generate_key(32)
        assert len(key_32) == 32
        assert IndexNowEngine.validate_key_format(key_32) is True

        key_64 = IndexNowEngine.generate_key(64)
        assert len(key_64) == 64
        assert IndexNowEngine.validate_key_format(key_64) is True

        # Clamping
        key_clamped_low = IndexNowEngine.generate_key(4)
        assert len(key_clamped_low) == 8

        key_clamped_high = IndexNowEngine.generate_key(200)
        assert len(key_clamped_high) == 128

    def test_generate_verification_artifacts(self):
        """Test generation of key and verification file hosting instructions."""
        resp = IndexNowEngine.generate_verification_artifacts("example.com", key_length=32)
        assert resp.host == "example.com"
        assert len(resp.key) == 32
        assert resp.filename == f"{resp.key}.txt"
        assert resp.verification_url == f"https://example.com/{resp.key}.txt"
        assert resp.file_content == resp.key
        assert "Create a UTF-8 plain text file" in resp.instructions

        # Invalid host should raise ValueError
        with pytest.raises(ValueError, match="Invalid host domain format"):
            IndexNowEngine.generate_verification_artifacts("invalid domain with spaces")

    def test_validate_url_against_host(self):
        """Test URL affinity validation against host."""
        assert IndexNowEngine.validate_url_against_host("https://example.com/post-1", "example.com") is True
        assert IndexNowEngine.validate_url_against_host("http://blog.example.com/page", "example.com") is True
        assert IndexNowEngine.validate_url_against_host("https://example.com:443/test", "example.com") is True

        # Mismatched or invalid
        assert IndexNowEngine.validate_url_against_host("https://otherdomain.com/post-1", "example.com") is False
        assert IndexNowEngine.validate_url_against_host("ftp://example.com/file", "example.com") is False
        assert IndexNowEngine.validate_url_against_host("not-a-url", "example.com") is False
        assert IndexNowEngine.validate_url_against_host("", "example.com") is False

    def test_validate_urls(self):
        """Test URL batch filtering and deduplication."""
        urls = [
            "https://example.com/p1",
            "https://example.com/p1",  # duplicate
            "https://example.com/p2",
            "https://foreign.com/bad",
            "",
            "not-a-url",
        ]
        valid, invalid = IndexNowEngine.validate_urls("example.com", urls)
        assert valid == ["https://example.com/p1", "https://example.com/p2"]
        assert "https://foreign.com/bad" in invalid
        assert "not-a-url" in invalid

    def test_build_payload(self):
        """Test IndexNow JSON payload assembly."""
        payload = IndexNowEngine.build_payload(
            host="example.com",
            key="key12345678",
            url_list=["https://example.com/p1", "https://example.com/p2"],
        )
        assert payload["host"] == "example.com"
        assert payload["key"] == "key12345678"
        assert len(payload["urlList"]) == 2
        assert "keyLocation" not in payload

        # With custom keyLocation
        payload_custom = IndexNowEngine.build_payload(
            host="example.com",
            key="key12345678",
            url_list=["https://example.com/p1"],
            key_location="https://cdn.example.com/keys/key12345678.txt",
        )
        assert payload_custom["keyLocation"] == "https://cdn.example.com/keys/key12345678.txt"

    def test_mask_key(self):
        """Test API key masking for response transparency."""
        assert IndexNowEngine.mask_key("1234567890abcdef") == "1234...cdef"
        assert IndexNowEngine.mask_key("short") == "***"
        assert IndexNowEngine.mask_key("") == "***"

    def test_get_target_endpoints(self):
        """Test resolution of participating search engine endpoints."""
        all_eps = IndexNowEngine.get_target_endpoints(IndexNowTargetEngine.ALL)
        assert len(all_eps) == 5
        assert "indexnow" in all_eps
        assert "bing" in all_eps
        assert "yandex" in all_eps
        assert "naver" in all_eps
        assert "seznam" in all_eps

        bing_ep = IndexNowEngine.get_target_endpoints(IndexNowTargetEngine.BING)
        assert len(bing_ep) == 1
        assert "bing" in bing_ep

        # Unknown engine fallback
        fallback_ep = IndexNowEngine.get_target_endpoints("unknown_engine")  # type: ignore
        assert fallback_ep == {"indexnow": IndexNowEngine.ENDPOINTS["indexnow"]}

        # Test fallback for arbitrary or unmapped target
        fallback_ep = IndexNowEngine.get_target_endpoints("unknown_search_engine")  # type: ignore
        assert "indexnow" in fallback_ep

    def test_interpret_status_code(self):
        """Test status code guide interpretation."""
        success_200, msg_200 = IndexNowEngine.interpret_status_code(200)
        assert success_200 is True
        assert "submitted successfully" in msg_200

        success_202, msg_202 = IndexNowEngine.interpret_status_code(202)
        assert success_202 is True
        assert "Accepted" in msg_202

        success_400, msg_400 = IndexNowEngine.interpret_status_code(400)
        assert success_400 is False
        assert "Bad Request" in msg_400

        success_403, msg_403 = IndexNowEngine.interpret_status_code(403)
        assert success_403 is False
        assert "Forbidden" in msg_403

        success_422, msg_422 = IndexNowEngine.interpret_status_code(422)
        assert success_422 is False
        assert "Unprocessable Entity" in msg_422

        success_429, msg_429 = IndexNowEngine.interpret_status_code(429)
        assert success_429 is False
        assert "Too Many Requests" in msg_429

        success_503, msg_503 = IndexNowEngine.interpret_status_code(503)
        assert success_503 is False
        assert "Unexpected response status code" in msg_503

    def test_submit_dry_run_all_endpoints(self):
        """Test dry-run simulation of IndexNow push notification across all endpoints."""
        req = IndexNowSubmissionRequest(
            host="example.com",
            key="a1b2c3d4e5f6g7h8",
            url_list=[
                "https://example.com/new-article",
                "https://example.com/updated-guide",
            ],
            target_engine=IndexNowTargetEngine.ALL,
            dry_run=True,
        )
        resp = IndexNowEngine.submit(req)
        assert resp.host == "example.com"
        assert resp.total_urls_submitted == 2
        assert resp.dry_run is True
        assert resp.all_succeeded is True
        assert len(resp.results) == 5
        assert all("[DRY RUN SIMULATION]" in r.message for r in resp.results)
        assert resp.key_used == "a1b2...g7h8"

    def test_submit_single_engine(self):
        """Test targeting a specific search engine (Bing)."""
        req = IndexNowSubmissionRequest(
            host="example.com",
            key="a1b2c3d4e5f6g7h8",
            url_list=["https://example.com/page"],
            target_engine=IndexNowTargetEngine.BING,
            dry_run=False,
        )
        resp = IndexNowEngine.submit(req)
        assert len(resp.results) == 1
        assert resp.results[0].engine == "bing"
        assert resp.results[0].status_code == 200
        assert resp.results[0].success is True

    def test_submit_validation_errors(self):
        """Test validation error exceptions during submit."""
        # Invalid host
        with pytest.raises(ValueError, match="Invalid host domain format"):
            IndexNowEngine.submit(
                IndexNowSubmissionRequest(
                    host="bad domain",
                    key="a1b2c3d4e5f6g7h8",
                    url_list=["https://example.com/p"],
                )
            )

        # Invalid key
        with pytest.raises(ValueError, match="Invalid key format"):
            IndexNowEngine.submit(
                IndexNowSubmissionRequest(
                    host="example.com",
                    key="invalid@key#chars",
                    url_list=["https://example.com/p"],
                )
            )

        # Domain mismatch in URLs
        with pytest.raises(ValueError, match="invalid or domain-mismatched"):
            IndexNowEngine.submit(
                IndexNowSubmissionRequest(
                    host="example.com",
                    key="a1b2c3d4e5f6g7h8",
                    url_list=["https://other-domain.com/unauthorized-push"],
                )
            )

        # Empty url_list bypassed to engine
        with pytest.raises(ValueError, match="URL list cannot be empty"):
            empty_req = IndexNowSubmissionRequest.model_construct(
                host="example.com",
                key="a1b2c3d4e5f6g7h8",
                url_list=[],
                target_engine=IndexNowTargetEngine.ALL,
                dry_run=False,
            )
            IndexNowEngine.submit(empty_req)

        # Oversized batch bypassed to engine
        with pytest.raises(ValueError, match="exceeds maximum allowed limit"):
            huge_req = IndexNowSubmissionRequest.model_construct(
                host="example.com",
                key="a1b2c3d4e5f6g7h8",
                url_list=["https://example.com/p"] * 10005,
                target_engine=IndexNowTargetEngine.ALL,
                dry_run=False,
            )
            IndexNowEngine.submit(huge_req)

    def test_get_specifications(self):
        """Test retrieval of official IndexNow specifications."""
        specs = IndexNowEngine.get_specifications()
        assert specs.spec_version == "1.0"
        assert specs.max_urls_per_batch == 10000
        assert len(specs.endpoints) == 5
        assert 200 in specs.status_codes_guide
        assert 429 in specs.status_codes_guide


# ==============================================================================
# 2. REST API Integration Tests
# ==============================================================================

class TestIndexNowApiIntegration:
    """REST API endpoint test suite for /api/v1/indexnow."""

    def test_get_endpoints_route(self):
        """Test GET /api/v1/indexnow/endpoints returns 200 and schema data."""
        response = client.get("/api/v1/indexnow/endpoints")
        assert response.status_code == 200
        data = response.json()
        assert data["spec_version"] == "1.0"
        assert "endpoints" in data
        assert "bing" in data["endpoints"]
        assert data["max_urls_per_batch"] == 10000

    def test_generate_key_route_success(self):
        """Test POST /api/v1/indexnow/generate-key with valid host returns 200."""
        payload = {"host": "example.com", "key_length": 32}
        response = client.post("/api/v1/indexnow/generate-key", json=payload)
        assert response.status_code == 200
        data = response.json()
        assert data["host"] == "example.com"
        assert len(data["key"]) == 32
        assert data["filename"] == f"{data['key']}.txt"
        assert f"https://example.com/{data['key']}.txt" == data["verification_url"]

    def test_generate_key_route_invalid_host(self):
        """Test POST /api/v1/indexnow/generate-key with invalid host returns 400."""
        payload = {"host": "not a valid host"}
        response = client.post("/api/v1/indexnow/generate-key", json=payload)
        assert response.status_code == 400
        assert "Invalid host domain format" in response.json()["detail"]

    def test_generate_key_route_validation_error(self):
        """Test POST /api/v1/indexnow/generate-key with invalid key_length returns 422."""
        payload = {"host": "example.com", "key_length": 4}  # ge=8 constraint violation
        response = client.post("/api/v1/indexnow/generate-key", json=payload)
        assert response.status_code == 422

    def test_submit_route_success(self):
        """Test POST /api/v1/indexnow/submit returns 200 and dispatches notifications."""
        payload = {
            "host": "example.com",
            "key": "a1b2c3d4e5f6g7h8",
            "url_list": [
                "https://example.com/page-1",
                "https://example.com/page-2",
            ],
            "target_engine": "all",
            "dry_run": True,
        }
        response = client.post("/api/v1/indexnow/submit", json=payload)
        assert response.status_code == 200
        data = response.json()
        assert data["host"] == "example.com"
        assert data["total_urls_submitted"] == 2
        assert data["dry_run"] is True
        assert data["all_succeeded"] is True
        assert len(data["results"]) == 5

    def test_submit_route_domain_mismatch_error(self):
        """Test POST /api/v1/indexnow/submit with foreign URLs returns 400 Bad Request."""
        payload = {
            "host": "example.com",
            "key": "a1b2c3d4e5f6g7h8",
            "url_list": ["https://malicious-hijack.org/phishing"],
        }
        response = client.post("/api/v1/indexnow/submit", json=payload)
        assert response.status_code == 400
        assert "domain-mismatched" in response.json()["detail"]

    def test_submit_route_validation_error(self):
        """Test POST /api/v1/indexnow/submit with short key returns 422."""
        payload = {
            "host": "example.com",
            "key": "short",  # min_length=8 violation
            "url_list": ["https://example.com/page"],
        }
        response = client.post("/api/v1/indexnow/submit", json=payload)
        assert response.status_code == 422

    def test_submit_route_exception_handling(self):
        """Test POST /api/v1/indexnow/submit gracefully handles unexpected engine exceptions with 500."""
        with patch.object(IndexNowEngine, "submit", side_effect=RuntimeError("Simulated socket timeout")):
            payload = {
                "host": "example.com",
                "key": "a1b2c3d4e5f6g7h8",
                "url_list": ["https://example.com/page"],
            }
            response = client.post("/api/v1/indexnow/submit", json=payload)
            assert response.status_code == 500
            assert "Failed to submit to IndexNow" in response.json()["detail"]

    def test_generate_key_route_exception_handling(self):
        """Test POST /api/v1/indexnow/generate-key handles unexpected exceptions with 500."""
        with patch.object(IndexNowEngine, "generate_verification_artifacts", side_effect=RuntimeError("OS entropy failure")):
            payload = {"host": "example.com"}
            response = client.post("/api/v1/indexnow/generate-key", json=payload)
            assert response.status_code == 500
            assert "Failed to generate IndexNow key" in response.json()["detail"]

    def test_get_endpoints_route_exception_handling(self):
        """Test GET /api/v1/indexnow/endpoints handles unexpected exceptions with 500."""
        with patch.object(IndexNowEngine, "get_specifications", side_effect=RuntimeError("Metadata catalog error")):
            response = client.get("/api/v1/indexnow/endpoints")
            assert response.status_code == 500
            assert "Failed to retrieve IndexNow specifications" in response.json()["detail"]
