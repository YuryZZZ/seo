"""Tests for UTC deprecation cleanup and local Costs & Contracts preload/blueprint API (TASK-149).

Runs strictly offline/locally without GCP, external databases, network calls, or paid APIs.
"""

from __future__ import annotations

import json
import warnings
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import patch

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from src.analytics.reporter import AnalyticsReporter, ReportConfig
from src.api.exceptions import NotFoundError, SEOAPIException, register_exception_handlers
from src.api.main import app as api_app
from src.api.routes import local_preload as local_preload_routes
from src.full_scale_cost_contracts import FullScaleCostContractsBuilder
from src.main import app as cli_serve_app


@pytest.fixture(autouse=True)
def _isolate_local_env(monkeypatch: pytest.MonkeyPatch) -> None:
    """Keep tests strictly local and independent of ambient cloud env vars."""
    for var in ("GOOGLE_CLOUD_PROJECT", "PROJECT_ID", "DATABASE_URL"):
        monkeypatch.delenv(var, raising=False)


def _assert_utc_iso_timestamp(ts: str) -> None:
    assert isinstance(ts, str) and ts.strip()
    parsed = datetime.fromisoformat(ts)
    assert parsed.tzinfo is not None, f"Expected timezone-aware timestamp, got: {ts!r}"
    assert parsed.utcoffset() == timezone.utc.utcoffset(parsed)


class TestUTCDeprecationCleanup:
    """Verify zero DeprecationWarning and timezone-aware UTC ISO timestamps."""

    def test_exception_handler_returns_utc_aware_timestamp_with_zero_deprecation_warnings(self) -> None:
        mini_app = FastAPI()
        register_exception_handlers(mini_app)

        @mini_app.get("/boom")
        async def boom() -> None:
            raise SEOAPIException(status_code=418, detail="Teapot error", error_code="ERR_TEAPOT")

        with warnings.catch_warnings(record=True) as caught:
            warnings.simplefilter("always", DeprecationWarning)
            with TestClient(mini_app) as client:
                resp = client.get("/boom")

        assert resp.status_code == 418
        body = resp.json()
        assert body["error_code"] == "ERR_TEAPOT"
        assert body["message"] == "Teapot error"
        _assert_utc_iso_timestamp(body["timestamp"])

        dep_warnings = [w for w in caught if issubclass(w.category, DeprecationWarning)]
        assert dep_warnings == [], f"Unexpected DeprecationWarnings: {[str(w.message) for w in dep_warnings]}"

    @pytest.mark.parametrize("target_app", [api_app, cli_serve_app])
    def test_registered_apps_not_found_exception_emits_utc_timestamp_without_warning(
        self, target_app: FastAPI
    ) -> None:
        with warnings.catch_warnings(record=True) as caught:
            warnings.simplefilter("always", DeprecationWarning)
            with TestClient(target_app) as client:
                resp = client.get("/api/v1/agents/nonexistent-agent-id")

        assert resp.status_code == 404
        body = resp.json()
        assert body["error_code"] == "ERR_NOT_FOUND"
        _assert_utc_iso_timestamp(body["timestamp"])

        utc_warnings = [
            w
            for w in caught
            if issubclass(w.category, DeprecationWarning) and "utcnow" in str(w.message).lower()
        ]
        assert utc_warnings == [], f"Unexpected utcnow DeprecationWarnings: {[str(w.message) for w in utc_warnings]}"

    def test_analytics_reporter_timestamps_are_utc_aware_with_zero_deprecation_warnings(self) -> None:
        reporter = AnalyticsReporter(ReportConfig(property_id=""))
        ga4_data = {
            "url": "https://example.com/contracts",
            "pageviews": 700,
            "bounce_rate": 0.38,
            "average_engagement_time_sec": 110.0,
        }
        gsc_data = {
            "clicks": 75,
            "impressions": 1500,
            "ctr": 0.05,
            "position": 4.5,
        }
        baseline = {"clicks": 120, "pageviews": 1000}

        with warnings.catch_warnings(record=True) as caught:
            warnings.simplefilter("always", DeprecationWarning)
            merged = reporter.merge_ga4_and_gsc(ga4_data, gsc_data)
            anomalies = reporter.detect_traffic_anomalies(merged, baseline)

        _assert_utc_iso_timestamp(merged["merged_at"])
        _assert_utc_iso_timestamp(anomalies["checked_at"])
        assert anomalies["anomaly_detected"] is True

        dep_warnings = [w for w in caught if issubclass(w.category, DeprecationWarning)]
        assert dep_warnings == [], f"Unexpected DeprecationWarnings: {[str(w.message) for w in dep_warnings]}"

    def test_analytics_endpoint_emits_zero_utcnow_warnings(self) -> None:
        with warnings.catch_warnings(record=True) as caught:
            warnings.simplefilter("always", DeprecationWarning)
            with TestClient(api_app) as client:
                resp = client.get("/api/v1/analytics", params={"url": "https://example.com/pricing"})

        assert resp.status_code == 200
        data = resp.json()
        _assert_utc_iso_timestamp(data["metrics"]["merged_at"])
        _assert_utc_iso_timestamp(data["anomalies"]["checked_at"])

        utc_warnings = [
            w
            for w in caught
            if issubclass(w.category, DeprecationWarning) and "utcnow" in str(w.message).lower()
        ]
        assert utc_warnings == [], f"Unexpected utcnow DeprecationWarnings: {[str(w.message) for w in utc_warnings]}"

    def test_not_found_exception_class_compatibility(self) -> None:
        exc = NotFoundError("Missing item")
        assert exc.status_code == 404
        assert exc.error_code == "ERR_NOT_FOUND"
        assert exc.detail == "Missing item"


