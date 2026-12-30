"""Unit and integration tests for TASK-146: autonomous site discovery & evidence normalization."""

from __future__ import annotations

import hashlib
import importlib.util
import json
import sys
from pathlib import Path
from typing import Any

import pytest

APP_ROOT = Path(__file__).resolve().parents[1]
SCRIPTS_DIR = APP_ROOT / "scripts"
SITE_DISCOVERY_PATH = SCRIPTS_DIR / "site_discovery.py"
RUNNER_PATH = SCRIPTS_DIR / "run_enterprise_waterfall_7stage.py"

FORBIDDEN_SEQ = "".join(["i", "n", "f", "e", "r"])


def _load_module(name: str, path: Path) -> Any:
    if str(SCRIPTS_DIR) not in sys.path:
        sys.path.insert(0, str(SCRIPTS_DIR))
    spec = importlib.util.spec_from_file_location(name, str(path))
    if spec is None or spec.loader is None:
        raise RuntimeError(f"Cannot load {path}")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


@pytest.fixture(scope="module")
def sd() -> Any:
    return _load_module("site_discovery_under_test", SITE_DISCOVERY_PATH)


@pytest.fixture(scope="module")
def runner() -> Any:
    return _load_module("wf_runner_site_discovery_test", RUNNER_PATH)


# ---------------------------------------------------------------------------
# 1. Constants & normalize_evidence_type
# ---------------------------------------------------------------------------
def test_constants_and_aliases(sd: Any) -> None:
    assert sd.SCHEMA_VERSION == "site_discovery_v1"
    assert sd.SITE_TYPES == (
        "local_service",
        "b2b_saas",
        "professional_services",
        "ecommerce",
        "editorial_media",
        "general",
    )
    assert sd.EVIDENCE_CATEGORIES == (
        "credential",
        "measurement",
        "case_study",
        "testimonial",
        "pricing",
        "process",
        "product",
        "shipping",
        "policy",
        "research",
        "team",
        "partner",
        "other",
    )
    assert sd.build_discovery_plan is sd.build_site_discovery_plan


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        (None, ""),
        (123, ""),
        ("", ""),
        ("   ", ""),
        ("Review", "testimonial"),
        ("reviews", "testimonial"),
        ("TESTIMONIALS", "testimonial"),
        ("certification", "credential"),
        ("Certifications", "credential"),
        ("certified", "credential"),
        ("credentials", "credential"),
        ("methodology", "process"),
        ("processes", "process"),
        ("spec", "product"),
        ("specs", "product"),
        ("specification", "product"),
        ("specifications", "product"),
        ("author", "team"),
        ("authors", "team"),
        ("guarantee", "policy"),
        ("policies", "policy"),
        ("study", "research"),
        ("studies", "research"),
        ("returns", "shipping"),
        ("shipping", "shipping"),
        ("delivery", "shipping"),
        ("metrics", "measurement"),
        ("metric", "measurement"),
        ("measurements", "measurement"),
        ("case_study", "case_study"),
        ("Case Study", "case_study"),
        ("case studies", "case_study"),
        ("  Telemetry  ", "telemetry"),
    ],
)
def test_normalize_evidence_type(sd: Any, raw: Any, expected: str) -> None:
    assert sd.normalize_evidence_type(raw) == expected


# ---------------------------------------------------------------------------
# 2. classify_evidence_text ordered precedence
# ---------------------------------------------------------------------------
@pytest.mark.parametrize(
    ("text", "expected"),
    [
        (None, "other"),
        ("", "other"),
        ("Gas Safe registered engineer #123456", "credential"),
        ("ISO 27001 certified and NICEIC accredited", "credential"),
        ("Licensed plumber with £49 callout fee", "credential"),  # 1 beats 2
        ("Fixed fee £85 per hour with written quote", "pricing"),
        ("$199 monthly subscription", "pricing"),
        ("€ 450 deposit required", "pricing"),
        ("Free next-day courier delivery and 30-day returns", "shipping"),
        ("99.99% SLA over 12 months", "measurement"),
        ("Measured 42ms p99 latency under peak load", "measurement"),
        ("cop: 4.2; site: Leeds Plant", "measurement"),
        ("Measured benchmark throughput of 500", "measurement"),
        ("Rated 5 stars on Trustpilot by happy customer", "testimonial"),
        ("Client story showing before and after upgrade", "case_study"),
        ("Annual industry survey and white paper dataset", "research"),
        ("Led by our founders and specialist directors", "team"),
        ("Our six-step inspection and installation workflow", "process"),
        ("Official technology partner integration and reseller", "partner"),
        ("Heavy-duty model specifications with 5-year warranty", "product"),
        ("Full GDPR compliance and transparent refund policy", "policy"),
        ("General company background note without signals", "other"),
    ],
)
def test_classify_evidence_text(sd: Any, text: Any, expected: str) -> None:
    assert sd.classify_evidence_text(text) == expected


