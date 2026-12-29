#!/usr/bin/env python3
"""
Enterprise Waterfall v3.2 Multimodal Production Validator (L5-901..L5-914).

Python 3.12 stdlib ONLY (xml.etree.ElementTree, re, json, pathlib). 100% subject-independent.

Validates:
  1. Hex color palette extraction from L5-901 and inheritance across L5-902..L5-906, L5-909, L5-914.
  2. Resolution floor (>= 500x500px; target >= 1024x1024px) & negative prompt presence across
     v3 image/video studio columns (L5-901..L5-909, L5-914).
  3. Multi-engine video scene continuity (L5-908 storyboard <-> L5-909 AI video prompts: scene IDs
     across `shots`/`scenes`/`scene_prompts`, monotonic timing, render clip duration bounds,
     continuity seed lock via integer `continuity_seed` or string `seed_lock`).
  4. Valid <speak>...</speak> SSML XML structure (supporting raw XML or fenced Markdown XML blocks),
     <break> density, and Fish Audio inline prosody/emotion tags on L5-910; Fish Audio TTS casting
     & reference/parameter bounds (s2.1-pro / drama-3 / qwen-audio-3.0-tts-plus / qwen3-tts-flash)
     on L5-911; -14.0 LUFS audio loudness, ducking, and true peak compliance on L5-912; and
     monotonic SRT cues / chapters / non-retired VideoObject schema on L5-913.
  5. Dynamic subject alignment against site_dna (L1-905 visual_style_seed + inferred vertical).

Public API:
  load_render_engine_profiles(path=None) -> dict
  validate_multimodal_pack(fields_by_id: dict, site_dna: dict | None = None) -> dict
"""

from __future__ import annotations

import argparse
import json
import re
import sys
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any, Iterable

VALIDATOR_VERSION = "3.2.0"

SCRIPT_DIR = Path(__file__).resolve().parent
PROJECT_ROOT = SCRIPT_DIR.parent
DEFAULT_PROFILES_PATH = (
    PROJECT_ROOT
    / "data"
    / "imports"
    / "enterprise_v2"
    / "media_voice_studio"
    / "render_engine_profiles_v2.json"
)

PALETTE_INHERITANCE_COLUMNS: tuple[str, ...] = (
    "L5-902",
    "L5-903",
    "L5-904",
    "L5-905",
    "L5-906",
    "L5-909",
    "L5-914",
)

IMAGE_AND_VIDEO_COLUMNS: tuple[str, ...] = (
    "L5-901",
    "L5-902",
    "L5-903",
    "L5-904",
    "L5-905",
    "L5-906",
    "L5-907",
    "L5-908",
    "L5-909",
    "L5-914",
)

NEGATIVE_PROMPT_REQUIRED_COLUMNS: tuple[str, ...] = (
    "L5-901",
    "L5-902",
    "L5-903",
    "L5-904",
    "L5-905",
    "L5-906",
    "L5-909",
)

ALL_STUDIO_COLUMNS: tuple[str, ...] = (
    "L5-901",
    "L5-902",
    "L5-903",
    "L5-904",
    "L5-905",
    "L5-906",
    "L5-907",
    "L5-908",
    "L5-909",
    "L5-910",
    "L5-911",
    "L5-912",
    "L5-913",
    "L5-914",
)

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

_HEX_RE = re.compile(r"(?<![0-9A-Fa-f])#([0-9A-Fa-f]{6})(?![0-9A-Fa-f])")
_DIM_STR_RE = re.compile(r"\b(\d{3,4})\s*[xX\u00d7]\s*(\d{3,4})\b")
_NEG_TOKEN_RE = re.compile(r"\b(negative|exclude|avoid|no\s+text|no\s+watermark|do\s+not)\b", re.IGNORECASE)
_LUFS_RE = re.compile(r"(-\s*\d+(?:\.\d+)?)\s*lufs\b", re.IGNORECASE)
_DUCK_CONTEXT_RE = re.compile(r"(?:duck(?:ed|ing)?|under\s+vo)[^-\n]{0,20}(-\s*\d+(?:\.\d+)?)\s*db\b", re.IGNORECASE)
_DUCK_RE = re.compile(r"(-\s*\d+(?:\.\d+)?)\s*db\b", re.IGNORECASE)
_DBTP_RE = re.compile(r"(-\s*\d+(?:\.\d+)?)\s*dbtp\b", re.IGNORECASE)
_SRT_TC_RE = re.compile(r"^(\d{2}):(\d{2}):(\d{2})[,.](\d{3})$")
_SRT_RANGE_RE = re.compile(
    r"(\d{2}:\d{2}:\d{2}[,.]\d{3})\s*-->\s*(\d{2}:\d{2}:\d{2}[,.]\d{3})"
)
_CHAPTER_TC_RE = re.compile(r"^(?:(\d{1,2}):)?(\d{1,2}):(\d{2})$")
_BREAK_TIME_RE = re.compile(r"^(\d+(?:\.\d+)?)\s*(ms|s)$", re.IGNORECASE)
_SPEAK_BLOCK_RE = re.compile(r"<speak\b[^>]*>[\s\S]*?</speak>", re.IGNORECASE)
_SEED_INT_RE = re.compile(r"\b(\d{4,10})\b")
_FISH_TAG_RE = re.compile(r"[\(\[]([a-z][a-z\s,\-]{1,36})[\)\]]")
_WORD_RE = re.compile(r"[a-zA-Z0-9]{3,}")

_RETIRED_SCHEMA_RE = re.compile(r'"@type"\s*:\s*"(?:FAQPage|HowTo)"', re.IGNORECASE)
_BANNED_AI_SLOP: tuple[str, ...] = (
    "delve into",
    "in today's fast-paced digital landscape",
    "game-changer",
    "unlock the power of",
    "tapestry",
    "nestled",
)

_STOPWORDS: frozenset[str] = frozenset(
    {
        "the", "and", "for", "with", "that", "this", "from", "into", "over", "under",
        "your", "our", "their", "have", "has", "are", "was", "were", "will", "can",
        "not", "all", "any", "but", "use", "using", "used", "only", "more", "most",
        "very", "than", "then", "also", "such", "each", "both", "every", "across",
        "aligned", "cohesive", "consistent", "editorial", "commercial", "visual",
        "language", "tailored", "palette", "contrast", "zero", "garbled", "text",
        "overlays", "wcag", "dynamic", "subject", "domain", "inferred", "site",
        "description", "authoritative", "digital", "property", "publishing", "content",
        "page", "audiences", "audience", "style", "seed", "brand", "voice", "persona",
        "production", "media", "prompt", "prompts", "pack", "assets", "asset",
        "resolution", "summary", "items", "item", "detail", "label", "index",
    }
)


