"""Tests for universal webpage-of-any-kind 60/60 formula-cascade execution."""
from __future__ import annotations

import base64
import importlib.util
import json
import sys
from pathlib import Path
from typing import Any

import pytest

WATERFALL_ROOT = Path(__file__).resolve().parents[1]
SCRIPTS_DIR = WATERFALL_ROOT / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))


def _load_script(name: str, filename: str) -> Any:
    spec = importlib.util.spec_from_file_location(name, str(SCRIPTS_DIR / filename))
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


wf = _load_script("wf_formula_runner", "run_enterprise_waterfall_7stage.py")
excel = _load_script("wf_formula_excel", "excel_batch_runner.py")
srv = _load_script("wf_formula_server", "waterfall_v2_cloudrun_server.py")


class _HttpLikeSpyExecutor:
    """Mimics a live HTTP executor (carries `_endpoint_url`) without network calls."""

    def __init__(self, runner: Any) -> None:
        self._runner = runner
        self._endpoint_url = "direct://in-project"
        self.called_ids: list[str] = []
        self.prompts_by_id: dict[str, str] = {}

    def __call__(
        self,
        fdef: dict[str, Any],
        cfg: dict[str, Any],
        prompt: str,
        st: dict[str, Any],
    ) -> Any:
        fid = str(fdef["field_id"])
        self.called_ids.append(fid)
        self.prompts_by_id[fid] = prompt
        return self._runner.synthesize_dry_run_value(fdef, st, prompt)


def test_resolve_webpage_profile_covers_diverse_and_custom_kinds() -> None:
    expected_canonical = {
        "homepage": ("homepage", "main_service_page"),
        "Home": ("homepage", "main_service_page"),
        "pricing_page": ("pricing_page", "landing_page_sales"),
        "Pricing Page": ("pricing_page", "landing_page_sales"),
        "about_page": ("about_page", "main_service_page"),
        "About Us": ("about_page", "main_service_page"),
        "product_page": ("product_page", "landing_page_sales"),
        "comparison_page": ("comparison_page", "landing_page_sales"),
        "case_study": ("case_study", "informational_blog"),
        "location_page": ("location_page", "main_service_page"),
        "category_page": ("category_page", "landing_page_sales"),
        "faq_hub": ("faq_hub", "informational_blog"),
        "contact_page": ("contact_page", "main_service_page"),
        "event_page": ("event_page", "landing_page_sales"),
        "portfolio_page": ("portfolio_page", "landing_page_sales"),
        "course_page": ("course_page", "landing_page_sales"),
        "glossary_page": ("glossary_page", "informational_blog"),
        "whitepaper_page": ("whitepaper_page", "technical_deep_dive"),
        "changelog_page": ("changelog_page", "technical_deep_dive"),
    }
    for raw_kind, (exp_kind, exp_canon) in expected_canonical.items():
        prof = wf.resolve_webpage_profile(raw_kind)
        assert prof["webpage_kind"] == exp_kind, raw_kind
        assert prof["canonical_archetype"] == exp_canon, raw_kind
        assert prof["adaptation_rules"].strip(), raw_kind

    custom = wf.resolve_webpage_profile("B2B SaaS Enterprise Security Overview Page")
    assert custom["webpage_kind"] == "B2B SaaS Enterprise Security Overview Page"
    assert custom["canonical_archetype"] in wf.SUPPORTED_CONTENT_TYPES
    assert "B2B SaaS Enterprise Security Overview Page" in custom["adaptation_rules"]

    hybrid = wf.resolve_webpage_profile("Main Service & Pricing Page")
    assert hybrid["webpage_kind"] == "Main Service & Pricing Page"
    assert "Hybrid webpage" in hybrid["adaptation_rules"]


