"""Regression tests for UTC-aware timestamps and offline Costs & Contracts preloading (TASK-149).

Verifies:
1. src/api/exceptions.py and src/analytics/reporter.py emit UTC-aware ISO timestamps
   with zero datetime.utcnow() DeprecationWarnings.
2. FullScaleCostContractsBuilder runs 100% offline into a custom output directory on
   Windows with UTF-8 encoding, path containment, deterministic outputs, and generates
   a summary.json cleanly consumed by src.api.main.build_local_costs_contracts_summary
   and GET /api/v1/local/costs-contracts/summary.
"""

from __future__ import annotations

from datetime import datetime, timedelta
import json
from pathlib import Path
from unittest.mock import patch
import warnings

from fastapi import FastAPI
from fastapi.testclient import TestClient
import pytest

from src.analytics.reporter import AnalyticsReporter, ReportConfig
from src.api.exceptions import NotFoundError, register_exception_handlers
from src.api.main import app as api_app, build_local_costs_contracts_summary
from src.full_scale_cost_contracts import FullScaleCostContractsBuilder


def _assert_utc_aware_iso(timestamp: str) -> datetime:
    assert isinstance(timestamp, str) and timestamp
    parsed = datetime.fromisoformat(timestamp)
    assert parsed.tzinfo is not None, f"Expected timezone-aware ISO timestamp, got: {timestamp!r}"
    assert parsed.utcoffset() == timedelta(0), f"Expected UTC (+00:00) offset, got: {timestamp!r}"
    return parsed


def _utcnow_deprecation_warnings(caught: list[warnings.WarningMessage]) -> list[warnings.WarningMessage]:
    return [
        w
        for w in caught
        if issubclass(w.category, DeprecationWarning) and "utcnow" in str(w.message).lower()
    ]


def _sample_package() -> dict:
    return {
        "site_structure": {
            "pillar": {"slug": "/resources/costs-contracts/"},
            "page_briefs": {
                "/resources/costs-contracts/": {
                    "title": "Costs & Contracts Guide — Café & Global SaaS (£/€)",
                    "template": "pillar",
                    "primary_keyword": "saas contract costs",
                    "h2_outline": ["Overview", "Pricing Models", "Termination Clauses"],
                },
                "/services/search-silo/": {
                    "title": "Search Silo Service",
                    "template": "service",
                    "primary_keyword": "search silo pricing",
                    "h2_outline": ["Pricing", "SLA"],
                },
            },
            "coverage_page_briefs": {
                "/services/waterfall-studio/": {
                    "title": "Waterfall Studio Service",
                    "template": "service",
                    "primary_keyword": "waterfall studio contract",
                    "h2_outline": ["Budget", "Compliance"],
                }
            },
        },
        "keyword_universe": [
            {
                "keyword": "saas termination notice clause",
                "intent": "commercial",
                "search_volume": 480,
                "opportunity_score": 78.5,
            },
            {
                "keyword": "vendor sla uptime penalty",
                "intent": "informational",
                "search_volume": 320,
                "opportunity_score": 71.0,
            },
            {
                "keyword": "annual renewal price cap",
                "intent": "transactional",
                "search_volume": 210,
                "opportunity_score": 82.0,
            },
        ],
        "research_dossier": {
            "topics": [
                {
                    "topic_id": "termination-exit",
                    "topic_name": "Termination & Exit Rights",
                    "keyword_count": 2,
                    "priority_keywords": ["saas termination notice clause"],
                    "subtopics": [
                        {
                            "subtopic_id": "notice-windows",
                            "subtopic_name": "Notice Windows",
                            "priority_keywords": ["termination notice window"],
                            "mapped_pages": ["/services/search-silo/"],
                        }
                    ],
                },
                {
                    "topic_id": "pricing-renewals",
                    "topic_name": "Pricing & Renewals",
                    "keyword_count": 1,
                    "priority_keywords": ["annual renewal price cap"],
                    "subtopics": [
                        {
                            "subtopic_id": "uplift-caps",
                            "subtopic_name": "Price Uplift Caps",
                            "priority_keywords": ["renewal uplift cap"],
                            "mapped_pages": ["/services/waterfall-studio/"],
                        }
                    ],
                },
            ],
            "service_page_topic_keyword_map": [
                {
                    "service_name": "search_silo",
                    "service_page_slug": "/services/search-silo/",
                    "all_topic_ids": ["termination-exit"],
                    "all_topic_count": 1,
                    "linked_pages": ["/resources/costs-contracts/"],
                    "keywords": ["search silo pricing", "termination notice", "sla uptime"],
                    "topic_routes": [
                        {
                            "topic_name": "Termination & Exit Rights",
                            "keywords": ["termination", "exit"],
                            "subtopics": [
                                {
                                    "subtopic_name": "Notice Windows",
                                    "keywords": ["notice"],
                                }
                            ],
                        }
                    ],
                },
                {
                    "service_name": "waterfall_studio",
                    "service_page_slug": "/services/waterfall-studio/",
                    "all_topic_ids": ["pricing-renewals"],
                    "all_topic_count": 1,
                    "linked_pages": ["/resources/costs-contracts/"],
                    "keywords": ["renewal pricing", "data privacy", "audit compliance"],
                    "topic_routes": [],
                },
            ],
        },
    }