# ---------------------------------------------------------------------------
# Profile loader & normalization helpers
# ---------------------------------------------------------------------------
def load_render_engine_profiles(path: Path | str | None = None) -> dict[str, Any]:
    """Load render_engine_profiles_v2.json from disk."""
    target = Path(path) if path is not None else DEFAULT_PROFILES_PATH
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


def _normalize_fields(raw: dict[str, Any]) -> tuple[dict[str, Any], dict[str, Any] | None]:
    """
    Normalize accepted input shapes into canonical `fields_by_id` (L5-901..L5-914)
    and optional extracted `site_dna`.
    """
    if not isinstance(raw, dict):
        raise ValueError("fields_by_id must be a dict")

    if isinstance(raw.get("fields"), dict):
        fields = dict(raw["fields"])
        extracted_dna = fields.get("L1-905") if isinstance(fields.get("L1-905"), dict) else None
        return fields, extracted_dna

    if isinstance(raw.get("assets"), dict):
        fields = {}
        for k, v in raw["assets"].items():
            fid = _MEDIA_PACK_ASSET_KEY_TO_FIELD.get(k, k)
            if v is not None:
                fields[fid] = v
        return fields, None

    if any(
        k in raw
        for k in (
            "image_and_illustration_pack",
            "video_storyboard_and_prompt_pack",
            "voiceover_and_audio_pack",
        )
    ):
        fields: dict[str, Any] = {}
        for section_key in (
            "image_and_illustration_pack",
            "video_storyboard_and_prompt_pack",
            "voiceover_and_audio_pack",
        ):
            sec = raw.get(section_key)
            if not isinstance(sec, dict):
                continue
            for k, v in sec.items():
                fid = _MEDIA_PACK_ASSET_KEY_TO_FIELD.get(k)
                if fid and v is not None:
                    fields[fid] = v
        return fields, None

    fields = {}
    for k, v in raw.items():
        if v is None:
            continue
        fid = _MEDIA_PACK_ASSET_KEY_TO_FIELD.get(k, k)
        fields[fid] = v
    extracted_dna = fields.get("L1-905") if isinstance(fields.get("L1-905"), dict) else None
    return fields, extracted_dna


# ---------------------------------------------------------------------------
# 1. Hex Palette Extraction & Inheritance
# ---------------------------------------------------------------------------
def extract_hex_palette(obj: Any) -> list[str]:
    """Extract unique uppercase #RRGGBB hex codes in deterministic first-seen order."""
    seen: list[str] = []
    seen_set: set[str] = set()
    for match in _HEX_RE.finditer(_to_text(obj)):
        hx = f"#{match.group(1).upper()}"
        if hx not in seen_set:
            seen_set.add(hx)
            seen.append(hx)
    return seen


def _check_hex_palette_inheritance(fields: dict[str, Any]) -> dict[str, Any]:
    l5_901 = fields.get("L5-901")
    source_palette = extract_hex_palette(l5_901) if _truthy(l5_901) else []
    source_set = set(source_palette)

    per_column: dict[str, dict[str, Any]] = {}
    inherited_columns: list[str] = []
    missing_palette_columns: list[str] = []
    conflicting_palette_columns: list[str] = []

    for fid in PALETTE_INHERITANCE_COLUMNS:
        if not _truthy(fields.get(fid)):
            continue
        col_hexes = extract_hex_palette(fields[fid])
        matched = [h for h in col_hexes if h in source_set]
        unmatched = [h for h in col_hexes if h not in source_set]
        if not source_palette:
            col_status = "no_l5_901_palette"
        elif matched:
            col_status = "inherited"
            inherited_columns.append(fid)
        elif col_hexes:
            col_status = "conflict"
            conflicting_palette_columns.append(fid)
        else:
            col_status = "missing_hex"
            missing_palette_columns.append(fid)

        per_column[fid] = {
            "hexes_found": col_hexes,
            "matched_from_l5_901": matched,
            "unmatched_hexes": unmatched,
            "status": col_status,
        }

    checked_count = len(per_column)
    inheritance_ratio = round(len(inherited_columns) / checked_count, 4) if checked_count else 0.0

    issues: list[str] = []
    warnings: list[str] = []
    if not _truthy(l5_901):
        warnings.append("L5-901 (visual_brand_art_direction) absent; palette inheritance could not be anchored.")
    elif not source_palette:
        warnings.append("L5-901 contains no explicit #RRGGBB hex palette tokens.")
    else:
        if conflicting_palette_columns:
            issues.append(
                f"Palette conflict (zero overlap with L5-901 {source_palette}) in: {conflicting_palette_columns}"
            )
        if missing_palette_columns:
            warnings.append(
                f"No #RRGGBB hex tokens declared in downstream columns: {missing_palette_columns}"
            )

    status = "FAIL" if issues else ("WARN" if warnings else "PASS")
    return {
        "status": status,
        "l5_901_palette": source_palette,
        "checked_columns": checked_count,
        "inherited_columns": inherited_columns,
        "missing_palette_columns": missing_palette_columns,
        "conflicting_palette_columns": conflicting_palette_columns,
        "inheritance_ratio": inheritance_ratio,
        "per_column": per_column,
        "issues": issues,
        "warnings": warnings,
    }


# ---------------------------------------------------------------------------
# 2. Resolution Floor (>= 500x500) & Negative Prompt Presence
# ---------------------------------------------------------------------------
def _extract_dimensions(obj: Any) -> list[tuple[int, int]]:
    pairs: list[tuple[int, int]] = []

    def walk(node: Any) -> None:
        if isinstance(node, dict):
            for wk, hk in (("width_px", "height_px"), ("width", "height")):
                w, h = node.get(wk), node.get(hk)
                if (
                    isinstance(w, (int, float))
                    and isinstance(h, (int, float))
                    and not isinstance(w, bool)
                    and not isinstance(h, bool)
                ):
                    pairs.append((int(w), int(h)))
            for k, v in node.items():
                if k in ("min_floor_px", "floor_px", "base_pixel_floor"):
                    continue
                walk(v)
        elif isinstance(node, list):
            for el in node:
                walk(el)
        elif isinstance(node, str):
            for m in _DIM_STR_RE.finditer(node):
                w, h = int(m.group(1)), int(m.group(2))
                if w >= 100 and h >= 100:
                    pairs.append((w, h))

    walk(obj)
    return pairs


