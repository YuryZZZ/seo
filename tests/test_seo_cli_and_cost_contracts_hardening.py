"""Offline malformed-input hardening tests for seo_cli.py and src/full_scale_cost_contracts.py (TASK-197)."""

from __future__ import annotations

import json
import math
from pathlib import Path

import pytest

import seo_cli
from src.full_scale_cost_contracts import (
    FullScaleCostContractsBuilder,
    _safe_nonneg_float,
)


class TestSeoCliMalformedInputHardening:
    @pytest.mark.parametrize(
        "bad_url",
        [
            "",
            "   ",
            "http://[::1",
            "https://example.com:99999/path",
            "https://example.com:abc/path",
            "javascript:alert(1)",
            "file:///etc/passwd",
            "ftp://example.com/resource",
            "https://",
            "https://example.com/\x00bad",
            "https://example.com/\nheader",
            None,
            12345,
        ],
    )
    def test_validate_http_url_and_sitemap_reject_malformed_urls(self, bad_url) -> None:
        with pytest.raises(ValueError):
            seo_cli._validate_http_url(bad_url)
        with pytest.raises(ValueError):
            seo_cli.run_sitemap(bad_url)

    def test_run_sitemap_rejects_bad_output_paths_and_accepts_valid_url(
        self, tmp_path: Path
    ) -> None:
        for bad_out in ("", "   ", "bad\x00.xml"):
            with pytest.raises(ValueError):
                seo_cli.run_sitemap("https://example.com", output=bad_out)

        out_file = tmp_path / "nested" / "sitemap.xml"
        seo_cli.run_sitemap("https://example.com/docs", output=str(out_file))
        xml_text = out_file.read_text(encoding="utf-8")
        assert "<urlset" in xml_text
        assert "https://example.com/docs" in xml_text

    @pytest.mark.parametrize("bad_max", [0, -1, True, "10"])
    def test_run_audit_rejects_invalid_url_and_max_pages(self, bad_max) -> None:
        with pytest.raises(ValueError):
            seo_cli.run_audit("http://[::1", 10)
        with pytest.raises(ValueError):
            seo_cli.run_audit("https://example.com", bad_max)

    @pytest.mark.parametrize("bad_port", [0, -1, 65536, True, "8080"])
    def test_run_serve_rejects_invalid_port_and_host(self, bad_port) -> None:
        with pytest.raises(ValueError):
            seo_cli.run_serve(bad_port)
        with pytest.raises(ValueError):
            seo_cli.run_serve(8080, host="   ")
        with pytest.raises(ValueError):
            seo_cli.run_serve(8080, host="127.0.0.1\x00")

    def test_resolve_safe_output_path_rejects_traversal_and_null_bytes(
        self, tmp_path: Path
    ) -> None:
        for bad_name in ("", ".", "..", "../escape.html", "a/b.html", "a\\b.html", "bad\x00.html", None):
            with pytest.raises(ValueError):
                seo_cli._resolve_safe_output_path(tmp_path, bad_name)  # type: ignore[arg-type]

        ok = seo_cli._resolve_safe_output_path(tmp_path, "safe-page.html")
        assert ok.parent == tmp_path.resolve()

    def test_run_pseo_rejects_null_paths_and_supports_uppercase_json_ext(
        self, tmp_path: Path
    ) -> None:
        with pytest.raises(ValueError):
            seo_cli.run_pseo("bad\x00.json", "t", "m", "h", "b", str(tmp_path), False, "")
        with pytest.raises(ValueError):
            seo_cli.run_pseo(str(tmp_path / "data.json"), "t", "m", "h", "b", "out\x00dir", False, "")
        with pytest.raises(ValueError):
            seo_cli.run_pseo(str(tmp_path / "data.txt"), "t", "m", "h", "b", str(tmp_path), False, "")

        data_file = tmp_path / "INPUT.JSON"
        data_file.write_text(
            json.dumps([{"slug": "safe_upper", "city": "London"}]),
            encoding="utf-8",
        )
        out_dir = tmp_path / "pages"
        seo_cli.run_pseo(
            data_path=str(data_file),
            title_tmpl="{{ city }} Guide",
            meta_tmpl="Meta {{ city }}",
            h1_tmpl="H1 {{ city }}",
            body_tmpl="Body {{ city }}",
            out_dir=str(out_dir),
            spin=False,
            seed_key="",
        )
        rendered = (out_dir / "safe_upper.html").read_text(encoding="utf-8")
        assert "London Guide" in rendered