# ---------------------------------------------------------------------------
# 3. normalize_first_party_evidence shapes & invariants
# ---------------------------------------------------------------------------
@pytest.mark.parametrize("empty_val", [None, "", "   ", [], (), {}])
def test_normalize_empty_inputs(sd: Any, empty_val: Any) -> None:
    res = sd.normalize_first_party_evidence(empty_val, required_categories=["credential", "pricing"])
    assert res["schema_version"] == "site_discovery_v1"
    assert res["input_kind"] == "none"
    assert res["canonical_items"] == []
    assert res["rich_items"] == []
    assert res["raw_count"] == 0
    assert res["canonical_count"] == 0
    assert res["has_evidence"] is False
    assert res["sources_present"] == []
    assert res["supplied_categories"] == []
    assert res["missing_categories"] == ["credential", "pricing"]
    assert res["coverage_ratio"] == 0.0
    assert res["is_sufficient_for_claims"] is False
    assert res["parse_warning"] == ""
    assert res["error"] == ""


def test_normalize_preserves_exact_canonical_three_keys(sd: Any) -> None:
    ev = [{"type": "telemetry", "statement": "99.99% SLA over 12 months", "source": "internal_ops"}]
    res = sd.normalize_first_party_evidence(ev)
    assert res["input_kind"] == "list"
    assert res["canonical_items"] == ev
    assert list(res["canonical_items"][0].keys()) == ["type", "statement", "source"]
    assert res["rich_items"][0]["category"] == "measurement"
    expected_fp = hashlib.sha256(
        json.dumps(["telemetry", "99.99% SLA over 12 months", "internal_ops"], separators=(",", ":")).encode("utf-8")
    ).hexdigest()[:16]
    assert res["rich_items"][0]["fingerprint"] == expected_fp
    assert res["sources_present"] == ["internal_ops"]
    assert res["supplied_categories"] == ["measurement"]
    assert res["coverage_ratio"] == 1.0
    assert res["is_sufficient_for_claims"] is True


def test_normalize_statementless_dict_leeds_plant(sd: Any) -> None:
    raw = {"site": "Leeds Plant", "cop": 4.2}
    res = sd.normalize_first_party_evidence(raw)
    assert res["input_kind"] == "dict"
    assert res["canonical_count"] == 1
    item = res["canonical_items"][0]
    assert list(item.keys()) == ["type", "statement", "source"]
    assert item["type"] == "measurement"
    assert item["statement"] == "cop: 4.2; site: Leeds Plant"
    assert item["source"] == ""
    assert res["rich_items"][0]["category"] == "measurement"


def test_normalize_statementless_dict_with_nested_container(sd: Any) -> None:
    raw = {"site": "York", "readings": {"b": 2, "a": 1}}
    res = sd.normalize_first_party_evidence(raw)
    assert res["canonical_items"][0]["statement"] == 'readings: {"a": 1, "b": 2}; site: York'
    assert res["canonical_items"][0]["source"] == ""


def test_normalize_wrapper_unwrapping_and_canonical_items_idempotency(sd: Any) -> None:
    wrapped = {"first_party_evidence": {"items": "Gas Safe registered #554433"}}
    res = sd.normalize_first_party_evidence(wrapped)
    assert res["input_kind"] == "str"
    assert res["canonical_items"] == [
        {"type": "credential", "statement": "Gas Safe registered #554433", "source": ""}
    ]

    # Passing the normalized output back in uses canonical_items -> input_kind="list"
    res2 = sd.normalize_first_party_evidence(res)
    assert res2["input_kind"] == "list"
    assert res2["canonical_items"] == res["canonical_items"]

    # Depth cap > 8 does not raise RecursionError
    deep: Any = "ISO 9001 certified"
    for _ in range(12):
        deep = {"evidence": deep}
    res_deep = sd.normalize_first_party_evidence(deep)
    assert res_deep["canonical_count"] == 1


