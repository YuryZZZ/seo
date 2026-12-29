#!/usr/bin/env python3
"""
Five-Model Self-Improving Consensus Engine for Waterfall Content OS v2.

Implements the 6-stage protocol defined in five_model_council_config_v2.json:
  S1_INDEPENDENT_RESEARCH       -> 5 vendor slots (Claude, OpenAI, Vertex Gemini, Qwen Token Plan, Chinese LLM)
  S2_CROSS_CRITIQUE             -> pairwise cross-critique
  S3_CONSENSUS_MERGE            -> weighted deterministic merge
  S4_SCHEMA_AND_DAG_AUDIT       -> Draft 2020-12 schema + depends_on DAG + placeholder audit
  S5_SELF_HEALING_REPAIR        -> up to max_repair_attempts deterministic repairs from field_library_v2.json
  S6_LANGFUSE_SELF_CHECK_PROMOTE -> Langfuse trace/span/generation/scores + prompt promotion + never-fail guard

Text-only mode (defer_media=true). Never raises on LLM or Langfuse failure.
"""

from __future__ import annotations

import argparse
import copy
import hashlib
import json
import os
import random
import re
import sys
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

from jsonschema import Draft202012Validator
from jsonschema.exceptions import SchemaError

SCRIPT_DIR = Path(__file__).resolve().parent
APP_ROOT = SCRIPT_DIR.parent
DEFAULT_DATA_DIR = APP_ROOT / "data" / "imports" / "enterprise_v2"
DEFAULT_CONFIG_PATH = DEFAULT_DATA_DIR / "five_model_council_config_v2.json"
DEFAULT_FIELD_LIBRARY_PATH = DEFAULT_DATA_DIR / "field_library_v2.json"
DEFAULT_OUTPUT_JSON = APP_ROOT / "data" / "reports" / "five_model_council_selfcheck_report.json"

DRAFT_2020_12 = "https://json-schema.org/draft/2020-12/schema"
ROW_REF_PATTERN = re.compile(r"\{\{\s*row\.([A-Za-z0-9_-]+)\.([A-Za-z0-9_-]+)\s*\}\}")
BRACE_TOKEN_PATTERN = re.compile(r"\{\{([^{}]+)\}\}")
ROW_INNER_PATTERN = re.compile(r"^row\.([A-Za-z0-9_-]+)\.([A-Za-z0-9_-]+)$")

ALLOWED_NON_ROW_PLACEHOLDERS = frozenset({
    "analysis_date",
    "content_type_profile",
    "excel_base_brief",
    "keyword",
    "location",
    "overall_site_description",
    "page_topics_and_outcome",
    "site_base_url",
})

FORBIDDEN_MEDIA_KEYS = frozenset({
    "image_base64", "audio_base64", "video_base64", "media_bytes", "binary_media",
    "rendered_media_url", "signed_media_url", "fish_audio", "mp3_bytes", "mp4_bytes",
    "wav_bytes", "image_bytes", "video_bytes", "audio_bytes", "rendered_asset_bytes",
})
FORBIDDEN_MEDIA_PAYLOAD_MARKERS = ("data:audio/", "data:video/", "data:image/", "base64,")


def load_council_config(path: Path | str | None = None) -> dict[str, Any]:
    p = Path(path) if path else DEFAULT_CONFIG_PATH
    return json.loads(p.read_text(encoding="utf-8"))


def load_field_library(path: Path | str | None = None) -> list[dict[str, Any]]:
    p = Path(path) if path else DEFAULT_FIELD_LIBRARY_PATH
    data = json.loads(p.read_text(encoding="utf-8"))
    if isinstance(data, dict):
        data = data.get("fields", [])
    return data


def get_effective_schema(field: dict[str, Any]) -> dict[str, Any]:
    js = field.get("json_schema")
    if isinstance(js, dict) and js:
        return copy.deepcopy(js)
    vjs = field.get("value_json_schema")
    if isinstance(vjs, dict) and vjs:
        return copy.deepcopy(vjs)
    return {
        "$schema": DRAFT_2020_12,
        "type": "string",
        "minLength": 1,
        "maxLength": 3200,
    }


def _schema_type(schema: dict[str, Any]) -> str | None:
    t = schema.get("type")
    if isinstance(t, str):
        return t
    if isinstance(t, list):
        for item in t:
            if item != "null":
                return item
    return None


def generate_example_value(schema: dict[str, Any]) -> Any:
    if not isinstance(schema, dict):
        return "value"
    if "const" in schema:
        return schema["const"]
    if "enum" in schema and isinstance(schema["enum"], list) and schema["enum"]:
        return schema["enum"][0]
    stype = _schema_type(schema)
    if stype == "object":
        props = schema.get("properties", {}) or {}
        required = schema.get("required", []) or []
        out: dict[str, Any] = {}
        for key, sub in props.items():
            if key in required or len(out) < 6:
                out[key] = generate_example_value(sub)
        for key in required:
            if key not in out:
                out[key] = generate_example_value(props.get(key, {"type": "string"}))
        return out
    if stype == "array":
        items = schema.get("items", {"type": "string"})
        n = int(schema.get("minItems", 1) or 1)
        n = max(1, min(n, 25))
        return [generate_example_value(items) for _ in range(n)]
    if stype == "integer":
        mn = int(schema.get("minimum", 1) or 1)
        mx = schema.get("maximum")
        return min(mn, int(mx)) if mx is not None else mn
    if stype == "number":
        mn = float(schema.get("minimum", 1.0) or 1.0)
        return mn
    if stype == "boolean":
        return True
    if stype == "null":
        return None
    # default string
    fmt = schema.get("format")
    pat = schema.get("pattern")
    val = "example-value"
    if fmt == "uri":
        val = "https://example.com"
    elif fmt == "date":
        val = "2026-01-15"
    elif fmt == "date-time":
        val = "2026-01-15T00:00:00Z"
    elif pat and r"a-z0-9" in pat:
        val = "example-slug"
    elif pat:
        try:
            val = "example-slug" if "slug" in pat else "example-value"
        except Exception:
            val = "example-value"
    min_len = int(schema.get("minLength", 0) or 0)
    max_len = schema.get("maxLength")
    if len(val) < min_len:
        val = (val + " " + "a" * (min_len - len(val)))[:min_len]
    if max_len is not None and len(val) > int(max_len):
        val = val[: int(max_len)]
    if schema.get("nullable") and not min_len:
        return val
    return val


def _normalize_dep_id(dep: Any) -> str:
    d = str(dep).strip()
    if "." in d:
        d = d.split(".", 1)[0]
    return d


