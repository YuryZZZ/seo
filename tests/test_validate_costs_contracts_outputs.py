"""Offline hardening and CLI tests for scripts/validate_costs_contracts_outputs.py (TASK-209).

Covers:
- Healthy full output tree (direct API, CLI --json, and human-readable CLI)
- Missing / unreadable directories and missing required artifacts
- Null-byte path rejection across all path parameters
- Corrupt JSON and non-finite JSON constants (NaN / Infinity / -Infinity)
- Non-dict / non-list / bool / wrong-type nested payloads (zero TypeError/AttributeError)
- Corrupt or missing services.yaml handling
- Threshold, service coverage, hard gap, and draft count failure paths

Strictly offline/local (zero GCP, zero external network, zero paid APIs).
"""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path
from typing import Any, Dict

import pytest

from scripts import validate_costs_contracts_outputs as validator


def _write_json(path: Path, data: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2), encoding="utf-8")


def _build_healthy_fixture(root: Path) -> Dict[str, Path]:
    framework_json = root / "output" / "costs_contracts_framework_100k.json"
    full_scale_dir = root / "output" / "full_scale"
    drafts_dir = root / "output" / "site_100k"
    impl_dir = root / "implementations" / "costs-contracts"
    services_yaml = root / "services.yaml"

    services = ["adjudication", "payment_notices"]
    services_yaml.write_text(
        "services:\n  adjudication:\n    name: Adjudication\n  payment_notices:\n    name: Payment Notices\n",
        encoding="utf-8",
    )

    _write_json(
        framework_json,
        {
            "keyword_universe": [f"kw-{i}" for i in range(15)],
            "research_dossier": {
                "topics": [f"topic-{i}" for i in range(4)],
                "service_page_topic_keyword_map": [
                    {"service_name": svc, "topic": "topic-0"} for svc in services
                ],
            },
        },
    )
    _write_json(
        full_scale_dir / "summary.json",
        {"counts": {"keywords": 15, "topics": 4, "gaps": 0}},
    )
    _write_json(
        full_scale_dir / "service_structure_map.json",
        {"services": [{"service_name": svc} for svc in services]},
    )
    _write_json(full_scale_dir / "coverage_gap_report.json", {"warnings": []})
    _write_json(full_scale_dir / "production_exports" / "site_map.json", {"pages": []})
    _write_json(
        full_scale_dir / "production_exports" / "service_topic_keyword_map.json",
        [{"service": "adjudication"}],
    )
    _write_json(full_scale_dir / "production_exports" / "page_blueprints.json", {"blueprints": []})
    _write_json(drafts_dir / "_manifest.json", {"draft_count": 12})
    _write_json(
        impl_dir / "IMPLEMENTATION_MANIFEST.json",
        {"counts": {"keywords": 15, "topics": 4}},
    )

    return {
        "framework_json": framework_json,
        "full_scale_dir": full_scale_dir,
        "drafts_dir": drafts_dir,
        "implementation_dir": impl_dir,
        "services_yaml": services_yaml,
    }