class TestLocalPreloadCostsContractsEndpoints:
    """Verify GET /api/v1/local/preload/costs-contracts on both FastAPI apps."""

    @pytest.mark.parametrize("target_app", [api_app, cli_serve_app])
    def test_get_preloaded_costs_contracts_metadata_without_summary_file(
        self, target_app: FastAPI, tmp_path: Path
    ) -> None:
        missing_summary = tmp_path / "output" / "full_scale" / "summary.json"
        with patch.object(local_preload_routes, "_FULL_SCALE_SUMMARY_PATH", missing_summary):
            with TestClient(target_app) as client:
                resp = client.get("/api/v1/local/preload/costs-contracts")

        assert resp.status_code == 200
        data = resp.json()

        expected_families = FullScaleCostContractsBuilder.CLAUSE_FAMILIES
        expected_page_types = list(FullScaleCostContractsBuilder.SERVICE_CHILD_PAGE_TYPES)
        expected_matrix = len(expected_families) * len(expected_page_types)

        assert data["status"] == "ok"
        assert data["mode"] == "local"
        assert data["target_domain"] == local_preload_routes.DEFAULT_COSTS_CONTRACTS_DOMAIN
        assert data["preset"]["id"] == local_preload_routes.DEFAULT_PRESET_ID
        assert data["preset"]["domain"] == local_preload_routes.DEFAULT_COSTS_CONTRACTS_DOMAIN
        assert data["preset"]["location"] == "United Kingdom"
        assert data["service_child_page_types"] == expected_page_types
        assert data["blueprint_matrix_count"] == expected_matrix
        assert data["counts"]["blueprint_matrix_count"] == expected_matrix
        assert data["counts"]["clause_families"] == len(expected_families)
        assert data["counts"]["service_child_page_types"] == len(expected_page_types)

        returned_families = {item["id"]: item for item in data["clause_families"]}
        assert set(returned_families.keys()) == set(expected_families.keys())
        for family_id, meta in expected_families.items():
            assert returned_families[family_id]["description"] == meta["description"]
            assert returned_families[family_id]["signals"] == sorted(meta["signals"])

        assert data["summary_artifact"]["present"] is False
        assert data["summary_artifact"]["status"] == "not_generated"
        assert data["summary_artifact"]["data"] is None

    def test_get_preloaded_costs_contracts_reads_valid_and_corrupt_summary_artifact(
        self, tmp_path: Path
    ) -> None:
        summary_file = tmp_path / "summary.json"
        expected_summary = {
            "generated_at": "2026-12-30T11:30:00+00:00",
            "counts": {"services": 10, "pages": 80},
        }
        summary_file.write_text(json.dumps(expected_summary), encoding="utf-8")

        with patch.object(local_preload_routes, "_FULL_SCALE_SUMMARY_PATH", summary_file):
            with TestClient(api_app) as client:
                resp = client.get("/api/v1/local/preload/costs-contracts")

        assert resp.status_code == 200
        artifact = resp.json()["summary_artifact"]
        assert artifact["present"] is True
        assert artifact["status"] == "loaded"
        assert artifact["data"] == expected_summary

        summary_file.write_text("{corrupt-json", encoding="utf-8")
        with patch.object(local_preload_routes, "_FULL_SCALE_SUMMARY_PATH", summary_file):
            with TestClient(api_app) as client:
                resp_bad = client.get("/api/v1/local/preload/costs-contracts")

        assert resp_bad.status_code == 200
        artifact_bad = resp_bad.json()["summary_artifact"]
        assert artifact_bad["present"] is True
        assert artifact_bad["status"] == "invalid_json"
        assert artifact_bad["error"] == "invalid_json"
        assert artifact_bad["data"] is None