def test_normalize_list_mixed_dedupe_and_malformed_json(sd: Any) -> None:
    raw = [
        None,
        "",
        "   ",
        {"Type": "Review", "Claim": "Great crew on site", "URL": "https://reviews.example/1"},
        {"type": "review", "statement": "Great crew on site", "source": "https://reviews.example/1"},
        '{"statement": "99.9% uptime verified", "source": "statuspage"}',
        "{not valid json",
        ["£75 fixed call-out fee", 42],
        {"records": [{"description": "Next-day courier dispatch", "citation": "ops-handbook"}]},
    ]
    res = sd.normalize_first_party_evidence(
        raw,
        required_categories="testimonial",
    )
    assert res["input_kind"] == "list"
    assert res["raw_count"] == 6
    assert res["canonical_count"] == 5
    assert res["parse_warning"] == "malformed_json_string"
    assert res["error"] == ""
    # First item preserves original "Review" type casing and falls back rich category -> testimonial
    assert res["canonical_items"][0] == {
        "type": "Review",
        "statement": "Great crew on site",
        "source": "https://reviews.example/1",
    }
    assert res["rich_items"][0]["category"] == "testimonial"
    assert res["required_categories"] == ["testimonial"]
    assert res["missing_categories"] == []
    assert res["coverage_ratio"] == 1.0
    assert res["is_sufficient_for_claims"] is True


def test_normalize_top_level_json_str_plain_str_and_unsupported_scalar(sd: Any) -> None:
    # Valid JSON string
    jres = sd.normalize_first_party_evidence(
        json.dumps([{"type": "audit", "statement": "Measured 42ms p99", "source": "bench-2026"}])
    )
    assert jres["input_kind"] == "json_str"
    assert jres["canonical_count"] == 1
    assert jres["parse_warning"] == ""

    # Malformed JSON string
    bad = sd.normalize_first_party_evidence("[broken")
    assert bad["input_kind"] == "json_str"
    assert bad["canonical_count"] == 0
    assert bad["parse_warning"] == "malformed_json_string"
    assert bad["error"] == ""

    # Plain string
    plain = sd.normalize_first_party_evidence("NICEIC accredited electrical contractor")
    assert plain["input_kind"] == "str"
    assert plain["canonical_items"][0]["type"] == "credential"

    # Unsupported top-level scalar
    scalar = sd.normalize_first_party_evidence(999)
    assert scalar["input_kind"] == "other"
    assert scalar["canonical_items"] == []
    assert scalar["error"] == "unsupported_input_type"


# ---------------------------------------------------------------------------
# 4. build_site_discovery_plan classification, precedence & question banks
# ---------------------------------------------------------------------------
def test_discovery_plan_empty_defaults_to_general(sd: Any) -> None:
    plan = sd.build_site_discovery_plan()
    assert plan["schema_version"] == "site_discovery_v1"
    assert plan["site_type"] == "general"
    assert plan["site_type_confidence"] == 0.0
    assert plan["has_profile_signals"] is False
    assert all(v is False for v in plan["detected_signals"].values())
    assert len(plan["detected_signals"]) == 9
    assert plan["required_categories"] == ["measurement", "case_study", "credential", "testimonial", "policy"]
    assert plan["missing_categories"] == plan["required_categories"]
    assert len(plan["discovery_questions"]) == 8
    # JSON serializable & deterministic
    assert json.dumps(plan, sort_keys=True) == json.dumps(sd.build_site_discovery_plan(), sort_keys=True)


@pytest.mark.parametrize(
    ("profile", "expected_site_type", "expected_req"),
    [
        (
            {
                "content_type": "main_service_page",
                "site_description": "Emergency boiler repair and plumbing installer in Birmingham",
                "location": "Birmingham",
            },
            "local_service",
            ["credential", "measurement", "testimonial", "pricing", "process"],
        ),
        (
            {
                "content_type": "technical_deep_dive",
                "site_description": "Enterprise B2B SaaS analytics platform with cloud workflow API",
                "topic": "developer onboarding and CRM integration",
            },
            "b2b_saas",
            ["measurement", "case_study", "product", "credential", "policy"],
        ),
        (
            {
                "site_description": "Chartered accounting and tax advisory consultancy for UK firms",
                "topic": "statutory audit and legal compliance",
            },
            "professional_services",
            ["credential", "case_study", "process", "testimonial", "policy"],
        ),
        (
            {
                "site_description": "Online store with fast checkout, cart discounts, in stock SKU catalogue",
                "topic": "free delivery shipping and returns",
            },
            "ecommerce",
            ["product", "pricing", "shipping", "testimonial", "policy"],
        ),
        (
            {
                "content_type": "informational_blog",
                "site_description": "Independent editorial publication, podcast, and journalist newsletter",
                "topic": "hands-on tutorial and review series",
            },
            "editorial_media",
            ["credential", "research", "team", "case_study", "measurement"],
        ),
    ],
)
def test_discovery_plan_classifies_all_site_types(
    sd: Any,
    profile: dict[str, Any],
    expected_site_type: str,
    expected_req: list[str],
) -> None:
    plan = sd.build_site_discovery_plan(profile)
    assert plan["site_type"] == expected_site_type
    assert 0.0 < plan["site_type_confidence"] <= 1.0
    assert plan["required_categories"] == expected_req
    assert plan["has_profile_signals"] is True

    questions = plan["discovery_questions"]
    assert len(questions) == 8
    seen_q_texts: set[str] = set()
    for idx, q in enumerate(questions, start=1):
        assert q["id"] == f"disc-{expected_site_type}-{idx:02d}"
        assert q["priority"] == idx
        assert q["site_type"] == expected_site_type
        assert q["category"] == q["evidence_category"]
        assert q["question"].strip()
        seen_q_texts.add(q["question"])
    assert len(seen_q_texts) == 8
    # First 5 questions match required categories in exact order
    assert [q["category"] for q in questions[:5]] == expected_req