def _seed_yaml_configs(repo_root: Path) -> None:
    (repo_root / "services.yaml").write_text(
        (
            "services:\n"
            "  search_silo:\n"
            "    display_name: Search Silo\n"
            "    owner: seo-core\n"
            "    tier: local\n"
            "  waterfall_studio:\n"
            "    display_name: Waterfall Studio\n"
            "    owner: geo-core\n"
            "    tier: local\n"
        ),
        encoding="utf-8",
    )
    (repo_root / "cost_model.yaml").write_text(
        (
            "currency: USD\n"
            "global:\n"
            "  billing_window: monthly\n"
            "  default_budget_usd: 500\n"
            "services:\n"
            "  search_silo:\n"
            "    budget_usd: 120\n"
            "    billable: true\n"
            "    pricing:\n"
            "      unit: request\n"
            "      unit_cost_usd: 0.02\n"
            "  waterfall_studio:\n"
            "    budget_usd: 80\n"
            "    billable: false\n"
            "    pricing:\n"
            "      unit: run\n"
            "      unit_cost_usd: 0.05\n"
        ),
        encoding="utf-8",
    )
    (repo_root / "contracts.yaml").write_text(
        (
            "effective_date: 2026-01-01\n"
            "contracts:\n"
            "  service_contracts:\n"
            "    services:\n"
            "      search_silo:\n"
            "        sla_tier: gold\n"
            "        timeout_s: 30\n"
            "      waterfall_studio:\n"
            "        sla_tier: silver\n"
            "        timeout_s: 45\n"
        ),
        encoding="utf-8",
    )


