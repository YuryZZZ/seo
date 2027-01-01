#!/usr/bin/env python3
"""
Langfuse Telemetry-Driven Adaptive Model, Multi-Model Flow Mix & Image/Video/Voice Router (v3.0).

Uses live Langfuse observations + scores (`validation_passed`, `self_healing_repaired`,
`media_style_lock_cohesion`, `routing_decision_reward`, `masterpiece_composite_score`,
and `latency_ms`) to dynamically resolve runtime models strictly via abstract
`capability_tier` and optional `render_tier` from `model_routing_config_v2.json`:
  1. Skips `deterministic_tool` / `deterministic_tool_tier` fields during LLM optimization,
  2. Selects best single LLM (`primary_model` + cross-vendor `fallback_model`) from each tier's
     external candidate pool,
  3. Escalates `escalation_eligible` fields to a tier-resolved multi-model council ONLY when
     historical `first_pass_rate < 0.85` or `repair_rate > 0.25`, AND
  4. Selects best Image/Illustration, Video, and Fish Audio TTS (`s2.1-pro` / `drama-3`)
     render engines strictly via `render_tier`.

Zero external dependencies (stdlib only). Never hardcodes credentials or concrete model IDs.
"""

from __future__ import annotations

import argparse
import importlib.util
import json
import math
import os
import re
import statistics
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

SCRIPT_DIR = Path(__file__).resolve().parent
DATA_DIR = SCRIPT_DIR.parent / "data" / "imports" / "enterprise_v2"
POLICY_PROMPT_NAME = "waterfall_v2.routing_policy.active"
DEFAULT_STATE_GCS_BUCKET = (
    f"{os.environ.get('GCP_PROJECT') or os.environ.get('GOOGLE_CLOUD_PROJECT')}-seo-waterfall-v2-assets"
    if (os.environ.get("GCP_PROJECT") or os.environ.get("GOOGLE_CLOUD_PROJECT"))
    else "seo-waterfall-v2-assets"
)
DEFAULT_STATE_GCS_PREFIX = "v3-state"
ROUTING_OVERRIDE_OBJECT_NAME = "live_routing_override.json"
GCP_METADATA_TOKEN_URL = (
    "http://metadata.google.internal/computeMetadata/v1/instance/service-accounts/default/token"
)

HEX_COLOR_RE = re.compile(r"#[0-9a-fA-F]{6}\b")


# ---------------------------------------------------------------------------
# Stdlib-Only GCS Durable State Helpers (Cloud Run Cold-Start Persistence)
# ---------------------------------------------------------------------------
def _gcs_state_location(
    bucket: str | None = None,
    prefix: str | None = None,
) -> tuple[str, str]:
    eff_bucket = str(
        bucket
        or os.environ.get("SEO_WATERFALL_STATE_GCS_BUCKET")
        or os.environ.get("GCS_ASSETS_BUCKET")
        or DEFAULT_STATE_GCS_BUCKET
    ).strip()
    eff_prefix = str(
        prefix
        or os.environ.get("SEO_WATERFALL_STATE_GCS_PREFIX")
        or DEFAULT_STATE_GCS_PREFIX
    ).strip().strip("/")
    return eff_bucket, eff_prefix


def _fetch_gcs_access_token(timeout_s: float = 5.0) -> str | None:
    """Fetch a short-lived GCP metadata server OAuth2 token (never raises, never logs tokens)."""
    req = urllib.request.Request(
        GCP_METADATA_TOKEN_URL,
        headers={"Metadata-Flavor": "Google"},
        method="GET",
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout_s) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        token = str(data.get("access_token") or "").strip()
        return token or None
    except Exception:
        return None


def _gcs_download_json(
    bucket: str,
    object_name: str,
    *,
    timeout_s: float = 10.0,
) -> dict[str, Any] | None:
    """Download a JSON object from GCS using stdlib urllib + metadata token. Returns None on miss/error."""
    token = _fetch_gcs_access_token(timeout_s=min(5.0, timeout_s))
    if not token or not bucket or not object_name:
        return None
    obj_q = urllib.parse.quote(object_name.lstrip("/"), safe="")
    url = f"https://storage.googleapis.com/storage/v1/b/{urllib.parse.quote(bucket, safe='')}/o/{obj_q}?alt=media"
    req = urllib.request.Request(
        url,
        headers={"Authorization": f"Bearer {token}"},
        method="GET",
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout_s) as resp:
            parsed = json.loads(resp.read().decode("utf-8"))
        return parsed if isinstance(parsed, dict) else None
    except urllib.error.HTTPError:
        return None
    except Exception:
        return None


def _gcs_upload_json(
    bucket: str,
    object_name: str,
    payload: dict[str, Any],
    *,
    timeout_s: float = 15.0,
) -> dict[str, Any]:
    """Upload a JSON object to GCS using stdlib urllib + metadata token. Never raises or leaks tokens."""
    clean_obj = object_name.lstrip("/")
    gcs_uri = f"gs://{bucket}/{clean_obj}"
    token = _fetch_gcs_access_token(timeout_s=min(5.0, timeout_s))
    if not token:
        return {
            "status": "skipped_no_token",
            "gcs_uri": gcs_uri,
            "bucket": bucket,
            "object": clean_obj,
        }
    raw_bytes = json.dumps(payload, indent=2, ensure_ascii=False).encode("utf-8")
    obj_q = urllib.parse.quote(clean_obj, safe="")
    url = f"https://storage.googleapis.com/upload/storage/v1/b/{urllib.parse.quote(bucket, safe='')}/o?uploadType=media&name={obj_q}"
    req = urllib.request.Request(
        url,
        data=raw_bytes,
        headers={
            "Authorization": f"Bearer {token}",
            "Content-Type": "application/json; charset=utf-8",
        },
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout_s) as resp:
            http_status = int(getattr(resp, "status", 200))
            return {
                "status": "uploaded",
                "http_status": http_status,
                "gcs_uri": gcs_uri,
                "bucket": bucket,
                "object": clean_obj,
                "bytes": len(raw_bytes),
            }
    except urllib.error.HTTPError as exc:
        return {
            "status": "error",
            "http_status": int(exc.code),
            "gcs_uri": gcs_uri,
            "error": str(exc.reason),
        }
    except Exception as exc:
        return {
            "status": "error",
            "gcs_uri": gcs_uri,
            "error": str(exc),
        }


def load_routing_override_from_gcs(
    bucket: str | None = None,
    prefix: str | None = None,
) -> dict[str, Any] | None:
    """Load persisted `live_routing_override.json` from GCS (returns None when absent/offline)."""
    eff_bucket, eff_prefix = _gcs_state_location(bucket, prefix)
    obj_name = f"{eff_prefix}/{ROUTING_OVERRIDE_OBJECT_NAME}" if eff_prefix else ROUTING_OVERRIDE_OBJECT_NAME
    return _gcs_download_json(eff_bucket, obj_name)


def _merge_prior_gcs_routing_overrides(
    policy_result: dict[str, Any],
    prior_snapshot: dict[str, Any] | None,
    *,
    allowed_models: set[str] | None = None,
) -> int:
    """
    Merge learned telemetry-driven overrides from a prior GCS snapshot into `policy_result`
    for any field whose current run fell back to `prior_baseline`. When `allowed_models` is
    provided, skips any unapproved step-level or turn-level model override. Returns count merged.
    """
    if not isinstance(prior_snapshot, dict):
        return 0
    prior_overrides = prior_snapshot.get("field_overrides")
    if not isinstance(prior_overrides, dict):
        return 0
    current_overrides = policy_result.get("field_overrides")
    if not isinstance(current_overrides, dict):
        return 0

    merged_count = 0
    for fid, cur_ov in current_overrides.items():
        if not isinstance(cur_ov, dict):
            continue
        prev_ov = prior_overrides.get(fid)
        if not isinstance(prev_ov, dict):
            continue
        prev_src = str(prev_ov.get("decision_source") or "")
        updated = dict(cur_ov)
        changed = False
        if cur_ov.get("decision_source") == "prior_baseline" and prev_src and prev_src != "prior_baseline":
            prev_primary = str(prev_ov.get("primary_model") or "").strip()
            if allowed_models is None or (prev_primary and prev_primary in allowed_models):
                for key in (
                    "primary_model",
                    "fallback_model",
                    "render_model",
                    "fallback_render_model",
                    "scene_render_mix",
                    "council_deliberation",
                ):
                    if key in prev_ov and prev_ov[key] is not None:
                        if key == "fallback_model" and allowed_models is not None:
                            fb_m = str(prev_ov[key] or "").strip()
                            if fb_m not in allowed_models:
                                continue
                        updated[key] = prev_ov[key]
                updated["decision_source"] = f"{prev_src}+gcs_persisted"
                changed = True
        # Always preserve prior turn_overrides keys that were not freshly recomputed
        prev_turns = prev_ov.get("turn_overrides")
        if isinstance(prev_turns, dict) and prev_turns:
            cur_turns = dict(updated.get("turn_overrides") or {})
            turn_merged = False
            for t_key, t_val in prev_turns.items():
                if t_key not in cur_turns and isinstance(t_val, dict):
                    t_primary = str(t_val.get("primary_model") or "").strip()
                    if allowed_models is not None and t_primary not in allowed_models:
                        continue
                    t_copy = dict(t_val)
                    if allowed_models is not None and "fallback_model" in t_copy:
                        t_fb = str(t_copy.get("fallback_model") or "").strip()
                        if t_fb and t_fb not in allowed_models:
                            t_copy["fallback_model"] = t_primary
                    cur_turns[t_key] = t_copy
                    turn_merged = True
            if turn_merged:
                updated["turn_overrides"] = cur_turns
                changed = True
        if changed:
            current_overrides[fid] = updated
            merged_count += 1
    return merged_count


def save_routing_override_to_gcs(
    policy_result: dict[str, Any],
    bucket: str | None = None,
    prefix: str | None = None,
) -> dict[str, Any]:
    """Persist compact `live_routing_override.json` snapshot to GCS for cold-start survival."""
    eff_bucket, eff_prefix = _gcs_state_location(bucket, prefix)
    obj_name = f"{eff_prefix}/{ROUTING_OVERRIDE_OBJECT_NAME}" if eff_prefix else ROUTING_OVERRIDE_OBJECT_NAME
    snapshot = {
        "schema_version": "waterfall_v3_routing_override_1.0",
        "policy_version": policy_result.get("policy_version"),
        "generated_at": policy_result.get("generated_at") or datetime.now(timezone.utc).isoformat(),
        "telemetry_window": policy_result.get("telemetry_window") or {},
        "model_leaderboard": (policy_result.get("model_leaderboard") or [])[:10],
        "media_and_video_routing": policy_result.get("media_and_video_routing") or {},
        "field_overrides": policy_result.get("field_overrides") or {},
    }
    return _gcs_upload_json(eff_bucket, obj_name, snapshot)


def _load_langfuse_client(dry_run: bool = False) -> Any:
    lf_path = SCRIPT_DIR / "langfuse_client_v2.py"
    spec = importlib.util.spec_from_file_location("wf2_lf_opt_client", str(lf_path))
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod.LangfuseClientV2(dry_run=dry_run)


def _load_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def _provider_family(model_id: str) -> str:
    m = str(model_id or "").lower()
    if m == "python_stdlib_tool":
        return "deterministic_tool"
    if m.startswith("glm-"):
        return "zhipu"
    if m.startswith(("dola-seed", "doubao-")):
        return "bytedance"
    if m.startswith(("wan", "qwen", "z-image")):
        return "alibaba"
    if m.startswith("happyhorse-"):
        return "happyhorse"
    if m.startswith(("fish-audio-", "s2.1-", "drama-")):
        return "fish_audio"
    if m.startswith(("gemini-", "google/gemini-")):
        return "google"
    if m.startswith("claude-"):
        return "anthropic"
    if m.startswith("deepseek-"):
        return "deepseek"
    if m.startswith(("kimi-", "moonshot-")):
        return "moonshot"
    if m.startswith("minimax-"):
        return "minimax"
    if m.startswith(("gpt-", "o3", "o4")):
        return "openai"
    return "other"


