"""Unit & CLI tests for stdlib-only langflow_seo_app.human_review."""
from __future__ import annotations

import ast
import hashlib
import json
import sys
import zipfile
from pathlib import Path
from typing import Any

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from langflow_seo_app import human_review as hr
from langflow_seo_app.shared.column_registry import ACTIVE_FIELD_ORDER
from langflow_seo_app.shared.excel_exporter import export_csv_bytes, export_xlsx_bytes


def _write_synthetic_pack(
    pack_dir: Path,
    *,
    form_html: str = '<form class="enquiry-form" method="post" action="https://api.example.com/enquiry"><button type="submit">Send</button></form>',
    visual_html: str = '<!-- visual-placement: L5-902 | hero | slot=L5-902-hero -->\n<figure data-field="L5-902" data-slot="L5-902-hero"><img src="https://cdn.example.com/hero.png" alt="Hero"><figcaption>Hero</figcaption></figure>',
    schema_extra: dict[str, Any] | None = None,
) -> None:
    pack_dir.mkdir(parents=True, exist_ok=True)
    html_doc = (
        "<!DOCTYPE html>\n"
        '<html lang="en">\n'
        "<head>\n"
        '<meta charset="utf-8">\n'
        "<title>Enterprise Cloud Governance &amp; FinOps Guide</title>\n"
        '<meta name="description" content="Practical cloud governance and FinOps architecture for SaaS teams.">\n'
        '<link rel="canonical" href="https://example.com/cloud-governance">\n'
        "</head>\n"
        "<body>\n"
        "<header><h1>Enterprise Cloud Governance</h1></header>\n"
        f"<main><article>\n{visual_html}\n"
        f'<section id="request-review"><h2>Request Review</h2>{form_html}</section>\n'
        "</article></main>\n"
        "</body>\n</html>\n"
    )
    (pack_dir / "article.html").write_text(html_doc, encoding="utf-8")
    (pack_dir / "article.md").write_text("# Enterprise Cloud Governance\n\nClean body content.\n", encoding="utf-8")
    faqs = [{"q": f"Question {i}?", "a": f"Answer {i}."} for i in range(1, 11)]
    (pack_dir / "faq_10_deep.json").write_text(json.dumps(faqs, indent=2), encoding="utf-8")

    graph = [
        {"@type": "Organization", "name": "Example Corp"},
        {"@type": "WebPage", "name": "Enterprise Cloud Governance"},
    ]
    if schema_extra:
        graph.append(schema_extra)
    schema = {"@context": "https://schema.org", "@graph": graph}
    (pack_dir / "schema_graph.json").write_text(json.dumps(schema, indent=2), encoding="utf-8")

    audit = {
        "passed": True,
        "score_0_100": 98,
        "issues": [],
        "warnings": ["Minor reading-time advisory"],
    }
    (pack_dir / "html_audit_report.json").write_text(json.dumps(audit, indent=2), encoding="utf-8")

    headers = list(ACTIVE_FIELD_ORDER) + ["html_audit_score", "publish_status", "pipeline_status"]
    row = [f"val-{i}" for i in range(60)] + ["98", "AWAITING_HUMAN_REVIEW", "PASS"]
    (pack_dir / "webpage_63col.csv").write_bytes(export_csv_bytes(headers, [row]))
    (pack_dir / "webpage_63col.xlsx").write_bytes(export_xlsx_bytes(headers, [row]))


def _write_synthetic_report(report_path: Path, **overrides: Any) -> None:
    payload: dict[str, Any] = {
        "all_passed": True,
        "columns_filled": 60,
        "empty_columns": [],
        "l6_501": {"status": "PASS", "audit_verdict": "PASS"},
        "html_audit": {"passed": True, "score_0_100": 98},
        "l6_502": {
            "status": "OK",
            "publish_status": "AWAITING_HUMAN_REVIEW",
            "gate_findings": [],
            "human_review": {"required": True, "approved_by": "", "approved_at": ""},
        },
    }
    payload.update(overrides)
    report_path.write_text(json.dumps(payload, indent=2), encoding="utf-8")


def _snapshot_pack_bytes(pack_dir: Path) -> dict[str, bytes]:
    return {fname: (pack_dir / fname).read_bytes() for fname in hr.PACK_FILES}


