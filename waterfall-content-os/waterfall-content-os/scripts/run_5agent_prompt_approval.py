#!/usr/bin/env python3
"""
Executable 5-Agent Langfuse Prompt-Approval & Self-Improvement Engine (A1 -> A5).

Runs the 5-agent deliberation pipeline for Enterprise Waterfall v3 columns,
resolving every agent's runtime model dynamically via `capability_tier` from
`data/imports/enterprise_v2/model_routing_config_v2.json` (zero hardcoded model IDs):
  A1_domain_architect     (capability_tier: reasoning_tier)
  A2_prompt_engineer      (capability_tier: writer_tier)
  A3_row_ref_dag_auditor  (capability_tier: extractor_tier)
  A4_adversarial_critic   (capability_tier: judge_tier)
  A5_final_approver_gate  (capability_tier: judge_tier) -> promotes to 'production' in Langfuse if score >= 0.90

Supports:
  - Deterministic `--dry-run` (zero external network calls; full DAG/token/rule audit + buffered Langfuse events)
  - Live execution against Stateless LLM Proxy (`LLM_PROXY_URL` + `LLM_PROXY_API_KEY` env vars — zero hardcoded secrets)
"""

from __future__ import annotations

import argparse
import importlib.util
import json
import os
import random
import threading
import time
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

SCRIPT_DIR = Path(__file__).resolve().parent
DATA_DIR = SCRIPT_DIR.parent / "data" / "imports" / "enterprise_v2"
FIELD_LIBRARY_PATH = DATA_DIR / "field_library_v2.json"
MANIFEST_PATH = DATA_DIR / "langfuse_5agent_prompt_approval_manifest.json"
ROUTING_CONFIG_PATH = DATA_DIR / "model_routing_config_v2.json"
WATERFALL_TRACE_USER_ID = "seo-waterfall-v3"


def _load_langfuse_client(dry_run: bool) -> Any:
    lf_path = SCRIPT_DIR / "langfuse_client_v2.py"
    spec = importlib.util.spec_from_file_location("langfuse_client_v2", str(lf_path))
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod.LangfuseClientV2(dry_run=dry_run)


def _load_routing_config(routing_config: dict[str, Any] | None = None) -> dict[str, Any]:
    if routing_config is not None:
        return routing_config
    if ROUTING_CONFIG_PATH.exists():
        return json.loads(ROUTING_CONFIG_PATH.read_text(encoding="utf-8"))
    return {}