class TestLocalPreloadBlueprintEndpoint:
    """Verify POST /api/v1/local/preload/costs-contracts/blueprint generation and validation."""

    @pytest.mark.parametrize("target_app", [api_app, cli_serve_app])
    def test_post_blueprint_returns_deterministic_brief_and_waterfall_template(
        self, target_app: FastAPI
    ) -> None:
        req_payload = {
            "clause_family": "liability_indemnity",
            "page_type": "contract_terms",
            "location": "United Kingdom",
            "own_domain": "https://contracts.example.co.uk/ignored-path",
        }
        with TestClient(target_app) as client:
            resp1 = client.post("/api/v1/local/preload/costs-contracts/blueprint", json=req_payload)
            resp2 = client.post("/api/v1/local/preload/costs-contracts/blueprint", json=req_payload)

        assert resp1.status_code == 200
        assert resp2.status_code == 200
        data = resp1.json()
        assert data == resp2.json(), "Blueprint generation must be strictly deterministic"

        assert data["status"] == "ok"
        assert data["mode"] == "local"
        assert data["clause_family"] == "liability_indemnity"
        assert data["page_type"] == "contract_terms"
        assert data["location"] == "United Kingdom"
        assert data["own_domain"] == "contracts.example.co.uk"
        assert data["slug"] == "/resources/costs-contracts/liability-indemnity/contract-terms/"
        assert data["canonical_url"] == (
            "https://contracts.example.co.uk/resources/costs-contracts/liability-indemnity/contract-terms/"
        )
        assert "Liability & Indemnity" in data["title"]
        assert "Liability & Indemnity" in data["h1"]
        assert data["target_keyword"] == "liability indemnity contract terms uk"
        assert data["clause_signals"] == sorted(
            FullScaleCostContractsBuilder.CLAUSE_FAMILIES["liability_indemnity"]["signals"]
        )
        assert "Article" in data["recommended_schema_types"]
        assert "BreadcrumbList" in data["recommended_schema_types"]

        links = data["internal_links"]
        assert len(links) >= 4
        assert any(link["to"] == "/resources/costs-contracts/" for link in links)
        assert all(link["from"] == data["slug"] for link in links)
        assert all(link["to"] != data["slug"] for link in links)

        wf = data["waterfall_payload_template"]
        assert wf["endpoint"] == "/v2/generate-masterpiece"
        assert wf["method"] == "POST"
        wf_body = wf["payload"]
        assert wf_body["job_id"] == "local-cc-liability-indemnity-contract-terms"
        assert wf_body["content_type"] == "main_service_page"
        assert wf_body["keyword"] == data["target_keyword"]
        assert wf_body["location"] == "United Kingdom"
        assert wf_body["site_base_url"] == "https://contracts.example.co.uk"
        assert wf_body["dry_run"] is True
        assert wf_body["upload_gcs"] is False
        assert wf_body["initial_inputs"]["clause_family"] == "liability_indemnity"
        assert wf_body["initial_inputs"]["page_type"] == "contract_terms"
        assert wf_body["initial_inputs"]["clause_signals"] == data["clause_signals"]

    def test_post_blueprint_defaults_domain_and_location(self) -> None:
        with TestClient(api_app) as client:
            resp = client.post(
                "/api/v1/local/preload/costs-contracts/blueprint",
                json={"clause_family": "termination", "page_type": "faq"},
            )

        assert resp.status_code == 200
        data = resp.json()
        assert data["location"] == "United Kingdom"
        assert data["own_domain"] == local_preload_routes.DEFAULT_COSTS_CONTRACTS_DOMAIN
        assert "FAQPage" in data["recommended_schema_types"]
        assert data["waterfall_payload_template"]["payload"]["content_type"] == "informational_blog"

    def test_all_matrix_combinations_generate_valid_blueprints(self) -> None:
        seen_slugs = set()
        for family_id in FullScaleCostContractsBuilder.CLAUSE_FAMILIES:
            for page_type in FullScaleCostContractsBuilder.SERVICE_CHILD_PAGE_TYPES:
                bp = local_preload_routes.build_costs_contracts_blueprint(
                    clause_family=family_id,
                    page_type=page_type,
                )
                seen_slugs.add(bp["slug"])
                assert bp["clause_signals"]
                assert bp["recommended_schema_types"]
                assert bp["internal_links"]
                assert bp["waterfall_payload_template"]["payload"]["dry_run"] is True

        expected_total = (
            len(FullScaleCostContractsBuilder.CLAUSE_FAMILIES)
            * len(FullScaleCostContractsBuilder.SERVICE_CHILD_PAGE_TYPES)
        )
        assert len(seen_slugs) == expected_total

    @pytest.mark.parametrize(
        ("bad_payload", "expected_bad_fields"),
        [
            ({"clause_family": "nonexistent_clause", "page_type": "pricing"}, {"clause_family"}),
            ({"clause_family": "termination", "page_type": "invalid_page_type"}, {"page_type"}),
            (
                {"clause_family": "bad_clause", "page_type": "bad_page"},
                {"clause_family", "page_type"},
            ),
        ],
    )
    def test_post_blueprint_returns_422_with_valid_choices_on_unknown_values(
        self, bad_payload: dict, expected_bad_fields: set[str]
    ) -> None:
        with TestClient(api_app) as client:
            resp = client.post("/api/v1/local/preload/costs-contracts/blueprint", json=bad_payload)

        assert resp.status_code == 422
        detail = resp.json()["detail"]
        assert detail["valid_clause_families"] == list(FullScaleCostContractsBuilder.CLAUSE_FAMILIES.keys())
        assert detail["valid_page_types"] == list(FullScaleCostContractsBuilder.SERVICE_CHILD_PAGE_TYPES)

        error_fields = {err["field"] for err in detail["errors"]}
        assert error_fields == expected_bad_fields
        for err in detail["errors"]:
            assert isinstance(err["valid_choices"], list) and len(err["valid_choices"]) > 0
