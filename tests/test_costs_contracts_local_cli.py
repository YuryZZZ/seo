"""Offline regression tests for Costs & Contracts local CLI scripts and system_health_check.py (TASK-157).

Strictly offline / zero-GCP / tmp_path isolated:
- scripts/validate_costs_contracts_outputs.py (archive/services.yaml auto-fallback & missing-config warning)
- scripts/generate_costs_contracts_drafts.py (path-traversal containment, YAML injection safety, offline CLI)
- scripts/build_full_scale_cost_contracts.py (fast deterministic offline CLI flags)
- Full 3-script offline round-trip (build -> drafts -> validate)
- system_health_check.py (dynamic PROJECT_DIR, env/CLI overrides, --json, zero hardcoded user paths)
"""

from __future__ import annotations

import json
import sqlite3
import subprocess
import sys
from pathlib import Path
from typing import Any, Dict

import pytest
import yaml

from scripts import build_full_scale_cost_contracts as full_scale_cli
from scripts import generate_costs_contracts_drafts as drafts_cli
from scripts import validate_costs_contracts_outputs as validator_cli
import system_health_check as health_cli


REPO_ROOT = Path(__file__).resolve().parents[1]


def _strict_json_loads(raw: str) -> Any:
    def _reject(token: str) -> Any:
        raise AssertionError(f"Non-finite JSON token emitted: {token}")

    return json.loads(raw, parse_constant=_reject)


def _write_json(path: Path, data: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2), encoding="utf-8")


def _extract_frontmatter(markdown_text: str) -> Dict[str, Any]:
    lines = markdown_text.splitlines()
    assert lines[0] == "---", "Missing opening YAML frontmatter delimiter"
    end_idx = lines.index("---", 1)
    frontmatter_str = "\n".join(lines[1:end_idx])
    parsed = yaml.safe_load(frontmatter_str)
    assert isinstance(parsed, dict)
    return parsed


def _make_minimal_validation_tree(base: Path, services: list[str]) -> Dict[str, Path]:
    framework_json = base / "framework.json"
    full_scale_dir = base / "full_scale"
    drafts_dir = base / "drafts"

    _write_json(
        framework_json,
        {
            "keyword_universe": [{"keyword": f"kw-{i}"} for i in range(20)],
            "research_dossier": {
                "topics": [{"topic_id": f"t-{i}"} for i in range(5)],
                "service_page_topic_keyword_map": [{"service_name": svc} for svc in services],
            },
        },
    )
    _write_json(full_scale_dir / "summary.json", {"counts": {"keywords": 20, "topics": 5, "gaps": 0}})
    _write_json(
        full_scale_dir / "service_structure_map.json",
        {"services": [{"service_name": svc} for svc in services]},
    )
    _write_json(full_scale_dir / "coverage_gap_report.json", {"warnings": []})
    _write_json(full_scale_dir / "production_exports" / "site_map.json", {"pages": []})
    _write_json(full_scale_dir / "production_exports" / "service_topic_keyword_map.json", {"services": []})
    _write_json(full_scale_dir / "production_exports" / "page_blueprints.json", {"pages": []})
    _write_json(drafts_dir / "_manifest.json", {"draft_count": 3})

    return {
        "framework_json": framework_json,
        "full_scale_dir": full_scale_dir,
        "drafts_dir": drafts_dir,
    }