def _has_negative_prompt(obj: Any) -> bool:
    if isinstance(obj, dict):
        for k, v in obj.items():
            kl = k.lower()
            if kl in ("negative_prompt", "global_negative_constraints", "negative_constraints"):
                if isinstance(v, str) and len(v.strip()) >= 8:
                    return True
                if isinstance(v, list) and any(isinstance(x, str) and x.strip() for x in v):
                    return True
        if any(_has_negative_prompt(v) for v in obj.values()):
            return True
    elif isinstance(obj, list):
        if any(_has_negative_prompt(el) for el in obj):
            return True
    return bool(_NEG_TOKEN_RE.search(_to_text(obj)))


def _check_resolution_and_negatives(
    fields: dict[str, Any], floor_px: int = 500, target_px: int = 1024
) -> dict[str, Any]:
    checked_columns: list[str] = []
    below_floor: list[dict[str, Any]] = []
    below_target: list[dict[str, Any]] = []
    total_dims = 0
    missing_negative_columns: list[str] = []
    per_column: dict[str, dict[str, Any]] = {}
    target_area = target_px * target_px

    for fid in IMAGE_AND_VIDEO_COLUMNS:
        if not _truthy(fields.get(fid)):
            continue
        checked_columns.append(fid)
        val = fields[fid]
        dims = _extract_dimensions(val)
        total_dims += len(dims)
        col_below_floor = [[w, h] for w, h in dims if w < floor_px or h < floor_px]
        col_below_target = [
            [w, h]
            for w, h in dims
            if w >= floor_px and h >= floor_px and (max(w, h) < target_px or (w * h) < target_area)
        ]
        for w, h in col_below_floor:
            below_floor.append({"field_id": fid, "width": w, "height": h})
        for w, h in col_below_target:
            below_target.append({"field_id": fid, "width": w, "height": h})

        has_neg = _has_negative_prompt(val)
        if fid in NEGATIVE_PROMPT_REQUIRED_COLUMNS and not has_neg:
            missing_negative_columns.append(fid)

        per_column[fid] = {
            "dimensions_checked": len(dims),
            "below_500_floor": col_below_floor,
            "below_1024_target": col_below_target,
            "has_negative_prompt": has_neg,
        }

    hard_fails: list[str] = []
    warnings: list[str] = []
    if below_floor:
        hard_fails.append(f"VAL_IMAGE_500_FLOOR violation: dimensions below {floor_px}x{floor_px}: {below_floor}")
    if missing_negative_columns:
        hard_fails.append(f"HF_IMAGE_NEGATIVE_PROMPT violation: missing negative prompts in {missing_negative_columns}")
    if not total_dims and checked_columns:
        warnings.append("No explicit pixel dimensions (width/height or WxH) declared in inspected visual columns.")
    if below_target:
        warnings.append(
            f"{len(below_target)} asset spec(s) pass {floor_px}px floor but sit below {target_px}px HD target."
        )

    status = "FAIL" if hard_fails else ("WARN" if warnings else "PASS")
    return {
        "status": status,
        "floor_px": floor_px,
        "target_min_side_px": target_px,
        "columns_checked": checked_columns,
        "total_dimension_specs_checked": total_dims,
        "below_500_floor": below_floor,
        "below_1024_target_count": len(below_target),
        "missing_negative_prompt_columns": missing_negative_columns,
        "per_column": per_column,
        "hard_fails": hard_fails,
        "warnings": warnings,
    }


# ---------------------------------------------------------------------------
# 3. Video Scene Continuity (L5-908 <-> L5-909)
# ---------------------------------------------------------------------------
def _extract_scene_list(payload: Any) -> list[dict[str, Any]]:
    if isinstance(payload, list):
        return [x for x in payload if isinstance(x, dict)]
    if isinstance(payload, dict):
        for key in ("scene_prompts", "scene_storyboard", "scenes", "shots", "items"):
            val = payload.get(key)
            if isinstance(val, list):
                return [x for x in val if isinstance(x, dict)]
        # Also unwrap nested storyboard / prompt wrappers if present
        for wrap_key in ("storyboard", "video_storyboard", "ai_video_prompts"):
            inner = payload.get(wrap_key)
            if isinstance(inner, dict):
                found = _extract_scene_list(inner)
                if found:
                    return found
    return []


def _scene_id_of(item: dict[str, Any], idx: int) -> str:
    for k in ("scene_id", "id", "shot_id"):
        v = item.get(k)
        if isinstance(v, str) and v.strip():
            return v.strip()
    slot = item.get("slot")
    if isinstance(slot, str):
        m = re.search(r"(\d+)$", slot)
        if m:
            return f"ASSET-{int(m.group(1)):02d}"
    return f"IDX-{idx + 1:02d}"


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


