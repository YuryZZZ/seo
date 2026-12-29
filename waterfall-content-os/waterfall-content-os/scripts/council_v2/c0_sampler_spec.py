"""C0 — Authoritative Field Spec & Schema Sampler component builder for Langflow v2.

Exports ``build_c0_component_code(embedded_catalog_b85: str = "") -> str`` which
returns the self-contained embedded Python source string for
``WaterfallV2CouncilFieldSpecNode``.
"""

from __future__ import annotations

import json

_C0_COMPONENT_TEMPLATE = r'''import base64
import copy
import json
import math
import os
import re
import zlib
from pathlib import Path
from langflow.custom import Component
from langflow.io import BoolInput, MultilineInput, Output, StrInput
from langflow.schema import Data

_DRAFT_2020_12_SENTINEL = "__DRAFT_2020_12__"
_DRAFT_2020_12_URI = "://".join(("https", "json-schema.org/draft/2020-12/schema"))
_HEX_CHARS = frozenset("0123456789abcdefABCDEF")
_LEVEL_RE = re.compile(r"^L(\d+)-", re.IGNORECASE)
_EMBEDDED_CATALOG_B85 = __EMBEDDED_CATALOG_B85_LITERAL__


def _resolve_env_value(value: str, default_env: str = "") -> str:
    raw = str(value or "").strip()
    if raw.startswith("${") and raw.endswith("}"):
        return os.getenv(raw[2:-1], "")
    if not raw:
        return os.getenv(default_env, "") if default_env else ""
    return raw


def _parse_level_from_id(field_id: str, fallback: int = 1) -> int:
    match = _LEVEL_RE.match(str(field_id or "").strip())
    if match:
        try:
            return int(match.group(1))
        except Exception:
            return fallback
    return fallback


def _restore_sentinels(obj):
    if isinstance(obj, str):
        return _DRAFT_2020_12_URI if obj == _DRAFT_2020_12_SENTINEL else obj
    if isinstance(obj, list):
        return [_restore_sentinels(item) for item in obj]
    if isinstance(obj, dict):
        return {k: _restore_sentinels(v) for k, v in obj.items()}
    return obj


def _decode_embedded_catalog(encoded: str) -> dict:
    raw_str = str(encoded or "").strip()
    if not raw_str:
        return {}
    try:
        if len(raw_str) % 2 == 0 and all(ch in _HEX_CHARS for ch in raw_str):
            compressed = bytes.fromhex(raw_str)
        else:
            compressed = base64.b85decode(raw_str.encode("ascii"))
        decoded = json.loads(zlib.decompress(compressed).decode("utf-8"))
        decoded = _restore_sentinels(decoded)
        if isinstance(decoded, dict):
            return decoded
        if isinstance(decoded, list):
            return {"fields": decoded}
    except Exception:
        return {}
    return {}


def _extract_primary_prop(item: dict) -> str:
    schema = item.get("json_schema") or item.get("value_json_schema") or {}
    if isinstance(schema, dict):
        props = schema.get("properties")
        if isinstance(props, dict) and props:
            return str(next(iter(props.keys())))
    return str(item.get("field_name") or "value")


def _index_local_library(lib_path_str: str) -> tuple[dict, list[str], dict[str, int], dict[str, str]]:
    if not lib_path_str:
        return {}, [], {}, {}
    try:
        lib_path = Path(lib_path_str)
        if not lib_path.is_file():
            return {}, [], {}, {}
        raw = json.loads(lib_path.read_text(encoding="utf-8"))
    except Exception:
        return {}, [], {}, {}
    fields = raw.get("fields", []) if isinstance(raw, dict) else raw
    if not isinstance(fields, list):
        return {}, [], {}, {}
    by_id: dict = {}
    levels: dict[str, int] = {}
    primary_props: dict[str, str] = {}
    for item in fields:
        if not isinstance(item, dict):
            continue
        fid = str(item.get("field_id") or "").strip()
        if not fid:
            continue
        by_id[fid] = item
        lvl = item.get("waterfall_level") or item.get("level")
        levels[fid] = int(lvl) if isinstance(lvl, int) and not isinstance(lvl, bool) else _parse_level_from_id(fid)
        primary_props[fid] = _extract_primary_prop(item)
    return by_id, sorted(by_id.keys()), levels, primary_props


def _index_embedded_catalog(cat: dict) -> tuple[dict, list[str], dict[str, int], dict[str, str]]:
    if not isinstance(cat, dict) or not cat:
        return {}, [], {}, {}
    active_map: dict = {}
    raw_active = cat.get("active_fields")
    if isinstance(raw_active, dict):
        for fid, item in raw_active.items():
            if isinstance(item, dict):
                active_map[str(fid)] = item
    elif isinstance(cat.get("fields"), list):
        for item in cat["fields"]:
            if isinstance(item, dict) and item.get("field_id"):
                active_map[str(item["field_id"])] = item
    all_ids = [str(x) for x in (cat.get("all_field_ids") or []) if str(x)]
    if not all_ids:
        all_ids = sorted(active_map.keys())
    levels: dict[str, int] = {}
    raw_levels = cat.get("levels") or cat.get("field_levels") or {}
    if isinstance(raw_levels, dict):
        for k, v in raw_levels.items():
            try:
                levels[str(k)] = int(v)
            except Exception:
                levels[str(k)] = _parse_level_from_id(str(k))
    for fid, item in active_map.items():
        if fid not in levels:
            lvl = item.get("waterfall_level") or item.get("level")
            levels[fid] = int(lvl) if isinstance(lvl, int) and not isinstance(lvl, bool) else _parse_level_from_id(fid)
    primary_props: dict[str, str] = {}
    raw_props = cat.get("primary_prop") or cat.get("primary_output_keys_by_field") or {}
    if isinstance(raw_props, dict):
        for k, v in raw_props.items():
            if str(k) and str(v):
                primary_props[str(k)] = str(v)
    for fid, item in active_map.items():
        if fid not in primary_props:
            primary_props[fid] = _extract_primary_prop(item)
    return active_map, sorted(set(all_ids)), levels, primary_props


def _merge_all_of(schema: dict) -> dict:
    merged = {k: copy.deepcopy(v) for k, v in schema.items() if k != "allOf"}
    props = dict(merged.get("properties") or {}) if isinstance(merged.get("properties"), dict) else {}
    req = list(merged.get("required") or []) if isinstance(merged.get("required"), list) else []
    for sub in schema.get("allOf") or []:
        if not isinstance(sub, dict):
            continue
        sub_resolved = _merge_all_of(sub) if "allOf" in sub else sub
        for k, v in sub_resolved.items():
            if k == "properties" and isinstance(v, dict):
                props.update(copy.deepcopy(v))
            elif k == "required" and isinstance(v, list):
                for r in v:
                    if r not in req:
                        req.append(r)
            elif k in ("minimum", "exclusiveMinimum", "minLength", "minItems") and k in merged:
                if isinstance(v, (int, float)) and isinstance(merged[k], (int, float)):
                    merged[k] = max(merged[k], v)
            elif k in ("maximum", "exclusiveMaximum", "maxLength", "maxItems") and k in merged:
                if isinstance(v, (int, float)) and isinstance(merged[k], (int, float)):
                    merged[k] = min(merged[k], v)
            elif k not in merged:
                merged[k] = copy.deepcopy(v)
    if props:
        merged["properties"] = props
    if req:
        merged["required"] = req
    return merged


def _pick_union_branch(branches: list) -> dict:
    for branch in branches:
        if isinstance(branch, dict) and branch.get("type") != "null":
            return branch
    for branch in branches:
        if isinstance(branch, dict):
            return branch
    return {"type": "string"}


def _infer_root_type(schema: dict) -> str:
    if not isinstance(schema, dict):
        return "string"
    t = schema.get("type")
    if isinstance(t, list):
        return next((x for x in t if x != "null"), "null")
    if isinstance(t, str) and t:
        return t
    if "properties" in schema or "required" in schema or "additionalProperties" in schema:
        return "object"
    if "items" in schema or "prefixItems" in schema:
        return "array"
    if any(k in schema for k in ("minLength", "maxLength", "pattern", "format")):
        return "string"
    if any(k in schema for k in ("minimum", "maximum", "exclusiveMinimum", "exclusiveMaximum", "multipleOf")):
        return "number"
    return "string"


def _string_for_format(fmt: str, key_hint: str) -> str:
    f = str(fmt or "").strip().lower()
    if f == "date":
        return "2026-01-15"
    if f == "date-time":
        return "2026-01-15T12:00:00Z"
    if f == "time":
        return "12:00:00Z"
    if f in ("email", "idn-email"):
        return "editor@example.invalid"
    if f == "uuid":
        return "00000000-0000-4000-8000-000000000001"
    if f in ("hostname", "idn-hostname"):
        return "example.invalid"
    if f == "ipv4":
        return "192.0.2.1"
    if f == "ipv6":
        return "2001:db8::1"
    if f in ("uri", "iri"):
        return "://".join(("https", "example.invalid/resource"))
    if f in ("uri-reference", "iri-reference"):
        return "/resources/sample"
    clean = re.sub(r"[^a-zA-Z0-9_]+", "_", str(key_hint or "").strip()).strip("_").lower()
    return f"sample_{clean}" if clean else "example_value"


def _example_for_schema(schema, depth: int = 0, key_hint: str = ""):
    if not isinstance(schema, dict) or depth > 6:
        return "sample_value"
    if "allOf" in schema and isinstance(schema.get("allOf"), list) and schema["allOf"]:
        return _example_for_schema(_merge_all_of(schema), depth + 1, key_hint)
    if "const" in schema:
        return copy.deepcopy(schema["const"])
    if isinstance(schema.get("enum"), list) and schema["enum"]:
        return copy.deepcopy(schema["enum"][0])
    for union_key in ("oneOf", "anyOf"):
        branches = schema.get(union_key)
        if isinstance(branches, list) and branches and "type" not in schema and "properties" not in schema:
            return _example_for_schema(_pick_union_branch(branches), depth + 1, key_hint)

    t = _infer_root_type(schema)
    if t == "null":
        return None
    if t == "boolean":
        return True
    if t == "object":
        props = schema.get("properties") if isinstance(schema.get("properties"), dict) else {}
        req = schema.get("required") if isinstance(schema.get("required"), list) else []
        add_props = schema.get("additionalProperties")
        fallback_prop_schema = add_props if isinstance(add_props, dict) else {"type": "string", "minLength": 1}
        out = {}
        for k, v in props.items():
            out[k] = _example_for_schema(v, depth + 1, str(k))
        for k in req:
            if k not in out:
                out[k] = _example_for_schema(props.get(k) or fallback_prop_schema, depth + 1, str(k))
        min_props = schema.get("minProperties")
        if isinstance(min_props, int) and min_props > len(out):
            idx = 1
            while len(out) < min_props:
                cand = f"sample_prop_{idx}"
                idx += 1
                if cand not in out:
                    out[cand] = _example_for_schema(fallback_prop_schema, depth + 1, cand)
        return out
    if t == "array":
        raw_min = schema.get("minItems")
        raw_max = schema.get("maxItems")
        min_items = int(raw_min) if isinstance(raw_min, int) and not isinstance(raw_min, bool) else 1
        max_items = int(raw_max) if isinstance(raw_max, int) and not isinstance(raw_max, bool) else None
        if raw_min == 0 and max_items == 0:
            return []
        count = max(1, min(min_items, 25))
        if max_items is not None and max_items >= 0:
            count = min(count, max_items)
        prefix = schema.get("prefixItems")
        if isinstance(prefix, list) and prefix:
            items = [_example_for_schema(p, depth + 1, key_hint) for p in prefix[:count]]
            if len(items) < count:
                tail_schema = schema.get("items") if isinstance(schema.get("items"), dict) else {"type": "string"}
                for _ in range(count - len(items)):
                    items.append(_example_for_schema(tail_schema, depth + 1, key_hint))
            return items
        item_schema = schema.get("items") if isinstance(schema.get("items"), dict) else {"type": "string", "minLength": 1}
        base_item = _example_for_schema(item_schema, depth + 1, key_hint)
        if schema.get("uniqueItems") and isinstance(base_item, str) and count > 1:
            max_len = item_schema.get("maxLength") if isinstance(item_schema, dict) else None
            out_list = []
            for idx in range(count):
                s = f"{base_item}_{idx + 1}"
                if isinstance(max_len, int) and max_len >= 1 and len(s) > max_len:
                    s = s[-max_len:]
                out_list.append(s)
            return out_list
        return [copy.deepcopy(base_item) for _ in range(count)]
    if t == "integer":
        lo = None
        hi = None
        min_v = schema.get("minimum")
        ex_min = schema.get("exclusiveMinimum")
        max_v = schema.get("maximum")
        ex_max = schema.get("exclusiveMaximum")
        if isinstance(min_v, (int, float)) and not isinstance(min_v, bool):
            lo = math.ceil(min_v)
        if isinstance(ex_min, (int, float)) and not isinstance(ex_min, bool):
            ex_lo = math.floor(ex_min) + 1
            lo = max(lo, ex_lo) if lo is not None else ex_lo
        if isinstance(max_v, (int, float)) and not isinstance(max_v, bool):
            hi = math.floor(max_v)
        if isinstance(ex_max, (int, float)) and not isinstance(ex_max, bool):
            ex_hi = math.ceil(ex_max) - 1
            hi = min(hi, ex_hi) if hi is not None else ex_hi
        if lo is not None and hi is not None:
            val = lo if lo <= hi else lo
        elif lo is not None:
            val = lo
        elif hi is not None:
            val = min(1, hi)
        else:
            val = 1
        mult = schema.get("multipleOf")
        if isinstance(mult, int) and not isinstance(mult, bool) and mult > 0:
            rem = val % mult
            if rem != 0:
                cand = val + (mult - rem)
                if hi is None or cand <= hi:
                    val = cand
        return int(val)
    if t == "number":
        lo = None
        hi = None
        min_v = schema.get("minimum")
        ex_min = schema.get("exclusiveMinimum")
        max_v = schema.get("maximum")
        ex_max = schema.get("exclusiveMaximum")
        if isinstance(min_v, (int, float)) and not isinstance(min_v, bool):
            lo = float(min_v)
        if isinstance(ex_min, (int, float)) and not isinstance(ex_min, bool):
            ex_lo = float(ex_min) + 0.1
            lo = max(lo, ex_lo) if lo is not None else ex_lo
        if isinstance(max_v, (int, float)) and not isinstance(max_v, bool):
            hi = float(max_v)
        if isinstance(ex_max, (int, float)) and not isinstance(ex_max, bool):
            ex_hi = float(ex_max) - 0.1
            hi = min(hi, ex_hi) if hi is not None else ex_hi
        if lo is not None and hi is not None:
            if lo <= hi:
                val = round((lo + hi) / 2.0, 4)
            elif isinstance(ex_min, (int, float)) and isinstance(ex_max, (int, float)):
                val = round((float(ex_min) + float(ex_max)) / 2.0, 6)
            else:
                val = lo
        elif lo is not None:
            val = lo
        elif hi is not None:
            val = min(1.0, hi)
        else:
            val = 1.0
        return float(val)

    text = _string_for_format(schema.get("format") or "", key_hint)
    raw_min_len = schema.get("minLength")
    raw_max_len = schema.get("maxLength")
    min_len = int(raw_min_len) if isinstance(raw_min_len, int) and not isinstance(raw_min_len, bool) else 0
    max_len = int(raw_max_len) if isinstance(raw_max_len, int) and not isinstance(raw_max_len, bool) else None
    if len(text) < min_len:
        pad = min_len - len(text)
        text = text + ("_" + "x" * (pad - 1) if pad > 1 else "x")
    if max_len is not None and max_len >= 0 and len(text) > max_len:
        text = text[:max_len]
    return text


def _build_fallback_object_spec(field_id: str) -> dict:
    level = _parse_level_from_id(field_id)
    safe_name = str(field_id).lower().replace("-", "_")
    return {
        "field_id": str(field_id),
        "field_name": safe_name,
        "level": level,
        "depends_on": [],
        "json_schema": {
            "$schema": _DRAFT_2020_12_URI,
            "title": str(field_id),
            "type": "object",
            "additionalProperties": True,
            "required": ["summary", "key_points"],
            "properties": {
                "summary": {"type": "string", "minLength": 1},
                "key_points": {
                    "type": "array",
                    "minItems": 1,
                    "items": {"type": "string", "minLength": 1},
                },
            },
        },
        "dynamic_prompt": "Produce a concise, subject-independent structured JSON object for " + str(field_id) + ".",
        "system_instruction": {
            "objective": "Generate schema-valid structured output for " + str(field_id) + ".",
            "must_do": ["Return valid JSON conforming to the Draft 2020-12 schema."],
            "must_not_do": ["Do not invent unverified facts or emit binary media."],
        },
    }


def _extract_runtime_override(raw_input) -> tuple[str, dict, object]:
    if raw_input is None:
        return "", {}, None
    if not isinstance(raw_input, (str, dict)):
        text_attr = getattr(raw_input, "text", None)
        data_attr = getattr(raw_input, "data", None)
        if isinstance(data_attr, dict) and data_attr:
            raw_input = data_attr
        elif text_attr is not None:
            raw_input = str(text_attr)
        else:
            raw_input = str(raw_input)
    if isinstance(raw_input, dict):
        parsed = raw_input
    else:
        s = str(raw_input or "").strip()
        if not s:
            return "", {}, None
        if s.startswith("{"):
            try:
                parsed = json.loads(s)
            except Exception:
                return s, {}, None
        else:
            return s, {}, None
    if not isinstance(parsed, dict):
        return "", {}, None
    override_fid = str(parsed.get("field_id") or "").strip()
    defer_override = parsed.get("defer_media") if isinstance(parsed.get("defer_media"), bool) else None
    inline_spec = {}
    nested_spec = parsed.get("field_spec_json")
    if isinstance(nested_spec, dict) and nested_spec:
        inline_spec = nested_spec
    elif isinstance(nested_spec, str) and nested_spec.strip():
        try:
            loaded = json.loads(nested_spec)
            if isinstance(loaded, dict):
                inline_spec = loaded
        except Exception:
            inline_spec = {}
    elif any(k in parsed for k in ("json_schema", "value_json_schema", "dynamic_prompt", "properties")):
        inline_spec = parsed
    if not override_fid and isinstance(inline_spec, dict):
        override_fid = str(inline_spec.get("field_id") or "").strip()
    return override_fid, inline_spec, defer_override


class WaterfallV2CouncilFieldSpecNode(Component):
    display_name = "C0 - Field Spec & Schema Sampler"
    description = (
        "Leftmost council node loading authoritative field spec, Draft 2020-12 schema, "
        "dynamic prompt, depends_on DAG, embedded 60-field catalog metadata and defer_media flags."
    )
    icon = "file-json"
    name = "WaterfallV2CouncilFieldSpecNode"

    inputs = [
        StrInput(
            name="field_id",
            display_name="Field ID",
            value="L1-000",
            info="Target active field ID from field_library_v2.json.",
        ),
        StrInput(
            name="field_library_path",
            display_name="Field Library Path",
            value="${FIELD_LIBRARY_PATH}",
            info="Env placeholder resolved from FIELD_LIBRARY_PATH.",
        ),
        MultilineInput(
            name="field_spec_json",
            display_name="Optional Inline Field Spec JSON",
            value="",
            required=False,
            info="Optional JSON override for a pre-loaded field spec.",
        ),
        BoolInput(
            name="defer_media",
            display_name="Defer Media (Text-Only Mode)",
            value=True,
        ),
        StrInput(
            name="input_value",
            display_name="Runtime Input / Field ID or JSON",
            value="",
            required=False,
            info="Optional runtime field_id string or JSON payload overriding field_id / field_spec_json.",
        ),
    ]
    outputs = [
        Output(display_name="Field Spec Package", name="field_spec_package", method="build_field_spec"),
    ]

    def build_field_spec(self) -> Data:
        target_field_id = str(getattr(self, "field_id", "L1-000") or "L1-000").strip()
        defer_media = bool(getattr(self, "defer_media", True))

        # 1. Inspect runtime input_value override (field_id or JSON)
        rt_fid, rt_spec, rt_defer = _extract_runtime_override(getattr(self, "input_value", ""))
        if rt_fid:
            target_field_id = rt_fid
        if isinstance(rt_defer, bool):
            defer_media = rt_defer

        # 2. Inspect inline field_spec_json override
        spec = {}
        spec_source = ""
        inline_raw = str(getattr(self, "field_spec_json", "") or "").strip()
        if inline_raw:
            try:
                parsed_inline = json.loads(inline_raw)
                if isinstance(parsed_inline, dict):
                    if parsed_inline.get("field_id") and not rt_fid:
                        target_field_id = str(parsed_inline["field_id"]).strip()
                    if any(k in parsed_inline for k in ("json_schema", "value_json_schema", "dynamic_prompt", "properties")):
                        spec = parsed_inline
                        spec_source = "inline_field_spec_json"
            except Exception:
                spec = {}
        if not spec and rt_spec:
            spec = rt_spec
            spec_source = "runtime_input_json"

        # 3. Load catalog context (local FIELD_LIBRARY_PATH and/or embedded catalog)
        lib_path_str = _resolve_env_value(getattr(self, "field_library_path", ""), "FIELD_LIBRARY_PATH")
        local_by_id, local_ids, local_levels, local_props = _index_local_library(lib_path_str)
        embedded_raw = _decode_embedded_catalog(_EMBEDDED_CATALOG_B85)
        emb_active, emb_ids, emb_levels, emb_props = _index_embedded_catalog(embedded_raw)

        # Merge full graph metadata (local wins when present, embedded fills gaps on Cloud Run)
        known_field_ids = sorted(set(emb_ids) | set(local_ids))
        field_levels = dict(emb_levels)
        field_levels.update(local_levels)
        primary_output_keys_by_field = dict(emb_props)
        primary_output_keys_by_field.update(local_props)

        # 4. Resolve authoritative field spec in strict order: (a) inline -> (b) local -> (c) embedded -> (d) object fallback
        if not spec and target_field_id in local_by_id:
            spec = copy.deepcopy(local_by_id[target_field_id])
            spec_source = "local_field_library"
        if not spec and target_field_id in emb_active:
            spec = copy.deepcopy(emb_active[target_field_id])
            spec_source = "embedded_catalog"
        if not spec:
            spec = _build_fallback_object_spec(target_field_id)
            spec_source = "fallback_object_schema"

        resolved_field_id = str(spec.get("field_id") or target_field_id)
        raw_schema = spec.get("json_schema") or spec.get("value_json_schema")
        if not isinstance(raw_schema, dict) or not raw_schema:
            raw_schema = _build_fallback_object_spec(resolved_field_id)["json_schema"]
        schema = _restore_sentinels(copy.deepcopy(raw_schema))
        if isinstance(schema, dict) and "$schema" not in schema:
            schema["$schema"] = _DRAFT_2020_12_URI

        raw_lvl = spec.get("waterfall_level") or spec.get("level")
        resolved_level = (
            int(raw_lvl)
            if isinstance(raw_lvl, int) and not isinstance(raw_lvl, bool)
            else field_levels.get(resolved_field_id, _parse_level_from_id(resolved_field_id))
        )
        depends_on = [str(d) for d in (spec.get("depends_on") or []) if str(d)]
        raw_prompt = spec.get("dynamic_prompt") or spec.get("dynamic_context_skeleton")
        dynamic_prompt = str(raw_prompt) if isinstance(raw_prompt, str) and raw_prompt.strip() else ""
        if not dynamic_prompt:
            refs = ", ".join(
                "{{row." + dep + "." + primary_output_keys_by_field.get(dep, "value") + "}}"
                for dep in depends_on
            )
            if refs:
                dynamic_prompt = f"Generate schema-valid structured output for {resolved_field_id} using {refs}."
            else:
                dynamic_prompt = f"Generate schema-valid structured output for {resolved_field_id}."

        if resolved_field_id not in known_field_ids:
            known_field_ids = sorted(set(known_field_ids) | {resolved_field_id})
        field_levels.setdefault(resolved_field_id, resolved_level)
        primary_output_keys_by_field.setdefault(resolved_field_id, _extract_primary_prop(spec))

        root_type = _infer_root_type(schema)
        authoritative_required = (
            [str(r) for r in schema.get("required") if str(r)]
            if isinstance(schema, dict) and isinstance(schema.get("required"), list)
            else []
        )
        catalog_meta = {
            "spec_source": spec_source,
            "known_field_ids": known_field_ids,
            "field_levels": field_levels,
            "authoritative_schema": copy.deepcopy(schema),
            "authoritative_depends_on": list(depends_on),
            "authoritative_required": authoritative_required,
            "authoritative_root_type": root_type,
            "primary_output_keys_by_field": primary_output_keys_by_field,
            "active_field_count": len(emb_active) if emb_active else len(local_by_id),
            "total_field_count": len(known_field_ids),
        }

        bundle = {
            "field_id": resolved_field_id,
            "field_name": str(spec.get("field_name") or resolved_field_id.lower().replace("-", "_")),
            "level": resolved_level,
            "depends_on": depends_on,
            "json_schema": schema,
            "dynamic_prompt": dynamic_prompt,
            "system_instruction": copy.deepcopy(spec.get("system_instruction") or {}),
            "example_output": _example_for_schema(schema, key_hint=resolved_field_id),
            "defer_media": defer_media,
            "text_only": defer_media,
            "spec_source": spec_source,
            "catalog_meta": catalog_meta,
        }
        self.status = f"field_spec_ready:{bundle['field_id']}:{spec_source}"
        return Data(data=bundle)
'''


def build_c0_component_code(embedded_catalog_b85: str = "") -> str:
    """Return the complete embedded Python source for WaterfallV2CouncilFieldSpecNode."""
    literal = json.dumps(str(embedded_catalog_b85 or ""), ensure_ascii=True)
    return _C0_COMPONENT_TEMPLATE.replace("__EMBEDDED_CATALOG_B85_LITERAL__", literal, 1)


__all__ = ["build_c0_component_code"]
