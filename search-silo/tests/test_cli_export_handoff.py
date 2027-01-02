"""Offline CLI tests for `search-silo export-handoff`."""

from __future__ import annotations

import json
import os
import socket
import urllib.request
import zipfile
from pathlib import Path
from typing import Any

import pytest

from search_silo import cli as silo_cli
from search_silo import handoff_export, jobs
from search_silo.errors import SiloError
from search_silo.models import MetricRow, SerpItem, SerpResponse
from search_silo.store import Store

REPO_ROOT = Path(__file__).resolve().parents[2]
COSTS_CONTRACTS_DB_CANDIDATES = (
    REPO_ROOT / ".local_runtime" / "search_silo" / "search_silo.costsandcontracts.co.uk.db",
    REPO_ROOT / "search-silo" / "search_silo.costsandcontracts.co.uk.db",
)

CLOUD_AND_PAID_ENV_VARS: tuple[str, ...] = (
    "DATABASE_URL",
    "GCP_PROJECT",
    "GOOGLE_CLOUD_PROJECT",
    "GOOGLE_CLOUD_QUOTA_PROJECT",
    "CLOUDSDK_CORE_PROJECT",
    "VERTEX_PROJECT",
    "VERTEX_LOCATION",
    "GOOGLE_APPLICATION_CREDENTIALS",
    "GOOGLE_API_KEY",
    "OPENAI_API_KEY",
    "ANTHROPIC_API_KEY",
    "GEMINI_API_KEY",
    "PERPLEXITY_API_KEY",
    "SERPER_API_KEY",
    "SERPAPI_KEY",
    "BRAVE_SEARCH_API_KEY",
    "DATAFORSEO_LOGIN",
    "DATAFORSEO_PASSWORD",
    "OPEN_PAGERANK_API_KEY",
    "BING_WEBMASTER_API_KEY",
    "STATELESS_LLM_PROXY_API_KEY",
    "STATELESS_LLM_PROXY_URL",
    "GCS_BRIEF_BUCKET",
    "GCS_BRIEF_UPLOAD",
    "SEARCH_SILO_ENV",
    "K_SERVICE",
)


def _parse_strict_json(raw: str) -> Any:
    def _reject_constant(token: str) -> Any:
        raise ValueError(f"Non-finite JSON constant rejected: {token!r}")

    return json.loads(raw, parse_constant=_reject_constant)


@pytest.fixture()
def offline_env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    for key in CLOUD_AND_PAID_ENV_VARS:
        monkeypatch.delenv(key, raising=False)

    monkeypatch.setenv("SEARCH_SILO_ENV_FILE", os.devnull)
    monkeypatch.setenv("SEARCH_SILO_DB", str(tmp_path / "silo.db"))

    orig_create_connection = socket.create_connection

    def _block_urlopen(*args: Any, **kwargs: Any) -> Any:
        raise RuntimeError("Outbound HTTP blocked in offline export-handoff tests")

    def _block_socket(address: Any, *args: Any, **kwargs: Any) -> Any:
        host = address[0] if isinstance(address, tuple) and address else ""
        if str(host) in ("127.0.0.1", "localhost", "::1"):
            return orig_create_connection(address, *args, **kwargs)
        raise OSError(f"Outbound socket connection to {host!r} blocked in offline export-handoff tests")

    monkeypatch.setattr(urllib.request, "urlopen", _block_urlopen)
    monkeypatch.setattr(urllib.request.OpenerDirector, "open", _block_urlopen)
    monkeypatch.setattr(socket, "create_connection", _block_socket)
    return tmp_path


