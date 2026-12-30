"""Tests for first-party evidence injection in `local_generate_article.py` (TASK-267).

Verifies:
- `--evidence-file <path.json>` + `--site-url <url>` load & normalize via `site_discovery`
- Real cited first-party proof points are injected into `L1-000` & `L4-904` and rendered
  directly into BOTH `article.md` AND `article.html`
- `summary.json` and `audit_and_score.json` record `l4_904_status`, `evidence_items_used`,
  `l6_501_evidence_readiness`, and `l6_502_publish_gate` (`READY_FOR_HUMAN_REVIEW` vs `BLOCKED`,
  never auto-published)
- Strict RFC-8259 JSON (`NaN`/`Infinity` rejection), null-byte/`..` traversal guards, and
  guarded `--site-url` validation

Strictly offline/local (zero GCP, zero external network, zero paid APIs).
"""

from __future__ import annotations

import importlib.util
import json
from pathlib import Path
import subprocess
import sys
from typing import Any

import pytest

SCRIPTS_DIR = Path(__file__).resolve().parents[1] / "scripts"
GEN_SCRIPT = SCRIPTS_DIR / "local_generate_article.py"


def _load_mod() -> Any:
    spec = importlib.util.spec_from_file_location("wf_local_gen_ev_test", str(GEN_SCRIPT))
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _reject_non_finite(token: str) -> Any:
    raise ValueError(f"Non-finite constant in JSON output: {token}")


def _sample_verified_evidence() -> dict[str, Any]:
    return {
        "first_party_evidence": [
            {
                "type": "credential",
                "statement": "Regulated by the Association of Costs Lawyers (ACL) with 18 years of High Court litigation experience.",
                "source": "https://acme-costs.co.uk/about",
                "verified": True,
            },
            {
                "type": "measurement",
                "statement": "Average 84.2% costs recovery achieved across 312 commercial detailed assessments in 2025.",
                "source": "https://acme-costs.co.uk/2025-recovery-audit",
                "verified": True,
            },
            {
                "type": "case_study",
                "statement": "Secured £420,000 Precedent H budget approval in a multi-track construction dispute within 10 working days.",
                "source": "https://acme-costs.co.uk/case-studies/construction-budget",
                "verified": True,
            },
            {
                "type": "pricing",
                "statement": "Fixed-fee Precedent H drafting starts at £1,450 + VAT with 48-hour initial turnaround.",
                "source": "https://acme-costs.co.uk/pricing",
                "verified": True,
            },
        ]
    }


def test_cli_with_verified_evidence_renders_in_md_and_html_and_passes_gates(tmp_path: Path) -> None:
    ev_file = tmp_path / "evidence.json"
    ev_file.write_text(
        json.dumps(_sample_verified_evidence(), indent=2, allow_nan=False),
        encoding="utf-8",
    )
    out_dir = tmp_path / "deliverable"

    proc = subprocess.run(
        [
            sys.executable,
            str(GEN_SCRIPT),
            "--keyword",
            "Precedent H costs budgeting UK",
            "--location",
            "United Kingdom",
            "--site-url",
            "https://acme-costs.co.uk",
            "--evidence-file",
            str(ev_file),
            "--output-dir",
            str(out_dir),
            "--dry-run",
        ],
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=False,
    )
    assert proc.returncode == 0, proc.stderr or proc.stdout

    cli_summary = json.loads(proc.stdout, parse_constant=_reject_non_finite)
    summary_json = json.loads(
        (out_dir / "summary.json").read_text(encoding="utf-8"),
        parse_constant=_reject_non_finite,
    )
    audit_json = json.loads(
        (out_dir / "audit_and_score.json").read_text(encoding="utf-8"),
        parse_constant=_reject_non_finite,
    )
    bundle_json = json.loads(
        (out_dir / "deliverable_bundle.json").read_text(encoding="utf-8"),
        parse_constant=_reject_non_finite,
    )
    article_md = (out_dir / "article.md").read_text(encoding="utf-8")
    article_html = (out_dir / "article.html").read_text(encoding="utf-8")

    # 1. L1-000 and L4-904 carry real normalized first-party evidence
    l1_000 = bundle_json["fields"]["L1-000"]
    assert isinstance(l1_000, dict)
    assert len(l1_000["first_party_evidence"]) == 4
    l4_904 = str(bundle_json["fields"]["L4-904"])
    assert "INSUFFICIENT_EVIDENCE" not in l4_904

    # 2. Both article.md AND article.html render every real proof statement & cited source
    for item in _sample_verified_evidence()["first_party_evidence"]:
        assert item["statement"] in l4_904
        assert item["source"] in l4_904
        assert item["statement"] in article_md
        assert item["source"] in article_md
        assert item["statement"] in article_html
        assert item["source"] in article_html

    # 3. summary.json, CLI stdout, and audit_and_score.json record passing evidence gates (never auto-published)
    for report in (cli_summary, summary_json, audit_json):
        assert report["l4_904_status"] == "PASS"
        assert report["evidence_items_used"] == 4
        assert report["l6_502_publish_gate"] == "READY_FOR_HUMAN_REVIEW"
        assert report["l6_502_publish_gate"] != "PUBLISHED"
        readiness = report["l6_501_evidence_readiness"]
        assert readiness["status"] == "PASS"
        assert readiness["score"] == 100.0
        assert readiness["verified_count"] == 4
        assert readiness["grounded_in_l4_904"] is True
        assert readiness["sources_count"] == 4


