#!/usr/bin/env python3
"""3-tier Langfuse scoring engine + per-step/per-turn multi-arm benchmark runner.

Tier 1 (Hard Gates, 0 LLM): schema, zero-null JSON-LD, zero slot leaks, acronym casing,
    heading uniqueness, orphan openings, zero invented currency, FAQ count/depth,
    single-line SEO meta, and scope purity.
Tier 2 (DOM/HTML & Cross-Column, 0 LLM): W3C ToC nesting, zero self-linking CTAs,
    zero empty visual slots, SSR token parity, cross-section consistency.
Tier 3 (Independent Cross-Vendor LLM-as-a-Judge): blind 0..1 rubric for factual grounding,
    consistency, positioning clarity, buyer persuasion, and editorial quality.
Multiplicative Gate Rule: any Tier 1 or Tier 2 failure forces overall_score = 0.0.
Latency/cost act ONLY as a <= 0.05 tie-breaker among passing arms within 0.02 of top quality.
"""
from __future__ import annotations

import argparse
import base64
import json
import os
import re
import subprocess
import sys
import time
import urllib.request
import uuid
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from langflow_seo_app.shared.faq_grounder import validate_deep_faqs
from langflow_seo_app.shared.html5_renderer import render_deliverable
from langflow_seo_app.shared.html_seo_auditor import audit_html_deliverable
from langflow_seo_app.shared.llm_client import assert_model_approved, call_approved_llm
from langflow_seo_app.shared.schema_2026 import validate_json_ld_graph
from langflow_seo_app.shared.text_hygiene import check_l4_part_hygiene

GCP_PROJECT = "leadenrich-a2b9d"
LIVE_PROOF_DIR = Path(__file__).resolve().parent / "output" / "live_proof"
LEADERBOARD_PATH = Path(__file__).resolve().parent / "output" / "langfuse_benchmark_leaderboard.json"

PROMPT_VARIANTS: dict[str, str] = {
    "baseline": "Produce the requested field accurately from the brief and upstream context.",
    "hardened_positive_scope": (
        "Reference ONLY the contract forms, statutes, services, and facts stated in the brief. "
        "Keep engagement flow unambiguous (free confidential initial enquiry and written fee proposal before paid work). "
        "Capitalize acronyms (UK, JCT, HGCRA, SEO, GEO). Never invent currency figures, hourly rates, or unverified claims."
    ),
    "editorial_precision": (
        "Write in crisp, senior UK practitioner prose with zero filler or AI clichés. "
        "Reference ONLY facts, contracts, and statutes present in the brief; never introduce excluded forms. "
        "Ensure exact consistency across title, meta description, hero, offer stack, body sections, and FAQs."
    ),
}


def _fetch_secret_in_memory(secret_name: str) -> str:
    try:
        bin_cmd = "gcloud.cmd" if os.name == "nt" else "gcloud"
        return subprocess.check_output(
            [bin_cmd, "secrets", "versions", "access", "latest", f"--secret={secret_name}", f"--project={GCP_PROJECT}", "--quiet"],
            text=True,
            stderr=subprocess.DEVNULL,
        ).strip()
    except Exception:
        return ""


def hydrate_env_from_secret_manager(*, include_anthropic: bool = True, include_langfuse: bool = True) -> dict[str, bool]:
    """Load missing keys in-memory from GCP Secret Manager without ever printing secret values."""
    mapping = {}
    if include_langfuse:
        mapping.update({
            "SEO_LANGFUSE_HOST": "SEO_LANGFUSE_HOST",
            "SEO_LANGFUSE_PUBLIC_KEY": "SEO_LANGFUSE_PUBLIC_KEY",
            "SEO_LANGFUSE_SECRET_KEY": "SEO_LANGFUSE_SECRET_KEY",
        })
    if include_anthropic:
        mapping["ANTHROPIC_API_KEY"] = "ANTHROPIC_API_KEY"
    mapping["DEEPSEEK_API_KEY"] = "DEEPSEEK_API_KEY"
    loaded: dict[str, bool] = {}
    for env_k, sec_k in mapping.items():
        if not os.getenv(env_k, "").strip():
            val = _fetch_secret_in_memory(sec_k)
            if val:
                os.environ[env_k] = val
        loaded[env_k] = bool(os.getenv(env_k, "").strip())
    return loaded


