"""Offline unit & CLI tests for `scripts/local_evidence_interview_cli.py` (TASK-273).

Verifies:
- Full batch flow: `--local-files` + `--answers-file` + `--verify-extracted` +
  `--vault-dir` + `--export-evidence` + `--json` -> `L4-904 PASS`, `L6-501 PASS`,
  `L6-502 READY_FOR_HUMAN_REVIEW` (never `PUBLISHED`), SQLite vault persistence,
  and direct compatibility with `local_generate_article.load_and_normalize_evidence()`.
- Discovery-only flow + `--require-ready` exit code `1` when evidence is insufficient.
- Interactive mode (`interactive=True` with injected `input_fn`) & vault reuse across runs.
- 403-resilient crawl fallback (`crawl=True` with simulated HTTP 403 `fetcher` + local drop).
- Strict RFC-8259 JSON, malformed URL / path-traversal / null-byte / non-finite JSON rejection (exit `2`).
- AST hygiene: `0` `datetime.utcnow()`, `0` unguarded `urlparse`/`urlsplit`, `100%` `allow_nan=False`.

Zero GCP, zero external network, zero paid APIs.
"""

from __future__ import annotations

import ast
import json
from pathlib import Path
import sys
from typing import Any

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
SCRIPTS_DIR = REPO_ROOT / "scripts"
WATERFALL_SCRIPTS_DIR = REPO_ROOT / "waterfall-content-os" / "waterfall-content-os" / "scripts"
CLI_SCRIPT = SCRIPTS_DIR / "local_evidence_interview_cli.py"

if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))
if str(WATERFALL_SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(WATERFALL_SCRIPTS_DIR))

import local_evidence_interview_cli as cli  # noqa: E402
import local_generate_article as gen_article  # noqa: E402
import local_state_store as lss  # noqa: E402


def _parse_strict_json(raw: str) -> Any:
    def _reject_constant(tok: str) -> Any:
        raise ValueError(f"Non-finite JSON constant rejected: {tok!r}")

    return json.loads(raw, parse_constant=_reject_constant)


def _create_sample_site_dir(tmp_path: Path) -> Path:
    site_dir = tmp_path / "site_pages"
    site_dir.mkdir(parents=True, exist_ok=True)
    (site_dir / "about.html").write_text(
        """<html><head><title>About Acme Quantity Surveyors</title></head><body>
        <h1>RICS-Regulated Construction Consultants</h1>
        <p>Acme Quantity Surveyors is regulated by RICS (Firm No. 742190) and has resolved 180 JCT and NEC contract adjudications since 2016.</p>
        </body></html>""",
        encoding="utf-8",
    )
    (site_dir / "pricing.md").write_text(
        """# Fixed-Fee Adjudication Pricing

Initial contract dispute review starts at £950 + VAT with a 48-hour written assessment.
Full referral notice drafting for disputes under £100,000 is capped at £3,500 + VAT.
""",
        encoding="utf-8",
    )
    (site_dir / "case-studies.html").write_text(
        """<html><head><title>Adjudication Case Studies</title></head><body>
        <h1>Recent UK Adjudication Outcomes</h1>
        <p>Recovered £420,000 in unpaid interim valuations within 28 days for a Manchester M&E subcontractor.</p>
        </body></html>""",
        encoding="utf-8",
    )
    return site_dir