class TestUTCAwareTimestampsAndZeroWarnings:
    def test_api_exception_handler_emits_utc_timestamp_without_utcnow_warning(self) -> None:
        mini_app = FastAPI()
        register_exception_handlers(mini_app)

        @mini_app.get("/boom")
        async def boom():
            raise NotFoundError("Item 42 not found")

        with warnings.catch_warnings(record=True) as caught:
            warnings.simplefilter("always", DeprecationWarning)
            with TestClient(mini_app) as client:
                resp = client.get("/boom")

        assert resp.status_code == 404
        body = resp.json()
        assert body["error_code"] == "ERR_NOT_FOUND"
        assert body["message"] == "Item 42 not found"
        _assert_utc_aware_iso(body["timestamp"])
        assert _utcnow_deprecation_warnings(caught) == []

    def test_analytics_reporter_emits_utc_timestamps_without_utcnow_warnings(self) -> None:
        reporter = AnalyticsReporter(ReportConfig(property_id="987654"))
        ga4_data = {
            "url": "https://example.com/pricing",
            "pageviews": 700,
            "bounce_rate": 0.4,
            "average_engagement_time_sec": 110.0,
        }
        gsc_data = {
            "clicks": 60,
            "impressions": 1500,
            "ctr": 0.04,
            "position": 4.2,
        }
        baseline = {"clicks": 100, "pageviews": 1000}

        with warnings.catch_warnings(record=True) as caught:
            warnings.simplefilter("always", DeprecationWarning)
            merged = reporter.merge_ga4_and_gsc(ga4_data, gsc_data)
            anomaly = reporter.detect_traffic_anomalies(merged, baseline)

        _assert_utc_aware_iso(merged["merged_at"])
        _assert_utc_aware_iso(anomaly["checked_at"])
        assert anomaly["anomaly_detected"] is True
        assert _utcnow_deprecation_warnings(caught) == []

    def test_full_scale_builder_emits_utc_timestamps_without_utcnow_warnings(
        self, tmp_path: Path
    ) -> None:
        repo_root = tmp_path / "repo"
        repo_root.mkdir()
        _seed_yaml_configs(repo_root)
        out_dir = tmp_path / "out"

        with warnings.catch_warnings(record=True) as caught:
            warnings.simplefilter("always", DeprecationWarning)
            summary = FullScaleCostContractsBuilder(repo_root=repo_root).build_from_package(
                package=_sample_package(),
                output_dir=out_dir,
            )

        _assert_utc_aware_iso(summary["generated_at"])
        gap_report = json.loads((out_dir / "coverage_gap_report.json").read_text(encoding="utf-8"))
        site_map = json.loads(
            (out_dir / "production_exports" / "site_map.json").read_text(encoding="utf-8")
        )
        _assert_utc_aware_iso(gap_report["generated_at"])
        _assert_utc_aware_iso(site_map["generated_at"])
        assert _utcnow_deprecation_warnings(caught) == []