def score_tier1_and_tier2(
    field_id: str,
    candidate_value: Any,
    upstream_fields: dict[str, Any],
    brief: dict[str, Any],
) -> tuple[dict[str, float], dict[str, float], list[str]]:
    """Compute deterministic Tier 1 (hard gates) and Tier 2 (DOM/HTML + cross-column) scores."""
    merged = dict(upstream_fields)
    merged[field_id] = candidate_value
    brief_blob = json.dumps(brief, ensure_ascii=False)
    issues: list[str] = []

    rendered = render_deliverable(
        merged,
        site_base_url=str(brief.get("site_base_url") or "https://example.co.uk"),
        analysis_date=str(brief.get("analysis_date") or "2027-01-01"),
        cta_url=str(brief.get("cta_url") or ""),
        enquiry_email=str(brief.get("enquiry_email") or ""),
        include_faq_schema=bool(brief.get("include_faq_schema", True)),
        brand_name=str(brief.get("brand_name") or ""),
    )
    html_aud = audit_html_deliverable(rendered["html"], rendered["markdown"])
    sch_val = validate_json_ld_graph(rendered["json_ld"], allow_faq_schema=bool(brief.get("include_faq_schema", True)))

    val_str = candidate_value if isinstance(candidate_value, str) else json.dumps(candidate_value, ensure_ascii=False)
    hyg = check_l4_part_hygiene(field_id, val_str, merged, brief_blob) if field_id in ("L4-901", "L4-902", "L4-903", "L4-904", "L4-905", "L4-906") else []
    faq_errs = validate_deep_faqs(rendered["faqs"], expected_count=10) if field_id == "L4-907" else []

    meta_ok = 1.0
    if field_id == "L4-301":
        ok = bool(isinstance(candidate_value, str) and "\n" not in candidate_value.strip() and 35 <= len(candidate_value.strip()) <= 75 and not any(m in candidate_value for m in ("**", "##", "```")))
        meta_ok = 1.0 if ok else 0.0
        if not ok:
            issues.append(f"seo_meta_clean: L4-301 length={len(str(candidate_value).strip())} or multiline/markdown")
    elif field_id == "L4-302":
        ok = bool(isinstance(candidate_value, str) and "\n" not in candidate_value.strip() and 110 <= len(candidate_value.strip()) <= 165 and not any(m in candidate_value for m in ("**", "##", "```")))
        meta_ok = 1.0 if ok else 0.0
        if not ok:
            issues.append(f"seo_meta_clean: L4-302 length={len(str(candidate_value).strip())} or multiline/markdown")

    # Positive scope check: if brief is strictly JCT without NEC, reject any NEC leakage
    brief_low = brief_blob.lower()
    scope_ok = 1.0
    if "jct" in brief_low and not re.search(r"\bnec[34]?\b", brief_low):
        if re.search(r"\bnec[34]?\b", val_str, re.I):
            scope_ok = 0.0
            issues.append("scope_purity: leaked NEC reference absent from JCT-only brief")

    if hyg:
        issues.extend(hyg)
    if faq_errs:
        issues.extend(faq_errs)

    t1 = {
        "schema_valid": 1.0 if sch_val["passed"] else 0.0,
        "zero_null_jsonld": 1.0 if html_aud["json_ld_null_values"] == 0 else 0.0,
        "zero_slot_leak": 1.0 if not html_aud["leaked_slot_labels"] else 0.0,
        "acronym_casing_ok": 1.0 if html_aud["lowercase_uk_hits"] == 0 else 0.0,
        "zero_heading_dup": 0.0 if any("HEADING_DUPLICATION" in e for e in hyg) else 1.0,
        "zero_orphan_opening": 0.0 if any("ORPHAN_OPENING" in e for e in hyg) else 1.0,
        "zero_invented_currency": 0.0 if any("INVENTED_CURRENCY" in e for e in hyg) else 1.0,
        "faq_10_deep_ok": 1.0 if (field_id != "L4-907" or (len(rendered["faqs"]) == 10 and not faq_errs)) else 0.0,
        "seo_meta_clean": meta_ok,
        "scope_purity": scope_ok,
    }
    t2 = {
        "html_valid_toc_nesting": 1.0 if html_aud["invalid_nested_lists"] == 0 else 0.0,
        "html_zero_self_linking_cta": 1.0 if html_aud["self_linking_ctas"] == 0 else 0.0,
        "html_zero_empty_visual_slot": 1.0 if html_aud["empty_visual_slots"] == 0 else 0.0,
        "ssr_token_parity": 1.0 if html_aud["ssr_token_parity"] >= 0.98 else 0.0,
        "cross_section_consistency": 1.0 if (html_aud["faq_grounding_links_count"] == len(rendered["faqs"]) and not any("PRIOR_PART" in e for e in hyg)) else 0.0,
    }
    return t1, t2, issues