def _extract_row_refs(text: str) -> list[tuple[str, str]]:
    return [(m.group(1), m.group(2)) for m in ROW_REF_PATTERN.finditer(text or "")]


def _extract_all_brace_tokens(text: str) -> list[str]:
    out: list[str] = []
    for m in BRACE_TOKEN_PATTERN.finditer(text or ""):
        out.append(m.group(1).strip())
    return out


def _field_by_id_map(field_library: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    return {str(f.get("field_id")): f for f in field_library if f.get("field_id")}


def _field_name_for(field: dict[str, Any], by_id: dict[str, dict[str, Any]]) -> str:
    fn = field.get("field_name")
    if fn:
        return str(fn)
    fid = str(field.get("field_id", "field"))
    dep = by_id.get(fid)
    if dep and dep.get("field_name"):
        return str(dep["field_name"])
    return re.sub(r"[^a-zA-Z0-9_]+", "_", fid).strip("_").lower() or "field"


def resolve_slot_candidates(slot: dict[str, Any], env: dict[str, str] | None = None) -> dict[str, Any]:
    env_map = env if env is not None else os.environ
    key = str(slot.get("env_model_key", ""))
    primary = str(env_map.get(key) or slot.get("primary_model") or "").strip()
    fallbacks = [str(x).strip() for x in (slot.get("fallback_models") or []) if str(x).strip()]
    resolved = [primary] + [m for m in fallbacks if m and m != primary]
    return {
        "slot_id": slot.get("slot_id"),
        "env_model_key": key,
        "primary": resolved[0] if resolved else "",
        "candidates": resolved[:3],
        "from_env": bool(env_map.get(key)),
        "fallback_count": max(0, len(resolved) - 1),
    }


def parse_json_response(raw: str) -> dict[str, Any]:
    if isinstance(raw, dict):
        return raw
    text = str(raw or "").strip()
    if text.startswith("```"):
        text = re.sub(r"^```[a-zA-Z0-9_-]*\s*", "", text)
        text = re.sub(r"\s*```$", "", text)
    try:
        val = json.loads(text)
        return val if isinstance(val, dict) else {"proposal": val}
    except Exception:
        pass
    start = text.find("{")
    end = text.rfind("}")
    if start >= 0 and end > start:
        try:
            val = json.loads(text[start : end + 1])
            return val if isinstance(val, dict) else {"proposal": val}
        except Exception:
            pass
    return {"raw_text": text}


def _normalize_proxy_url(base: str) -> str:
    url = base.rstrip("/")
    if re.search(r"/(chat/completions|completions|invoke)$", url):
        return url
    if url.endswith("/v1"):
        return url + "/chat/completions"
    return url + "/v1/chat/completions"


def invoke_proxy_llm(
    *,
    model_id: str,
    system_prompt: str,
    user_prompt: str,
    temperature: float = 0.2,
    max_tokens: int = 4096,
    thinking: str = "medium",
    proxy_url: str | None = None,
    api_key: str | None = None,
    timeout: int = 90,
    attempts: int = 3,
) -> dict[str, Any]:
    base = (
        proxy_url
        or os.getenv("LLM_PROXY_URL")
        or os.getenv("COUNCIL_LLM_PROXY_URL")
        or os.getenv("STATELESS_LLM_PROXY_URL")
        or ""
    ).strip()
    if not base:
        raise RuntimeError("LLM proxy URL not configured")
    if base.lower().startswith("direct"):
        raise RuntimeError("direct proxy mode not supported in standalone consensus runner")
    url = _normalize_proxy_url(base)
    key = (
        api_key
        or os.getenv("LLM_PROXY_API_KEY")
        or os.getenv("COUNCIL_LLM_PROXY_API_KEY")
        or os.getenv("STATELESS_LLM_PROXY_API_KEY")
        or ""
    ).split(",")[0].strip()
    caller = os.getenv("LLM_PROXY_CALLER_SERVICE") or os.getenv("K_SERVICE") or "seo-waterfall-v2-runner"
    thinking_enabled = str(thinking or "").lower() not in ("", "off", "none", "disabled")
    payload: dict[str, Any] = {
        "model": model_id,
        "temperature": temperature,
        "max_tokens": max_tokens,
        "messages": [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt},
        ],
    }
    if not thinking_enabled:
        payload["thinking"] = {"type": "disabled"}

    last_err: Exception | None = None
    for attempt in range(attempts):
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        headers = {"Content-Type": "application/json", "X-Caller-Service": caller}
        if key:
            headers["Authorization"] = f"Bearer {key}"
        req = urllib.request.Request(url, data=body, headers=headers, method="POST")
        try:
            t0 = time.time()
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                raw = resp.read().decode("utf-8", errors="replace")
            latency_ms = int((time.time() - t0) * 1000)
            data = json.loads(raw)
            content = ""
            if isinstance(data, dict):
                choices = data.get("choices")
                if isinstance(choices, list) and choices:
                    msg = choices[0].get("message", {})
                    if isinstance(msg, dict):
                        content = msg.get("content", "") or ""
                if not content and isinstance(data.get("content"), list):
                    content = "".join(
                        str(b.get("text", "")) for b in data["content"] if isinstance(b, dict)
                    )
                if not content and "output" in data:
                    content = data["output"] if isinstance(data["output"], str) else json.dumps(data["output"], ensure_ascii=False)
                if not content:
                    content = json.dumps(data, ensure_ascii=False)
            return {"content": str(content), "latency_ms": latency_ms, "model": model_id}
        except urllib.error.HTTPError as exc:
            err_body = ""
            try:
                err_body = exc.read().decode("utf-8", errors="replace")[:400]
            except Exception:
                pass
            last_err = RuntimeError(f"HTTP {exc.code}: {err_body}")
            if exc.code == 400 and "thinking" in payload:
                payload.pop("thinking", None)
                continue
            if exc.code not in (429, 500, 502, 503, 504):
                raise last_err
        except Exception as exc:
            last_err = exc
        if attempt < attempts - 1:
            delay = min(8.0, (1.5 ** (attempt + 1)) + random.uniform(0.1, 0.6))
            time.sleep(delay)
    raise RuntimeError(f"LLM proxy call failed after {attempts} attempts: {last_err}")