def test_without_evidence_marks_insufficient_and_blocks_publish_gate(tmp_path: Path) -> None:
    mod = _load_mod()
    out_dir = tmp_path / "no_ev"

    summary = mod.generate_single_article(
        keyword="commercial legal costs assessment",
        location="United Kingdom",
        site_url="https://acme-costs.co.uk",
        output_dir=out_dir,
        dry_run=True,
    )
    audit_json = json.loads(
        (out_dir / "audit_and_score.json").read_text(encoding="utf-8"),
        parse_constant=_reject_non_finite,
    )
    summary_json = json.loads(
        (out_dir / "summary.json").read_text(encoding="utf-8"),
        parse_constant=_reject_non_finite,
    )

    for report in (summary, summary_json, audit_json):
        assert report["l4_904_status"] == "INSUFFICIENT_EVIDENCE"
        assert report["evidence_items_used"] == 0
        assert report["l6_501_evidence_readiness"]["status"] == "FAIL"
        assert report["l6_501_evidence_readiness"]["verified_count"] == 0
        assert report["l6_502_publish_gate"] == "BLOCKED"


def test_unverified_or_under_threshold_evidence_stays_blocked(tmp_path: Path) -> None:
    mod = _load_mod()
    ev_file = tmp_path / "partial.json"
    ev_file.write_text(
        json.dumps(
            [
                {
                    "type": "credential",
                    "statement": "ISO 9001 certified practice since 2019.",
                    "source": "https://acme-costs.co.uk/iso",
                    "verified": True,
                },
                {
                    "type": "measurement",
                    "statement": "Unverified draft claim waiting for confirmation.",
                    "source": "https://acme-costs.co.uk/draft",
                    "verified": False,
                },
                {
                    "type": "pricing",
                    "statement": "Claim with no source URL or document.",
                    "source": "",
                },
            ],
            allow_nan=False,
        ),
        encoding="utf-8",
    )

    summary = mod.generate_single_article(
        keyword="legal costs drafting",
        site_url="https://acme-costs.co.uk",
        output_dir=tmp_path / "out_partial",
        evidence_file=ev_file,
        dry_run=True,
    )
    assert summary["l4_904_status"] == "INSUFFICIENT_EVIDENCE"
    assert summary["l6_501_evidence_readiness"]["verified_count"] == 1
    assert summary["l6_501_evidence_readiness"]["status"] == "FAIL"
    assert summary["l6_502_publish_gate"] == "BLOCKED"


@pytest.mark.parametrize(
    "raw_json",
    [
        '{"first_party_evidence": [{"statement": "A", "source": "B", "confidence": NaN}]}',
        '{"first_party_evidence": [{"statement": "A", "source": "B", "confidence": Infinity}]}',
        '{"first_party_evidence": [{"statement": "A", "source": "B", "confidence": -Infinity}]}',
        "{corrupt json",
        '"just-a-string"',
    ],
)
def test_evidence_file_rejects_non_finite_and_corrupt_json(tmp_path: Path, raw_json: str) -> None:
    mod = _load_mod()
    bad_file = tmp_path / "bad_evidence.json"
    bad_file.write_text(raw_json, encoding="utf-8")

    with pytest.raises(ValueError):
        mod.load_and_normalize_evidence(evidence_file=bad_file)


@pytest.mark.parametrize(
    "bad_path",
    [
        "",
        "   ",
        "evidence\x00.json",
        "evidence\n.json",
        "../outside_evidence.json",
    ],
)
def test_evidence_file_rejects_null_byte_control_chars_and_traversal(bad_path: str) -> None:
    mod = _load_mod()
    with pytest.raises(ValueError):
        mod.load_and_normalize_evidence(evidence_file=bad_path)


@pytest.mark.parametrize(
    "bad_url",
    [
        "http://[::1",
        "https://example.com:99999/path",
        "https://example.com:notaport/path",
        "javascript:alert(1)",
        "https://example.com/\x00evil",
    ],
)
def test_site_url_rejects_malformed_urls(tmp_path: Path, bad_url: str) -> None:
    mod = _load_mod()
    with pytest.raises(ValueError):
        mod.generate_single_article(
            keyword="seo test",
            site_url=bad_url,
            output_dir=tmp_path / "out_bad_url",
            dry_run=True,
        )