def _seed_synthetic_db(db_base: Path, domain: str = "acme.example.com") -> Path:
    site_db = Path(jobs.db_path_for(str(db_base), domain))
    store = Store(str(site_db), site_domain=domain)
    try:
        silo_map = {
            "schema_version": "silo-map-2027.1",
            "generated_at": "2027-01-01T10:00:00+00:00",
            "site": {
                "brand": "Acme Lofts",
                "own_domain": domain,
                "country": "gb",
                "language": "en",
                "audience": "UK homeowners booking loft conversions",
            },
            "silos": [
                {
                    "id": "silo-1",
                    "service": "Loft Conversions",
                    "commercial_tier": "Tier 1 — Core Money Silo",
                    "pillar": {
                        "title": "Loft Conversions Hub",
                        "slug": "/services/loft-conversions",
                        "canonical_url": f"https://{domain}/services/loft-conversions",
                        "primary_keyword": "loft conversions uk",
                        "intent": "transactional_pillar",
                        "query_fanout": ["how much does a loft conversion cost"],
                    },
                    "subtopics": [
                        {
                            "id": "silo-1-sub-1",
                            "title": "Dormer Loft Conversion",
                            "slug": "/services/loft-conversions/dormer",
                            "canonical_url": f"https://{domain}/services/loft-conversions/dormer",
                            "page_role": "commercial_subservice",
                            "page_type": "main_service_page",
                            "intent": "commercial",
                            "primary_keyword": "dormer loft conversion uk",
                            "secondary_keywords": ["rear dormer cost"],
                            "content_spec": {"information_gain_hooks": ["Dormer cost range"]},
                        }
                    ],
                }
            ],
            "internal_linking_graph": [
                {"from": "/services/loft-conversions", "to": "/services/loft-conversions/dormer", "rel": "pillar_to_spoke"},
            ],
        }
        store.save_silo_map(domain, "Acme Lofts", "gb", silo_map)
        store.save_serp(
            SerpResponse(
                "google",
                "serper",
                "loft conversions uk",
                items=[
                    SerpItem(1, "Rival One", "https://rival1.example/loft-conversions"),
                    SerpItem(2, "Acme Lofts", f"https://{domain}/services/loft-conversions"),
                ],
                extras={
                    "people_also_ask": ["How much does a loft conversion cost?"],
                    "related_searches": ["loft conversion prices uk"],
                },
            ),
            "gb",
            site_domain=domain,
        )
        store.save_audit(
            {
                "url": "https://rival1.example/loft-conversions",
                "domain": "rival1.example",
                "status": "ok",
                "status_code": 200,
                "word_count": 1800,
                "h2_count": 8,
                "has_author": True,
                "schema_types": ["Article"],
                "date_modified": "2026-11-15",
            }
        )
        store.save_audit(
            {
                "url": f"https://{domain}/services/loft-conversions",
                "domain": domain,
                "status": "ok",
                "status_code": 200,
                "word_count": 900,
                "h2_count": 3,
                "has_author": False,
                "schema_types": [],
            }
        )
        store.save_owned(
            f"sc-domain:{domain}",
            "gsc",
            [MetricRow(keys={"query": "loft conversions uk", "page": f"https://{domain}/services/loft-conversions"}, clicks=10, impressions=120, ctr=0.08, position=2.0)],
            start="2026-12-01",
            end="2026-12-28",
            site_domain=domain,
        )
        store.save_ai_answer(
            "loft conversions uk",
            "gemini",
            "gemini_grounded",
            "ok",
            "Answer",
            ["https://rival1.example/loft-conversions", f"https://{domain}/services/loft-conversions"],
            domain,
            site_domain=domain,
        )
        store.save_content_brief(
            domain,
            "loft conversions uk",
            "gb",
            "loft-conversions-uk",
            {
                "keyword": "loft conversions uk",
                "url_path": "/services/loft-conversions",
                "canonical_url": f"https://{domain}/services/loft-conversions",
                "page_role": "silo_hub",
                "commercial_tier": "Tier 1 — Core Money Silo",
                "information_gain_hooks": ["Cost breakdown", "Planning rules"],
            },
            {"standard": "geo-2027-v1"},
        )
        store.save_content_brief(
            domain,
            "dormer loft conversion uk",
            "gb",
            "dormer-loft-conversion-uk",
            {
                "keyword": "dormer loft conversion uk",
                "url_path": "/services/loft-conversions/dormer",
                "canonical_url": f"https://{domain}/services/loft-conversions/dormer",
                "page_role": "commercial_subservice",
                "commercial_tier": "Tier 2 — Core Spoke",
            },
            {"standard": "geo-2027-v1"},
        )
    finally:
        store.close()
    return site_db


def _find_costs_contracts_db() -> Path | None:
    for cand in COSTS_CONTRACTS_DB_CANDIDATES:
        if cand.is_file():
            return cand
    return None