@pytest.mark.parametrize(
    "webpage_kind",
    [
        "pricing_page",
        "about_page",
        "informational_blog",
        "technical_deep_dive",
        "B2B SaaS Enterprise Security Overview Page",
    ],
)
def test_fill_all_columns_dry_run_populates_all_60_active_columns(webpage_kind: str) -> None:
    bundle = wf.load_enterprise_bundle()
    active_ids = {f["field_id"] for f in bundle["fields"] if f.get("is_active", True)}
    assert len(active_ids) == 60

    res = wf.run_pipeline(
        content_type=webpage_kind,
        webpage_kind=webpage_kind,
        keyword="zero trust cloud governance",
        location="United Kingdom",
        site_description="Independent cloud security engineering consultancy for regulated UK enterprises.",
        source_text="SOC 2 Type II readiness, Kubernetes network policy audits, and zero-trust IAM reviews.",
        desired_outcome="book a technical architecture review",
        dry_run=True,
        fill_all_columns=True,
    )
    assert res["status"] == "PASS"
    assert res["fill_all_columns"] is True
    assert set(res["fields"].keys()) == active_ids
    assert res["columns_filled"] == 60
    empty_cols = [fid for fid in active_ids if res["fields"].get(fid) in (None, "", [], {})]
    assert empty_cols == []


def test_http_like_live_formula_mode_fills_60_without_false_insufficient_gates() -> None:
    bundle = wf.load_enterprise_bundle()
    active_ids = {f["field_id"] for f in bundle["fields"] if f.get("is_active", True)}
    spy = _HttpLikeSpyExecutor(wf)

    res = wf.run_pipeline(
        content_type="Pricing Page",
        webpage_kind="Pricing Page",
        keyword="managed cloud finops pricing",
        location="United Kingdom",
        site_description="CloudOps Lab provides fixed-scope cloud cost audits and ongoing FinOps governance for UK SaaS teams.",
        topic="pricing tiers, audit scope, ongoing governance fees",
        desired_outcome="request a tailored FinOps pricing quote",
        source_text=(
            "We offer three engagement scopes: Baseline Audit, Continuous Governance, and Enterprise FinOps Advisory. "
            "Every audit inspects AWS, GCP, and Azure billing exports, Kubernetes idle capacity, and commitment coverage. "
            "Pricing is quote-driven based on cloud account count and monthly spend complexity."
        ),
        initial_inputs={"site_base_url": "https://cloudopslab.co.uk"},
        dry_run=False,
        executor=spy,
        use_batching=False,
        use_adaptive_routing=False,
        max_workers=1,
        max_repair_attempts=0,
        fill_all_columns=True,
    )

    assert res["status"] == "PASS"
    assert res["formula_mode"] is True
    assert set(res["fields"].keys()) == active_ids
    assert res["columns_filled"] == 60

    # Gated columns must execute on the LLM (NOT short-circuited to INSUFFICIENT_*)
    for fid in ("L2-901", "L2-102", "L4-904"):
        assert fid in spy.called_ids, f"{fid} should have executed in formula mode"
        out_txt = json.dumps(res["fields"][fid]) if isinstance(res["fields"][fid], dict) else str(res["fields"][fid])
        assert not out_txt.strip().upper().startswith(("INSUFFICIENT_DATA", "INSUFFICIENT_EVIDENCE", "INSUFFICIENT_INPUT"))

    assert "FORMULA MODE" in spy.prompts_by_id["L2-901"]
    assert "Do NOT emit `INSUFFICIENT_DATA`" in spy.prompts_by_id["L2-901"]
    assert "PROVIDED BRIEF FACTS" in spy.prompts_by_id["L4-904"]
    assert "FORMULA MODE PROOF & METHODOLOGY GROUNDING" in spy.prompts_by_id["L4-904"]
    assert "CloudOps Lab provides fixed-scope cloud cost audits" in spy.prompts_by_id["L4-904"]

    l6_502 = res["fields"]["L6-502"]
    assert l6_502["publish_status"] == "AWAITING_HUMAN_REVIEW"
    ms = res["masterpiece_score"]
    assert isinstance(ms, dict)
    assert ms["composite_score"] >= 82.0