def _check_video_scene_continuity(
    fields: dict[str, Any], allowed_durations: Iterable[int] = (4, 8, 12)
) -> dict[str, Any]:
    l5_908 = fields.get("L5-908")
    l5_909 = fields.get("L5-909")
    allowed_set = set(allowed_durations)
    max_allowed_dur = max(allowed_set) if allowed_set else 12

    if not _truthy(l5_908) and not _truthy(l5_909):
        return {
            "status": "WARN",
            "storyboard_scenes": 0,
            "ai_prompt_scenes": 0,
            "missing_in_l5_909": [],
            "extra_in_l5_909": [],
            "timing_errors": [],
            "invalid_durations": [],
            "edit_cut_durations_mapped": [],
            "continuity_seeds": [],
            "seed_locked": False,
            "hard_fails": [],
            "warnings": ["L5-908 and L5-909 absent; video continuity skipped."],
        }

    story_scenes = _extract_scene_list(l5_908)
    prompt_scenes = _extract_scene_list(l5_909)

    story_ids = [_scene_id_of(s, i) for i, s in enumerate(story_scenes)]
    prompt_ids = [_scene_id_of(s, i) for i, s in enumerate(prompt_scenes)]

    story_set = set(story_ids)
    prompt_set = set(prompt_ids)
    missing_in_909 = [sid for sid in story_ids if sid not in prompt_set]
    extra_in_909 = [sid for sid in prompt_ids if sid not in story_set]

    timing_errors: list[str] = []
    prev_end: float | None = None
    for i, sc in enumerate(story_scenes):
        sid = story_ids[i]
        st, en = sc.get("start_sec"), sc.get("end_sec")
        if isinstance(st, (int, float)) and isinstance(en, (int, float)):
            if en <= st:
                timing_errors.append(f"{sid}: end_sec ({en}) <= start_sec ({st})")
            if prev_end is not None and st < prev_end - 0.05:
                timing_errors.append(f"{sid}: overlaps previous scene (start_sec={st} < prev_end={prev_end})")
            dur = sc.get("duration_sec")
            if isinstance(dur, (int, float)) and abs((en - st) - dur) > 0.1:
                timing_errors.append(f"{sid}: duration_sec ({dur}) != end_sec - start_sec ({en - st})")
            prev_end = float(en)

    invalid_durations: list[dict[str, Any]] = []
    edit_cut_durations: list[dict[str, Any]] = []
    seeds: list[int] = []
    if isinstance(l5_909, dict):
        for parent_key in ("global_continuity_bible", "global_render_policy"):
            gcb = l5_909.get(parent_key)
            if isinstance(gcb, dict):
                s_val = _extract_seed_int(gcb)
                if s_val is not None:
                    seeds.append(s_val)

    for i, sc in enumerate(prompt_scenes):
        sid = prompt_ids[i]
        dur = sc.get("duration_sec")
        if isinstance(dur, (int, float)) and not isinstance(dur, bool):
            fdur = float(dur)
            if fdur <= 0.0 or fdur > float(max_allowed_dur):
                invalid_durations.append({"scene_id": sid, "duration_sec": dur})
            elif fdur not in allowed_set:
                # Valid editorial trim duration (2.0..12.0s) rendered inside next 4/8/12s clip bucket
                bucket = next((b for b in sorted(allowed_set) if b >= fdur), max_allowed_dur)
                edit_cut_durations.append(
                    {"scene_id": sid, "edit_duration_sec": fdur, "render_clip_bucket_sec": bucket}
                )
        s_val = _extract_seed_int(sc)
        if s_val is not None:
            seeds.append(s_val)

    unique_seeds = sorted(set(seeds))
    seed_locked = len(unique_seeds) == 1

    hard_fails: list[str] = []
    warnings: list[str] = []
    if not _truthy(l5_908) or not _truthy(l5_909):
        warnings.append("Only one of L5-908 / L5-909 present; full scene handoff could not be cross-checked.")
    if missing_in_909:
        # Allow a single non-AI static end-card shot if the remaining >=80% of storyboard shots match
        non_endcard_missing = [sid for sid in missing_in_909 if "end" not in sid.lower()]
        if non_endcard_missing and len(story_set & prompt_set) < max(1, int(len(story_set) * 0.8)):
            hard_fails.append(f"L5-908 scenes missing from L5-909 AI video prompts: {missing_in_909}")
        else:
            warnings.append(f"L5-908 trailing/static shot(s) omitted from AI video prompts: {missing_in_909}")
    if extra_in_909:
        warnings.append(f"L5-909 contains scenes not present in L5-908 storyboard: {extra_in_909}")
    if timing_errors:
        hard_fails.append(f"Storyboard timing continuity errors: {timing_errors}")
    if invalid_durations:
        hard_fails.append(f"AI video clip duration outside (0..{max_allowed_dur}]s: {invalid_durations}")
    if edit_cut_durations:
        warnings.append(
            f"{len(edit_cut_durations)} scene(s) use editorial trim durations mapped to {sorted(allowed_set)}s render buckets."
        )
    if len(unique_seeds) > 1:
        warnings.append(f"Multiple continuity_seed values found across L5-909 scenes: {unique_seeds}")
    elif not unique_seeds and prompt_scenes:
        warnings.append("No explicit integer continuity_seed or seed_lock found in L5-909 AI video prompts.")

    status = "FAIL" if hard_fails else ("WARN" if warnings else "PASS")
    return {
        "status": status,
        "storyboard_scenes": len(story_scenes),
        "ai_prompt_scenes": len(prompt_scenes),
        "storyboard_scene_ids": story_ids,
        "ai_prompt_scene_ids": prompt_ids,
        "missing_in_l5_909": missing_in_909,
        "extra_in_l5_909": extra_in_909,
        "timing_errors": timing_errors,
        "invalid_durations": invalid_durations,
        "edit_cut_durations_mapped": edit_cut_durations,
        "continuity_seeds": unique_seeds,
        "seed_locked": seed_locked,
        "hard_fails": hard_fails,
        "warnings": warnings,
    }


# ---------------------------------------------------------------------------
# 4. SSML + Fish Audio Prosody (L5-910), Fish Audio Casting (L5-911),
#    -14 LUFS Mix (L5-912), SRT/Chapters (L5-913)
# ---------------------------------------------------------------------------
def _extract_ssml_string(l5_910: Any) -> str:
    raw = ""
    if isinstance(l5_910, str):
        raw = l5_910.strip()
    elif isinstance(l5_910, dict):
        for key in ("full_ssml_document", "ssml", "ssml_text", "script"):
            v = l5_910.get(key)
            if isinstance(v, str) and v.strip():
                raw = v.strip()
                break
    if not raw:
        return ""
    # Extract embedded <speak ...>...</speak> block if wrapped in Markdown notes or ```xml fences
    m = _SPEAK_BLOCK_RE.search(raw)
    if m:
        return m.group(0).strip()
    return raw