def test_cli_export_handoff_synthetic_db(
    offline_env: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    domain = "acme.example.com"
    db_base = offline_env / "silo.db"
    _seed_synthetic_db(db_base, domain=domain)
    out_dir = offline_env / "handoff_out"
    out_dir.mkdir(parents=True, exist_ok=True)
    unrelated_file = out_dir / "keep_me.txt"
    unrelated_file.write_text("do not delete", encoding="utf-8")

    rc = silo_cli.main(
        ["--db", str(db_base), "export-handoff", "--own-domain", domain, "--out", str(out_dir)]
    )
    cap = capsys.readouterr()
    assert rc == 0
    assert "Traceback (most recent call last)" not in (cap.out + cap.err)

    summary = _parse_strict_json(cap.out)
    assert summary == {
        "own_domain": domain,
        "out_dir": str(out_dir),
        "total_pages": 2,
        "valid_pages": 2,
        "handoff_problems_count": 0,
        "files_written": 3,
    }

    content_map_path = out_dir / "content_map.json"
    assert content_map_path.is_file()
    content_map = _parse_strict_json(content_map_path.read_text(encoding="utf-8"))
    assert content_map["site_domain"] == domain
    assert content_map["handoff_problems"] == {}
    assert content_map["counts"]["total_pages"] == 2
    assert content_map["counts"]["handoff_problems_count"] == 0
    assert "cases" not in content_map

    page_files = sorted(p.name for p in out_dir.glob("page-*.json"))
    assert page_files == [
        "page-services-loft-conversions-dormer.json",
        "page-services-loft-conversions.json",
    ]
    for fname in page_files:
        case = _parse_strict_json((out_dir / fname).read_text(encoding="utf-8"))
        assert case["user_input"]["first_party_evidence"] == []
        assert handoff_export.check_handoff_case(case) == []

    # Unrelated files in --out must never be deleted
    assert unrelated_file.is_file()
    assert unrelated_file.read_text(encoding="utf-8") == "do not delete"


def test_cli_export_handoff_country_filter(
    offline_env: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    domain = "acme.example.com"
    db_base = offline_env / "silo.db"
    _seed_synthetic_db(db_base, domain=domain)
    out_us = offline_env / "handoff_us"

    rc = silo_cli.main(
        ["--db", str(db_base), "export-handoff", "--own-domain", domain, "--out", str(out_us), "--country", "us"]
    )
    cap = capsys.readouterr()
    assert rc == 0
    summary = _parse_strict_json(cap.out)
    assert summary["total_pages"] == 0
    assert summary["valid_pages"] == 0
    assert summary["handoff_problems_count"] == 0
    assert summary["files_written"] == 1
    assert (out_us / "content_map.json").is_file()
    assert list(out_us.glob("page-*.json")) == []


def test_cli_export_handoff_returns_exit_1_when_handoff_problems_present(
    offline_env: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    domain = "acme.example.com"
    db_base = offline_env / "silo.db"
    _seed_synthetic_db(db_base, domain=domain)
    out_dir = offline_env / "handoff_problem"

    orig_builder = handoff_export.build_handoff_bundle

    def _broken_bundle(store: Store, own_domain: str, *, country: str | None = None) -> dict[str, Any]:
        bundle = orig_builder(store, own_domain, country=country)
        first_id = bundle["pages"][0]["page_id"]
        bundle["handoff_problems"][f"page-{first_id}.json"] = ["synthetic test problem"]
        bundle["counts"]["handoff_problems_count"] = 1
        bundle["counts"]["valid_pages"] = max(0, bundle["counts"]["total_pages"] - 1)
        return bundle

    monkeypatch.setattr(handoff_export, "build_handoff_bundle", _broken_bundle)

    rc = silo_cli.main(
        ["--db", str(db_base), "export-handoff", "--own-domain", domain, "--out", str(out_dir)]
    )
    cap = capsys.readouterr()
    assert rc == 1
    summary = _parse_strict_json(cap.out)
    assert summary["handoff_problems_count"] == 1
    assert summary["total_pages"] == 2
    assert summary["valid_pages"] == 1
    assert summary["files_written"] == 3
    assert (out_dir / "content_map.json").is_file()


def test_cli_export_handoff_rejects_bad_domain_and_path_traversal(
    offline_env: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    rc = silo_cli.main(
        ["--db", str(offline_env / "silo.db"), "export-handoff", "--own-domain", "../bad", "--out", str(offline_env / "out")]
    )
    cap = capsys.readouterr()
    assert rc == 2
    err = _parse_strict_json(cap.out)
    assert err["status"] == "error"

    out_root = os.path.realpath(str(offline_env / "safe_out"))
    os.makedirs(out_root, exist_ok=True)
    for unsafe_name in ("../evil.json", "sub/evil.json", "sub\\evil.json", "..", ".hidden.json", "bad\x00.json", ""):
        with pytest.raises(SiloError):
            silo_cli._safe_out_path(out_root, unsafe_name)


def test_cli_export_handoff_real_costs_contracts_db(
    offline_env: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    db_path = _find_costs_contracts_db()
    if db_path is None:
        pytest.skip("Local Costs & Contracts DB not present")

    out_dir = offline_env / "costs_contracts_handoff"
    rc = silo_cli.main(
        [
            "--db",
            str(db_path),
            "export-handoff",
            "--own-domain",
            "costsandcontracts.co.uk",
            "--out",
            str(out_dir),
            "--country",
            "gb",
        ]
    )
    cap = capsys.readouterr()
    assert rc == 0, cap.out + cap.err
    assert "Traceback (most recent call last)" not in (cap.out + cap.err)

    summary = _parse_strict_json(cap.out)
    assert summary["own_domain"] == "costsandcontracts.co.uk"
    assert summary["total_pages"] == 281
    assert summary["valid_pages"] == 281
    assert summary["handoff_problems_count"] == 0
    assert summary["files_written"] == 282

    content_map = _parse_strict_json((out_dir / "content_map.json").read_text(encoding="utf-8"))
    assert content_map["counts"]["total_pages"] == 281
    assert content_map["counts"]["handoff_problems_count"] == 0
    assert content_map["handoff_problems"] == {}

    page_files = list(out_dir.glob("page-*.json"))
    assert len(page_files) == 281
    for pf in page_files:
        case = _parse_strict_json(pf.read_text(encoding="utf-8"))
        assert case["user_input"]["first_party_evidence"] == []


def test_cli_export_handoff_zip_synthetic_db(
    offline_env: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    domain = "acme.example.com"
    db_base = offline_env / "silo.db"
    _seed_synthetic_db(db_base, domain=domain)
    zip_target = offline_env / "nested" / "bundle.zip"

    rc = silo_cli.main(
        ["--db", str(db_base), "export-handoff", "--own-domain", domain, "--zip", str(zip_target)]
    )
    cap = capsys.readouterr()
    assert rc == 0
    assert "Traceback (most recent call last)" not in (cap.out + cap.err)

    summary = _parse_strict_json(cap.out)
    resolved_zip = os.path.realpath(str(zip_target))
    assert summary == {
        "own_domain": domain,
        "zip": resolved_zip,
        "bytes": zip_target.stat().st_size,
        "total_pages": 2,
        "valid_pages": 2,
        "handoff_problems_count": 0,
        "files_written": 3,
    }
    assert summary["bytes"] > 0
    assert zip_target.is_file()
    assert [p.name for p in zip_target.parent.iterdir()] == ["bundle.zip"]

    with zipfile.ZipFile(zip_target, "r") as zf:
        names = sorted(zf.namelist())
        assert names == [
            "content_map.json",
            "page-services-loft-conversions-dormer.json",
            "page-services-loft-conversions.json",
        ]
        content_map = _parse_strict_json(zf.read("content_map.json").decode("utf-8"))
        assert content_map["site_domain"] == domain
        assert content_map["handoff_problems"] == {}
        assert content_map["counts"]["total_pages"] == 2
        assert content_map["counts"]["handoff_problems_count"] == 0
        assert "cases" not in content_map

        for fname in names[1:]:
            case = _parse_strict_json(zf.read(fname).decode("utf-8"))
            assert case["user_input"]["first_party_evidence"] == []
            assert isinstance(case["research_brief"], dict)
            assert handoff_export.check_handoff_case(case) == []


def test_cli_export_handoff_zip_country_filter(
    offline_env: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    domain = "acme.example.com"
    db_base = offline_env / "silo.db"
    _seed_synthetic_db(db_base, domain=domain)

    zip_gb = offline_env / "bundle_gb.zip"
    rc_gb = silo_cli.main(
        ["--db", str(db_base), "export-handoff", "--own-domain", domain, "--zip", str(zip_gb), "--country", "gb"]
    )
    cap_gb = capsys.readouterr()
    assert rc_gb == 0
    summary_gb = _parse_strict_json(cap_gb.out)
    assert summary_gb["total_pages"] == 2
    assert summary_gb["valid_pages"] == 2
    assert summary_gb["files_written"] == 3
    with zipfile.ZipFile(zip_gb, "r") as zf:
        assert sorted(zf.namelist()) == [
            "content_map.json",
            "page-services-loft-conversions-dormer.json",
            "page-services-loft-conversions.json",
        ]

    zip_us = offline_env / "bundle_us.zip"
    rc_us = silo_cli.main(
        ["--db", str(db_base), "export-handoff", "--own-domain", domain, "--zip", str(zip_us), "--country", "us"]
    )
    cap_us = capsys.readouterr()
    assert rc_us == 0
    summary_us = _parse_strict_json(cap_us.out)
    assert summary_us["total_pages"] == 0
    assert summary_us["valid_pages"] == 0
    assert summary_us["files_written"] == 1
    with zipfile.ZipFile(zip_us, "r") as zf:
        assert zf.namelist() == ["content_map.json"]


def test_cli_export_handoff_out_and_zip_mutually_exclusive(
    offline_env: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    domain = "acme.example.com"
    db_base = offline_env / "silo.db"

    with pytest.raises(SystemExit) as exc_both:
        silo_cli.main(
            [
                "--db",
                str(db_base),
                "export-handoff",
                "--own-domain",
                domain,
                "--out",
                str(offline_env / "out"),
                "--zip",
                str(offline_env / "bundle.zip"),
            ]
        )
    assert exc_both.value.code == 2
    cap_both = capsys.readouterr()
    assert "not allowed with argument" in cap_both.err

    with pytest.raises(SystemExit) as exc_neither:
        silo_cli.main(
            ["--db", str(db_base), "export-handoff", "--own-domain", domain]
        )
    assert exc_neither.value.code == 2
    cap_neither = capsys.readouterr()
    assert "one of the arguments" in cap_neither.err


def test_cli_export_handoff_zip_rejects_traversal_control_chars_and_directory(
    offline_env: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    domain = "acme.example.com"
    db_base = offline_env / "silo.db"
    site_db = _seed_synthetic_db(db_base, domain=domain)
    existing_dir = offline_env / "existing_dir"
    existing_dir.mkdir(parents=True, exist_ok=True)

    store = Store(str(site_db), site_domain=domain)
    try:
        for bad_target in (
            "",
            "   ",
            "../escape.zip",
            "sub/../escape.zip",
            "sub\\..\\escape.zip",
            "bad\x00.zip",
            "bad\n.zip",
            "bad\x7f.zip",
            "dir_trailing/",
            str(existing_dir),
        ):
            with pytest.raises(SiloError):
                silo_cli._export_handoff_zip(store, domain, bad_target)
    finally:
        store.close()

    for cli_bad_zip in ("../escape.zip", str(existing_dir)):
        rc = silo_cli.main(
            ["--db", str(db_base), "export-handoff", "--own-domain", domain, "--zip", cli_bad_zip]
        )
        cap = capsys.readouterr()
        assert rc == 2
        err = _parse_strict_json(cap.out)
        assert err["status"] == "error"


def test_cli_export_handoff_zip_returns_exit_1_when_handoff_problems_present(
    offline_env: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    domain = "acme.example.com"
    db_base = offline_env / "silo.db"
    _seed_synthetic_db(db_base, domain=domain)
    zip_target = offline_env / "problem_bundle.zip"

    orig_builder = handoff_export.build_handoff_bundle

    def _broken_bundle(store: Store, own_domain: str, *, country: str | None = None) -> dict[str, Any]:
        bundle = orig_builder(store, own_domain, country=country)
        first_id = bundle["pages"][0]["page_id"]
        bundle["handoff_problems"][f"page-{first_id}.json"] = ["synthetic test problem"]
        bundle["counts"]["handoff_problems_count"] = 1
        bundle["counts"]["valid_pages"] = max(0, bundle["counts"]["total_pages"] - 1)
        return bundle

    monkeypatch.setattr(handoff_export, "build_handoff_bundle", _broken_bundle)

    rc = silo_cli.main(
        ["--db", str(db_base), "export-handoff", "--own-domain", domain, "--zip", str(zip_target)]
    )
    cap = capsys.readouterr()
    assert rc == 1
    summary = _parse_strict_json(cap.out)
    assert summary["zip"] == os.path.realpath(str(zip_target))
    assert summary["bytes"] == zip_target.stat().st_size
    assert summary["handoff_problems_count"] == 1
    assert summary["total_pages"] == 2
    assert summary["valid_pages"] == 1
    assert summary["files_written"] == 3
    assert zip_target.is_file()


def test_export_handoff_zip_atomic_replace_leaves_no_partial_file(
    offline_env: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    domain = "acme.example.com"
    db_base = offline_env / "silo.db"
    site_db = _seed_synthetic_db(db_base, domain=domain)
    zip_target = offline_env / "atomic_fail.zip"

    def _fail_replace(src: str, dst: str) -> None:
        raise OSError("simulated replace failure")

    monkeypatch.setattr(silo_cli.os, "replace", _fail_replace)

    store = Store(str(site_db), site_domain=domain)
    try:
        with pytest.raises(OSError, match="simulated replace failure"):
            silo_cli._export_handoff_zip(store, domain, str(zip_target))
    finally:
        store.close()

    assert not zip_target.exists()
    assert [p for p in offline_env.iterdir() if p.name.endswith(".tmp")] == []