def pick_judge_model(candidate_model: str) -> tuple[str, bool]:
    """Select an independent cross-vendor approved judge model."""
    cand = assert_model_approved(candidate_model).lower()
    has_anthropic = bool(os.getenv("ANTHROPIC_API_KEY", "").strip())
    has_deepseek = bool(os.getenv("DEEPSEEK_API_KEY", "").strip())
    if cand.startswith("deepseek") and has_anthropic:
        return "claude-sonnet-5-6", False
    if cand.startswith("claude") and has_deepseek:
        return "deepseek-reasoner", False
    if has_anthropic:
        return "claude-sonnet-5-6", True
    return "deepseek-reasoner", True


def run_tier3_judge(
    field_id: str,
    candidate_value: Any,
    brief: dict[str, Any],
    candidate_model: str,
    *,
    judge_model_override: str = "",
) -> dict[str, Any]:
    """Run blind rubric LLM-as-a-Judge returning 0..1 dimension scores."""
    judge_model, same_vendor = (
        (assert_model_approved(judge_model_override), False)
        if judge_model_override
        else pick_judge_model(candidate_model)
    )
    sys_msg = (
        "You are a strict blind editorial & SEO quality judge. Score ONLY what is written — never reward verbosity or fluff. "
        "Penalize invented prices/facts, scope drift, contradictions, or robotic prose. Return STRICT JSON only."
    )
    prompt = (
        f"Evaluate field {field_id} against the brief.\n"
        "Return JSON with float scores 0.0 to 1.0:\n"
        '{"judge_factual_grounding": 0.0, "judge_cross_section_consistency": 0.0, '
        '"judge_positioning_clarity": 0.0, "judge_buyer_persuasion": 0.0, '
        '"judge_human_editorial_quality": 0.0, "rationale": "short sentence"}\n\n'
        f"BRIEF:\n{json.dumps(brief, ensure_ascii=False)}\n\n"
        f"CANDIDATE OUTPUT:\n{candidate_value if isinstance(candidate_value, str) else json.dumps(candidate_value, ensure_ascii=False)}"
    )
    parsed, used = call_approved_llm(
        system=sys_msg,
        prompt=prompt,
        model_id=judge_model,
        fallback_model="deepseek-chat" if judge_model.startswith("claude") else "claude-sonnet-5-6",
        expect_json=True,
        trace_name=f"langfuse.judge.{field_id}",
    )
    dims = (
        "judge_factual_grounding",
        "judge_cross_section_consistency",
        "judge_positioning_clarity",
        "judge_buyer_persuasion",
        "judge_human_editorial_quality",
    )
    scores = {d: round(max(0.0, min(1.0, float(parsed.get(d, 0.0)))), 4) for d in dims}
    return {
        "judge_model": used,
        "same_vendor_fallback": same_vendor,
        "scores": scores,
        "rationale": str(parsed.get("rationale") or "")[:300],
    }


def compute_final_score(t1: dict[str, float], t2: dict[str, float], t3: dict[str, float]) -> tuple[float, bool]:
    """Multiplicative hard-gate rule: ANY Tier 1/2 failure forces overall_score = 0.0."""
    disqualified = any(v < 1.0 for v in t1.values()) or any(v < 1.0 for v in t2.values())
    if disqualified:
        return 0.0, True
    if not t3:
        return 1.0, False
    return round(sum(t3.values()) / len(t3), 4), False


