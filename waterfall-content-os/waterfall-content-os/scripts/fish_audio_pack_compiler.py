#!/usr/bin/env python3
"""
Enterprise Waterfall v3.2 Multimodal Render Job & Fish Audio Pack Compiler.

Python 3.12 stdlib ONLY (argparse, hashlib, json, pathlib, re, sys, xml.etree.ElementTree).
100% subject-independent. Zero hardcoded paid LLM or legacy TTS vendor strings.

Compiles L5-901..L5-914 fields (supporting both flat schemas and real live nested LLM
structures such as `prompt_pack`, `infographic_spec.chart_specs`, `gallery.shots`,
`shots`, `seed_lock`, Markdown-fenced `<speak>...</speak>`, `fish_audio_engine_settings`,
`mix_bus.chain`, `srt_captions`, and `cutdowns`) into ready-to-submit API job specs for:
  1. Image jobs (L5-902..L5-906) -> Wan 2.7 Image Pro / Qwen Image 3.0 Pro
     (width, height, prompt, negative_prompt, seed, aspect_ratio, palette_hex)
  2. Video scene & 9:16 cutdown jobs (L5-909, L5-914 enriched by L5-908) ->
     Wan 3.0 Video / HappyHorse 1.1 I2V / R2V / T2V
     (scene_id, engine, duration_sec, seed, motion_vector, prompt, negative_prompt)
  3. Fish Audio TTS jobs (L5-910, L5-911, L5-912, L5-914 VO trims) ->
     Fish Audio s2.1-pro (primary) & drama-3 (expressive narrative/dialogue fallback)
     (chunked script segments, inline prosody tags, reference_id slot, -14.0 LUFS EBU R128
     loudness normalization spec & ready-to-run single-pass and 2-pass FFmpeg commands).

Public API:
  load_routing_config(path=None) -> dict
  compile_multimodal_render_jobs(fields_by_id: dict, routing_config: dict | None = None) -> dict

CLI:
  python fish_audio_pack_compiler.py --input-json <path> [--out-json <path>]
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any

COMPILER_VERSION = "3.8.0"
SPEC_VERSION = "3.8"

SCRIPT_DIR = Path(__file__).resolve().parent
PROJECT_ROOT = SCRIPT_DIR.parent
DEFAULT_ROUTING_CONFIG_PATH = (
    PROJECT_ROOT / "data" / "imports" / "enterprise_v2" / "model_routing_config_v2.json"
)

_IMAGE_FIELD_ROLES: tuple[tuple[str, str, str], ...] = (
    ("L5-902", "hero_image", "16:9"),
    ("L5-903", "editorial_illustration", "16:9"),
    ("L5-904", "infographic_data_viz", "16:9"),
    ("L5-905", "pdp_narrative_gallery", "1:1"),
    ("L5-906", "social_thumbnail_variant", "16:9"),
)

_ASPECT_DEFAULTS: dict[str, tuple[int, int]] = {
    "16:9": (1920, 1080),
    "1:1": (1200, 1200),
    "4:5": (1080, 1350),
    "9:16": (1080, 1920),
}

_MEDIA_PACK_ASSET_KEY_TO_FIELD: dict[str, str] = {
    "visual_brand_art_direction": "L5-901",
    "art_direction": "L5-901",
    "hero_image": "L5-902",
    "editorial_illustrations": "L5-903",
    "infographics_data_viz": "L5-904",
    "infographics_and_data_viz": "L5-904",
    "pdp_narrative_gallery": "L5-905",
    "social_thumbnail_variants": "L5-906",
    "social_and_discover_thumbnails": "L5-906",
    "video_creative_brief": "L5-907",
    "creative_brief": "L5-907",
    "video_scene_storyboard": "L5-908",
    "scene_storyboard": "L5-908",
    "ai_video_generation_prompts": "L5-909",
    "voiceover_ssml_script": "L5-910",
    "voiceover_script": "L5-910",
    "voice_casting_and_prosody": "L5-911",
    "voice_casting_profile": "L5-911",
    "audio_sound_design_and_music_spec": "L5-912",
    "music_and_sfx_mixing_spec": "L5-912",
    "captions_srt_chapters_videoobject": "L5-913",
    "captions_srt_and_chapters": "L5-913",
    "shortform_9x16_cutdowns": "L5-914",
    "vertical_cutdowns_9x16": "L5-914",
}

_TONE_TO_FISH_TAG: dict[str, str] = {
    "urgent": "urgent",
    "analytical": "serious",
    "diagnostic": "serious",
    "authoritative": "authoritative",
    "evidence": "confident",
    "confident": "confident",
    "reassuring": "warm",
    "empathetic": "empathetic",
    "warm": "warm",
    "precision": "calm",
    "calm": "calm",
    "decisive": "confident",
    "direct": "confident",
    "curious": "curious",
    "excited": "excited",
}

_HEX_RE = re.compile(r"(?<![0-9A-Fa-f])#([0-9A-Fa-f]{6})(?![0-9A-Fa-f])")
_DIM_STR_RE = re.compile(r"\b(\d{3,4})\s*[xX\u00d7]\s*(\d{3,4})\b")
_RATIO_STR_RE = re.compile(r"\b(16:9|1:1|4:5|9:16)\b")
_FISH_TAG_RE = re.compile(r"[\(\[]([a-z][a-z\s,\-]{1,30})[\)\]]")
_SPEAK_BLOCK_RE = re.compile(r"<speak\b[^>]*>[\s\S]*?</speak>", re.IGNORECASE)
_SCENE_COMMENT_RE = re.compile(r"<!--\s*([A-Z]{2,5}-[A-Z0-9]{2,6})\b[^>]*-->")
_SEED_INT_RE = re.compile(r"\b(\d{4,10})\b")
_LUFS_RE = re.compile(r"(-\s*\d+(?:\.\d+)?)\s*lufs\b", re.IGNORECASE)
_DUCK_CONTEXT_RE = re.compile(r"(?:duck(?:ed|ing)?|under\s+vo)[^-\n]{0,20}(-\s*\d+(?:\.\d+)?)\s*db\b", re.IGNORECASE)
_DUCK_RE = re.compile(r"(-\s*\d+(?:\.\d+)?)\s*db\b", re.IGNORECASE)
_DBTP_RE = re.compile(r"(-\s*\d+(?:\.\d+)?)\s*dbtp\b", re.IGNORECASE)

_ALLOWED_VIDEO_DURATIONS: tuple[int, ...] = (4, 8, 12)
_MAX_TTS_CHUNK_CHARS = 480


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------
def load_routing_config(path: Path | str | None = None) -> dict[str, Any]:
    """Load model_routing_config_v2.json from disk."""
    target = Path(path) if path is not None else DEFAULT_ROUTING_CONFIG_PATH
    with target.open("r", encoding="utf-8") as fh:
        return json.load(fh)


def _to_text(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, str):
        return value
    return json.dumps(value, ensure_ascii=False)


def _truthy(value: Any) -> bool:
    if value is None:
        return False
    if isinstance(value, str):
        return bool(value.strip())
    if isinstance(value, (list, dict, tuple, set)):
        return len(value) > 0
    return True


def _deterministic_seed(key: str) -> int:
    digest = hashlib.sha256(key.encode("utf-8")).hexdigest()[:8]
    return (int(digest, 16) % 899999) + 100000


def _extract_seed_int(obj: dict[str, Any]) -> int | None:
    for key in ("continuity_seed", "seed"):
        v = obj.get(key)
        if isinstance(v, int) and not isinstance(v, bool):
            return v
    sl = obj.get("seed_lock")
    if isinstance(sl, int) and not isinstance(sl, bool):
        return sl
    if isinstance(sl, str):
        m = _SEED_INT_RE.search(sl)
        if m:
            return int(m.group(1))
    return None


def _extract_hexes(obj: Any) -> list[str]:
    seen: list[str] = []
    seen_set: set[str] = set()
    for m in _HEX_RE.finditer(_to_text(obj)):
        hx = f"#{m.group(1).upper()}"
        if hx not in seen_set:
            seen_set.add(hx)
            seen.append(hx)
    return seen


def _normalize_fields(raw: dict[str, Any]) -> dict[str, Any]:
    if not isinstance(raw, dict):
        raise ValueError("fields_by_id must be a dict")
    if isinstance(raw.get("fields"), dict):
        return dict(raw["fields"])
    if isinstance(raw.get("assets"), dict):
        out: dict[str, Any] = {}
        for k, v in raw["assets"].items():
            if v is not None:
                out[_MEDIA_PACK_ASSET_KEY_TO_FIELD.get(k, k)] = v
        return out
    if any(
        k in raw
        for k in (
            "image_and_illustration_pack",
            "video_storyboard_and_prompt_pack",
            "voiceover_and_audio_pack",
        )
    ):
        out = {}
        for sec_key in (
            "image_and_illustration_pack",
            "video_storyboard_and_prompt_pack",
            "voiceover_and_audio_pack",
        ):
            sec = raw.get(sec_key)
            if not isinstance(sec, dict):
                continue
            for k, v in sec.items():
                fid = _MEDIA_PACK_ASSET_KEY_TO_FIELD.get(k)
                if fid and v is not None:
                    out[fid] = v
        return out
    out = {}
    for k, v in raw.items():
        if v is not None:
            out[_MEDIA_PACK_ASSET_KEY_TO_FIELD.get(k, k)] = v
    return out


def _resolve_render_routing(routing_config: dict[str, Any] | None) -> dict[str, dict[str, Any]]:
    cfg = routing_config if isinstance(routing_config, dict) else load_routing_config()
    tiers = cfg.get("tiers") or cfg.get("aliases") or {}

    img_t = tiers.get("image_render_tier") or tiers.get("media_image_pro") or {}
    vid_t = tiers.get("video_render_tier") or tiers.get("media_video_pro") or {}
    tts_t = tiers.get("tts_tier") or tiers.get("voice_tts_pro") or {}

    return {
        "image_render_tier": {
            "primary_engine": str(img_t.get("render_model") or "wan2.7-image-pro"),
            "fallback_engine": str(img_t.get("fallback_render_model") or "qwen-image-3.0-pro"),
            "candidates": list(
                img_t.get("render_model_candidates")
                or ["wan2.7-image-pro", "qwen-image-3.0-pro", "wan2.7-image", "z-image-turbo"]
            ),
            "floor_px": 500,
            "target_min_side_px": 1024,
        },
        "video_render_tier": {
            "primary_engine": str(vid_t.get("render_model") or "wan3.0-video"),
            "fallback_engine": str(vid_t.get("fallback_render_model") or "happyhorse-1.1-i2v"),
            "candidates": list(
                vid_t.get("render_model_candidates")
                or ["wan3.0-video", "happyhorse-1.1-i2v", "happyhorse-1.1-r2v", "happyhorse-1.1-t2v"]
            ),
            "default_resolution": str(vid_t.get("default_resolution") or "1080p"),
        },
        "tts_tier": {
            "provider": str(tts_t.get("provider") or "fish_audio"),
            "primary_engine": str(tts_t.get("render_model") or "s2.1-pro"),
            "primary_model_id": str(tts_t.get("render_model_id") or "fish-audio-s2.1-pro"),
            "fallback_engine": str(tts_t.get("fallback_render_model") or "drama-3"),
            "fallback_model_id": str(tts_t.get("fallback_render_model_id") or "fish-audio-drama-3"),
            "candidates": list(
                tts_t.get("render_model_candidates")
                or ["s2.1-pro", "drama-3", "qwen-audio-3.0-tts-plus", "qwen3-tts-flash"]
            ),
            "loudness_target_lufs": float(tts_t.get("loudness_target_lufs", -14.0)),
        },
    }


def _extract_global_negative(l5_901: Any) -> str:
    if isinstance(l5_901, dict):
        if isinstance(l5_901.get("negative_prompt"), str) and l5_901["negative_prompt"].strip():
            return l5_901["negative_prompt"].strip()
        gnc = l5_901.get("global_negative_constraints")
        if isinstance(gnc, list) and gnc:
            return "Negative: " + ", ".join(str(x).strip() for x in gnc if str(x).strip())
        bible = l5_901.get("visual_art_direction_bible")
        if isinstance(bible, dict):
            return _extract_global_negative(bible)
        items = l5_901.get("items")
        if isinstance(items, list) and items and isinstance(items[0], dict):
            np = items[0].get("negative_prompt")
            if isinstance(np, str) and np.strip():
                return np.strip()
    return "Negative: no text, no watermarks, exclude distorted anatomy, avoid low-resolution compression artifacts"


def _dimensions_from_item(item: dict[str, Any], default_ratio: str = "16:9") -> tuple[int, int, str]:
    ratio_raw = str(item.get("aspect_ratio") or default_ratio)
    rm = _RATIO_STR_RE.search(ratio_raw)
    ratio = rm.group(1) if rm else default_ratio

    res = item.get("resolution")
    w: int | None = None
    h: int | None = None

    if isinstance(res, dict):
        if isinstance(res.get("width_px"), (int, float)) and isinstance(res.get("height_px"), (int, float)):
            w, h = int(res["width_px"]), int(res["height_px"])
        elif isinstance(res.get("width"), (int, float)) and isinstance(res.get("height"), (int, float)):
            w, h = int(res["width"]), int(res["height"])
    elif isinstance(res, str):
        m = _DIM_STR_RE.search(res)
        if m:
            w, h = int(m.group(1)), int(m.group(2))

    if w is None or h is None:
        for wk, hk in (("width_px", "height_px"), ("width", "height")):
            wv, hv = item.get(wk), item.get(hk)
            if isinstance(wv, (int, float)) and isinstance(hv, (int, float)) and not isinstance(wv, bool):
                w, h = int(wv), int(hv)
                break

    if w is None or h is None:
        m_ratio_dim = _DIM_STR_RE.search(ratio_raw)
        if m_ratio_dim:
            w, h = int(m_ratio_dim.group(1)), int(m_ratio_dim.group(2))

    if w is None or h is None:
        dw, dh = _ASPECT_DEFAULTS.get(ratio, (1200, 1200))
        w, h = dw, dh

    w = max(w, 500)
    h = max(h, 500)
    return w, h, ratio


# ---------------------------------------------------------------------------
# 1. Image Render Job Compiler (Wan 2.7 / Qwen Image 3.0)
# ---------------------------------------------------------------------------
def _unwrap_image_entries(val: Any, palette_901: list[str], global_neg: str) -> list[dict[str, Any]]:
    """Unwrap both flat and real live nested LLM image containers (`prompt_pack`, `infographic_spec.chart_specs`, `gallery.shots`, `items`)."""
    if isinstance(val, list):
        return [x for x in val if isinstance(x, dict)]
    if not isinstance(val, dict):
        return []

    # Unwrap live single-key wrapper objects
    for wrap_key in ("prompt_pack", "infographic_spec", "gallery"):
        inner = val.get(wrap_key)
        if isinstance(inner, dict):
            merged_inner = dict(inner)
            if "negative_prompt" in val and "negative_prompt" not in merged_inner:
                merged_inner["negative_prompt"] = val["negative_prompt"]
            return _unwrap_image_entries(merged_inner, palette_901, global_neg)

    # Nested arrays (`aspect_ratio_variants`, `aspect_ratios` strings, `chart_specs`, `shots`, `items`)
    if isinstance(val.get("aspect_ratio_variants"), list) and val["aspect_ratio_variants"]:
        base_prompt = str(
            val.get("positive_prompt") or val.get("primary_prompt") or val.get("prompt") or val.get("visual_hierarchy_prompt") or ""
        )
        base_neg = str(val.get("negative_prompt") or global_neg)
        base_alt = str(val.get("alt_text") or "")
        base_seed = _extract_seed_int(val)
        base_palette = val.get("color_hex_palette") or palette_901
        out = []
        for var in val["aspect_ratio_variants"]:
            if not isinstance(var, dict):
                continue
            merged = dict(var)
            merged.setdefault("positive_prompt", base_prompt)
            merged.setdefault("negative_prompt", base_neg)
            merged.setdefault("alt_text", base_alt)
            merged.setdefault("color_hex_palette", base_palette)
            if base_seed is not None:
                merged.setdefault("seed", base_seed)
            out.append(merged)
        return out

    if isinstance(val.get("aspect_ratios"), list) and val["aspect_ratios"] and all(isinstance(x, str) for x in val["aspect_ratios"]):
        base_prompt = str(val.get("primary_prompt") or val.get("positive_prompt") or val.get("prompt") or "").strip()
        base_neg = str(val.get("negative_prompt") or global_neg)
        base_alt = str(val.get("alt_text") or "")
        base_slug = str(val.get("filename_slug") or "hero-image").strip()
        base_seed = _extract_seed_int(val)
        base_palette = _extract_hexes(val) or palette_901
        out = []
        for r_spec in val["aspect_ratios"]:
            rm = _RATIO_STR_RE.search(r_spec)
            ratio = rm.group(1) if rm else "16:9"
            dm = _DIM_STR_RE.search(r_spec)
            w, h = (int(dm.group(1)), int(dm.group(2))) if dm else _ASPECT_DEFAULTS.get(ratio, (1920, 1080))
            entry: dict[str, Any] = {
                "aspect_ratio": ratio,
                "width": w,
                "height": h,
                "positive_prompt": base_prompt,
                "negative_prompt": base_neg,
                "alt_text": base_alt,
                "filename_slug": f"{base_slug}-{ratio.replace(':', 'x')}",
                "color_hex_palette": base_palette,
            }
            if base_seed is not None:
                entry["seed"] = base_seed
            out.append(entry)
        return out

    for arr_key in ("chart_specs", "shots", "items"):
        arr = val.get(arr_key)
        if isinstance(arr, list) and arr:
            out = []
            parent_neg = val.get("negative_prompt")
            for el in arr:
                if not isinstance(el, dict):
                    continue
                item = dict(el)
                if parent_neg and "negative_prompt" not in item:
                    item["negative_prompt"] = parent_neg
                out.append(item)
            return out

    return [val]


def _prompt_from_image_item(item: dict[str, Any], role: str) -> str:
    for key in ("positive_prompt", "primary_prompt", "prompt", "visual_hierarchy_prompt", "detail"):
        v = item.get(key)
        if isinstance(v, str) and v.strip():
            return v.strip()
    # Synthesize grounded prompt from live structured fields (metaphor/foreground/background/composition/hook/purpose)
    parts: list[str] = []
    for k in ("section", "metaphor", "hook", "purpose", "subject", "foreground", "background", "composition", "contrast_technique"):
        v = item.get(k)
        if isinstance(v, str) and v.strip():
            parts.append(f"{k}: {v.strip()}")
    style_tokens = item.get("style_tokens")
    if isinstance(style_tokens, list) and style_tokens:
        parts.append("style: " + ", ".join(str(x).strip() for x in style_tokens if str(x).strip()))
    if parts:
        return " | ".join(parts)
    return f"Production {role} visual aligned to brand art direction"


def _compile_image_jobs(
    fields: dict[str, Any],
    img_routing: dict[str, Any],
    palette_901: list[str],
    global_neg: str,
) -> list[dict[str, Any]]:
    jobs: list[dict[str, Any]] = []
    primary_eng = img_routing["primary_engine"]
    fallback_eng = img_routing["fallback_engine"]

    for fid, role, default_ratio in _IMAGE_FIELD_ROLES:
        val = fields.get(fid)
        if not _truthy(val):
            continue

        if fid == "L5-904" and fallback_eng == "qwen-image-3.0-pro":
            col_engine = fallback_eng
            col_fallback = primary_eng
        else:
            col_engine = primary_eng
            col_fallback = fallback_eng

        raw_entries = _unwrap_image_entries(val, palette_901, global_neg)
        for idx, item in enumerate(raw_entries, start=1):
            w, h, ratio = _dimensions_from_item(item, default_ratio=default_ratio)
            prompt = _prompt_from_image_item(item, role)
            neg = str(item.get("negative_prompt") or global_neg).strip()
            slot = str(
                item.get("filename_slug")
                or item.get("variant_id")
                or item.get("variant")
                or item.get("illustration_id")
                or item.get("viz_id")
                or item.get("id")
                or item.get("slot")
                or f"{role}-{idx:02d}"
            ).strip()
            raw_seed = _extract_seed_int(item)
            seed = raw_seed if raw_seed is not None else _deterministic_seed(f"{fid}:{slot}:{prompt[:120]}")
            item_hexes = _extract_hexes(item.get("color_hex_palette") or item) or list(palette_901)

            jobs.append(
                {
                    "job_id": f"IMG-{fid}-{idx:02d}",
                    "source_field_id": fid,
                    "asset_role": role,
                    "slot": slot,
                    "render_tier": "image_render_tier",
                    "engine": col_engine,
                    "fallback_engine": col_fallback,
                    "aspect_ratio": ratio,
                    "width": w,
                    "height": h,
                    "prompt": prompt,
                    "negative_prompt": neg,
                    "seed": seed,
                    "palette_hex": item_hexes,
                    "alt_text": str(item.get("alt_text") or "").strip(),
                    "filename_slug": str(item.get("filename_slug") or slot).strip(),
                    "deliverable_format": str(
                        item.get("deliverable_format")
                        or (item.get("resolution", {}).get("deliverable_format") if isinstance(item.get("resolution"), dict) else "")
                        or "webp"
                    ),
                }
            )
    return jobs


# ---------------------------------------------------------------------------
# 2. Video Render Job Compiler (Wan 3.0 / HappyHorse 1.1 I2V / R2V / T2V)
# ---------------------------------------------------------------------------
def _extract_scene_list(payload: Any) -> list[dict[str, Any]]:
    if isinstance(payload, list):
        return [x for x in payload if isinstance(x, dict)]
    if isinstance(payload, dict):
        for key in ("scene_prompts", "scene_storyboard", "scenes", "shots", "items"):
            val = payload.get(key)
            if isinstance(val, list):
                return [x for x in val if isinstance(x, dict)]
    return []


def _normalize_video_duration(raw_dur: Any) -> int:
    if isinstance(raw_dur, (int, float)) and not isinstance(raw_dur, bool):
        fd = float(raw_dur)
        for bucket in _ALLOWED_VIDEO_DURATIONS:
            if fd <= float(bucket):
                return bucket
        return _ALLOWED_VIDEO_DURATIONS[-1]
    return 8


def _compile_video_jobs(
    fields: dict[str, Any],
    vid_routing: dict[str, Any],
    global_neg: str,
) -> tuple[list[dict[str, Any]], int]:
    jobs: list[dict[str, Any]] = []
    primary_eng = vid_routing["primary_engine"]
    fallback_eng = vid_routing["fallback_engine"]
    candidates = vid_routing.get("candidates", [])
    r2v_eng = "happyhorse-1.1-r2v" if "happyhorse-1.1-r2v" in candidates else fallback_eng
    t2v_eng = "happyhorse-1.1-t2v" if "happyhorse-1.1-t2v" in candidates else fallback_eng
    valid_vid_engines = set(candidates) | {primary_eng, fallback_eng}

    l5_908 = fields.get("L5-908")
    l5_909 = fields.get("L5-909")
    l5_914 = fields.get("L5-914")

    story_scenes = _extract_scene_list(l5_908)
    prompt_scenes = _extract_scene_list(l5_909)
    story_by_id: dict[str, dict[str, Any]] = {}
    for idx, sc in enumerate(story_scenes, start=1):
        sid = str(sc.get("scene_id") or sc.get("id") or f"SC-{idx:02d}")
        story_by_id[sid] = sc

    global_seed: int | None = None
    if isinstance(l5_909, dict):
        for pkey in ("global_continuity_bible", "global_render_policy"):
            gcb = l5_909.get(pkey)
            if isinstance(gcb, dict):
                s_val = _extract_seed_int(gcb)
                if s_val is not None:
                    global_seed = s_val
                    break
    for sc in prompt_scenes:
        if global_seed is None:
            s_val = _extract_seed_int(sc)
            if s_val is not None:
                global_seed = s_val
    if global_seed is None:
        global_seed = _deterministic_seed(_to_text(l5_909 or l5_908 or "v3-video-sequence")[:240])

    parent_neg = l5_909.get("negative_prompt") if isinstance(l5_909, dict) and isinstance(l5_909.get("negative_prompt"), str) else global_neg
    source_scenes = prompt_scenes if prompt_scenes else story_scenes
    for idx, sc in enumerate(source_scenes, start=1):
        sid = str(sc.get("scene_id") or sc.get("id") or f"SC-{idx:02d}")
        story = story_by_id.get(sid, {})
        raw_edit_dur = sc.get("duration_sec") or story.get("duration_sec")
        if raw_edit_dur is None and isinstance(story.get("start_sec"), (int, float)) and isinstance(story.get("end_sec"), (int, float)):
            raw_edit_dur = round(float(story["end_sec"]) - float(story["start_sec"]), 2)
        dur_bucket = _normalize_video_duration(raw_edit_dur)
        fps = int(sc.get("fps") or 24)
        ratio = str(sc.get("aspect_ratio") or "16:9")
        res = str(sc.get("resolution") or ("1080x1920" if ratio == "9:16" else "1920x1080"))
        seed = _extract_seed_int(sc) or global_seed

        # Respect valid per-scene render engine (e.g., happyhorse-1.1-i2v vs wan3.0-video)
        req_eng = str(sc.get("engine") or "").strip()
        scene_engine = req_eng if req_eng in valid_vid_engines else primary_eng

        cam_vec = sc.get("camera_vector")
        if isinstance(cam_vec, dict):
            motion_vector = {
                "movement": str(cam_vec.get("movement") or story.get("camera_movement") or "slow_dolly_in"),
                "speed": str(cam_vec.get("speed") or "subtle"),
                "axis_notes": str(cam_vec.get("axis_notes") or "Smooth stabilized motion vector"),
            }
        else:
            cam_str = str(sc.get("camera_movement") or story.get("camera_movement") or cam_vec or "static_locked").strip()
            motion_vector = {
                "movement": "static_locked" if "locked" in cam_str.lower() else cam_str[:48],
                "speed": "subtle",
                "axis_notes": cam_str,
            }

        start_frame = str(
            sc.get("start_frame_image_prompt") or story.get("broll_animation_visual") or story.get("visual_prompt") or ""
        ).strip()
        motion_prompt = str(
            sc.get("motion_prompt")
            or sc.get("subject_action")
            or sc.get("prompt")
            or story.get("broll_animation_visual")
            or story.get("visual_prompt")
            or f"Scene {sid} visual motion"
        ).strip()
        neg = str(sc.get("negative_prompt") or parent_neg or global_neg).strip()

        scene_fallback = (fallback_eng if scene_engine == primary_eng else primary_eng) if start_frame else t2v_eng
        job: dict[str, Any] = {
            "job_id": f"VID-L5-909-{sid}",
            "source_field_id": "L5-909",
            "scene_id": sid,
            "job_type": "scene_generation",
            "render_tier": "video_render_tier",
            "engine": scene_engine,
            "fallback_engine": scene_fallback,
            "reference_continuity_engine": r2v_eng,
            "duration_sec": dur_bucket,
            "edit_trim_duration_sec": float(raw_edit_dur) if isinstance(raw_edit_dur, (int, float)) else float(dur_bucket),
            "fps": fps,
            "aspect_ratio": ratio,
            "resolution": res,
            "seed": seed,
            "motion_vector": motion_vector,
            "start_frame_image_prompt": start_frame,
            "prompt": motion_prompt,
            "negative_prompt": neg,
        }
        jobs.append(job)

    # Vertical 9:16 cutdown jobs (L5-914)
    cutdowns: list[dict[str, Any]] = []
    if isinstance(l5_914, list):
        cutdowns = [x for x in l5_914 if isinstance(x, dict)]
    elif isinstance(l5_914, dict):
        for key in ("vertical_cutdowns_9x16", "cutdowns", "items"):
            if isinstance(l5_914.get(key), list):
                cutdowns = [x for x in l5_914[key] if isinstance(x, dict)]
                break

    for idx, cut in enumerate(cutdowns, start=1):
        cid = str(cut.get("cutdown_id") or cut.get("id") or f"CUT-{idx:02d}")
        dur_raw = cut.get("duration_sec") or cut.get("runtime_seconds")
        dur_val = int(dur_raw) if isinstance(dur_raw, (int, float)) and not isinstance(dur_raw, bool) else 36
        hook_raw = cut.get("opening_hook_0_to_3s") or cut.get("opening_hook")
        hook_prompt = (
            str(hook_raw.get("visual_action") or "").strip()
            if isinstance(hook_raw, dict)
            else str(hook_raw or "").strip()
        )
        src_scenes = list(cut.get("source_scene_ids") or [])
        if not src_scenes and isinstance(cut.get("shot_sequence"), list):
            src_scenes = [str(s.get("source")) for s in cut["shot_sequence"] if isinstance(s, dict) and s.get("source")]
        jobs.append(
            {
                "job_id": f"VID-L5-914-{cid}",
                "source_field_id": "L5-914",
                "scene_id": cid,
                "job_type": "vertical_9x16_cutdown",
                "render_tier": "video_render_tier",
                "engine": primary_eng,
                "fallback_engine": r2v_eng,
                "duration_sec": dur_val,
                "fps": 30,
                "aspect_ratio": "9:16",
                "resolution": str(cut.get("resolution") or "1080x1920"),
                "seed": global_seed,
                "motion_vector": {
                    "movement": "vertical_reframe_track",
                    "speed": "moderate",
                    "axis_notes": str(
                        cut.get("reframe_safe_zone_notes")
                        or cut.get("vertical_framing_note")
                        or "Center-track focal subject within 9:16 mobile safe zone"
                    ),
                },
                "source_scene_ids": src_scenes,
                "platform_targets": list(cut.get("platform_targets") or ["youtube_shorts", "instagram_reels"]),
                "prompt": hook_prompt or str(cut.get("title") or cut.get("detail") or f"Vertical cutdown {cid}").strip(),
                "negative_prompt": global_neg,
            }
        )

    return jobs, global_seed


# ---------------------------------------------------------------------------
# 3. Fish Audio s2.1-pro / drama-3 TTS & FFmpeg EBU R128 Compiler (L5-910..914)
# ---------------------------------------------------------------------------
def _tone_to_fish_tag(tone_shift: str) -> str:
    low = tone_shift.lower()
    for key, tag in _TONE_TO_FISH_TAG.items():
        if key in low:
            return tag
    return "confident"


def _ssml_to_fish_audio_text(ssml_fragment: str, tone_tag: str | None = None) -> tuple[str, list[str]]:
    """
    Convert an SSML fragment (<break>, <emphasis>, <sub>) into Fish Audio text with
    clean inline prosody tags such as `(confident)`, `(emphatic)`, `(pause)`.
    """
    tags_used: list[str] = []
    text = ssml_fragment.strip()
    if not text:
        return "", tags_used

    text = re.sub(
        r'<sub\s+alias="([^"]+)"[^>]*>.*?</sub>',
        r"\1",
        text,
        flags=re.IGNORECASE | re.DOTALL,
    )

    def _break_sub(m: re.Match[str]) -> str:
        t_raw = (m.group(1) or "").lower()
        tag = "short pause" if ("1" in t_raw or "2" in t_raw) and "ms" in t_raw else "pause"
        if tag not in tags_used:
            tags_used.append(tag)
        return f" ({tag}) "

    text = re.sub(
        r'<break(?:\s+time="([^"]*)")?[^>]*/?>',
        _break_sub,
        text,
        flags=re.IGNORECASE,
    )

    def _emph_sub(m: re.Match[str]) -> str:
        if "emphatic" not in tags_used:
            tags_used.append("emphatic")
        return f"(emphatic) {m.group(1).strip()}"

    text = re.sub(
        r"<emphasis[^>]*>(.*?)</emphasis>",
        _emph_sub,
        text,
        flags=re.IGNORECASE | re.DOTALL,
    )
    text = re.sub(r"<!--.*?-->", " ", text, flags=re.DOTALL)
    text = re.sub(r"<[^>]+>", " ", text)
    text = re.sub(r"\s+", " ", text).strip()

    for m in _FISH_TAG_RE.finditer(text):
        t = m.group(1).strip().lower()
        if t not in tags_used:
            tags_used.append(t)

    if tone_tag:
        prefix = f"({tone_tag})"
        if not text.lower().startswith(prefix):
            text = f"{prefix} {text}"
        if tone_tag not in tags_used:
            tags_used.insert(0, tone_tag)

    return text, tags_used


def _chunk_text(text: str, max_chars: int = _MAX_TTS_CHUNK_CHARS) -> list[str]:
    if len(text) <= max_chars:
        return [text] if text else []
    sentences = re.split(r"(?<=[.!?])\s+", text)
    chunks: list[str] = []
    buf = ""
    for sent in sentences:
        if not sent:
            continue
        if buf and len(buf) + 1 + len(sent) > max_chars:
            chunks.append(buf.strip())
            buf = sent
        else:
            buf = f"{buf} {sent}".strip() if buf else sent
    if buf:
        chunks.append(buf.strip())
    return chunks


def _extract_ssml_segments_from_document(raw_ssml: str) -> list[tuple[str, str]]:
    """
    Extract pure `<speak>...</speak>` XML (stripping surrounding Markdown notes/fences)
    and split by scene comments (`<!-- EP-M01 ... -->`) or `<voice>` blocks when present.
    Returns list of `(scene_id, ssml_fragment)` pairs.
    """
    m_speak = _SPEAK_BLOCK_RE.search(raw_ssml)
    speak_xml = m_speak.group(0).strip() if m_speak else raw_ssml.strip()

    # Strategy A: split on scene XML comments inside <speak>...</speak>
    matches = list(_SCENE_COMMENT_RE.finditer(speak_xml))
    if matches:
        segments: list[tuple[str, str]] = []
        for idx, m in enumerate(matches):
            sid = m.group(1).strip()
            start = m.end()
            end = matches[idx + 1].start() if idx + 1 < len(matches) else speak_xml.rfind("</speak>")
            if end <= start:
                end = len(speak_xml)
            frag = speak_xml[start:end].strip()
            plain = re.sub(r"<[^>]+>", " ", frag).strip()
            if plain:
                segments.append((sid, frag))
        if segments:
            return segments

    # Strategy B: parse <voice> or <p> elements via ElementTree
    try:
        root = ET.fromstring(speak_xml)
        voice_elems = [el for el in root if el.tag.split("}")[-1].lower() in ("voice", "p")]
        if voice_elems:
            out: list[tuple[str, str]] = []
            for idx, el in enumerate(voice_elems, start=1):
                frag = ET.tostring(el, encoding="unicode")
                if re.sub(r"<[^>]+>", " ", frag).strip():
                    out.append((f"SC-{idx:02d}", frag))
            if out:
                return out
    except ET.ParseError:
        pass

    # Strategy C: fallback chunking of the extracted <speak> body
    converted, _ = _ssml_to_fish_audio_text(speak_xml, tone_tag=None)
    return [(f"SC-{idx:02d}", ch) for idx, ch in enumerate(_chunk_text(converted), start=1)]


def _build_ffmpeg_r128_templates(
    track_slug: str,
    target_lufs: float,
    true_peak_dbtp: float,
    lra_max: float,
    sample_rate: int,
    highpass_hz: int = 80,
) -> dict[str, Any]:
    """Build ready-to-run FFmpeg EBU R128 (-14.0 LUFS) single-pass and 2-pass command templates."""
    safe_slug = re.sub(r"[^a-zA-Z0-9_\-]+", "_", track_slug).strip("_") or "voice_track"
    in_wav = f"raw/{safe_slug}.wav"
    out_wav = f"mastered/{safe_slug}_r128_14lufs.wav"
    loudnorm_filter = f"loudnorm=I={target_lufs}:TP={true_peak_dbtp}:LRA={int(lra_max)}"
    single_pass = (
        f'ffmpeg -y -i "{in_wav}" '
        f'-af "highpass=f={highpass_hz},{loudnorm_filter}:print_format=summary" '
        f'-ar {sample_rate} -ac 2 -c:a pcm_s24le "{out_wav}"'
    )
    pass1 = (
        f'ffmpeg -i "{in_wav}" '
        f'-af "highpass=f={highpass_hz},{loudnorm_filter}:print_format=json" '
        f"-f null -"
    )
    pass2 = (
        f'ffmpeg -y -i "{in_wav}" '
        f'-af "highpass=f={highpass_hz},{loudnorm_filter}:'
        f"measured_I=${{MEASURED_I}}:measured_TP=${{MEASURED_TP}}:"
        f"measured_LRA=${{MEASURED_LRA}}:measured_thresh=${{MEASURED_THRESH}}:"
        f'offset=${{TARGET_OFFSET}}:linear=true:print_format=summary" '
        f'-ar {sample_rate} -ac 2 -c:a pcm_s24le "{out_wav}"'
    )
    return {
        "input_wav_template": in_wav,
        "output_wav_template": out_wav,
        "ffmpeg_loudnorm_filter": loudnorm_filter,
        "ffmpeg_r128_single_pass_cmd": single_pass,
        "ffmpeg_r128_two_pass_cmds": {
            "pass1_measure": pass1,
            "pass2_apply": pass2,
        },
    }


def _extract_loudness_spec(l5_912: Any, default_lufs: float = -14.0) -> dict[str, Any]:
    target_lufs = default_lufs
    ducking_db = -15.0
    true_peak_dbtp = -1.0
    lra_max = 6.0
    sample_rate = 48000
    bit_depth = 24

    if isinstance(l5_912, dict):
        mix = l5_912.get("mixing_and_loudness_spec") if isinstance(l5_912.get("mixing_and_loudness_spec"), dict) else l5_912
        if isinstance(mix.get("integrated_loudness_target_lufs"), (int, float)):
            target_lufs = float(mix["integrated_loudness_target_lufs"])
        elif isinstance(mix.get("loudness_target_lufs"), (int, float)):
            target_lufs = float(mix["loudness_target_lufs"])
        if isinstance(mix.get("music_ducking_db"), (int, float)):
            ducking_db = float(mix["music_ducking_db"])
        elif isinstance(mix.get("ducking_db"), (int, float)):
            ducking_db = float(mix["ducking_db"])
        if isinstance(mix.get("true_peak_ceiling_dbtp"), (int, float)):
            true_peak_dbtp = float(mix["true_peak_ceiling_dbtp"])
        if isinstance(mix.get("loudness_range_lu_max"), (int, float)):
            lra_max = float(mix["loudness_range_lu_max"])
        if isinstance(mix.get("sample_rate_hz"), int):
            sample_rate = mix["sample_rate_hz"]
        if isinstance(mix.get("bit_depth"), int):
            bit_depth = mix["bit_depth"]

    raw = _to_text(l5_912)
    ml = _LUFS_RE.search(raw)
    if ml and target_lufs == default_lufs:
        target_lufs = float(ml.group(1).replace(" ", ""))
    m_ctx = _DUCK_CONTEXT_RE.search(raw)
    if m_ctx:
        ducking_db = float(m_ctx.group(1).replace(" ", ""))
    else:
        md = _DUCK_RE.search(raw)
        if md and ducking_db == -15.0:
            val = float(md.group(1).replace(" ", ""))
            if -18.0 <= val <= -12.0:
                ducking_db = val
    mp = _DBTP_RE.search(raw)
    if mp:
        true_peak_dbtp = float(mp.group(1).replace(" ", ""))

    if not (-14.5 <= target_lufs <= -13.5):
        target_lufs = -14.0
    if not (-18.0 <= ducking_db <= -12.0):
        ducking_db = -15.0
    if true_peak_dbtp > -1.0:
        true_peak_dbtp = -1.0

    return {
        "integrated_target_lufs": target_lufs,
        "loudness_tolerance_lu": 0.5,
        "true_peak_ceiling_dbtp": true_peak_dbtp,
        "loudness_range_lu_max": lra_max,
        "music_ducking_db": ducking_db,
        "sample_rate_hz": sample_rate,
        "bit_depth": bit_depth,
        "ffmpeg_loudnorm_filter": f"loudnorm=I={target_lufs}:TP={true_peak_dbtp}:LRA={int(lra_max)}",
    }


def _extract_fish_casting(l5_911: Any, tts_routing: dict[str, Any]) -> dict[str, Any]:
    primary_ref = "${FISH_AUDIO_REFERENCE_ID_PRIMARY}"
    variant_ref = "${FISH_AUDIO_REFERENCE_ID_VARIANT_B}"
    temperature = 0.72
    top_p = 0.8
    repetition_penalty = 1.15
    speed = 1.0
    volume_db = 0.0
    chunk_length = 200
    locale = "en-US"
    voice_label = "Primary Brand Narrator"

    if isinstance(l5_911, dict):
        pv = l5_911.get("primary_voice") if isinstance(l5_911.get("primary_voice"), dict) else l5_911
        vc = l5_911.get("voice_casting") if isinstance(l5_911.get("voice_casting"), dict) else {}
        fe = l5_911.get("fish_audio_engine_settings") if isinstance(l5_911.get("fish_audio_engine_settings"), dict) else {}
        fe_primary = (
            fe.get("primary_engine_s2_1_pro")
            or fe.get("s2.1-pro")
            or fe.get("primary")
            or {}
        )
        if not isinstance(fe_primary, dict):
            fe_primary = {}

        for src in (pv, fe_primary):
            for rk in ("reference_id", "voice_reference_id", "fish_reference_id"):
                rv = src.get(rk)
                if isinstance(rv, str) and rv.strip():
                    primary_ref = rv.strip()
                    break

        if isinstance(pv.get("voice_label"), str) and pv["voice_label"].strip():
            voice_label = pv["voice_label"].strip()
        elif isinstance(vc.get("archetype"), str) and vc["archetype"].strip():
            voice_label = vc["archetype"].strip()[:80]

        for src in (pv, vc):
            loc = src.get("accent_locale")
            if isinstance(loc, str) and loc.strip():
                locale = loc.strip()
                break

        fp = pv.get("fish_audio_parameters") or pv.get("tts_parameters") or fe_primary or {}
        if isinstance(fp, dict):
            if isinstance(fp.get("temperature"), (int, float)):
                temperature = max(0.0, min(1.0, float(fp["temperature"])))
            if isinstance(fp.get("top_p"), (int, float)):
                top_p = max(0.0, min(1.0, float(fp["top_p"])))
            if isinstance(fp.get("repetition_penalty"), (int, float)):
                repetition_penalty = max(1.0, min(1.5, float(fp["repetition_penalty"])))
            if isinstance(fp.get("speed"), (int, float)):
                speed = max(0.5, min(2.0, float(fp["speed"])))
            vol_val = fp.get("volume_db") if fp.get("volume_db") is not None else fp.get("volume")
            if isinstance(vol_val, (int, float)):
                volume_db = max(-12.0, min(12.0, float(vol_val)))
            if isinstance(fp.get("chunk_length"), int):
                chunk_length = max(100, min(300, fp["chunk_length"]))

        ab = l5_911.get("ab_voice_variant") or l5_911.get("ab_alternate_voice")
        if isinstance(ab, dict):
            ab_spec = ab.get("voice_spec") if isinstance(ab.get("voice_spec"), dict) else ab
            for rk in ("reference_id", "voice_reference_id"):
                rv = ab_spec.get(rk)
                if isinstance(rv, str) and rv.strip():
                    variant_ref = rv.strip()
                    break

    return {
        "provider": tts_routing["provider"],
        "primary_engine": tts_routing["primary_engine"],
        "primary_model_id": tts_routing["primary_model_id"],
        "fallback_engine": tts_routing["fallback_engine"],
        "fallback_model_id": tts_routing["fallback_model_id"],
        "primary_reference_id": primary_ref,
        "ab_variant_reference_id": variant_ref,
        "voice_label": voice_label,
        "locale": locale,
        "fish_audio_parameters": {
            "temperature": temperature,
            "top_p": top_p,
            "repetition_penalty": repetition_penalty,
            "chunk_length": chunk_length,
            "normalize": True,
            "latency": "normal",
            "prosody": {"speed": speed, "volume": volume_db},
        },
    }


def _compile_fish_audio_tts_jobs(
    fields: dict[str, Any],
    tts_routing: dict[str, Any],
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    l5_910 = fields.get("L5-910")
    l5_911 = fields.get("L5-911")
    l5_912 = fields.get("L5-912")
    l5_914 = fields.get("L5-914")

    loudness = _extract_loudness_spec(l5_912, default_lufs=tts_routing["loudness_target_lufs"])
    casting = _extract_fish_casting(l5_911, tts_routing)
    lexicon = l5_910.get("pronunciation_lexicon", []) if isinstance(l5_910, dict) else []

    jobs: list[dict[str, Any]] = []

    def _build_job(
        job_id: str,
        source_field_id: str,
        segment_id: str,
        scene_id: str,
        ssml_frag: str,
        tone_tag: str,
        use_expressive_fallback: bool = False,
    ) -> dict[str, Any]:
        fish_text, tags = _ssml_to_fish_audio_text(ssml_frag, tone_tag=tone_tag)
        engine = casting["fallback_engine"] if use_expressive_fallback else casting["primary_engine"]
        model_id = casting["fallback_model_id"] if use_expressive_fallback else casting["primary_model_id"]
        ref_id = casting["ab_variant_reference_id"] if use_expressive_fallback else casting["primary_reference_id"]
        params = casting["fish_audio_parameters"]

        ffmpeg_tpl = _build_ffmpeg_r128_templates(
            track_slug=f"{job_id.lower()}_{engine.replace('.', '_')}",
            target_lufs=loudness["integrated_target_lufs"],
            true_peak_dbtp=loudness["true_peak_ceiling_dbtp"],
            lra_max=loudness["loudness_range_lu_max"],
            sample_rate=loudness["sample_rate_hz"],
        )
        job_loudness = {**loudness, **ffmpeg_tpl}

        return {
            "job_id": job_id,
            "source_field_id": source_field_id,
            "segment_id": segment_id,
            "scene_id": scene_id,
            "provider": casting["provider"],
            "render_tier": "tts_tier",
            "engine": engine,
            "model_id": model_id,
            "fallback_engine": casting["fallback_engine"],
            "fallback_model_id": casting["fallback_model_id"],
            "reference_id": ref_id,
            "inline_prosody_tags": tags,
            "text_with_prosody_tags": fish_text,
            "ssml_source": ssml_frag,
            "pronunciation_lexicon": lexicon,
            "api_payload": {
                "endpoint": "https://api.fish.audio/v1/tts",
                "headers": {"model": engine, "content_type": "application/json"},
                "body": {
                    "text": fish_text,
                    "reference_id": ref_id,
                    "format": "wav",
                    "sample_rate": loudness["sample_rate_hz"],
                    "chunk_length": params["chunk_length"],
                    "normalize": params["normalize"],
                    "latency": params["latency"],
                    "temperature": params["temperature"],
                    "top_p": params["top_p"],
                    "repetition_penalty": params["repetition_penalty"],
                    "prosody": dict(params["prosody"]),
                },
            },
            "loudness_normalization": job_loudness,
        }

    # Main VO script segments (L5-910)
    if isinstance(l5_910, dict) and isinstance(l5_910.get("segments"), list) and l5_910["segments"]:
        for idx, seg in enumerate(l5_910["segments"], start=1):
            if not isinstance(seg, dict):
                continue
            seg_id = str(seg.get("segment_id") or f"VO-{idx:02d}")
            sc_id = str(seg.get("scene_id") or f"SC-{idx:02d}")
            ssml_frag = str(seg.get("ssml_text") or seg.get("plain_text") or "").strip()
            tone_tag = _tone_to_fish_tag(str(seg.get("tone_shift") or "confident"))
            if ssml_frag:
                jobs.append(_build_job(f"TTS-L5-910-{seg_id}", "L5-910", seg_id, sc_id, ssml_frag, tone_tag))
    elif _truthy(l5_910):
        raw_ssml = (
            l5_910.strip()
            if isinstance(l5_910, str)
            else str(l5_910.get("full_ssml_document") or l5_910.get("ssml") or _to_text(l5_910)).strip()
        )
        extracted_segs = _extract_ssml_segments_from_document(raw_ssml)
        for idx, (sc_id, frag) in enumerate(extracted_segs, start=1):
            seg_id = f"VO-{idx:02d}"
            jobs.append(_build_job(f"TTS-L5-910-{seg_id}", "L5-910", seg_id, sc_id, frag, "confident"))

    # Add A/B expressive drama-3 variant job for lead segment
    if jobs:
        lead = jobs[0]
        jobs.append(
            _build_job(
                job_id=f"TTS-L5-911-AB-{lead['segment_id']}",
                source_field_id="L5-911",
                segment_id=f"{lead['segment_id']}-AB",
                scene_id=lead["scene_id"],
                ssml_frag=lead["ssml_source"],
                tone_tag="warm",
                use_expressive_fallback=True,
            )
        )

    # Vertical cutdown VO trims (L5-914)
    cutdowns: list[dict[str, Any]] = []
    if isinstance(l5_914, list):
        cutdowns = [x for x in l5_914 if isinstance(x, dict)]
    elif isinstance(l5_914, dict):
        for key in ("vertical_cutdowns_9x16", "cutdowns", "items"):
            if isinstance(l5_914.get(key), list):
                cutdowns = [x for x in l5_914[key] if isinstance(x, dict)]
                break

    for idx, cut in enumerate(cutdowns, start=1):
        cid = str(cut.get("cutdown_id") or cut.get("id") or f"CUT-{idx:02d}")
        vo_trim = str(cut.get("voiceover_trim_ssml") or cut.get("voiceover_trim") or "").strip()
        if vo_trim:
            jobs.append(
                _build_job(
                    job_id=f"TTS-L5-914-{cid}",
                    source_field_id="L5-914",
                    segment_id=f"VO-{cid}",
                    scene_id=cid,
                    ssml_frag=vo_trim,
                    tone_tag="confident",
                )
            )

    master_r128 = _build_ffmpeg_r128_templates(
        track_slug="master_vo_bus",
        target_lufs=loudness["integrated_target_lufs"],
        true_peak_dbtp=loudness["true_peak_ceiling_dbtp"],
        lra_max=loudness["loudness_range_lu_max"],
        sample_rate=loudness["sample_rate_hz"],
    )
    duck_ratio = max(2.0, min(10.0, abs(loudness["music_ducking_db"]) / 3.0))
    ffmpeg_sidechain_mix_cmd = (
        'ffmpeg -y -i "mastered/master_vo_bus_r128_14lufs.wav" -i "stems/music_bed.wav" '
        f'-filter_complex "[1:a]volume={loudness["music_ducking_db"]}dB[bed];'
        f'[bed][0:a]sidechaincompress=threshold=0.02:ratio={duck_ratio:.1f}:attack=40:release=260[ducked];'
        f'[0:a][ducked]amix=inputs=2:duration=first:normalize=0,'
        f'{loudness["ffmpeg_loudnorm_filter"]}:print_format=summary[out]" '
        f'-map "[out]" -ar {loudness["sample_rate_hz"]} -ac 2 -c:a pcm_s24le "mastered/final_mix_r128_14lufs.wav"'
    )

    sfx_list = (
        l5_912.get("sfx_timestamp_table") or l5_912.get("sfx_table") or []
        if isinstance(l5_912, dict)
        else []
    )
    audio_mastering_spec = {
        "tts_casting": casting,
        "loudness_normalization": {**loudness, **master_r128},
        "ffmpeg_sidechain_mix_cmd": ffmpeg_sidechain_mix_cmd,
        "music_bed": (l5_912.get("music_bed") or l5_912.get("music")) if isinstance(l5_912, dict) else None,
        "sfx_cue_count": len(sfx_list) if isinstance(sfx_list, list) else 0,
        "deliverable_stems": [
            "master_mix_wav",
            "master_mix_aac_256k",
            "vo_dry_wav",
            "music_bed_wav",
            "sfx_stem_wav",
            "mix_minus_vo_wav",
        ],
    }
    return jobs, audio_mastering_spec


# ---------------------------------------------------------------------------
# Public Entry Point
# ---------------------------------------------------------------------------
def compile_multimodal_render_jobs(
    fields_by_id: dict[str, Any],
    routing_config: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """
    Compile L5-902..L5-906, L5-909..L5-914 into ready-to-submit API job specs for:
      - Wan 2.7 / Qwen Image 3.0 (image_jobs)
      - Wan 3.0 / HappyHorse 1.1 (video_jobs)
      - Fish Audio s2.1-pro / drama-3 TTS + -14.0 LUFS EBU R128 FFmpeg templates (tts_jobs)
    """
    fields = _normalize_fields(fields_by_id)
    routing = _resolve_render_routing(routing_config)

    l5_901 = fields.get("L5-901")
    palette_901 = _extract_hexes(l5_901)
    global_neg = _extract_global_negative(l5_901)

    image_jobs = _compile_image_jobs(fields, routing["image_render_tier"], palette_901, global_neg)
    video_jobs, continuity_seed = _compile_video_jobs(fields, routing["video_render_tier"], global_neg)
    tts_jobs, audio_mastering_spec = _compile_fish_audio_tts_jobs(fields, routing["tts_tier"])

    l5_913 = fields.get("L5-913")
    srt_arr = (
        (l5_913.get("srt_cues") or l5_913.get("srt_captions") or [])
        if isinstance(l5_913, dict)
        else []
    )
    ch_arr = (
        (l5_913.get("youtube_chapters") or l5_913.get("chapters") or [])
        if isinstance(l5_913, dict)
        else []
    )
    captions_ref = {
        "present": _truthy(l5_913),
        "srt_cue_count": len(srt_arr) if isinstance(srt_arr, list) else 0,
        "chapter_count": len(ch_arr) if isinstance(ch_arr, list) else 0,
        "has_video_object_json_ld": bool(
            isinstance(l5_913, dict)
            and isinstance(
                l5_913.get("video_object_json_ld")
                or l5_913.get("video_object_jsonld")
                or l5_913.get("videoobject_jsonld"),
                dict,
            )
        ),
    }

    warnings: list[str] = []
    if not image_jobs:
        warnings.append("No image render jobs compiled (L5-902..L5-906 absent or empty).")
    if not video_jobs:
        warnings.append("No video render jobs compiled (L5-908/L5-909/L5-914 absent or empty).")
    if not tts_jobs:
        warnings.append("No Fish Audio TTS jobs compiled (L5-910 absent or empty).")

    counts = {
        "image_jobs": len(image_jobs),
        "video_jobs": len(video_jobs),
        "tts_jobs": len(tts_jobs),
        "total_jobs": len(image_jobs) + len(video_jobs) + len(tts_jobs),
    }

    result = {
        "compiler_version": COMPILER_VERSION,
        "spec_version": SPEC_VERSION,
        "tts_provider": routing["tts_tier"]["provider"],
        "resolved_engines": {
            "image_primary": routing["image_render_tier"]["primary_engine"],
            "image_fallback": routing["image_render_tier"]["fallback_engine"],
            "video_primary": routing["video_render_tier"]["primary_engine"],
            "video_fallback": routing["video_render_tier"]["fallback_engine"],
            "tts_primary": routing["tts_tier"]["primary_engine"],
            "tts_primary_model_id": routing["tts_tier"]["primary_model_id"],
            "tts_fallback": routing["tts_tier"]["fallback_engine"],
            "tts_fallback_model_id": routing["tts_tier"]["fallback_model_id"],
        },
        "render_job_queue_counts": counts,
        "palette_hex_l5_901": palette_901,
        "continuity_seed": continuity_seed,
        "image_jobs": image_jobs,
        "video_jobs": video_jobs,
        "tts_jobs": tts_jobs,
        "audio_mastering_spec": audio_mastering_spec,
        "captions_and_chapters_ref": captions_ref,
        "warnings": warnings,
    }
    result["executable_render_dag"] = compile_executable_render_manifest(result)
    return result


def compile_executable_render_manifest(
    render_pack: dict[str, Any],
    proxy_base_url: str = "/v1",
) -> dict[str, Any]:
    """
    Build a deterministic 5-stage executable `asset_dependency_dag` from a compiled
    render pack (`compile_multimodal_render_jobs` output):
      - stage_1_anchor_images: seed-lock anchor image jobs (hero / primary art direction)
      - stage_2_scene_images_and_fish_tts: remaining image jobs + Fish Audio s2.1-pro/drama-3 TTS
      - stage_3_ffmpeg_ebu_r128_loudness: two-pass FFmpeg -14.0 LUFS / -1.5 dBTP commands
      - stage_4_video_i2v_r2v_clips: Wan3.0 / HappyHorse 1.1 16:9 & 9:16 video clips
      - stage_5_master_sidechain_mixdown: FFmpeg -15.0 dB sidechain-ducked -14.0 LUFS master mix
    """
    base = str(proxy_base_url or "/v1").rstrip("/")
    image_jobs = list(render_pack.get("image_jobs") or [])
    video_jobs = list(render_pack.get("video_jobs") or [])
    tts_jobs = list(render_pack.get("tts_jobs") or [])
    audio_master = render_pack.get("audio_mastering_spec") or {}
    continuity_seed = render_pack.get("continuity_seed")

    stage_1: list[dict[str, Any]] = []
    stage_2: list[dict[str, Any]] = []
    stage_3: list[dict[str, Any]] = []
    stage_4: list[dict[str, Any]] = []
    stage_5: list[dict[str, Any]] = []

    anchor_ids: list[str] = []
    for idx, job in enumerate(image_jobs):
        jid = str(job.get("job_id") or f"IMG-{idx + 1:02d}")
        is_anchor = job.get("source_field_id") == "L5-902" or job.get("asset_role") == "hero_image" or idx == 0
        fmt = str(job.get("deliverable_format") or "webp")
        slug = re.sub(r"[^a-zA-Z0-9_\-]+", "_", str(job.get("filename_slug") or jid)).strip("_")
        env = {
            "job_id": jid,
            "dag_stage": "stage_1_anchor_images" if is_anchor else "stage_2_scene_images_and_fish_tts",
            "depends_on_job_ids": [] if is_anchor else list(anchor_ids),
            "endpoint_path": f"{base}/images/generations",
            "http_method": "POST",
            "request_body": {
                "engine": job.get("engine"),
                "fallback_engine": job.get("fallback_engine"),
                "prompt": job.get("prompt"),
                "negative_prompt": job.get("negative_prompt"),
                "width": job.get("width"),
                "height": job.get("height"),
                "aspect_ratio": job.get("aspect_ratio"),
                "seed": job.get("seed", continuity_seed),
            },
            "output_filename": f"images/{slug}.{fmt}",
            "post_process_ffmpeg_cmd": None,
        }
        if is_anchor:
            stage_1.append(env)
            anchor_ids.append(jid)
        else:
            stage_2.append(env)

    # Fish Audio TTS jobs in stage 2 + paired two-pass FFmpeg EBU R128 loudness jobs in stage 3
    r128_ids: list[str] = []
    for idx, job in enumerate(tts_jobs):
        jid = str(job.get("job_id") or f"TTS-{idx + 1:02d}")
        ln = job.get("loudness_normalization") or {}
        two_pass = ln.get("ffmpeg_r128_two_pass_cmds") or {}
        safe_slug = re.sub(r"[^a-zA-Z0-9_\-]+", "_", jid.lower()).strip("_")
        raw_wav = str(ln.get("input_wav_template") or f"raw/{safe_slug}.wav")
        master_wav = str(ln.get("output_wav_template") or f"mastered/{safe_slug}_r128_14lufs.wav")
        tts_env = {
            "job_id": jid,
            "dag_stage": "stage_2_scene_images_and_fish_tts",
            "depends_on_job_ids": list(anchor_ids),
            "endpoint_path": f"{base}/audio/speech",
            "http_method": "POST",
            "request_body": {
                "provider": job.get("provider", "fish_audio"),
                "engine": job.get("engine", "s2.1-pro"),
                "model": job.get("model_id", "fish-audio-s2.1-pro"),
                "fallback_engine": job.get("fallback_engine", "drama-3"),
                "reference_id": job.get("reference_id"),
                "ssml": job.get("ssml_source"),
                "text": job.get("text_with_prosody_tags"),
                "inline_prosody_tags": list(job.get("inline_prosody_tags") or []),
                "seed": continuity_seed,
            },
            "output_filename": raw_wav,
            "post_process_ffmpeg_cmd": ln.get("ffmpeg_r128_single_pass_cmd"),
        }
        stage_2.append(tts_env)

        r128_id = f"R128-{jid}"
        r128_ids.append(r128_id)
        stage_3.append(
            {
                "job_id": r128_id,
                "dag_stage": "stage_3_ffmpeg_ebu_r128_loudness",
                "depends_on_job_ids": [jid],
                "endpoint_path": f"{base}/ffmpeg/loudnorm",
                "http_method": "POST",
                "request_body": {
                    "input_filename": raw_wav,
                    "output_filename": master_wav,
                    "target_lufs": ln.get("integrated_target_lufs", -14.0),
                    "true_peak_dbtp": ln.get("true_peak_ceiling_dbtp", -1.5),
                    "loudness_range_lu_max": ln.get("loudness_range_lu_max", 6.0),
                    "pass1_measure": two_pass.get("pass1_measure"),
                    "pass2_apply": two_pass.get("pass2_apply"),
                },
                "output_filename": master_wav,
                "post_process_ffmpeg_cmd": two_pass.get("pass2_apply") or ln.get("ffmpeg_r128_single_pass_cmd"),
            }
        )

    # Stage 4: Video I2V / R2V clips referencing Stage 1 anchor image IDs
    stage_2_img_ids = [j["job_id"] for j in stage_2 if j["endpoint_path"].endswith("/images/generations")]
    video_deps = list(anchor_ids) if anchor_ids else list(stage_2_img_ids[:1])
    video_job_ids: list[str] = []
    for idx, job in enumerate(video_jobs):
        jid = str(job.get("job_id") or f"VID-{idx + 1:02d}")
        video_job_ids.append(jid)
        safe_slug = re.sub(r"[^a-zA-Z0-9_\-]+", "_", jid.lower()).strip("_")
        stage_4.append(
            {
                "job_id": jid,
                "dag_stage": "stage_4_video_i2v_r2v_clips",
                "depends_on_job_ids": list(video_deps),
                "endpoint_path": f"{base}/videos/generations",
                "http_method": "POST",
                "request_body": {
                    "engine": job.get("engine"),
                    "fallback_engine": job.get("fallback_engine"),
                    "scene_id": job.get("scene_id"),
                    "job_type": job.get("job_type", "scene_generation"),
                    "prompt": job.get("prompt"),
                    "negative_prompt": job.get("negative_prompt"),
                    "start_frame_image_prompt": job.get("start_frame_image_prompt"),
                    "duration_sec": job.get("duration_sec"),
                    "fps": job.get("fps"),
                    "aspect_ratio": job.get("aspect_ratio"),
                    "resolution": job.get("resolution"),
                    "seed": job.get("seed", continuity_seed),
                    "motion_vector": job.get("motion_vector"),
                },
                "output_filename": f"video/{safe_slug}.mp4",
                "post_process_ffmpeg_cmd": None,
            }
        )

    # Stage 5: Final sidechain-ducked (-15.0 dB) -14.0 LUFS master mixdown
    master_deps = sorted(set(r128_ids + video_job_ids))
    sidechain_cmd = audio_master.get("ffmpeg_sidechain_mix_cmd") or (
        'ffmpeg -y -i "mastered/master_vo_bus_r128_14lufs.wav" -i "stems/music_bed.wav" '
        '-filter_complex "[1:a]volume=-15.0dB[bed];'
        '[bed][0:a]sidechaincompress=threshold=0.02:ratio=5.0:attack=40:release=260[ducked];'
        '[0:a][ducked]amix=inputs=2:duration=first:normalize=0,'
        'loudnorm=I=-14.0:TP=-1.5:LRA=6:print_format=summary[out]" '
        '-map "[out]" -ar 48000 -ac 2 -c:a pcm_s24le "mastered/final_mix_r128_14lufs.wav"'
    )
    stage_5.append(
        {
            "job_id": "MASTER-MIX-01",
            "dag_stage": "stage_5_master_sidechain_mixdown",
            "depends_on_job_ids": master_deps,
            "endpoint_path": f"{base}/ffmpeg/master-mix",
            "http_method": "POST",
            "request_body": {
                "target_lufs": -14.0,
                "ducking_db": (audio_master.get("loudness_normalization") or {}).get("music_ducking_db", -15.0),
                "true_peak_dbtp": (audio_master.get("loudness_normalization") or {}).get("true_peak_ceiling_dbtp", -1.5),
                "audio_inputs": list(r128_ids),
                "video_inputs": list(video_job_ids),
                "seed": continuity_seed,
            },
            "output_filename": "mastered/final_mix_r128_14lufs.wav",
            "post_process_ffmpeg_cmd": sidechain_cmd,
        }
    )

    asset_dependency_dag = {
        "stage_1_anchor_images": stage_1,
        "stage_2_scene_images_and_fish_tts": stage_2,
        "stage_3_ffmpeg_ebu_r128_loudness": stage_3,
        "stage_4_video_i2v_r2v_clips": stage_4,
        "stage_5_master_sidechain_mixdown": stage_5,
    }
    stage_counts = {k: len(v) for k, v in asset_dependency_dag.items()}

    return {
        "manifest_version": COMPILER_VERSION,
        "spec_version": SPEC_VERSION,
        "proxy_base_url": base,
        "continuity_seed": continuity_seed,
        "stage_order": list(asset_dependency_dag.keys()),
        "stage_counts": stage_counts,
        "total_dag_jobs": sum(stage_counts.values()),
        "asset_dependency_dag": asset_dependency_dag,
    }


def compile_render_jobs_from_pack(
    fields_by_id: dict[str, Any],
    routing_config: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Alias for `compile_multimodal_render_jobs` including `executable_render_dag`."""
    return compile_multimodal_render_jobs(fields_by_id, routing_config=routing_config)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Compile Enterprise Waterfall v3.2 multimodal fields into Fish Audio / Wan / HappyHorse API jobs"
    )
    parser.add_argument("--input-json", required=True, help="Pipeline output, state, or media pack JSON")
    parser.add_argument("--out-json", default=None, help="Optional output JSON file path")
    parser.add_argument("--routing-json", default=None, help="Optional override model_routing_config_v2.json")
    args = parser.parse_args(argv)

    data = json.loads(Path(args.input_json).read_text(encoding="utf-8"))
    routing = load_routing_config(args.routing_json) if args.routing_json else None
    compiled = compile_multimodal_render_jobs(data, routing_config=routing)
    rendered = json.dumps(compiled, ensure_ascii=False, indent=2)
    if args.out_json:
        Path(args.out_json).write_text(rendered + "\n", encoding="utf-8")
    else:
        print(rendered)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