class TestFullScaleCostContractsHardening:
    @pytest.mark.parametrize(
        "raw,expected",
        [
            (None, 0.0),
            (True, 0.0),
            (False, 0.0),
            ("N/A", 0.0),
            ("NaN", 0.0),
            ("inf", 0.0),
            ("-inf", 0.0),
            (float("nan"), 0.0),
            (float("inf"), 0.0),
            (-5.0, 0.0),
            ("12.5", 12.5),
            (42, 42.0),
        ],
    )
    def test_safe_nonneg_float_rejects_non_finite_bool_and_negative(
        self, raw, expected: float
    ) -> None:
        val = _safe_nonneg_float(raw)
        assert math.isfinite(val)
        assert val == expected

    def test_build_from_package_and_file_reject_invalid_json_and_non_dict(
        self, tmp_path: Path
    ) -> None:
        builder = FullScaleCostContractsBuilder(repo_root=tmp_path)
        for bad_pkg in (None, [], "not-a-dict", 42):
            with pytest.raises(ValueError):
                builder.build_from_package(bad_pkg, tmp_path / "out")  # type: ignore[arg-type]

        corrupt = tmp_path / "corrupt.json"
        corrupt.write_text("{not-json", encoding="utf-8")
        with pytest.raises(ValueError):
            builder.build_from_package_file(corrupt, tmp_path / "out")

        list_json = tmp_path / "list.json"
        list_json.write_text("[1, 2, 3]", encoding="utf-8")
        with pytest.raises(ValueError):
            builder.build_from_package_file(list_json, tmp_path / "out")

        with pytest.raises(ValueError):
            builder.build_from_package_file(Path("bad\x00.json"), tmp_path / "out")

    def test_path_containment_blocks_escape_and_null_bytes(self, tmp_path: Path) -> None:
        builder = FullScaleCostContractsBuilder(repo_root=tmp_path)
        with pytest.raises(ValueError):
            builder._resolve_output_dir("   ")
        with pytest.raises(ValueError):
            builder._resolve_output_dir("bad\x00dir")
        with pytest.raises(ValueError):
            builder._resolve_contained_path(tmp_path, "..", "escape.json")
        with pytest.raises(ValueError):
            builder._write_json(tmp_path.parent / "escape.json", {"a": 1}, base_dir=tmp_path)

    def test_corrupt_yaml_and_non_finite_cost_model_and_malformed_package_resilience(
        self, tmp_path: Path
    ) -> None:
        # Corrupt services.yaml falls back safely to {}
        (tmp_path / "services.yaml").write_text(": [unterminated", encoding="utf-8")
        # Non-finite / bool / string / overflow values in cost_model.yaml
        (tmp_path / "cost_model.yaml").write_text(
            """
currency: USD
global:
  billing_window: monthly
services:
  svc_bad_nums:
    budget_usd: "NaN"
    billable: true
    pricing:
      unit_cost_usd: "not-a-number"
  svc_overflow:
    budget_usd: 1.0e+308
    billable: true
    pricing:
      unit_cost_usd: 1.0e-308
  svc_bool:
    budget_usd: true
    pricing:
      unit_cost_usd: true
""",
            encoding="utf-8",
        )
        builder = FullScaleCostContractsBuilder(repo_root=tmp_path)
        assert builder._load_yaml(tmp_path / "services.yaml") == {}

        malformed_package = {
            "site_structure": "not-a-dict",
            "research_dossier": {
                "service_page_topic_keyword_map": [
                    "skip-non-dict",
                    {"service_name": "svc_bad_nums", "keywords": ["termination notice"]},
                    {"service_name": "svc_overflow", "keywords": ["sla uptime"]},
                    {"service_name": "svc_bool", "keywords": ["pricing renewal"]},
                ],
                "topics": [
                    123,
                    {
                        "topic_id": "topic-1",
                        "topic_name": "Contract Costs",
                        "priority_keywords": ["contract cost"],
                        "subtopics": [],
                    },
                ],
            },
            "keyword_universe": [
                "skip-non-dict",
                {"keyword": "null intent kw", "intent": None},
                {"keyword": "commercial kw", "intent": "commercial"},
            ],
        }

        out_dir = tmp_path / "artifacts"
        summary = builder.build_from_package(malformed_package, out_dir)
        assert summary["counts"]["services"] == 3
        assert summary["counts"]["topics"] == 1
        assert summary["counts"]["keywords"] == 2

        cost_model = json.loads((out_dir / "cost_intelligence_model.json").read_text(encoding="utf-8"))
        by_name = {row["service_name"]: row for row in cost_model["services"]}
        assert by_name["svc_bad_nums"]["budget_usd"] == 0.0
        assert by_name["svc_bad_nums"]["unit_cost_usd"] == 0.0
        assert by_name["svc_overflow"]["scenarios"]["base"]["units"] == 0
        assert by_name["svc_bool"]["budget_usd"] == 0.0
        assert by_name["svc_bool"]["unit_cost_usd"] == 0.0

        kw_index = json.loads(
            (out_dir / "topic_subtopic_keyword_index.json").read_text(encoding="utf-8")
        )
        assert "commercial" in kw_index["intent_index"]
        assert "informational" in kw_index["intent_index"]
        assert "null intent kw" in kw_index["intent_index"]["informational"]