class TestValidateCostsContractsOutputs:
    def test_healthy_outputs_pass_api_and_cli_json_and_human(self, tmp_path: Path) -> None:
        paths = _build_healthy_fixture(tmp_path)
        report = validator.validate_outputs(
            framework_json=paths["framework_json"],
            full_scale_dir=paths["full_scale_dir"],
            drafts_dir=paths["drafts_dir"],
            implementation_dir=paths["implementation_dir"],
            min_keywords=10,
            min_topics=3,
            services_yaml=paths["services_yaml"],
        )
        assert report["ok"] is True
        assert report["status"] == "success"
        assert report["zero_gcp"] is True
        assert report["errors"] == []
        assert report["warnings"] == []
        assert all(c["ok"] is True for c in report["check_results"])
        assert report["checks"]["framework_keywords"] == 15
        assert report["checks"]["framework_topics"] == 4
        assert report["checks"]["draft_count"] == 12

        # Subprocess CLI --json
        script_path = Path(validator.__file__).resolve()
        cli_args = [
            sys.executable,
            str(script_path),
            "--framework-json",
            str(paths["framework_json"]),
            "--full-scale-dir",
            str(paths["full_scale_dir"]),
            "--drafts-dir",
            str(paths["drafts_dir"]),
            "--implementation-dir",
            str(paths["implementation_dir"]),
            "--services-yaml",
            str(paths["services_yaml"]),
            "--min-keywords",
            "10",
            "--min-topics",
            "3",
        ]
        proc_json = subprocess.run(cli_args + ["--json"], capture_output=True, text=True, timeout=20)
        assert proc_json.returncode == 0, proc_json.stderr
        parsed = json.loads(
            proc_json.stdout,
            parse_constant=lambda tok: (_ for _ in ()).throw(AssertionError(f"Non-finite token: {tok}")),
        )
        assert parsed["ok"] is True
        assert parsed["zero_gcp"] is True
        assert isinstance(parsed["check_results"], list) and len(parsed["check_results"]) >= 8

        # Subprocess CLI human mode
        proc_human = subprocess.run(cli_args, capture_output=True, text=True, timeout=20)
        assert proc_human.returncode == 0, proc_human.stderr
        assert "PASS" in proc_human.stdout
        assert "zero_gcp=True" in proc_human.stdout

    def test_missing_directory_returns_clean_error_and_exit_1(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        missing = tmp_path / "does_not_exist"
        rc = validator.main(
            [
                "--framework-json",
                str(missing / "framework.json"),
                "--full-scale-dir",
                str(missing / "full_scale"),
                "--drafts-dir",
                str(missing / "drafts"),
                "--no-implementation-dir",
                "--json",
            ]
        )
        assert rc == 1
        out = json.loads(capsys.readouterr().out)
        assert out["ok"] is False
        assert out["status"] == "error"
        assert out["zero_gcp"] is True
        assert any(e.startswith("missing_required_file:") for e in out["errors"])

    @pytest.mark.parametrize(
        "bad_field",
        ["framework_json", "full_scale_dir", "drafts_dir", "implementation_dir", "services_yaml"],
    )
    def test_null_byte_paths_rejected_without_raising(self, tmp_path: Path, bad_field: str) -> None:
        paths = _build_healthy_fixture(tmp_path)
        paths[bad_field] = Path(f"{tmp_path}/bad\x00path")
        report = validator.validate_outputs(
            framework_json=paths["framework_json"],
            full_scale_dir=paths["full_scale_dir"],
            drafts_dir=paths["drafts_dir"],
            implementation_dir=paths["implementation_dir"],
            min_keywords=1,
            min_topics=1,
            services_yaml=paths["services_yaml"],
        )
        assert report["ok"] is False
        assert f"invalid_path_null_byte:{bad_field}" in report["errors"]

    @pytest.mark.parametrize(
        "bad_json,expected_substr",
        [
            ("{truncated", "invalid_json:"),
            ('{"counts": {"keywords": NaN, "topics": 4, "gaps": 0}}', "non_finite_json_constant:NaN"),
            ('{"counts": {"keywords": Infinity, "topics": 4, "gaps": 0}}', "non_finite_json_constant:Infinity"),
            ('{"counts": {"keywords": -Infinity, "topics": 4, "gaps": 0}}', "non_finite_json_constant:-Infinity"),
            ("[1, 2, 3]", "non_object_json:"),
        ],
    )
    def test_corrupt_non_finite_and_non_object_json_handled_cleanly(
        self, tmp_path: Path, bad_json: str, expected_substr: str
    ) -> None:
        paths = _build_healthy_fixture(tmp_path)
        (paths["full_scale_dir"] / "summary.json").write_text(bad_json, encoding="utf-8")

        report = validator.validate_outputs(
            framework_json=paths["framework_json"],
            full_scale_dir=paths["full_scale_dir"],
            drafts_dir=paths["drafts_dir"],
            implementation_dir=paths["implementation_dir"],
            min_keywords=1,
            min_topics=1,
            services_yaml=paths["services_yaml"],
        )
        assert report["ok"] is False
        assert any(expected_substr in err for err in report["errors"]), report["errors"]

    def test_corrupt_production_export_and_impl_manifest_caught(self, tmp_path: Path) -> None:
        paths = _build_healthy_fixture(tmp_path)
        (paths["full_scale_dir"] / "production_exports" / "page_blueprints.json").write_text(
            '{"score": NaN}', encoding="utf-8"
        )
        r1 = validator.validate_outputs(
            framework_json=paths["framework_json"],
            full_scale_dir=paths["full_scale_dir"],
            drafts_dir=paths["drafts_dir"],
            implementation_dir=paths["implementation_dir"],
            min_keywords=1,
            min_topics=1,
            services_yaml=paths["services_yaml"],
        )
        assert r1["ok"] is False
        assert any("page_blueprints.json" in err for err in r1["errors"])

        # Fix export, corrupt implementation manifest
        _write_json(paths["full_scale_dir"] / "production_exports" / "page_blueprints.json", {"blueprints": []})
        (paths["implementation_dir"] / "IMPLEMENTATION_MANIFEST.json").write_text("{bad", encoding="utf-8")
        r2 = validator.validate_outputs(
            framework_json=paths["framework_json"],
            full_scale_dir=paths["full_scale_dir"],
            drafts_dir=paths["drafts_dir"],
            implementation_dir=paths["implementation_dir"],
            min_keywords=1,
            min_topics=1,
            services_yaml=paths["services_yaml"],
        )
        assert r2["ok"] is False
        assert any("IMPLEMENTATION_MANIFEST.json" in err for err in r2["errors"])

    def test_malformed_nested_types_and_bool_counts_never_crash(self, tmp_path: Path) -> None:
        paths = _build_healthy_fixture(tmp_path)
        _write_json(
            paths["framework_json"],
            {
                "keyword_universe": "not-a-list",
                "research_dossier": None,
            },
        )
        _write_json(
            paths["full_scale_dir"] / "summary.json",
            {"counts": {"keywords": True, "topics": "bad", "gaps": False}},
        )
        _write_json(
            paths["full_scale_dir"] / "service_structure_map.json",
            {"services": [None, 123, {"service_name": ["unhashable"]}]},
        )
        _write_json(paths["full_scale_dir"] / "coverage_gap_report.json", {"warnings": 42})
        _write_json(paths["drafts_dir"] / "_manifest.json", {"draft_count": True})

        report = validator.validate_outputs(
            framework_json=paths["framework_json"],
            full_scale_dir=paths["full_scale_dir"],
            drafts_dir=paths["drafts_dir"],
            implementation_dir=None,
            min_keywords=5,
            min_topics=2,
            services_yaml=paths["services_yaml"],
        )
        assert report["ok"] is False
        assert "invalid_field_type:framework.keyword_universe:str" in report["errors"]
        assert "invalid_summary_count:keywords" in report["errors"]
        assert "invalid_summary_count:topics" in report["errors"]
        assert "invalid_summary_count:gaps" in report["errors"]
        assert "invalid_draft_count" in report["errors"]
        assert "gap_report_warnings_non_list:int" in report["warnings"]
        # Strict JSON serializability check
        json.dumps(report, allow_nan=False)

    def test_corrupt_and_missing_services_yaml(self, tmp_path: Path) -> None:
        paths = _build_healthy_fixture(tmp_path)
        paths["services_yaml"].write_text("services: [unclosed", encoding="utf-8")
        r_bad = validator.validate_outputs(
            framework_json=paths["framework_json"],
            full_scale_dir=paths["full_scale_dir"],
            drafts_dir=paths["drafts_dir"],
            implementation_dir=None,
            min_keywords=1,
            min_topics=1,
            services_yaml=paths["services_yaml"],
        )
        assert r_bad["ok"] is False
        assert any(e.startswith("invalid_services_yaml:") for e in r_bad["errors"])

        paths["services_yaml"].unlink()
        r_missing = validator.validate_outputs(
            framework_json=paths["framework_json"],
            full_scale_dir=paths["full_scale_dir"],
            drafts_dir=paths["drafts_dir"],
            implementation_dir=None,
            min_keywords=1,
            min_topics=1,
            services_yaml=paths["services_yaml"],
        )
        assert r_missing["ok"] is True
        assert any(w.startswith("services_yaml_missing:") for w in r_missing["warnings"])

    def test_threshold_gap_and_service_coverage_failures(self, tmp_path: Path) -> None:
        paths = _build_healthy_fixture(tmp_path)
        _write_json(
            paths["full_scale_dir"] / "summary.json",
            {"counts": {"keywords": 5, "topics": 1, "gaps": 3}},
        )
        _write_json(paths["drafts_dir"] / "_manifest.json", {"draft_count": 0})
        _write_json(paths["full_scale_dir"] / "service_structure_map.json", {"services": []})

        report = validator.validate_outputs(
            framework_json=paths["framework_json"],
            full_scale_dir=paths["full_scale_dir"],
            drafts_dir=paths["drafts_dir"],
            implementation_dir=paths["implementation_dir"],
            min_keywords=50,
            min_topics=10,
            services_yaml=paths["services_yaml"],
        )
        assert report["ok"] is False
        assert "keywords_below_threshold:15<50" in report["errors"]
        assert "topics_below_threshold:4<10" in report["errors"]
        assert "hard_gaps_present:3" in report["errors"]
        assert "draft_count_zero" in report["errors"]
        assert any(e.startswith("full_scale_missing_services:") for e in report["errors"])
