"""Unit tests for Langfuse routing policy, general column_registry benchmark, and prompt sync."""
from __future__ import annotations

import io
import json
import sys
import urllib.error
from pathlib import Path
from typing import Any

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from langflow_seo_app.shared.column_registry import get_active_fields_by_id
from langflow_seo_app.shared.routing_policy import (
    fetch_production_prompt,
    get_column_policy,
    load_routing_policy,
    promote_winners_to_policy,
    push_prompt_to_langfuse,
    save_routing_policy,
)


def test_routing_policy_defaults_save_and_load(tmp_path: Path) -> None:
    missing = tmp_path / "missing_policy.json"
    dflt = get_column_policy("L4-999", path=missing)
    assert dflt == {
        "model_id": "deepseek-chat",
        "fallback_model": "deepseek-reasoner",
        "prompt_variant": "baseline",
        "system_overlay": "",
        "prompt_overlay": "",
        "score": 0.0,
        "judge_model": "",
    }

    policy_path = tmp_path / "optimal_routing_policy.json"
    saved = save_routing_policy(
        {
            "columns": {
                "L4-301": {
                    "model_id": "deepseek-reasoner",
                    "fallback_model": "deepseek-chat",
                    "prompt_variant": "domain_precision_v2",
                    "system_overlay": "Statutory precision mode.",
                    "prompt_overlay": "Keep SEO title <= 60 chars.",
                    "score": 0.94,
                    "judge_model": "claude-sonnet-5-6",
                }
            }
        },
        path=policy_path,
    )
    assert saved == policy_path
    loaded = load_routing_policy(policy_path)
    assert "L4-301" in loaded["columns"]
    col = get_column_policy("L4-301", path=policy_path)
    assert col["model_id"] == "deepseek-reasoner"
    assert col["fallback_model"] == "deepseek-chat"
    assert col["prompt_variant"] == "domain_precision_v2"
    assert col["system_overlay"] == "Statutory precision mode."
    assert col["prompt_overlay"] == "Keep SEO title <= 60 chars."
    assert col["score"] == 0.94
    assert col["judge_model"] == "claude-sonnet-5-6"
    assert get_column_policy("ABSENT-COL", path=policy_path)["model_id"] == "deepseek-chat"


@pytest.mark.parametrize(
    "bad_model",
    [
        "gemini-3.1-pro-preview",
        "gemini-3-flash-preview",
        "gemini-2.5-flash",
        "claude-haiku-5-5",
        "legalai-v19-6",
        "my-sft-endpoint",
    ],
)
def test_routing_policy_rejects_unapproved_models(tmp_path: Path, bad_model: str) -> None:
    p = tmp_path / "bad_policy.json"
    with pytest.raises(ValueError):
        save_routing_policy({"columns": {"L4-301": {"model_id": bad_model}}}, path=p)

    p.write_text(
        json.dumps({"columns": {"L4-301": {"model_id": bad_model, "fallback_model": "deepseek-reasoner"}}}),
        encoding="utf-8",
    )
    with pytest.raises(ValueError):
        get_column_policy("L4-301", path=p)

    with pytest.raises(ValueError):
        promote_winners_to_policy(
            {
                "winners": {
                    "L4-301": {
                        "model_id": bad_model,
                        "prompt_variant": "domain_precision_v2",
                        "overall_score": 0.95,
                        "disqualified": False,
                    }
                }
            },
            existing_path=tmp_path / "out.json",
        )


def test_promote_winners_skips_disqualified_and_zero_score_arms(tmp_path: Path) -> None:
    policy_path = tmp_path / "optimal_routing_policy.json"
    save_routing_policy(
        {
            "columns": {
                "L4-901": {
                    "model_id": "deepseek-chat",
                    "fallback_model": "deepseek-reasoner",
                    "prompt_variant": "editorial_precision",
                    "prompt_overlay": "Keep existing L4-901 winner.",
                    "score": 0.91,
                    "judge_model": "claude-sonnet-5-6",
                }
            }
        },
        path=policy_path,
    )

    report = {
        "variant_rules": {"domain_precision_v2": "Strict statutory precision overlay."},
        "winners": {
            "L4-301": {
                "model_id": "deepseek-chat",
                "prompt_variant": "domain_precision_v2",
                "overall_score": 0.93,
                "disqualified": False,
                "judge_model": "claude-sonnet-5-6",
                "latency_s": 1.2,
            },
            "L4-904": {
                "model_id": "deepseek-reasoner",
                "prompt_variant": "domain_precision_v2",
                "overall_score": 0.0,
                "disqualified": True,
                "judge_model": "claude-sonnet-5-6",
            },
            "L4-907": {
                "model_id": "deepseek-chat",
                "prompt_variant": "baseline",
                "overall_score": 0.0,
                "disqualified": False,
                "judge_model": "claude-sonnet-5-6",
            },
        },
    }
    res = promote_winners_to_policy(report, existing_path=policy_path)
    assert res["promoted"] == ["L4-301"]
    assert {s["field_id"] for s in res["skipped"]} == {"L4-904", "L4-907"}

    # Existing L4-901 preserved; L4-301 promoted; disqualified/zero-score arms skipped
    assert get_column_policy("L4-901", path=policy_path)["prompt_overlay"] == "Keep existing L4-901 winner."
    c301 = get_column_policy("L4-301", path=policy_path)
    assert c301["model_id"] == "deepseek-chat"
    assert c301["prompt_variant"] == "domain_precision_v2"
    assert c301["prompt_overlay"] == "Strict statutory precision overlay."
    assert c301["score"] == 0.93
    assert "L4-904" not in load_routing_policy(policy_path)["columns"]
    assert "L4-907" not in load_routing_policy(policy_path)["columns"]