def test_discovery_plan_precedence_tiebreak_explicit_and_global_location(sd: Any) -> None:
    # Global location is ignored so detected_signals["location"] is False
    plan_global = sd.build_site_discovery_plan({"location": "Global"})
    assert plan_global["detected_signals"]["location"] is False

    # Tie-break in SITE_TYPES order (local_service beats b2b_saas on equal score)
    plan_tie = sd.build_site_discovery_plan({"site_description": "plumber saas"})
    assert plan_tie["site_type_scores"]["local_service"] == 1
    assert plan_tie["site_type_scores"]["b2b_saas"] == 1
    assert plan_tie["site_type"] == "local_service"
    assert plan_tie["site_type_confidence"] == 0.5

    # Explicit valid site_type yields confidence 1.0
    plan_explicit = sd.build_site_discovery_plan(
        {
            "site_type": "ecommerce",
            "site_description": "Local Birmingham plumber",
        }
    )
    assert plan_explicit["site_type"] == "ecommerce"
    assert plan_explicit["site_type_confidence"] == 1.0

    # Source precedence: top-level wins, blanks do not override, explicit content_type arg highest
    plan_prec = sd.build_site_discovery_plan(
        profile_or_state={
            "site_description": "   ",  # blank must not override initial_inputs
            "initial_inputs": {
                "site_description": "Chartered accounting consultancy",
                "content_type": "main_service_page",
                "first_party_evidence": [{"type": "credential", "statement": "Chartered ICAEW", "source": "reg"}],
            },
            "research_brief": {"topic": "tax advisory"},
        },
        content_type="informational_blog",
        first_party_evidence=[],  # explicit empty list overrides profile evidence
        required_categories=["credential", "pricing"],
    )
    assert plan_prec["content_type"] == "informational_blog"
    assert plan_prec["detected_signals"]["site_description"] is True
    assert plan_prec["detected_signals"]["first_party_evidence"] is False
    assert plan_prec["evidence"]["canonical_count"] == 0
    assert plan_prec["required_categories"] == ["credential", "pricing"]


# ---------------------------------------------------------------------------
# 5. format_site_discovery_prompt_block privacy, truncation & hard style rules
# ---------------------------------------------------------------------------
def test_prompt_block_metadata_only_no_leak_and_truncation(sd: Any) -> None:
    secret_statement = "SECRET_STATEMENT_COP_4_91_INTERNAL_ONLY"
    secret_source = "https://private.internal.example/secret-audit-99"
    plan = sd.build_site_discovery_plan(
        profile_or_state={
            "content_type": "main_service_page",
            "site_description": "Birmingham commercial boiler repair",
        },
        first_party_evidence=[
            {"type": "measurement", "statement": secret_statement, "source": secret_source}
        ],
    )
    block = sd.format_site_discovery_prompt_block(plan, max_chars=2000)
    assert "local_service" in block
    assert "measurement" in block
    assert "disc-local_service-01" in block
    assert secret_statement not in block
    assert secret_source not in block
    assert ":pending]" not in block
    assert FORBIDDEN_SEQ not in block.lower()

    # Truncation honored strictly
    short_block = sd.format_site_discovery_prompt_block(plan, max_chars=120)
    assert len(short_block) <= 120
    assert short_block.endswith("...")
    assert sd.format_site_discovery_prompt_block(plan, max_chars=0) == ""
    assert sd.format_site_discovery_prompt_block(None) == ""