class TestFullScaleCostContractsBuilderOfflinePreload:
    def test_builder_runs_offline_and_feeds_local_costs_contracts_summary(
        self, tmp_path: Path
    ) -> None:
        repo_root = tmp_path / "repo"
        repo_root.mkdir()
        _seed_yaml_configs(repo_root)
        out_dir = tmp_path / "offline_full_scale"

        builder = FullScaleCostContractsBuilder(repo_root=repo_root)
        summary = builder.build_from_package(package=_sample_package(), output_dir=out_dir)

        summary_path = out_dir / "summary.json"
        assert summary_path.is_file()

        # Verify every listed artifact exists inside out_dir and parses as UTF-8 JSON.
        resolved_out = out_dir.resolve()
        for artifact_name, artifact_path_str in summary["artifacts"].items():
            artifact_path = Path(artifact_path_str)
            assert artifact_path.is_file(), f"Missing artifact: {artifact_name}"
            assert artifact_path.resolve().is_relative_to(resolved_out)
            parsed_artifact = json.loads(artifact_path.read_text(encoding="utf-8"))
            assert isinstance(parsed_artifact, dict)

        # Verify populated counts
        counts = summary["counts"]
        assert counts["services"] == 2
        assert counts["topics"] == 2
        assert counts["keywords"] == 3
        assert counts["pages"] >= 4
        assert counts["knowledge_graph_nodes"] > 0
        assert counts["knowledge_graph_edges"] > 0
        assert counts["cross_links"] > 0

        # Direct helper verification
        local_summary = build_local_costs_contracts_summary(summary_path)
        assert local_summary["status"] == "ok"
        assert local_summary["mode"] == "local"
        assert local_summary["summary_artifact"]["present"] is True
        assert "error" not in local_summary["summary_artifact"]
        assert local_summary["summary_artifact"]["data"]["counts"] == counts

        # FastAPI route verification
        with patch("src.api.main._FULL_SCALE_SUMMARY_PATH", summary_path):
            with TestClient(api_app) as client:
                resp = client.get("/api/v1/local/costs-contracts/summary")
                assert resp.status_code == 200
                payload = resp.json()

        assert payload["summary_artifact"]["present"] is True
        assert payload["summary_artifact"]["data"]["counts"] == counts

    def test_builder_outputs_are_deterministic_across_runs(self, tmp_path: Path) -> None:
        repo_root = tmp_path / "repo"
        repo_root.mkdir()
        _seed_yaml_configs(repo_root)

        builder = FullScaleCostContractsBuilder(repo_root=repo_root)
        run1 = tmp_path / "run1"
        run2 = tmp_path / "run2"

        summary1 = builder.build_from_package(package=_sample_package(), output_dir=run1)
        summary2 = builder.build_from_package(package=_sample_package(), output_dir=run2)

        assert summary1["counts"] == summary2["counts"]

        deterministic_files = [
            "knowledge_graph.json",
            "service_structure_map.json",
            "topic_subtopic_keyword_index.json",
            "contract_clause_research_pack.json",
            "cost_intelligence_model.json",
            "crosslink_architecture.json",
            "production_exports/page_blueprints.json",
            "production_exports/service_topic_keyword_map.json",
        ]
        for rel_path in deterministic_files:
            content1 = (run1 / rel_path).read_text(encoding="utf-8")
            content2 = (run2 / rel_path).read_text(encoding="utf-8")
            assert content1 == content2, f"Non-deterministic output in {rel_path}"

    def test_builder_path_containment_and_invalid_output_dir_guards(self, tmp_path: Path) -> None:
        builder = FullScaleCostContractsBuilder(repo_root=tmp_path)

        with pytest.raises(ValueError):
            builder._resolve_output_dir("")

        with pytest.raises(ValueError):
            builder._resolve_output_dir("bad\x00path")

        existing_file = tmp_path / "not_a_dir.txt"
        existing_file.write_text("file", encoding="utf-8")
        with pytest.raises(ValueError):
            builder.build_from_package(package=_sample_package(), output_dir=existing_file)

        nested_dir = tmp_path / "contained"
        nested_dir.mkdir()
        with pytest.raises(ValueError):
            builder._resolve_contained_path(nested_dir, "..", "escaped.json")

        with pytest.raises(ValueError):
            builder._write_json(tmp_path / "escaped.json", {"bad": True}, base_dir=nested_dir)

    def test_builder_handles_sparse_none_fields_and_utf8_package_file(self, tmp_path: Path) -> None:
        sparse_package = {
            "site_structure": None,
            "keyword_universe": [{"keyword": None, "intent": "informational"}],
            "research_dossier": {
                "topics": [
                    {
                        "topic_id": None,
                        "topic_name": "Contract Café — £500 / €450",
                        "subtopics": [{"subtopic_id": "s1", "priority_keywords": [None, "sla"]}],
                    }
                ],
                "service_page_topic_keyword_map": [
                    {
                        "service_name": "alpha_svc",
                        "service_page_slug": None,
                    }
                ],
            },
        }
        pkg_file = tmp_path / "sparse_pkg.json"
        pkg_file.write_text(json.dumps(sparse_package, ensure_ascii=False), encoding="utf-8")
        out_dir = tmp_path / "sparse_out"

        builder = FullScaleCostContractsBuilder(repo_root=tmp_path)
        summary = builder.build_from_package_file(package_path=pkg_file, output_dir=out_dir)

        assert summary["counts"]["services"] == 1
        assert summary["counts"]["topics"] == 1
        site_map_text = (out_dir / "production_exports" / "site_map.json").read_text(encoding="utf-8")
        assert "Contract Café — £500 / €450" in site_map_text