def test_langfuse_prompt_push_fetch_and_safe_fallback(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    policy_path = tmp_path / "optimal_routing_policy.json"
    save_routing_policy(
        {
            "columns": {
                "L4-301": {
                    "model_id": "deepseek-chat",
                    "prompt_variant": "domain_precision_v2",
                    "prompt_overlay": "Local fallback L4-301 overlay",
                    "score": 0.92,
                }
            }
        },
        path=policy_path,
    )

    # Missing creds -> safe failure & fallback to local JSON
    for k in ("SEO_LANGFUSE_HOST", "SEO_LANGFUSE_PUBLIC_KEY", "SEO_LANGFUSE_SECRET_KEY", "LANGFUSE_HOST", "LANGFUSE_PUBLIC_KEY", "LANGFUSE_SECRET_KEY"):
        monkeypatch.delenv(k, raising=False)
    push_missing = push_prompt_to_langfuse("seo-L4-301", "Test overlay")
    assert push_missing["synced"] is False
    assert push_missing["reason"] == "langfuse_creds_missing"

    fetch_missing = fetch_production_prompt("seo-L4-301", policy_path=policy_path)
    assert fetch_missing["found"] is True
    assert fetch_missing["source"] == "local_json"
    assert fetch_missing["prompt"] == "Local fallback L4-301 overlay"

    # Mocked Langfuse HTTP 201 push + 200 fetch
    monkeypatch.setenv("SEO_LANGFUSE_HOST", "https://langfuse.example.test")
    monkeypatch.setenv("SEO_LANGFUSE_PUBLIC_KEY", "pk-lf-secret-test")
    monkeypatch.setenv("SEO_LANGFUSE_SECRET_KEY", "sk-lf-super-secret-value")

    class _FakeResp:
        def __init__(self, status: int, body: dict[str, Any]) -> None:
            self.status = status
            self._raw = json.dumps(body).encode("utf-8")

        def read(self) -> bytes:
            return self._raw

        def __enter__(self) -> "_FakeResp":
            return self

        def __exit__(self, *args: Any) -> None:
            return None

    seen_reqs: list[tuple[str, str, dict[str, Any] | None]] = []

    def _fake_urlopen(req: Any, timeout: int = 15) -> _FakeResp:
        body = json.loads(req.data.decode("utf-8")) if req.data else None
        seen_reqs.append((req.get_method(), req.full_url, body))
        if req.get_method() == "POST":
            return _FakeResp(201, {"name": "seo-L4-301", "version": 3, "labels": ["production"]})
        return _FakeResp(200, {"name": "seo-L4-301", "prompt": "Remote Langfuse prompt", "version": 3, "labels": ["production"]})

    monkeypatch.setattr("urllib.request.urlopen", _fake_urlopen)
    res_push = push_prompt_to_langfuse("seo-L4-301", "Remote Langfuse prompt")
    assert res_push["synced"] is True
    assert res_push["http_status"] == 201
    assert res_push["version"] == 3
    assert seen_reqs[0][0] == "POST"
    assert seen_reqs[0][1] == "https://langfuse.example.test/api/public/v2/prompts"
    assert seen_reqs[0][2]["labels"] == ["production"]

    res_fetch = fetch_production_prompt("seo-L4-301", policy_path=policy_path)
    assert res_fetch["found"] is True
    assert res_fetch["source"] == "langfuse"
    assert res_fetch["prompt"] == "Remote Langfuse prompt"
    assert seen_reqs[1][1] == "https://langfuse.example.test/api/public/v2/prompts/seo-L4-301?label=production"

    # Mocked HTTP 500 error -> graceful fallback to local JSON, never prints keys
    def _fail_urlopen(req: Any, timeout: int = 15) -> Any:
        raise urllib.error.HTTPError(req.full_url, 500, "Server Error", {}, io.BytesIO(b"internal error"))

    monkeypatch.setattr("urllib.request.urlopen", _fail_urlopen)
    res_push_err = push_prompt_to_langfuse("seo-L4-301", "Remote Langfuse prompt")
    assert res_push_err["synced"] is False
    assert res_push_err["http_status"] == 500

    res_fetch_fb = fetch_production_prompt("seo-L4-301", policy_path=policy_path)
    assert res_fetch_fb["found"] is True
    assert res_fetch_fb["source"] == "local_json"
    assert res_fetch_fb["http_status"] == 500
    assert res_fetch_fb["prompt"] == "Local fallback L4-301 overlay"

    captured = capsys.readouterr()
    assert "sk-lf-super-secret-value" not in captured.out + captured.err
    assert "pk-lf-secret-test" not in captured.out + captured.err


def test_optimizer_general_columns_no_truncation_and_apply_winners(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import langflow_seo_app.langfuse_optimizer as opt

    assert "domain_precision_v2" in opt.PROMPT_VARIANTS
    v2 = opt.PROMPT_VARIANTS["domain_precision_v2"]
    assert "strictly against the brief" in v2
    assert "60" in v2
    assert "10" in v2
    assert "SEO FAQs" in v2
    assert "jct" not in v2.lower() and "hgcra" not in v2.lower()

    active = get_active_fields_by_id()
    assert {"L3-904", "L4-302", "L4-901", "L4-904", "L4-907"}.issubset(active.keys())

    # Build a snapshot with long (>3500 char) brief & upstream values to verify ZERO truncation
    long_marker_upstream = "UPSTREAM_TAIL_MARKER_Z9"
    long_upstream_l3901 = ("Outline detail for UK JCT 2016/2024 adjudication. " * 90) + long_marker_upstream
    long_marker_brief = "BRIEF_TAIL_MARKER_X7"
    long_source_text = ("JCT 2016/2024 and HGCRA 1996 advisory only. " * 90) + long_marker_brief

    snapshot = {
        "L1-000": {
            "site_base_url": "https://costsandcontracts.co.uk",
            "analysis_date": "2027-01-01",
            "brand_name": "Costs & Contracts",
            "source_text": long_source_text,
            "include_faq_schema": True,
        },
        "L1-001": "UK construction adjudication and contract advisory",
        "L1-901": "landing_page_sales",
        "L1-905": {"subject_dna": {"scope": "JCT 2016/2024 and HGCRA 1996 only"}},
        "L3-901": long_upstream_l3901,
        "L4-301": "UK Construction Adjudication | Costs & Contracts",
        "L4-302": "Fixed-scope UK construction adjudication support under JCT 2016/2024 and HGCRA 1996.",
        "L4-901": "## Overview\n\nSpecialist JCT 2016/2024 advisory.\n",
        "L4-902": "## Core Scope\n\nPayment Notice and Pay Less Notice audits under JCT 2016/2024.\n",
    }
    snap_dir = tmp_path / "snap"
    snap_dir.mkdir()
    (snap_dir / "10_expansion_and_repurposing.out.json").write_text(json.dumps(snapshot), encoding="utf-8")

    monkeypatch.setattr(opt, "LEADERBOARD_PATH", tmp_path / "leaderboard.json")
    monkeypatch.setenv("ANTHROPIC_API_KEY", "dummy-anth")
    monkeypatch.setenv("DEEPSEEK_API_KEY", "dummy-ds")

    candidate_prompts: list[tuple[str, str, str]] = []
    judge_prompts: list[str] = []

    def _fake_llm(*, system: str, prompt: str, model_id: str, fallback_model: str, expect_json: bool, trace_name: str = "") -> tuple[Any, str]:
        if trace_name.startswith("langfuse.judge."):
            judge_prompts.append(prompt)
            return {
                "judge_factual_grounding": 0.94,
                "judge_cross_section_consistency": 0.92,
                "judge_positioning_clarity": 0.93,
                "judge_buyer_persuasion": 0.91,
                "judge_human_editorial_quality": 0.95,
                "rationale": "Strong grounding and precision.",
            }, model_id

        candidate_prompts.append((trace_name, system, prompt))
        if trace_name.startswith("bench.L3-904."):
            return {
                "summary": "Document-grounded JCT 2016/2024 adjudication support starting with a free confidential enquiry.",
                "headline": "JCT 2016/2024 Adjudication Support Built From Your Documents",
                "subheadline": "Costs & Contracts prepares Referral, Response, and Reply drafts under HGCRA 1996 after a free written fee proposal.",
                "primary_cta": "Request Free Confidential Enquiry",
                "secondary_cta": "Send Contract Documents",
                "trust_proof": "Written fee proposal before any paid work begins.",
                "objection_microcopy": "No fixed prices or hourly rates published.",
                "items": [],
            }, model_id
        if trace_name.startswith("bench.L4-302."):
            return (
                "JCT 2016/2024 construction adjudication support and Payment Notice audits. "
                "Free confidential enquiry and written fee proposal before any paid work."
            ), model_id
        return f"## Part 01: Overview\n\nClean UK JCT 2016/2024 output ({'detail ' * 5})TAIL_CAND_MARKER_Q4.", model_id

    monkeypatch.setattr(opt, "call_approved_llm", _fake_llm)

    report = opt.run_benchmark(
        ["L3-904", "L4-302"],
        ["deepseek-chat"],
        ["domain_precision_v2"],
        snapshot_dir=snap_dir,
        log_langfuse=False,
    )
    assert set(report["winners"].keys()) == {"L3-904", "L4-302"}
    assert report["winners"]["L3-904"]["disqualified"] is False
    assert report["winners"]["L4-302"]["disqualified"] is False
    assert report["winners"]["L3-904"]["overall_score"] == pytest.approx(0.93)

    # Verify real column_registry system_instruction/dynamic_prompt were used & ZERO truncation occurred
    assert len(candidate_prompts) == 2
    for _tname, sys_txt, prompt_txt in candidate_prompts:
        assert "3-second confidence" in sys_txt or "seo_meta_description" in prompt_txt
        assert long_marker_brief in prompt_txt
        assert long_marker_upstream in prompt_txt
    for jp in judge_prompts:
        assert long_marker_brief in jp

    # Verify --apply-winners helper persists local policy and handles Langfuse 404 gracefully
    monkeypatch.setenv("SEO_LANGFUSE_HOST", "https://langfuse.example.test")
    monkeypatch.setenv("SEO_LANGFUSE_PUBLIC_KEY", "pk-test")
    monkeypatch.setenv("SEO_LANGFUSE_SECRET_KEY", "sk-test")

    def _reject_prompts(req: Any, timeout: int = 15) -> Any:
        raise urllib.error.HTTPError(req.full_url, 404, "Not Found", {}, io.BytesIO(b"not found"))

    monkeypatch.setattr("urllib.request.urlopen", _reject_prompts)
    policy_file = tmp_path / "optimal_routing_policy.json"
    applied = opt.apply_winners_to_policy_and_langfuse(report, policy_path=policy_file, sync_langfuse=True)
    assert set(applied["promoted"]) == {"L3-904", "L4-302"}
    assert applied["langfuse_prompt_sync"]["L3-904"]["http_status"] == 404
    assert get_column_policy("L3-904", path=policy_file)["prompt_variant"] == "domain_precision_v2"
    assert get_column_policy("L4-302", path=policy_file)["model_id"] == "deepseek-chat"


def test_template_resolution_and_zero_row_placeholders_sent_to_llm(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import langflow_seo_app.langfuse_optimizer as opt

    upstream = {
        "L1-000": {
            "main_keyword": "UK construction adjudication and contract advisory",
            "target_market": "United Kingdom",
            "overall_site_description": "Specialist UK JCT 2016/2024 advisory practice.",
            "content_type_profile": "landing_page_sales",
            "topics": ["adjudication support"],
            "desired_outcome": "free confidential initial enquiry",
        },
        "L1-001": "UK construction adjudication and contract advisory",
        "L1-002": "United Kingdom",
        "L1-901": "landing_page_sales",
        "L1-905": {"tone": "Senior UK commercial practitioner"},
        "L3-902": {"part4": "Qualifying scoping framework"},
        # Note: L4-903 intentionally omitted to verify clean descriptive fallback
    }
    resolved_present = opt.resolve_template_placeholders(
        "Use {{row.L3-902.part_by_part_draft_plan}} and {{keyword}}.",
        upstream,
        upstream["L1-000"],
    )
    assert "{{row." not in resolved_present
    assert "{{" not in resolved_present
    assert "Qualifying scoping framework" in resolved_present
    assert "UK construction adjudication and contract advisory" in resolved_present

    resolved_missing = opt.resolve_template_placeholders(
        "Extend {{row.L4-903.longform_part_03_framework_or_process}}.",
        upstream,
        upstream["L1-000"],
    )
    assert "{{row." not in resolved_missing
    assert "L4-903" not in resolved_missing
    assert "framework or process" in resolved_missing

    # Tier 1 must also flag unresolved {{row.*}} in candidate output
    t1_leak, _t2_leak, errs_leak = opt.score_tier1_and_tier2(
        "L4-904",
        "## Proof\n\nExtending {{row.L4-903.longform_part_03_framework_or_process}} cleanly.\n",
        upstream,
        upstream["L1-000"],
    )
    assert t1_leak["zero_slot_leak"] == 0.0
    assert any("zero_slot_leak" in e and "{{row.*}}" in e for e in errs_leak)

    # Full run_benchmark check on L4-904: zero {{row.*}} in system or user prompt
    snap_dir = tmp_path / "snap_t"
    snap_dir.mkdir()
    (snap_dir / "10_expansion_and_repurposing.out.json").write_text(json.dumps(upstream), encoding="utf-8")
    monkeypatch.setattr(opt, "LEADERBOARD_PATH", tmp_path / "lb.json")
    monkeypatch.setenv("ANTHROPIC_API_KEY", "dummy-anth")
    monkeypatch.setenv("DEEPSEEK_API_KEY", "dummy-ds")

    seen: list[tuple[str, str]] = []

    def _fake_llm(*, system: str, prompt: str, model_id: str, fallback_model: str, expect_json: bool, trace_name: str = "") -> tuple[Any, str]:
        if trace_name.startswith("langfuse.judge."):
            return {
                "judge_factual_grounding": 0.9,
                "judge_cross_section_consistency": 0.9,
                "judge_positioning_clarity": 0.9,
                "judge_buyer_persuasion": 0.9,
                "judge_human_editorial_quality": 0.9,
                "rationale": "Clean.",
            }, model_id
        seen.append((system, prompt))
        return "## Scoping Methodology\n\nQualitative scoping criteria grounded in the brief.\n", model_id

    monkeypatch.setattr(opt, "call_approved_llm", _fake_llm)
    report = opt.run_benchmark(["L4-904"], ["deepseek-chat"], ["field_tailored_v3"], snapshot_dir=snap_dir, log_langfuse=False)
    assert len(seen) == 1
    sys_sent, prompt_sent = seen[0]
    assert "{{row." not in sys_sent and "{{" not in sys_sent
    assert "{{row." not in prompt_sent and "{{" not in prompt_sent
    assert "Senior UK commercial practitioner" in prompt_sent
    assert report["winners"]["L4-904"]["prompt_overlay"] == opt.FIELD_OVERLAYS["L4-904"]


def test_field_tailored_v3_per_field_isolation_and_hgcra_rules() -> None:
    import langflow_seo_app.langfuse_optimizer as opt

    assert "field_tailored_v3" in opt.PROMPT_VARIANTS
    for fid in ("L4-301", "L4-302", "L3-904", "L3-905", "L4-904", "L4-907", "L2-101"):
        assert fid in opt.FIELD_OVERLAYS

    ov_301 = opt.get_field_overlay("L4-301", "field_tailored_v3")
    assert "45 and 60" in ov_301 or "45-60" in ov_301
    assert "EXACTLY 10" not in ov_301
    assert "s.108(2)(d)" not in ov_301
    assert "SEO FAQs" not in ov_301

    ov_904 = opt.get_field_overlay("L4-904", "field_tailored_v3")
    assert "INSUFFICIENT_EVIDENCE" in ov_904
    assert "s.108(2)(d)" not in ov_904
    assert "14 days" not in ov_904
    assert "referring party" not in ov_904
    assert "## " in ov_904
    assert "EXACTLY 10" not in ov_904

    ov_other = opt.get_field_overlay("L6-999", "field_tailored_v3")
    assert ov_other == opt.FIELD_OVERLAYS["_default"]


def test_promote_winners_only_if_better_guards_existing_winners(tmp_path: Path) -> None:
    policy_path = tmp_path / "optimal_routing_policy.json"
    save_routing_policy(
        {
            "columns": {
                "L4-301": {
                    "model_id": "deepseek-chat",
                    "fallback_model": "deepseek-reasoner",
                    "prompt_variant": "domain_precision_v2",
                    "prompt_overlay": "Existing L4-301 high scorer",
                    "score": 0.888,
                    "judge_model": "claude-sonnet-5-6",
                },
                "L4-302": {
                    "model_id": "deepseek-chat",
                    "fallback_model": "deepseek-reasoner",
                    "prompt_variant": "domain_precision_v2",
                    "prompt_overlay": "Existing L4-302",
                    "score": 0.826,
                    "judge_model": "claude-sonnet-5-6",
                },
                "L4-904": {
                    "model_id": "deepseek-reasoner",
                    "fallback_model": "deepseek-chat",
                    "prompt_variant": "editorial_precision",
                    "prompt_overlay": "Old weak L4-904",
                    "score": 0.408,
                    "judge_model": "claude-sonnet-5-6",
                },
            }
        },
        path=policy_path,
    )

    report = {
        "winners": {
            # Lower score -> MUST be skipped when only_if_better=True
            "L4-301": {
                "model_id": "deepseek-reasoner",
                "prompt_variant": "field_tailored_v3",
                "prompt_overlay": "Regressed L4-301",
                "overall_score": 0.85,
                "disqualified": False,
                "judge_model": "claude-sonnet-5-6",
            },
            # Equal score -> allowed to promote (>= existing)
            "L4-302": {
                "model_id": "deepseek-chat",
                "prompt_variant": "field_tailored_v3",
                "prompt_overlay": "Equal-score L4-302",
                "overall_score": 0.826,
                "disqualified": False,
                "judge_model": "claude-sonnet-5-6",
            },
            # Strictly higher score -> promoted
            "L4-904": {
                "model_id": "deepseek-reasoner",
                "prompt_variant": "field_tailored_v3",
                "prompt_overlay": "Improved L4-904",
                "overall_score": 0.78,
                "disqualified": False,
                "judge_model": "claude-sonnet-5-6",
            },
            # Brand new field -> promoted
            "L2-101": {
                "model_id": "deepseek-chat",
                "prompt_variant": "field_tailored_v3",
                "prompt_overlay": "New L2-101",
                "overall_score": 0.86,
                "disqualified": False,
                "judge_model": "claude-sonnet-5-6",
            },
        }
    }

    res = promote_winners_to_policy(report, existing_path=policy_path, only_if_better=True)
    assert set(res["promoted"]) == {"L4-302", "L4-904", "L2-101"}
    assert len(res["skipped"]) == 1
    assert res["skipped"][0]["field_id"] == "L4-301"
    assert res["skipped"][0]["reason"] == "score_below_existing_winner"

    assert get_column_policy("L4-301", path=policy_path)["score"] == 0.888
    assert get_column_policy("L4-301", path=policy_path)["prompt_overlay"] == "Existing L4-301 high scorer"
    assert get_column_policy("L4-302", path=policy_path)["prompt_overlay"] == "Equal-score L4-302"
    assert get_column_policy("L4-904", path=policy_path)["score"] == 0.78
    assert get_column_policy("L2-101", path=policy_path)["score"] == 0.86


def test_anti_invention_v4_and_tailored_l4_overlays(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import langflow_seo_app.langfuse_optimizer as opt

    assert "anti_invention_v4" in opt.PROMPT_VARIANTS
    v4 = opt.PROMPT_VARIANTS["anti_invention_v4"]
    assert "48-hour" in v4
    assert "10-15 pages" in v4
    assert "8+ word phrase >= 4 times" in v4
    assert "s.108(2)(d)" not in v4
    assert "7-day" not in v4
    assert "## " in v4

    for fid in ("L4-901", "L4-902", "L4-903", "L4-904", "L4-905", "L4-906"):
        assert fid in opt.FIELD_OVERLAYS
        ov_v3 = opt.get_field_overlay(fid, "field_tailored_v3")
        ov_v4 = opt.get_field_overlay(fid, "anti_invention_v4")
        assert ov_v3 == opt.FIELD_OVERLAYS[fid]
        assert ov_v3 in ov_v4
        assert v4 in ov_v4
        assert "EXACTLY 10" not in ov_v4
        assert "45 and 60" not in ov_v4
        if fid != "L4-901":
            assert "## " in ov_v3

    assert "16-word" in opt.FIELD_OVERLAYS["L4-901"]
    assert "8+ word phrase" in opt.FIELD_OVERLAYS["L4-902"]
    assert "s.108(2)(d)" not in opt.FIELD_OVERLAYS["L4-902"]
    assert "When NOT to Use" in opt.FIELD_OVERLAYS["L4-905"]
    assert "scorecard" in opt.FIELD_OVERLAYS["L4-906"]
    assert "INSUFFICIENT_EVIDENCE" in opt.FIELD_OVERLAYS["L4-904"]
    assert "published prices" in opt.FIELD_OVERLAYS["L4-904"]
    assert "Tier 1" not in opt.FIELD_OVERLAYS["L4-904"]

    # Nested {{row.L4-903}} -> {{row.L4-902}} inside upstream snapshot must resolve completely
    upstream = {
        "L1-000": {
            "main_keyword": "UK construction adjudication and contract advisory",
            "target_market": "United Kingdom",
            "overall_site_description": "Specialist UK JCT 2016/2024 advisory practice.",
            "content_type_profile": "landing_page_sales",
            "desired_outcome": "free confidential initial enquiry",
        },
        "L4-902": "## Statutory Framework\n\nHGCRA 1996 s.108(2)(d) rules.\n",
        "L4-903": "## Scoping Process\n\n{{row.L4-902.longform_part_02_core_deep_dive}}\n",
    }
    snap_dir = tmp_path / "snap_v4"
    snap_dir.mkdir()
    (snap_dir / "10_expansion_and_repurposing.out.json").write_text(json.dumps(upstream), encoding="utf-8")
    monkeypatch.setattr(opt, "LEADERBOARD_PATH", tmp_path / "lb_v4.json")
    monkeypatch.setenv("ANTHROPIC_API_KEY", "dummy-anth")
    monkeypatch.setenv("DEEPSEEK_API_KEY", "dummy-ds")

    seen_prompts: list[str] = []

    def _fake_llm(*, system: str, prompt: str, model_id: str, fallback_model: str, expect_json: bool, trace_name: str = "") -> tuple[Any, str]:
        if trace_name.startswith("langfuse.judge."):
            return {
                "judge_factual_grounding": 0.9,
                "judge_cross_section_consistency": 0.9,
                "judge_positioning_clarity": 0.9,
                "judge_buyer_persuasion": 0.9,
                "judge_human_editorial_quality": 0.9,
                "rationale": "Grounded and clean.",
            }, model_id
        seen_prompts.append(prompt)
        return "## Quote-Driven Fee Scoping\n\nQualitative scoping across Tier 1, Tier 2, and Tier 3.\n", model_id

    monkeypatch.setattr(opt, "call_approved_llm", _fake_llm)
    report = opt.run_benchmark(["L4-904"], ["deepseek-chat"], ["anti_invention_v4"], snapshot_dir=snap_dir, log_langfuse=False)
    assert len(seen_prompts) == 1
    assert "{{" not in seen_prompts[0]
    assert "ANTI-INVENTION V4 GUARDRAILS" in seen_prompts[0]
    assert report["winners"]["L4-904"]["prompt_variant"] == "anti_invention_v4"
    assert report["winners"]["L4-904"]["prompt_overlay"] == opt.get_field_overlay("L4-904", "anti_invention_v4")


def test_cycle4_seven_core_overlays_present_and_isolated() -> None:
    import langflow_seo_app.langfuse_optimizer as opt

    target_fields = ("L1-905", "L1-005", "L2-102", "L3-901", "L4-908", "L5-901", "L7-601")
    for fid in target_fields:
        assert fid in opt.FIELD_OVERLAYS
        ov = opt.get_field_overlay(fid, "field_tailored_v3")
        assert ov == opt.FIELD_OVERLAYS[fid]
        assert ov != opt.FIELD_OVERLAYS["_default"]
        assert "json" in ov.lower()
        assert "double-brace" in ov.lower() or "{{" not in ov
        # No FAQ or HGCRA statutory cross-field rule soup in any of the 7 core columns
        assert "EXACTLY 10" not in ov
        assert "SEO FAQs" not in ov
        assert "s.108(2)(d)" not in ov
        assert "45 and 60" not in ov

    # Non-legal/non-FAQ visual & omnichannel columns must stay completely free of statutory/legal jargon
    for non_legal_fid in ("L5-901", "L7-601"):
        ov_nl = opt.get_field_overlay(non_legal_fid, "field_tailored_v3")
        assert "HGCRA" not in ov_nl
        assert "JCT" not in ov_nl
        assert "FAQ" not in ov_nl

    assert "inferred_subject_vertical" in opt.FIELD_OVERLAYS["L1-905"]
    assert "primary_audience" in opt.FIELD_OVERLAYS["L1-005"]
    assert "core_entities" in opt.FIELD_OVERLAYS["L2-102"]
    assert "Parts 01-06" in opt.FIELD_OVERLAYS["L3-901"]
    assert "cta_context" in opt.FIELD_OVERLAYS["L4-908"]
    assert "palette_hex" in opt.FIELD_OVERLAYS["L5-901"]
    assert "newsletter" in opt.FIELD_OVERLAYS["L7-601"]


def test_cycle5_eight_overlays_present_and_isolated() -> None:
    import langflow_seo_app.langfuse_optimizer as opt

    target_fields = ("L2-901", "L2-902", "L2-903", "L2-904", "L3-902", "L3-903", "L4-303", "L4-911")
    for fid in target_fields:
        assert fid in opt.FIELD_OVERLAYS
        ov = opt.get_field_overlay(fid, "field_tailored_v3")
        assert ov == opt.FIELD_OVERLAYS[fid]
        assert ov != opt.FIELD_OVERLAYS["_default"]
        assert "double-brace" in ov.lower() or "{{" not in ov
        # No cross-field rule soup from FAQs, SEO title length, or HGCRA timetable clauses
        assert "EXACTLY 10" not in ov
        assert "SEO FAQs" not in ov
        assert "s.108(2)(d)" not in ov
        assert "45 and 60" not in ov
        # No off-scope NEC term leakage in positive-scoping rules
        assert "NEC" not in ov
        if fid != "L4-303":
            assert "json" in ov.lower()

    assert "gsc_genai_surface_metrics" in opt.FIELD_OVERLAYS["L2-901"]
    assert "INSUFFICIENT_DATA" in opt.FIELD_OVERLAYS["L2-901"]
    assert "query_fan_out_lattice" in opt.FIELD_OVERLAYS["L2-902"]
    assert "sub_queries" in opt.FIELD_OVERLAYS["L2-902"]
    assert "discover_local_anti_clickbait_check" in opt.FIELD_OVERLAYS["L2-903"]
    assert "device_segmented_cro_baseline" in opt.FIELD_OVERLAYS["L2-904"]
    assert "4.5%-5.0%" in opt.FIELD_OVERLAYS["L2-904"]
    assert "part_by_part_draft_plan" in opt.FIELD_OVERLAYS["L3-902"]
    assert "internal_linking_graph_plan" in opt.FIELD_OVERLAYS["L3-903"]
    assert "canonical URL slug" in opt.FIELD_OVERLAYS["L4-303"]
    assert "agentic_commerce_feed_attrs" in opt.FIELD_OVERLAYS["L4-911"]
    assert "min_product_image_px" in opt.FIELD_OVERLAYS["L4-911"]


def test_cycle6_nine_overlays_present_and_isolated() -> None:
    import langflow_seo_app.langfuse_optimizer as opt

    target_fields = (
        "L5-902", "L5-903", "L5-904", "L5-905", "L5-906",
        "L6-904", "L7-604", "L7-608", "L7-612",
    )
    for fid in target_fields:
        assert fid in opt.FIELD_OVERLAYS
        ov = opt.get_field_overlay(fid, "field_tailored_v3")
        assert ov == opt.FIELD_OVERLAYS[fid]
        assert ov != opt.FIELD_OVERLAYS["_default"]
        assert "json" in ov.lower()
        assert "double-brace" in ov.lower() or "{{" not in ov
        # No cross-field rule soup from FAQs, SEO title length, or HGCRA timetable clauses
        assert "EXACTLY 10" not in ov
        assert "SEO FAQs" not in ov
        assert "s.108(2)(d)" not in ov
        assert "45 and 60" not in ov
        # Positive-scoping only: no off-scope NEC term leakage
        assert "NEC" not in ov

    assert "hero_image_prompt_pro" in opt.FIELD_OVERLAYS["L5-902"]
    assert "filename_slug" in opt.FIELD_OVERLAYS["L5-902"]
    assert "editorial_illustration_prompts" in opt.FIELD_OVERLAYS["L5-903"]
    assert "5-6" in opt.FIELD_OVERLAYS["L5-903"]
    assert "infographic_data_viz_spec" in opt.FIELD_OVERLAYS["L5-904"]
    assert "pdp_narrative_gallery_prompts" in opt.FIELD_OVERLAYS["L5-905"]
    assert "social_thumbnail_variants" in opt.FIELD_OVERLAYS["L5-906"]
    assert "pmax_governance_config" in opt.FIELD_OVERLAYS["L6-904"]
    assert "OPTED_OUT" in opt.FIELD_OVERLAYS["L6-904"]
    assert "topic_cluster_spoke_expansion_plan" in opt.FIELD_OVERLAYS["L7-604"]
    assert "content_freshness_and_decay_schedule" in opt.FIELD_OVERLAYS["L7-608"]
    assert "langfuse_experiment_and_ab_test_plan" in opt.FIELD_OVERLAYS["L7-612"]


def test_cycle7_flow08_overlays_and_l3905_anti_repetition() -> None:
    import langflow_seo_app.langfuse_optimizer as opt

    flow08_fields = (
        "L5-907", "L5-908", "L5-909", "L5-910",
        "L5-911", "L5-912", "L5-913", "L5-914",
    )
    for fid in flow08_fields:
        assert fid in opt.FIELD_OVERLAYS
        ov = opt.get_field_overlay(fid, "field_tailored_v3")
        assert ov == opt.FIELD_OVERLAYS[fid]
        assert ov != opt.FIELD_OVERLAYS["_default"]
        assert "double-brace" in ov.lower() or "{{" not in ov
        # No cross-field rule soup from FAQs, SEO title length, or HGCRA timetable clauses
        assert "EXACTLY 10" not in ov
        assert "SEO FAQs" not in ov
        assert "s.108(2)(d)" not in ov
        assert "45 and 60" not in ov
        # Positive-scoping only: no off-scope NEC term leakage
        assert "NEC" not in ov
        if fid == "L5-910":
            assert "<speak>" in ov
            assert "do NOT wrap in JSON" in ov
        else:
            assert "json" in ov.lower()

    assert "video_creative_brief" in opt.FIELD_OVERLAYS["L5-907"]
    assert "target_runtime_sec" in opt.FIELD_OVERLAYS["L5-907"]
    assert "video_scene_storyboard_json" in opt.FIELD_OVERLAYS["L5-908"]
    assert "video_ai_generation_prompts" in opt.FIELD_OVERLAYS["L5-909"]
    assert "voice_casting_and_prosody_profile" in opt.FIELD_OVERLAYS["L5-911"]
    assert "loudness_target_lufs" in opt.FIELD_OVERLAYS["L5-911"]
    assert "audio_sound_design_and_music_spec" in opt.FIELD_OVERLAYS["L5-912"]
    assert "voiceover_ducking_db" in opt.FIELD_OVERLAYS["L5-912"]
    assert "video_captions_srt_and_chapters" in opt.FIELD_OVERLAYS["L5-913"]
    assert "video_object_json_ld" in opt.FIELD_OVERLAYS["L5-913"]
    assert "shortform_repurpose_cutdowns" in opt.FIELD_OVERLAYS["L5-914"]
    assert "9:16" in opt.FIELD_OVERLAYS["L5-914"]

    # L3-905 must include explicit CTA anti-repetition directive across cta_ladder
    ov_3905 = opt.get_field_overlay("L3-905", "field_tailored_v3")
    assert "conversion_offer_stack" in ov_3905
    assert "cta_ladder" in ov_3905
    assert "AT MOST ONCE" in ov_3905
    assert "distinct action verb" in ov_3905
    assert "Start / Book / Confirm / Request / Outline / Send" in ov_3905

    # L2-904 must forbid invented lift percentages and stay isolated
    ov_2904 = opt.get_field_overlay("L2-904", "field_tailored_v3")
    assert "device_segmented_cro_baseline" in ov_2904
    assert "4.5%-5.0%" in ov_2904
    assert "percentage lift targets" in ov_2904


def test_cycle8_seven_floor_overlays_tightened_isolated_and_44_of_44_coverage() -> None:
    import langflow_seo_app.langfuse_optimizer as opt
    from langflow_seo_app.policy_scorecard import build_scorecard

    floor_fields = ("L5-910", "L2-904", "L5-913", "L5-914", "L5-908", "L5-909", "L5-906")
    for fid in floor_fields:
        assert fid in opt.FIELD_OVERLAYS
        ov = opt.get_field_overlay(fid, "field_tailored_v3")
        assert ov == opt.FIELD_OVERLAYS[fid]
        assert ov != opt.FIELD_OVERLAYS["_default"]
        # Positive-scoping & isolation invariants
        assert "NEC" not in ov
        assert "EXACTLY 10" not in ov
        assert "SEO FAQs" not in ov
        assert "s.108(2)(d)" not in ov
        assert "45 and 60" not in ov
        assert "double-brace" in ov.lower() or "{{" not in ov
        if fid == "L5-910":
            assert "<speak" in ov
            assert "do NOT wrap in JSON" in ov
            assert "en-GB-RyanNeural" in ov  # explicitly forbidden as invented TTS voice
            assert "CRITICAL ANTI-INHERITANCE RULE" in ov
        else:
            assert "json" in ov.lower()

    # Exact schema & anti-inheritance tightenings per floor column
    assert "INSUFFICIENT_DATA" in opt.FIELD_OVERLAYS["L2-904"]
    assert "schema-supplied reference planning bands" in opt.FIELD_OVERLAYS["L2-904"]
    assert "EXACTLY 3" in opt.FIELD_OVERLAYS["L2-904"]

    assert "on_image_headline" in opt.FIELD_OVERLAYS["L5-906"]
    assert "CRITICAL ANTI-INHERITANCE RULE" in opt.FIELD_OVERLAYS["L5-906"]

    assert "items[0].start_sec == 0" in opt.FIELD_OVERLAYS["L5-908"]
    assert "shots" in opt.FIELD_OVERLAYS["L5-908"]
    assert "CRITICAL ANTI-INHERITANCE RULE" in opt.FIELD_OVERLAYS["L5-908"]

    assert "duration_sec strictly 4, 8, or 12" in opt.FIELD_OVERLAYS["L5-909"]
    assert "CRITICAL ANTI-INHERITANCE RULE" in opt.FIELD_OVERLAYS["L5-909"]

    assert "video_object_json_ld" in opt.FIELD_OVERLAYS["L5-913"]
    assert "contentUrl" in opt.FIELD_OVERLAYS["L5-913"]
    assert "CRITICAL ANTI-INHERITANCE RULE" in opt.FIELD_OVERLAYS["L5-913"]

    assert "30-60s—NEVER 15s" in opt.FIELD_OVERLAYS["L5-914"]
    assert "voiceover_trim" in opt.FIELD_OVERLAYS["L5-914"]
    assert "CRITICAL ANTI-INHERITANCE RULE" in opt.FIELD_OVERLAYS["L5-914"]

    # Preserve 44/44 coverage invariants across optimal_routing_policy.json
    scorecard = build_scorecard(check_langfuse=False)
    assert scorecard["policy_status"] == "ok"
    assert scorecard["total_llm_columns"] == 44
    assert scorecard["promoted_count"] == 44
    assert scorecard["llm_coverage_pct"] == 100.0
    assert scorecard["unpromoted_llm_count"] == 0
    assert scorecard["disqualified_count"] == 0


def test_all_44_overlays_and_policy_prompts_are_domain_agnostic() -> None:
    import re
    import langflow_seo_app.langfuse_optimizer as opt

    bleed_re = re.compile(
        r"\b(?:jct|hgcra|nec[34]?|adjudicat\w*|written fee proposal|three fee tiers|"
        r"statutory workflow|tier 1|pay less notice|free confidential initial enquiry)\b",
        re.IGNORECASE,
    )

    policy = load_routing_policy()
    cols = policy["columns"]
    assert len(cols) == 44

    policy_hits: dict[str, list[str]] = {}
    for fid, entry in cols.items():
        combined = f"{entry.get('system_overlay', '')}\n{entry.get('prompt_overlay', '')}"
        matches = bleed_re.findall(combined)
        if matches:
            policy_hits[fid] = matches
    assert policy_hits == {}, f"Domain bleed found in optimal_routing_policy.json: {policy_hits}"

    overlay_hits: dict[str, list[str]] = {}
    for fid, text in opt.FIELD_OVERLAYS.items():
        matches = bleed_re.findall(text)
        if matches:
            overlay_hits[fid] = matches
    assert overlay_hits == {}, f"Domain bleed found in FIELD_OVERLAYS: {overlay_hits}"
    assert len(opt.FIELD_OVERLAYS) >= 45  # 44 LLM columns + _default

    variant_hits: dict[str, list[str]] = {}
    for vname, text in opt.PROMPT_VARIANTS.items():
        matches = bleed_re.findall(text)
        if matches:
            variant_hits[vname] = matches
    assert variant_hits == {}, f"Domain bleed found in PROMPT_VARIANTS: {variant_hits}"

    # Verify anti_invention_v4 composition across all 44 columns stays clean too
    v4_hits: dict[str, list[str]] = {}
    for fid in cols:
        matches = bleed_re.findall(opt.get_field_overlay(fid, "anti_invention_v4"))
        if matches:
            v4_hits[fid] = matches
    assert v4_hits == {}, f"Domain bleed in get_field_overlay(*, anti_invention_v4): {v4_hits}"

    # Key Cycle 9 invariants
    for fid in ("L4-901", "L4-902"):
        assert "8+ word phrase" in opt.FIELD_OVERLAYS[fid]
        assert ">= 4" in opt.FIELD_OVERLAYS[fid]
    assert "cta_ladder" in opt.FIELD_OVERLAYS["L3-905"]
    assert "distinct action verb" in opt.FIELD_OVERLAYS["L3-905"]
    assert "published" in opt.FIELD_OVERLAYS["L4-911"].lower()
    assert "quote-driven" in opt.FIELD_OVERLAYS["L4-911"].lower()
    assert "published pricing" in opt.FIELD_OVERLAYS["L5-904"].lower()
    assert "quote-driven" in opt.FIELD_OVERLAYS["L5-904"].lower()


def test_tier3_judge_transient_retry_no_400_retry_and_same_vendor_reporting(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import langflow_seo_app.langfuse_optimizer as opt
    import langflow_seo_app.shared.llm_client as llm_client

    monkeypatch.setenv("ANTHROPIC_API_KEY", "dummy-anth")
    monkeypatch.setenv("DEEPSEEK_API_KEY", "dummy-ds")
    monkeypatch.setattr(llm_client, "_log_langfuse_event", lambda *a, **kw: None)

    sleep_calls: list[float] = []
    monkeypatch.setattr(opt.time, "sleep", lambda sec: sleep_calls.append(float(sec)))

    judge_payload = {
        "judge_factual_grounding": 0.88,
        "judge_cross_section_consistency": 0.86,
        "judge_positioning_clarity": 0.84,
        "judge_buyer_persuasion": 0.82,
        "judge_human_editorial_quality": 0.85,
        "rationale": "Grounded and clear.",
    }

    # 1) Billing HTTP 400 -> NEVER retried on Claude; falls back once to deepseek-chat; same_vendor_fallback=True
    anth_calls_400: list[str] = []
    ds_calls_400: list[str] = []

    def _anth_400(model_id: str, system: str, prompt: str, *, timeout_s: int) -> str:
        anth_calls_400.append(model_id)
        raise urllib.error.HTTPError(
            "https://api.anthropic.com/v1/messages",
            400,
            "Bad Request",
            {},
            io.BytesIO(b'{"type":"error","error":{"type":"invalid_request_error","message":"credit balance is too low"}}'),
        )

    def _ds_fallback(model_id: str, system: str, prompt: str, *, json_mode: bool, timeout_s: int) -> str:
        ds_calls_400.append(model_id)
        return json.dumps(judge_payload)

    monkeypatch.setattr(llm_client, "_call_anthropic", _anth_400)
    monkeypatch.setattr(llm_client, "_call_deepseek", _ds_fallback)

    res_400 = opt.run_tier3_judge("L4-902", "## Section\n\nBody.", {"main_keyword": "test"}, "deepseek-chat")
    assert anth_calls_400 == ["claude-sonnet-5-6"]  # zero retries on billing 400
    assert ds_calls_400 == ["deepseek-chat"]
    assert sleep_calls == []
    assert res_400["judge_model"] == "deepseek-chat"
    assert res_400["same_vendor_fallback"] is True

    # 2) Transient HTTP 529 then HTTP 429 -> retried with backoff; succeeds on 3rd attempt with claude-sonnet-5-6
    anth_calls_retry: list[str] = []
    ds_calls_retry: list[str] = []

    def _anth_529_429_then_ok(model_id: str, system: str, prompt: str, *, timeout_s: int) -> str:
        anth_calls_retry.append(model_id)
        if len(anth_calls_retry) == 1:
            raise urllib.error.HTTPError("https://api.anthropic.com/v1/messages", 529, "Overloaded", {}, io.BytesIO(b"overloaded"))
        if len(anth_calls_retry) == 2:
            raise urllib.error.HTTPError("https://api.anthropic.com/v1/messages", 429, "Rate Limited", {}, io.BytesIO(b"rate limit"))
        return json.dumps(judge_payload)

    def _ds_should_not_run(*args: Any, **kwargs: Any) -> str:
        ds_calls_retry.append("called")
        return json.dumps(judge_payload)

    monkeypatch.setattr(llm_client, "_call_anthropic", _anth_529_429_then_ok)
    monkeypatch.setattr(llm_client, "_call_deepseek", _ds_should_not_run)

    res_retry = opt.run_tier3_judge("L4-911", {"summary": "ok"}, {"main_keyword": "test"}, "deepseek-reasoner")
    assert anth_calls_retry == ["claude-sonnet-5-6", "claude-sonnet-5-6", "claude-sonnet-5-6"]
    assert ds_calls_retry == []
    assert sleep_calls == [1.0, 2.0]
    assert res_retry["judge_model"] == "claude-sonnet-5-6"
    assert res_retry["same_vendor_fallback"] is False

    # 3) Monkeypatched call_approved_llm silently returning same-vendor model -> same_vendor_fallback=True
    monkeypatch.setattr(
        opt,
        "call_approved_llm",
        lambda **kwargs: (judge_payload, "deepseek-chat"),
    )
    res_patched = opt.run_tier3_judge("L5-905", {"summary": "ok"}, {"main_keyword": "test"}, "deepseek-reasoner")
    assert res_patched["judge_model"] == "deepseek-chat"
    assert res_patched["same_vendor_fallback"] is True







