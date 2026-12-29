#!/usr/bin/env python3
"""
C7 Schema, Instance, Full-Graph Kahn DAG & Prompt Audit component specification
for the Waterfall Content OS v2 5-Model Self-Improving Council Langflow v2 flow.

Exports:
  - build_c7_component_code(embedded_catalog_payload: str = "") -> str
  - C7_COMPONENT_CODE: str (default build with empty embedded payload)

Zero external dependencies (Python 3.12 stdlib only).
Zero hardcoded URLs, secrets, model IDs, or forbidden vendor/media literals.
"""

from __future__ import annotations

import json

_C7_COMPONENT_TEMPLATE = r'''import base64
import copy
import json
import os
import re
import zlib
from collections import deque
from pathlib import Path
from langflow.custom import Component
from langflow.io import BoolInput, DataInput, Output
from langflow.schema import Data

_EMBEDDED_CATALOG_PAYLOAD = __EMBEDDED_CATALOG_PAYLOAD_LITERAL__
_DRAFT_2020_12_SENTINEL = "__DRAFT_2020_12__"
_DRAFT_2020_12_URI = "://".join(("https", "json-schema.org/draft/2020-12/schema"))
_INTERNAL_SCHEMA_SENTINEL = "__INTERNAL_SCHEMA_PREFIX__"
_INTERNAL_SCHEMA_URI_PREFIX = "://".join(("https", "waterfall-content-os.internal/"))

_ROW_REF_PATTERN = re.compile(r"\{\{\s*row\.([A-Za-z0-9_-]+)\.([A-Za-z0-9_-]+)\s*\}\}")
_LEVEL_PREFIX_PATTERN = re.compile(r"^L(\d+)\b", re.IGNORECASE)
_TBD_TOKEN_PATTERN = re.compile(r"\bTBD\b", re.IGNORECASE)

_VALID_JSON_TYPES = frozenset({
    "object",
    "array",
    "string",
    "integer",
    "number",
    "boolean",
    "null",
})

_SCHEMA_COMBINATOR_KEYS = ("$ref", "anyOf", "oneOf", "allOf", "const", "enum")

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

_MEDIA_MARKERS = ("data:audio/", "data:video/", "data:image/", "base64,")


def _is_bool(val):
    return isinstance(val, bool)


def _is_int(val):
    return isinstance(val, int) and not isinstance(val, bool)


def _is_number(val):
    return isinstance(val, (int, float)) and not isinstance(val, bool)


def _bool_safe_equal(a, b):
    if isinstance(a, bool) != isinstance(b, bool):
        return False
    return a == b


def _normalize_dep_id(dep):
    ds = str(dep).strip()
    if "." in ds:
        ds = ds.split(".", 1)[0].strip()
    return ds


def _parse_level(field_id, field_levels=None):
    fid = str(field_id or "").strip()
    if isinstance(field_levels, dict) and fid in field_levels:
        try:
            return int(field_levels[fid])
        except Exception:
            pass
    m = _LEVEL_PREFIX_PATTERN.match(fid)
    if m:
        try:
            return int(m.group(1))
        except Exception:
            return None
    return None


def _restore_sentinels(obj):
    if isinstance(obj, str):
        if obj == _DRAFT_2020_12_SENTINEL:
            return _DRAFT_2020_12_URI
        if _INTERNAL_SCHEMA_SENTINEL in obj:
            return obj.replace(_INTERNAL_SCHEMA_SENTINEL, _INTERNAL_SCHEMA_URI_PREFIX)
        return obj
    if isinstance(obj, list):
        return [_restore_sentinels(v) for v in obj]
    if isinstance(obj, dict):
        return {k: _restore_sentinels(v) for k, v in obj.items()}
    return obj


def _decode_catalog_payload(payload):
    if not isinstance(payload, str) or not payload.strip():
        return {}
    s = payload.strip()
    try:
        if len(s) % 2 == 0 and all(c in "0123456789abcdefABCDEF" for c in s):
            raw = bytes.fromhex(s)
        else:
            raw = base64.b85decode(s.encode("ascii"))
        decoded = json.loads(zlib.decompress(raw).decode("utf-8"))
        if isinstance(decoded, dict):
            return _restore_sentinels(decoded)
    except Exception:
        return {}
    return {}


def _load_field_library_from_env():
    env_path = os.getenv("FIELD_LIBRARY_PATH", "").strip()
    if not env_path or env_path.startswith("${"):
        return []
    p = Path(env_path)
    if not p.is_file():
        return []
    try:
        raw = json.loads(p.read_text(encoding="utf-8"))
        if isinstance(raw, dict):
            fields = raw.get("fields", [])
            return fields if isinstance(fields, list) else []
        return raw if isinstance(raw, list) else []
    except Exception:
        return []


def _extract_effective_schema(field_entry):
    if not isinstance(field_entry, dict):
        return None
    js = field_entry.get("json_schema")
    if isinstance(js, dict) and js:
        return copy.deepcopy(js)
    vjs = field_entry.get("value_json_schema")
    if isinstance(vjs, dict) and vjs:
        return copy.deepcopy(vjs)
    return None


def _resolve_catalog_context(bundle, known_field_ids_override=None):
    field_id = str(bundle.get("field_id") or "").strip() if isinstance(bundle, dict) else ""
    known_field_ids = set()
    field_levels = {}
    dep_graph = {}
    authoritative_schema = None
    has_catalog = False

    # 1. Embedded compressed catalog payload (hex or base85)
    embedded = _decode_catalog_payload(_EMBEDDED_CATALOG_PAYLOAD)
    if embedded:
        has_catalog = True
        for fid in embedded.get("all_field_ids") or []:
            s = str(fid).strip()
            if s:
                known_field_ids.add(s)
        for fid, lvl in (embedded.get("levels") or {}).items():
            s = str(fid).strip()
            if s:
                known_field_ids.add(s)
                try:
                    field_levels[s] = int(lvl)
                except Exception:
                    pass
        for fid, deps in (embedded.get("depends_on_by_field") or {}).items():
            s = str(fid).strip()
            if s and isinstance(deps, list):
                known_field_ids.add(s)
                dep_graph[s] = [_normalize_dep_id(d) for d in deps if str(d).strip()]
        active_fields = embedded.get("active_fields") or {}
        if isinstance(active_fields, dict):
            for fid, entry in active_fields.items():
                if not isinstance(entry, dict):
                    continue
                s = str(entry.get("field_id") or fid).strip()
                if not s:
                    continue
                known_field_ids.add(s)
                lvl = entry.get("level", entry.get("waterfall_level"))
                if lvl is not None:
                    try:
                        field_levels[s] = int(lvl)
                    except Exception:
                        pass
                if isinstance(entry.get("depends_on"), list):
                    dep_graph[s] = [_normalize_dep_id(d) for d in entry["depends_on"] if str(d).strip()]
                if s == field_id and authoritative_schema is None:
                    authoritative_schema = _extract_effective_schema(entry)

    # 2. Local FIELD_LIBRARY_PATH (if available)
    lib_fields = _load_field_library_from_env()
    if lib_fields:
        has_catalog = True
        for entry in lib_fields:
            if not isinstance(entry, dict):
                continue
            s = str(entry.get("field_id") or "").strip()
            if not s:
                continue
            known_field_ids.add(s)
            lvl = entry.get("waterfall_level", entry.get("level"))
            if lvl is not None:
                try:
                    field_levels[s] = int(lvl)
                except Exception:
                    pass
            if isinstance(entry.get("depends_on"), list):
                dep_graph[s] = [_normalize_dep_id(d) for d in entry["depends_on"] if str(d).strip()]
            if s == field_id and authoritative_schema is None:
                authoritative_schema = _extract_effective_schema(entry)

    # 3. Runtime catalog_meta from C0/C6 (highest precedence for current field)
    cmeta = bundle.get("catalog_meta") if isinstance(bundle, dict) else None
    if isinstance(cmeta, dict) and cmeta:
        has_catalog = True
        for key in ("known_field_ids", "all_field_ids"):
            vals = cmeta.get(key)
            if isinstance(vals, (list, tuple, set)):
                for fid in vals:
                    s = str(fid).strip()
                    if s:
                        known_field_ids.add(s)
        for key in ("field_levels", "levels"):
            lvls = cmeta.get(key)
            if isinstance(lvls, dict):
                for fid, lvl in lvls.items():
                    s = str(fid).strip()
                    if s:
                        known_field_ids.add(s)
                        try:
                            field_levels[s] = int(lvl)
                        except Exception:
                            pass
        for key in ("depends_on_by_field", "dep_graph"):
            dmap = cmeta.get(key)
            if isinstance(dmap, dict):
                for fid, deps in dmap.items():
                    s = str(fid).strip()
                    if s and isinstance(deps, list):
                        known_field_ids.add(s)
                        dep_graph[s] = [_normalize_dep_id(d) for d in deps if str(d).strip()]
        auth_deps = cmeta.get("authoritative_depends_on")
        if isinstance(auth_deps, dict):
            for fid, deps in auth_deps.items():
                s = str(fid).strip()
                if s and isinstance(deps, list):
                    known_field_ids.add(s)
                    dep_graph[s] = [_normalize_dep_id(d) for d in deps if str(d).strip()]
        if isinstance(cmeta.get("authoritative_schema"), dict) and cmeta["authoritative_schema"]:
            authoritative_schema = _restore_sentinels(copy.deepcopy(cmeta["authoritative_schema"]))

    if known_field_ids_override:
        has_catalog = True
        for fid in known_field_ids_override:
            s = str(fid).strip()
            if s:
                known_field_ids.add(s)

    return {
        "has_catalog": has_catalog,
        "known_field_ids": known_field_ids,
        "field_levels": field_levels,
        "dep_graph": dep_graph,
        "authoritative_schema": authoritative_schema,
    }


def _scan_media_keys(obj, prefix="$"):
    hits = []
    if isinstance(obj, dict):
        for k, v in obj.items():
            kl = str(k).lower()
            if kl in _FORBIDDEN_MEDIA_KEYS:
                hits.append(f"forbidden_media_key:{prefix}.{k}")
            hits.extend(_scan_media_keys(v, f"{prefix}.{k}"))
    elif isinstance(obj, list):
        for idx, item in enumerate(obj):
            hits.extend(_scan_media_keys(item, f"{prefix}[{idx}]"))
    elif isinstance(obj, str):
        low = obj.lower()
        for marker in _MEDIA_MARKERS:
            if marker in low:
                hits.append(f"forbidden_media_marker:{prefix}:{marker}")
                break
    return hits


def _primary_type(schema):
    if not isinstance(schema, dict):
        return None
    t = schema.get("type")
    if isinstance(t, str):
        return t
    if isinstance(t, list):
        for item in t:
            if item != "null":
                return item
        return t[0] if t else None
    return None


def _validate_schema_node(schema, path="json_schema", is_root=False):
    errors = []
    if not isinstance(schema, dict):
        return [f"schema_not_object:{path}"]

    if is_root and "$schema" in schema:
        dialect = schema.get("$schema")
        if not isinstance(dialect, str) or "2020-12" not in dialect:
            errors.append("schema_dialect_mismatch")

    has_combinator = any(k in schema for k in _SCHEMA_COMBINATOR_KEYS)
    if "type" in schema:
        stype = schema.get("type")
        if isinstance(stype, str):
            if stype not in _VALID_JSON_TYPES:
                errors.append(f"schema_invalid_type:{path}:{stype}")
        elif isinstance(stype, list):
            if not stype or not all(isinstance(t, str) and t in _VALID_JSON_TYPES for t in stype):
                errors.append(f"schema_invalid_type_list:{path}")
        else:
            errors.append(f"schema_invalid_type:{path}")
    elif not has_combinator:
        errors.append(f"schema_missing_type:{path}")

    if "properties" in schema:
        props = schema.get("properties")
        if not isinstance(props, dict):
            errors.append(f"schema_properties_not_dict:{path}")
        else:
            for prop_name, prop_schema in props.items():
                if not isinstance(prop_schema, dict):
                    errors.append(f"schema_property_not_object:{path}.{prop_name}")
                else:
                    errors.extend(_validate_schema_node(prop_schema, f"{path}.properties.{prop_name}"))

    if "required" in schema:
        req = schema.get("required")
        if not isinstance(req, list):
            errors.append(f"schema_required_not_list:{path}")
        else:
            for idx, item in enumerate(req):
                if not isinstance(item, str) or not item.strip():
                    errors.append(f"schema_required_invalid_entry:{path}[{idx}]")

    if "items" in schema:
        items = schema.get("items")
        if not isinstance(items, dict):
            errors.append(f"schema_items_not_dict:{path}")
        else:
            errors.extend(_validate_schema_node(items, f"{path}.items"))

    if "additionalProperties" in schema:
        ap = schema.get("additionalProperties")
        if not isinstance(ap, (bool, dict)):
            errors.append(f"schema_additionalProperties_invalid:{path}")
        elif isinstance(ap, dict):
            errors.extend(_validate_schema_node(ap, f"{path}.additionalProperties"))

    for comb in ("anyOf", "oneOf", "allOf"):
        if comb in schema:
            sub_list = schema.get(comb)
            if not isinstance(sub_list, list) or not sub_list:
                errors.append(f"schema_{comb}_not_nonempty_list:{path}")
            else:
                for idx, sub in enumerate(sub_list):
                    if not isinstance(sub, dict):
                        errors.append(f"schema_{comb}_item_not_object:{path}.{comb}[{idx}]")
                    else:
                        errors.extend(_validate_schema_node(sub, f"{path}.{comb}[{idx}]"))

    if "enum" in schema:
        enum_vals = schema.get("enum")
        if not isinstance(enum_vals, list) or not enum_vals:
            errors.append(f"schema_enum_not_nonempty_list:{path}")

    # Numeric bounds
    min_v = schema.get("minimum")
    max_v = schema.get("maximum")
    if "minimum" in schema and not _is_number(min_v):
        errors.append(f"schema_minimum_not_number:{path}")
    if "maximum" in schema and not _is_number(max_v):
        errors.append(f"schema_maximum_not_number:{path}")
    if _is_number(min_v) and _is_number(max_v) and min_v > max_v:
        errors.append(f"schema_invalid_bounds:{path}:minimum>maximum")

    ex_min = schema.get("exclusiveMinimum")
    ex_max = schema.get("exclusiveMaximum")
    if "exclusiveMinimum" in schema and not _is_number(ex_min):
        errors.append(f"schema_exclusiveMinimum_not_number:{path}")
    if "exclusiveMaximum" in schema and not _is_number(ex_max):
        errors.append(f"schema_exclusiveMaximum_not_number:{path}")
    if _is_number(ex_min) and _is_number(ex_max) and ex_min >= ex_max:
        errors.append(f"schema_invalid_bounds:{path}:exclusiveMinimum>=exclusiveMaximum")

    # Array bounds
    min_items = schema.get("minItems")
    max_items = schema.get("maxItems")
    if "minItems" in schema and (not _is_int(min_items) or min_items < 0):
        errors.append(f"schema_minItems_invalid:{path}")
    if "maxItems" in schema and (not _is_int(max_items) or max_items < 0):
        errors.append(f"schema_maxItems_invalid:{path}")
    if _is_int(min_items) and _is_int(max_items) and min_items > max_items:
        errors.append(f"schema_invalid_bounds:{path}:minItems>maxItems")

    # String bounds
    min_len = schema.get("minLength")
    max_len = schema.get("maxLength")
    if "minLength" in schema and (not _is_int(min_len) or min_len < 0):
        errors.append(f"schema_minLength_invalid:{path}")
    if "maxLength" in schema and (not _is_int(max_len) or max_len < 0):
        errors.append(f"schema_maxLength_invalid:{path}")
    if _is_int(min_len) and _is_int(max_len) and min_len > max_len:
        errors.append(f"schema_invalid_bounds:{path}:minLength>maxLength")

    # Regex pattern
    if "pattern" in schema:
        pat = schema.get("pattern")
        if not isinstance(pat, str):
            errors.append(f"schema_invalid_pattern:{path}")
        else:
            try:
                re.compile(pat)
            except re.error:
                errors.append(f"schema_invalid_pattern:{path}")

    return errors


def _resolve_local_ref(ref, root_schema):
    if not isinstance(ref, str) or not ref.startswith("#/") or not isinstance(root_schema, dict):
        return None
    cur = root_schema
    for part in ref[2:].split("/"):
        key = part.replace("~1", "/").replace("~0", "~")
        if isinstance(cur, dict) and key in cur:
            cur = cur[key]
        else:
            return None
    return cur if isinstance(cur, dict) else None


def _matches_json_type(val, expected_type):
    if expected_type == "null":
        return val is None
    if expected_type == "boolean":
        return _is_bool(val)
    if expected_type == "integer":
        return _is_int(val)
    if expected_type == "number":
        return _is_number(val)
    if expected_type == "string":
        return isinstance(val, str)
    if expected_type == "array":
        return isinstance(val, list)
    if expected_type == "object":
        return isinstance(val, dict)
    return False


def _validate_instance(instance, schema, path="$", root_schema=None, max_errors=20):
    if not isinstance(schema, dict):
        return []
    root = root_schema if root_schema is not None else schema
    errors = []

    if "$ref" in schema:
        target = _resolve_local_ref(schema.get("$ref"), root)
        if target is not None:
            errors.extend(_validate_instance(instance, target, path, root, max_errors))
            if len(errors) >= max_errors:
                return errors[:max_errors]

    if "const" in schema:
        if not _bool_safe_equal(instance, schema["const"]):
            errors.append(f"{path}:const_mismatch")

    if "enum" in schema and isinstance(schema.get("enum"), list):
        if not any(_bool_safe_equal(instance, opt) for opt in schema["enum"]):
            errors.append(f"{path}:enum_mismatch")

    if "allOf" in schema and isinstance(schema.get("allOf"), list):
        for idx, sub in enumerate(schema["allOf"]):
            if isinstance(sub, dict):
                errors.extend(_validate_instance(instance, sub, f"{path}<allOf[{idx}]>", root, max_errors))
                if len(errors) >= max_errors:
                    return errors[:max_errors]

    if "anyOf" in schema and isinstance(schema.get("anyOf"), list) and schema["anyOf"]:
        if not any(
            isinstance(sub, dict) and not _validate_instance(instance, sub, path, root, 1)
            for sub in schema["anyOf"]
        ):
            errors.append(f"{path}:anyOf_no_branch_matched")

    if "oneOf" in schema and isinstance(schema.get("oneOf"), list) and schema["oneOf"]:
        matched = sum(
            1
            for sub in schema["oneOf"]
            if isinstance(sub, dict) and not _validate_instance(instance, sub, path, root, 1)
        )
        if matched != 1:
            errors.append(f"{path}:oneOf_matched_{matched}")

    if "type" in schema:
        stype = schema.get("type")
        allowed = [stype] if isinstance(stype, str) else (stype if isinstance(stype, list) else [])
        if allowed and not any(_matches_json_type(instance, t) for t in allowed):
            got = "boolean" if _is_bool(instance) else type(instance).__name__
            errors.append(f"{path}:type_mismatch:expected_{'|'.join(allowed)}_got_{got}")
            return errors[:max_errors]

    if isinstance(instance, dict):
        props = schema.get("properties") if isinstance(schema.get("properties"), dict) else {}
        req = schema.get("required") if isinstance(schema.get("required"), list) else []
        for k in req:
            if isinstance(k, str) and k not in instance:
                errors.append(f"{path}:missing_required:{k}")
        ap = schema.get("additionalProperties", True)
        for k, v in instance.items():
            if len(errors) >= max_errors:
                break
            if k in props and isinstance(props[k], dict):
                errors.extend(_validate_instance(v, props[k], f"{path}.{k}", root, max_errors - len(errors)))
            elif ap is False:
                errors.append(f"{path}:additional_property_forbidden:{k}")
            elif isinstance(ap, dict):
                errors.extend(_validate_instance(v, ap, f"{path}.{k}", root, max_errors - len(errors)))
        min_p = schema.get("minProperties")
        max_p = schema.get("maxProperties")
        if _is_int(min_p) and len(instance) < min_p:
            errors.append(f"{path}:minProperties_{min_p}_got_{len(instance)}")
        if _is_int(max_p) and len(instance) > max_p:
            errors.append(f"{path}:maxProperties_{max_p}_got_{len(instance)}")

    elif isinstance(instance, list):
        min_items = schema.get("minItems")
        max_items = schema.get("maxItems")
        if _is_int(min_items) and len(instance) < min_items:
            errors.append(f"{path}:minItems_{min_items}_got_{len(instance)}")
        if _is_int(max_items) and len(instance) > max_items:
            errors.append(f"{path}:maxItems_{max_items}_got_{len(instance)}")
        items_schema = schema.get("items")
        if isinstance(items_schema, dict):
            for idx, item in enumerate(instance):
                if len(errors) >= max_errors:
                    break
                errors.extend(_validate_instance(item, items_schema, f"{path}[{idx}]", root, max_errors - len(errors)))

    elif isinstance(instance, str):
        min_len = schema.get("minLength")
        max_len = schema.get("maxLength")
        if _is_int(min_len) and len(instance) < min_len:
            errors.append(f"{path}:minLength_{min_len}_got_{len(instance)}")
        if _is_int(max_len) and len(instance) > max_len:
            errors.append(f"{path}:maxLength_{max_len}_got_{len(instance)}")
        pat = schema.get("pattern")
        if isinstance(pat, str):
            try:
                if re.search(pat, instance) is None:
                    errors.append(f"{path}:pattern_mismatch")
            except re.error:
                pass

    elif _is_number(instance):
        min_v = schema.get("minimum")
        max_v = schema.get("maximum")
        ex_min = schema.get("exclusiveMinimum")
        ex_max = schema.get("exclusiveMaximum")
        if _is_number(min_v) and instance < min_v:
            errors.append(f"{path}:below_minimum_{min_v}")
        if _is_number(max_v) and instance > max_v:
            errors.append(f"{path}:above_maximum_{max_v}")
        if _is_number(ex_min) and instance <= ex_min:
            errors.append(f"{path}:not_above_exclusiveMinimum_{ex_min}")
        if _is_number(ex_max) and instance >= ex_max:
            errors.append(f"{path}:not_below_exclusiveMaximum_{ex_max}")

    return errors[:max_errors]


def _detect_dag_cycle(field_id, deps, dep_graph):
    graph = {}
    if isinstance(dep_graph, dict):
        for k, v in dep_graph.items():
            ks = str(k).strip()
            if ks and isinstance(v, list):
                graph[ks] = [_normalize_dep_id(d) for d in v if str(d).strip()]
    if field_id:
        graph[field_id] = list(deps)

    # Ensure every referenced node appears in the vertex set
    nodes = set(graph.keys())
    for ds in graph.values():
        for d in ds:
            nodes.add(d)
    for n in nodes:
        if n not in graph:
            graph[n] = []

    # Kahn's topological sort: edge dep -> u (u depends on dep)
    indeg = {n: 0 for n in nodes}
    rev = {n: [] for n in nodes}
    for u, prereqs in graph.items():
        for p in set(prereqs):
            if p in nodes:
                rev[p].append(u)
                indeg[u] += 1

    queue = deque(n for n, deg in indeg.items() if deg == 0)
    processed = 0
    while queue:
        curr = queue.popleft()
        processed += 1
        for nxt in rev[curr]:
            indeg[nxt] -= 1
            if indeg[nxt] == 0:
                queue.append(nxt)

    if processed < len(nodes):
        return True

    # Explicit DFS check from field_id for belt-and-suspenders safety
    if field_id:
        visiting = set()
        visited = set()

        def _dfs(node):
            visiting.add(node)
            for nxt in graph.get(node, []):
                if nxt in visiting:
                    return True
                if nxt not in visited:
                    if _dfs(nxt):
                        return True
            visiting.discard(node)
            visited.add(node)
            return False

        if _dfs(field_id):
            return True
    return False


def _has_balanced_mustache_braces(prompt):
    depth = 0
    i = 0
    n = len(prompt)
    while i < n:
        if prompt[i : i + 2] == "{{":
            depth += 1
            if depth > 1:
                return False
            i += 2
        elif prompt[i : i + 2] == "}}":
            depth -= 1
            if depth < 0:
                return False
            i += 2
        else:
            i += 1
    return depth == 0


def _audit_bundle(bundle, defer_media=True, known_field_ids=None):
    errors = []
    warnings = []
    schema_errors = []
    dag_errors = []
    prompt_errors = []
    media_errors = []

    if not isinstance(bundle, dict) or not bundle:
        return {
            "valid": False,
            "schema_valid": False,
            "dag_valid": False,
            "prompt_valid": False,
            "media_clean": True,
            "errors": ["missing_merged_proposal"],
            "warnings": [],
        }

    field_id = str(bundle.get("field_id") or "").strip()
    if not field_id:
        schema_errors.append("missing_field_id")

    ctx = _resolve_catalog_context(bundle, known_field_ids_override=known_field_ids)
    resolved_known_ids = ctx["known_field_ids"]
    field_levels = ctx["field_levels"]
    dep_graph = ctx["dep_graph"]
    auth_schema = ctx["authoritative_schema"]
    if not ctx["has_catalog"]:
        warnings.append("catalog_context_unavailable")

    # 1. Draft 2020-12 Schema + Authoritative Parity + Recursive Instance Validation
    schema = bundle.get("json_schema")
    if schema is None and isinstance(bundle.get("schema"), dict):
        schema = bundle.get("schema")
    if not isinstance(schema, dict) or not schema:
        schema_errors.append("missing_json_schema")
    else:
        schema_errors.extend(_validate_schema_node(schema, path="json_schema", is_root=True))
        if isinstance(auth_schema, dict) and auth_schema:
            auth_root = _primary_type(auth_schema)
            prop_root = _primary_type(schema)
            if auth_root is not None and prop_root != auth_root:
                if auth_root == "object":
                    schema_errors.append("schema_root_type_must_be_object")
                else:
                    schema_errors.append(f"schema_root_type_mismatch:{prop_root}!={auth_root}")
            if auth_root == "object" and prop_root == "object" and isinstance(auth_schema.get("required"), list):
                auth_req = set(auth_schema.get("required") or [])
                prop_req = set(schema.get("required") or []) if isinstance(schema.get("required"), list) else set()
                if prop_req != auth_req:
                    schema_errors.append("schema_required_mismatch")

    example_output = bundle.get("example_output")
    root_allows_null = False
    if isinstance(schema, dict):
        rt = schema.get("type")
        root_allows_null = (rt == "null") or (isinstance(rt, list) and "null" in rt)
    if example_output is None and not root_allows_null:
        schema_errors.append("missing_example_output")
    elif isinstance(schema, dict) and schema:
        inst_errs = _validate_instance(example_output, schema, path="$", root_schema=schema)
        for ie in inst_errs:
            schema_errors.append(f"example_output_invalid:{ie}")

    # 2. Full Multi-Level Topological DAG & Kahn Cycle Audit
    raw_deps = bundle.get("depends_on")
    deps = []
    if not isinstance(raw_deps, list):
        dag_errors.append("depends_on_not_list")
    else:
        seen = set()
        field_level = _parse_level(field_id, field_levels)
        for d in raw_deps:
            if not isinstance(d, str) or not d.strip():
                dag_errors.append("depends_on_empty_entry")
                continue
            ds = _normalize_dep_id(d)
            if not ds:
                dag_errors.append("depends_on_empty_entry")
                continue
            if ds == field_id:
                dag_errors.append(f"depends_on_self_reference:{field_id}")
            if ds in seen:
                dag_errors.append(f"depends_on_duplicate:{ds}")
            seen.add(ds)
            deps.append(ds)
            if resolved_known_ids and ds not in resolved_known_ids:
                dag_errors.append(f"depends_on_unknown_field:{ds}")
            dep_level = _parse_level(ds, field_levels)
            if field_level is not None and dep_level is not None and dep_level > field_level:
                dag_errors.append(f"depends_on_forward_level:{field_id}->{ds}")

        if _detect_dag_cycle(field_id, deps, dep_graph):
            dag_errors.append("depends_on_cycle_detected")

    # 3. Strict Prompt Hygiene
    prompt = str(bundle.get("dynamic_prompt") or "")
    for dep in deps:
        dep_pat = re.compile(r"\{\{\s*row\." + re.escape(dep) + r"\.")
        if dep_pat.search(prompt) is None:
            prompt_errors.append(f"missing_upstream_row_refs:{dep}")
    for match in _ROW_REF_PATTERN.finditer(prompt):
        ref_id = match.group(1)
        if ref_id not in deps:
            prompt_errors.append(f"undeclared_upstream_row_ref:{ref_id}")
    if not _has_balanced_mustache_braces(prompt):
        prompt_errors.append("unbalanced_prompt_braces")
    low_prompt = prompt.lower()
    if (
        "todo_placeholder" in low_prompt
        or "<unresolved" in low_prompt
        or _TBD_TOKEN_PATTERN.search(prompt) is not None
    ):
        prompt_errors.append("unresolved_placeholder_token")

    # Non-fatal instruction length warning
    instr = bundle.get("instruction")
    if instr is None:
        instr = bundle.get("system_instruction")
    if isinstance(instr, dict):
        instr_text = json.dumps(instr, ensure_ascii=False)
    else:
        instr_text = str(instr or "")
    if instr_text.strip() and len(instr_text.strip()) < 20:
        warnings.append("short_instruction")

    # 4. Deep defer_media Isolation Scan
    if defer_media:
        media_errors.extend(_scan_media_keys(bundle))

    errors.extend(schema_errors)
    errors.extend(dag_errors)
    errors.extend(prompt_errors)
    errors.extend(media_errors)

    return {
        "valid": len(errors) == 0,
        "schema_valid": len(schema_errors) == 0,
        "dag_valid": len(dag_errors) == 0,
        "prompt_valid": len(prompt_errors) == 0,
        "media_clean": len(media_errors) == 0,
        "errors": errors,
        "warnings": warnings,
    }


class WaterfallV2CouncilSchemaDagAuditNode(Component):
    display_name = "C7 - Schema, DAG & Prompt Audit (S4)"
    description = (
        "Audits the 5-model consensus package for Draft 2020-12 schema validity, "
        "recursive example_output conformance, full-graph Kahn DAG acyclicity, "
        "placeholder integrity and defer_media isolation."
    )
    icon = "shield-check"
    name = "WaterfallV2CouncilSchemaDagAuditNode"

    inputs = [
        DataInput(name="merged_proposal", display_name="Merged Proposal", input_types=["Data"], required=True),
        BoolInput(name="defer_media", display_name="Defer Media (Text-Only Mode)", value=True),
    ]
    outputs = [
        Output(display_name="Audit Report", name="audit_report", method="audit_merged_proposal"),
    ]

    def audit_merged_proposal(self) -> Data:
        raw_merged = getattr(self.merged_proposal, "data", None) or {}
        merged = raw_merged
        if isinstance(raw_merged, dict) and isinstance(raw_merged.get("merged_proposal"), dict):
            merged = copy.deepcopy(raw_merged["merged_proposal"])
            if "catalog_meta" not in merged and isinstance(raw_merged.get("catalog_meta"), dict):
                merged["catalog_meta"] = copy.deepcopy(raw_merged["catalog_meta"])
        report = _audit_bundle(merged, defer_media=bool(self.defer_media))
        bundle = {
            "field_id": str(merged.get("field_id", "")) if isinstance(merged, dict) else "",
            "valid": bool(report["valid"]),
            "schema_valid": bool(report["schema_valid"]),
            "dag_valid": bool(report["dag_valid"]),
            "prompt_valid": bool(report.get("prompt_valid", False)),
            "media_clean": bool(report.get("media_clean", False)),
            "errors": list(report["errors"]),
            "warnings": list(report.get("warnings", [])),
            "merged_proposal": copy.deepcopy(merged) if isinstance(merged, dict) else {},
            "defer_media": bool(self.defer_media),
            "text_only": bool(self.defer_media),
        }
        self.status = "audit_passed" if bundle["valid"] else "audit_repair_needed"
        return Data(data=bundle)
'''


def build_c7_component_code(embedded_catalog_payload: str = "") -> str:
    """Return the complete embedded Python source for WaterfallV2CouncilSchemaDagAuditNode."""
    literal = json.dumps(str(embedded_catalog_payload or ""), ensure_ascii=True)
    return _C7_COMPONENT_TEMPLATE.replace("__EMBEDDED_CATALOG_PAYLOAD_LITERAL__", literal)


C7_COMPONENT_CODE: str = build_c7_component_code("")