def validate_ssml_xml(
    ssml_text: str,
    max_single_break_ms: int = 1500,
    supported_fish_tags: Iterable[str] | None = None,
) -> dict[str, Any]:
    """
    Validate <speak>...</speak> XML well-formedness (extracting embedded <speak> blocks
    when wrapped in Markdown fences), <break> count/density, and Fish Audio inline
    prosody/emotion tags (e.g. (confident), (warm), [calm], (pause)).
    """
    allowed_fish_set = {
        t.lower()
        for t in (
            supported_fish_tags
            or (
                "calm", "confident", "empathetic", "serious", "warm", "curious",
                "urgent", "authoritative", "soft tone", "emphatic", "pause",
                "short pause", "long pause", "whisper", "excited", "matter-of-fact",
            )
        )
    }

    extracted = _extract_ssml_string(ssml_text)
    if not extracted:
        return {
            "status": "WARN",
            "present": False,
            "xml_well_formed": False,
            "root_tag": None,
            "break_count": 0,
            "fish_audio_prosody_tags": [],
            "word_count": 0,
            "break_density_per_100_words": 0.0,
            "invalid_break_attrs": [],
            "xml_error": "empty SSML",
            "hard_fails": [],
            "warnings": ["L5-910 voiceover SSML script absent."],
        }

    xml_well_formed = False
    root_tag: str | None = None
    xml_error = ""
    break_count = 0
    invalid_break_attrs: list[str] = []
    spoken_text = ""

    try:
        root = ET.fromstring(extracted)
        xml_well_formed = True
        root_tag = root.tag.split("}")[-1].lower()
        for elem in root.iter():
            tag = elem.tag.split("}")[-1].lower()
            if tag == "break":
                break_count += 1
                t_attr = elem.attrib.get("time")
                if t_attr is not None:
                    m = _BREAK_TIME_RE.match(t_attr.strip())
                    if not m:
                        invalid_break_attrs.append(t_attr)
                    else:
                        val = float(m.group(1))
                        ms = val * 1000.0 if m.group(2).lower() == "s" else val
                        if ms <= 0 or ms > max_single_break_ms:
                            invalid_break_attrs.append(t_attr)
        spoken_text = " ".join(t.strip() for t in root.itertext() if t and t.strip())
    except ET.ParseError as exc:
        xml_error = str(exc)
        break_count = len(re.findall(r"<break\b", extracted, flags=re.IGNORECASE))
        spoken_text = re.sub(r"<[^>]+>", " ", extracted)

    fish_tags_found: list[str] = []
    for m in _FISH_TAG_RE.finditer(spoken_text):
        chunk = m.group(1).strip().lower()
        for part in [p.strip() for p in chunk.split(",")]:
            if part in allowed_fish_set:
                fish_tags_found.append(part)
    pause_like_fish_tags = sum(1 for t in fish_tags_found if "pause" in t)

    words = re.findall(r"[A-Za-z0-9'-]+", spoken_text)
    word_count = len(words)
    effective_breaks = break_count + pause_like_fish_tags
    density = round((effective_breaks / word_count) * 100.0, 2) if word_count else 0.0

    hard_fails: list[str] = []
    warnings: list[str] = []
    if not xml_well_formed:
        hard_fails.append(f"L5-910 SSML XML parse error: {xml_error}")
    elif root_tag != "speak":
        hard_fails.append(f"L5-910 SSML root tag must be <speak>, got <{root_tag}>")

    if effective_breaks < 1:
        hard_fails.append(
            "L5-910 voiceover script missing required <break> or Fish Audio (pause) markers (VAL_SSML_VOICE_READY)."
        )
    elif word_count >= 40 and density < 1.0:
        warnings.append(f"L5-910 pause density ({density}/100w) is below recommended 1.0/100w pacing floor.")
    elif density > 20.0:
        warnings.append(f"L5-910 pause density ({density}/100w) is unusually high (>20/100w); may sound choppy.")

    if invalid_break_attrs:
        warnings.append(f"L5-910 <break> time attributes outside 1..{max_single_break_ms}ms: {invalid_break_attrs}")

    status = "FAIL" if hard_fails else ("WARN" if warnings else "PASS")
    return {
        "status": status,
        "present": True,
        "xml_well_formed": xml_well_formed,
        "root_tag": root_tag,
        "break_count": break_count,
        "fish_audio_prosody_tags": fish_tags_found,
        "word_count": word_count,
        "break_density_per_100_words": density,
        "invalid_break_attrs": invalid_break_attrs,
        "xml_error": xml_error,
        "hard_fails": hard_fails,
        "warnings": warnings,
    }


def _check_voice_casting_tts(fields: dict[str, Any], profiles: dict[str, Any]) -> dict[str, Any]:
    """Validate L5-911 Fish Audio / tts_tier voice casting, reference_id, and prosody bounds."""
    l5_911 = fields.get("L5-911")
    if not _truthy(l5_911):
        return {
            "status": "WARN",
            "present": False,
            "detected_engines": [],
            "fish_audio_engine_matched": False,
            "reference_ids": [],
            "parameter_errors": [],
            "hard_fails": [],
            "warnings": ["L5-911 voice_casting_and_prosody_profile absent."],
        }

    engines_cfg = profiles.get("engines", {})
    valid_tts_aliases: dict[str, str] = {}
    fish_engines: set[str] = set()
    for eid, ec in engines_cfg.items():
        if ec.get("modality") != "audio":
            continue
        valid_tts_aliases[eid.lower()] = eid
        for alias in ec.get("engine_aliases", []):
            valid_tts_aliases[str(alias).lower()] = eid
        if ec.get("provider") == "fish_audio":
            fish_engines.add(eid)

    fish_std = profiles.get("global_standards", {}).get("fish_audio_prosody_standards", {})
    ref_pattern = re.compile(fish_std.get("reference_id_pattern", r"^[a-zA-Z0-9_\-]{4,128}$"))
    bounds = fish_std.get("parameter_bounds", {})

    detected_raw: list[str] = []
    reference_ids: list[str] = []
    parameter_errors: list[str] = []

    def walk(node: Any) -> None:
        if isinstance(node, dict):
            for k in ("provider_model_id", "model_id", "render_engine", "engine_id", "tts_engine", "primary_voice_model"):
                v = node.get(k)
                if isinstance(v, str) and v.strip():
                    detected_raw.append(v.strip())
            # Also detect canonical Fish Audio key wrappers (e.g. primary_engine_s2_1_pro / fallback_engine_drama_3)
            for k in node:
                kl = k.lower()
                if "s2_1_pro" in kl or "s2.1-pro" in kl:
                    detected_raw.append("s2.1-pro")
                elif "drama_3" in kl or "drama-3" in kl:
                    detected_raw.append("drama-3")
            for rk in ("reference_id", "voice_reference_id", "fish_reference_id"):
                rv = node.get(rk)
                if isinstance(rv, str) and rv.strip():
                    reference_ids.append(rv.strip())
                    if not ref_pattern.match(rv.strip()):
                        parameter_errors.append(f"Invalid Fish Audio {rk}: {rv!r}")
            for pk, bkey in (
                ("temperature", "temperature"),
                ("top_p", "top_p"),
                ("repetition_penalty", "repetition_penalty"),
                ("speed", "speed"),
                ("volume", "volume_db"),
                ("volume_db", "volume_db"),
                ("chunk_length", "chunk_length"),
            ):
                pv = node.get(pk)
                if isinstance(pv, (int, float)) and not isinstance(pv, bool) and bkey in bounds:
                    lo, hi = float(bounds[bkey][0]), float(bounds[bkey][1])
                    if not (lo <= float(pv) <= hi):
                        parameter_errors.append(f"L5-911 {pk}={pv} outside Fish Audio bounds [{lo}, {hi}]")
            for v in node.values():
                walk(v)
        elif isinstance(node, list):
            for el in node:
                walk(el)

    walk(l5_911)

    if not detected_raw:
        raw_lower = _to_text(l5_911).lower()
        for alias_lc in valid_tts_aliases:
            if alias_lc in raw_lower:
                detected_raw.append(alias_lc)

    resolved: list[str] = []
    unregistered: list[str] = []
    for eng in dict.fromkeys(detected_raw):
        canon = valid_tts_aliases.get(eng.lower())
        if canon:
            if canon not in resolved:
                resolved.append(canon)
        else:
            unregistered.append(eng)

    fish_matched = any(e in fish_engines for e in resolved)

    hard_fails: list[str] = []
    warnings: list[str] = []
    if parameter_errors:
        hard_fails.extend(parameter_errors)
    if unregistered:
        warnings.append(
            f"L5-911 references TTS engine(s) outside active v3 tts_tier profiles ({sorted(valid_tts_aliases.values())}): {unregistered}"
        )

    status = "FAIL" if hard_fails else ("WARN" if warnings else "PASS")
    return {
        "status": status,
        "present": True,
        "detected_engines": resolved,
        "unregistered_engines": unregistered,
        "fish_audio_engine_matched": fish_matched,
        "reference_ids": sorted(set(reference_ids)),
        "parameter_errors": parameter_errors,
        "hard_fails": hard_fails,
        "warnings": warnings,
    }