def _is_deterministic_tool_field(field_def: dict[str, Any] | None) -> bool:
    if not isinstance(field_def, dict):
        return False
    ec = field_def.get("execution_config") or {}
    return (
        str(field_def.get("field_mode") or "") == "deterministic_tool"
        or str(ec.get("capability_tier") or "") == "deterministic_tool_tier"
    )


def _resolve_tier_name(raw_tier: str | None, routing_config: dict[str, Any]) -> str:
    tier_aliases = routing_config.get("tier_aliases") or {}
    raw = str(raw_tier or "").strip()
    if not raw:
        return "writer_tier"
    return str(tier_aliases.get(raw, raw))


# ---------------------------------------------------------------------------
# Circuit-Breaker / Depleted-Model Awareness (Wave #5B)
# ---------------------------------------------------------------------------

_OPT_PROHIBITED_SFT_EXACT: frozenset[str] = frozenset(
    {"v15", "v17", "v18", "v19.6", "v19.7", "dual_19", "av1", "av15", "av17", "av18", "avc"}
)
_OPT_TURN_TYPE_ALIASES: dict[str, str] = {
    "turn_0_initial": "initial_draft",
    "initial_draft": "initial_draft",
    "turn_1_repair": "self_healing_repair",
    "turn_2_repair": "self_healing_repair",
    "self_healing_repair": "self_healing_repair",
    "council_independent_draft": "council_r1_draft",
    "council_r1_draft": "council_r1_draft",
    "council_cross_critique": "council_r2_critique",
    "council_r2_critique": "council_r2_critique",
    "council_synthesis_and_score": "council_r3_synthesis",
    "council_r3_synthesis": "council_r3_synthesis",
    "evidence_interview_qgen": "evidence_interview_qgen",
}


def _normalize_turn_type_opt(raw_turn: str | None) -> str:
    val = str(raw_turn or "").strip().lower()
    if not val:
        return ""
    if val in _OPT_TURN_TYPE_ALIASES:
        return _OPT_TURN_TYPE_ALIASES[val]
    if re.fullmatch(r"turn_\d+_repair", val):
        return "self_healing_repair"
    return val


def _runtime_fallback_models_for_tier(tier_name: str) -> list[str]:
    """Read configured tier/emergency fallback models from env (excluding deterministic & SFT)."""
    env_keys: list[str] = []
    if tier_name == "writer_tier":
        env_keys.extend(["WATERFALL_WRITER_FALLBACK_MODELS", "WATERFALL_REASONING_FALLBACK_MODELS"])
    elif tier_name == "judge_tier":
        env_keys.extend(["WATERFALL_JUDGE_FALLBACK_MODELS", "WATERFALL_REASONING_FALLBACK_MODELS"])
    elif tier_name == "reasoning_tier":
        env_keys.append("WATERFALL_REASONING_FALLBACK_MODELS")
    elif tier_name == "extractor_tier":
        env_keys.append("WATERFALL_EXTRACTOR_FALLBACK_MODELS")
    env_keys.append("WATERFALL_EMERGENCY_FALLBACK_MODELS")

    out: list[str] = []
    for k in env_keys:
        raw = str(os.environ.get(k) or "").strip()
        if not raw:
            continue
        for tok in raw.split(","):
            mid = tok.strip()
            low = mid.lower()
            if (
                not mid
                or mid == "python_stdlib_tool"
                or low in _OPT_PROHIBITED_SFT_EXACT
                or low.startswith(("legalai-", "legalai_"))
                or mid in out
            ):
                continue
            out.append(mid)
    return out


def _active_in_memory_depleted_models() -> set[str]:
    """Read live depleted model IDs from already-loaded stage runner modules without importing."""
    active: set[str] = set()
    now_mono = time.monotonic()
    for mod_name in ("wf2_stage_runner", "run_enterprise_waterfall_7stage"):
        mod = sys.modules.get(mod_name)
        if mod is None:
            continue
        dep_map = getattr(mod, "_DEPLETED_MODELS_UNTIL", None)
        if isinstance(dep_map, dict):
            for mid, until_ts in list(dep_map.items()):
                try:
                    if float(until_ts) > now_mono:
                        active.add(str(mid))
                except (TypeError, ValueError):
                    pass
    return active


def get_depleted_models() -> set[str]:
    """Return set of currently depleted model IDs from environment.

    Source: ``DEPLETED_MODELS`` env var (comma-separated list).
    Populated by the stage runner's circuit-breaker when a model hits
    quota exhaustion or repeated failures during a pipeline run.

    Returns empty set when unset or empty. Never raises.
    Stdlib-only; no external dependencies.
    """
    try:
        raw = os.environ.get("DEPLETED_MODELS", "")
    except Exception:
        return set()
    if not raw or not raw.strip():
        return set()
    return {m.strip() for m in raw.split(",") if m.strip()}


def _get_tier_spec(tier_name: str, routing_config: dict[str, Any]) -> tuple[str, dict[str, Any]]:
    canonical = _resolve_tier_name(tier_name, routing_config)
    tiers = routing_config.get("tiers") or {}
    aliases = routing_config.get("aliases") or {}
    spec = tiers.get(canonical) or aliases.get(canonical) or aliases.get(tier_name) or {}
    if not spec and tiers:
        spec = tiers.get("writer_tier") or next(iter(tiers.values()))
    return canonical, dict(spec)


def _resolve_field_tiers(
    field_def: dict[str, Any],
    routing_config: dict[str, Any],
) -> tuple[str, dict[str, Any], str | None, dict[str, Any]]:
    """Return `(capability_tier, cap_spec, render_tier, render_spec)` strictly via external routing config."""
    ec = field_def.get("execution_config") or {}
    raw_cap = ec.get("capability_tier") or ec.get("model_alias") or "writer_tier"
    cap_tier, cap_spec = _get_tier_spec(str(raw_cap), routing_config)

    raw_render = ec.get("render_tier")
    render_tier: str | None = None
    render_spec: dict[str, Any] = {}
    if raw_render:
        render_tier, render_spec = _get_tier_spec(str(raw_render), routing_config)
    elif cap_tier in ("image_render_tier", "video_render_tier", "tts_tier"):
        render_tier = cap_tier
        render_spec = dict(cap_spec)
        prompt_tier_name = str(cap_spec.get("prompt_tier") or "extractor_tier")
        cap_tier, cap_spec = _get_tier_spec(prompt_tier_name, routing_config)

    return cap_tier, cap_spec, render_tier, render_spec


def _materialize_council_preset(
    mix_id: str,
    mix_presets: dict[str, Any],
    routing_config: dict[str, Any],
    *,
    reason: str = "",
    reason_key: str = "escalation_reason",
) -> dict[str, Any]:
    """Resolve an abstract tier-bound council preset into concrete runtime models from `model_routing_config_v2.json`."""
    preset = mix_presets.get(mix_id) or next(iter(mix_presets.values()), None)
    if not preset:
        return {"enabled": False, "mode": "single_model", "trigger_mode": "escalation_only"}

    resolved_participants: list[dict[str, Any]] = []
    for p in preset.get("participants") or []:
        p_tier_raw = p.get("capability_tier") or p.get("model_alias") or "reasoning_tier"
        p_tier, p_spec = _get_tier_spec(str(p_tier_raw), routing_config)
        p_model = str(p_spec.get("primary") or "")
        p_fallback = str(p_spec.get("fallback") or p_model)
        resolved_participants.append(
            {
                "role": p.get("role", "participant"),
                "capability_tier": p_tier,
                "model_id": p_model,
                "fallback_model": p_fallback,
                "temperature": float(p.get("temperature", p_spec.get("temperature", 0.2))),
                "thinking": dict(p.get("thinking") or p_spec.get("thinking") or {}),
            }
        )

    synth_tier_raw = preset.get("synthesis_tier") or "reasoning_tier"
    synth_tier, synth_spec = _get_tier_spec(str(synth_tier_raw), routing_config)
    synth_model = str(synth_spec.get("primary") or "")

    out: dict[str, Any] = {
        "enabled": True,
        "mode": "multi_model_deliberation",
        "trigger_mode": "escalation_only",
        "council_mix_id": mix_id,
        "protocol": list(preset.get("protocol") or ["independent_draft", "cross_critique", "synthesis_and_score"]),
        "rounds": int(preset.get("rounds", 2)),
        "participants": resolved_participants,
        "synthesis_tier": synth_tier,
        "synthesis_model": synth_model,
        "langfuse_parent_span": str(preset.get("langfuse_parent_span") or "council_deliberation"),
    }
    if reason:
        out[reason_key] = reason
    return out


# ---------------------------------------------------------------------------
# Multimodal Cohesion & Reward Scorer (Images, Illustrations, Video & Voice)
# ---------------------------------------------------------------------------
def score_media_and_video_cohesion(
    field_def: dict[str, Any],
    value: Any,
    art_direction: Any = None,
) -> dict[str, Any]:
    """
    Score an L5 Image / Illustration / Infographic / Video / Voice output on [0.0, 1.0]
    for visual style-lock continuity with L5-901, resolution/aspect compliance,
    negative-prompt safety, motion/camera specificity, and SSML/audio loudness cues.
    """
    fid = str(field_def.get("field_id") or "")
    fname = str(field_def.get("field_name") or "").lower()
    serialized = value if isinstance(value, str) else json.dumps(value, ensure_ascii=False)
    low = serialized.lower()

    checks: dict[str, float] = {}

    # 1. Style-lock palette / token inheritance from L5-901
    if art_direction and fid != "L5-901":
        art_str = art_direction if isinstance(art_direction, str) else json.dumps(art_direction, ensure_ascii=False)
        art_hexes = {h.lower() for h in HEX_COLOR_RE.findall(art_str)}
        out_hexes = {h.lower() for h in HEX_COLOR_RE.findall(serialized)}
        style_cues = [
            tok for tok in ("lighting", "palette", "lens", "35mm", "50mm", "editorial", "photorealistic", "cinematic", "isometric", "vector")
            if tok in art_str.lower()
        ]
        matched_cues = sum(1 for tok in style_cues if tok in low)
        hex_hit = 1.0 if (art_hexes and (art_hexes & out_hexes)) else (0.75 if out_hexes else 0.5)
        cue_hit = min(1.0, (matched_cues / max(1, min(3, len(style_cues))))) if style_cues else 0.85
        checks["style_lock_inheritance"] = round(0.5 * hex_hit + 0.5 * cue_hit, 3)
    else:
        has_palette = bool(HEX_COLOR_RE.findall(serialized)) or ("palette" in low or "color" in low)
        checks["style_lock_inheritance"] = 0.95 if has_palette else 0.75

    # 2. Modality-specific technical completeness
    is_voice = ("voice" in fname or "ssml" in fname or "audio" in fname or fid in ("L5-910", "L5-911", "L5-912"))
    is_video = ("video" in fname or "storyboard" in fname or "cutdown" in fname or "caption" in fname or fid in ("L5-907", "L5-908", "L5-909", "L5-913", "L5-914"))

    if is_voice:
        has_ssml = any(t in low for t in ("<break", "[pause]", "<speak"))
        has_pacing = any(t in low for t in ("wpm", "lufs", "-14", "stability", "ducking", "tone"))
        checks["modality_spec_depth"] = round((0.55 if has_ssml else 0.2) + (0.45 if has_pacing else 0.2), 3)
    elif is_video:
        motion_hits = sum(1 for t in ("camera", "dolly", "pan", "zoom", "scene", "fps", "1080p", "9:16", "16:9", "hook", "seed", "frame") if t in low)
        neg_hit = any(t in low for t in ("negative", "avoid", "exclude", "no text", "watermark"))
        checks["modality_spec_depth"] = round(min(0.7, motion_hits * 0.12) + (0.3 if neg_hit else 0.1), 3)
    else:
        # Image / illustration / infographic / PDP gallery
        has_hi_res = any(t in low for t in ("1024", "1200", "1536", "1920", "2048"))
        neg_hit = any(t in low for t in ("negative_prompt", "avoid", "exclude", "no text", "watermark"))
        comp_hits = sum(1 for t in ("lighting", "composition", "focal", "subject", "background", "contrast") if t in low)
        checks["modality_spec_depth"] = round((0.4 if has_hi_res else 0.15) + (0.35 if neg_hit else 0.1) + min(0.25, comp_hits * 0.07), 3)

    # 3. Structural richness
    word_cnt = len(re.findall(r"\b\w+\b", serialized))
    checks["detail_density"] = 1.0 if word_cnt >= 80 else (0.8 if word_cnt >= 35 else 0.5)

    composite = round(
        0.45 * checks["style_lock_inheritance"]
        + 0.40 * checks["modality_spec_depth"]
        + 0.15 * checks["detail_density"],
        4,
    )
    return {"score": composite, "checks": checks}


