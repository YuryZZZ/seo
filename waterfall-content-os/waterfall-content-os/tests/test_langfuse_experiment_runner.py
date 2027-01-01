#!/usr/bin/env python3
"""Tests for Langfuse Multi-Run Step & Turn Experiment, Comparison & Winner-Promotion Engine."""

from __future__ import annotations

import ast
import importlib.util
import json
import sys
import unittest
from pathlib import Path
from typing import Any

SCRIPTS_DIR = Path(__file__).resolve().parents[1] / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))


def _load_mod(name: str, filename: str) -> Any:
    path = SCRIPTS_DIR / filename
    spec = importlib.util.spec_from_file_location(name, str(path))
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


exp = _load_mod("test_lf_exp_runner", "langfuse_experiment_runner.py")
runner = _load_mod("test_lf_stage_runner", "run_enterprise_waterfall_7stage.py")
srv = _load_mod("test_lf_cloudrun_srv", "waterfall_v2_cloudrun_server.py")


class _FakeLangfuseClient:
    def __init__(self, *, dry_run: bool = False) -> None:
        self.dry_run = dry_run
        self.host = "https://langfuse.test.local"
        self.prompts: dict[str, dict[str, Any]] = {}
        self.traces: list[dict[str, Any]] = []
        self.generations: list[dict[str, Any]] = []
        self.scores: list[dict[str, Any]] = []
        self.buffered_events: list[dict[str, Any]] = []

    def ensure_dataset(self, name: str, description: str = "") -> dict[str, Any]:
        return {"ok": True, "name": name, "description": description}

    def log_trace(self, trace_id: str, name: str, metadata: dict[str, Any], **kwargs: Any) -> dict[str, Any]:
        ev = {"trace_id": trace_id, "name": name, "metadata": metadata, **kwargs}
        self.traces.append(ev)
        self.buffered_events.append(ev)
        return {"ok": True}

    def log_generation(self, trace_id: str, obs_id: str, name: str, **kwargs: Any) -> dict[str, Any]:
        ev = {"trace_id": trace_id, "obs_id": obs_id, "name": name, **kwargs}
        self.generations.append(ev)
        self.buffered_events.append(ev)
        return {"ok": True}

    def record_score(self, trace_id: str, name: str, value: float, **kwargs: Any) -> dict[str, Any]:
        ev = {"trace_id": trace_id, "name": name, "value": value, **kwargs}
        self.scores.append(ev)
        self.buffered_events.append(ev)
        return {"ok": True}

    def upsert_prompt_version(self, name: str, prompt: Any, **kwargs: Any) -> dict[str, Any]:
        self.prompts[name] = {
            "prompt": prompt,
            "version": 1,
            "labels": list(kwargs.get("labels") or []),
        }
        return {"ok": True, "name": name}

    def get_prompt(self, name: str, *, label: str = "production") -> dict[str, Any]:
        entry = self.prompts.get(name)
        if not entry or (label and label not in entry["labels"]):
            return {"ok": False, "error": "not_found"}
        return {"ok": True, "data": entry}