def test_http_like_strict_gates_still_block_when_explicitly_requested() -> None:
    spy = _HttpLikeSpyExecutor(wf)
    res = wf.run_pipeline(
        content_type="main_service_page",
        keyword="industrial heat pump maintenance",
        location="United Kingdom",
        site_description="Commercial thermal systems contractor.",
        start_stage=1,
        end_stage=4,
        dry_run=False,
        executor=spy,
        use_batching=False,
        use_adaptive_routing=False,
        max_workers=1,
        max_repair_attempts=0,
        strict_research_gate=True,
        enforce_evidence_gate=True,
        initial_inputs={"first_party_evidence": []},
    )
    assert "L2-901" not in spy.called_ids
    assert "L4-904" not in spy.called_ids
    assert res["fields"]["L2-901"]["status"] == "INSUFFICIENT_DATA"
    assert res["fields"]["L4-904"] == "INSUFFICIENT_EVIDENCE"


def test_excel_batch_3_diverse_kinds_fills_60_of_60_plus_3_summary_cols() -> None:
    batch = excel.run_excel_batch(
        rows=[
            {
                "webpage_kind": "Pricing Page",
                "keyword": "managed soc pricing uk",
                "site_description": "24/7 managed detection and response team for UK mid-market companies.",
                "desired_outcome": "request a custom SOC quote",
            },
            {
                "webpage_kind": "About Us Page",
                "keyword": "about northbridge engineering",
                "site_description": "Independent structural engineering consultancy serving northern England.",
                "desired_outcome": "schedule a partner consultation",
            },
            {
                "webpage_kind": "Informational Guide",
                "keyword": "jct payment notice guide",
                "site_description": "UK construction contract and adjudication advisory specialists.",
                "desired_outcome": "download checklist and request review",
            },
        ],
        dry_run=True,
        fill_all_columns=True,
        compile_deliverables_per_row=True,
    )
    assert batch["status"] == "PASS"
    assert batch["column_count"] == 63
    assert batch["active_field_count"] == 60
    assert len(batch["row_deliverables"]) == 3
    for rs in batch["resultsSummary"]:
        assert rs["filled_column_count"] == 60
    xlsx_bytes = base64.b64decode(batch["exported_xlsx_base64"].encode("ascii"))
    parsed_rows = excel.read_xlsx_rows(xlsx_bytes)
    assert len(parsed_rows) == 4  # 1 header + 3 data rows
    assert len(parsed_rows[0]) == 63
    for data_row in parsed_rows[1:]:
        assert len(data_row) == 63
        assert all(str(cell).strip() != "" for cell in data_row[:60])


def test_server_generate_masterpiece_returns_60_filled_and_xlsx_export() -> None:
    code, resp = srv.dispatch_request(
        "POST",
        "/v2/generate-masterpiece",
        {
            "webpage_kind": "About Us Page",
            "keyword": "about acme robotics",
            "location": "United Kingdom",
            "site_description": "Acme Robotics builds industrial vision inspection stations for UK manufacturing lines.",
            "desired_outcome": "book an engineering discovery call",
            "dry_run": True,
            "fill_all_columns": True,
            "include_excel_export": True,
        },
    )
    assert code == 200
    assert resp["column_fill_summary"]["active_columns"] == 60
    assert resp["column_fill_summary"]["filled_columns"] == 60
    assert resp["column_fill_summary"]["empty_column_ids"] == []
    assert resp["column_fill_summary"]["webpage_kind"] == "about_page"
    exp = resp["excel_export"]
    assert exp["column_count"] == 63
    assert exp["filled_column_count"] == 60
    xlsx_rows = excel.read_xlsx_rows(base64.b64decode(exp["exported_xlsx_base64"].encode("ascii")))
    assert len(xlsx_rows) == 2
    assert len(xlsx_rows[0]) == 63
    assert all(str(c).strip() != "" for c in xlsx_rows[1][:60])