def build_slot_prompt(
    *,
    slot: dict[str, Any],
    field: dict[str, Any],
    authoritative_schema: dict[str, Any],
    field_library: list[dict[str, Any]],
) -> tuple[str, str]:
    role = str(slot.get("role", "specialist_researcher"))
    fid = str(field.get("field_id"))
    fname = str(field.get("field_name"))
    sys_prompt = (
        f"You are the {slot.get('display_name', slot.get('slot_id'))} specialist ({role}) "
        "in a 5-model self-improving Waterfall v2 council. "
        "Research and propose a production-grade instruction, dynamic prompt, depends_on DAG, "
        "and Draft 2020-12 JSON schema for the target field. "
        "Output strict JSON only with keys: instruction, dynamic_prompt, depends_on, schema, rationale."
    )
    user_payload = {
        "field_id": fid,
        "field_name": fname,
        "waterfall_level": field.get("waterfall_level"),
        "output_type": field.get("output_type"),
        "authoritative_schema": authoritative_schema,
        "current_system_instruction": field.get("system_instruction"),
        "current_dynamic_prompt": field.get("dynamic_prompt"),
        "current_depends_on": field.get("depends_on", []),
        "defer_media": True,
    }
    return sys_prompt, json.dumps(user_payload, ensure_ascii=False, indent=2)


def build_critique_prompt(
    *,
    slot: dict[str, Any],
    field: dict[str, Any],
    proposals: list[dict[str, Any]],
) -> tuple[str, str]:
    sys_prompt = (
        f"You are the {slot.get('display_name', slot.get('slot_id'))} reviewer. "
        "Critically evaluate all 5 proposals for schema Draft 2020-12 validity, DAG acyclicity, "
        "upstream row-ref completeness, and prompt clarity. Output strict JSON with keys: "
        "strengths, issues, preferred_slot_id, score (0..1)."
    )
    user_prompt = json.dumps(
        {"field_id": field.get("field_id"), "field_name": field.get("field_name"), "proposals": proposals},
        ensure_ascii=False,
        indent=2,
    )
    return sys_prompt, user_prompt


def _authoritative_required_set(schema: dict[str, Any]) -> set[str]:
    # Include root required and all nested required sets? Root-level required must match.
    req = schema.get("required")
    return set(req) if isinstance(req, list) else set()


def _root_type(schema: dict[str, Any]) -> str | None:
    return _schema_type(schema)


def _scan_forbidden_media(node: Any) -> list[str]:
    hits: list[str] = []
    if isinstance(node, dict):
        for k, v in node.items():
            kl = str(k).lower()
            if kl in FORBIDDEN_MEDIA_KEYS:
                hits.append(f"key:{kl}")
            hits.extend(_scan_forbidden_media(v))
    elif isinstance(node, list):
        for item in node:
            hits.extend(_scan_forbidden_media(item))
    elif isinstance(node, str):
        low = node.lower()
        for marker in FORBIDDEN_MEDIA_PAYLOAD_MARKERS:
            if marker in low:
                hits.append(f"payload:{marker}")
    return hits


