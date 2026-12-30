"""Offline end-to-end smoke suite for Search Silo local CLIs (`cli`, `selfcheck`, `export_brief`) (TASK-264).

Exercises:
- `search_silo.cli` (`status`, `selfcheck`, `report`, `trends`, `ai-report`, `html-report`,
  `export-briefs`, `logs`) against an isolated `tmp_path` SQLite store.
- `search_silo.selfcheck` (`--only`, `--free-only`, `--json`, human table, unknown provider).
- `search_silo.export_brief` (`export_briefs`, `keyword_brief`, `canonical_sha256`, empty & seeded DBs).
- Strict RFC-8259 JSON validation (`parse_constant` rejecting `NaN`/`Infinity`/`-Infinity`).
- Malformed CLI arguments, invalid domains, and bad paths (non-zero exit, zero raw tracebacks).

Guaranteed zero GCP, zero external network (outbound sockets & urllib blocked), zero paid APIs.

Run with bare pytest (`PYTHONPATH` unset):
    python -m pytest search-silo/tests/test_search_silo_offline_cli_smoke.py -q
"""

from __future__ import annotations

import hashlib
import json
import os
import socket
import urllib.request
from pathlib import Path
from typing import Any

import pytest

from search_silo import cli as silo_cli
from search_silo import export_brief
from search_silo import jobs
from search_silo import selfcheck
from search_silo.models import SerpItem, SerpResponse
from search_silo.store import Store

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
    "GOOGLE_ADS_DEVELOPER_TOKEN",
    "GOOGLE_ADS_CUSTOMER_ID",
    "GOOGLE_ADS_LOGIN_CUSTOMER_ID",
    "GOOGLE_CLIENT_ID",
    "GOOGLE_CLIENT_SECRET",
    "BING_CLIENT_ID",
    "BING_CLIENT_SECRET",
    "OAUTH_BROKER_URL",
    "OAUTH_BROKER_BASE_URL",
    "LANGFLOW_URL",
    "DEFAULT_LANGFLOW_FLOW_ID",
    "STATELESS_LLM_PROXY_API_KEY",
    "STATELESS_LLM_PROXY_URL",
    "LANGFUSE_PUBLIC_KEY",
    "LANGFUSE_SECRET_KEY",
    "LANGFUSE_HOST",
    "LANGFUSE_BASE_URL",
    "GCS_BRIEF_BUCKET",
    "GCS_BRIEF_UPLOAD",
    "INDEXNOW_KEY",
    "KEYWORDS_EVERYWHERE_API_KEY",
    "SEARCH_SILO_ENV",
    "K_SERVICE",
)


def _parse_strict_json(raw: str) -> Any:
    """Parse JSON strictly per RFC-8259, rejecting NaN/Infinity/-Infinity."""
    def _reject_constant(token: str) -> Any:
        raise ValueError(f"Non-finite JSON constant rejected: {token!r}")

    return json.loads(raw, parse_constant=_reject_constant)


def _assert_no_traceback(text: str) -> None:
    assert "Traceback (most recent call last)" not in (text or "")