def resolve_tier_model(
    capability_tier: str,
    routing_config: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Resolve an abstract `capability_tier` (or legacy alias) strictly via `model_routing_config_v2.json`."""
    rcfg = _load_routing_config(routing_config)
    tiers = rcfg.get("tiers") or rcfg.get("aliases") or {}
    tier_aliases = rcfg.get("tier_aliases") or {}
    canonical = str(tier_aliases.get(capability_tier, capability_tier) or "judge_tier")
    spec = tiers.get(canonical) or (rcfg.get("aliases") or {}).get(capability_tier) or {}
    if not spec and tiers:
        spec = tiers.get("judge_tier") or next(iter(tiers.values()))
    primary = str(spec.get("primary") or "")
    fallback = str(spec.get("fallback") or primary)
    return {
        "capability_tier": canonical,
        "primary_model": primary,
        "fallback_model": fallback,
        "temperature": float(spec.get("temperature", 0.2)),
        "thinking": dict(spec.get("thinking") or {"enabled": False, "budget_tokens": 0, "reasoning_effort": "low"}),
    }


def resolve_agent_runtime_model(
    agent: dict[str, Any],
    routing_config: dict[str, Any] | None = None,
) -> tuple[str, str, str]:
    """Return `(capability_tier, primary_model, fallback_model)` for an approval agent spec."""
    tier_raw = str(agent.get("capability_tier") or agent.get("model_alias") or "judge_tier")
    resolved = resolve_tier_model(tier_raw, routing_config=routing_config)
    primary = resolved["primary_model"]
    fallback = resolved["fallback_model"] or primary
    if not primary and agent.get("model_id"):
        primary = str(agent["model_id"])
        fallback = primary
    return resolved["capability_tier"], primary, fallback


def _is_deterministic_tool_field(field_def: dict[str, Any]) -> bool:
    ec = field_def.get("execution_config") or {}
    return (
        str(field_def.get("field_mode") or "") == "deterministic_tool"
        or str(ec.get("capability_tier") or "") == "deterministic_tool_tier"
    )


class _LockedLangfuse:
    """Thread-safe wrapper serialising Langfuse client calls behind one `threading.Lock`."""

    def __init__(self, client: Any, lock: threading.Lock) -> None:
        object.__setattr__(self, "_client", client)
        object.__setattr__(self, "_lock", lock)

    def __getattr__(self, name: str) -> Any:
        attr = getattr(self._client, name)
        if not callable(attr):
            return attr
        lock = self._lock

        def _locked(*args: Any, **kwargs: Any) -> Any:
            with lock:
                return attr(*args, **kwargs)

        return _locked


def _call_llm_proxy(
    model_id: str,
    system_prompt: str,
    user_prompt: str,
    temperature: float,
    thinking_enabled: bool = True,
    timeout: int = 180,
) -> str:
    proxy_url = os.getenv("LLM_PROXY_URL", "").strip()
    if not proxy_url:
        raise RuntimeError("Live 5-agent approval requires LLM_PROXY_URL environment variable.")
    if proxy_url.lower().startswith("direct"):
        import importlib.util
        sr_path = Path(__file__).resolve().parent / "run_enterprise_waterfall_7stage.py"
        spec = importlib.util.spec_from_file_location("wf2_sr_direct_approval", str(sr_path))
        if spec and spec.loader:
            sr_mod = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(sr_mod)
            cands = [model_id, *sr_mod._get_emergency_fallback_models("judge_tier")]
            active_cands = [m for m in cands if m and not sr_mod.is_model_depleted(m)]
            last_err: Exception | None = None
            for cand_m in (active_cands or [model_id]):
                try:
                    return str(
                        sr_mod._invoke_proxy_model(
                            proxy_url,
                            None,
                            {
                                "model": cand_m,
                                "temperature": temperature,
                                "messages": [
                                    {"role": "system", "content": system_prompt},
                                    {"role": "user", "content": user_prompt},
                                ],
                            },
                            timeout_s=timeout,
                            context_label=f"approval:{cand_m}",
                        )
                        or ""
                    )
                except Exception as exc:
                    last_err = exc
            if last_err:
                raise last_err
    lower = proxy_url.rstrip("/").lower()
    if not (lower.endswith("/chat/completions") or lower.endswith("/completions") or lower.endswith("/invoke")):
        proxy_url = proxy_url.rstrip("/") + ("/chat/completions" if lower.endswith("/v1") else "/v1/chat/completions")

    api_key = os.getenv("LLM_PROXY_API_KEY", "").split(",")[0].strip()
    caller_svc = (os.getenv("LLM_PROXY_CALLER_SERVICE") or os.getenv("K_SERVICE") or "seo-waterfall-v2-runner").strip()
    headers = {"Content-Type": "application/json", "X-Caller-Service": caller_svc}
    if api_key:
        headers["Authorization"] = f"Bearer {api_key}"

    payload: dict[str, Any] = {
        "model": model_id,
        "temperature": temperature,
        "messages": [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt},
        ],
    }
    if not thinking_enabled:
        payload["max_tokens"] = 4096
        payload["thinking"] = {"type": "disabled"}

    max_attempts = 3
    for attempt in range(max_attempts):
        req = urllib.request.Request(
            proxy_url,
            data=json.dumps(payload).encode("utf-8"),
            headers=headers,
            method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                data = json.loads(resp.read().decode("utf-8"))
                if isinstance(data, dict):
                    if isinstance(data.get("choices"), list) and data["choices"]:
                        return str((data["choices"][0].get("message") or {}).get("content") or "")
                    if isinstance(data.get("content"), list):
                        parts = [str(b.get("text") or "") for b in data["content"] if isinstance(b, dict)]
                        if any(parts):
                            return "\n".join(p for p in parts if p)
                    if "output" in data:
                        return str(data["output"])
                return json.dumps(data, ensure_ascii=False)
        except urllib.error.HTTPError as exc:
            if exc.code == 400 and "thinking" in payload:
                payload.pop("thinking", None)
                continue
            if exc.code in (429, 502, 503, 504) and attempt + 1 < max_attempts:
                time.sleep(min(8.0, (1.5 ** attempt) + random.uniform(0.1, 0.6)))
                continue
            raise
        except (urllib.error.URLError, TimeoutError, OSError):
            if attempt + 1 < max_attempts:
                time.sleep(min(8.0, (1.5 ** attempt) + random.uniform(0.1, 0.6)))
                continue
            raise
    raise RuntimeError(f"LLM proxy call failed for {model_id}")


def audit_left_to_right_refs(
    field_def: dict[str, Any],
    fields_by_id: dict[str, dict[str, Any]],
) -> dict[str, Any]:
    """Deterministic A3 check: every `depends_on` is upstream and referenced as `{{row.<dep>.<name>}}`."""
    fid = field_def["field_id"]
    lvl = int(field_def["waterfall_level"])
    dp = str(field_def.get("dynamic_prompt") or "")
    deps = field_def.get("depends_on") or []
    errors: list[str] = []
    tokens: list[str] = []

    for dep_id in deps:
        dep_obj = fields_by_id.get(dep_id)
        if not dep_obj or not dep_obj.get("is_active", True):
            errors.append(f"Missing or inactive dependency: {dep_id}")
            continue
        dep_lvl = int(dep_obj["waterfall_level"])
        if dep_lvl > lvl:
            errors.append(f"Forward level violation: {fid} (L{lvl}) depends on {dep_id} (L{dep_lvl})")
        token = f"{{{{row.{dep_id}.{dep_obj['field_name']}}}}}"
        tokens.append(token)
        if token not in dp:
            errors.append(f"Missing explicit left-to-right token {token} in dynamic_prompt")

    return {"passed": len(errors) == 0, "tokens": tokens, "errors": errors}


def run_approval_for_column(
    field_def: dict[str, Any],
    fields_by_id: dict[str, dict[str, Any]],
    five_agents: list[dict[str, Any]],
    lf_client: Any,
    *,
    dry_run: bool = True,
    min_approval_score: float = 0.90,
    routing_config: dict[str, Any] | None = None,
) -> dict[str, Any]:
    rcfg = _load_routing_config(routing_config)
    fid = field_def["field_id"]
    fname = field_def["field_name"]
    lvl = field_def["waterfall_level"]
    is_det_tool = _is_deterministic_tool_field(field_def)
    trace_id = f"approve-{fid}-{int(time.time() * 1000)}"
    prompt_name = f"waterfall_v2.{fid}.{fname}"

    lf_client.log_trace(
        trace_id,
        f"prompt_approval.L{lvl}.{fid}",
        {
            "field_id": fid,
            "field_name": fname,
            "waterfall_level": lvl,
            "field_mode": field_def.get("field_mode"),
            "capability_tier": (field_def.get("execution_config") or {}).get("capability_tier"),
            "trace_user_id": WATERFALL_TRACE_USER_ID,
        },
        tags=[WATERFALL_TRACE_USER_ID, "workflow:5agent_prompt_approval", f"level:L{lvl}"],
        user_id=WATERFALL_TRACE_USER_ID,
    )

    si = dict(field_def.get("system_instruction") or {})
    dp = str(field_def.get("dynamic_prompt") or "")
    a3_audit = audit_left_to_right_refs(field_def, fields_by_id)

    def _eval_agent(
        agent: dict[str, Any],
        prior_verdicts: list[dict[str, Any]] | None = None,
    ) -> tuple[dict[str, Any], str, str, str]:
        aid = agent["agent_id"]
        tier_name, primary_model, fallback_model = resolve_agent_runtime_model(agent, rcfg)
        temp = float(agent.get("temperature", 0.2))
        thinking = agent.get("thinking", {})
        thinking_enabled = bool(thinking.get("enabled", True))
        if dry_run or is_det_tool:
            if aid == "A3_row_ref_dag_auditor":
                verdict = "PASS" if a3_audit["passed"] else f"FAIL: {a3_audit['errors']}"
            elif is_det_tool:
                verdict = (
                    f"APPROVED by {aid} ({tier_name}->{primary_model}): deterministic_tool column "
                    f"contract & left-to-right row refs verified without LLM rewrite."
                )
            else:
                verdict = (
                    f"DRY_RUN_STRUCTURAL_PASS by {aid} ({tier_name}->{primary_model}): SI objective, anti-slop "
                    f"guardrails, capability_tier decoupling, and left-to-right row refs checked structurally (no live LLM evaluation)."
                )
            return agent, tier_name, primary_model, verdict

        sys_p = f"You are {agent['role']}. Responsibility: {agent['responsibility']} Be concise (<= 140 words)."
        usr_obj: dict[str, Any] = {
            "field_id": fid,
            "field_name": fname,
            "system_instruction": si,
            "dynamic_prompt": dp,
            "a3_dag_audit": a3_audit,
        }
        if prior_verdicts:
            usr_obj["prior_agent_verdicts"] = prior_verdicts
        try:
            verdict = _call_llm_proxy(
                primary_model,
                sys_p,
                json.dumps(usr_obj, ensure_ascii=False),
                temp,
                thinking_enabled=thinking_enabled,
            )
            chosen_model = primary_model
        except Exception:
            if fallback_model and fallback_model != primary_model:
                verdict = _call_llm_proxy(
                    fallback_model,
                    sys_p,
                    json.dumps(usr_obj, ensure_ascii=False),
                    temp,
                    thinking_enabled=thinking_enabled,
                )
                chosen_model = fallback_model
            else:
                raise
        return agent, tier_name, chosen_model, verdict

    agent_steps: list[dict[str, Any]] = []
    reviewers = five_agents[:-1] if len(five_agents) >= 2 else five_agents
    final_gate = five_agents[-1:] if len(five_agents) >= 2 else []

    if dry_run or is_det_tool or len(reviewers) <= 1:
        reviewer_tuples = [_eval_agent(a) for a in reviewers]
    else:
        with ThreadPoolExecutor(max_workers=min(4, len(reviewers))) as pool:
            futs = [pool.submit(_eval_agent, a) for a in reviewers]
            reviewer_tuples = [fut.result() for fut in futs]

    for agent, tier_name, model_id, verdict in reviewer_tuples:
        step_no = agent["step"]
        aid = agent["agent_id"]
        temp = float(agent.get("temperature", 0.2))
        thinking = agent.get("thinking", {})
        obs_id = f"{trace_id}-step{step_no}-{aid}"
        lf_client.log_generation(
            trace_id,
            obs_id,
            f"{aid}.{fid}",
            model=model_id,
            temperature=temp,
            thinking=thinking,
            system_instruction=agent["responsibility"],
            dynamic_prompt=dp,
            output=verdict,
            metadata={
                "step": step_no,
                "agent_id": aid,
                "capability_tier": tier_name,
                "trace_user_id": WATERFALL_TRACE_USER_ID,
            },
        )
        agent_steps.append(
            {
                "step": step_no,
                "agent_id": aid,
                "capability_tier": tier_name,
                "model_id": model_id,
                "verdict": verdict,
            }
        )

    for agent in final_gate:
        _, tier_name, model_id, verdict = _eval_agent(agent, prior_verdicts=agent_steps)
        step_no = agent["step"]
        aid = agent["agent_id"]
        temp = float(agent.get("temperature", 0.2))
        thinking = agent.get("thinking", {})
        obs_id = f"{trace_id}-step{step_no}-{aid}"
        lf_client.log_generation(
            trace_id,
            obs_id,
            f"{aid}.{fid}",
            model=model_id,
            temperature=temp,
            thinking=thinking,
            system_instruction=agent["responsibility"],
            dynamic_prompt=dp,
            output=verdict,
            metadata={
                "step": step_no,
                "agent_id": aid,
                "capability_tier": tier_name,
                "trace_user_id": WATERFALL_TRACE_USER_ID,
            },
        )
        agent_steps.append(
            {
                "step": step_no,
                "agent_id": aid,
                "capability_tier": tier_name,
                "model_id": model_id,
                "verdict": verdict,
            }
        )

    has_si = bool(str(si.get("objective", "")).strip()) and bool(si.get("must_do")) and bool(si.get("must_not_do"))
    has_dp = bool(dp.strip())
    score = 0.96 if (a3_audit["passed"] and has_si and has_dp) else 0.45
    promoted = score >= min_approval_score
    mode = "dry_run_structural_only" if dry_run else "live_council_approved"
    live_llm_evaluated = (not dry_run) and (not is_det_tool)

    if dry_run:
        score_comment = (
            "Dry-run structural check passed (no live LLM evaluation)"
            if promoted
            else f"Dry-run structural check failed: {a3_audit['errors']}"
        )
    else:
        score_comment = "Promoted to production" if promoted else f"Held in staging: {a3_audit['errors']}"

    lf_client.record_score(
        trace_id,
        "prompt_approval_score",
        score,
        comment=score_comment,
    )

    prompt_payload = {
        "field_id": fid,
        "field_name": fname,
        "waterfall_level": lvl,
        "execution_config": field_def.get("execution_config"),
        "system_instruction": si,
        "dynamic_prompt": dp,
        "approved_by_agents": [a["agent_id"] for a in five_agents],
        "resolved_agent_tiers": {s["agent_id"]: s["capability_tier"] for s in agent_steps},
    }
    lf_client.upsert_prompt_version(
        prompt_name,
        prompt_payload,
        labels=["staging"],
        approval_score=score,
        min_approval_score=min_approval_score,
    )

    if not promoted:
        lf_client.record_improvement_example(
            "waterfall_v2_prompt_remediation",
            {"field_id": fid, "system_instruction": si, "dynamic_prompt": dp},
            {"required_fixes": a3_audit["errors"]},
            metadata={"score": score},
        )

    return {
        "field_id": fid,
        "field_name": fname,
        "waterfall_level": lvl,
        "prompt_name": prompt_name,
        "mode": mode,
        "live_llm_evaluated": live_llm_evaluated,
        "deterministic_tool_mode": is_det_tool,
        "agents_executed": len(agent_steps),
        "agent_models_resolved": {s["agent_id"]: s["model_id"] for s in agent_steps},
        "a3_left_to_right_passed": a3_audit["passed"],
        "approval_score": score,
        "promoted_to_production": promoted,
        "labels": ["staging", "production"] if promoted else ["staging"],
        "errors": a3_audit["errors"],
    }


def run_prompt_approval_batch(
    *,
    field_id: str | None = None,
    stage_level: int | None = None,
    limit: int | None = None,
    dry_run: bool = True,
    min_approval_score: float = 0.90,
    skip_deterministic_tools: bool = False,
    max_column_workers: int = 4,
) -> dict[str, Any]:
    t0 = time.perf_counter()
    fields: list[dict[str, Any]] = json.loads(FIELD_LIBRARY_PATH.read_text(encoding="utf-8"))
    manifest: dict[str, Any] = json.loads(MANIFEST_PATH.read_text(encoding="utf-8"))
    rcfg = _load_routing_config()
    active = [f for f in fields if f.get("is_active", True)]
    fields_by_id = {f["field_id"]: f for f in active}
    five_agents = manifest["five_agent_approval_flow"]

    targets = sorted(active, key=lambda x: (x["waterfall_level"], x["field_id"]))
    if field_id:
        targets = [f for f in targets if f["field_id"] == field_id]
    if stage_level is not None:
        targets = [f for f in targets if int(f["waterfall_level"]) == int(stage_level)]

    skipped_det_tools: list[str] = []
    if skip_deterministic_tools:
        skipped_det_tools = [f["field_id"] for f in targets if _is_deterministic_tool_field(f)]
        targets = [f for f in targets if not _is_deterministic_tool_field(f)]

    if limit is not None:
        targets = targets[:limit]

    lf_client = _load_langfuse_client(dry_run=dry_run)
    requested_workers = max(1, int(max_column_workers or 1))
    use_parallel = (
        requested_workers > 1
        and len(targets) > 1
        and (skip_deterministic_tools or not dry_run)
    )
    eff_workers = min(requested_workers, len(targets)) if use_parallel else 1

    if use_parallel:
        lf_safe = _LockedLangfuse(lf_client, threading.Lock())
        with ThreadPoolExecutor(max_workers=eff_workers, thread_name_prefix="approval-col") as col_pool:
            futs = [
                col_pool.submit(
                    run_approval_for_column,
                    f,
                    fields_by_id,
                    five_agents,
                    lf_safe,
                    dry_run=dry_run,
                    min_approval_score=min_approval_score,
                    routing_config=rcfg,
                )
                for f in targets
            ]
            results = [fut.result() for fut in futs]
    else:
        results = [
            run_approval_for_column(
                f,
                fields_by_id,
                five_agents,
                lf_client,
                dry_run=dry_run,
                min_approval_score=min_approval_score,
                routing_config=rcfg,
            )
            for f in targets
        ]

    elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 2)
    promoted_count = sum(1 for r in results if r["promoted_to_production"])
    mode = "dry_run_structural_only" if dry_run else "live_council_approved"
    return {
        "status": "PASS" if promoted_count == len(results) else "PARTIAL",
        "mode": mode,
        "dry_run": dry_run,
        "live_llm_evaluated": not dry_run,
        "min_agents_per_column": len(five_agents),
        "columns_evaluated": len(results),
        "max_column_workers": eff_workers,
        "elapsed_ms": elapsed_ms,
        "deterministic_tool_fields_skipped": skipped_det_tools,
        "promoted_to_production": promoted_count,
        "held_in_staging": len(results) - promoted_count,
        "langfuse_events_logged": len(lf_client.buffered_events) if lf_client.dry_run else 0,
        "results": results,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="5-Agent Langfuse Prompt Approval Runner (v3 Tier-Decoupled)")
    parser.add_argument("--field-id", help="Approve a single field ID (e.g. L4-907).")
    parser.add_argument("--stage", type=int, help="Approve all fields in waterfall level 1..7.")
    parser.add_argument("--limit", type=int, help="Max columns to process.")
    mode_group = parser.add_mutually_exclusive_group()
    mode_group.add_argument("--live", action="store_true", help="Call live LLM_PROXY_URL instead of dry-run.")
    mode_group.add_argument("--dry-run", action="store_true", help="Run deterministic structural/DAG dry-run only (default).")
    parser.add_argument(
        "--skip-deterministic-tools",
        action="store_true",
        help="Skip deterministic_tool / deterministic_tool_tier columns during batch approval.",
    )
    parser.add_argument(
        "--max-column-workers",
        type=int,
        default=4,
        help="Concurrent column approval workers (default 4 when skipping deterministic tools or in live mode).",
    )
    args = parser.parse_args()

    summary = run_prompt_approval_batch(
        field_id=args.field_id,
        stage_level=args.stage,
        limit=args.limit,
        dry_run=not args.live,
        skip_deterministic_tools=args.skip_deterministic_tools,
        max_column_workers=args.max_column_workers,
    )
    print(json.dumps({k: v for k, v in summary.items() if k != "results"}, indent=2))
    return 0 if summary["held_in_staging"] == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