class TestLocalEvidenceInterviewCliEndToEnd:
    def test_full_batch_cli_persists_vault_passes_l4_904_and_exports_for_generator(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        site_dir = _create_sample_site_dir(tmp_path)
        vault_dir = tmp_path / "vault_state"
        export_path = tmp_path / "out" / "first_party_evidence.json"

        answers_path = tmp_path / "answers.json"
        answers_path.write_text(
            json.dumps(
                {
                    "answers": [
                        {
                            "category": "credential",
                            "question": "What regulatory registrations does Acme hold?",
                            "answer": "Regulated by RICS under Firm Number 742190 with FCIArb directors.",
                            "source": "RICS Firm Register #742190 (2026)",
                        },
                        {
                            "category": "case_study",
                            "question": "Share a concrete adjudication outcome.",
                            "answer": "Recovered £420,000 in unpaid interim valuations in 28 days for a Manchester M&E subcontractor.",
                            "source": "Acme Case Log 2025-Q4",
                        },
                        {
                            "category": "pricing",
                            "question": "What is your fixed-fee structure?",
                            "answer": "Fixed-fee initial contract review at £950 + VAT with 48-hour turnaround.",
                            "source": "https://acme-qs.example.co.uk/pricing",
                        },
                        {
                            "category": "measurement",
                            "question": "What audited performance metrics do you track?",
                            "answer": "92% award enforcement success rate across 180 UK adjudications completed between 2016 and 2025.",
                            "source": "Acme Annual Dispute Audit 2025",
                        },
                    ]
                },
                allow_nan=False,
            ),
            encoding="utf-8",
        )

        rc = cli.main(
            [
                "--site-url",
                "https://acme-qs.example.co.uk",
                "--keyword",
                "construction contract adjudication",
                "--local-files",
                str(site_dir),
                "--answers-file",
                str(answers_path),
                "--verify-extracted",
                "--vault-dir",
                str(vault_dir),
                "--export-evidence",
                str(export_path),
                "--require-ready",
                "--json",
            ]
        )
        cap = capsys.readouterr()
        assert rc == 0, cap.err or cap.out
        report = _parse_strict_json(cap.out)

        assert report["schema_version"] == "local_evidence_interview_cli_v1"
        assert report["ok"] is True
        assert report["zero_gcp"] is True
        assert report["domain"] == "acme-qs.example.co.uk"
        assert report["ingestion"]["pages_ingested"] == 3
        assert report["interview"]["question_count"] >= 1
        assert report["interview"]["answers_collected"] == 4
        assert report["compiled"]["evidence_count"] >= 4
        assert report["compiled"]["l4_904_ready"] is True

        gate = report["l4_904_gate"]
        assert gate["l4_904_status"] == "PASS"
        assert gate["l6_501_status"] == "PASS"
        assert gate["l6_501_score"] >= 80
        assert gate["l6_502_status"] == "READY_FOR_HUMAN_REVIEW"

        # Verify SQLite Evidence Vault persisted both evidence and interview session
        assert report["vault"]["enabled"] is True
        assert report["vault"]["session_status"] == "completed"
        store = lss.LocalStateStore(vault_dir)
        vault_ev = store.get_site_evidence("https://acme-qs.example.co.uk", verified_only=True)
        assert vault_ev["count"] >= 4
        latest_session = store.get_latest_interview_session(
            "https://acme-qs.example.co.uk", "construction contract adjudication"
        )
        assert latest_session is not None
        assert latest_session["status"] == "completed"

        # Verify exported first_party_evidence.json is strict RFC-8259 & directly consumable by local_generate_article.py
        assert export_path.is_file()
        exported_doc = _parse_strict_json(export_path.read_text(encoding="utf-8"))
        assert set(exported_doc.keys()) == {"first_party_evidence"}
        assert len(exported_doc["first_party_evidence"]) >= 4
        assert len(report["compiled"]["sha256"]) == 64

        loaded_by_gen = gen_article.load_and_normalize_evidence(evidence_file=str(export_path))
        assert len(loaded_by_gen["verified_items"]) >= 4

    def test_discovery_only_mode_and_require_ready_exit_1(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        site_dir = _create_sample_site_dir(tmp_path)

        # Default discovery-only exits 0 so operators can inspect tailored questions
        rc_disc = cli.main(
            [
                "--site-url",
                "https://acme-qs.example.co.uk",
                "--keyword",
                "pay less notice uk",
                "--local-files",
                str(site_dir),
                "--json",
            ]
        )
        cap_disc = capsys.readouterr()
        assert rc_disc == 0
        rep = _parse_strict_json(cap_disc.out)
        assert rep["interview"]["question_count"] >= 1
        assert rep["l4_904_gate"]["l4_904_status"] == "INSUFFICIENT_EVIDENCE"
        assert rep["l4_904_gate"]["l6_502_status"] == "BLOCKED"

        # --require-ready exits 1 when L4-904 is not PASS
        rc_strict = cli.main(
            [
                "--site-url",
                "https://acme-qs.example.co.uk",
                "--keyword",
                "pay less notice uk",
                "--local-files",
                str(site_dir),
                "--require-ready",
            ]
        )
        cap_strict = capsys.readouterr()
        assert rc_strict == 1
        assert "L4-904=INSUFFICIENT_EVIDENCE" in cap_strict.out

    def test_interactive_mode_and_vault_reuse_across_runs(self, tmp_path: Path) -> None:
        vault_dir = tmp_path / "interactive_vault"
        responses = iter(
            [
                "ISO 27001 certified SaaS platform audited annually by BSI.",
                "BSI Certificate #IS-774910",
                "99.97% measured uptime across 14,000 production workspaces in 2025.",
                "Statuspage 2025 Annual Report",
                "Reduced onboarding time by 63% for FinCo UK (220 seats).",
                "FinCo UK Case Study 2025",
                "",  # skip remaining questions
                "",
                "",
            ]
        )

        def fake_input(_prompt: str) -> str:
            return next(responses, "")

        res1 = cli.run_evidence_interview(
            site_url="https://cloudops.example.io",
            keyword="enterprise cloud compliance automation",
            interactive=True,
            vault_dir=vault_dir,
            input_fn=fake_input,
        )
        assert res1["interview"]["answers_collected"] == 3
        assert res1["l4_904_gate"]["l4_904_status"] == "PASS"
        assert res1["l4_904_gate"]["l6_502_status"] == "READY_FOR_HUMAN_REVIEW"

        # Second run with no new answers still reuses verified items from vault_dir
        res2 = cli.run_evidence_interview(
            site_url="https://cloudops.example.io",
            keyword="soc2 continuous monitoring",
            vault_dir=vault_dir,
        )
        assert res2["compiled"]["evidence_count"] >= 3
        assert res2["l4_904_gate"]["l4_904_status"] == "PASS"

    def test_crawl_403_fallback_with_local_files_succeeds_cleanly(self, tmp_path: Path) -> None:
        site_dir = _create_sample_site_dir(tmp_path)

        def blocked_fetcher(_url: str, _timeout: float) -> tuple[int, dict[str, str], str]:
            return 403, {"Server": "cloudflare", "CF-Ray": "99abc"}, "Access Denied"

        res = cli.run_evidence_interview(
            site_url="https://protected.example.co.uk",
            keyword="construction adjudication",
            local_files=[str(site_dir)],
            crawl=True,
            verify_extracted=True,
            fetcher=blocked_fetcher,
        )
        assert res["ok"] is True
        assert res["ingestion"]["crawl_blocked"] is True
        assert "403" in res["ingestion"]["crawl_blocked_reason"]
        assert "ingest_local_site_files" in res["ingestion"]["crawl_fallback_hint"]
        assert res["ingestion"]["pages_ingested"] == 3

    def test_answers_file_key_value_mapping_format(self, tmp_path: Path) -> None:
        answers_map = tmp_path / "map_answers.json"
        answers_map.write_text(
            json.dumps(
                {
                    "credential": {
                        "answer": "RICS-regulated UK practice since 2016.",
                        "source": "RICS Register",
                    },
                    "pricing": "Fixed-fee contract review from £950 + VAT.",
                    "case_study": {
                        "answer": "Recovered £420,000 in 28 days for Manchester contractor.",
                        "source": "Case Log 2025",
                    },
                },
                allow_nan=False,
            ),
            encoding="utf-8",
        )
        res = cli.run_evidence_interview(
            site_url="https://acme.example.co.uk",
            keyword="construction adjudication",
            answers_file=answers_map,
        )
        assert res["interview"]["answers_collected"] == 3
        assert res["compiled"]["evidence_count"] >= 2


class TestLocalEvidenceInterviewCliSecurityAndHygiene:
    @pytest.mark.parametrize(
        "bad_url",
        [
            "",
            "   ",
            "http://[::1",
            "http://example.com:99999",
            "http://example.com:abc",
            "javascript:alert(1)",
            "file:///etc/passwd",
            "ftp://example.com",
            "https://user:pass@example.com",
            "https://example.com/\x00bad",
        ],
    )
    def test_rejects_malformed_site_urls_with_exit_2(
        self, bad_url: str, capsys: pytest.CaptureFixture[str]
    ) -> None:
        rc = cli.main(["--site-url", bad_url, "--keyword", "seo"])
        cap = capsys.readouterr()
        assert rc == 2
        assert "error:" in cap.err.lower()

    @pytest.mark.parametrize(
        "bad_argv",
        [
            ["--site-url", "https://example.org", "--keyword", "   "],
            ["--site-url", "https://example.org", "--keyword", "seo", "--local-files", "../escape.html"],
            ["--site-url", "https://example.org", "--keyword", "seo", "--answers-file", "../answers.json"],
            ["--site-url", "https://example.org", "--keyword", "seo", "--vault-dir", "../vault"],
            ["--site-url", "https://example.org", "--keyword", "seo", "--export-evidence", "../out.json"],
            ["--site-url", "https://example.org", "--keyword", "seo", "--export-evidence", "bad\x00.json"],
        ],
    )
    def test_rejects_path_traversal_null_bytes_and_blank_keyword_with_exit_2(
        self, bad_argv: list[str], capsys: pytest.CaptureFixture[str]
    ) -> None:
        rc = cli.main(bad_argv)
        cap = capsys.readouterr()
        assert rc == 2
        assert "error:" in cap.err.lower()

    def test_rejects_non_finite_and_corrupt_answers_json_with_exit_2(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        for name, content in (
            ("nan.json", '{"answers": [{"answer": "ok", "score": NaN}]}'),
            ("inf.json", '{"answers": [{"answer": "ok", "score": Infinity}]}'),
            ("corrupt.json", "{not-valid-json"),
        ):
            p = tmp_path / name
            p.write_text(content, encoding="utf-8")
            rc = cli.main(
                ["--site-url", "https://example.org", "--keyword", "seo", "--answers-file", str(p)]
            )
            cap = capsys.readouterr()
            assert rc == 2, f"Expected exit 2 for {name}, got {rc}"
            assert "error:" in cap.err.lower()

    def test_script_ast_hygiene_zero_utcnow_guarded_urlparse_and_strict_json(self) -> None:
        tree = ast.parse(CLI_SCRIPT.read_text(encoding="utf-8"), filename=str(CLI_SCRIPT))
        utcnow_hits: list[int] = []
        unguarded_urlparse: list[int] = []
        non_strict_json: list[int] = []
        strict_json_count = 0

        for node in ast.walk(tree):
            if isinstance(node, ast.Attribute) and node.attr in ("utcnow", "utcfromtimestamp"):
                utcnow_hits.append(node.lineno)
            elif isinstance(node, ast.Call):
                fn = node.func
                if (
                    isinstance(fn, ast.Attribute)
                    and fn.attr in ("dump", "dumps")
                    and isinstance(fn.value, ast.Name)
                    and fn.value.id == "json"
                ):
                    has_allow_nan_false = any(
                        kw.arg == "allow_nan" and isinstance(kw.value, ast.Constant) and kw.value.value is False
                        for kw in node.keywords
                    )
                    if has_allow_nan_false:
                        strict_json_count += 1
                    else:
                        non_strict_json.append(node.lineno)

        def _walk_urlparse(node: ast.AST, in_try: bool) -> None:
            if isinstance(node, ast.Try):
                for stmt in node.body:
                    _walk_urlparse(stmt, True)
                for h in node.handlers:
                    _walk_urlparse(h, in_try)
                for stmt in node.orelse + node.finalbody:
                    _walk_urlparse(stmt, in_try)
                return
            if isinstance(node, ast.Call):
                fn = node.func
                name = fn.id if isinstance(fn, ast.Name) else (fn.attr if isinstance(fn, ast.Attribute) else "")
                if name in ("urlparse", "urlsplit") and not in_try:
                    unguarded_urlparse.append(node.lineno)
            for child in ast.iter_child_nodes(node):
                _walk_urlparse(child, in_try)

        _walk_urlparse(tree, False)
        assert utcnow_hits == []
        assert unguarded_urlparse == []
        assert non_strict_json == []
        assert strict_json_count >= 3


class _MockCliLLMRouter:
    """Offline mock standing in for `local_llm_router.LocalLLMRouter` (zero network)."""

    def __init__(
        self,
        *,
        candidates: list[str] | None = None,
        content: str = "",
        error: Exception | None = None,
    ) -> None:
        self._candidates = list(candidates) if candidates is not None else []
        self._content = content
        self._error = error
        self.calls: list[dict[str, Any]] = []

    def select_candidates(self) -> list[str]:
        return list(self._candidates)

    def complete(
        self,
        messages: list[dict[str, str]],
        *,
        model: str | None = None,
        temperature: float = 0.2,
    ) -> dict[str, Any]:
        self.calls.append({"messages": messages, "model": model, "temperature": temperature})
        if self._error is not None:
            raise self._error
        return {"content": self._content, "provider": "mock_local", "model": model or "mock-model"}


class TestLocalEvidenceInterviewCliAIQuestions:
    def test_use_ai_questions_full_ai_and_partial_fill_via_mocked_router(
        self,
        tmp_path: Path,
        monkeypatch: pytest.MonkeyPatch,
        capsys: pytest.CaptureFixture[str],
    ) -> None:
        site_dir = _create_sample_site_dir(tmp_path)

        # 1. Full AI mode via CLI `--use-ai-questions --llm-model ... --json`
        ai_json = json.dumps(
            {
                "questions": [
                    {
                        "category": "credential",
                        "question": "Which RICS registration year and FCIArb directors back Acme Quantity Surveyors on UK adjudications?",
                        "why_it_matters": "Proves chartered authority.",
                    },
                    {
                        "category": "case_study",
                        "question": "Which JCT clause drove Acme's £420,000 28-day adjudication recovery in Manchester?",
                        "why_it_matters": "Adds technical depth.",
                    },
                    {
                        "category": "process",
                        "question": "What exact steps happen during Acme's 48-hour fixed-fee adjudication review?",
                        "why_it_matters": "Shows delivery workflow.",
                    },
                    {
                        "category": "testimonial",
                        "question": "Can the Manchester M&E subcontractor be cited as a verified adjudication testimonial?",
                        "why_it_matters": "Adds social proof.",
                    },
                    {
                        "category": "policy",
                        "question": "What PI cover and conflict-check rules govern Acme's referral notice drafting?",
                        "why_it_matters": "Establishes regulatory compliance.",
                    },
                    {
                        "category": "pricing",
                        "question": "What exact dispute thresholds qualify for Acme's £950 review and £3,500 referral fee cap?",
                        "why_it_matters": "Clarifies transparent pricing.",
                    },
                    {
                        "category": "measurement",
                        "question": "What percentage of Acme's 180 JCT/NEC adjudications settled within 28 days?",
                        "why_it_matters": "Supplies audited metrics.",
                    },
                ]
            },
            allow_nan=False,
        )
        full_router = _MockCliLLMRouter(candidates=["ollama/qwen2.5:7b"], content=ai_json)

        import local_llm_router  # noqa: PLC0415

        monkeypatch.setattr(local_llm_router, "LocalLLMRouter", lambda *a, **kw: full_router)

        rc = cli.main(
            [
                "--site-url",
                "https://acme-qs.example.co.uk",
                "--keyword",
                "construction contract adjudication",
                "--local-files",
                str(site_dir),
                "--use-ai-questions",
                "--llm-model",
                "ollama/qwen2.5:7b",
                "--json",
            ]
        )
        cap = capsys.readouterr()
        assert rc == 0, cap.err or cap.out
        rep = _parse_strict_json(cap.out)
        assert rep["interview"]["use_ai_questions"] is True
        assert rep["interview"]["generation_mode"] == "ai"
        assert rep["interview"]["llm_fallback_reason"] == ""
        assert len(full_router.calls) == 1
        assert full_router.calls[0]["model"] == "ollama/qwen2.5:7b"
        assert all(q["source_mode"] == "ai" for q in rep["interview"]["questions"])

        # 2. Partial AI response -> ai_with_deterministic_fill
        partial_router = _MockCliLLMRouter(
            candidates=["deepseek"],
            content=json.dumps(
                {
                    "questions": [
                        {
                            "category": "credential",
                            "question": "Confirm RICS Firm No. 742190 active standing for Acme Quantity Surveyors.",
                        }
                    ]
                },
                allow_nan=False,
            ),
        )
        res_partial = cli.run_evidence_interview(
            site_url="https://acme-qs.example.co.uk",
            keyword="construction contract adjudication",
            local_files=[str(site_dir)],
            use_ai_questions=True,
            llm_router=partial_router,
        )
        assert res_partial["interview"]["generation_mode"] == "ai_with_deterministic_fill"
        assert {q["source_mode"] for q in res_partial["interview"]["questions"]} == {"ai", "deterministic"}

    def test_use_ai_questions_graceful_offline_fallback_and_prohibited_sft_guard(
        self,
        tmp_path: Path,
        capsys: pytest.CaptureFixture[str],
    ) -> None:
        site_dir = _create_sample_site_dir(tmp_path)

        # 1. No configured local LLM provider -> graceful deterministic fallback
        empty_router = _MockCliLLMRouter(candidates=[])
        res_empty = cli.run_evidence_interview(
            site_url="https://acme-qs.example.co.uk",
            keyword="construction contract adjudication",
            local_files=[str(site_dir)],
            use_ai_questions=True,
            llm_router=empty_router,
        )
        assert res_empty["interview"]["use_ai_questions"] is True
        assert res_empty["interview"]["generation_mode"] == "deterministic"
        assert res_empty["interview"]["llm_fallback_reason"] == "no_local_llm_provider_configured"
        assert len(empty_router.calls) == 0
        assert res_empty["interview"]["question_count"] >= 3

        # 2. Router raises error -> graceful deterministic fallback with error recorded
        err_router = _MockCliLLMRouter(
            candidates=["ollama/qwen2.5:7b"],
            error=RuntimeError("offline router refused"),
        )
        res_err = cli.run_evidence_interview(
            site_url="https://acme-qs.example.co.uk",
            keyword="construction contract adjudication",
            local_files=[str(site_dir)],
            use_ai_questions=True,
            llm_router=err_router,
        )
        assert res_err["interview"]["generation_mode"] == "deterministic"
        assert "offline router refused" in res_err["interview"]["llm_fallback_reason"]
        assert res_err["interview"]["question_count"] >= 3

        # 3. Prohibited LegalAI SFT model rejected cleanly with exit code 2
        rc_sft = cli.main(
            [
                "--site-url",
                "https://acme-qs.example.co.uk",
                "--keyword",
                "construction contract adjudication",
                "--use-ai-questions",
                "--llm-model",
                "legalai-sft-v19.6",
            ]
        )
        cap = capsys.readouterr()
        assert rc_sft == 2
        assert "sft" in cap.err.lower()