def rank_arms(arms: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Rank benchmark arms: quality first, latency tie-breaker (<= 0.05) ONLY within 0.02 of top passing quality."""
    passing = [a for a in arms if not a.get("disqualified")]
    top_q = max((float(a.get("overall_score", 0.0)) for a in passing), default=0.0)
    max_lat = max((float(a.get("latency_s", 0.0)) for a in passing), default=1.0) or 1.0

    def _sort_key(a: dict[str, Any]) -> tuple[int, float, float]:
        if a.get("disqualified"):
            return (0, 0.0, -float(a.get("latency_s", 0.0)))
        q = float(a.get("overall_score", 0.0))
        in_band = (top_q - q) <= 0.02
        tie_bonus = 0.05 * (1.0 - min(1.0, float(a.get("latency_s", 0.0)) / max_lat)) if in_band else 0.0
        return (1, round(q + tie_bonus, 6) if in_band else q, -float(a.get("latency_s", 0.0)))

    return sorted(arms, key=_sort_key, reverse=True)


def push_langfuse_trace_and_scores(
    *,
    trace_name: str,
    arm: dict[str, Any],
    input_preview: str,
    output_preview: str,
) -> dict[str, Any]:
    """Post trace-create, generation-create, and named Tier 1/2/3 score-create events to Langfuse."""
    host = (os.getenv("SEO_LANGFUSE_HOST") or os.getenv("LANGFUSE_HOST") or "").strip().rstrip("/")
    pk = (os.getenv("SEO_LANGFUSE_PUBLIC_KEY") or os.getenv("LANGFUSE_PUBLIC_KEY") or "").strip()
    sk = (os.getenv("SEO_LANGFUSE_SECRET_KEY") or os.getenv("LANGFUSE_SECRET_KEY") or "").strip()
    if not (host and pk and sk):
        return {"logged": False, "reason": "langfuse_creds_missing"}
    trace_id = str(uuid.uuid4())
    batch: list[dict[str, Any]] = [
        {"id": str(uuid.uuid4()), "type": "trace-create", "body": {"id": trace_id, "name": trace_name, "tags": [arm["field_id"], arm["model_id"], arm["prompt_variant"]], "metadata": {"disqualified": arm["disqualified"], "judge_model": arm.get("judge_model", ""), "latency_s": arm["latency_s"]}}},
        {"id": str(uuid.uuid4()), "type": "generation-create", "body": {"id": str(uuid.uuid4()), "traceId": trace_id, "name": f"{arm['field_id']}:{arm['prompt_variant']}", "model": arm["model_id"], "input": input_preview[:2000], "output": output_preview[:3000]}},
    ]
    all_scores: dict[str, float] = {**arm["tier1"], **arm["tier2"], **arm["tier3"], "overall_score": float(arm["overall_score"])}
    for s_name, s_val in all_scores.items():
        batch.append({"id": str(uuid.uuid4()), "type": "score-create", "body": {"id": str(uuid.uuid4()), "traceId": trace_id, "name": s_name, "value": float(s_val)}})
    auth = base64.b64encode(f"{pk}:{sk}".encode("utf-8")).decode("ascii")
    req = urllib.request.Request(f"{host}/api/public/ingestion", data=json.dumps({"batch": batch}).encode("utf-8"), headers={"Authorization": f"Basic {auth}", "Content-Type": "application/json"}, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=20) as resp:
            return {"logged": 200 <= resp.status < 300, "http_status": resp.status, "trace_id": trace_id, "score_count": len(all_scores)}
    except Exception as exc:
        return {"logged": False, "error": f"{type(exc).__name__}: {exc}"}


def run_benchmark(field_ids: list[str], models: list[str], variants: list[str], *, snapshot_dir: Path = LIVE_PROOF_DIR, log_langfuse: bool = True) -> dict[str, Any]:
    """Run multi-arm (model_id, prompt_variant) experiments on frozen upstream snapshots."""
    for m in models:
        assert_model_approved(m)
    upstream = json.loads((snapshot_dir / "10_expansion_and_repurposing.out.json").read_text(encoding="utf-8"))
    brief = upstream.get("L1-000") or {}
    results_by_field: dict[str, list[dict[str, Any]]] = {}
    winners: dict[str, dict[str, Any]] = {}

    for fid in field_ids:
        expect_json = fid == "L4-907"
        arms: list[dict[str, Any]] = []
        for model_id in models:
            for variant in variants:
                v_rule = PROMPT_VARIANTS[variant]
                base_task = (
                    "Return ONLY one plain-text SEO title line (45-68 characters). Zero markdown, quotes, or commentary."
                    if fid == "L4-301"
                    else (
                        "Write Part 04: Quote-Driven Methodology & Pricing Criteria starting immediately with '## '. "
                        "Use qualitative break-even decision criteria and comparison tables; zero invented currency/rates."
                        if fid == "L4-904"
                        else "Return STRICT JSON {\"summary\": ..., \"items\": [{\"question\": ..., \"answer\": ..., \"grounded_in\": \"L4-90X\"}]} with EXACTLY 10 deep unique SEO FAQs (55-120 words each) strictly grounded in Parts 01-06."
                    )
                )
                sys_txt = "You are a senior UK SEO & conversion architect. Return JSON only." if expect_json else "You are a senior UK SEO & conversion copywriter."
                ctx_subset = {k: (v[:1800] if isinstance(v, str) else v) for k, v in upstream.items() if k in ("L1-901", "L1-903", "L3-904", "L3-905", "L4-901", "L4-902", "L4-903", "L4-905", "L4-906")}
                prompt = f"{base_task}\n\nVARIANT RULE ({variant}): {v_rule}\n\nBRIEF: {json.dumps(brief, ensure_ascii=False)}\nUPSTREAM: {json.dumps(ctx_subset, ensure_ascii=False)}"
                t0 = time.perf_counter()
                try:
                    val, used_model = call_approved_llm(system=sys_txt, prompt=prompt, model_id=model_id, fallback_model=model_id, expect_json=expect_json, trace_name=f"bench.{fid}.{variant}")
                except Exception as exc:
                    arms.append({"field_id": fid, "model_id": model_id, "prompt_variant": variant, "error": str(exc)[:200], "disqualified": True, "overall_score": 0.0, "latency_s": round(time.perf_counter() - t0, 2), "tier1": {}, "tier2": {}, "tier3": {}})
                    continue
                if fid == "L4-301" and isinstance(val, str):
                    val = next((ln.strip().strip('"\'*#` ') for ln in val.splitlines() if ln.strip()), val.strip())
                lat = round(time.perf_counter() - t0, 2)
                t1, t2, issues = score_tier1_and_tier2(fid, val, upstream, brief)
                j_res = run_tier3_judge(fid, val, brief, used_model)
                overall, disq = compute_final_score(t1, t2, j_res["scores"])
                arm = {
                    "field_id": fid, "model_id": used_model, "prompt_variant": variant,
                    "latency_s": lat, "disqualified": disq, "overall_score": overall,
                    "tier1": t1, "tier2": t2, "tier3": j_res["scores"],
                    "judge_model": j_res["judge_model"], "judge_same_vendor_fallback": j_res["same_vendor_fallback"],
                    "judge_rationale": j_res["rationale"], "issues": issues,
                    "output_preview": (val if isinstance(val, str) else json.dumps(val, ensure_ascii=False))[:400],
                }
                if log_langfuse:
                    arm["langfuse"] = push_langfuse_trace_and_scores(trace_name=f"opt.{fid}.{used_model}.{variant}", arm=arm, input_preview=prompt, output_preview=arm["output_preview"])
                arms.append(arm)
        ranked = rank_arms(arms)
        results_by_field[fid] = ranked
        if ranked:
            winners[fid] = {k: ranked[0].get(k) for k in ("model_id", "prompt_variant", "overall_score", "disqualified", "judge_model", "latency_s")}

    report = {"fields": field_ids, "models": models, "variants": variants, "winners": winners, "leaderboard": results_by_field}
    LEADERBOARD_PATH.parent.mkdir(parents=True, exist_ok=True)
    LEADERBOARD_PATH.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
    return report


def main() -> int:
    ap = argparse.ArgumentParser(description="3-tier Langfuse scoring & multi-arm optimizer.")
    ap.add_argument("--fields", default="L4-301,L4-904,L4-907")
    ap.add_argument("--models", default="deepseek-chat,deepseek-reasoner")
    ap.add_argument("--variants", default="baseline,hardened_positive_scope,editorial_precision")
    ap.add_argument("--no-langfuse", action="store_true")
    args = ap.parse_args()
    hydrate_env_from_secret_manager(include_anthropic=True, include_langfuse=not args.no_langfuse)
    models = [m.strip() for m in args.models.split(",") if m.strip()]
    if os.getenv("ANTHROPIC_API_KEY", "").strip() and "claude-sonnet-5-6" not in models:
        pass  # Keep explicit CLI models; judge automatically picks claude-sonnet-5-6 cross-vendor
    rep = run_benchmark(
        [f.strip() for f in args.fields.split(",") if f.strip()],
        models,
        [v.strip() for v in args.variants.split(",") if v.strip()],
        log_langfuse=not args.no_langfuse,
    )
    print(json.dumps({"winners": rep["winners"], "leaderboard_path": str(LEADERBOARD_PATH)}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