class TestValidateCostsContractsFallback:
    def test_auto_falls_back_to_archive_services_yaml(self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
        fake_root = tmp_path / "repo"
        archive_services = fake_root / "archive" / "services.yaml"
        archive_services.parent.mkdir(parents=True, exist_ok=True)
        archive_services.write_text(
            "services:\n  alpha_svc:\n    display_name: Alpha\n  beta_svc:\n    display_name: Beta\n",
            encoding="utf-8",
        )
        monkeypatch.setattr(validator_cli, "ROOT", fake_root)

        paths = _make_minimal_validation_tree(tmp_path / "out", ["alpha_svc", "beta_svc"])
        report = validator_cli.validate_outputs(
            framework_json=paths["framework_json"],
            full_scale_dir=paths["full_scale_dir"],
            drafts_dir=paths["drafts_dir"],
            implementation_dir=None,
            min_keywords=10,
            min_topics=3,
            services_yaml=None,
        )
        assert report["ok"] is True
        assert report["errors"] == []
        assert report["checks"]["services_yaml_fallback"] is True
        assert Path(report["checks"]["services_yaml_path"]) == archive_services
        assert report["checks"]["expected_services"] == ["alpha_svc", "beta_svc"]

    def test_skips_service_comparison_with_warning_when_both_missing(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        fake_root = tmp_path / "empty_repo"
        fake_root.mkdir(parents=True, exist_ok=True)
        monkeypatch.setattr(validator_cli, "ROOT", fake_root)

        paths = _make_minimal_validation_tree(tmp_path / "out", ["any_service"])
        report = validator_cli.validate_outputs(
            framework_json=paths["framework_json"],
            full_scale_dir=paths["full_scale_dir"],
            drafts_dir=paths["drafts_dir"],
            implementation_dir=None,
            min_keywords=10,
            min_topics=3,
            services_yaml=None,
        )
        assert report["ok"] is True
        assert report["errors"] == []
        assert report["checks"]["services_yaml_fallback"] is False
        assert report["checks"]["expected_services"] == []
        assert any(w.startswith("services_yaml_missing:") for w in report["warnings"])

    def test_archive_fallback_drift_warns_while_active_services_yaml_fails(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        fake_root = tmp_path / "repo"
        archive_services = fake_root / "archive" / "services.yaml"
        archive_services.parent.mkdir(parents=True, exist_ok=True)
        archive_services.write_text(
            "services:\n  retired_svc:\n    display_name: Retired\n  active_svc:\n    display_name: Active\n",
            encoding="utf-8",
        )
        monkeypatch.setattr(validator_cli, "ROOT", fake_root)

        paths = _make_minimal_validation_tree(tmp_path / "out", ["active_svc"])

        # Archive fallback drift -> warning, ok=True
        r_fallback = validator_cli.validate_outputs(
            framework_json=paths["framework_json"],
            full_scale_dir=paths["full_scale_dir"],
            drafts_dir=paths["drafts_dir"],
            implementation_dir=None,
            min_keywords=10,
            min_topics=3,
            services_yaml=None,
        )
        assert r_fallback["ok"] is True
        assert r_fallback["errors"] == []
        assert r_fallback["checks"]["services_yaml_fallback"] is True
        assert any("archive_fallback_framework_missing_services:" in w for w in r_fallback["warnings"])
        assert any("archive_fallback_full_scale_missing_services:" in w for w in r_fallback["warnings"])

        # Explicit active services.yaml -> hard error, ok=False
        r_explicit = validator_cli.validate_outputs(
            framework_json=paths["framework_json"],
            full_scale_dir=paths["full_scale_dir"],
            drafts_dir=paths["drafts_dir"],
            implementation_dir=None,
            min_keywords=10,
            min_topics=3,
            services_yaml=archive_services,
        )
        assert r_explicit["ok"] is False
        assert any("framework_missing_services:" in e for e in r_explicit["errors"])
        assert any("full_scale_missing_services:" in e for e in r_explicit["errors"])


class TestGenerateDraftsSecurityAndCli:
    @pytest.mark.parametrize(
        "bad_slug",
        [
            "../../etc/passwd",
            "/../../etc/passwd",
            "resources/costs/../../../escape",
            "..",
            ".",
            "resources/./pricing",
            "C:/Windows/System32",
            "C:\\Windows\\System32",
            "/C:/Windows/System32",
            "\\\\server\\share\\file",
            "//etc/passwd",
            "file:///etc/passwd",
            "http://evil.invalid/page",
            "resources/foo//bar",
            "resources/evil\x00slug",
            "resources/evil\nslug",
            "resources/..\\escape",
        ],
    )
    def test_slug_to_output_path_rejects_traversal_and_absolute_slugs(
        self, tmp_path: Path, bad_slug: str
    ) -> None:
        output_root = tmp_path / "drafts"
        output_root.mkdir()
        with pytest.raises(ValueError):
            drafts_cli._slug_to_output_path(bad_slug, output_root)

    @pytest.mark.parametrize(
        "good_slug,expected_rel",
        [
            ("", Path("index.md")),
            ("/", Path("index.md")),
            ("/resources/costs-contracts/", Path("resources/costs-contracts/index.md")),
            ("resources/costs-contracts/pricing", Path("resources/costs-contracts/pricing/index.md")),
        ],
    )
    def test_slug_to_output_path_accepts_contained_slugs(
        self, tmp_path: Path, good_slug: str, expected_rel: Path
    ) -> None:
        output_root = tmp_path / "drafts"
        output_root.mkdir()
        resolved = drafts_cli._slug_to_output_path(good_slug, output_root)
        assert resolved.is_relative_to(output_root.resolve())
        assert resolved == (output_root.resolve() / expected_rel)

    def test_generate_content_drafts_blocks_malicious_slug_write(self, tmp_path: Path) -> None:
        output_root = tmp_path / "drafts"
        pkg = {
            "topic": "costs and contracts",
            "generated_at": "2026-01-01T00:00:00Z",
            "site_structure": {
                "page_briefs": {
                    "../../escaped_target": {"title": "Evil", "slug": "../../escaped_target"},
                },
                "coverage_page_briefs": {},
            },
        }
        with pytest.raises(ValueError):
            drafts_cli.generate_content_drafts(pkg, output_root)
        assert not (tmp_path / "escaped_target").exists()

    def test_render_page_markdown_resists_yaml_frontmatter_injection(self) -> None:
        malicious_brief = {
            "title": 'Contract "Guide"\n---\ninjected_key: true\nrole: admin',
            "slug": '/resources/test"\nfoo: bar',
            "seo_title": "SEO: [unclosed\r\nmalicious: yes\u2028nextline\u2029parasep\u0085nel\x00nul",
            "meta_description": 'Line1\n---\n# fake heading\nquoted: "yes" \\ backslash',
            "schema_type": "Article\nadmin: true",
            "template": "pillar\noverride: 1",
            "target_word_count": "1500\ninjected_count: 999",
            "primary_keyword": 'uk "construction" contracts\n---',
            "h2_outline": ["Pricing Breakdown"],
            "internal_links_from_this_page": [{"to": "/resources/costs-contracts/", "type": "pillar"}],
            "recommended_anchors": ["costs guide"],
            "cta": "Contact us.",
        }
        rendered = drafts_cli._render_page_markdown(malicious_brief)
        fm = _extract_frontmatter(rendered)

        expected_keys = {
            "title",
            "slug",
            "seo_title",
            "meta_description",
            "schema_type",
            "template",
            "target_word_count",
            "primary_keyword",
        }
        assert set(fm.keys()) == expected_keys
        assert "injected_key" not in fm
        assert "injected_count" not in fm
        assert "admin" not in fm
        assert fm["title"] == malicious_brief["title"]
        assert fm["slug"] == malicious_brief["slug"]
        assert fm["seo_title"] == malicious_brief["seo_title"].replace("\x00", "")
        assert fm["meta_description"] == malicious_brief["meta_description"]
        assert fm["target_word_count"] == 1500

    def test_default_base_url_avoids_hardcoded_example_com(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.delenv("SEO_SITE_BASE_URL", raising=False)
        assert "example.com" not in drafts_cli._default_base_url()
        assert "example.com" not in full_scale_cli._default_base_url()

        monkeypatch.setenv("SEO_SITE_BASE_URL", "https://portal.local.test")
        assert drafts_cli._default_base_url() == "https://portal.local.test"
        assert full_scale_cli._default_base_url() == "https://portal.local.test"


class TestEndToEndOfflineRoundTrip:
    def test_full_scale_build_drafts_and_validate_round_trip(self, tmp_path: Path) -> None:
        full_scale_dir = tmp_path / "full_scale"
        package_json = tmp_path / "costs_contracts_framework.json"
        drafts_dir = tmp_path / "site_drafts"

        # 1) Fast deterministic offline full-scale build
        build_proc = subprocess.run(
            [
                sys.executable,
                str(REPO_ROOT / "scripts" / "build_full_scale_cost_contracts.py"),
                "--offline",
                "--base-url",
                "https://costs.local.test",
                "--package-json",
                str(package_json),
                "--output-dir",
                str(full_scale_dir),
                "--target-keywords",
                "20",
                "--target-topics",
                "5",
                "--json",
            ],
            capture_output=True,
            text=True,
            timeout=120,
        )
        assert build_proc.returncode == 0, build_proc.stderr
        build_out = _strict_json_loads(build_proc.stdout)
        assert build_out["offline"] is True
        assert build_out["base_url"] == "https://costs.local.test"
        assert build_out["requested_targets"]["target_keywords"] == 20
        assert build_out["requested_targets"]["target_topics"] == 5
        assert package_json.exists()
        assert (full_scale_dir / "summary.json").exists()
        assert (full_scale_dir / "production_exports" / "page_blueprints.json").exists()

        # 2) Offline draft generation from the built package
        drafts_proc = subprocess.run(
            [
                sys.executable,
                str(REPO_ROOT / "scripts" / "generate_costs_contracts_drafts.py"),
                "--offline",
                "--base-url",
                "https://costs.local.test",
                "--package-json",
                str(package_json),
                "--output-dir",
                str(drafts_dir),
                "--json",
            ],
            capture_output=True,
            text=True,
            timeout=30,
        )
        assert drafts_proc.returncode == 0, drafts_proc.stderr
        drafts_out = _strict_json_loads(drafts_proc.stdout)
        assert drafts_out["offline"] is True
        assert drafts_out["base_url"] == "https://costs.local.test"
        assert drafts_out["draft_count"] > 0
        assert (drafts_dir / "_manifest.json").exists()

        # Verify every written draft stays inside drafts_dir and has valid YAML frontmatter
        for file_str in drafts_out["files"]:
            draft_path = Path(file_str).resolve()
            assert draft_path.is_relative_to(drafts_dir.resolve())
            assert draft_path.exists()
            fm = _extract_frontmatter(draft_path.read_text(encoding="utf-8"))
            assert "title" in fm and "slug" in fm

        # 3) Validate outputs without --services-yaml so archive/services.yaml auto-fallback is exercised
        validate_proc = subprocess.run(
            [
                sys.executable,
                str(REPO_ROOT / "scripts" / "validate_costs_contracts_outputs.py"),
                "--framework-json",
                str(package_json),
                "--full-scale-dir",
                str(full_scale_dir),
                "--drafts-dir",
                str(drafts_dir),
                "--no-implementation-dir",
                "--json",
            ],
            capture_output=True,
            text=True,
            timeout=30,
        )
        assert validate_proc.returncode == 0, validate_proc.stdout + validate_proc.stderr
        validate_out = _strict_json_loads(validate_proc.stdout)
        assert validate_out["ok"] is True
        assert validate_out["status"] == "success"
        assert validate_out["zero_gcp"] is True
        assert validate_out["checks"]["services_yaml_fallback"] is True
        assert validate_out["checks"]["services_yaml_path"].endswith(str(Path("archive") / "services.yaml"))
        assert validate_out["checks"]["expected_services"] == ["google_search_console", "taskbus_postgres"]
        assert validate_out["checks"]["draft_count"] == drafts_out["draft_count"]

    def test_build_full_scale_rejects_invalid_cli_arguments(self, tmp_path: Path) -> None:
        with pytest.raises(ValueError):
            full_scale_cli.main(
                [
                    "--offline",
                    "--output-dir",
                    str(tmp_path / "bad_kw"),
                    "--target-keywords",
                    "0",
                ]
            )
        with pytest.raises(ValueError):
            full_scale_cli.main(
                [
                    "--offline",
                    "--output-dir",
                    str(tmp_path / "bad_url"),
                    "--base-url",
                    "ftp://invalid.local",
                ]
            )


class TestSystemHealthCheckCli:
    def test_no_hardcoded_user_paths_in_source(self) -> None:
        source = (REPO_ROOT / "system_health_check.py").read_text(encoding="utf-8")
        assert "C:\\Users\\yuryz" not in source
        assert "yuryz" not in source
        assert "Portals\\seo" not in source
        assert health_cli.PROJECT_DIR == REPO_ROOT

    def test_healthy_cli_json_with_overrides(self, tmp_path: Path) -> None:
        cfg_dir = tmp_path / "opencode_cfg"
        proj_dir = tmp_path / "checkout"
        report_path = tmp_path / "reports" / "health.json"

        (cfg_dir / ".ai").mkdir(parents=True)
        (cfg_dir / "tests").mkdir(parents=True)
        (cfg_dir / "db").mkdir(parents=True)
        (proj_dir / "tests").mkdir(parents=True)

        (cfg_dir / "opencode.json").write_text(
            json.dumps({"mcpServers": {"local_mock": {"command": "python", "args": ["-m", "mock"]}}}),
            encoding="utf-8",
        )
        (cfg_dir / "settings.json").write_text(json.dumps({"theme": "dark"}), encoding="utf-8")
        (cfg_dir / "tests" / "test_cfg_sample.py").write_text("def test_ok(): assert True\n", encoding="utf-8")
        (proj_dir / "tests" / "test_proj_sample.py").write_text("def test_ok(): assert True\n", encoding="utf-8")

        db_path = cfg_dir / "db" / "taskbus.db"
        conn = sqlite3.connect(str(db_path))
        try:
            conn.execute("CREATE TABLE task_queue (id INTEGER PRIMARY KEY, status TEXT)")
            conn.commit()
        finally:
            conn.close()

        proc = subprocess.run(
            [
                sys.executable,
                str(REPO_ROOT / "system_health_check.py"),
                "--config-dir",
                str(cfg_dir),
                "--project-dir",
                str(proj_dir),
                "--report-path",
                str(report_path),
                "--json",
            ],
            capture_output=True,
            text=True,
            timeout=20,
        )
        assert proc.returncode == 0, proc.stderr
        payload = _strict_json_loads(proc.stdout)
        assert payload["overall_status"] == "healthy"
        assert Path(payload["project_dir"]) == proj_dir.resolve()
        assert Path(payload["config_dir"]) == cfg_dir.resolve()
        assert payload["components"]["mcp_servers"]["server_count"] == 1
        assert "task_queue" in payload["components"]["database"]["tables"]
        assert payload["components"]["test_suite"]["test_files_count"] == 1
        assert payload["components"]["test_suite"]["project_test_files_count"] == 1
        assert report_path.exists()

    def test_degraded_cli_json_does_not_create_missing_config_dir(self, tmp_path: Path) -> None:
        missing_cfg = tmp_path / "nonexistent_cfg"
        proc = subprocess.run(
            [
                sys.executable,
                str(REPO_ROOT / "system_health_check.py"),
                "--config-dir",
                str(missing_cfg),
                "--project-dir",
                str(REPO_ROOT),
                "--json",
            ],
            capture_output=True,
            text=True,
            timeout=20,
        )
        assert proc.returncode == 1
        payload = _strict_json_loads(proc.stdout)
        assert payload["overall_status"] == "degraded"
        assert Path(payload["project_dir"]) == REPO_ROOT.resolve()
        assert payload["components"]["directories"]["project_dir"]["exists"] is True
        assert payload["components"]["directories"]["config_dir"]["exists"] is False
        assert not missing_cfg.exists()

    def test_env_var_overrides_respected(self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
        env_cfg = tmp_path / "env_cfg"
        env_proj = tmp_path / "env_proj"
        env_cfg.mkdir()
        env_proj.mkdir()

        monkeypatch.setenv("OPENCODE_CONFIG_DIR", str(env_cfg))
        monkeypatch.setenv("OPENCODE_PROJECT_DIR", str(env_proj))

        checker = health_cli.SystemHealthChecker()
        assert checker.config_dir == env_cfg.resolve()
        assert checker.project_dir == env_proj.resolve()