def _check_audio_loudness_lufs(fields: dict[str, Any]) -> dict[str, Any]:
    l5_912 = fields.get("L5-912")
    l5_910 = fields.get("L5-910")
    if not _truthy(l5_912):
        return {
            "status": "WARN",
            "present": False,
            "detected_lufs": None,
            "lufs_compliant": False,
            "ducking_db": None,
            "ducking_compliant": None,
            "true_peak_dbtp": None,
            "hard_fails": [],
            "warnings": ["L5-912 audio_sound_design_and_music_spec absent."],
        }

    detected_lufs: float | None = None
    ducking_db: float | None = None
    true_peak_dbtp: float | None = None

    if isinstance(l5_912, dict):
        mix = l5_912.get("mixing_and_loudness_spec")
        if isinstance(mix, dict):
            if isinstance(mix.get("integrated_loudness_target_lufs"), (int, float)):
                detected_lufs = float(mix["integrated_loudness_target_lufs"])
            if isinstance(mix.get("music_ducking_db"), (int, float)):
                ducking_db = float(mix["music_ducking_db"])
            if isinstance(mix.get("true_peak_ceiling_dbtp"), (int, float)):
                true_peak_dbtp = float(mix["true_peak_ceiling_dbtp"])
        if detected_lufs is None and isinstance(l5_912.get("integrated_loudness_target_lufs"), (int, float)):
            detected_lufs = float(l5_912["integrated_loudness_target_lufs"])
        if detected_lufs is None and isinstance(l5_912.get("loudness_target_lufs"), (int, float)):
            detected_lufs = float(l5_912["loudness_target_lufs"])
        if ducking_db is None and isinstance(l5_912.get("music_ducking_db"), (int, float)):
            ducking_db = float(l5_912["music_ducking_db"])
        if ducking_db is None and isinstance(l5_912.get("ducking_db"), (int, float)):
            ducking_db = float(l5_912["ducking_db"])

    raw_912 = _to_text(l5_912)
    combined_text = raw_912 + " " + _to_text(l5_910)
    if detected_lufs is None:
        m = _LUFS_RE.search(combined_text)
        if m:
            detected_lufs = float(m.group(1).replace(" ", ""))
    if ducking_db is None:
        m_ctx = _DUCK_CONTEXT_RE.search(raw_912)
        if m_ctx:
            ducking_db = float(m_ctx.group(1).replace(" ", ""))
        else:
            m2 = _DUCK_RE.search(raw_912)
            if m2:
                val = float(m2.group(1).replace(" ", ""))
                if -24.0 <= val <= -6.0:
                    ducking_db = val
    if true_peak_dbtp is None:
        mp = _DBTP_RE.search(raw_912)
        if mp:
            true_peak_dbtp = float(mp.group(1).replace(" ", ""))

    lufs_compliant = detected_lufs is not None and (-14.5 <= detected_lufs <= -13.5)
    ducking_compliant: bool | None = (
        (-18.0 <= ducking_db <= -12.0) if ducking_db is not None else None
    )

    hard_fails: list[str] = []
    warnings: list[str] = []
    if detected_lufs is None:
        warnings.append("L5-912 does not explicitly declare -14.0 LUFS target loudness.")
    elif not lufs_compliant:
        hard_fails.append(f"L5-912 loudness target {detected_lufs} LUFS is outside -14.0 LUFS (+/-0.5 LU) spec.")

    if ducking_db is not None and not ducking_compliant:
        hard_fails.append(f"L5-912 music ducking {ducking_db} dB is outside [-18.0, -12.0] dB range.")
    if true_peak_dbtp is not None and true_peak_dbtp > -1.0:
        hard_fails.append(f"L5-912 true peak ceiling {true_peak_dbtp} dBTP exceeds -1.0 dBTP limit.")

    status = "FAIL" if hard_fails else ("WARN" if warnings else "PASS")
    return {
        "status": status,
        "present": True,
        "detected_lufs": detected_lufs,
        "lufs_compliant": lufs_compliant,
        "ducking_db": ducking_db,
        "ducking_compliant": ducking_compliant,
        "true_peak_dbtp": true_peak_dbtp,
        "hard_fails": hard_fails,
        "warnings": warnings,
    }


def _parse_srt_ms(tc: str) -> int | None:
    m = _SRT_TC_RE.match(tc.strip())
    if not m:
        return None
    hh, mm, ss, ms = int(m.group(1)), int(m.group(2)), int(m.group(3)), int(m.group(4))
    return ((hh * 3600) + (mm * 60) + ss) * 1000 + ms


def _parse_chapter_sec(tc: str) -> int | None:
    m = _CHAPTER_TC_RE.match(tc.strip())
    if not m:
        return None
    hh = int(m.group(1)) if m.group(1) else 0
    mm, ss = int(m.group(2)), int(m.group(3))
    return hh * 3600 + mm * 60 + ss


def _extract_raw_srt_cues(raw_srt: str) -> list[dict[str, str]]:
    cues: list[dict[str, str]] = []
    for idx, m in enumerate(_SRT_RANGE_RE.finditer(raw_srt), start=1):
        cues.append({"index": str(idx), "start_tc": m.group(1), "end_tc": m.group(2)})
    return cues