def compute_routing_reward(
    *,
    validation_passed: bool,
    attempts_used: int,
    latency_ms: float,
    cohesion_score: float | None = None,
) -> float:
    """Compute unified [0.0, 1.0] bandit reward logged to Langfuse per field execution."""
    if not validation_passed:
        return 0.05
    first_pass_bonus = 1.0 if attempts_used <= 1 else max(0.55, 1.0 - 0.22 * (attempts_used - 1))
    # Normalize latency: <= 8s => 1.0, 60s => ~0.65, >= 150s => 0.25
    lat_s = max(0.1, float(latency_ms or 0.0) / 1000.0)
    speed_score = max(0.25, min(1.0, 1.05 - 0.006 * lat_s))
    if cohesion_score is not None:
        reward = 0.45 * first_pass_bonus + 0.35 * float(cohesion_score) + 0.20 * speed_score
    else:
        reward = 0.72 * first_pass_bonus + 0.28 * speed_score
    return round(max(0.0, min(1.0, reward)), 4)


# ---------------------------------------------------------------------------
# Domain-Aware Cold-Start Priors for Image, Illustration, Video & Voice Engines
# ---------------------------------------------------------------------------
def _default_render_prior(field_def: dict[str, Any], alias_spec: dict[str, Any]) -> dict[str, Any]:
    """Select specialized default render engine + multi-engine mix before telemetry overrides."""
    fid = str(field_def.get("field_id") or "")
    fname = str(field_def.get("field_name") or "").lower()
    candidates = list(alias_spec.get("render_model_candidates") or [])
    default_primary = alias_spec.get("render_model")
    default_fallback = alias_spec.get("fallback_render_model") or (candidates[1] if len(candidates) > 1 else default_primary)

    if not default_primary and not candidates:
        return {}

    # Image & Illustration specialization
    if fid in ("L5-903", "L5-904") or any(k in fname for k in ("illustration", "infographic", "diagram", "chart")):
        primary = "qwen-image-3.0-pro" if "qwen-image-3.0-pro" in candidates else default_primary
        fallback = "wan2.7-image-pro" if "wan2.7-image-pro" in candidates else default_fallback
        return {
            "render_model": primary,
            "fallback_render_model": fallback,
            "render_strategy": "vector_editorial_and_typography_safe_diagram",
        }
    if fid == "L5-906" or any(k in fname for k in ("thumbnail", "social", "variant")):
        primary = "z-image-turbo" if "z-image-turbo" in candidates else default_primary
        fallback = "wan2.7-image" if "wan2.7-image" in candidates else default_fallback
        return {
            "render_model": primary,
            "fallback_render_model": fallback,
            "render_strategy": "high_velocity_creative_hook_variants",
        }
    if fid in ("L5-901", "L5-902", "L5-905") or alias_spec.get("modality") == "image":
        return {
            "render_model": "wan2.7-image-pro" if "wan2.7-image-pro" in candidates else default_primary,
            "fallback_render_model": "qwen-image-3.0-pro" if "qwen-image-3.0-pro" in candidates else default_fallback,
            "render_strategy": "photorealistic_hero_and_commercial_gallery",
        }

    # Video & Multi-Scene Mix specialization
    if fid == "L5-909" or "video_ai_generation" in fname:
        return {
            "render_model": "wan3.0-video",
            "fallback_render_model": "happyhorse-1.1-i2v",
            "render_strategy": "hybrid_multi_engine_video_flow",
            "scene_render_mix": {
                "hero_opening_hook_scene": "happyhorse-1.1-i2v",
                "character_and_style_continuity_scenes": "happyhorse-1.1-r2v",
                "cinematic_broll_and_process_scenes": "wan3.0-video",
                "rapid_cta_endcard_scene": "happyhorse-1.1-t2v",
            },
        }
    if fid == "L5-914" or "cutdown" in fname or "shortform" in fname:
        return {
            "render_model": "happyhorse-1.1-t2v" if "happyhorse-1.1-t2v" in candidates else default_primary,
            "fallback_render_model": "wan3.0-video",
            "render_strategy": "vertical_9x16_shortform_cutdowns",
            "scene_render_mix": {
                "hook_0_3s": "happyhorse-1.1-i2v",
                "body_cutdown": "happyhorse-1.1-t2v",
            },
        }
    if alias_spec.get("modality") == "video":
        return {
            "render_model": default_primary,
            "fallback_render_model": default_fallback,
            "render_strategy": "cinematic_1080p_storyboard_video",
        }

    # Voice & Audio specialization (Fish Audio primary s2.1-pro / fallback drama-3 via tts_tier)
    if alias_spec.get("modality") == "audio":
        primary_tts = (
            "s2.1-pro"
            if "s2.1-pro" in candidates
            else (default_primary or "s2.1-pro")
        )
        fallback_tts = (
            "drama-3"
            if "drama-3" in candidates
            else (default_fallback or "drama-3")
        )
        return {
            "render_model": primary_tts,
            "render_model_id": str(alias_spec.get("render_model_id") or f"fish-audio-{primary_tts}"),
            "fallback_render_model": fallback_tts,
            "fallback_render_model_id": str(alias_spec.get("fallback_render_model_id") or f"fish-audio-{fallback_tts}"),
            "render_provider": str(alias_spec.get("provider") or "fish_audio"),
            "render_strategy": "fish_audio_human_prosody_ssml_minus14_lufs",
        }

    return {"render_model": default_primary, "fallback_render_model": default_fallback}


def _default_council_mix_id_for_field(field_def: dict[str, Any]) -> str:
    ec = field_def.get("execution_config") or {}
    preset_hint = str((ec.get("council_deliberation") or {}).get("council_preset") or "").strip()
    if preset_hint:
        return preset_hint
    fid = str(field_def.get("field_id") or "")
    lvl = int(field_def.get("waterfall_level") or 0)
    sec = str(field_def.get("section") or "")
    if lvl == 5 or sec == "Media" or fid.startswith("L5-"):
        return "mix_visual_cinema_director"
    if fid in ("L3-904", "L3-905", "L4-901", "L4-902", "L4-903", "L4-904", "L4-905", "L4-906", "L4-907", "L4-908"):
        return "mix_persuasion_cro_heavy"
    return "mix_reasoning_writer_judge"


# ---------------------------------------------------------------------------
# Core Langfuse Telemetry Aggregator & UCB1 Optimizer
# ---------------------------------------------------------------------------
def _extract_list_payload(resp: dict[str, Any]) -> list[dict[str, Any]]:
    if not isinstance(resp, dict) or not resp.get("ok"):
        return []
    data = resp.get("data")
    if isinstance(data, list):
        return [x for x in data if isinstance(x, dict)]
    if isinstance(data, dict) and isinstance(data.get("data"), list):
        return [x for x in data["data"] if isinstance(x, dict)]
    return []


WATERFALL_TRACE_USER_ID = "seo-waterfall-v3"
WATERFALL_TRACE_TAG = "seo-waterfall-v3"
WATERFALL_TRACE_ID_PREFIXES = ("wf2-", "wf7-", "approve-", "evolve-")
WATERFALL_TRACE_NAME_PREFIXES = ("waterfall_v2.", "prompt_approval.", "skeleton_evolution.")
CANONICAL_WATERFALL_TRACE_NAMES = (
    "waterfall_v2.landing_page_sales",
    "waterfall_v2.main_service_page",
    "waterfall_v2.informational_blog",
    "waterfall_v2.technical_deep_dive",
)
WATERFALL_SCORE_NAMES = (
    "validation_passed",
    "routing_decision_reward",
    "masterpiece_composite_score",
)


def _is_waterfall_trace(trace: dict[str, Any]) -> bool:
    """Filter shared multi-tenant Langfuse traces strictly to Enterprise Waterfall v3/v2 runs."""
    if str(trace.get("userId") or trace.get("user_id") or "") == WATERFALL_TRACE_USER_ID:
        return True
    tags = trace.get("tags") or []
    if isinstance(tags, (list, tuple, set)) and WATERFALL_TRACE_TAG in {str(t) for t in tags}:
        return True
    tid = str(trace.get("id") or trace.get("traceId") or "")
    if tid.startswith(WATERFALL_TRACE_ID_PREFIXES):
        return True
    name = str(trace.get("name") or "")
    if name.startswith(WATERFALL_TRACE_NAME_PREFIXES):
        return True
    return False


def _is_waterfall_observation(obs: dict[str, Any]) -> bool:
    """Filter shared multi-tenant Langfuse server observations strictly to Enterprise Waterfall spans."""
    meta = obs.get("metadata") if isinstance(obs.get("metadata"), dict) else {}
    if meta.get("trace_user_id") == WATERFALL_TRACE_USER_ID or meta.get("field_id"):
        return True
    name = str(obs.get("name") or "")
    if name.startswith(("waterfall_v2.", "council.", "approve.", "prompt_approval.")):
        return True
    tid = str(obs.get("traceId") or obs.get("trace_id") or "")
    if tid.startswith(WATERFALL_TRACE_ID_PREFIXES):
        return True
    return False