class TestLangfuseExperimentRunner(unittest.TestCase):
    def test_structural_hygiene_no_utcnow_and_strict_allow_nan(self) -> None:
        src = (SCRIPTS_DIR / "langfuse_experiment_runner.py").read_text(encoding="utf-8")
        self.assertNotIn("utcnow(", src)
        tree = ast.parse(src)
        for node in ast.walk(tree):
            if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute):
                if node.func.attr in ("dumps", "dump") and isinstance(node.func.value, ast.Name) and node.func.value.id == "json":
                    kw_map = {kw.arg: kw.value for kw in node.keywords}
                    self.assertIn("allow_nan", kw_map, f"json.{node.func.attr} missing allow_nan=False at line {node.lineno}")
                    self.assertIsInstance(kw_map["allow_nan"], ast.Constant)
                    self.assertIs(kw_map["allow_nan"].value, False)

    def test_multi_run_step_turn_experiment_compares_and_promotes_winner(self) -> None:
        fake_lf = _FakeLangfuseClient(dry_run=False)
        bundle = runner.load_enterprise_bundle()
        fdef = bundle["fields_by_id"]["L1-905"]

        def _fake_exec(fd: dict[str, Any], cfg: dict[str, Any], turn_sys: str, turn_prompt: str, state: dict[str, Any]) -> Any:
            val = runner.synthesize_dry_run_value(fd, state, turn_prompt)
            # Make glm-5.4 + candidate_deep_grounded clearly outperform baseline
            if cfg.get("primary_model") == "qwen3.8-max-token-plan" and "TURN DISCIPLINE" not in turn_prompt:
                # Inject AI-slop phrase to lower anti_slop_score on baseline
                if isinstance(val, dict):
                    val = dict(val)
                    val["tone_note"] = "Delve into this revolutionary solution in today's fast-paced digital landscape."
            return val

        report = exp.run_langfuse_step_turn_experiment(
            field_ids=["L1-905"],
            turn_types=["turn_0_initial", "turn_1_repair", "council_r2_critique"],
            models=["glm-5.4", "qwen3.8-max-token-plan"],
            variant_names=["baseline", "candidate_hardened", "candidate_deep_grounded"],
            runs_per_arm=2,
            dry_run=False,
            promote_winners=True,
            persist_to_langfuse=True,
            persist_to_gcs=False,
            lf_client=fake_lf,
            executor_fn=_fake_exec,
            experiment_id="unit-exp-001",
        )

        self.assertEqual(report["status"], "ok")
        self.assertEqual(report["total_slots_compared"], 3)
        # 1 field * 3 turns * 2 models * 3 variants * 2 runs = 36 trials
        self.assertEqual(report["total_trials"], 36)
        self.assertEqual(len(fake_lf.traces), 36)
        self.assertEqual(len(fake_lf.generations), 36)
        self.assertEqual(len(fake_lf.scores), 36 * 4)

        promo = report["promotion_summary"]
        self.assertGreaterEqual(promo["promoted_models_count"], 2)
        self.assertGreaterEqual(promo["promoted_prompts_count"], 2)
        self.assertIn("waterfall_v2.L1-905.dynamic_site_dna_and_prompt_adapter.evolved", fake_lf.prompts)
        self.assertIn("waterfall_v2.L1-905.dynamic_site_dna_and_prompt_adapter.turn_1_repair.evolved", fake_lf.prompts)
        self.assertIn("waterfall_v2.routing_policy.active", fake_lf.prompts)

        # Verify turn-aware runtime loader reads turn-specific evolved prompt first, then falls back
        with runner._EVOLVED_PROMPT_CACHE_LOCK:
            runner._EVOLVED_PROMPT_CACHE.clear()
        p_t0 = runner._load_evolved_prompt_payload(fake_lf, fdef, turn_type="turn_0_initial")
        p_t1 = runner._load_evolved_prompt_payload(fake_lf, fdef, turn_type="turn_1_repair")
        self.assertIsNotNone(p_t0)
        self.assertIsNotNone(p_t1)
        assert p_t0 is not None and p_t1 is not None
        self.assertEqual(p_t0["prompt_name"], "waterfall_v2.L1-905.dynamic_site_dna_and_prompt_adapter.evolved")
        self.assertIn(
            p_t1["prompt_name"],
            (
                "waterfall_v2.L1-905.dynamic_site_dna_and_prompt_adapter.turn_1_repair.evolved",
                "waterfall_v2.L1-905.dynamic_site_dna_and_prompt_adapter.self_healing_repair.evolved",
            ),
        )

        # Verify turn-aware model routing honors turn_overrides
        policy_prompt = fake_lf.prompts["waterfall_v2.routing_policy.active"]["prompt"]
        cfg_t1 = runner.resolve_model_config(fdef, bundle["routing"], adaptive_policy=policy_prompt, turn_type="turn_1_repair")
        self.assertIn(cfg_t1["primary_model"], ("glm-5.4", "qwen3.8-max-token-plan"))
        self.assertEqual(cfg_t1["decision_source"], "langfuse_experiment_winner")

    def test_cloudrun_experiment_endpoints_dispatch(self) -> None:
        code_run, resp_run = srv.dispatch_request(
            "POST",
            "/v2/langfuse/experiments/run",
            {
                "field_ids": ["L1-905"],
                "turn_types": ["initial_draft", "self_healing_repair"],
                "models": ["glm-5.4", "qwen3.8-max-token-plan"],
                "variant_names": ["baseline", "candidate_deep_grounded"],
                "runs_per_arm": 1,
                "dry_run": True,
                "promote_winners": True,
                "experiment_id": "srv-exp-001",
            },
        )
        self.assertEqual(code_run, 200, resp_run)
        self.assertEqual(resp_run["status"], "ok")
        self.assertEqual(resp_run["experiment_id"], "srv-exp-001")
        self.assertEqual(resp_run["total_trials"], 8)

        code_cmp, resp_cmp = srv.dispatch_request(
            "GET",
            "/v2/langfuse/experiments/compare?experiment_id=srv-exp-001&field_id=L1-905",
        )
        self.assertEqual(code_cmp, 200, resp_cmp)
        self.assertEqual(resp_cmp["latest_experiment_id"], "srv-exp-001")
        self.assertEqual(len(resp_cmp["comparisons"]), 2)
        # Strict JSON serialization check (zero NaN/Inf)
        encoded = json.dumps(resp_cmp, allow_nan=False)
        self.assertTrue(encoded.startswith("{"))

    def test_unapproved_and_prohibited_models_are_rejected(self) -> None:
        bundle = runner.load_enterprise_bundle()
        fdef = bundle["fields_by_id"]["L1-905"]
        for bad_model in ("gemini-2.5-flash", "gemini-3-flash-preview", "claude-haiku-5-5", "legalai-v19.6", "v18"):
            with self.assertRaises(ValueError, msg=f"Expected ValueError for {bad_model}"):
                exp.resolve_experiment_candidate_models(
                    fdef,
                    bundle["routing"],
                    explicit_models=[bad_model],
                    exclude_depleted=False,
                )
        cands = exp.resolve_experiment_candidate_models(
            fdef,
            bundle["routing"],
            explicit_models=["glm-5.4", "qwen3.8-max-token-plan"],
            exclude_depleted=False,
        )
        self.assertEqual(cands, ["glm-5.4", "qwen3.8-max-token-plan"])

    def test_turn_aliases_and_negative_cloudrun_validation(self) -> None:
        self.assertEqual(exp._normalize_turn_type("turn_0_initial"), "initial_draft")
        self.assertEqual(exp._normalize_turn_type("turn_1_repair"), "self_healing_repair")
        self.assertEqual(exp._normalize_turn_type("council_cross_critique"), "council_r2_critique")
        self.assertEqual(exp._normalize_turn_type("evidence_interview_qgen"), "evidence_interview_qgen")

        code_bad_runs, _ = srv.dispatch_request(
            "POST",
            "/v2/langfuse/experiments/run",
            {"field_ids": ["L1-905"], "runs_per_arm": 0},
        )
        self.assertEqual(code_bad_runs, 400)

        code_bad_turn, _ = srv.dispatch_request(
            "POST",
            "/v2/langfuse/experiments/run",
            {"field_ids": ["L1-905"], "turn_types": ["bogus_turn"]},
        )
        self.assertEqual(code_bad_turn, 400)

        code_bad_sft, _ = srv.dispatch_request(
            "POST",
            "/v2/langfuse/experiments/run",
            {"field_ids": ["L1-905"], "models": ["v19.6", "legalai-sft-direct"]},
        )
        self.assertEqual(code_bad_sft, 400)

        for unapproved in ("gemini-2.5-flash", "gemini-3-flash-preview", "claude-haiku-5-5"):
            code_bad_m, _ = srv.dispatch_request(
                "POST",
                "/v2/langfuse/experiments/run",
                {"field_ids": ["L1-905"], "models": [unapproved]},
            )
            self.assertEqual(code_bad_m, 400, f"Expected HTTP 400 for unapproved model {unapproved}")

        code_sr, sr = srv.dispatch_request("GET", "/v2/system-readiness")
        self.assertEqual(code_sr, 200)
        self.assertEqual(sr["endpoint_count"], 36)

    def test_turn_aware_resolve_and_attempt_latency(self) -> None:
        import time

        bundle = runner.load_enterprise_bundle()
        fdef = bundle["fields_by_id"]["L1-905"]
        policy = {
            "field_overrides": {
                "L1-905": {
                    "primary_model": "glm-5.4",
                    "fallback_model": "qwen3.8-max-token-plan",
                    "decision_source": "langfuse_experiment_winner",
                    "turn_overrides": {
                        "self_healing_repair": {
                            "primary_model": "glm-5.3",
                            "fallback_model": "glm-5.4",
                            "decision_source": "langfuse_experiment_winner",
                        }
                    },
                }
            }
        }
        cfg_init = runner.resolve_model_config(fdef, bundle["routing"], adaptive_policy=policy, turn_type="turn_0_initial")
        cfg_rep = runner.resolve_model_config(fdef, bundle["routing"], adaptive_policy=policy, turn_type="turn_1_repair")
        self.assertEqual(cfg_init["primary_model"], "glm-5.4")
        self.assertEqual(cfg_rep["primary_model"], "glm-5.3")
        self.assertEqual(cfg_rep["turn_type"], "self_healing_repair")

        seen_latencies: list[float] = []

        def _slow_call(fd: dict[str, Any], cfg: dict[str, Any], prompt: str, st: dict[str, Any]) -> Any:
            time.sleep(0.01)
            cfg["_actual_model_used"] = "qwen3.8-max-token-plan"
            return runner.synthesize_dry_run_value(fd, st, prompt)

        def _on_att(att: int, cfg: dict[str, Any], prompt: str, val: Any, vres: dict[str, Any]) -> None:
            seen_latencies.append(float(cfg.get("_last_attempt_latency_ms") or 0.0))

        st = runner.init_pipeline_state(content_type="informational_blog", keyword="finops", location="US")
        out = runner.execute_field_with_self_healing(
            fdef,
            cfg_init,
            "test prompt",
            st,
            call_fn=_slow_call,
            rules=bundle["rules"],
            max_repair_attempts=0,
            on_attempt=_on_att,
        )
        self.assertEqual(len(seen_latencies), 1)
        self.assertGreater(seen_latencies[0], 0.0)
        self.assertEqual(out["attempt_history"][0]["model"], "qwen3.8-max-token-plan")
        self.assertGreater(out["attempt_history"][0]["latency_ms"], 0.0)

    def test_upstream_prehydration_and_evidence_qgen_promotion(self) -> None:
        import os
        from unittest import mock
        import evidence_interview_engine as ev_eng

        lf = _FakeLangfuseClient(dry_run=False)

        def _exec(fdef: dict[str, Any], cfg: dict[str, Any], turn_sys: str, turn_prompt: str, state: dict[str, Any]) -> Any:
            if fdef["field_id"] == "EVIDENCE-QGEN":
                return json.dumps(
                    {
                        "questions": [
                            {"category": "case_study", "question": "Share a kubernetes case study from cloudledger.io.", "why_it_matters": "Proof", "answer_hint": "URL + KPI"},
                            {"category": "measurement", "question": "What kubernetes cost savings % was measured?", "why_it_matters": "Metric", "answer_hint": "Number + date"},
                            {"category": "credential", "question": "Which FinOps certifications back kubernetes advisory?", "why_it_matters": "E-E-A-T", "answer_hint": "ID"},
                        ]
                    },
                    ensure_ascii=False,
                    allow_nan=False,
                )
            self.assertIn("L1-905", state.get("fields") or {})
            return runner.synthesize_dry_run_value(fdef, state, turn_prompt)

        res = exp.run_langfuse_step_turn_experiment(
            field_ids=["L4-901", "EVIDENCE-QGEN"],
            turn_types=["initial_draft", "evidence_interview_qgen"],
            models=["glm-5.4"],
            variant_names=["baseline", "candidate_hardened"],
            runs_per_arm=1,
            dry_run=False,
            promote_winners=True,
            persist_to_langfuse=True,
            persist_to_gcs=False,
            lf_client=lf,
            executor_fn=_exec,
            experiment_id="exp-prehyd-001",
        )
        self.assertEqual(res["total_slots_compared"], 2)
        self.assertEqual(res["promotion_summary"]["promoted_prompts_count"], 2)
        self.assertIn(exp.EVIDENCE_QGEN_PROMPT_NAME, lf.prompts)

        ev_eng._INTERVIEW_PROMPT_CACHE.clear()
        fake_lf_mod = type("M", (), {"LangfuseClientV2": lambda dry_run=False: lf})()
        with mock.patch.dict(
            os.environ,
            {
                "LANGFUSE_HOST": "https://langfuse.test",
                "LANGFUSE_PUBLIC_KEY": "pk",
                "LANGFUSE_SECRET_KEY": "sk",
            },
            clear=False,
        ):
            with mock.patch("importlib.util.module_from_spec", return_value=fake_lf_mod):
                with mock.patch("importlib.util.spec_from_file_location") as mock_spec:
                    mock_spec.return_value = mock.MagicMock(loader=mock.MagicMock())
                    loaded_prefix = ev_eng._maybe_load_evolved_interview_prompt()
        self.assertIn("first-party evidence interview questions", loaded_prefix)
        ev_eng._INTERVIEW_PROMPT_CACHE.clear()

    def test_optimizer_turn_overrides_gcs_merge_and_ranking(self) -> None:
        import langfuse_model_optimizer as opt

        bundle = runner.load_enterprise_bundle()
        obs = [
            {
                "id": f"o-{i}",
                "traceId": f"t-{i}",
                "name": "waterfall_v2.L1-905",
                "model": "glm-5.4" if i < 2 else "qwen3.8-max-token-plan",
                "metadata": {
                    "field_id": "L1-905",
                    "capability_tier": "reasoning_tier",
                    "turn_type": "self_healing_repair",
                    "execution_mode": "live_experiment",
                    "trace_user_id": "seo-waterfall-v3",
                    "latency_ms": 1200.0 if i < 2 else 3000.0,
                },
            }
            for i in range(4)
        ]
        scores = [
            {
                "observationId": f"o-{i}",
                "traceId": f"t-{i}",
                "name": "validation_passed",
                "value": 1.0 if i < 2 else 0.0,
            }
            for i in range(4)
        ]
        pol = opt.optimize_routing_from_langfuse(
            observations=obs,
            scores=scores,
            fields=bundle["fields"],
            routing_config=bundle["routing"],
            persist_to_langfuse=False,
            persist_to_gcs=False,
            dry_run=True,
        )
        ov_l1 = pol["field_overrides"]["L1-905"]
        self.assertEqual(ov_l1["primary_model"], "glm-5.4")
        self.assertEqual(ov_l1["turn_overrides"]["self_healing_repair"]["primary_model"], "glm-5.4")

        cur_pol = {"field_overrides": {"L1-905": {"decision_source": "field_langfuse_telemetry", "turn_overrides": {}}}}
        prior_snap = {
            "field_overrides": {
                "L1-905": {
                    "decision_source": "langfuse_experiment_winner",
                    "turn_overrides": {
                        "council_r2_critique": {"primary_model": "glm-5.3"},
                        "self_healing_repair": {"primary_model": "gemini-2.5-flash"},
                        "council_r1_draft": {"primary_model": "claude-haiku-5-5"},
                    },
                }
            }
        }
        merged_n = opt._merge_prior_gcs_routing_overrides(
            cur_pol,
            prior_snap,
            allowed_models={"glm-5.4", "glm-5.3"},
        )
        self.assertEqual(merged_n, 1)
        merged_turns = cur_pol["field_overrides"]["L1-905"]["turn_overrides"]
        self.assertEqual(merged_turns["council_r2_critique"]["primary_model"], "glm-5.3")
        self.assertNotIn("self_healing_repair", merged_turns)
        self.assertNotIn("council_r1_draft", merged_turns)

        opt_src = (SCRIPTS_DIR / "langfuse_model_optimizer.py").read_text(encoding="utf-8")
        for banned_opt in ("_DEFAULT_LIVE_VERTEX_MODELS", "gemini-3.1-pro-preview", "gemini-3-flash-preview", "gemini-2.5-flash"):
            self.assertNotIn(banned_opt, opt_src)

    def test_zero_caps_and_no_fabricated_evidence(self) -> None:
        import os
        from unittest import mock

        clean_env = {
            k: v
            for k, v in os.environ.items()
            if k not in (
                "WATERFALL_MAX_RUN_COST_USD",
                "WATERFALL_MAX_RUN_BUDGET_USD",
                "WATERFALL_MAX_RUN_REQUESTS",
                "DIRECT_LLM_MAX_RUN_REQUESTS",
            )
        }
        with mock.patch.dict(os.environ, clean_env, clear=True):
            self.assertIsNone(runner.get_max_run_budget_usd())
            self.assertIsNone(runner.get_max_run_requests())

        exp_src = (SCRIPTS_DIR / "langfuse_experiment_runner.py").read_text(encoding="utf-8")
        runner_src = (SCRIPTS_DIR / "run_enterprise_waterfall_7stage.py").read_text(encoding="utf-8")
        for banned in ("<=220 words", "<= 220 words", "<=220-word", "34% lower overhead", "DEFAULT_VERTEX_FOUNDATION_MODELS", "_build_scenario_verified_evidence"):
            self.assertNotIn(banned, exp_src)
        self.assertNotIn("<= 220 words", runner_src)
        self.assertNotIn("<=220 words", runner_src)
        self.assertNotIn("gemini-3.1-pro-preview", runner.DEFAULT_SELFCHECK_MODELS)
        self.assertNotIn("gemini-3-flash-preview", runner.DEFAULT_SELFCHECK_MODELS)
        self.assertNotIn("gemini-2.5-flash", runner.DEFAULT_SELFCHECK_MODELS)
        self.assertNotIn("claude-haiku-5-5", runner.DEFAULT_SELFCHECK_MODELS)
        approval_src = (SCRIPTS_DIR / "run_5agent_prompt_approval.py").read_text(encoding="utf-8")
        self.assertNotIn("<= 140 words", approval_src)
        self.assertNotIn('payload["max_tokens"] = 4096', approval_src)

        # Verify runs_per_arm=15 is NOT clamped in Python API or Cloud Run endpoint
        captured_bodies: list[dict[str, Any]] = []
        captured_evidence: list[Any] = []

        def _capture_exec(fd: dict[str, Any], cfg: dict[str, Any], turn_sys: str, turn_prompt: str, state: dict[str, Any]) -> Any:
            captured_evidence.append(state.get("initial_inputs", {}).get("first_party_evidence"))
            return runner.synthesize_dry_run_value(fd, state, turn_prompt)

        rep15 = exp.run_langfuse_step_turn_experiment(
            field_ids=["L1-905"],
            turn_types=["initial_draft"],
            models=["deepseek-reasoner", "deepseek-chat"],
            variant_names=["candidate_hardened", "candidate_deep_grounded"],
            runs_per_arm=15,
            dry_run=True,
            persist_to_langfuse=False,
            persist_to_gcs=False,
            executor_fn=_capture_exec,
            approved_models_override=["deepseek-reasoner", "deepseek-chat"],
            experiment_id="exp-uncapped-15",
        )
        self.assertEqual(rep15["runs_per_arm"], 15)
        self.assertEqual(rep15["total_trials"], 60)
        self.assertTrue(all(ev == [] for ev in captured_evidence))

        code15, resp15 = srv.dispatch_request(
            "POST",
            "/v2/langfuse/experiments/run",
            {
                "field_ids": ["L1-905"],
                "turn_types": ["initial_draft"],
                "models": ["glm-5.4"],
                "variant_names": ["candidate_deep_grounded"],
                "runs_per_arm": 15,
                "dry_run": True,
                "persist_to_langfuse": False,
                "experiment_id": "srv-uncapped-15",
            },
        )
        self.assertEqual(code15, 200, resp15)
        self.assertEqual(resp15["runs_per_arm"], 15)
        self.assertEqual(resp15["total_trials"], 15)

        # Verify live request payload omits max_tokens for non-Claude models
        def _fake_invoke(url: str, key: Any, body: dict[str, Any], **kwargs: Any) -> str:
            captured_bodies.append(dict(body))
            return json.dumps({"ok": True}, allow_nan=False)

        exp_runner_mod = exp._load_sibling("wf2_exp_runner", "run_enterprise_waterfall_7stage.py")
        assert exp_runner_mod is not None
        with mock.patch.object(exp_runner_mod, "_invoke_proxy_model", side_effect=_fake_invoke):
            exp.run_langfuse_step_turn_experiment(
                field_ids=["L1-905"],
                turn_types=["initial_draft"],
                models=["deepseek-chat"],
                variant_names=["baseline"],
                runs_per_arm=1,
                dry_run=False,
                persist_to_langfuse=False,
                persist_to_gcs=False,
                approved_models_override=["deepseek-chat"],
                experiment_id="exp-no-maxtok",
            )
        self.assertEqual(len(captured_bodies), 1)
        self.assertNotIn("max_tokens", captured_bodies[0])

        # Verify render_dynamic_prompt does not truncate long research_brief or source_text by default
        bundle = runner.load_enterprise_bundle()
        fdef_rb = bundle["fields_by_id"]["L2-102"]
        big_text = "X" * 15000
        rendered_big = runner.render_dynamic_prompt(
            fdef_rb,
            {
                "keyword": "finops",
                "source_text": big_text,
                "research_brief": {"summary": "Y" * 20000},
                "research_brief_status": "LOADED",
            },
            {},
        )
        self.assertIn(big_text, rendered_big)
        self.assertIn("Y" * 20000, rendered_big)


if __name__ == "__main__":
    unittest.main()