def test_system_readiness_endpoint_count_preserved() -> None:
    code, resp = srv.dispatch_request("GET", "/v2/system-readiness", {})
    assert code == 200
    assert resp["endpoint_count"] == 36


def test_json_truncation_repair_escalates_away_from_8k_model_to_high_output_approved_model(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    bundle = wf.load_enterprise_bundle()
    l5_909 = bundle["fields_by_id"]["L5-909"]

    monkeypatch.setattr(
        wf,
        "is_model_depleted",
        lambda m: str(m) == "qwen3.8-flash-token-plan",
    )

    seen_cfgs: list[dict[str, Any]] = []
    seen_prompts: list[str] = []

    def _fake_call(
        fdef: dict[str, Any],
        cfg: dict[str, Any],
        prompt: str,
        st: dict[str, Any],
    ) -> Any:
        seen_cfgs.append(dict(cfg))
        seen_prompts.append(prompt)
        if len(seen_cfgs) == 1:
            cfg["_actual_model_used"] = "deepseek-chat"
            return '{"summary":"x","items":[{"a":"cut off'
        cfg["_actual_model_used"] = cfg["primary_model"]
        return wf.synthesize_dry_run_value(fdef, st, prompt)

    init_cfg = {
        "primary_model": "deepseek-chat",
        "fallback_model": "qwen3.8-flash-token-plan",
        "temperature": 0.1,
        "max_tokens": 16384,
    }
    st = wf.init_pipeline_state(
        content_type="main_service_page",
        keyword="uk construction adjudication",
        location="United Kingdom",
    )
    outcome = wf.execute_field_with_self_healing(
        l5_909,
        init_cfg,
        "Generate video prompts JSON.",
        st,
        call_fn=_fake_call,
        rules=bundle["rules"],
        max_repair_attempts=2,
    )
    assert outcome["validation"]["passed"] is True
    assert outcome["repaired"] is True
    assert outcome["attempts_used"] == 2
    assert seen_cfgs[1]["primary_model"] == "claude-sonnet-5-6"
    assert "deepseek-chat" in seen_cfgs[1]["_exclude_models"]
    assert seen_cfgs[1]["max_tokens"] >= 32768
    assert "truncated or had a syntax error" in seen_prompts[1]
    assert "escape all double quotes inside strings" in seen_prompts[1]


def test_generate_masterpiece_forwards_top_level_site_base_url_to_l1_007_and_l6_502() -> None:
    code, resp = srv.dispatch_request(
        "POST",
        "/v2/generate-masterpiece",
        {
            "webpage_kind": "Main Service & Pricing Page",
            "content_type": "main_service_page",
            "keyword": "uk construction adjudication advisory",
            "location": "United Kingdom",
            "site_base_url": "https://costs-and-contracts-demo.co.uk",
            "site_description": "Specialist UK construction contract advisory and adjudication support.",
            "topic": "JCT and NEC contract audits and adjudication representation",
            "desired_outcome": "request a confidential contract review",
            "source_text": "Quote-driven fixed-scope reviews across three tiers.",
            "dry_run": True,
            "defer_media": False,
            "fill_all_columns": True,
            "include_pipeline_result": True,
        },
    )
    assert code == 200
    fields = resp["pipeline_result"]["fields"]
    assert fields["L1-007"] == "https://costs-and-contracts-demo.co.uk"
    assert fields["L6-502"]["canonical_url"].startswith("https://costs-and-contracts-demo.co.uk/")
    assert fields["L6-502"]["publish_status"] == "AWAITING_HUMAN_REVIEW"


def test_l4_render_prompt_includes_zero_duplication_and_prior_headings() -> None:
    bundle = wf.load_enterprise_bundle()
    st = wf.init_pipeline_state(
        content_type="main_service_page",
        webpage_kind="Main Service & Pricing Page",
        keyword="uk construction adjudication",
        location="United Kingdom",
        site_description="Specialist UK construction advisory.",
        source_text="Fixed-scope contract review and adjudication representation.",
        fill_all_columns=True,
        formula_mode=True,
    )
    st["_formula_brief_mode"] = True
    st["_formula_evidence_mode"] = True
    st["fields"]["L4-904"] = {
        "value": (
            "## Part 4: Proof\n\n"
            "### The commercial case for reviewing\n\nSome proof text.\n\n"
            "### Worked example\n\nIllustrative scenario.\n"
        )
    }
    prompt_904 = wf.render_dynamic_prompt(bundle["fields_by_id"]["L4-904"], st)
    assert "buyer decision criteria" in prompt_904
    assert "Self-verification checklist" in prompt_904
    assert "verification checklists" not in prompt_904
    assert "STRICT NO-INVENTED-FIGURES OVERRIDE" in prompt_904

    prompt_905 = wf.render_dynamic_prompt(bundle["fields_by_id"]["L4-905"], st)
    assert "PART CONTINUATION & ZERO-DUPLICATION RULE" in prompt_905
    assert "ALREADY COVERED HEADINGS IN EARLIER PARTS" in prompt_905
    assert "The commercial case for reviewing" in prompt_905
    assert "begin IMMEDIATELY with this part's first" in prompt_905


def test_l4_self_healing_catches_prior_part_duplication_and_process_leakage() -> None:
    bundle = wf.load_enterprise_bundle()
    l4_905 = bundle["fields_by_id"]["L4-905"]
    st = wf.init_pipeline_state(
        content_type="main_service_page",
        keyword="uk construction adjudication",
        location="United Kingdom",
        fill_all_columns=True,
    )
    filler_para = (
        "Contract teams reviewing payment notices under JCT and NEC forms benefit from checking "
        "every milestone date, pay less notice window, and substantiation schedule before issuing "
        "or responding to a statutory adjudication referral. "
    ) * 14
    mock_904 = (
        "## Part 4: Commercial Proof and Worked Scenarios\n\n"
        "### Alpha Subsection\n\n"
        f"{filler_para}\n\n"
        "### Beta Subsection\n\n"
        f"{filler_para}\n"
    )
    assert len(mock_904.split()) >= 650
    st["fields"]["L4-904"] = {"value": mock_904}

    calls: list[int] = []

    def _fake_call(
        fdef: dict[str, Any],
        cfg: dict[str, Any],
        prompt: str,
        state: dict[str, Any],
    ) -> Any:
        calls.append(1)
        if len(calls) == 1:
            return f"{mock_904}\n\n### Self-verification checklist\n- checked\n"
        return wf.synthesize_dry_run_value(fdef, state, prompt)

    outcome = wf.execute_field_with_self_healing(
        l4_905,
        {"primary_model": "deepseek-chat", "fallback_model": "claude-sonnet-5-6"},
        "Write Part 5.",
        st,
        call_fn=_fake_call,
        rules=bundle["rules"],
        max_repair_attempts=2,
    )
    assert outcome["validation"]["passed"] is True
    assert outcome["repaired"] is True
    assert outcome["attempts_used"] == 2
    err_blob = " ".join(str(e) for e in outcome["attempt_history"][0]["errors"])
    assert "VAL_L4_PROCESS_LEAKAGE" in err_blob
    assert "VAL_L4_PRIOR_PART_DUPLICATION" in err_blob


def test_l4_self_healing_catches_invented_currency_orphan_opening_and_transition_duplication() -> None:
    bundle = wf.load_enterprise_bundle()
    l4_904 = bundle["fields_by_id"]["L4-904"]
    l4_905 = bundle["fields_by_id"]["L4-905"]

    # Part A: L4-904 invented currency when brief has no currency figures
    st_a = wf.init_pipeline_state(
        content_type="main_service_page",
        keyword="uk construction adjudication",
        location="United Kingdom",
        site_description="UK construction contract advisory practice.",
        source_text="Quote-driven fixed-scope advisory across three tiers.",
        fill_all_columns=True,
        formula_mode=True,
    )
    st_a["_formula_evidence_mode"] = True
    clean_body = (
        "Check every deadline early. "
        "Contract teams reviewing payment notices under JCT and NEC forms compare the operational "
        "cost of delayed decisions, missed notice windows, and avoidable rework against the written "
        "quoted fee before choosing an engagement tier. "
        "Clear records win disputes. "
    ) * 14
    clean_904 = (
        "## Part 4: Qualitative Proof and Decision Criteria\n\n"
        f"{clean_body}\n\n"
        "### Buyer Decision Matrix\n\n"
        f"{clean_body}\n"
    )
    bad_904 = (
        "## Part 4: Benchmarking the Audit\n\n"
        "Assume a £120,000 disputed sum at £65 per hour internal management cost.\n\n"
        f"{clean_body}\n"
    )
    assert len(clean_904.split()) >= 650

    calls_a: list[int] = []

    def _fake_call_a(
        fdef: dict[str, Any],
        cfg: dict[str, Any],
        prompt: str,
        state: dict[str, Any],
    ) -> Any:
        calls_a.append(1)
        return bad_904 if len(calls_a) == 1 else clean_904

    outcome_a = wf.execute_field_with_self_healing(
        l4_904,
        {"primary_model": "deepseek-chat", "fallback_model": "claude-sonnet-5-6"},
        "Write Part 4.",
        st_a,
        call_fn=_fake_call_a,
        rules=bundle["rules"],
        max_repair_attempts=2,
    )
    assert outcome_a["validation"]["passed"] is True
    assert outcome_a["repaired"] is True
    assert outcome_a["attempts_used"] == 2
    err_blob_a = " ".join(str(e) for e in outcome_a["attempt_history"][0]["errors"])
    assert "VAL_L4_INVENTED_CURRENCY_OR_RATE" in err_blob_a

    # Part B: L4-905 orphan opening + duplicated transition sentence from L4-904
    st_b = wf.init_pipeline_state(
        content_type="main_service_page",
        keyword="uk construction adjudication",
        location="United Kingdom",
        fill_all_columns=True,
        formula_mode=True,
    )
    dup_trans = (
        "The next section compares the three tiers on value rather than on price, "
        "and walks through the consultative process."
    )
    st_b["fields"]["L4-904"] = {
        "value": f"## Part 4: Proof\n\n### Unique Part 4 Heading\n\n{clean_body}\n\n{dup_trans}"
    }
    bad_905 = (
        f"{dup_trans}\n\n"
        "## Failure Modes and Troubleshooting\n\n"
        f"{clean_body}\n\n"
        f"{dup_trans}\n"
    )

    calls_b: list[int] = []

    def _fake_call_b(
        fdef: dict[str, Any],
        cfg: dict[str, Any],
        prompt: str,
        state: dict[str, Any],
    ) -> Any:
        calls_b.append(1)
        if len(calls_b) == 1:
            return bad_905
        return wf.synthesize_dry_run_value(fdef, state, prompt)

    outcome_b = wf.execute_field_with_self_healing(
        l4_905,
        {"primary_model": "deepseek-chat", "fallback_model": "claude-sonnet-5-6"},
        "Write Part 5.",
        st_b,
        call_fn=_fake_call_b,
        rules=bundle["rules"],
        max_repair_attempts=2,
    )
    assert outcome_b["validation"]["passed"] is True
    assert outcome_b["repaired"] is True
    assert outcome_b["attempts_used"] == 2
    err_blob_b = " ".join(str(e) for e in outcome_b["attempt_history"][0]["errors"])
    assert "VAL_L4_ORPHAN_OPENING" in err_blob_b
    assert "VAL_L4_TRANSITION_DUPLICATION" in err_blob_b