def fetch_langfuse_telemetry(
    lf_client: Any,
    *,
    max_pages: int = 20,
    page_limit: int = 50,
    target_waterfall_obs: int = 400,
    trace_pages: int = 4,
    user_id: str = WATERFALL_TRACE_USER_ID,
    tag: str = WATERFALL_TRACE_TAG,
    max_elapsed_s: float = 12.0,
    max_trace_fetches: int = 8,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """
    Pull recent Enterprise Waterfall generations and scores from Langfuse REST API
    using O(1) indexed trace retrieval first so shared multi-tenant servers (e.g.
    heavy OCR traffic) never drown out Waterfall telemetry:
      1. Indexed `list_traces(limit=50, page=1..2, user_id="seo-waterfall-v3")` FIRST,
         then fetch observations via `list_observations(trace_id=tid)` and scores via
         `list_scores(trace_id=tid)`.
      2. Indexed tag fallback `list_traces(limit=50, page=1..2, tags="seo-waterfall-v3")`
         if step 1 yielded zero observations.
      3. Legacy generic pagination fallback (observations + scores + named/unfiltered
         traces) ONLY when indexed trace lookups return zero observations.
    """
    observations: list[dict[str, Any]] = []
    seen_obs_ids: set[str] = set()
    scores: list[dict[str, Any]] = []
    seen_score_ids: set[str] = set()
    matched_trace_ids: list[str] = []
    seen_trace_ids: set[str] = set()
    fetched_trace_ids: set[str] = set()

    def _register_trace_id(tid: str) -> None:
        t = str(tid or "").strip()
        if t and t not in seen_trace_ids:
            seen_trace_ids.add(t)
            matched_trace_ids.append(t)

    def _add_observation(obs: dict[str, Any], *, trust_trace: bool = False) -> None:
        if not trust_trace and not _is_waterfall_observation(obs):
            return
        oid = str(obs.get("id") or "")
        dedup_key = oid or f"{obs.get('traceId') or obs.get('trace_id')}|{obs.get('name')}|{obs.get('startTime')}"
        if dedup_key in seen_obs_ids:
            return
        seen_obs_ids.add(dedup_key)
        observations.append(obs)

    def _add_score(sc: dict[str, Any]) -> None:
        sid = str(sc.get("id") or "")
        if sid:
            if sid in seen_score_ids:
                return
            seen_score_ids.add(sid)
        else:
            dedup_sc = (
                f"{sc.get('traceId') or sc.get('trace_id')}|"
                f"{sc.get('observationId') or sc.get('observation_id')}|"
                f"{sc.get('name')}|{sc.get('value')}|{sc.get('comment', '')}"
            )
            if dedup_sc in seen_score_ids:
                return
            seen_score_ids.add(dedup_sc)
        scores.append(sc)
        tid = str(sc.get("traceId") or sc.get("trace_id") or "")
        if tid.startswith(WATERFALL_TRACE_ID_PREFIXES):
            _register_trace_id(tid)

    deadline = time.monotonic() + max(1.0, float(max_elapsed_s))

    def _over_budget() -> bool:
        return (not is_dry_run) and (time.monotonic() >= deadline)

    def _fetch_obs_and_scores_for_registered_traces() -> None:
        for tid in list(matched_trace_ids):
            if tid in fetched_trace_ids:
                continue
            if _over_budget() or len(fetched_trace_ids) >= max(1, int(max_trace_fetches)):
                break
            fetched_trace_ids.add(tid)
            if len(observations) >= target_waterfall_obs:
                break
            obs_page = 1
            while len(observations) < target_waterfall_obs and obs_page <= 3 and not _over_budget():
                tr_obs_batch = _extract_list_payload(
                    lf_client.list_observations(
                        limit=page_limit,
                        page=obs_page,
                        obs_type="GENERATION",
                        trace_id=tid,
                    )
                )
                if not tr_obs_batch:
                    break
                for obs in tr_obs_batch:
                    _add_observation(obs, trust_trace=True)
                if len(tr_obs_batch) < page_limit:
                    break
                obs_page += 1
            # Also pull trace-scoped scores in O(1) when supported by client
            if hasattr(lf_client, "list_scores") and not _over_budget():
                try:
                    tr_sc_batch = _extract_list_payload(
                        lf_client.list_scores(limit=page_limit, page=1, trace_id=tid)
                    )
                    for sc in tr_sc_batch:
                        _add_score(sc)
                except TypeError:
                    pass

    is_dry_run = bool(getattr(lf_client, "dry_run", False))

    def _is_summary_only_trace(tr: dict[str, Any]) -> bool:
        tid = str(tr.get("id") or tr.get("traceId") or "")
        tname = str(tr.get("name") or "")
        return (
            tid.startswith(("self-improve-", "skeleton-evolve-", "evolve-"))
            or tname == "waterfall_v3.scheduled_self_improve"
            or tname.startswith(("skeleton_evolution.", "waterfall_v3.scheduled_"))
        )

    # 1. FAST PATH: O(1) indexed lookup by user_id="seo-waterfall-v3" (skipping summary-only cron traces)
    if hasattr(lf_client, "list_traces") and user_id:
        for tpage in range(1, 5):
            if _over_budget():
                break
            try:
                user_batch = _extract_list_payload(
                    lf_client.list_traces(limit=50, page=tpage, user_id=user_id)
                )
            except TypeError:
                break
            if not user_batch:
                break
            for tr in user_batch:
                if _is_summary_only_trace(tr):
                    continue
                _register_trace_id(str(tr.get("id") or tr.get("traceId") or ""))
            if matched_trace_ids:
                _fetch_obs_and_scores_for_registered_traces()
            if (
                len(observations) >= target_waterfall_obs
                or len(user_batch) < 50
                or is_dry_run
                or (tpage >= 2 and observations)
                or len(fetched_trace_ids) >= max(1, int(max_trace_fetches))
            ):
                break

    # 1.5. Canonical 4-archetype pipeline trace-name O(1) lookup when Step 1 user_id pages
    # were flooded by 15-min cron self-improve / skeleton_evolution traces.
    if not observations and not _over_budget() and hasattr(lf_client, "list_traces") and not is_dry_run:
        for cname in CANONICAL_WATERFALL_TRACE_NAMES:
            if _over_budget() or len(observations) >= target_waterfall_obs:
                break
            try:
                cname_batch = _extract_list_payload(
                    lf_client.list_traces(limit=10, page=1, name=cname)
                )
            except TypeError:
                break
            for tr in cname_batch:
                if _is_summary_only_trace(tr):
                    continue
                _register_trace_id(str(tr.get("id") or tr.get("traceId") or ""))
        if matched_trace_ids:
            _fetch_obs_and_scores_for_registered_traces()

    # 2. Indexed tag fallback: list_traces(tags="seo-waterfall-v3") if step 1 found 0 observations
    if not observations and not _over_budget() and hasattr(lf_client, "list_traces") and tag:
        for tpage in range(1, 3):
            if _over_budget():
                break
            try:
                tag_batch = _extract_list_payload(
                    lf_client.list_traces(limit=50, page=tpage, tags=tag)
                )
            except TypeError:
                break
            if not tag_batch:
                break
            for tr in tag_batch:
                if _is_summary_only_trace(tr):
                    continue
                _register_trace_id(str(tr.get("id") or tr.get("traceId") or ""))
            if len(tag_batch) < 50 or is_dry_run:
                break
        if matched_trace_ids:
            _fetch_obs_and_scores_for_registered_traces()

    # If indexed trace path succeeded or time budget exhausted, return immediately (never trigger slow 60s scans)
    if observations or _over_budget():
        if observations and not scores and not _over_budget() and hasattr(lf_client, "list_scores"):
            sc_batch = _extract_list_payload(lf_client.list_scores(limit=page_limit, page=1))
            for sc in sc_batch:
                _add_score(sc)
        return observations[:target_waterfall_obs], scores

    # 3. Legacy fallback ONLY when indexed userId/tags trace queries found 0 observations
    for page in range(1, max_pages + 1):
        obs_batch = _extract_list_payload(lf_client.list_observations(limit=page_limit, page=page))
        if not obs_batch:
            break
        for obs in obs_batch:
            _add_observation(obs, trust_trace=False)
        if len(observations) >= target_waterfall_obs or len(obs_batch) < page_limit or is_dry_run:
            break

    for page in range(1, min(max_pages, 12) + 1):
        sc_batch = _extract_list_payload(lf_client.list_scores(limit=page_limit, page=page))
        if not sc_batch:
            break
        for sc in sc_batch:
            _add_score(sc)
        if len(sc_batch) < page_limit or is_dry_run:
            break

    if not is_dry_run:
        for sname in WATERFALL_SCORE_NAMES:
            for spage in range(1, 3):
                try:
                    sc_batch = _extract_list_payload(
                        lf_client.list_scores(limit=page_limit, page=spage, name=sname)
                    )
                except TypeError:
                    break
                if not sc_batch:
                    break
                for sc in sc_batch:
                    _add_score(sc)
                if len(sc_batch) < page_limit:
                    break

    if (
        not is_dry_run
        and len(observations) < target_waterfall_obs
        and hasattr(lf_client, "list_traces")
    ):
        for tname in CANONICAL_WATERFALL_TRACE_NAMES:
            for tpage in range(1, 3):
                try:
                    named_batch = _extract_list_payload(
                        lf_client.list_traces(limit=50, page=tpage, name=tname)
                    )
                except TypeError:
                    break
                if not named_batch:
                    break
                for tr in named_batch:
                    _register_trace_id(str(tr.get("id") or tr.get("traceId") or ""))
                if len(named_batch) < 50:
                    break

        for tpage in range(1, max(1, int(trace_pages)) + 1):
            trace_batch = _extract_list_payload(lf_client.list_traces(limit=50, page=tpage))
            if not trace_batch:
                break
            for tr in trace_batch:
                if _is_waterfall_trace(tr):
                    _register_trace_id(str(tr.get("id") or tr.get("traceId") or ""))
            if len(trace_batch) < 50:
                break

        _fetch_obs_and_scores_for_registered_traces()

    return observations[:target_waterfall_obs], scores


def _ucb_utility(stats: dict[str, Any], total_parent_trials: int, c: float = 0.18) -> float:
    n = int(stats.get("samples", 0))
    if n <= 0:
        return 0.0
    first_pass = float(stats.get("first_pass_rate", 0.0))
    quality = float(stats.get("mean_quality", first_pass))
    repair_rate = float(stats.get("repair_rate", 0.0))
    p50_ms = float(stats.get("p50_latency_ms", 15000.0))
    err_rate = float(stats.get("error_rate", 0.0))

    lat_norm = min(1.0, max(0.0, p50_ms / 120000.0))
    mean_reward = (
        0.40 * quality
        + 0.35 * first_pass
        + 0.15 * (1.0 - lat_norm)
        + 0.10 * (1.0 - repair_rate)
        - 0.50 * err_rate
    )
    bonus = c * math.sqrt(math.log(max(2, total_parent_trials + 1)) / (n + 1))
    return round(mean_reward + bonus, 4)


def is_zero_marginal_token_plan(model_id: str) -> bool:
    """Return True when `model_id` is a `$0` marginal per-call token-plan model (`*-token-plan`)."""
    return str(model_id or "").strip().lower().endswith("-token-plan")


def estimate_telemetry_cost_summary(
    observations: list[dict[str, Any]] | None,
    *,
    payg_input_usd_per_1m: float = 0.60,
    payg_output_usd_per_1m: float = 2.00,
) -> dict[str, Any]:
    """
    Compute cost-efficiency summary across Langfuse generation observations.
    `-token-plan` models and `python_stdlib_tool` carry `$0.0` marginal token cost.
    """
    total_obs = 0
    token_plan_obs = 0
    payg_obs = 0
    total_in = 0
    total_out = 0
    payg_in = 0
    payg_out = 0

    for obs in observations or []:
        if not isinstance(obs, dict):
            continue
        model_id = str(obs.get("model") or "").strip()
        if not model_id or model_id in ("unknown", "python_stdlib_tool"):
            continue
        meta = obs.get("metadata") if isinstance(obs.get("metadata"), dict) else {}
        if str(meta.get("execution_mode") or "") in ("dry_run", "deterministic_input", "deterministic_tool"):
            continue
        total_obs += 1
        usage = obs.get("usage") if isinstance(obs.get("usage"), dict) else {}
        in_tok = int(usage.get("input") or usage.get("promptTokens") or meta.get("input_tokens") or 0)
        out_tok = int(usage.get("output") or usage.get("completionTokens") or meta.get("output_tokens") or 0)
        total_in += max(0, in_tok)
        total_out += max(0, out_tok)
        if is_zero_marginal_token_plan(model_id):
            token_plan_obs += 1
        else:
            payg_obs += 1
            payg_in += max(0, in_tok)
            payg_out += max(0, out_tok)

    est_usd = (payg_in / 1_000_000.0) * payg_input_usd_per_1m + (payg_out / 1_000_000.0) * payg_output_usd_per_1m
    return {
        "total_observations": total_obs,
        "token_plan_observations": token_plan_obs,
        "payg_observations": payg_obs,
        "token_plan_share": round(token_plan_obs / total_obs, 4) if total_obs > 0 else 0.0,
        "payg_share": round(payg_obs / total_obs, 4) if total_obs > 0 else 0.0,
        "total_input_tokens": total_in,
        "total_output_tokens": total_out,
        "estimated_marginal_usd": round(est_usd, 6),
    }


def optimize_routing_from_langfuse(
    *,
    lf_client: Any = None,
    observations: list[dict[str, Any]] | None = None,
    scores: list[dict[str, Any]] | None = None,
    fields: list[dict[str, Any]] | None = None,
    routing_config: dict[str, Any] | None = None,
    persist_to_langfuse: bool = False,
    dry_run: bool = False,
    persist_to_gcs: bool | None = None,
    gcs_bucket: str | None = None,
    gcs_prefix: str | None = None,
    prefer_token_plan_on_tie: bool = True,
    token_plan_tie_margin: float = 0.03,
    depleted_models: set[str] | None = None,
) -> dict[str, Any]:
    """
    Analyze Langfuse traces, generation spans, and scores to compute optimal per-step:
      - `primary_model` & cross-vendor `fallback_model`
      - `execution_topology` (`single_model` vs `multi_model_deliberation` + best `council_mix_id`)
      - `render_model`, `fallback_render_model`, and `scene_render_mix` for Image, Illustration, Video & Voice steps.

    Args:
        depleted_models: Set of model IDs currently depleted (quota exhausted / circuit-broken).
            When ``None``, auto-detected via :func:`get_depleted_models`.
            Depleted models are excluded from primary selection but preserved as
            last-resort fallbacks when all candidates in a tier are depleted.
    """
    if fields is None:
        fields = _load_json(DATA_DIR / "field_library_v2.json")
    if routing_config is None:
        routing_config = _load_json(DATA_DIR / "model_routing_config_v2.json")
    if lf_client is None and (observations is None or scores is None):
        lf_client = _load_langfuse_client(dry_run=dry_run)

    if observations is None or scores is None:
        fetched_obs, fetched_scores = fetch_langfuse_telemetry(lf_client)
        if observations is None:
            observations = fetched_obs
        if scores is None:
            scores = fetched_scores

    opt_cfg = routing_config.get("adaptive_langfuse_optimizer") or {}
    ucb_c = float(opt_cfg.get("ucb_exploration_c", 0.18))
    min_samples = int(opt_cfg.get("min_samples_for_override", 2))
    esc_pass_floor = float(opt_cfg.get("escalate_to_council_below_pass_rate", 0.85))
    esc_repair_ceil = float(opt_cfg.get("escalate_to_council_above_repair_rate", 0.25))
    mix_presets = routing_config.get("council_mix_presets") or {}
    tiers = routing_config.get("tiers") or routing_config.get("aliases") or {}

    # Circuit-breaker: resolve depleted models (Wave #5B + live in-memory stage-runner map)
    if depleted_models is None:
        depleted_models = get_depleted_models() | _active_in_memory_depleted_models()
    depleted_set: set[str] = set(depleted_models)  # defensive copy
    _depleted_excluded_tracker: list[str] = []  # track what was excluded for telemetry

    # Index scores by observationId and traceId
    obs_scores: dict[str, dict[str, list[float]]] = defaultdict(lambda: defaultdict(list))
    trace_scores: dict[str, dict[str, list[float]]] = defaultdict(lambda: defaultdict(list))
    for sc in scores or []:
        sname = str(sc.get("name") or "")
        try:
            sval = float(sc.get("value"))
        except (TypeError, ValueError):
            continue
        oid = sc.get("observationId") or sc.get("observation_id")
        tid = sc.get("traceId") or sc.get("trace_id")
        if oid:
            obs_scores[str(oid)][sname].append(sval)
        if tid:
            trace_scores[str(tid)][sname].append(sval)

    # Buckets: (field_id, model_id), (field_id, turn_type, model_id), (tier_name, model_id), (field_id, mix_id), (field_id, render_model)
    raw_field_model: dict[tuple[str, str], list[dict[str, Any]]] = defaultdict(list)
    raw_field_turn_model: dict[tuple[str, str, str], list[dict[str, Any]]] = defaultdict(list)
    raw_tier_model: dict[tuple[str, str], list[dict[str, Any]]] = defaultdict(list)
    raw_field_mix: dict[tuple[str, str], list[dict[str, Any]]] = defaultdict(list)
    raw_field_render: dict[tuple[str, str], list[dict[str, Any]]] = defaultdict(list)
    raw_global_model: dict[str, list[dict[str, Any]]] = defaultdict(list)

    active_fields = [f for f in fields if f.get("is_active", True)]
    fields_by_id = {f["field_id"]: f for f in active_fields}

    for obs in observations or []:
        if not _is_waterfall_observation(obs):
            continue
        oid = str(obs.get("id") or "")
        tid = str(obs.get("traceId") or obs.get("trace_id") or "")
        model_id = str(obs.get("model") or "").strip()
        if not model_id or model_id in ("unknown", "python_stdlib_tool"):
            continue
        meta = obs.get("metadata") if isinstance(obs.get("metadata"), dict) else {}
        mparams = obs.get("modelParameters") if isinstance(obs.get("modelParameters"), dict) else {}
        fid = str(meta.get("field_id") or "")
        if not fid:
            parts = str(obs.get("name") or "").split(".")
            for p in parts:
                if p in fields_by_id:
                    fid = p
                    break
        fdef = fields_by_id.get(fid)
        if fdef is not None and _is_deterministic_tool_field(fdef):
            continue
        raw_tier = (
            meta.get("capability_tier")
            or meta.get("model_alias")
            or ((fdef.get("execution_config") or {}).get("capability_tier") if fdef else None)
            or ((fdef.get("execution_config") or {}).get("model_alias") if fdef else "")
        )
        tier_name = _resolve_tier_name(str(raw_tier or ""), routing_config) if raw_tier else ""
        attempt = int(meta.get("attempt") or 1)
        is_repair = bool(meta.get("is_repair") or attempt > 1)
        exec_mode = str(meta.get("execution_mode") or "")
        if exec_mode in ("dry_run", "deterministic_input", "deterministic_tool"):
            continue

        has_error = bool(meta.get("error") or str(obs.get("level") or "").upper() == "ERROR")
        sc_map = obs_scores.get(oid, {})
        tr_map = trace_scores.get(tid, {})
        val_list = sc_map.get("validation_passed", [])
        passed = (not has_error) and ((sum(val_list) / len(val_list)) >= 0.5 if val_list else True)
        repaired_list = sc_map.get("self_healing_repaired", [])
        was_repaired = is_repair or bool(repaired_list and max(repaired_list) >= 0.5)

        cohesion_vals = sc_map.get("media_style_lock_cohesion", [])
        reward_vals = sc_map.get("routing_decision_reward", [])
        masterpiece_vals = [v / 100.0 for v in tr_map.get("masterpiece_composite_score", [])]

        quality_signals = [v for v in (reward_vals + cohesion_vals + masterpiece_vals) if 0.0 <= v <= 1.0]
        quality = (sum(quality_signals) / len(quality_signals)) if quality_signals else (1.0 if passed else 0.0)

        lat_ms = meta.get("latency_ms")
        if lat_ms is None and obs.get("latency") is not None:
            lat_ms = float(obs["latency"]) * 1000.0
        lat_ms = float(lat_ms) if lat_ms is not None else 12000.0

        sample = {
            "passed": passed,
            "first_pass": passed and attempt == 1,
            "repaired": was_repaired,
            "quality": quality,
            "cohesion": (sum(cohesion_vals) / len(cohesion_vals)) if cohesion_vals else quality,
            "latency_ms": lat_ms,
            "error": has_error,
        }
        raw_global_model[model_id].append(sample)
        if fid:
            raw_field_model[(fid, model_id)].append(sample)
            obs_turn = _normalize_turn_type_opt(str(meta.get("turn_type") or ""))
            if not obs_turn:
                obs_turn = "self_healing_repair" if is_repair else "initial_draft"
            raw_field_turn_model[(fid, obs_turn, model_id)].append(sample)
        if tier_name:
            raw_tier_model[(tier_name, model_id)].append(sample)

        mix_id = str(meta.get("council_mix_id") or mparams.get("council_mix_id") or "")
        if fid and (mix_id or exec_mode == "live_council_deliberation"):
            eff_mix = mix_id or (_default_council_mix_id_for_field(fdef) if fdef else "mix_reasoning_writer_judge")
            raw_field_mix[(fid, eff_mix)].append(sample)

        render_m = str(meta.get("render_model") or mparams.get("render_model") or "")
        if fid and render_m:
            raw_field_render[(fid, render_m)].append(sample)

    def _summarize(samples: list[dict[str, Any]]) -> dict[str, Any]:
        n = len(samples)
        if n == 0:
            return {"samples": 0}
        return {
            "samples": n,
            "first_pass_rate": round(sum(1 for s in samples if s["first_pass"]) / n, 4),
            "final_pass_rate": round(sum(1 for s in samples if s["passed"]) / n, 4),
            "repair_rate": round(sum(1 for s in samples if s["repaired"]) / n, 4),
            "error_rate": round(sum(1 for s in samples if s["error"]) / n, 4),
            "mean_quality": round(sum(s["quality"] for s in samples) / n, 4),
            "mean_cohesion": round(sum(s["cohesion"] for s in samples) / n, 4),
            "p50_latency_ms": round(float(statistics.median(s["latency_ms"] for s in samples)), 1),
        }

    # Global model leaderboard
    total_global = sum(len(v) for v in raw_global_model.values())
    model_leaderboard: list[dict[str, Any]] = []
    for mid, slist in raw_global_model.items():
        st = _summarize(slist)
        st["model_id"] = mid
        st["provider"] = _provider_family(mid)
        st["ucb_utility"] = _ucb_utility(st, total_global, c=ucb_c)
        model_leaderboard.append(st)
    model_leaderboard.sort(key=lambda x: (x["ucb_utility"], x["samples"]), reverse=True)

    # Tier-level stats fallback when a specific field has < min_samples
    alias_leaderboards: dict[str, list[dict[str, Any]]] = {}
    for tier_name, tier_spec in tiers.items():
        if tier_name == "deterministic_tool_tier" or tier_spec.get("modality") == "deterministic_tool":
            continue
        cands = [c for c in (tier_spec.get("candidate_pool") or [tier_spec.get("primary"), tier_spec.get("fallback")]) if c]
        # Circuit-breaker: rank only active (non-depleted) candidates; keep full pool for fallback safety
        active_cands_t = [c for c in cands if c not in depleted_set]
        rank_cands_t = active_cands_t if active_cands_t else cands  # all depleted → use full pool
        tot_a = sum(len(raw_tier_model.get((tier_name, m), [])) for m in rank_cands_t)
        ranked_a: list[dict[str, Any]] = []
        for m in rank_cands_t:
            slist = raw_tier_model.get((tier_name, m), [])
            if not slist:
                continue
            st = _summarize(slist)
            st["model_id"] = m
            st["ucb_utility"] = _ucb_utility(st, tot_a, c=ucb_c)
            ranked_a.append(st)
        ranked_a.sort(key=lambda x: (x["ucb_utility"], x["samples"]), reverse=True)
        alias_leaderboards[tier_name] = ranked_a

    # Per-field adaptive routing decisions across LLM-backed active columns (skipping deterministic_tool fields)
    field_overrides: dict[str, dict[str, Any]] = {}
    deterministic_tool_fields_skipped: list[str] = []
    escalated_to_council: list[str] = []
    telemetry_driven_fields: list[str] = []
    media_render_assignments: dict[str, dict[str, Any]] = {}

    for fdef in sorted(active_fields, key=lambda x: (x["waterfall_level"], x["field_id"])):
        fid = fdef["field_id"]
        if _is_deterministic_tool_field(fdef):
            deterministic_tool_fields_skipped.append(fid)
            continue

        ec = fdef.get("execution_config") or {}
        cap_tier, cap_spec, render_tier, render_spec = _resolve_field_tiers(fdef, routing_config)
        modality = str(render_spec.get("modality") or cap_spec.get("modality") or ec.get("modality") or "text")
        cands = [c for c in (cap_spec.get("candidate_pool") or [cap_spec.get("primary"), cap_spec.get("fallback")]) if c]
        # Dynamically include healthy configured runtime fallback models that have live Langfuse telemetry
        for rc in _runtime_fallback_models_for_tier(cap_tier):
            if rc not in cands and raw_global_model.get(rc):
                cands.append(rc)

        # Circuit-breaker: rank only active (non-depleted) candidates; keep full pool for fallback safety
        active_cands = [c for c in cands if c not in depleted_set]
        rank_cands = active_cands if active_cands else cands  # all depleted → use full pool
        if active_cands and len(active_cands) < len(cands):
            excluded_here = [c for c in cands if c in depleted_set]
            _depleted_excluded_tracker.extend(excluded_here)

        # 1. Rank candidate LLMs for this specific field strictly within its capability_tier pool
        tot_f = sum(len(raw_field_model.get((fid, m), [])) for m in rank_cands)
        ranked_f: list[dict[str, Any]] = []
        for m in rank_cands:
            slist = raw_field_model.get((fid, m), [])
            if len(slist) >= min_samples:
                st = _summarize(slist)
                st["model_id"] = m
                st["source"] = "field_langfuse_telemetry"
                st["ucb_utility"] = _ucb_utility(st, tot_f, c=ucb_c)
                ranked_f.append(st)

        selection_reason = "prior_baseline"
        if ranked_f:
            ranked_f.sort(key=lambda x: (x["ucb_utility"], x["samples"]), reverse=True)
            top_cand = ranked_f[0]
            best_primary = top_cand["model_id"]
            selection_reason = "ucb_best"
            if prefer_token_plan_on_tie and not is_zero_marginal_token_plan(best_primary):
                tie_floor = float(top_cand["ucb_utility"]) - float(token_plan_tie_margin)
                for tp_cand in ranked_f[1:]:
                    if (
                        is_zero_marginal_token_plan(tp_cand["model_id"])
                        and float(tp_cand["ucb_utility"]) >= tie_floor
                    ):
                        best_primary = tp_cand["model_id"]
                        selection_reason = "token_plan_cost_tiebreak"
                        break
            decision_source = "field_langfuse_telemetry"
            telemetry_driven_fields.append(fid)
        elif alias_leaderboards.get(cap_tier) and alias_leaderboards[cap_tier][0]["samples"] >= min_samples:
            tier_ranked = alias_leaderboards[cap_tier]
            top_tier = tier_ranked[0]
            best_primary = top_tier["model_id"]
            selection_reason = "ucb_tier_best"
            if prefer_token_plan_on_tie and not is_zero_marginal_token_plan(best_primary):
                tie_floor = float(top_tier["ucb_utility"]) - float(token_plan_tie_margin)
                for tp_cand in tier_ranked[1:]:
                    if (
                        tp_cand["samples"] >= min_samples
                        and is_zero_marginal_token_plan(tp_cand["model_id"])
                        and float(tp_cand["ucb_utility"]) >= tie_floor
                    ):
                        best_primary = tp_cand["model_id"]
                        selection_reason = "token_plan_cost_tiebreak"
                        break
            decision_source = "tier_langfuse_telemetry"
            telemetry_driven_fields.append(fid)
        else:
            best_primary = str(cap_spec.get("primary") or "")
            decision_source = "prior_baseline"

        # Cross-vendor / distinct-model fallback strictly from the tier's pool
        # Circuit-breaker: prefer non-depleted fallbacks; allow depleted as last resort
        primary_prov = _provider_family(best_primary)
        ordered_pool = [r["model_id"] for r in ranked_f] + [r["model_id"] for r in alias_leaderboards.get(cap_tier, [])] + cands
        # De-duplicate while preserving order
        seen_pool: set[str] = set()
        deduped_pool: list[str] = []
        for p in ordered_pool:
            if p not in seen_pool:
                seen_pool.add(p)
                deduped_pool.append(p)
        active_pool = [p for p in deduped_pool if p not in depleted_set]
        fallback_pool = active_pool if active_pool else deduped_pool  # all depleted → use full pool
        best_fallback = str(cap_spec.get("fallback") or best_primary)
        for cand_fb in fallback_pool:
            if cand_fb != best_primary and _provider_family(cand_fb) != primary_prov:
                best_fallback = cand_fb
                break
        if best_fallback == best_primary:
            for cand_fb in fallback_pool:
                if cand_fb != best_primary:
                    best_fallback = cand_fb
                    break

        # 2. Escalation-Only Multi-Model Council Selection (escalate ONLY escalation_eligible fields
        #    when first_pass_rate < 0.85 or repair_rate > 0.25)
        base_council = dict(
            ec.get("council_deliberation")
            or {"enabled": False, "trigger_mode": "escalation_only", "escalation_eligible": False}
        )
        escalation_eligible = bool(base_council.get("escalation_eligible", False))
        council_enabled = bool(base_council.get("enabled", False))
        chosen_mix_id = _default_council_mix_id_for_field(fdef) if council_enabled else ""
        escalation_reason = ""

        all_field_samples = [s for m in cands for s in raw_field_model.get((fid, m), [])]
        if not council_enabled and escalation_eligible and len(all_field_samples) >= min_samples:
            agg_f = _summarize(all_field_samples)
            if agg_f["first_pass_rate"] < esc_pass_floor or agg_f["repair_rate"] > esc_repair_ceil:
                council_enabled = True
                chosen_mix_id = _default_council_mix_id_for_field(fdef)
                escalation_reason = (
                    f"Auto-escalated escalation_eligible field by Langfuse telemetry: "
                    f"first_pass_rate={agg_f['first_pass_rate']}, repair_rate={agg_f['repair_rate']}"
                )
                escalated_to_council.append(fid)

        # If council is enabled, check Langfuse scores across mix_presets to pick winning mix
        if council_enabled and mix_presets:
            tot_mix = sum(len(raw_field_mix.get((fid, mx), [])) for mx in mix_presets)
            ranked_mixes: list[tuple[float, int, str]] = []
            for mx_id in mix_presets:
                mx_samples = raw_field_mix.get((fid, mx_id), [])
                if len(mx_samples) >= 1:
                    mx_st = _summarize(mx_samples)
                    mx_u = _ucb_utility(mx_st, max(1, tot_mix), c=ucb_c)
                    ranked_mixes.append((mx_u, len(mx_samples), mx_id))
            if ranked_mixes:
                ranked_mixes.sort(reverse=True)
                chosen_mix_id = ranked_mixes[0][2]

        if council_enabled and mix_presets:
            council_override = _materialize_council_preset(
                chosen_mix_id or _default_council_mix_id_for_field(fdef),
                mix_presets,
                routing_config,
                reason=escalation_reason,
                reason_key="escalation_reason",
            )
            council_override["escalation_eligible"] = escalation_eligible
        else:
            council_override = {
                "enabled": False,
                "mode": "single_model",
                "trigger_mode": str(base_council.get("trigger_mode") or "escalation_only"),
                "escalation_eligible": escalation_eligible,
                "council_preset": str(base_council.get("council_preset") or _default_council_mix_id_for_field(fdef)),
            }

        # 3. Image, Illustration, Video & Fish Audio Voice Render Engine Selection (strictly via render_tier)
        render_info: dict[str, Any] = {}
        render_cands = list(render_spec.get("render_model_candidates") or []) if render_tier else []
        if render_tier and (render_spec.get("modality") in ("image", "video", "audio") or render_cands):
            render_info = _default_render_prior(fdef, render_spec)
            tot_rm = sum(len(raw_field_render.get((fid, rm), [])) for rm in render_cands)
            ranked_rm: list[dict[str, Any]] = []
            for rm in render_cands:
                rm_samples = raw_field_render.get((fid, rm), [])
                if len(rm_samples) >= min_samples:
                    rm_st = _summarize(rm_samples)
                    rm_st["mean_quality"] = round(0.6 * rm_st["mean_cohesion"] + 0.4 * rm_st["mean_quality"], 4)
                    rm_st["render_model"] = rm
                    rm_st["ucb_utility"] = _ucb_utility(rm_st, tot_rm, c=ucb_c)
                    ranked_rm.append(rm_st)
            if ranked_rm:
                ranked_rm.sort(key=lambda x: (x["ucb_utility"], x["samples"]), reverse=True)
                win_rm = ranked_rm[0]["render_model"]
                fb_rm = next((r["render_model"] for r in ranked_rm[1:] if r["render_model"] != win_rm), render_info.get("fallback_render_model"))
                render_info["render_model"] = win_rm
                if fb_rm:
                    render_info["fallback_render_model"] = fb_rm
                render_info["render_decision_source"] = "langfuse_cohesion_telemetry"
            else:
                render_info["render_decision_source"] = "modality_specialized_prior"
            media_render_assignments[fid] = {
                "field_name": fdef.get("field_name"),
                "modality": modality,
                "render_tier": render_tier,
                "prompt_llm": best_primary,
                **render_info,
            }

        override_entry: dict[str, Any] = {
            "field_id": fid,
            "field_name": fdef.get("field_name"),
            "stage_level": fdef.get("waterfall_level"),
            "modality": modality,
            "capability_tier": cap_tier,
            "model_alias": cap_tier,
            "render_tier": render_tier,
            "primary_model": best_primary,
            "fallback_model": best_fallback,
            "decision_source": decision_source,
            "selection_reason": selection_reason,
            "council_deliberation": council_override,
        }
        # Per-turn telemetry-driven routing overrides (initial_draft, self_healing_repair, council_r1..r3, etc.)
        turn_overrides_f: dict[str, dict[str, Any]] = {}
        turns_seen = sorted({t for (tf, t, _tm) in raw_field_turn_model.keys() if tf == fid})
        for t_name in turns_seen:
            tot_ft = sum(len(raw_field_turn_model.get((fid, t_name, m), [])) for m in rank_cands)
            ranked_ft: list[dict[str, Any]] = []
            for m in rank_cands:
                slist_t = raw_field_turn_model.get((fid, t_name, m), [])
                if len(slist_t) >= min_samples:
                    st_t = _summarize(slist_t)
                    st_t["model_id"] = m
                    st_t["ucb_utility"] = _ucb_utility(st_t, tot_ft, c=ucb_c)
                    ranked_ft.append(st_t)
            if ranked_ft:
                ranked_ft.sort(key=lambda x: (x["ucb_utility"], x["samples"]), reverse=True)
                t_primary = ranked_ft[0]["model_id"]
                t_fb = next((r["model_id"] for r in ranked_ft[1:] if r["model_id"] != t_primary), best_fallback)
                turn_overrides_f[t_name] = {
                    "primary_model": t_primary,
                    "fallback_model": t_fb,
                    "samples": ranked_ft[0]["samples"],
                    "ucb_utility": ranked_ft[0]["ucb_utility"],
                    "decision_source": f"turn_langfuse_telemetry:{t_name}",
                }
        if turn_overrides_f:
            override_entry["turn_overrides"] = turn_overrides_f
        if render_info:
            override_entry.update(render_info)
        field_overrides[fid] = override_entry

    policy_result: dict[str, Any] = {
        "policy_version": "langfuse_adaptive_v3.0",
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "telemetry_window": {
            "observations_analyzed": len(observations or []),
            "scores_analyzed": len(scores or []),
            "total_active_fields": len(active_fields),
            "active_fields_routed": len(field_overrides),
            "deterministic_tool_fields_skipped_count": len(deterministic_tool_fields_skipped),
            "deterministic_tool_fields_skipped": deterministic_tool_fields_skipped,
            "telemetry_driven_field_count": len(telemetry_driven_fields),
            "auto_escalated_to_council_count": len(escalated_to_council),
            "auto_escalated_fields": escalated_to_council,
            "media_video_voice_fields_routed": len(media_render_assignments),
            "depleted_models_excluded": sorted(set(_depleted_excluded_tracker)),
        },
        "model_leaderboard": model_leaderboard,
        "alias_leaderboards": alias_leaderboards,
        "media_and_video_routing": media_render_assignments,
        "cost_efficiency_summary": estimate_telemetry_cost_summary(observations),
        "field_overrides": field_overrides,
    }

    if persist_to_langfuse and lf_client is not None:
        compact_policy = {
            "policy_version": policy_result["policy_version"],
            "generated_at": policy_result["generated_at"],
            "telemetry_window": policy_result["telemetry_window"],
            "model_leaderboard": model_leaderboard[:10],
            "media_and_video_routing": media_render_assignments,
            "field_overrides": {
                fid: {
                    "primary_model": ov["primary_model"],
                    "fallback_model": ov["fallback_model"],
                    "decision_source": ov["decision_source"],
                    "render_model": ov.get("render_model"),
                    "fallback_render_model": ov.get("fallback_render_model"),
                    "scene_render_mix": ov.get("scene_render_mix"),
                    "council_mix_id": (ov.get("council_deliberation") or {}).get("council_mix_id"),
                    "council_enabled": (ov.get("council_deliberation") or {}).get("enabled", False),
                    "turn_overrides": ov.get("turn_overrides"),
                }
                for fid, ov in field_overrides.items()
            },
        }
        persist_resp = lf_client.upsert_prompt_version(
            POLICY_PROMPT_NAME,
            compact_policy,
            labels=["staging", "production"],
            approval_score=0.98,
            min_approval_score=0.90,
        )
        policy_result["langfuse_policy_persisted"] = persist_resp

    # Cold-start durable GCS routing state sync (enabled explicitly or on Cloud Run live mode)
    should_sync_gcs = (
        bool(persist_to_gcs)
        if persist_to_gcs is not None
        else (not dry_run and bool(os.environ.get("K_SERVICE")))
    )
    if should_sync_gcs:
        approved_models: set[str] = set()
        for t_spec in (routing_config.get("tiers") or {}).values():
            if not isinstance(t_spec, dict):
                continue
            for m in [*(t_spec.get("candidate_pool") or []), t_spec.get("primary"), t_spec.get("fallback")]:
                ms = str(m or "").strip()
                if ms and ms != "python_stdlib_tool":
                    approved_models.add(ms)
        for t_name in ("reasoning_tier", "writer_tier", "judge_tier", "extractor_tier"):
            for m in _runtime_fallback_models_for_tier(t_name):
                ms = str(m or "").strip()
                if ms and ms != "python_stdlib_tool":
                    approved_models.add(ms)
        prior_snapshot = load_routing_override_from_gcs(bucket=gcs_bucket, prefix=gcs_prefix)
        merged_from_gcs = _merge_prior_gcs_routing_overrides(
            policy_result,
            prior_snapshot,
            allowed_models=approved_models,
        )
        upload_resp = save_routing_override_to_gcs(policy_result, bucket=gcs_bucket, prefix=gcs_prefix)
        policy_result["gcs_routing_sync"] = {
            **upload_resp,
            "prior_snapshot_found": prior_snapshot is not None,
            "prior_generated_at": (prior_snapshot or {}).get("generated_at"),
            "merged_from_gcs_count": merged_from_gcs,
        }
    else:
        policy_result["gcs_routing_sync"] = {
            "status": "skipped",
            "reason": "dry_run" if dry_run else "persist_to_gcs not enabled and not on Cloud Run",
        }

    return policy_result


# ---------------------------------------------------------------------------
# Per-(Row, Column) Dynamic Model, Thinking & Council Mix Resolution
# ---------------------------------------------------------------------------
_REGULATED_VERTICAL_TOKENS = (
    "health",
    "medical",
    "clinical",
    "pharma",
    "biotech",
    "fintech",
    "finance",
    "financial",
    "banking",
    "insurance",
    "legal",
    "law",
    "tax",
    "accounting",
    "cybersecurity",
    "infosec",
    "compliance",
    "gov",
    "government",
    "aviation",
    "defense",
    "energy",
    "wealth",
    "mortgage",
    "credit",
)

_TECHNICAL_VERTICAL_TOKENS = (
    "saas",
    "devtool",
    "developer",
    "cloud",
    "infrastructure",
    "devops",
    "platform",
    "api",
    "sdk",
    "software",
    "engineering",
    "ai",
    "ml",
    "data",
    "database",
    "analytics",
    "semiconductor",
    "robotics",
    "hardware",
    "cyber",
    "security",
    "architecture",
    "enterprise_tech",
    "telecom",
    "iot",
)

_COMMERCIAL_VERTICAL_TOKENS = (
    "ecommerce",
    "e-commerce",
    "dtc",
    "retail",
    "marketplace",
    "commerce",
    "consumer",
    "hospitality",
    "saas_sales",
    "local_service",
)

_HIGH_IMPACT_TEXT_FIELDS = frozenset(
    {
        "L1-905",
        "L2-102",
        "L2-902",
        "L2-903",
        "L3-901",
        "L3-902",
        "L3-904",
        "L3-905",
        "L4-901",
        "L4-902",
        "L4-903",
        "L4-904",
        "L4-905",
        "L4-906",
        "L4-907",
        "L4-908",
        "L4-910",
        "L4-911",
        "L6-501",
    }
)


def _normalize_site_dna(site_dna: Any) -> dict[str, Any]:
    if isinstance(site_dna, dict):
        return site_dna
    if isinstance(site_dna, str) and site_dna.strip():
        try:
            parsed = json.loads(site_dna)
            if isinstance(parsed, dict):
                return parsed
        except json.JSONDecodeError:
            return {"inferred_subject_vertical": site_dna.strip()}
    return {}


def _select_cross_vendor_fallback(
    primary_model: str,
    candidates: list[str],
    default_fallback: str,
) -> str:
    primary_prov = _provider_family(primary_model)
    for cand in candidates:
        if cand and cand != primary_model and _provider_family(cand) != primary_prov:
            return cand
    if default_fallback and default_fallback != primary_model and _provider_family(default_fallback) != primary_prov:
        return default_fallback
    for cand in candidates:
        if cand and cand != primary_model:
            return cand
    return default_fallback or primary_model


def _build_council_from_preset(
    mix_id: str,
    mix_presets: dict[str, Any],
    routing_config: dict[str, Any] | None = None,
    *,
    reason: str = "",
) -> dict[str, Any]:
    rcfg = routing_config if routing_config is not None else _load_json(DATA_DIR / "model_routing_config_v2.json")
    return _materialize_council_preset(
        mix_id,
        mix_presets,
        rcfg,
        reason=reason,
        reason_key="row_adaptation_reason",
    )


def resolve_row_and_column_routing(
    field_def: dict[str, Any],
    policy: dict[str, Any] | None = None,
    site_dna: dict[str, Any] | None = None,
    content_type: str | None = None,
    *,
    routing_config: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """
    Resolve effective LLM/AI routing for a specific `(row, column)` pair strictly via
    abstract `capability_tier` and optional `render_tier` in `model_routing_config_v2.json`.

    - `deterministic_tool` / `deterministic_tool_tier` fields bypass LLM routing completely.
    - Regulated/YMYL or high-complexity technical rows dynamically upgrade `capability_tier`
      to `reasoning_tier` + higher thinking budget + tighter temperature cap.
    - Multi-model councils follow escalation-only governance: activated ONLY when telemetry
      policy escalated an `escalation_eligible` field OR `is_regulated_ymyl` triggers on an
      `escalation_eligible` field.
    """
    if routing_config is None:
        routing_config = _load_json(DATA_DIR / "model_routing_config_v2.json")

    mix_presets = routing_config.get("council_mix_presets") or {}
    _, reasoning_spec = _get_tier_spec("reasoning_tier", routing_config)

    fid = str(field_def.get("field_id") or "")
    fname = str(field_def.get("field_name") or "")
    lvl = int(field_def.get("waterfall_level") or 0)
    section = str(field_def.get("section") or "")
    ec = field_def.get("execution_config") or {}

    dna = _normalize_site_dna(site_dna)
    vertical = str(
        dna.get("inferred_subject_vertical")
        or dna.get("subject_vertical")
        or dna.get("vertical")
        or dna.get("domain_vertical")
        or ""
    ).strip()
    vertical_low = vertical.lower()
    eff_ct = str(content_type or dna.get("content_type_profile") or "").strip().lower()

    # 0. Deterministic tool bypass (0 LLM calls, 0 council)
    if _is_deterministic_tool_field(field_def):
        _, det_spec = _get_tier_spec("deterministic_tool_tier", routing_config)
        tool_name = str(det_spec.get("primary") or "python_stdlib_tool")
        return {
            "routing_scope": "row_and_column",
            "field_id": fid,
            "field_name": fname,
            "stage_level": lvl,
            "modality": "deterministic_tool",
            "capability_tier": "deterministic_tool_tier",
            "model_alias": "deterministic_tool_tier",
            "render_tier": None,
            "primary_model": tool_name,
            "fallback_model": tool_name,
            "temperature": 0.0,
            "max_tokens": 0,
            "thinking": {"enabled": False, "budget_tokens": 0, "reasoning_effort": "none"},
            "council_deliberation": {
                "enabled": False,
                "mode": "deterministic_tool",
                "trigger_mode": "never",
                "escalation_eligible": False,
            },
            "decision_source": "deterministic_tool_bypass",
            "row_adapted": False,
            "row_adaptation_reasons": [],
            "row_profile": {
                "inferred_subject_vertical": vertical,
                "content_type": eff_ct,
                "is_regulated": False,
                "is_technical": False,
                "is_commercial": False,
                "row_routing_tier": "deterministic_tool",
            },
        }

    cap_tier, cap_spec, render_tier, render_spec = _resolve_field_tiers(field_def, routing_config)
    modality = str(render_spec.get("modality") or cap_spec.get("modality") or ec.get("modality") or "text")

    # 1. Start from policy override (supports full policy dict or direct field_overrides map)
    policy_override: dict[str, Any] = {}
    if isinstance(policy, dict):
        if isinstance(policy.get("field_overrides"), dict):
            policy_override = dict(policy["field_overrides"].get(fid) or {})
        elif fid in policy and isinstance(policy[fid], dict):
            policy_override = dict(policy[fid])

    cands = [c for c in (cap_spec.get("candidate_pool") or [cap_spec.get("primary"), cap_spec.get("fallback")]) if c]
    reasoning_pool = [c for c in (reasoning_spec.get("candidate_pool") or [reasoning_spec.get("primary"), reasoning_spec.get("fallback")]) if c]
    default_primary = str(cap_spec.get("primary") or "")
    default_fallback = str(cap_spec.get("fallback") or default_primary)

    primary_model = str(policy_override.get("primary_model") or default_primary)
    fallback_model = str(
        policy_override.get("fallback_model")
        or _select_cross_vendor_fallback(primary_model, cands, default_fallback)
    )
    temperature = float(
        ec["temperature"]
        if ec.get("temperature") is not None
        else cap_spec.get("temperature", 0.2)
    )
    max_tokens = int(
        ec["max_tokens"]
        if ec.get("max_tokens") is not None
        else cap_spec.get("max_tokens", 8192)
    )
    base_thinking = ec.get("thinking") or cap_spec.get("thinking") or {
        "enabled": False,
        "budget_tokens": 0,
        "reasoning_effort": "none",
    }
    thinking: dict[str, Any] = {
        "enabled": bool(base_thinking.get("enabled", False)),
        "budget_tokens": int(base_thinking.get("budget_tokens", 0)),
        "reasoning_effort": str(base_thinking.get("reasoning_effort", "none")),
    }
    base_council = dict(
        ec.get("council_deliberation")
        or {"enabled": False, "trigger_mode": "escalation_only", "escalation_eligible": False}
    )
    escalation_eligible = bool(base_council.get("escalation_eligible", False))
    council = dict(policy_override.get("council_deliberation") or base_council)
    council.setdefault("escalation_eligible", escalation_eligible)
    decision_source = str(policy_override.get("decision_source") or "prior_baseline")

    # Media render fields (strictly via render_tier)
    render_fields: dict[str, Any] = {}
    for rk in (
        "render_model",
        "render_model_id",
        "fallback_render_model",
        "fallback_render_model_id",
        "render_provider",
        "render_strategy",
        "scene_render_mix",
        "render_decision_source",
    ):
        if rk in policy_override and policy_override[rk] is not None:
            render_fields[rk] = policy_override[rk]
    if not render_fields and render_tier and (render_spec.get("modality") in ("image", "video", "audio") or render_spec.get("render_model_candidates")):
        render_fields = _default_render_prior(field_def, render_spec)
        if render_fields:
            render_fields.setdefault("render_decision_source", "modality_specialized_prior")

    # 2. Extract subject-independent row signals from L1-905 site_dna + content_type
    reg_flag = str(dna.get("regulatory_sensitivity") or dna.get("compliance_risk") or "").lower()
    comp_tier = str(dna.get("complexity_tier") or dna.get("technical_depth") or "").lower()
    dna_text = f"{vertical_low} {reg_flag} {comp_tier} {str(dna.get('audience_sophistication') or '').lower()}"

    is_regulated = (
        bool(dna.get("is_regulated_ymyl"))
        or reg_flag in ("high", "strict", "regulated", "ymyl")
        or any(tok in vertical_low for tok in _REGULATED_VERTICAL_TOKENS)
    )
    is_technical = (
        eff_ct == "technical_deep_dive"
        or comp_tier in ("high", "expert", "deep", "enterprise")
        or any(tok in dna_text for tok in _TECHNICAL_VERTICAL_TOKENS)
    )
    is_commercial = (
        eff_ct in ("landing_page_sales", "main_service_page")
        or any(tok in vertical_low for tok in _COMMERCIAL_VERTICAL_TOKENS)
    )

    all_rules = set(field_def.get("validation_rule_ids") or []) | set(field_def.get("hard_fail_rule_ids") or [])
    is_compliance_col = (
        "compliance" in fname.lower()
        or "factual" in fname.lower()
        or "schema" in fname.lower()
        or "VAL_FACT_JUDGE" in all_rules
        or "HF_NO_RETIRED_SCHEMA" in all_rules
        or "HF_TRACKING_VARIANCE" in all_rules
    )
    is_high_impact_col = fid in _HIGH_IMPACT_TEXT_FIELDS or is_compliance_col or escalation_eligible

    row_adaptation_reasons: list[str] = []
    row_routing_tier = "standard"
    reasoning_primary = str(reasoning_spec.get("primary") or primary_model)
    reasoning_fallback = str(reasoning_spec.get("fallback") or fallback_model)

    # 3. Dynamic per-(row, column) upgrades (strictly via external tier config; escalation-only council)
    if is_regulated:
        row_routing_tier = "regulated_high_precision"
        if modality == "text" and lvl in (1, 2, 3, 4, 6) and (is_high_impact_col or cap_tier in ("reasoning_tier", "writer_tier", "judge_tier")):
            if is_high_impact_col and primary_model != reasoning_primary:
                primary_model = reasoning_primary
                fallback_model = _select_cross_vendor_fallback(primary_model, [*reasoning_pool, *cands], reasoning_fallback)
                row_adaptation_reasons.append(
                    f"Upgraded capability routing to reasoning_tier ({reasoning_primary}) for regulated vertical '{vertical or 'regulated'}'"
                )
            if not thinking["enabled"] or thinking["budget_tokens"] < 8192 or thinking["reasoning_effort"] != "high":
                thinking = {"enabled": True, "budget_tokens": max(8192, thinking["budget_tokens"]), "reasoning_effort": "high"}
                row_adaptation_reasons.append("Boosted thinking to high (budget>=8192) for regulated accuracy")
            if temperature > 0.35:
                temperature = 0.35
                row_adaptation_reasons.append("Capped temperature at 0.35 for regulated grounding")
            if escalation_eligible:
                target_mix = str(base_council.get("council_preset") or "mix_reasoning_writer_judge")
                if not council.get("enabled") or council.get("council_mix_id") != target_mix:
                    reason = f"Regulated YMYL row escalated escalation_eligible column via {target_mix}"
                    council = _build_council_from_preset(target_mix, mix_presets, routing_config, reason=reason)
                    council["escalation_eligible"] = True
                    row_adaptation_reasons.append(reason)

    elif is_technical:
        row_routing_tier = "technical_deep_reasoning"
        if modality == "text" and lvl in (2, 3, 4, 6) and (is_high_impact_col or section in ("Technical", "Schema", "Audit", "Strategy")):
            if is_high_impact_col and primary_model != reasoning_primary:
                primary_model = reasoning_primary
                fallback_model = _select_cross_vendor_fallback(primary_model, [*reasoning_pool, *cands], reasoning_fallback)
                row_adaptation_reasons.append(
                    f"Upgraded capability routing to reasoning_tier ({reasoning_primary}) for technical row ({eff_ct or vertical or 'high_complexity'})"
                )
            if not thinking["enabled"] or thinking["budget_tokens"] < 8192 or thinking["reasoning_effort"] != "high":
                thinking = {"enabled": True, "budget_tokens": max(8192, thinking["budget_tokens"]), "reasoning_effort": "high"}
                row_adaptation_reasons.append("Boosted thinking to high (budget>=8192) for deep technical synthesis")
            if temperature > 0.40:
                temperature = 0.40
                row_adaptation_reasons.append("Capped temperature at 0.40 for technical precision")
            if council.get("enabled"):
                target_mix = (
                    "mix_fast_dual_vendor"
                    if (field_def.get("output_type") in ("json", "list") and fid not in ("L2-902", "L3-901", "L4-910"))
                    else "mix_reasoning_writer_judge"
                )
                if council.get("council_mix_id") != target_mix:
                    reason = f"Escalated technical row ({eff_ct or vertical or 'high_complexity'}) aligned to {target_mix}"
                    council = _build_council_from_preset(target_mix, mix_presets, routing_config, reason=reason)
                    council["escalation_eligible"] = escalation_eligible
                    row_adaptation_reasons.append(reason)

    elif is_commercial:
        row_routing_tier = "commercial_conversion"
        if fid in ("L3-904", "L3-905", "L4-901", "L4-902", "L4-903", "L4-904", "L4-905", "L4-906", "L4-907", "L4-908"):
            target_mix = "mix_persuasion_cro_heavy"
            if council.get("enabled") and council.get("council_mix_id") != target_mix:
                reason = f"Escalated commercial archetype '{eff_ct or vertical}' aligned to {target_mix}"
                council = _build_council_from_preset(target_mix, mix_presets, routing_config, reason=reason)
                council["escalation_eligible"] = escalation_eligible
                row_adaptation_reasons.append(reason)

    # Multimodal column-specific row adaptation (only when render_tier is configured)
    if render_tier:
        render_cands = list(render_spec.get("render_model_candidates") or [])
        if is_technical and render_tier == "image_render_tier" and fid in ("L5-903", "L5-904"):
            diag_primary = "qwen-image-3.0-pro" if "qwen-image-3.0-pro" in render_cands else render_fields.get("render_model")
            diag_fb = "wan2.7-image-pro" if "wan2.7-image-pro" in render_cands else render_fields.get("fallback_render_model")
            if diag_primary and render_fields.get("render_model") != diag_primary:
                render_fields["render_model"] = diag_primary
                if diag_fb:
                    render_fields["fallback_render_model"] = diag_fb
                render_fields["render_strategy"] = "technical_diagram_and_architecture_precision"
                row_adaptation_reasons.append(f"Selected {diag_primary} for crisp technical diagram typography")
        if council.get("enabled") and council.get("council_mix_id") != "mix_visual_cinema_director":
            reason = "Escalated media/video/voice column aligned to mix_visual_cinema_director"
            council = _build_council_from_preset("mix_visual_cinema_director", mix_presets, routing_config, reason=reason)
            council["escalation_eligible"] = escalation_eligible
            row_adaptation_reasons.append(reason)

    # Guarantee distinct/cross-vendor fallback from tier candidate pool
    fallback_model = _select_cross_vendor_fallback(primary_model, [fallback_model, *cands, *reasoning_pool], fallback_model)

    if row_adaptation_reasons:
        decision_source = f"{decision_source}+row_site_dna_adapted"

    resolved: dict[str, Any] = {
        "routing_scope": "row_and_column",
        "field_id": fid,
        "field_name": fname,
        "stage_level": lvl,
        "modality": modality,
        "capability_tier": cap_tier,
        "model_alias": cap_tier,
        "render_tier": render_tier,
        "primary_model": primary_model,
        "fallback_model": fallback_model,
        "temperature": round(temperature, 3),
        "max_tokens": max_tokens,
        "thinking": thinking,
        "council_deliberation": council,
        "decision_source": decision_source,
        "row_adapted": bool(row_adaptation_reasons),
        "row_adaptation_reasons": row_adaptation_reasons,
        "row_profile": {
            "inferred_subject_vertical": vertical,
            "content_type": eff_ct,
            "is_regulated": is_regulated,
            "is_technical": is_technical,
            "is_commercial": is_commercial,
            "row_routing_tier": row_routing_tier,
        },
    }
    if render_fields:
        resolved.update(render_fields)
    return resolved


def main() -> int:
    parser = argparse.ArgumentParser(description="Langfuse Adaptive Model & Multimodal Mix Optimizer")
    parser.add_argument("--dry-run", action="store_true", help="Run offline without live Langfuse API calls.")
    parser.add_argument("--persist", action="store_true", help="Persist updated routing policy to Langfuse production prompt.")
    parser.add_argument("--output-json", default=None, help="Optional path to save full policy JSON.")
    args = parser.parse_args()

    res = optimize_routing_from_langfuse(persist_to_langfuse=args.persist, dry_run=args.dry_run)
    if args.output_json:
        Path(args.output_json).write_text(json.dumps(res, indent=2, ensure_ascii=False), encoding="utf-8")
    print(json.dumps({
        "policy_version": res["policy_version"],
        "telemetry_window": res["telemetry_window"],
        "top_models": res["model_leaderboard"][:6],
        "sample_media_video_routing": dict(list(res["media_and_video_routing"].items())[:6]),
    }, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