def validate_srt_and_chapters(payload: Any) -> dict[str, Any]:
    """
    Validate monotonic SRT cue timecodes (structured `srt_cues`/`srt_captions` or raw SRT),
    monotonic chapters (`start_sec`/`start_tc`/`time`), and non-retired VideoObject schema.
    """
    if not _truthy(payload):
        return {
            "status": "WARN",
            "present": False,
            "srt_cue_count": 0,
            "chapter_count": 0,
            "srt_monotonic": None,
            "chapters_monotonic": None,
            "video_object_present": False,
            "retired_schema_found": False,
            "hard_fails": [],
            "warnings": ["L5-913 video_captions_srt_and_chapters absent."],
        }

    srt_errors: list[str] = []
    chapter_errors: list[str] = []
    srt_cues: list[dict[str, Any]] = []
    chapters: list[dict[str, Any]] = []
    video_object_present = False

    if isinstance(payload, str):
        srt_cues = _extract_raw_srt_cues(payload)
    elif isinstance(payload, dict):
        raw_cues = payload.get("srt_cues") or payload.get("srt_captions") or payload.get("captions") or []
        if isinstance(raw_cues, list):
            srt_cues = [c for c in raw_cues if isinstance(c, dict)]
        elif isinstance(raw_cues, str) and raw_cues.strip():
            srt_cues = _extract_raw_srt_cues(raw_cues)
        if not srt_cues:
            for srt_key in ("srt", "srt_text", "vtt", "vtt_captions", "raw_srt"):
                val = payload.get(srt_key)
                if isinstance(val, str) and val.strip():
                    srt_cues = _extract_raw_srt_cues(val)
                    if srt_cues:
                        break
        raw_ch = payload.get("youtube_chapters") or payload.get("chapters") or []
        if isinstance(raw_ch, list):
            chapters = [c for c in raw_ch if isinstance(c, dict)]
        vo = (
            payload.get("video_object_json_ld")
            or payload.get("video_object_jsonld")
            or payload.get("videoobject_jsonld")
            or payload.get("video_object")
        )
        if isinstance(vo, dict) and vo.get("@type") == "VideoObject":
            video_object_present = True

    prev_start_ms: int | None = None
    prev_end_ms: int | None = None
    for idx, cue in enumerate(srt_cues, start=1):
        st_raw = str(cue.get("start_tc") or cue.get("start") or "")
        en_raw = str(cue.get("end_tc") or cue.get("end") or "")
        st_ms = _parse_srt_ms(st_raw)
        en_ms = _parse_srt_ms(en_raw)
        if st_ms is None or en_ms is None:
            srt_errors.append(f"cue #{idx}: invalid SRT timecode ({st_raw!r} -> {en_raw!r})")
            continue
        if en_ms <= st_ms:
            srt_errors.append(f"cue #{idx}: end_tc ({en_raw}) <= start_tc ({st_raw})")
        if prev_start_ms is not None and st_ms < prev_start_ms:
            srt_errors.append(f"cue #{idx}: non-monotonic start_tc ({st_raw} < previous start)")
        if prev_end_ms is not None and st_ms < prev_end_ms:
            srt_errors.append(f"cue #{idx}: overlaps previous cue end ({st_raw})")
        prev_start_ms = st_ms
        prev_end_ms = en_ms

    prev_ch_sec: int | None = None
    for idx, ch in enumerate(chapters, start=1):
        sec: int | None = None
        if isinstance(ch.get("start_sec"), (int, float)) and not isinstance(ch.get("start_sec"), bool):
            sec = int(ch["start_sec"])
        else:
            for tkey in ("start_tc", "time", "timestamp", "start"):
                tv = ch.get(tkey)
                if isinstance(tv, str) and tv.strip():
                    sec = _parse_chapter_sec(tv)
                    if sec is not None:
                        break
        if sec is None or sec < 0:
            chapter_errors.append(f"chapter #{idx}: missing or invalid start timestamp")
            continue
        if idx == 1 and sec != 0:
            chapter_errors.append(f"chapter #1 must start at 00:00 (0s), got {sec}s")
        if prev_ch_sec is not None and sec <= prev_ch_sec:
            chapter_errors.append(f"chapter #{idx}: non-monotonic start_sec ({sec} <= {prev_ch_sec})")
        prev_ch_sec = sec

    raw_text = _to_text(payload)
    retired_found = bool(_RETIRED_SCHEMA_RE.search(raw_text))

    hard_fails: list[str] = []
    warnings: list[str] = []
    if srt_errors:
        hard_fails.append(f"L5-913 SRT timecode errors: {srt_errors}")
    if chapter_errors:
        hard_fails.append(f"L5-913 chapter timestamp errors: {chapter_errors}")
    if retired_found:
        hard_fails.append("L5-913 contains retired FAQPage/HowTo schema markup (HF_NO_RETIRED_SCHEMA).")
    if not srt_cues:
        warnings.append("L5-913 contains no structured srt_cues array or SRT timecode blocks.")
    if not chapters:
        warnings.append("L5-913 contains no structured youtube_chapters array.")

    status = "FAIL" if hard_fails else ("WARN" if warnings else "PASS")
    return {
        "status": status,
        "present": True,
        "srt_cue_count": len(srt_cues),
        "chapter_count": len(chapters),
        "srt_monotonic": (not srt_errors) if srt_cues else None,
        "chapters_monotonic": (not chapter_errors) if chapters else None,
        "video_object_present": video_object_present,
        "retired_schema_found": retired_found,
        "hard_fails": hard_fails,
        "warnings": warnings,
    }


# ---------------------------------------------------------------------------
# 5. Site-DNA Subject Alignment (L1-905 visual_style_seed + vertical)
# ---------------------------------------------------------------------------
def _meaningful_tokens(text: str) -> set[str]:
    return {
        tok.lower()
        for tok in _WORD_RE.findall(text)
        if tok.lower() not in _STOPWORDS and not tok.isdigit()
    }