def test_hard_style_rule_across_module_and_all_question_banks(sd: Any) -> None:
    source_text = SITE_DISCOVERY_PATH.read_text(encoding="utf-8")
    assert FORBIDDEN_SEQ not in source_text.lower()
    assert ":pending]" not in source_text
    for st in sd.SITE_TYPES:
        plan = sd.build_site_discovery_plan({"site_type": st})
        block = sd.format_site_discovery_prompt_block(plan, max_chars=4000)
        assert FORBIDDEN_SEQ not in block.lower()
        assert ":pending]" not in block


# ---------------------------------------------------------------------------
# 6. Runner integration (run_enterprise_waterfall_7stage.py)
# ---------------------------------------------------------------------------
def test_runner_integration_intake_l1_000_and_prompts(runner: Any) -> None:
    sd_mod = runner._get_site_discovery_module()
    assert sd_mod is not None
    assert sd_mod.SCHEMA_VERSION == "site_discovery_v1"

    # Intake widens first_party_evidence to accept list, string, JSON string, dict
    parsed_list = runner.parse_excel_intake_row(
        {
            "overall_site_description": "Local Birmingham heating engineers",
            "content_type": "main_service_page",
            "keyword": "boiler repair birmingham",
            "first_party_evidence": ["Gas Safe registered #112233"],
        }
    )
    assert parsed_list["initial_inputs"]["first_party_evidence"] == ["Gas Safe registered #112233"]

    parsed_str = runner.parse_excel_intake_row(
        {
            "overall_site_description": "Local Birmingham heating engineers",
            "content_type": "main_service_page",
            "keyword": "boiler repair birmingham",
            "first_party_evidence": "Gas Safe registered #112233",
        }
    )
    assert parsed_str["initial_inputs"]["first_party_evidence"] == "Gas Safe registered #112233"

    # L1-000 normalizes non-list evidence (dict) on both non-contracted and contracted paths
    bundle = runner.load_enterprise_bundle()
    ce = runner._get_contract_enforcer()
    l1_contract_col = ce.load_column_contracts()["L1-000"]
    l1_field = bundle["fields_by_id"]["L1-000"]
    st_dict_ev = runner.init_pipeline_state(
        content_type="main_service_page",
        keyword="industrial heat pumps",
        location="United Kingdom",
        site_description="UK heat pump installer",
        initial_inputs={
            "site_url": "https://thermal.example.co.uk",
            "first_party_evidence": {"site": "Leeds Plant", "cop": 4.2},
        },
    )
    l1_out = runner.execute_deterministic_tool_node(l1_field, st_dict_ev)
    assert l1_out["first_party_evidence"] == [
        {"type": "measurement", "statement": "cop: 4.2; site: Leeds Plant", "source": ""}
    ]
    contracted_field = {**l1_field, "input_contract": {"reads": []}}
    l1_contracted = runner.execute_deterministic_tool_node(contracted_field, st_dict_ev)
    assert l1_contracted["first_party_evidence"] == [
        {"type": "measurement", "statement": "cop: 4.2; site: Leeds Plant", "source": ""}
    ]
    ok, errs = ce.validate_contract_output("L1-000", l1_contracted, contract=l1_contract_col)
    assert ok, errs

    # L4-904 & L4-910 prompts include SITE DISCOVERY PLAN metadata block without leaking evidence
    secret_fact = "UNIQUE_EVIDENCE_FACT_98765"
    secret_src = "internal_secret_source_44"
    st_prompt = runner.init_pipeline_state(
        content_type="main_service_page",
        keyword="emergency boiler repair",
        location="Birmingham",
        site_description="Birmingham emergency boiler repair and heating technicians",
        initial_inputs={
            "site_url": "https://boilers.example.co.uk",
            "first_party_evidence": [
                {"type": "measurement", "statement": secret_fact, "source": secret_src}
            ],
        },
    )
    ctx_by_id, ctx_by_name = runner._state_context_maps(st_prompt)
    for fid in ("L4-904", "L4-910"):
        prompt = runner.render_dynamic_prompt(bundle["fields_by_id"][fid], ctx_by_name, ctx_by_id)
        header = "SITE DISCOVERY PLAN (metadata only; never fabricate answers):"
        assert header in prompt
        # The discovery block is one extras entry, bounded by blank-line separators.
        discovery_block = prompt.split(header, 1)[1].split("\n\n", 1)[0]
        # Discovery block itself never leaks raw statement or source
        assert secret_fact not in discovery_block
        assert secret_src not in discovery_block
        assert ":pending]" not in discovery_block
        assert FORBIDDEN_SEQ not in discovery_block.lower()
        if fid == "L4-910":
            assert "Additional Left-to-Right Row References" in prompt