@pytest.fixture()
def offline_env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Isolate Search Silo CLI tests to tmp_path with zero GCP/paid env vars and blocked sockets."""
    for key in CLOUD_AND_PAID_ENV_VARS:
        monkeypatch.delenv(key, raising=False)

    db_base = tmp_path / "silo.db"
    monkeypatch.setenv("SEARCH_SILO_ENV_FILE", os.devnull)
    monkeypatch.setenv("SEARCH_SILO_DB", str(db_base))

    orig_create_connection = socket.create_connection

    def _block_urlopen(*args: Any, **kwargs: Any) -> Any:
        raise RuntimeError("Outbound HTTP blocked in offline CLI smoke suite")

    def _block_socket(address: Any, *args: Any, **kwargs: Any) -> Any:
        host = address[0] if isinstance(address, tuple) and address else ""
        if str(host) in ("127.0.0.1", "localhost", "::1"):
            return orig_create_connection(address, *args, **kwargs)
        raise OSError(f"Outbound socket connection to {host!r} blocked in offline CLI smoke suite")

    monkeypatch.setattr(urllib.request, "urlopen", _block_urlopen)
    monkeypatch.setattr(urllib.request.OpenerDirector, "open", _block_urlopen)
    monkeypatch.setattr(socket, "create_connection", _block_socket)
    return tmp_path


def _seed_offline_store(db_base: Path, domain: str = "acme.example.org", keyword: str = "contract adjudication") -> Path:
    """Seed an isolated site-scoped SQLite store with deterministic offline SERP + page audit data."""
    site_db = Path(jobs.db_path_for(str(db_base), domain))
    store = Store(str(site_db), site_domain=domain)
    try:
        store.add_keywords([keyword], "gb", "offline_seed")
        serp = SerpResponse(
            engine="google",
            provider="offline_seed",
            query=keyword,
            status="ok",
            items=[
                SerpItem(
                    position=1,
                    title="Contract Adjudication UK Guide",
                    url=f"https://{domain}/services/contract-adjudication",
                    snippet="UK construction contract adjudication timetable and fixed fees.",
                ),
                SerpItem(
                    position=2,
                    title="Rival Adjudication Services",
                    url="https://rival.example.com/adjudication",
                    snippet="Competitor overview of adjudication.",
                ),
            ],
        )
        store.save_serp(serp, "gb")
        store.save_audit(
            {
                "url": f"https://{domain}/services/contract-adjudication",
                "domain": domain,
                "status": "ok",
                "status_code": 200,
                "word_count": 1450,
                "title": "Contract Adjudication UK Guide",
                "meta_description": "Practical UK construction adjudication timelines and cost recovery.",
                "h1": ["UK Construction Contract Adjudication"],
                "h2": ["28-Day Timetable", "Fee Structure", "Enforcement"],
                "schema_types": ["Article", "FAQPage"],
            }
        )
    finally:
        store.close()
    return site_db


class TestSearchSiloOfflineCliSmoke:
    def test_cli_status_offline_returns_strict_json_with_zero_network(
        self, offline_env: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        rc = silo_cli.main(["status"])
        out = capsys.readouterr()
        assert rc == 0
        _assert_no_traceback(out.out + out.err)
        payload = _parse_strict_json(out.out)
        assert isinstance(payload, dict)
        assert "providers" in payload
        assert "engine_coverage" in payload
        assert isinstance(payload["providers"], list)
        assert len(payload["providers"]) >= 1

    def test_cli_status_with_isolated_env_file_flag(
        self, offline_env: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        env_file = offline_env / "demo.env"
        env_file.write_text("# comment\nSEARCH_SILO_DEMO_FLAG=offline_ok\n", encoding="utf-8")
        rc = silo_cli.main(["--env-file", str(env_file), "status"])
        out = capsys.readouterr()
        assert rc == 0
        _assert_no_traceback(out.out + out.err)
        payload = _parse_strict_json(out.out)
        assert str(env_file) in payload.get("env_files_read", [])

    def test_cli_seeded_db_end_to_end_report_trends_ai_html_and_export_briefs(
        self, offline_env: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        domain = "acme.example.org"
        keyword = "contract adjudication"
        db_base = offline_env / "silo.db"
        _seed_offline_store(db_base, domain=domain, keyword=keyword)

        # 1. report
        rc = silo_cli.main(["--db", str(db_base), "report", "--own-domain", domain, "--top", "5"])
        cap = capsys.readouterr()
        assert rc == 0
        _assert_no_traceback(cap.out + cap.err)
        rep = _parse_strict_json(cap.out)
        assert isinstance(rep, dict)

        # 2. trends
        rc = silo_cli.main(["--db", str(db_base), "trends", "--own-domain", domain, "--top", "5"])
        cap = capsys.readouterr()
        assert rc == 0
        _assert_no_traceback(cap.out + cap.err)
        tr = _parse_strict_json(cap.out)
        assert isinstance(tr, dict)

        # 3. ai-report
        rc = silo_cli.main(["--db", str(db_base), "ai-report", "--own-domain", domain])
        cap = capsys.readouterr()
        assert rc == 0
        _assert_no_traceback(cap.out + cap.err)
        ai_rep = _parse_strict_json(cap.out)
        assert isinstance(ai_rep, dict)

        # 4. html-report
        html_out = offline_env / "site_report.html"
        rc = silo_cli.main(
            ["--db", str(db_base), "html-report", "--own-domain", domain, "--out", str(html_out), "--top", "5"]
        )
        cap = capsys.readouterr()
        assert rc == 0
        _assert_no_traceback(cap.out + cap.err)
        _parse_strict_json(cap.out)
        assert html_out.is_file()
        html_text = html_out.read_text(encoding="utf-8")
        assert "<html" in html_text.lower()
        assert domain in html_text

        # 5. export-briefs + SHA-256 verification
        briefs_dir = offline_env / "briefs_out"
        rc = silo_cli.main(
            ["--db", str(db_base), "export-briefs", "--own-domain", domain, "--out", str(briefs_dir), "--top", "5"]
        )
        cap = capsys.readouterr()
        assert rc == 0
        _assert_no_traceback(cap.out + cap.err)
        exp = _parse_strict_json(cap.out)
        assert exp["briefs"] == 1
        assert exp["skipped_no_serp"] == 0

        index_path = briefs_dir / "index.json"
        assert index_path.is_file()
        index_entries = _parse_strict_json(index_path.read_text(encoding="utf-8"))
        assert len(index_entries) == 1
        entry = index_entries[0]
        assert entry["keyword"] == keyword
        assert entry["gcs_uploaded"] is False
        brief_path = Path(entry["research_brief_path"])
        assert brief_path.is_file()
        brief_bytes = brief_path.read_bytes()
        brief_obj = _parse_strict_json(brief_bytes.decode("utf-8"))
        expected_sha = export_brief.canonical_sha256(brief_obj)
        assert len(expected_sha) == 64
        assert hashlib.sha256(brief_bytes).hexdigest() == expected_sha
        assert entry["research_brief_sha256"] == expected_sha

    def test_cli_logs_offline_access_log_analysis(
        self, offline_env: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        log_file = offline_env / "access.log"
        log_file.write_text(
            '66.249.66.1 - - [30/Dec/2026:10:00:00 +0000] "GET /services/adjudication HTTP/1.1" 200 4120 "-" "Mozilla/5.0 (compatible; Googlebot/2.1; +http://www.google.com/bot.html)"\n'
            '20.171.207.1 - - [30/Dec/2026:10:01:00 +0000] "GET /services/adjudication HTTP/1.1" 200 4120 "-" "Mozilla/5.0 AppleWebKit/537.36 (KHTML, like Gecko); compatible; GPTBot/1.2"\n',
            encoding="utf-8",
        )
        rc = silo_cli.main(["logs", str(log_file)])
        cap = capsys.readouterr()
        assert rc == 0
        _assert_no_traceback(cap.out + cap.err)
        payload = _parse_strict_json(cap.out)
        assert isinstance(payload, dict)
        assert payload.get("lines", 0) == 2
        assert payload.get("parsed", 0) == 2


class TestSearchSiloSelfcheckOfflineSmoke:
    def test_selfcheck_main_free_only_json_and_table_zero_network(
        self, offline_env: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        # Write-only (indexnow) + unconfigured (serper, brave) -> all skipped, zero network calls
        rc_json = selfcheck.main(["--only", "indexnow,serper,brave", "--free-only", "--json"])
        cap_json = capsys.readouterr()
        assert rc_json == 0
        _assert_no_traceback(cap_json.out + cap_json.err)
        report = _parse_strict_json(cap_json.out)
        assert report["summary"]["fail"] == 0
        assert report["summary"]["skipped"] == 3
        assert set(report["results"].keys()) == {"indexnow", "serper", "brave"}
        for name in ("indexnow", "serper", "brave"):
            assert report["results"][name]["status"] == "skipped"

        # Table output mode
        rc_tbl = selfcheck.main(["--only", "indexnow,serper", "--free-only"])
        cap_tbl = capsys.readouterr()
        assert rc_tbl == 0
        _assert_no_traceback(cap_tbl.out + cap_tbl.err)
        assert "summary:" in cap_tbl.out
        assert "skipped" in cap_tbl.out

    def test_cli_selfcheck_subcommand_and_unknown_provider_exit_2(
        self, offline_env: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        rc_ok = silo_cli.main(["selfcheck", "--only", "indexnow,serper", "--free-only", "--json"])
        cap_ok = capsys.readouterr()
        assert rc_ok == 0
        _assert_no_traceback(cap_ok.out + cap_ok.err)
        rep = _parse_strict_json(cap_ok.out)
        assert rep["summary"]["fail"] == 0
        assert rep["summary"]["skipped"] == 2

        # Unknown provider via selfcheck.main -> exit 2 on stderr, zero traceback
        rc_bad_sc = selfcheck.main(["--only", "not_a_real_provider_xyz", "--json"])
        cap_bad_sc = capsys.readouterr()
        assert rc_bad_sc == 2
        _assert_no_traceback(cap_bad_sc.out + cap_bad_sc.err)
        assert "error:" in cap_bad_sc.err.lower()

        # Unknown provider via cli.main -> exit 2 with strict JSON error envelope
        rc_bad_cli = silo_cli.main(["selfcheck", "--only", "not_a_real_provider_xyz", "--json"])
        cap_bad_cli = capsys.readouterr()
        assert rc_bad_cli == 2
        _assert_no_traceback(cap_bad_cli.out + cap_bad_cli.err)
        err_payload = _parse_strict_json(cap_bad_cli.out)
        assert err_payload["status"] == "error"


class TestSearchSiloCliErrorAndExportBriefEdgeCases:
    @pytest.mark.parametrize(
        "bad_domain",
        [
            "   ",
            "http://[::1",
            "../etc/passwd",
            "evil..example.com",
            "-leading.example.com",
            "bad\x00domain.com",
            "has space.com",
        ],
    )
    @pytest.mark.parametrize("subcmd", ["report", "trends", "ai-report", "export-briefs"])
    def test_cli_rejects_malformed_own_domain_with_exit_2_and_strict_json(
        self,
        offline_env: Path,
        capsys: pytest.CaptureFixture[str],
        bad_domain: str,
        subcmd: str,
    ) -> None:
        argv = ["--db", str(offline_env / "silo.db"), subcmd, f"--own-domain={bad_domain}"]
        if subcmd == "export-briefs":
            argv += ["--out", str(offline_env / "bad_briefs")]
        rc = silo_cli.main(argv)
        cap = capsys.readouterr()
        assert rc == 2
        _assert_no_traceback(cap.out + cap.err)
        err_obj = _parse_strict_json(cap.out)
        assert err_obj["status"] == "error"

    @pytest.mark.parametrize(
        "bad_argv",
        [
            [],
            ["not-a-subcommand"],
            ["report"],
            ["serp", "seo", "--save"],
            ["research", "--own-domain", "acme.example.org"],
            ["ai-citations", "--own-domain", "acme.example.org"],
        ],
    )
    def test_cli_missing_or_invalid_args_exit_nonzero_without_traceback(
        self,
        offline_env: Path,
        capsys: pytest.CaptureFixture[str],
        bad_argv: list[str],
    ) -> None:
        with pytest.raises(SystemExit) as exc_info:
            silo_cli.main(bad_argv)
        assert exc_info.value.code != 0
        cap = capsys.readouterr()
        _assert_no_traceback(cap.out + cap.err)

    def test_export_brief_empty_store_produces_clean_index_and_zero_gcs(
        self, offline_env: Path
    ) -> None:
        db_file = offline_env / "empty_site.db"
        out_dir = offline_env / "empty_briefs"
        store = Store(str(db_file), site_domain="empty.example.org")
        try:
            summary = export_brief.export_briefs(store, "empty.example.org", str(out_dir), top_n=5)
            assert summary["briefs"] == 0
            assert summary["complete"] == 0
            assert summary["skipped_no_serp"] == 0
            index_file = out_dir / "index.json"
            assert index_file.is_file()
            assert _parse_strict_json(index_file.read_text(encoding="utf-8")) == []

            # Direct keyword_brief on empty store returns valid strict-JSON structure
            kb = export_brief.keyword_brief(store, "unseen keyword", "empty.example.org", top_n=5)
            encoded = json.dumps(kb, allow_nan=False)
            assert _parse_strict_json(encoded)["keyword"] == "unseen keyword"
        finally:
            store.close()