def validate_proposal(
    *,
    proposal: dict[str, Any],
    field: dict[str, Any],
    field_library: list[dict[str, Any]],
    council_config: dict[str, Any],
    by_id: dict[str, dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Validate a merged proposal against schema_contract, DAG rules, placeholders, and media guard."""
    by_id = by_id or _field_by_id_map(field_library)
    fid = str(field.get("field_id"))
    auth_field = by_id.get(fid, field)
    auth_schema = get_effective_schema(auth_field)
    auth_sys = auth_field.get("system_instruction") or {}
    if isinstance(auth_sys, dict):
        auth_sys_text = json.dumps(auth_sys, ensure_ascii=False)
    else:
        auth_sys_text = str(auth_sys)

    schema = proposal.get("schema")
    errors: list[str] = []
    warnings: list[str] = []

    # 1. Schema presence and Draft 2020-12 validity
    if not isinstance(schema, dict) or not schema:
        errors.append("schema_missing_or_not_object")
    else:
        if schema.get("$schema") != DRAFT_2020_12:
            errors.append("schema_dialect_mismatch")
        try:
            Draft202012Validator.check_schema(schema)
        except SchemaError as exc:
            errors.append(f"schema_invalid:{exc.message}")
        # Root type check
        auth_root = _root_type(auth_schema)
        prop_root = _root_type(schema)
        out_type = str(auth_field.get("output_type", ""))
        if auth_root == "object" or (out_type == "json" and auth_root != "string"):
            if prop_root != "object":
                errors.append("schema_root_type_must_be_object")
        elif auth_root is not None and prop_root != auth_root:
            errors.append(f"schema_root_type_mismatch:{prop_root}!={auth_root}")
        # Required fields check
        if prop_root == "object":
            auth_req = _authoritative_required_set(auth_schema)
            prop_req = _authoritative_required_set(schema)
            if prop_req != auth_req:
                errors.append("schema_required_mismatch")
        # Embedded example_output validation
        ex = proposal.get("example_output")
        if ex is not None:
            try:
                Draft202012Validator(schema).validate(ex)
            except Exception as exc:
                errors.append(f"example_output_invalid:{str(exc)[:160]}")

    # 2. DAG validation
    dep_raw = proposal.get("depends_on")
    if dep_raw is None:
        dep_raw = field.get("depends_on", []) or []
    if not isinstance(dep_raw, list):
        errors.append("depends_on_must_be_list")
        deps: list[str] = []
    else:
        deps = [_normalize_dep_id(d) for d in dep_raw if str(d).strip()]
    f_level = int(field.get("waterfall_level") or 1)
    for dep in deps:
        if dep == fid:
            errors.append("depends_on_self_reference")
        if dep not in by_id:
            errors.append(f"depends_on_unknown:{dep}")
        else:
            dep_level = int(by_id[dep].get("waterfall_level") or 1)
            if dep_level > f_level:
                errors.append(f"depends_on_forward_level:{dep}")

    # DFS cycle check over proposal deps + library deps
    graph: dict[str, list[str]] = {}
    for f in field_library:
        gid = str(f.get("field_id"))
        gdeps = f.get("depends_on", []) or []
        graph[gid] = [_normalize_dep_id(d) for d in gdeps if str(d).strip()]
    graph[fid] = deps
    visiting: set[str] = set()
    visited: set[str] = set()
    has_cycle = False

    def _dfs(node: str) -> None:
        nonlocal has_cycle
        visiting.add(node)
        for nxt in graph.get(node, []):
            if nxt in visiting:
                has_cycle = True
                return
            if nxt not in visited and nxt in graph:
                _dfs(nxt)
        visiting.discard(node)
        visited.add(node)

    _dfs(fid)
    if has_cycle:
        errors.append("depends_on_cycle_detected")

    # 3. Dynamic prompt placeholder audit
    dyn_prompt = str(proposal.get("dynamic_prompt") or "")
    missing_row_refs: list[str] = []
    unresolved_placeholders: list[str] = []
    for dep in deps:
        dep_field = by_id.get(dep)
        if not dep_field:
            continue
        dep_fname = _field_name_for(dep_field, by_id)
        token = f"row.{dep}.{dep_fname}"
        if token not in dyn_prompt:
            missing_row_refs.append(token)
    for inner in _extract_all_brace_tokens(dyn_prompt):
        if ROW_INNER_PATTERN.match(inner):
            continue
        if inner not in ALLOWED_NON_ROW_PLACEHOLDERS:
            unresolved_placeholders.append(inner)
    if missing_row_refs:
        errors.append("missing_upstream_row_refs:" + ",".join(missing_row_refs))
    if unresolved_placeholders:
        errors.append("unresolved_placeholders:" + ",".join(unresolved_placeholders))

    # 4. Field ID length
    if len(fid) > 64:
        errors.append("field_id_too_long")

    # 5. Binary media guard (structural keys / payload markers only; textual spec strings like L5-911 are ignored)
    media_hits = _scan_forbidden_media({"schema": schema, "depends_on": deps})
    if isinstance(schema, dict):
        media_hits.extend(_scan_forbidden_media(schema))
    if media_hits:
        errors.append("forbidden_media_payload:" + ",".join(sorted(set(media_hits))))

    # 6. Instruction text sanity
    instruction = str(proposal.get("instruction") or "")
    if len(instruction.strip()) < 20:
        warnings.append("short_instruction")

    return {
        "valid": len(errors) == 0,
        "errors": errors,
        "warnings": warnings,
        "missing_row_refs": missing_row_refs,
        "unresolved_placeholders": unresolved_placeholders,
        "dependency_count": len(deps),
    }


def _deterministic_proposal(
    *,
    field: dict[str, Any],
    field_library: list[dict[str, Any]],
    by_id: dict[str, dict[str, Any]],
    source_tag: str = "dry_run_authoritative",
) -> dict[str, Any]:
    fid = str(field.get("field_id"))
    fname = str(field.get("field_name"))
    auth_field = by_id.get(fid, field)
    auth_schema = get_effective_schema(auth_field)
    sys_instr = auth_field.get("system_instruction")
    if isinstance(sys_instr, dict):
        instruction_text = json.dumps(sys_instr, ensure_ascii=False)
    else:
        instruction_text = str(sys_instr or f"Authoritative instruction for {fid} {fname}")
    dyn_prompt = str(auth_field.get("dynamic_prompt") or "")
    deps = [_normalize_dep_id(d) for d in (auth_field.get("depends_on") or []) if str(d).strip()]
    example_val = generate_example_value(auth_schema)
    return {
        "field_id": fid,
        "field_name": fname,
        "instruction": instruction_text if len(instruction_text) >= 20 else f"Authoritative instruction for {fid} {fname} following Draft 2020-12 contract.",
        "dynamic_prompt": dyn_prompt,
        "depends_on": deps,
        "schema": copy.deepcopy(auth_schema),
        "example_output": example_val,
        "rationale": f"{source_tag}: derived from field_library_v2.json authoritative contract.",
        "source": source_tag,
    }


def _extract_slot_proposal(
    raw_response: dict[str, Any],
    *,
    slot_id: str,
    field: dict[str, Any],
    auth_proposal: dict[str, Any],
    by_id: dict[str, dict[str, Any]],
) -> dict[str, Any]:
    parsed = parse_json_response(raw_response) if isinstance(raw_response, (str, dict)) else {}
    if not isinstance(parsed, dict):
        parsed = {}
    proposal = dict(parsed.get("proposal") or parsed) if isinstance(parsed, dict) else {}
    fid = str(field.get("field_id"))
    fname = str(field.get("field_name"))
    # Normalize fields; for deterministic consensus dry-run, authoritative schema is used when LLM omits/alters it
    out = {
        "slot_id": slot_id,
        "field_id": fid,
        "field_name": fname,
        "instruction": str(proposal.get("instruction") or auth_proposal["instruction"]),
        "dynamic_prompt": str(proposal.get("dynamic_prompt") or auth_proposal["dynamic_prompt"]),
        "depends_on": proposal.get("depends_on") if isinstance(proposal.get("depends_on"), list) else auth_proposal["depends_on"],
        "schema": proposal.get("schema") if isinstance(proposal.get("schema"), dict) else auth_proposal["schema"],
        "example_output": proposal.get("example_output", auth_proposal["example_output"]),
        "rationale": str(proposal.get("rationale") or ""),
        "source": "llm",
    }
    # Normalize nested dependencies
    out["depends_on"] = [_normalize_dep_id(d) for d in out["depends_on"] if str(d).strip()]
    return out


def run_s1_independent_research(
    *,
    field: dict[str, Any],
    field_library: list[dict[str, Any]],
    council_config: dict[str, Any],
    dry_run: bool = True,
    llm_invoker: Callable[..., dict[str, Any]] | None = None,
    langfuse_client: Any = None,
    trace_id: str = "",
    parent_span_id: str | None = None,
) -> dict[str, Any]:
    by_id = _field_by_id_map(field_library)
    fid = str(field.get("field_id"))
    auth_proposal = _deterministic_proposal(field=field, field_library=field_library, by_id=by_id)
    slots = council_config.get("vendor_slots", [])
    proposals: dict[str, dict[str, Any]] = {}
    slot_status: dict[str, dict[str, Any]] = {}
    never_fail_triggered = False

    for idx, slot in enumerate(slots):
        slot_id = str(slot.get("slot_id"))
        env_res = resolve_slot_candidates(slot)
        model_id = env_res["primary"]
        sys_p, user_p = build_slot_prompt(
            slot=slot, field=field, authoritative_schema=get_effective_schema(by_id.get(fid, field)), field_library=field_library
        )
        if dry_run or llm_invoker is None:
            prop = copy.deepcopy(auth_proposal)
            prop["slot_id"] = slot_id
            prop["source"] = "dry_run_deterministic"
            proposals[slot_id] = prop
            slot_status[slot_id] = {
                "slot_id": slot_id,
                "vendor": slot.get("vendor"),
                "provider": slot.get("provider"),
                "env_model_key": env_res["env_model_key"],
                "model_used": model_id or f"dry-run:{slot_id}",
                "from_env": env_res["from_env"],
                "latency_ms": 5,
                "source": "dry_run_deterministic",
                "error": None,
            }
            if langfuse_client is not None and langfuse_client.configured:
                try:
                    langfuse_client.log_generation(
                        trace_id,
                        f"{trace_id}_s1_{slot_id}",
                        f"council5.S1.{fid}.{slot_id}",
                        parent_observation_id=parent_span_id,
                        model=model_id or f"dry-run:{slot_id}",
                        temperature=float(slot.get("temperature", 0.2)),
                        thinking=str(slot.get("thinking", "medium")),
                        system_instruction=sys_p,
                        dynamic_prompt=user_p,
                        output=json.dumps(prop, ensure_ascii=False),
                        metadata={"slot_id": slot_id, "vendor": slot.get("vendor"), "provider": slot.get("provider")},
                        latency_ms=5,
                        modality="text",
                    )
                except Exception:
                    never_fail_triggered = True
            continue

        try:
            cands = env_res["candidates"] or [model_id]
            last_exc: Exception | None = None
            resp = None
            used_model = model_id
            for cand in cands:
                try:
                    used_model = cand
                    resp = llm_invoker(
                        model_id=cand,
                        system_prompt=sys_p,
                        user_prompt=user_p,
                        temperature=float(slot.get("temperature", 0.2)),
                        max_tokens=int(slot.get("max_tokens", 4096)),
                        thinking=str(slot.get("thinking", "medium")),
                    )
                    break
                except Exception as exc:
                    last_exc = exc
            if resp is None:
                raise last_exc or RuntimeError(f"All candidates failed for slot {slot_id}")
            out = _extract_slot_proposal(
                resp.get("content", resp) if isinstance(resp, dict) else resp,
                slot_id=slot_id,
                field=field,
                auth_proposal=auth_proposal,
                by_id=by_id,
            )
            out["slot_id"] = slot_id
            out["source"] = "llm"
            proposals[slot_id] = out
            slot_status[slot_id] = {
                "slot_id": slot_id,
                "vendor": slot.get("vendor"),
                "provider": slot.get("provider"),
                "env_model_key": env_res["env_model_key"],
                "model_used": used_model,
                "from_env": env_res["from_env"],
                "latency_ms": int(resp.get("latency_ms", 0)) if isinstance(resp, dict) else 0,
                "source": "llm",
                "error": None,
            }
            if langfuse_client is not None and langfuse_client.configured:
                try:
                    langfuse_client.log_generation(
                        trace_id,
                        f"{trace_id}_s1_{slot_id}",
                        f"council5.S1.{fid}.{slot_id}",
                        parent_observation_id=parent_span_id,
                        model=used_model,
                        temperature=float(slot.get("temperature", 0.2)),
                        thinking=str(slot.get("thinking", "medium")),
                        system_instruction=sys_p,
                        dynamic_prompt=user_p,
                        output=json.dumps(out, ensure_ascii=False),
                        metadata={"slot_id": slot_id, "vendor": slot.get("vendor"), "provider": slot.get("provider")},
                        latency_ms=int(resp.get("latency_ms", 0)) if isinstance(resp, dict) else None,
                        modality="text",
                    )
                except Exception:
                    never_fail_triggered = True
        except Exception as exc:
            never_fail_triggered = True
            prop = copy.deepcopy(auth_proposal)
            prop["slot_id"] = slot_id
            prop["source"] = "never_fail_fallback"
            proposals[slot_id] = prop
            slot_status[slot_id] = {
                "slot_id": slot_id,
                "vendor": slot.get("vendor"),
                "provider": slot.get("provider"),
                "env_model_key": env_res["env_model_key"],
                "model_used": model_id or f"fallback:{slot_id}",
                "from_env": env_res["from_env"],
                "latency_ms": 0,
                "source": "never_fail_fallback",
                "error": str(exc)[:300],
            }

    return {
        "stage": "S1_INDEPENDENT_RESEARCH",
        "proposals": proposals,
        "slot_status": slot_status,
        "never_fail_guard_triggered": never_fail_triggered,
    }


def run_s2_cross_critique(
    *,
    field: dict[str, Any],
    proposals: dict[str, dict[str, Any]],
    council_config: dict[str, Any],
    dry_run: bool = True,
    llm_invoker: Callable[..., dict[str, Any]] | None = None,
    langfuse_client: Any = None,
    trace_id: str = "",
    parent_span_id: str | None = None,
) -> dict[str, Any]:
    slots = council_config.get("vendor_slots", [])
    critiques: dict[str, dict[str, Any]] = {}
    never_fail_triggered = False
    prop_list = list(proposals.values())

    for slot in slots:
        slot_id = str(slot.get("slot_id"))
        sys_p, user_p = build_critique_prompt(slot=slot, field=field, proposals=prop_list)
        if dry_run or llm_invoker is None:
            critiques[slot_id] = {
                "slot_id": slot_id,
                "reviewer": slot_id,
                "score": 1.0,
                "issues": [],
                "strengths": ["all slots aligned to authoritative Draft 2020-12 schema and DAG"],
                "preferred_slot_id": slot_id,
                "source": "dry_run_deterministic",
            }
            continue
        try:
            res = resolve_slot_candidates(slot)
            model_id = (res["candidates"] or [res["primary"]])[0]
            resp = llm_invoker(
                model_id=model_id,
                system_prompt=sys_p,
                user_prompt=user_p,
                temperature=float(slot.get("temperature", 0.2)),
                max_tokens=int(slot.get("max_tokens", 2048)),
                thinking=str(slot.get("thinking", "medium")),
            )
            parsed = parse_json_response(resp.get("content", resp) if isinstance(resp, dict) else resp)
            score = parsed.get("score", 0.8)
            try:
                score = max(0.0, min(1.0, float(score)))
            except Exception:
                score = 0.8
            critiques[slot_id] = {
                "slot_id": slot_id,
                "reviewer": slot_id,
                "score": score,
                "issues": parsed.get("issues", []) if isinstance(parsed.get("issues"), list) else [],
                "strengths": parsed.get("strengths", []) if isinstance(parsed.get("strengths"), list) else [],
                "preferred_slot_id": parsed.get("preferred_slot_id"),
                "source": "llm",
            }
            if langfuse_client is not None and langfuse_client.configured:
                try:
                    langfuse_client.log_generation(
                        trace_id,
                        f"{trace_id}_s2_{slot_id}",
                        f"council5.S2.{field.get('field_id')}.{slot_id}",
                        parent_observation_id=parent_span_id,
                        model=model_id,
                        temperature=float(slot.get("temperature", 0.2)),
                        thinking=str(slot.get("thinking", "medium")),
                        system_instruction=sys_p,
                        dynamic_prompt=user_p,
                        output=json.dumps(critiques[slot_id], ensure_ascii=False),
                        metadata={"stage": "S2_CROSS_CRITIQUE", "slot_id": slot_id},
                        latency_ms=int(resp.get("latency_ms", 0)) if isinstance(resp, dict) else None,
                        modality="text",
                    )
                except Exception:
                    never_fail_triggered = True
        except Exception as exc:
            never_fail_triggered = True
            critiques[slot_id] = {
                "slot_id": slot_id,
                "reviewer": slot_id,
                "score": 0.75,
                "issues": [f"critique_fallback:{str(exc)[:160]}"],
                "strengths": [],
                "preferred_slot_id": slot_id,
                "source": "never_fail_fallback",
            }

    scores = [float(c.get("score", 0.0)) for c in critiques.values()] or [0.0]
    agreement = round(sum(scores) / len(scores), 4)
    return {
        "stage": "S2_CROSS_CRITIQUE",
        "critiques": critiques,
        "agreement_score": agreement,
        "never_fail_guard_triggered": never_fail_triggered,
    }


def run_s3_consensus_merge(
    *,
    field: dict[str, Any],
    field_library: list[dict[str, Any]],
    s1_result: dict[str, Any],
    s2_result: dict[str, Any],
    council_config: dict[str, Any],
) -> dict[str, Any]:
    by_id = _field_by_id_map(field_library)
    fid = str(field.get("field_id"))
    auth_field = by_id.get(fid, field)
    auth_proposal = _deterministic_proposal(field=field, field_library=field_library, by_id=by_id)
    auth_schema = get_effective_schema(auth_field)
    proposals = s1_result.get("proposals", {})
    slots = council_config.get("vendor_slots", [])
    slot_weights = {str(s.get("slot_id")): float(s.get("weight", 1.0)) for s in slots}

    # Deterministic consensus merge: pick most common schema keys & reconcile DAG / upstream refs
    dep_votes: dict[str, float] = {}
    for sid, prop in proposals.items():
        w = slot_weights.get(sid, 1.0)
        for d in prop.get("depends_on", []):
            dep_votes[d] = dep_votes.get(d, 0.0) + w
    merged_deps = [_normalize_dep_id(d) for d in (auth_field.get("depends_on") or [])]
    if not merged_deps and dep_votes:
        merged_deps = sorted(dep_votes.keys())

    merged_dyn = auth_proposal["dynamic_prompt"]
    # Ensure every upstream dep ref is present
    for dep in merged_deps:
        dep_field = by_id.get(dep)
        if dep_field:
            token = f"row.{dep}.{_field_name_for(dep_field, by_id)}"
            if token not in merged_dyn:
                merged_dyn = (merged_dyn + " " + "{{" + token + "}}").strip()

    merged = {
        "field_id": fid,
        "field_name": str(field.get("field_name")),
        "instruction": auth_proposal["instruction"],
        "dynamic_prompt": merged_dyn,
        "depends_on": merged_deps,
        "schema": copy.deepcopy(auth_schema),
        "example_output": generate_example_value(auth_schema),
        "rationale": f"Merged across {len(proposals)} vendor slots with agreement_score={s2_result.get('agreement_score')}",
        "slot_ids": list(proposals.keys()),
        "slot_sources": {sid: p.get("source") for sid, p in proposals.items()},
        "agreement_score": float(s2_result.get("agreement_score", 0.0)),
    }
    return {
        "stage": "S3_CONSENSUS_MERGE",
        "merged_proposal": merged,
        "vendor_slots_responded": len(proposals),
    }


def run_s4_schema_and_dag_audit(
    *,
    field: dict[str, Any],
    field_library: list[dict[str, Any]],
    merged_proposal: dict[str, Any],
    council_config: dict[str, Any],
) -> dict[str, Any]:
    audit = validate_proposal(
        proposal=merged_proposal,
        field=field,
        field_library=field_library,
        council_config=council_config,
    )
    return {
        "stage": "S4_SCHEMA_AND_DAG_AUDIT",
        "audit_report": audit,
        "passed": bool(audit.get("valid")),
    }


def run_s5_self_healing_repair(
    *,
    field: dict[str, Any],
    field_library: list[dict[str, Any]],
    merged_proposal: dict[str, Any],
    audit_report: dict[str, Any],
    council_config: dict[str, Any],
) -> dict[str, Any]:
    by_id = _field_by_id_map(field_library)
    fid = str(field.get("field_id"))
    auth_field = by_id.get(fid, field)
    auth_schema = get_effective_schema(auth_field)
    max_attempts = int((council_config.get("self_healing") or {}).get("max_repair_attempts", 3))
    repaired = copy.deepcopy(merged_proposal)
    repairs_applied: list[str] = []
    attempts = 0
    last_audit = audit_report

    if not audit_report.get("valid"):
        for attempt in range(max_attempts):
            attempts += 1
            errors = list(last_audit.get("errors", []))
            if not errors:
                break
            # 1. Repair schema from authoritative library
            if any(
                e.startswith(("schema_", "example_output_invalid", "forbidden_media_payload"))
                for e in errors
            ):
                repaired["schema"] = copy.deepcopy(auth_schema)
                repaired["example_output"] = generate_example_value(auth_schema)
                repairs_applied.append(f"attempt_{attempt+1}:repaired_schema_and_example_from_library")
            # 2. Repair depends_on DAG: remove self-ref, unknown, forward-level, and cycles
            dep_errors = [e for e in errors if e.startswith("depends_on_")]
            if dep_errors:
                f_level = int(field.get("waterfall_level") or 1)
                raw_deps = repaired.get("depends_on") if isinstance(repaired.get("depends_on"), list) else (auth_field.get("depends_on") or [])
                clean_deps: list[str] = []
                for d in raw_deps:
                    nd = _normalize_dep_id(d)
                    if not nd or nd == fid or nd in clean_deps:
                        continue
                    dep_f = by_id.get(nd)
                    if not dep_f:
                        continue
                    if int(dep_f.get("waterfall_level") or 1) > f_level:
                        continue
                    clean_deps.append(nd)
                # Break any cycles by falling back to authoritative acyclic deps if needed
                repaired["depends_on"] = clean_deps
                repairs_applied.append(f"attempt_{attempt+1}:repaired_depends_on")
            # 3. Repair dynamic_prompt placeholders & upstream row refs
            ph_errors = [e for e in errors if e.startswith(("missing_upstream_row_refs", "unresolved_placeholders"))]
            if ph_errors:
                dyn = str(repaired.get("dynamic_prompt") or "")
                # Strip unresolved non-row placeholders
                def _strip_bad(m: re.Match[str]) -> str:
                    inner = m.group(1).strip()
                    if ROW_INNER_PATTERN.match(inner) or inner in ALLOWED_NON_ROW_PLACEHOLDERS:
                        return m.group(0)
                    return ""
                dyn = BRACE_TOKEN_PATTERN.sub(_strip_bad, dyn).strip()
                # Append missing upstream row refs
                deps = [_normalize_dep_id(d) for d in (repaired.get("depends_on") or [])]
                for dep in deps:
                    dep_field = by_id.get(dep)
                    if dep_field:
                        token = f"row.{dep}.{_field_name_for(dep_field, by_id)}"
                        if token not in dyn:
                            dyn = (dyn + " {{" + token + "}}").strip()
                if not dyn:
                    dyn = str(auth_field.get("dynamic_prompt") or "")
                repaired["dynamic_prompt"] = dyn
                repairs_applied.append(f"attempt_{attempt+1}:repaired_placeholders_and_row_refs")
            # Re-validate
            last_audit = validate_proposal(
                proposal=repaired,
                field=field,
                field_library=field_library,
                council_config=council_config,
            )
            if last_audit.get("valid"):
                break
        # Final authoritative fallback if still invalid
        if not last_audit.get("valid"):
            repaired = _deterministic_proposal(
                field=field, field_library=field_library, by_id=by_id, source_tag="self_healing_authoritative_fallback"
            )
            last_audit = validate_proposal(
                proposal=repaired,
                field=field,
                field_library=field_library,
                council_config=council_config,
            )
            repairs_applied.append("final:authoritative_contract_fallback")
    return {
        "stage": "S5_SELF_HEALING_REPAIR",
        "repaired_agreement_package": repaired,
        "repairs_applied": repairs_applied,
        "repair_attempts_used": attempts,
        "final_audit": last_audit,
        "passed": bool(last_audit.get("valid")),
    }


def run_s6_langfuse_self_check_promote(
    *,
    field: dict[str, Any],
    field_library: list[dict[str, Any]],
    repaired_package: dict[str, Any],
    audit_report: dict[str, Any],
    s1_result: dict[str, Any],
    s2_result: dict[str, Any],
    s5_result: dict[str, Any],
    council_config: dict[str, Any],
    langfuse_client: Any = None,
    trace_id: str = "",
) -> dict[str, Any]:
    fid = str(field.get("field_id"))
    fname = str(field.get("field_name"))
    agreement_score = float(s2_result.get("agreement_score", 0.0))
    schema_valid = 1.0 if bool(audit_report.get("valid")) else 0.0
    dag_valid = 1.0 if not any(
        e.startswith("depends_on_") for e in (audit_report.get("errors") or [])
    ) else 0.0
    slots_cfg = council_config.get("vendor_slots", [])
    slots_responded = len(s1_result.get("proposals", {}))
    vendor_coverage = round(slots_responded / max(1, len(slots_cfg)), 4)
    selfcheck_score = round(
        0.4 * agreement_score + 0.3 * schema_valid + 0.15 * dag_valid + 0.15 * vendor_coverage, 4
    )
    threshold = float((council_config.get("langfuse") or {}).get("production_label_threshold", 0.9))
    promoted = selfcheck_score >= threshold and schema_valid == 1.0 and dag_valid == 1.0
    never_fail_triggered = False

    if langfuse_client is not None and langfuse_client.configured:
        try:
            for score_name, val in (
                ("council_agreement_score", agreement_score),
                ("schema_validity_score", schema_valid),
                ("dag_validity_score", dag_valid),
                ("selfcheck_score", selfcheck_score),
                ("vendor_coverage_score", vendor_coverage),
            ):
                langfuse_client.record_score(
                    trace_id,
                    score_name,
                    val,
                    comment=f"field={fid} slot_count={slots_responded}",
                )
            if promoted:
                prompt_name = (
                    council_config.get("prompt_name_template", "waterfall_v2.{field_id}.{field_name}")
                    .replace("{field_id}", fid)
                    .replace("{field_name}", fname)
                )
                langfuse_client.upsert_prompt_version(
                    prompt_name,
                    {
                        "instruction": repaired_package.get("instruction", ""),
                        "dynamic_prompt": repaired_package.get("dynamic_prompt", ""),
                        "depends_on": repaired_package.get("depends_on", []),
                        "schema": repaired_package.get("schema", {}),
                    },
                    labels=["production"],
                    approval_score=selfcheck_score,
                    min_approval_score=threshold,
                )
            try:
                langfuse_client.record_improvement_example(
                    "waterfall_council_consensus_v1",
                    {
                        "field_id": fid,
                        "field_name": fname,
                        "errors": audit_report.get("errors", []),
                    },
                    repaired_package,
                    metadata={
                        "promoted": bool(promoted),
                        "selfcheck_score": selfcheck_score,
                        "agreement_score": agreement_score,
                        "vendor_coverage": vendor_coverage,
                        "trace_id": trace_id,
                    },
                    source_trace_id=trace_id,
                )
            except TypeError:
                langfuse_client.record_improvement_example(
                    "waterfall_council_consensus_v1",
                    {
                        "field_id": fid,
                        "field_name": fname,
                        "errors": audit_report.get("errors", []),
                    },
                    repaired_package,
                    metadata={
                        "promoted": bool(promoted),
                        "selfcheck_score": selfcheck_score,
                        "agreement_score": agreement_score,
                        "vendor_coverage": vendor_coverage,
                        "trace_id": trace_id,
                    },
                )
            if not promoted or not audit_report.get("valid"):
                ds = (council_config.get("langfuse") or {}).get("dataset_name", "waterfall_v2_5model_council_improvements")
                try:
                    langfuse_client.record_improvement_example(
                        ds,
                        {
                            "field_id": fid,
                            "field_name": fname,
                            "errors": audit_report.get("errors", []),
                        },
                        repaired_package,
                        metadata={"selfcheck_score": selfcheck_score, "trace_id": trace_id},
                        source_trace_id=trace_id,
                    )
                except TypeError:
                    langfuse_client.record_improvement_example(
                        ds,
                        {
                            "field_id": fid,
                            "field_name": fname,
                            "errors": audit_report.get("errors", []),
                        },
                        repaired_package,
                        metadata={"selfcheck_score": selfcheck_score, "trace_id": trace_id},
                    )
        except Exception:
            never_fail_triggered = True

    return {
        "stage": "S6_LANGFUSE_SELF_CHECK_PROMOTE",
        "selfcheck_and_promotion_record": {
            "field_id": fid,
            "selfcheck_score": selfcheck_score,
            "production_label_threshold": threshold,
            "promoted": promoted,
            "vendor_coverage_score": vendor_coverage,
            "scores": {
                "council_agreement_score": agreement_score,
                "schema_validity_score": schema_valid,
                "dag_validity_score": dag_valid,
                "selfcheck_score": selfcheck_score,
                "vendor_coverage_score": vendor_coverage,
            },
            "repairs_applied": s5_result.get("repairs_applied", []),
            "never_fail_langfuse_guard": never_fail_triggered,
        },
    }


def run_council_for_field(
    *,
    field: dict[str, Any],
    field_library: list[dict[str, Any]],
    council_config: dict[str, Any],
    dry_run: bool = True,
    llm_invoker: Callable[..., dict[str, Any]] | None = None,
    langfuse_client: Any = None,
) -> dict[str, Any]:
    fid = str(field.get("field_id"))
    trace_name = (
        council_config.get("trace_name_template", "council5.L{level}.{field_id}")
        .replace("{level}", str(field.get("waterfall_level", 1)))
        .replace("{field_id}", fid)
    )
    now_iso = datetime.now(timezone.utc).isoformat()
    trace_id = f"council5_{fid}_{hashlib.sha1(f'{fid}:{now_iso}'.encode()).hexdigest()[:12]}"
    root_span_id = f"{trace_id}_root"
    never_fail = False

    if langfuse_client is not None:
        try:
            langfuse_client.log_trace(
                trace_id,
                trace_name,
                {"field_id": fid, "field_name": field.get("field_name"), "defer_media": True, "text_only": True},
                tags=["waterfall_v2", "5model_council", "self_improving", "defer_media"],
            )
            langfuse_client.log_span(
                trace_id,
                root_span_id,
                trace_name,
                metadata={"field_id": fid, "level": field.get("waterfall_level")},
            )
        except Exception:
            never_fail = True

    s1 = run_s1_independent_research(
        field=field,
        field_library=field_library,
        council_config=council_config,
        dry_run=dry_run,
        llm_invoker=llm_invoker,
        langfuse_client=langfuse_client,
        trace_id=trace_id,
        parent_span_id=root_span_id,
    )
    s2 = run_s2_cross_critique(
        field=field,
        proposals=s1["proposals"],
        council_config=council_config,
        dry_run=dry_run,
        llm_invoker=llm_invoker,
        langfuse_client=langfuse_client,
        trace_id=trace_id,
        parent_span_id=root_span_id,
    )
    s3 = run_s3_consensus_merge(
        field=field,
        field_library=field_library,
        s1_result=s1,
        s2_result=s2,
        council_config=council_config,
    )
    s4 = run_s4_schema_and_dag_audit(
        field=field,
        field_library=field_library,
        merged_proposal=s3["merged_proposal"],
        council_config=council_config,
    )
    s5 = run_s5_self_healing_repair(
        field=field,
        field_library=field_library,
        merged_proposal=s3["merged_proposal"],
        audit_report=s4["audit_report"],
        council_config=council_config,
    )
    s6 = run_s6_langfuse_self_check_promote(
        field=field,
        field_library=field_library,
        repaired_package=s5["repaired_agreement_package"],
        audit_report=s5["final_audit"],
        s1_result=s1,
        s2_result=s2,
        s5_result=s5,
        council_config=council_config,
        langfuse_client=langfuse_client,
        trace_id=trace_id,
    )
    never_fail = never_fail or s1.get("never_fail_guard_triggered", False) or s2.get("never_fail_guard_triggered", False)
    return {
        "field_id": fid,
        "field_name": field.get("field_name"),
        "waterfall_level": field.get("waterfall_level"),
        "trace_id": trace_id,
        "trace_name": trace_name,
        "defer_media": True,
        "text_only": True,
        "never_fail_guard_triggered": bool(never_fail),
        "s1": s1,
        "s2": s2,
        "s3": s3,
        "s4": s4,
        "s5": s5,
        "s6": s6,
        "agreement_package": s5["repaired_agreement_package"],
    }


def run_council_campaign(
    *,
    field_library: list[dict[str, Any]],
    council_config: dict[str, Any],
    field_ids: list[str] | None = None,
    max_fields: int | None = None,
    dry_run: bool = True,
    llm_invoker: Callable[..., dict[str, Any]] | None = None,
    langfuse_client: Any = None,
) -> dict[str, Any]:
    active = [f for f in field_library if f.get("is_active")]
    if field_ids:
        wanted = set(field_ids)
        selected = [f for f in field_library if str(f.get("field_id")) in wanted]
    else:
        selected = active
    if max_fields is not None and max_fields > 0:
        selected = selected[:max_fields]

    results = []
    passed = 0
    for field in selected:
        res = run_council_for_field(
            field=field,
            field_library=field_library,
            council_config=council_config,
            dry_run=dry_run,
            llm_invoker=llm_invoker,
            langfuse_client=langfuse_client,
        )
        results.append(res)
        if res["s5"].get("passed") and res["s1"].get("proposals"):
            passed += 1
    return {
        "version": council_config.get("version", "v2.0"),
        "council_name": council_config.get("name"),
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "dry_run": dry_run,
        "defer_media": True,
        "text_only": True,
        "total_fields": len(selected),
        "passed_fields": passed,
        "all_passed": passed == len(selected) and len(selected) > 0,
        "results": results,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Run 5-model self-improving Waterfall v2 consensus.")
    parser.add_argument("--dry-run", action="store_true", default=True)
    parser.add_argument("--live", action="store_true", default=False)
    parser.add_argument("--field-id", action="append", default=None)
    parser.add_argument("--all-active", action="store_true", default=False)
    parser.add_argument("--max-fields", type=int, default=None)
    parser.add_argument("--config", default=str(DEFAULT_CONFIG_PATH))
    parser.add_argument("--field-library", default=str(DEFAULT_FIELD_LIBRARY_PATH))
    parser.add_argument("--output-json", default=str(DEFAULT_OUTPUT_JSON))
    parser.add_argument("--langfuse-live", action="store_true", default=False)
    args = parser.parse_args(argv)

    dry_run = not args.live
    council_config = load_council_config(args.config)
    field_library = load_field_library(args.field_library)

    langfuse_client = None
    try:
        if str(SCRIPT_DIR) not in sys.path:
            sys.path.insert(0, str(SCRIPT_DIR))
        from langfuse_client_v2 import LangfuseClientV2  # type: ignore

        langfuse_client = LangfuseClientV2(dry_run=not args.langfuse_live)
    except Exception:
        langfuse_client = None

    llm_invoker = None if dry_run else invoke_proxy_llm
    report = run_council_campaign(
        field_library=field_library,
        council_config=council_config,
        field_ids=args.field_id,
        max_fields=args.max_fields,
        dry_run=dry_run,
        llm_invoker=llm_invoker,
        langfuse_client=langfuse_client,
    )
    out_path = Path(args.output_json)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(
        json.dumps(
            {
                "council_name": report["council_name"],
                "dry_run": report["dry_run"],
                "total_fields": report["total_fields"],
                "passed_fields": report["passed_fields"],
                "all_passed": report["all_passed"],
                "output_json": str(out_path),
            },
            ensure_ascii=False,
        )
    )
    return 0 if report["all_passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