def test_human_review_is_stdlib_only() -> None:
    src = Path(hr.__file__).read_text(encoding="utf-8")
    tree = ast.parse(src)
    imported: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            imported.update(a.name.split(".")[0] for a in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module:
            imported.add(node.module.split(".")[0])
    assert imported - {"langflow_seo_app"} <= sys.stdlib_module_names


def test_inspect_pack_valid_synthetic_and_optional_live_pack(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    pack_dir = tmp_path / "pack"
    report_path = tmp_path / "report.json"
    _write_synthetic_pack(pack_dir)
    _write_synthetic_report(report_path)

    before_bytes = _snapshot_pack_bytes(pack_dir)

    rc_json = hr.main(
        ["inspect-pack", "--pack-dir", str(pack_dir), "--report-json", str(report_path), "--json"]
    )
    out_json = json.loads(capsys.readouterr().out)
    assert rc_json == 0
    assert out_json["pack_dir_exists"] is True
    assert out_json["missing_files"] == []
    assert set(out_json["pack_sha256"].keys()) == set(hr.PACK_FILES)
    for fname, raw in before_bytes.items():
        assert out_json["pack_sha256"][fname] == hashlib.sha256(raw).hexdigest()

    assert out_json["html"]["title"] == "Enterprise Cloud Governance & FinOps Guide"
    assert out_json["html"]["meta_description"] == "Practical cloud governance and FinOps architecture for SaaS teams."
    assert out_json["html"]["h1"] == "Enterprise Cloud Governance"
    assert out_json["html"]["canonical_url"] == "https://example.com/cloud-governance"

    assert out_json["intake_wiring"]["status"] == "live"
    assert out_json["intake_wiring"]["is_live"] is True
    assert out_json["intake_wiring"]["action"] == "https://api.example.com/enquiry"

    assert out_json["visual_slots"]["populated_slots"] == ["L5-902-hero"]
    assert out_json["visual_slots"]["has_placeholders"] is False
    assert out_json["visual_slots"]["placeholder_count"] == 0

    assert out_json["faq_count"] == 10
    assert out_json["schema_null_count"] == 0
    assert out_json["html_audit"]["passed"] is True
    assert out_json["html_audit"]["score"] == 98
    assert out_json["html_audit"]["issues"] == []
    assert out_json["html_audit"]["warnings"] == ["Minor reading-time advisory"]
    assert out_json["report"]["l6_501"]["audit_verdict"] == "PASS"
    assert out_json["report"]["l6_502"]["publish_status"] == "AWAITING_HUMAN_REVIEW"

    # Markdown mode + verify read-only (no approval_manifest.json written)
    rc_md = hr.main(["inspect-pack", "--pack-dir", str(pack_dir), "--report-json", str(report_path)])
    md_out = capsys.readouterr().out
    assert rc_md == 0
    assert "# Human Review Pack Inspection" in md_out
    assert "Enterprise Cloud Governance" in md_out
    assert "AWAITING_HUMAN_REVIEW" in md_out
    assert not (pack_dir / "approval_manifest.json").exists()
    assert _snapshot_pack_bytes(pack_dir) == before_bytes

    # Optional read-only check on live pack if present in workspace (never fail if absent)
    live_pack = REPO_ROOT / "output" / "live_chain_c10_saas" / "pack"
    if live_pack.is_dir():
        live_report = live_pack.parent / "report.json"
        live_info = hr.inspect_pack(live_pack, report_json=live_report if live_report.is_file() else None)
        assert live_info["pack_dir_exists"] is True
        assert isinstance(live_info["pack_sha256"], dict)


@pytest.mark.parametrize(
    ("form_html", "expected_status", "expected_reason"),
    [
        ('<form method="post" action=""></form>', "placeholder", "empty_action"),
        (
            '<form method="post" action="" data-endpoint-status="connect-cms-form-endpoint"></form>',
            "placeholder",
            "connect_cms_form_endpoint",
        ),
        ('<form method="post"></form>', "placeholder", "missing_action"),
        ('<form method="post" action="#request-review"></form>', "placeholder", "self_link"),
        ('<form method="post" action="#"></form>', "placeholder", "self_link"),
        ('<form method="post" action="/api/intake"></form>', "live", "live_endpoint"),
    ],
)
def test_inspect_pack_detects_intake_wiring_and_visual_placeholders(
    tmp_path: Path,
    form_html: str,
    expected_status: str,
    expected_reason: str,
) -> None:
    pack_dir = tmp_path / "pack"
    visual_html = (
        "<!-- VISUAL SLOT: hero diagram pending -->\n"
        "<!-- visual-placement: L5-903 | editorial_illustration | slot=L5-903-1 -->\n"
        '<div data-slot="diagram-2"></div>\n'
        "<!-- -->\n"
        "<!-- placeholder chart -->\n"
    )
    _write_synthetic_pack(pack_dir, form_html=form_html, visual_html=visual_html)

    info = hr.inspect_pack(pack_dir)
    assert info["intake_wiring"]["status"] == expected_status
    assert info["intake_wiring"]["reason"] == expected_reason
    assert info["intake_wiring"]["is_live"] is (expected_status == "live")

    vs = info["visual_slots"]
    assert vs["has_placeholders"] is True
    assert vs["placeholder_count"] == 5
    assert len(vs["visual_slot_comments"]) == 1
    assert len(vs["unpopulated_visual_placement_comments"]) == 1
    assert vs["empty_data_slots"] == ["diagram-2"]
    assert len(vs["empty_placeholder_comments"]) == 2


def test_approve_builds_manifest_and_bundle_zip_and_verify_passes(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    pack_dir = tmp_path / "pack"
    report_path = tmp_path / "e2e_report.json"
    bundle_zip = tmp_path / "dist" / "publish_bundle.zip"
    _write_synthetic_pack(pack_dir)
    _write_synthetic_report(report_path)

    before_bytes = _snapshot_pack_bytes(pack_dir)

    rc = hr.main(
        [
            "approve",
            "--pack-dir",
            str(pack_dir),
            "--report-json",
            str(report_path),
            "--approved-by",
            "Jane Reviewer",
            "--notes",
            "Checked copy, links, and schema.",
            "--bundle-zip",
            str(bundle_zip),
            "--json",
        ]
    )
    approve_out = json.loads(capsys.readouterr().out)
    assert rc == 0
    assert approve_out["approved"] is True
    assert approve_out["publish_status"] == "APPROVED_FOR_PUBLISH"

    # Original 7 files remain byte-for-byte untouched
    assert _snapshot_pack_bytes(pack_dir) == before_bytes

    manifest_path = pack_dir / "approval_manifest.json"
    assert manifest_path.is_file()
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    assert manifest["publish_status"] == "APPROVED_FOR_PUBLISH"
    assert manifest["approved_by"] == "Jane Reviewer"
    assert manifest["approved_at"].endswith("Z")
    assert manifest["notes"] == "Checked copy, links, and schema."
    assert set(manifest["pack_sha256"].keys()) == set(hr.PACK_FILES)
    assert manifest["report_sha256"] == hashlib.sha256(report_path.read_bytes()).hexdigest()
    assert manifest["pack_validation_summary"]["passed"] is True
    assert manifest["e2e_report_summary"]["passed"] is True

    # Bundle zip contains all 9 expected members with matching bytes
    assert bundle_zip.is_file()
    expected_members = set(hr.PACK_FILES) | {"approval_manifest.json", "report.json"}
    with zipfile.ZipFile(bundle_zip, "r") as zf:
        names = zf.namelist()
        assert len(names) == 9
        assert set(names) == expected_members
        for fname in hr.PACK_FILES:
            assert zf.read(fname) == before_bytes[fname]
        assert zf.read("approval_manifest.json") == manifest_path.read_bytes()
        assert zf.read("report.json") == report_path.read_bytes()

    # verify-approval exits 0
    rc_verify = hr.main(["verify-approval", "--pack-dir", str(pack_dir), "--json"])
    verify_out = json.loads(capsys.readouterr().out)
    assert rc_verify == 0
    assert verify_out["verified"] is True
    assert verify_out["missing_files"] == []
    assert verify_out["tampered_files"] == []
    assert verify_out["failures"] == []


def test_verify_approval_fails_on_tampered_byte_and_missing_file(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    pack_dir = tmp_path / "pack"
    report_path = tmp_path / "report.json"
    _write_synthetic_pack(pack_dir)
    _write_synthetic_report(report_path)

    assert hr.main(
        [
            "approve",
            "--pack-dir",
            str(pack_dir),
            "--report-json",
            str(report_path),
            "--approved-by",
            "Jane Reviewer",
        ]
    ) == 0
    capsys.readouterr()

    # 1) Tamper 1 byte in article.html -> exit 1 naming article.html
    html_path = pack_dir / "article.html"
    raw = bytearray(html_path.read_bytes())
    raw[-2] = ord("X") if raw[-2] != ord("X") else ord("Y")
    html_path.write_bytes(bytes(raw))

    rc_tamper = hr.main(["verify-approval", "--pack-dir", str(pack_dir), "--json"])
    tamper_out = json.loads(capsys.readouterr().out)
    assert rc_tamper == 1
    assert tamper_out["verified"] is False
    assert "article.html" in tamper_out["tampered_files"]
    assert any("article.html" in msg for msg in tamper_out["failures"])

    # Markdown output also names article.html
    rc_tamper_md = hr.main(["verify-approval", "--pack-dir", str(pack_dir)])
    tamper_md = capsys.readouterr().out
    assert rc_tamper_md == 1
    assert "article.html" in tamper_md

    # 2) Delete 1 file -> exit 1 naming missing file
    (pack_dir / "webpage_63col.csv").unlink()
    rc_missing = hr.main(["verify-approval", "--pack-dir", str(pack_dir), "--json"])
    missing_out = json.loads(capsys.readouterr().out)
    assert rc_missing == 1
    assert missing_out["verified"] is False
    assert "webpage_63col.csv" in missing_out["missing_files"]
    assert any("webpage_63col.csv" in msg for msg in missing_out["failures"])


def test_approve_refuses_blocked_findings_failed_pack_and_blank_approver(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    # 1) BLOCKED report
    pack1 = tmp_path / "pack1"
    rep1 = tmp_path / "rep1.json"
    zip1 = tmp_path / "out1.zip"
    _write_synthetic_pack(pack1)
    _write_synthetic_report(
        rep1,
        l6_502={"status": "OK", "publish_status": "BLOCKED", "gate_findings": ["HTML: broken link"]},
    )
    rc1 = hr.main(
        [
            "approve",
            "--pack-dir",
            str(pack1),
            "--report-json",
            str(rep1),
            "--approved-by",
            "Jane Reviewer",
            "--bundle-zip",
            str(zip1),
            "--json",
        ]
    )
    out1 = json.loads(capsys.readouterr().out)
    assert rc1 == 1
    assert out1["approved"] is False
    assert not (pack1 / "approval_manifest.json").exists()
    assert not zip1.exists()

    # 2) Non-empty gate_findings even with AWAITING_HUMAN_REVIEW
    pack2 = tmp_path / "pack2"
    rep2 = tmp_path / "rep2.json"
    _write_synthetic_pack(pack2)
    _write_synthetic_report(
        rep2,
        l6_502={
            "status": "OK",
            "publish_status": "AWAITING_HUMAN_REVIEW",
            "gate_findings": ["L6-501.claim_check: unverified stat"],
        },
    )
    rc2 = hr.main(
        [
            "approve",
            "--pack-dir",
            str(pack2),
            "--report-json",
            str(rep2),
            "--approved-by",
            "Jane Reviewer",
            "--json",
        ]
    )
    out2 = json.loads(capsys.readouterr().out)
    assert rc2 == 1
    assert out2["approved"] is False
    assert any("gate_findings" in r for r in out2["reasons"])
    assert not (pack2 / "approval_manifest.json").exists()

    # 3) Failed pack_validation (null in schema_graph.json)
    pack3 = tmp_path / "pack3"
    rep3 = tmp_path / "rep3.json"
    _write_synthetic_pack(pack3, schema_extra={"@type": "Service", "price": None})
    _write_synthetic_report(rep3)
    rc3 = hr.main(
        [
            "approve",
            "--pack-dir",
            str(pack3),
            "--report-json",
            str(rep3),
            "--approved-by",
            "Jane Reviewer",
            "--json",
        ]
    )
    out3 = json.loads(capsys.readouterr().out)
    assert rc3 == 1
    assert out3["approved"] is False
    assert any("pack_validation" in r for r in out3["reasons"])
    assert not (pack3 / "approval_manifest.json").exists()

    # 4) Blank --approved-by
    pack4 = tmp_path / "pack4"
    rep4 = tmp_path / "rep4.json"
    _write_synthetic_pack(pack4)
    _write_synthetic_report(rep4)
    rc4 = hr.main(
        [
            "approve",
            "--pack-dir",
            str(pack4),
            "--report-json",
            str(rep4),
            "--approved-by",
            "   ",
            "--json",
        ]
    )
    out4 = json.loads(capsys.readouterr().out)
    assert rc4 == 1
    assert out4["approved"] is False
    assert any("approved-by" in r for r in out4["reasons"])
    assert not (pack4 / "approval_manifest.json").exists()
