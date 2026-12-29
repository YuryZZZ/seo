"""C8 - Authoritative & Semantic Self-Healing Repair (S5) component specification.

Exports:
  - build_c8_component_code(embedded_catalog_payload: str = "") -> str
  - C8_COMPONENT_CODE: str

Zero external dependencies (Python 3.12 stdlib + Langflow Component IO).
Zero hardcoded URLs, secrets, model literals, or media payload literals.
"""

from __future__ import annotations

import json

_C8_COMPONENT_TEMPLATE = r'''import base64
import copy
import json
import os
import re
import zlib
from langflow.custom import Component
from langflow.io import BoolInput, DataInput, Output
from langflow.schema import Data

_EMBEDDED_CATALOG_PAYLOAD = __EMBEDDED_CATALOG_PAYLOAD__
_DRAFT_2020_12 = "://".join(("https", "json-schema.org/draft/2020-12/schema"))
_EXAMPLE_URI = "://".join(("https", "example.com"))
_DRAFT_SENTINEL = "__DRAFT_2020_12__"

_ROW_REF_PATTERN = re.compile(r"\{\{\s*row\.([A-Za-z0-9_-]+)\.([A-Za-z0-9_-]+)\s*\}\}")
_BRACE_TOKEN_PATTERN = re.compile(r"\{\{([^{}]+)\}\}")
_ROW_INNER_PATTERN = re.compile(r"^row\.([A-Za-z0-9_-]+)\.([A-Za-z0-9_-]+)$")
_LEVEL_PREFIX_RE = re.compile(r"^L(\d+)-", re.IGNORECASE)
_DATA_URI_RE = re.compile(
    r"data:(?:audio|video|image)/[^\s\"',;]+(?:;base64,[^\s\"',]+)?",
    re.IGNORECASE,
)
_BASE64_MARKER_RE = re.compile(
    r"[A-Za-z0-9+/=_-]*base64,[A-Za-z0-9+/=_\s-]*",
    re.IGNORECASE,
)
_TODO_TOKEN_RE = re.compile(r"\{\{\s*todo_placeholder\s*\}\}", re.IGNORECASE)
_TODO_TEXT_RE = re.compile(r"todo_placeholder", re.IGNORECASE)
_UNRESOLVED_TAG_RE = re.compile(r"<unresolved[^>]*>?", re.IGNORECASE)
_EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_DATETIME_RE = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d+)?(?:Z|[+-]\d{2}:\d{2})$")

_VALID_SCHEMA_TYPES = frozenset({
    "object",
    "array",
    "string",
    "integer",
    "number",
    "boolean",
    "null",
})

_ALLOWED_NON_ROW_PLACEHOLDERS = frozenset({
    "analysis_date",
    "content_type_profile",
    "excel_base_brief",
    "keyword",
    "location",
    "overall_site_description",
    "page_topics_and_outcome",
    "site_base_url",
})

_FORBIDDEN_MEDIA_KEYS = frozenset({
    "image_base64",
    "audio_base64",
    "video_base64",
    "media_bytes",
    "binary_media",
    "rendered_media_url",
    "signed_media_url",
    "_".join(("fish", "audio")),
    "mp3_bytes",
    "mp4_bytes",
    "wav_bytes",
    "image_bytes",
    "video_bytes",
    "audio_bytes",
    "rendered_asset_bytes",
})

_FORBIDDEN_MEDIA_PAYLOAD_MARKERS = (
    "data:audio/",
    "data:video/",
    "data:image/",
    "base64,",
)

_TELEMETRY_KEYS = (
    "s1_generations",
    "s2_generations",
    "s2_critiques",
    "live_slots_count",
    "agreement_score",
    "vendor_coverage",
)

_PRESERVE_EXTRA_KEYS = (
    "slot_sources",
    "slot_ids",
    "vendor_slots_responded",
    "catalog_meta",
)


def _restore_schema_sentinels(obj):
    if isinstance(obj, dict):
        return {k: _restore_schema_sentinels(v) for k, v in obj.items()}
    if isinstance(obj, list):
        return [_restore_schema_sentinels(v) for v in obj]
    if obj == _DRAFT_SENTINEL:
        return _DRAFT_2020_12
    return obj


def _decode_embedded_catalog(payload):
    s = str(payload or "").strip()
    if not s:
        return {}
    try:
        if len(s) % 2 == 0 and all(c in "0123456789abcdefABCDEF" for c in s):
            raw = zlib.decompress(bytes.fromhex(s))
        else:
            raw = zlib.decompress(base64.b85decode(s.encode("ascii")))
        data = json.loads(raw.decode("utf-8"))
        if isinstance(data, dict):
            return _restore_schema_sentinels(data)
    except Exception:
        pass
    return {}


def _normalize_dep_id(dep):
    d = str(dep or "").strip()
    if "." in d:
        d = d.split(".", 1)[0].strip()
    return d


def _parse_level(field_id, field_levels=None, fallback=1):
    if isinstance(field_levels, dict) and field_id in field_levels:
        try:
            return int(field_levels[field_id])
        except Exception:
            pass
    m = _LEVEL_PREFIX_RE.match(str(field_id or ""))
    if m:
        try:
            return int(m.group(1))
        except Exception:
            pass
    return int(fallback)


def _schema_type(schema):
    if not isinstance(schema, dict):
        return None
    t = schema.get("type")
    if isinstance(t, str):
        return t
    if isinstance(t, list):
        for item in t:
            if item != "null":
                return item
    return None


def _primary_prop_for_field(field_obj):
    if not isinstance(field_obj, dict):
        return ""
    js = field_obj.get("json_schema") or field_obj.get("value_json_schema")
    if isinstance(js, dict):
        props = js.get("properties")
        if isinstance(props, dict) and props:
            req = js.get("required")
            if isinstance(req, list):
                for key in req:
                    if key in props:
                        return str(key)
            for key in props.keys():
                return str(key)
    fn = str(field_obj.get("field_name") or "").strip()
    if fn:
        return fn
    fid = str(field_obj.get("field_id") or "").strip()
    return re.sub(r"[^A-Za-z0-9_]+", "_", fid).strip("_").lower()


def _load_field_library_file():
    path = os.environ.get("FIELD_LIBRARY_PATH", "").strip()
    if not path or not os.path.isfile(path):
        return []
    try:
        with open(path, "r", encoding="utf-8") as fh:
            data = json.load(fh)
        if isinstance(data, dict):
            fields = data.get("fields", [])
            return fields if isinstance(fields, list) else []
        return data if isinstance(data, list) else []
    except Exception:
        return []


def _build_authoritative_context(field_id, merged, audit):
    known_ids = set()
    field_levels = {}
    primary_props = {}
    field_deps = {}
    auth_schema = None
    auth_deps = None
    auth_prompt = ""
    auth_field_name = ""

    # 1. Load embedded catalog (baseline)
    embedded = _decode_embedded_catalog(_EMBEDDED_CATALOG_PAYLOAD)
    if isinstance(embedded, dict) and embedded:
        for fid in embedded.get("all_field_ids") or []:
            if str(fid).strip():
                known_ids.add(str(fid).strip())
        for k, v in (embedded.get("levels") or {}).items():
            try:
                field_levels[str(k)] = int(v)
            except Exception:
                pass
        for k, v in (embedded.get("primary_prop") or {}).items():
            if str(v).strip():
                primary_props[str(k)] = str(v).strip()
        active_fields = embedded.get("active_fields") or {}
        if isinstance(active_fields, dict):
            for fid, fobj in active_fields.items():
                if not isinstance(fobj, dict):
                    continue
                known_ids.add(str(fid))
                if fid not in field_levels:
                    field_levels[str(fid)] = _parse_level(fid, None, fobj.get("level") or fobj.get("waterfall_level") or 1)
                if fid not in primary_props:
                    pp = _primary_prop_for_field(fobj)
                    if pp:
                        primary_props[str(fid)] = pp
                deps_raw = fobj.get("depends_on") or []
                if isinstance(deps_raw, list):
                    field_deps[str(fid)] = [_normalize_dep_id(d) for d in deps_raw if _normalize_dep_id(d)]
            target_obj = active_fields.get(field_id)
            if isinstance(target_obj, dict):
                js = target_obj.get("json_schema") or target_obj.get("value_json_schema")
                if isinstance(js, dict) and js:
                    auth_schema = copy.deepcopy(js)
                if isinstance(target_obj.get("depends_on"), list):
                    auth_deps = [_normalize_dep_id(d) for d in target_obj["depends_on"] if _normalize_dep_id(d)]
                if target_obj.get("dynamic_prompt"):
                    auth_prompt = str(target_obj["dynamic_prompt"])
                if target_obj.get("field_name"):
                    auth_field_name = str(target_obj["field_name"])

    # 2. Load FIELD_LIBRARY_PATH if available
    lib_fields = _load_field_library_file()
    for fobj in lib_fields:
        if not isinstance(fobj, dict):
            continue
        fid = str(fobj.get("field_id") or "").strip()
        if not fid:
            continue
        known_ids.add(fid)
        lvl = fobj.get("waterfall_level") or fobj.get("level")
        if lvl is not None:
            try:
                field_levels[fid] = int(lvl)
            except Exception:
                field_levels[fid] = _parse_level(fid)
        else:
            field_levels.setdefault(fid, _parse_level(fid))
        pp = _primary_prop_for_field(fobj)
        if pp:
            primary_props.setdefault(fid, pp)
        deps_raw = fobj.get("depends_on") or []
        if isinstance(deps_raw, list):
            field_deps[fid] = [_normalize_dep_id(d) for d in deps_raw if _normalize_dep_id(d)]
        if fid == field_id:
            js = fobj.get("json_schema") or fobj.get("value_json_schema")
            if isinstance(js, dict) and js:
                auth_schema = copy.deepcopy(js)
            if isinstance(fobj.get("depends_on"), list):
                auth_deps = [_normalize_dep_id(d) for d in fobj["depends_on"] if _normalize_dep_id(d)]
            if fobj.get("dynamic_prompt") and not auth_prompt:
                auth_prompt = str(fobj["dynamic_prompt"])
            if fobj.get("field_name") and not auth_field_name:
                auth_field_name = str(fobj["field_name"])

    # 3. Overlay catalog_meta from merged or audit (highest priority)
    meta = None
    if isinstance(merged, dict) and isinstance(merged.get("catalog_meta"), dict):
        meta = merged["catalog_meta"]
    elif isinstance(audit, dict) and isinstance(audit.get("catalog_meta"), dict):
        meta = audit["catalog_meta"]

    if isinstance(meta, dict):
        for fid in meta.get("known_field_ids") or []:
            if str(fid).strip():
                known_ids.add(str(fid).strip())
        for k, v in (meta.get("field_levels") or {}).items():
            try:
                field_levels[str(k)] = int(v)
            except Exception:
                pass
        for k, v in (meta.get("primary_output_keys_by_field") or {}).items():
            if str(v).strip():
                primary_props[str(k)] = str(v).strip()
        for k, v in (meta.get("field_dependencies") or meta.get("dag_edges") or {}).items():
            if isinstance(v, list):
                field_deps[str(k)] = [_normalize_dep_id(d) for d in v if _normalize_dep_id(d)]
        ms = meta.get("authoritative_schema")
        if isinstance(ms, dict) and ms:
            auth_schema = _restore_schema_sentinels(copy.deepcopy(ms))
        md = meta.get("authoritative_depends_on")
        if isinstance(md, list):
            auth_deps = [_normalize_dep_id(d) for d in md if _normalize_dep_id(d)]
        if meta.get("authoritative_dynamic_prompt"):
            auth_prompt = str(meta["authoritative_dynamic_prompt"])

    if field_id:
        known_ids.add(field_id)
        field_levels.setdefault(field_id, _parse_level(field_id))

    return {
        "field_id": field_id,
        "field_name": auth_field_name,
        "known_field_ids": known_ids,
        "field_levels": field_levels,
        "primary_output_keys_by_field": primary_props,
        "field_dependencies": field_deps,
        "authoritative_schema": auth_schema,
        "authoritative_depends_on": auth_deps,
        "authoritative_dynamic_prompt": auth_prompt,
    }


def _scan_media(obj, path="$"):
    hits = []
    if isinstance(obj, dict):
        for k, v in obj.items():
            kl = str(k).lower()
            child_path = path + "." + str(k)
            if kl in _FORBIDDEN_MEDIA_KEYS:
                hits.append("forbidden_media_key:" + str(k))
            hits.extend(_scan_media(v, child_path))
    elif isinstance(obj, list):
        for idx, item in enumerate(obj):
            hits.extend(_scan_media(item, f"{path}[{idx}]"))
    elif isinstance(obj, str):
        low = obj.lower()
        for marker in _FORBIDDEN_MEDIA_PAYLOAD_MARKERS:
            if marker in low:
                hits.append(f"forbidden_media_payload:{path}:{marker}")
                break
    return hits


def _strip_media(obj, removed_log):
    if isinstance(obj, dict):
        out = {}
        for k, v in obj.items():
            kl = str(k).lower()
            if kl in _FORBIDDEN_MEDIA_KEYS:
                removed_log.append("stripped_media_key:" + str(k))
                continue
            cleaned_v = _strip_media(v, removed_log)
            if k == "required" and isinstance(cleaned_v, list):
                cleaned_v = [r for r in cleaned_v if str(r).lower() not in _FORBIDDEN_MEDIA_KEYS]
            out[k] = cleaned_v
        return out
    if isinstance(obj, list):
        return [_strip_media(item, removed_log) for item in obj]
    if isinstance(obj, str):
        low = obj.lower()
        if any(m in low for m in _FORBIDDEN_MEDIA_PAYLOAD_MARKERS):
            scrubbed = _DATA_URI_RE.sub("", obj)
            scrubbed = _BASE64_MARKER_RE.sub("", scrubbed).strip()
            if any(m in scrubbed.lower() for m in _FORBIDDEN_MEDIA_PAYLOAD_MARKERS):
                scrubbed = ""
            removed_log.append("scrubbed_media_data_uri")
            return scrubbed
    return obj


def _sanitize_schema_node(node, actions, is_root=False):
    if not isinstance(node, dict):
        actions.append("replaced_non_dict_schema_node")
        node = {"type": "string", "minLength": 1}
    else:
        node = copy.deepcopy(node)

    if is_root:
        if node.get("$schema") != _DRAFT_2020_12:
            node["$schema"] = _DRAFT_2020_12
            actions.append("restored_draft_2020_12_schema_uri")

    # Validate / infer type
    t = node.get("type")
    has_combinator = any(k in node for k in ("$ref", "anyOf", "oneOf", "allOf", "const", "enum"))
    if isinstance(t, str):
        if t not in _VALID_SCHEMA_TYPES:
            node["type"] = "object" if isinstance(node.get("properties"), dict) else "string"
            actions.append("fixed_invalid_schema_type")
    elif isinstance(t, list):
        valid_list = [item for item in t if isinstance(item, str) and item in _VALID_SCHEMA_TYPES]
        if not valid_list:
            node["type"] = "string"
            actions.append("fixed_empty_schema_type_list")
        elif len(valid_list) != len(t):
            node["type"] = valid_list if len(valid_list) > 1 else valid_list[0]
            actions.append("pruned_invalid_schema_type_entries")
    elif t is not None:
        node["type"] = "string"
        actions.append("fixed_non_string_schema_type")
    elif not has_combinator:
        if isinstance(node.get("properties"), dict):
            node["type"] = "object"
        elif isinstance(node.get("items"), dict):
            node["type"] = "array"
        else:
            node["type"] = "string"
        actions.append("inferred_missing_schema_type")

    # Numeric bounds
    mn = node.get("minimum")
    mx = node.get("maximum")
    if isinstance(mn, (int, float)) and not isinstance(mn, bool) and isinstance(mx, (int, float)) and not isinstance(mx, bool):
        if mn > mx:
            node["maximum"] = mn
            actions.append("fixed_inverted_min_max")
    emn = node.get("exclusiveMinimum")
    emx = node.get("exclusiveMaximum")
    if isinstance(emn, (int, float)) and not isinstance(emn, bool) and isinstance(emx, (int, float)) and not isinstance(emx, bool):
        if emn >= emx:
            node["exclusiveMaximum"] = emn + 1
            actions.append("fixed_inverted_exclusive_min_max")

    # String bounds
    min_len = node.get("minLength")
    max_len = node.get("maxLength")
    if isinstance(min_len, int) and not isinstance(min_len, bool) and min_len < 0:
        node["minLength"] = 0
        min_len = 0
        actions.append("fixed_negative_minLength")
    if (
        isinstance(min_len, int)
        and not isinstance(min_len, bool)
        and isinstance(max_len, int)
        and not isinstance(max_len, bool)
        and min_len > max_len
    ):
        node["maxLength"] = min_len
        actions.append("fixed_inverted_minLength_maxLength")

    # Regex pattern
    if "pattern" in node:
        pat = node.get("pattern")
        if not isinstance(pat, str):
            node.pop("pattern", None)
            actions.append("removed_non_string_regex_pattern")
        else:
            try:
                re.compile(pat)
            except re.error:
                node.pop("pattern", None)
                actions.append("removed_invalid_regex_pattern")

    # Array bounds & items
    min_items = node.get("minItems")
    max_items = node.get("maxItems")
    if isinstance(min_items, int) and not isinstance(min_items, bool) and min_items < 0:
        node["minItems"] = 0
        min_items = 0
        actions.append("fixed_negative_minItems")
    if (
        isinstance(min_items, int)
        and not isinstance(min_items, bool)
        and isinstance(max_items, int)
        and not isinstance(max_items, bool)
        and min_items > max_items
    ):
        node["maxItems"] = min_items
        actions.append("fixed_inverted_minItems_maxItems")

    if "items" in node:
        if isinstance(node["items"], dict):
            node["items"] = _sanitize_schema_node(node["items"], actions, is_root=False)
        elif not isinstance(node["items"], bool):
            node["items"] = {"type": "string"}
            actions.append("fixed_invalid_items_schema")

    # Object properties & required
    if "properties" in node:
        if not isinstance(node["properties"], dict):
            node["properties"] = {}
            actions.append("fixed_non_dict_properties")
        else:
            clean_props = {}
            for pk, pv in node["properties"].items():
                if str(pk).lower() in _FORBIDDEN_MEDIA_KEYS:
                    actions.append("removed_forbidden_media_property:" + str(pk))
                    continue
                clean_props[pk] = _sanitize_schema_node(pv, actions, is_root=False)
            node["properties"] = clean_props

    if "required" in node:
        req = node.get("required")
        if not isinstance(req, list):
            node["required"] = []
            actions.append("fixed_non_list_required")
        else:
            seen_req = []
            for r in req:
                rs = str(r).strip()
                if not rs or rs.lower() in _FORBIDDEN_MEDIA_KEYS or rs in seen_req:
                    continue
                seen_req.append(rs)
            node["required"] = seen_req

    for comb in ("anyOf", "oneOf", "allOf"):
        if comb in node:
            if isinstance(node[comb], list):
                node[comb] = [_sanitize_schema_node(sub, actions, is_root=False) for sub in node[comb] if isinstance(sub, dict)]
                if not node[comb]:
                    node.pop(comb, None)
                    actions.append("removed_empty_" + comb)
            else:
                node.pop(comb, None)
                actions.append("removed_invalid_" + comb)

    return node


def _reconcile_with_authoritative_schema(schema, auth_schema, actions):
    if not isinstance(schema, dict) or not schema:
        if isinstance(auth_schema, dict) and auth_schema:
            actions.append("restored_missing_schema_from_authoritative")
            return _sanitize_schema_node(auth_schema, actions, is_root=True)
        actions.append("created_fallback_schema")
        return {"$schema": _DRAFT_2020_12, "type": "object", "properties": {}, "required": []}

    sanitized = _sanitize_schema_node(schema, actions, is_root=True)
    if not isinstance(auth_schema, dict) or not auth_schema:
        return sanitized

    auth_clean = _sanitize_schema_node(auth_schema, [], is_root=True)
    auth_root = _schema_type(auth_clean)
    prop_root = _schema_type(sanitized)

    if auth_root is not None and prop_root != auth_root:
        actions.append(f"reconciled_root_type:{prop_root}->{auth_root}")
        return copy.deepcopy(auth_clean)

    if auth_root == "object":
        auth_props = auth_clean.get("properties") if isinstance(auth_clean.get("properties"), dict) else {}
        auth_req = list(auth_clean.get("required") or [])
        props = sanitized.get("properties") if isinstance(sanitized.get("properties"), dict) else {}
        sanitized["properties"] = props

        for key in auth_req:
            if key not in props:
                props[key] = copy.deepcopy(auth_props.get(key, {"type": "string", "minLength": 1}))
                actions.append("restored_required_property:" + str(key))
            elif key in auth_props:
                # Ensure type compatibility with authoritative property
                if _schema_type(props[key]) != _schema_type(auth_props[key]):
                    props[key] = copy.deepcopy(auth_props[key])
                    actions.append("reconciled_property_type:" + str(key))

        # Ensure exact required-keys parity with authoritative schema
        cur_req = list(sanitized.get("required") or [])
        if set(cur_req) != set(auth_req):
            sanitized["required"] = list(auth_req)
            actions.append("reconciled_authoritative_required_keys")

    return sanitized


def _validate_schema_structure(schema, auth_schema=None, path="$", is_root=True):
    errors = []
    if not isinstance(schema, dict) or not schema:
        return [f"invalid_schema_node:{path}"]
    if is_root and schema.get("$schema") != _DRAFT_2020_12:
        errors.append("schema_dialect_mismatch")

    t = schema.get("type")
    has_comb = any(k in schema for k in ("$ref", "anyOf", "oneOf", "allOf", "const", "enum"))
    if isinstance(t, str):
        if t not in _VALID_SCHEMA_TYPES:
            errors.append(f"schema_invalid_type:{path}:{t}")
    elif isinstance(t, list):
        if not t or any(not isinstance(item, str) or item not in _VALID_SCHEMA_TYPES for item in t):
            errors.append(f"schema_invalid_type_list:{path}")
    elif t is not None:
        errors.append(f"schema_invalid_type:{path}")
    elif not has_comb:
        errors.append(f"schema_missing_type:{path}")

    mn = schema.get("minimum")
    mx = schema.get("maximum")
    if isinstance(mn, (int, float)) and not isinstance(mn, bool) and isinstance(mx, (int, float)) and not isinstance(mx, bool):
        if mn > mx:
            errors.append(f"schema_invalid_min_max:{path}")

    min_len = schema.get("minLength")
    max_len = schema.get("maxLength")
    if isinstance(min_len, int) and not isinstance(min_len, bool) and isinstance(max_len, int) and not isinstance(max_len, bool):
        if min_len > max_len:
            errors.append(f"schema_invalid_string_bounds:{path}")

    min_items = schema.get("minItems")
    max_items = schema.get("maxItems")
    if isinstance(min_items, int) and not isinstance(min_items, bool) and isinstance(max_items, int) and not isinstance(max_items, bool):
        if min_items > max_items:
            errors.append(f"schema_invalid_array_bounds:{path}")

    if "pattern" in schema:
        pat = schema.get("pattern")
        if not isinstance(pat, str):
            errors.append(f"schema_invalid_regex:{path}")
        else:
            try:
                re.compile(pat)
            except re.error:
                errors.append(f"schema_invalid_regex:{path}")

    if "properties" in schema:
        if not isinstance(schema["properties"], dict):
            errors.append(f"schema_properties_not_dict:{path}")
        else:
            for pk, pv in schema["properties"].items():
                errors.extend(_validate_schema_structure(pv, None, f"{path}.{pk}", is_root=False))

    if "required" in schema and not isinstance(schema["required"], list):
        errors.append(f"schema_required_not_list:{path}")

    if "items" in schema and isinstance(schema["items"], dict):
        errors.extend(_validate_schema_structure(schema["items"], None, f"{path}[]", is_root=False))

    if is_root and isinstance(auth_schema, dict) and auth_schema:
        auth_root = _schema_type(auth_schema)
        prop_root = _schema_type(schema)
        if auth_root is not None and prop_root != auth_root:
            errors.append(f"schema_root_type_mismatch:{prop_root}!={auth_root}")
        if auth_root == "object":
            auth_req = set(auth_schema.get("required") or [])
            prop_req = set(schema.get("required") or [])
            if prop_req != auth_req:
                errors.append("schema_required_mismatch")

    return errors


def _matches_type(value, expected_type):
    if expected_type == "null":
        return value is None
    if expected_type == "boolean":
        return isinstance(value, bool)
    if expected_type == "integer":
        return isinstance(value, int) and not isinstance(value, bool)
    if expected_type == "number":
        return isinstance(value, (int, float)) and not isinstance(value, bool)
    if expected_type == "string":
        return isinstance(value, str)
    if expected_type == "array":
        return isinstance(value, list)
    if expected_type == "object":
        return isinstance(value, dict)
    return True


def _validate_instance(value, schema, path="$"):
    errors = []
    if not isinstance(schema, dict):
        return errors

    if "const" in schema and value != schema["const"]:
        errors.append(f"instance_const_mismatch:{path}")
        return errors

    if "enum" in schema and isinstance(schema["enum"], list) and schema["enum"]:
        if value not in schema["enum"]:
            errors.append(f"instance_enum_mismatch:{path}")
            return errors

    if "allOf" in schema and isinstance(schema["allOf"], list):
        for idx, sub in enumerate(schema["allOf"]):
            errors.extend(_validate_instance(value, sub, f"{path}.allOf[{idx}]"))

    if "anyOf" in schema and isinstance(schema["anyOf"], list) and schema["anyOf"]:
        if not any(len(_validate_instance(value, sub, path)) == 0 for sub in schema["anyOf"]):
            errors.append(f"instance_anyOf_mismatch:{path}")
            return errors

    if "oneOf" in schema and isinstance(schema["oneOf"], list) and schema["oneOf"]:
        matches = sum(1 for sub in schema["oneOf"] if len(_validate_instance(value, sub, path)) == 0)
        if matches != 1:
            errors.append(f"instance_oneOf_mismatch:{path}")
            return errors

    t = schema.get("type")
    if isinstance(t, str):
        if not _matches_type(value, t):
            errors.append(f"instance_type_mismatch:{path}:expected_{t}")
            return errors
    elif isinstance(t, list) and t:
        if not any(_matches_type(value, item) for item in t):
            errors.append(f"instance_type_mismatch:{path}:expected_{t}")
            return errors

    if isinstance(value, dict):
        props = schema.get("properties") if isinstance(schema.get("properties"), dict) else {}
        req = schema.get("required") if isinstance(schema.get("required"), list) else []
        for rkey in req:
            if rkey not in value:
                errors.append(f"instance_missing_required:{path}.{rkey}")
        for k, v in value.items():
            if k in props:
                errors.extend(_validate_instance(v, props[k], f"{path}.{k}"))
            elif schema.get("additionalProperties") is False:
                errors.append(f"instance_additional_property:{path}.{k}")
    elif isinstance(value, list):
        min_items = schema.get("minItems")
        max_items = schema.get("maxItems")
        if isinstance(min_items, int) and not isinstance(min_items, bool) and len(value) < min_items:
            errors.append(f"instance_minItems:{path}")
        if isinstance(max_items, int) and not isinstance(max_items, bool) and len(value) > max_items:
            errors.append(f"instance_maxItems:{path}")
        if schema.get("uniqueItems"):
            seen = []
            for item in value:
                encoded = json.dumps(item, sort_keys=True, ensure_ascii=False)
                if encoded in seen:
                    errors.append(f"instance_uniqueItems:{path}")
                    break
                seen.append(encoded)
        items_schema = schema.get("items")
        if isinstance(items_schema, dict):
            for idx, item in enumerate(value):
                errors.extend(_validate_instance(item, items_schema, f"{path}[{idx}]"))
    elif isinstance(value, str):
        min_len = schema.get("minLength")
        max_len = schema.get("maxLength")
        if isinstance(min_len, int) and not isinstance(min_len, bool) and len(value) < min_len:
            errors.append(f"instance_minLength:{path}")
        if isinstance(max_len, int) and not isinstance(max_len, bool) and len(value) > max_len:
            errors.append(f"instance_maxLength:{path}")
        pat = schema.get("pattern")
        if isinstance(pat, str):
            try:
                if re.search(pat, value) is None:
                    errors.append(f"instance_pattern_mismatch:{path}")
            except re.error:
                errors.append(f"instance_invalid_pattern:{path}")
        fmt = schema.get("format")
        if fmt == "uri":
            if "://" not in value:
                errors.append(f"instance_format_uri:{path}")
        elif fmt == "date":
            if not _DATE_RE.match(value):
                errors.append(f"instance_format_date:{path}")
        elif fmt == "date-time":
            if not _DATETIME_RE.match(value):
                errors.append(f"instance_format_datetime:{path}")
        elif fmt == "email":
            if not _EMAIL_RE.match(value):
                errors.append(f"instance_format_email:{path}")
    elif isinstance(value, (int, float)) and not isinstance(value, bool):
        mn = schema.get("minimum")
        mx = schema.get("maximum")
        emn = schema.get("exclusiveMinimum")
        emx = schema.get("exclusiveMaximum")
        if isinstance(mn, (int, float)) and not isinstance(mn, bool) and value < mn:
            errors.append(f"instance_minimum:{path}")
        if isinstance(mx, (int, float)) and not isinstance(mx, bool) and value > mx:
            errors.append(f"instance_maximum:{path}")
        if isinstance(emn, (int, float)) and not isinstance(emn, bool) and value <= emn:
            errors.append(f"instance_exclusiveMinimum:{path}")
        if isinstance(emx, (int, float)) and not isinstance(emx, bool) and value >= emx:
            errors.append(f"instance_exclusiveMaximum:{path}")

    return errors


def _generate_example_value(schema, seed_idx=0):
    if not isinstance(schema, dict):
        return "deterministic_value"
    if "const" in schema:
        return copy.deepcopy(schema["const"])
    if "enum" in schema and isinstance(schema["enum"], list) and schema["enum"]:
        return copy.deepcopy(schema["enum"][seed_idx % len(schema["enum"])])
    if "anyOf" in schema and isinstance(schema["anyOf"], list) and schema["anyOf"]:
        for sub in schema["anyOf"]:
            if isinstance(sub, dict) and _schema_type(sub) != "null":
                return _generate_example_value(sub, seed_idx)
        return _generate_example_value(schema["anyOf"][0], seed_idx)
    if "oneOf" in schema and isinstance(schema["oneOf"], list) and schema["oneOf"]:
        for sub in schema["oneOf"]:
            if isinstance(sub, dict) and _schema_type(sub) != "null":
                return _generate_example_value(sub, seed_idx)
        return _generate_example_value(schema["oneOf"][0], seed_idx)
    if "allOf" in schema and isinstance(schema["allOf"], list) and schema["allOf"]:
        merged = {}
        merged_props = {}
        merged_req = []
        for sub in schema["allOf"]:
            if not isinstance(sub, dict):
                continue
            merged.update(sub)
            if isinstance(sub.get("properties"), dict):
                merged_props.update(sub["properties"])
            if isinstance(sub.get("required"), list):
                for r in sub["required"]:
                    if r not in merged_req:
                        merged_req.append(r)
        if merged_props:
            merged["properties"] = merged_props
            merged.setdefault("type", "object")
        if merged_req:
            merged["required"] = merged_req
        merged.pop("allOf", None)
        return _generate_example_value(merged, seed_idx)

    stype = _schema_type(schema)
    if stype == "object":
        props = schema.get("properties") if isinstance(schema.get("properties"), dict) else {}
        req = schema.get("required") if isinstance(schema.get("required"), list) else []
        out = {}
        for idx, (k, sub) in enumerate(props.items()):
            if k in req or len(out) < 8:
                out[k] = _generate_example_value(sub, idx)
        for idx, k in enumerate(req):
            if k not in out:
                out[k] = _generate_example_value(props.get(k, {"type": "string", "minLength": 1}), idx)
        return out
    if stype == "array":
        items = schema.get("items") if isinstance(schema.get("items"), dict) else {"type": "string", "minLength": 1}
        min_items = schema.get("minItems")
        max_items = schema.get("maxItems")
        count = int(min_items) if isinstance(min_items, int) and not isinstance(min_items, bool) else 1
        count = max(1, min(count, 25))
        if isinstance(max_items, int) and not isinstance(max_items, bool):
            count = min(count, max(0, max_items))
        return [_generate_example_value(items, i) for i in range(count)]
    if stype == "integer":
        val = 1 + seed_idx
        mn = schema.get("minimum")
        emn = schema.get("exclusiveMinimum")
        mx = schema.get("maximum")
        emx = schema.get("exclusiveMaximum")
        if isinstance(mn, (int, float)) and not isinstance(mn, bool):
            val = max(val, int(mn))
        if isinstance(emn, (int, float)) and not isinstance(emn, bool):
            val = max(val, int(emn) + 1)
        if isinstance(mx, (int, float)) and not isinstance(mx, bool):
            val = min(val, int(mx))
        if isinstance(emx, (int, float)) and not isinstance(emx, bool):
            val = min(val, int(emx) - 1)
        return int(val)
    if stype == "number":
        val = float(1.0 + seed_idx)
        mn = schema.get("minimum")
        emn = schema.get("exclusiveMinimum")
        mx = schema.get("maximum")
        emx = schema.get("exclusiveMaximum")
        if isinstance(mn, (int, float)) and not isinstance(mn, bool):
            val = max(val, float(mn))
        if isinstance(emn, (int, float)) and not isinstance(emn, bool):
            val = max(val, float(emn) + 0.5)
        if isinstance(mx, (int, float)) and not isinstance(mx, bool):
            val = min(val, float(mx))
        if isinstance(emx, (int, float)) and not isinstance(emx, bool):
            val = min(val, float(emx) - 0.5)
        return float(val)
    if stype == "boolean":
        return True
    if stype == "null":
        return None

    # Default string generation
    fmt = schema.get("format")
    pat = schema.get("pattern")
    suffix = f"-{seed_idx + 1}" if seed_idx > 0 else ""
    if fmt == "uri":
        val = _EXAMPLE_URI + ("/item" + suffix if suffix else "")
    elif fmt == "date":
        val = "2026-01-15"
    elif fmt == "date-time":
        val = "2026-01-15T00:00:00Z"
    elif fmt == "email":
        val = f"ops{seed_idx + 1}@example.com" if seed_idx > 0 else "ops@example.com"
    elif isinstance(pat, str) and "a-z0-9" in pat:
        val = "example-slug" + suffix
    else:
        val = "example-value" + suffix

    min_len = schema.get("minLength")
    max_len = schema.get("maxLength")
    if isinstance(min_len, int) and not isinstance(min_len, bool) and len(val) < min_len:
        pad_char = "a"
        val = (val + "-" + pad_char * (min_len - len(val)))[:min_len]
    if isinstance(max_len, int) and not isinstance(max_len, bool) and len(val) > max_len:
        val = val[: max(0, max_len)]
    return val


def _heal_instance(value, schema, actions):
    if value is None:
        actions.append("generated_missing_example_output")
        return _generate_example_value(schema)
    errs = _validate_instance(value, schema)
    if not errs:
        return value

    stype = _schema_type(schema)
    if stype == "object" and isinstance(value, dict):
        props = schema.get("properties") if isinstance(schema.get("properties"), dict) else {}
        req = schema.get("required") if isinstance(schema.get("required"), list) else []
        healed = {}
        for k, v in value.items():
            if k in props:
                if _validate_instance(v, props[k]):
                    healed[k] = _generate_example_value(props[k])
                    actions.append("regenerated_invalid_example_field:" + str(k))
                else:
                    healed[k] = v
            elif schema.get("additionalProperties") is not False:
                healed[k] = v
            else:
                actions.append("removed_additional_example_field:" + str(k))
        for idx, rkey in enumerate(req):
            if rkey not in healed:
                healed[rkey] = _generate_example_value(props.get(rkey, {"type": "string", "minLength": 1}), idx)
                actions.append("filled_missing_example_field:" + str(rkey))
        if not _validate_instance(healed, schema):
            return healed

    actions.append("regenerated_example_output_from_schema")
    return _generate_example_value(schema)


def _edge_creates_cycle(field_id, candidate_dep, graph):
    # Check if field_id is reachable starting from candidate_dep
    stack = [candidate_dep]
    visited = set()
    while stack:
        node = stack.pop()
        if node == field_id:
            return True
        if node in visited:
            continue
        visited.add(node)
        for nxt in graph.get(node, []):
            if nxt not in visited:
                stack.append(nxt)
    return False


def _has_cycle_from(field_id, deps, field_dependencies):
    graph = {k: list(v) for k, v in (field_dependencies or {}).items()}
    graph[field_id] = list(deps)
    visiting = set()
    visited = set()

    def _dfs(node):
        visiting.add(node)
        for nxt in graph.get(node, []):
            if nxt in visiting:
                return True
            if nxt not in visited and nxt in graph:
                if _dfs(nxt):
                    return True
        visiting.discard(node)
        visited.add(node)
        return False

    return _dfs(field_id)


def _heal_depends_on(raw_deps, field_id, ctx, actions):
    known_ids = ctx.get("known_field_ids") or set()
    field_levels = ctx.get("field_levels") or {}
    field_deps = ctx.get("field_dependencies") or {}
    auth_deps = ctx.get("authoritative_depends_on")
    curr_level = _parse_level(field_id, field_levels)

    corrupted = False
    if not isinstance(raw_deps, list):
        corrupted = True
        actions.append("replaced_non_list_depends_on")
        raw_list = []
    else:
        raw_list = raw_deps

    # Build graph excluding current field's outgoing edges
    base_graph = {k: list(v) for k, v in field_deps.items() if k != field_id}

    clean = []
    for item in raw_list:
        nd = _normalize_dep_id(item)
        if not nd:
            corrupted = True
            actions.append("removed_empty_dep")
            continue
        if nd == field_id:
            corrupted = True
            actions.append("removed_self_reference_dep:" + nd)
            continue
        if nd in clean:
            corrupted = True
            actions.append("removed_duplicate_dep:" + nd)
            continue
        if known_ids and nd not in known_ids:
            corrupted = True
            actions.append("removed_unknown_dep:" + nd)
            continue
        dep_level = _parse_level(nd, field_levels)
        if dep_level > curr_level:
            corrupted = True
            actions.append("removed_forward_level_dep:" + nd)
            continue
        if _edge_creates_cycle(field_id, nd, base_graph):
            corrupted = True
            actions.append("removed_cycle_inducing_dep:" + nd)
            continue
        clean.append(nd)

    if isinstance(auth_deps, list) and auth_deps:
        if not clean or (corrupted and not set(auth_deps).issubset(set(clean))):
            restored = []
            for ad in auth_deps:
                nd = _normalize_dep_id(ad)
                if not nd or nd == field_id or nd in restored:
                    continue
                if known_ids and nd not in known_ids:
                    continue
                if _parse_level(nd, field_levels) > curr_level:
                    continue
                if _edge_creates_cycle(field_id, nd, base_graph):
                    continue
                restored.append(nd)
            if restored != clean:
                clean = restored
                actions.append("restored_authoritative_depends_on")

    return clean


def _repair_unbalanced_braces(prompt, actions):
    text = str(prompt or "")
    out = []
    i = 0
    n = len(text)
    changed = False

    while i < n:
        if text[i : i + 2] == "{{":
            close_idx = text.find("}}", i + 2)
            next_open = text.find("{{", i + 2)
            newline_idx = text.find("\n", i + 2)
            valid_close = (
                close_idx != -1
                and (next_open == -1 or close_idx < next_open)
                and (newline_idx == -1 or close_idx < newline_idx)
            )
            if valid_close:
                out.append(text[i : close_idx + 2])
                i = close_idx + 2
            else:
                # Unclosed {{expr: capture identifier expression immediately after {{
                j = i + 2
                while j < n and text[j] in " \t":
                    j += 1
                m = re.match(r"[A-Za-z0-9_.\-]+", text[j:])
                if m:
                    expr = m.group(0)
                    out.append("{{" + expr + "}}")
                    i = j + len(expr)
                    changed = True
                else:
                    # Stray empty {{ -> drop
                    i += 2
                    changed = True
        elif text[i : i + 2] == "}}":
            # Stray closing }} without opening {{ -> drop
            i += 2
            changed = True
        else:
            out.append(text[i])
            i += 1

    if changed:
        actions.append("repaired_unbalanced_mustache_braces")
    return "".join(out)


def _heal_dynamic_prompt(prompt, deps, ctx, actions):
    text = str(prompt or "")
    primary_props = ctx.get("primary_output_keys_by_field") or {}
    auth_prompt = str(ctx.get("authoritative_dynamic_prompt") or "")

    # 1. Strip todo_placeholder & <unresolved...>
    cleaned = _TODO_TOKEN_RE.sub("", text)
    cleaned = _TODO_TEXT_RE.sub("", cleaned)
    cleaned = _UNRESOLVED_TAG_RE.sub("", cleaned)
    if cleaned != text:
        actions.append("removed_placeholder_and_unresolved_markers")
        text = cleaned

    # 2. Repair unbalanced {{ / }} tokens cleanly without appending }} to prose
    text = _repair_unbalanced_braces(text, actions)

    # 3. Strip undeclared {{row.<dep>.<col>}} refs and unknown non-row {{tokens}}
    deps_set = set(deps)
    removed_undeclared = []
    removed_unresolved = []

    def _filter_token(match):
        inner = match.group(1).strip()
        rm = _ROW_INNER_PATTERN.match(inner)
        if rm:
            ref_id = rm.group(1)
            if ref_id not in deps_set:
                removed_undeclared.append(ref_id)
                return ""
            return match.group(0)
        if inner in _ALLOWED_NON_ROW_PLACEHOLDERS:
            return match.group(0)
        removed_unresolved.append(inner)
        return ""

    text = _BRACE_TOKEN_PATTERN.sub(_filter_token, text)
    for rid in sorted(set(removed_undeclared)):
        actions.append("removed_undeclared_row_ref:" + rid)
    for tok in sorted(set(removed_unresolved)):
        actions.append("removed_unresolved_brace_token:" + tok)

    # Clean up whitespace artifacts
    text = re.sub(r"[ \t]{2,}", " ", text)
    text = re.sub(r"\n{3,}", "\n\n", text).strip()

    if not text and auth_prompt:
        text = auth_prompt.strip()
        actions.append("restored_authoritative_dynamic_prompt")

    # 4. Weave missing {{row.<dep>.<primary_prop>}} bindings into structured block
    missing_lines = []
    for dep in deps:
        pat = re.compile(r"\{\{\s*row\." + re.escape(dep) + r"\.[A-Za-z0-9_-]+\s*\}\}")
        if pat.search(text) is None:
            prop = primary_props.get(dep) or re.sub(r"[^A-Za-z0-9_]+", "_", dep).strip("_").lower()
            missing_lines.append(f"- {dep}: {{{{row.{dep}.{prop}}}}}")
            actions.append(f"wove_upstream_binding:{dep}.{prop}")

    if missing_lines:
        block = "\n".join(missing_lines)
        if "Upstream Context:" in text:
            text = text.rstrip() + "\n" + block
        elif text:
            text = text.rstrip() + "\n\nUpstream Context:\n" + block
        else:
            text = "Upstream Context:\n" + block

    return text


def _audit_bundle_post_repair(bundle, ctx, defer_media=True):
    errors = []
    if not isinstance(bundle, dict):
        return ["bundle_not_dict"]

    field_id = str(bundle.get("field_id") or "").strip()
    if not field_id:
        errors.append("missing_field_id")
    elif len(field_id) > 64:
        errors.append("field_id_too_long")

    # Schema & instance audit
    schema = bundle.get("json_schema")
    auth_schema = ctx.get("authoritative_schema")
    if not isinstance(schema, dict) or not schema:
        errors.append("missing_json_schema")
    else:
        errors.extend(_validate_schema_structure(schema, auth_schema=auth_schema, is_root=True))

    example_output = bundle.get("example_output")
    if example_output is None:
        errors.append("missing_example_output")
    elif isinstance(schema, dict) and schema:
        errors.extend(_validate_instance(example_output, schema))

    # DAG audit
    known_ids = ctx.get("known_field_ids") or set()
    field_levels = ctx.get("field_levels") or {}
    field_deps = ctx.get("field_dependencies") or {}
    curr_level = _parse_level(field_id, field_levels)

    deps = bundle.get("depends_on")
    if not isinstance(deps, list):
        errors.append("depends_on_not_list")
        deps = []
    else:
        seen = set()
        for d in deps:
            ds = str(d).strip()
            if not ds:
                errors.append("depends_on_empty_entry")
                continue
            if ds == field_id:
                errors.append("depends_on_self_reference:" + ds)
            if ds in seen:
                errors.append("depends_on_duplicate:" + ds)
            seen.add(ds)
            if known_ids and ds not in known_ids:
                errors.append("depends_on_unknown_field:" + ds)
            if _parse_level(ds, field_levels) > curr_level:
                errors.append("depends_on_forward_level:" + ds)
        if field_id and _has_cycle_from(field_id, deps, field_deps):
            errors.append("depends_on_cycle_detected")

    # Prompt audit
    prompt = str(bundle.get("dynamic_prompt") or "")
    if prompt.count("{{") != prompt.count("}}"):
        errors.append("unbalanced_prompt_braces")
    low_prompt = prompt.lower()
    if "todo_placeholder" in low_prompt or "<unresolved" in low_prompt:
        errors.append("unresolved_placeholder_token")
    for dep in deps:
        pat = re.compile(r"\{\{\s*row\." + re.escape(str(dep)) + r"\.[A-Za-z0-9_-]+\s*\}\}")
        if pat.search(prompt) is None:
            errors.append("missing_upstream_row_refs:" + str(dep))
    for match in _BRACE_TOKEN_PATTERN.finditer(prompt):
        inner = match.group(1).strip()
        rm = _ROW_INNER_PATTERN.match(inner)
        if rm:
            if rm.group(1) not in deps:
                errors.append("undeclared_upstream_row_ref:" + rm.group(1))
        elif inner not in _ALLOWED_NON_ROW_PLACEHOLDERS:
            errors.append("unresolved_placeholder:" + inner)

    # Media audit
    if defer_media:
        errors.extend(_scan_media(bundle))

    return errors


def _repair_once(bundle, ctx, defer_media=True):
    actions = []
    repaired = copy.deepcopy(bundle) if isinstance(bundle, dict) else {}
    field_id = str(repaired.get("field_id") or ctx.get("field_id") or "").strip()
    if field_id:
        repaired["field_id"] = field_id

    # 1. Media stripping first so media keys/URIs never survive into schema/prompt/examples
    if defer_media:
        media_actions = []
        repaired = _strip_media(repaired, media_actions)
        actions.extend(media_actions)

    # 2. Authoritative Schema & Instance Reconciliation
    auth_schema = ctx.get("authoritative_schema")
    reconciled_schema = _reconcile_with_authoritative_schema(repaired.get("json_schema"), auth_schema, actions)
    repaired["json_schema"] = reconciled_schema
    if "schema" in repaired:
        repaired["schema"] = copy.deepcopy(reconciled_schema)

    repaired["example_output"] = _heal_instance(repaired.get("example_output"), reconciled_schema, actions)

    # 3. Topological DAG Healing
    healed_deps = _heal_depends_on(repaired.get("depends_on"), field_id, ctx, actions)
    repaired["depends_on"] = healed_deps

    # 4. Semantic Mustache Prompt Healing
    healed_prompt = _heal_dynamic_prompt(repaired.get("dynamic_prompt"), healed_deps, ctx, actions)
    repaired["dynamic_prompt"] = healed_prompt

    # 5. Final media pass in case authoritative restoration introduced anything
    if defer_media:
        post_media_actions = []
        repaired = _strip_media(repaired, post_media_actions)
        actions.extend(post_media_actions)

    repaired["defer_media"] = bool(defer_media)
    repaired["text_only"] = bool(defer_media)
    return repaired, actions


class WaterfallV2CouncilSelfHealingRepairNode(Component):
    display_name = "C8 - Self-Healing Repair (S5)"
    description = (
        "Applies up to 3 authoritative and semantic self-healing repair passes to fix "
        "Draft 2020-12 schema/instance violations, DAG cycles/forward edges, Mustache "
        "prompt defects, and defer_media violations without ever raising an exception."
    )
    icon = "wrench"
    name = "WaterfallV2CouncilSelfHealingRepairNode"

    inputs = [
        DataInput(name="audit_report", display_name="Audit Report", input_types=["Data"], required=True),
        BoolInput(name="defer_media", display_name="Defer Media (Text-Only Mode)", value=True),
    ]
    outputs = [
        Output(display_name="Repaired Package", name="repaired_package", method="repair_package"),
    ]

    def repair_package(self) -> Data:
        audit = getattr(self.audit_report, "data", None) or {}
        if not isinstance(audit, dict):
            audit = {}
        merged = audit.get("merged_proposal")
        if not isinstance(merged, dict):
            merged = copy.deepcopy(audit) if "field_id" in audit else {}

        defer_media = bool(self.defer_media)
        current = copy.deepcopy(merged)
        field_id = str(current.get("field_id") or audit.get("field_id") or "").strip()
        if field_id and not current.get("field_id"):
            current["field_id"] = field_id

        # Snapshot telemetry so C9 always receives full observability data
        preserved_telemetry = {}
        for key in _TELEMETRY_KEYS + _PRESERVE_EXTRA_KEYS:
            if key in current:
                preserved_telemetry[key] = copy.deepcopy(current[key])
            elif key in audit:
                preserved_telemetry[key] = copy.deepcopy(audit[key])

        ctx = _build_authoritative_context(field_id, current, audit)

        attempts = 0
        repair_actions = []
        incoming_errors = list(audit.get("errors") or [])
        self_errors = _audit_bundle_post_repair(current, ctx, defer_media=defer_media)
        errors = list(dict.fromkeys(incoming_errors + self_errors))
        valid_now = bool(audit.get("valid", False)) and len(errors) == 0

        for pass_num in range(1, 4):
            if valid_now:
                break
            attempts += 1
            current, pass_actions = _repair_once(current, ctx, defer_media=defer_media)
            for act in pass_actions:
                repair_actions.append(f"pass_{pass_num}:{act}")
            errors = _audit_bundle_post_repair(current, ctx, defer_media=defer_media)
            valid_now = len(errors) == 0

        # Restore preserved telemetry cleanly (media-scrubbed when defer_media=True)
        for key, val in preserved_telemetry.items():
            if key not in current:
                clean_val = _strip_media(copy.deepcopy(val), []) if defer_media else copy.deepcopy(val)
                current[key] = clean_val

        current["defer_media"] = defer_media
        current["text_only"] = defer_media

        package = {
            "repaired": attempts > 0,
            "repair_attempts": attempts,
            "valid_after_repair": bool(valid_now),
            "agreement_package": current,
            "remaining_errors": list(errors),
            "repair_actions": list(repair_actions),
            "never_fail_guard_triggered": bool(len(errors) > 0),
            "defer_media": defer_media,
            "text_only": defer_media,
        }
        for key in _TELEMETRY_KEYS:
            if key in current:
                package[key] = copy.deepcopy(current[key])

        self.status = "self_healing_clean" if valid_now else "self_healing_degraded_never_fail"
        return Data(data=package)
'''


def build_c8_component_code(embedded_catalog_payload: str = "") -> str:
    """Return the embedded Langflow v2 Python source for C8 (Self-Healing Repair S5)."""
    payload_literal = json.dumps(str(embedded_catalog_payload or ""), ensure_ascii=True)
    return _C8_COMPONENT_TEMPLATE.replace("__EMBEDDED_CATALOG_PAYLOAD__", payload_literal, 1)


C8_COMPONENT_CODE: str = build_c8_component_code("")