def _check_site_dna_alignment(fields: dict[str, Any], site_dna: dict[str, Any] | None) -> dict[str, Any]:
    if not isinstance(site_dna, dict) or not site_dna:
        return {
            "status": "WARN",
            "site_dna_provided": False,
            "visual_style_seed_present": False,
            "matched_tokens": [],
            "expected_token_count": 0,
            "alignment_score": None,
            "ai_slop_hits": [],
            "hard_fails": [],
            "warnings": ["site_dna (L1-905) not provided; subject alignment check skipped."],
        }

    visual_seed = _to_text(site_dna.get("visual_style_seed")).strip()
    vertical = _to_text(site_dna.get("inferred_subject_vertical")).strip()
    directive = _to_text(site_dna.get("adapted_system_directive")).strip()
    seed_tokens = _meaningful_tokens(f"{visual_seed} {vertical}")
    if not seed_tokens:
        seed_tokens = _meaningful_tokens(directive)

    media_corpus_parts = [_to_text(fields.get(fid)) for fid in ALL_STUDIO_COLUMNS if _truthy(fields.get(fid))]
    media_corpus = " ".join(media_corpus_parts)
    media_tokens = _meaningful_tokens(media_corpus)

    matched = sorted(seed_tokens & media_tokens)
    alignment_score = round(len(matched) / len(seed_tokens), 4) if seed_tokens else 1.0

    lower_corpus = media_corpus.lower()
    ai_slop_hits = [phrase for phrase in _BANNED_AI_SLOP if phrase in lower_corpus]

    hard_fails: list[str] = []
    warnings: list[str] = []
    if ai_slop_hits:
        hard_fails.append(f"HF_ANTI_AI_SLOP violation in multimodal studio copy: {ai_slop_hits}")
    if not visual_seed:
        warnings.append("site_dna is missing L1-905 visual_style_seed.")
    if seed_tokens and len(matched) == 0 and media_corpus_parts:
        hard_fails.append(
            "Zero domain/subject token overlap between site_dna (L1-905 visual_style_seed) and L5-901..L5-914 outputs."
        )
    elif seed_tokens and alignment_score < 0.25 and media_corpus_parts:
        warnings.append(
            f"Low site_dna visual_style_seed alignment ({alignment_score:.2f}); verify L5-901..L5-914 match row subject."
        )

    status = "FAIL" if hard_fails else ("WARN" if warnings else "PASS")
    return {
        "status": status,
        "site_dna_provided": True,
        "visual_style_seed_present": bool(visual_seed),
        "matched_tokens": matched[:25],
        "expected_token_count": len(seed_tokens),
        "alignment_score": alignment_score,
        "ai_slop_hits": ai_slop_hits,
        "hard_fails": hard_fails,
        "warnings": warnings,
    }


# ---------------------------------------------------------------------------
# Public Entry Point
# ---------------------------------------------------------------------------
def validate_multimodal_pack(
    fields_by_id: dict[str, Any],
    site_dna: dict[str, Any] | None = None,
    profiles_path: Path | str | None = None,
) -> dict[str, Any]:
    """
    Validate an Enterprise Waterfall v3.2 multimodal pack (L5-901..L5-914)
    against render_engine_profiles_v2.json and optional L1-905 site_dna.
    """
    profiles = load_render_engine_profiles(profiles_path)
    fields, extracted_dna = _normalize_fields(fields_by_id)
    effective_dna = site_dna if isinstance(site_dna, dict) else extracted_dna

    gstd = profiles.get("global_standards", {})
    img_std = gstd.get("image_resolution", {})
    vid_std = gstd.get("video_continuity", {})
    ssml_std = gstd.get("ssml_prosody_standards", {})
    fish_std = gstd.get("fish_audio_prosody_standards", {})

    floor_px = int(img_std.get("floor_px", 500))
    target_px = int(img_std.get("target_min_side_px", 1024))
    allowed_durations = tuple(vid_std.get("allowed_clip_durations_sec", [4, 8, 12]))
    max_break_ms = int(ssml_std.get("max_single_break_ms", 1500))
    supported_fish_tags = fish_std.get("supported_inline_tags")

    palette_check = _check_hex_palette_inheritance(fields)
    res_neg_check = _check_resolution_and_negatives(fields, floor_px=floor_px, target_px=target_px)
    video_check = _check_video_scene_continuity(fields, allowed_durations=allowed_durations)
    ssml_check = validate_ssml_xml(
        _extract_ssml_string(fields.get("L5-910")),
        max_single_break_ms=max_break_ms,
        supported_fish_tags=supported_fish_tags,
    )
    voice_casting_check = _check_voice_casting_tts(fields, profiles)
    lufs_check = _check_audio_loudness_lufs(fields)
    srt_check = validate_srt_and_chapters(fields.get("L5-913"))
    dna_check = _check_site_dna_alignment(fields, effective_dna)

    checks = {
        "hex_palette_inheritance": palette_check,
        "resolution_and_negative_prompts": res_neg_check,
        "video_scene_continuity": video_check,
        "ssml_voiceover": ssml_check,
        "voice_casting_tts": voice_casting_check,
        "audio_loudness_lufs": lufs_check,
        "srt_and_chapters": srt_check,
        "site_dna_alignment": dna_check,
    }

    hard_fails: list[str] = []
    warnings: list[str] = []
    for chk in checks.values():
        hard_fails.extend(chk.get("hard_fails", []))
        hard_fails.extend(chk.get("issues", []))
        warnings.extend(chk.get("warnings", []))

    score_map = {"PASS": 1.0, "WARN": 0.75, "FAIL": 0.0}
    overall_score = round(
        sum(score_map.get(chk["status"], 0.0) for chk in checks.values()) / len(checks),
        4,
    )

    if hard_fails:
        status = "FAIL"
    elif warnings:
        status = "WARN"
    else:
        status = "PASS"

    routing_table = profiles.get("multimodal_column_routing", {})
    render_tiers = profiles.get("render_tiers", {})
    present_mm = sorted(fid for fid in routing_table if _truthy(fields.get(fid)))
    active_render_tiers = sorted(
        {
            routing_table[fid]["render_tier"]
            for fid in present_mm
            if routing_table[fid].get("render_tier")
        }
    )
    engines_referenced = sorted(
        {
            render_tiers[tier]["primary_engine"]
            for tier in active_render_tiers
            if tier in render_tiers and render_tiers[tier].get("primary_engine")
        }
    )

    return {
        "validator_version": VALIDATOR_VERSION,
        "render_engine_profiles_version": profiles.get("schema_version", "2026.12"),
        "spec_version": profiles.get("spec_version", "3.0"),
        "status": status,
        "passed": len(hard_fails) == 0,
        "overall_score": overall_score,
        "columns_inspected": present_mm,
        "studio_core_coverage": f"{sum(1 for fid in ALL_STUDIO_COLUMNS if _truthy(fields.get(fid)))}/{len(ALL_STUDIO_COLUMNS)}",
        "hard_fails": hard_fails,
        "warnings": warnings,
        "checks": checks,
        "engine_routing_summary": {
            "profiles_defined": sorted(profiles.get("engines", {}).keys()),
            "render_tiers_defined": sorted(render_tiers.keys()),
            "multimodal_columns_mapped": len(routing_table),
            "active_render_tiers": active_render_tiers,
            "active_primary_engines": engines_referenced,
        },
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Validate Enterprise Waterfall v3.2 multimodal media & voice pack"
    )
    parser.add_argument("--input-json", required=True, help="Path to pipeline output, state, or worked media pack JSON")
    parser.add_argument("--profiles-json", default=None, help="Optional override path to render_engine_profiles_v2.json")
    args = parser.parse_args(argv)

    data = json.loads(Path(args.input_json).read_text(encoding="utf-8"))
    report = validate_multimodal_pack(data, profiles_path=args.profiles_json)
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0 if report["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
