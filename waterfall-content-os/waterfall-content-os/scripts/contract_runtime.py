#!/usr/bin/env python3
"""Runtime contract enforcement and deterministic gates for Waterfall Content OS.

Provides clean, stdlib-only primitives ready for Wave 2 integration into
`run_enterprise_waterfall_7stage.py`:
  - `build_contract_prompt(column_spec, state)` reading strictly `input_contract.reads`
  - `check_contract_inputs(column_spec, state)` returning `INSUFFICIENT_INPUT` without
    calling any model when a required read is missing or upstream is insufficient
  - `validate_contract_output(column_spec, output)` against `output_contract.json_schema`
  - Code-enforced deterministic gates:
      * `enforce_l6_502_no_publish(output)`
      * `compute_l4_909_rhythm(text)` delegating to `waterfall-contracts/harness/rhythm.py`
      * `build_l1_000_passthrough(initial_inputs)`
"""

from __future__ import annotations

import copy
import hashlib
import importlib.util
import json
import re
from pathlib import Path
from typing import Any

try:
    import jsonschema  # type: ignore
except ImportError:  # pragma: no cover - stdlib fallback is always active
    jsonschema = None

SCRIPT_DIR = Path(__file__).resolve().parent
APP_ROOT = SCRIPT_DIR.parent
REPO_ROOT = APP_ROOT.parent.parent
HARNESS_RHYTHM_PATH = REPO_ROOT / "waterfall-contracts" / "harness" / "rhythm.py"

INSUFFICIENT = "INSUFFICIENT_INPUT"
NOT_PROVIDED = "(not provided)"

_FIELD_ID_RE = re.compile(r"^L\d+-\d+$")
_TOKEN_RE = re.compile(r"\{\{([^{}]*)\}\}")
_KNOWN_SCHEMA_TYPES = ("object", "array", "string", "number", "integer", "boolean", "null")

_RHYTHM_MODULE: Any = None


def _load_rhythm_module() -> Any:
    """Load `waterfall-contracts/harness/rhythm.py` without mutating `sys.path`."""
    global _RHYTHM_MODULE
    if _RHYTHM_MODULE is not None:
        return _RHYTHM_MODULE
    if not HARNESS_RHYTHM_PATH.is_file():
        raise FileNotFoundError(f"Missing deterministic rhythm module: {HARNESS_RHYTHM_PATH}")
    spec = importlib.util.spec_from_file_location("waterfall_contracts_harness_rhythm", HARNESS_RHYTHM_PATH)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"Unable to load rhythm module from {HARNESS_RHYTHM_PATH}")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    _RHYTHM_MODULE = mod
    return mod


def _get_reads(column_spec: dict[str, Any]) -> list[dict[str, Any]]:
    ic = column_spec.get("input_contract")
    if isinstance(ic, dict) and isinstance(ic.get("reads"), list):
        return list(ic["reads"])
    reads = column_spec.get("reads")
    if isinstance(reads, list):
        return list(reads)
    return []


def _get_output_schema(column_spec: dict[str, Any]) -> dict[str, Any] | None:
    oc = column_spec.get("output_contract")
    if isinstance(oc, dict) and isinstance(oc.get("json_schema"), dict):
        return oc["json_schema"]
    oschema = column_spec.get("output_schema")
    if isinstance(oschema, dict):
        return oschema
    return None


def _is_empty(value: Any) -> bool:
    """None, '', [] and {} are empty; 0 and False are not."""
    if value is None:
        return True
    if isinstance(value, (str, list, dict)):
        return len(value) == 0
    return False


def _extract_context(state: dict[str, Any] | None) -> tuple[dict[str, Any], dict[str, Any], dict[str, Any], dict[str, Any]]:
    """Extract `(fields_map, research_brief, user_input, initial_inputs)` from runner or flat state."""
    st = state if isinstance(state, dict) else {}
    fields_map: dict[str, Any] = {}
    if isinstance(st.get("fields"), dict):
        fields_map.update(st["fields"])
    for key, val in st.items():
        if isinstance(key, str) and _FIELD_ID_RE.match(key) and key not in fields_map:
            fields_map[key] = val

    initial_inputs = st.get("initial_inputs") if isinstance(st.get("initial_inputs"), dict) else {}
    user_input = st.get("user_input") if isinstance(st.get("user_input"), dict) else initial_inputs

    if isinstance(st.get("research_brief"), dict):
        research_brief = st["research_brief"]
    elif isinstance(initial_inputs.get("research_brief"), dict):
        research_brief = initial_inputs["research_brief"]
    else:
        research_brief = {}

    return fields_map, research_brief, user_input, initial_inputs


def _resolve_in_node(node: Any, parts: list[str]) -> tuple[bool, Any]:
    cur = node
    for part in parts:
        if isinstance(cur, dict) and part in cur:
            cur = cur[part]
        else:
            return False, None
    return True, cur


def _resolve_ref(
    ref: str,
    fields_map: dict[str, Any],
    research_brief: dict[str, Any],
    user_input: dict[str, Any],
    initial_inputs: dict[str, Any],
) -> tuple[bool, Any]:
    parts = ref.split(".")
    if len(parts) < 2 or not all(parts):
        return False, None
    root, sub = parts[0], parts[1:]

    if root == "research_brief":
        return _resolve_in_node(research_brief, sub)
    if root == "user_input":
        found, val = _resolve_in_node(user_input, sub)
        if found:
            return True, val
        if initial_inputs and initial_inputs is not user_input:
            return _resolve_in_node(initial_inputs, sub)
        return False, None
    if root in fields_map:
        return _resolve_in_node(fields_map[root], sub)
    return False, None


def _upstream_insufficient_roots(reads: list[dict[str, Any]], fields_map: dict[str, Any]) -> set[str]:
    roots: set[str] = set()
    for read in reads:
        ref = str(read.get("ref") or "")
        root = ref.split(".")[0]
        if not _FIELD_ID_RE.match(root) or root not in fields_map:
            continue
        upstream_out = fields_map[root]
        if isinstance(upstream_out, dict) and upstream_out.get("status") == INSUFFICIENT:
            roots.add(root)
    return roots


def _evaluate_reads(
    column_spec: dict[str, Any],
    state: dict[str, Any] | None,
) -> tuple[dict[str, Any], list[str], list[str]]:
    reads = _get_reads(column_spec)
    fields_map, research_brief, user_input, initial_inputs = _extract_context(state)
    insufficient_roots = _upstream_insufficient_roots(reads, fields_map)

    resolved_reads: dict[str, Any] = {}
    missing_required: list[str] = []

    for read in reads:
        ref = str(read.get("ref") or "")
        if not ref:
            continue
        root = ref.split(".")[0]
        if root in insufficient_roots:
            usable = False
            value = None
        else:
            found, value = _resolve_ref(ref, fields_map, research_brief, user_input, initial_inputs)
            usable = found and not _is_empty(value)

        if usable:
            resolved_reads[ref] = copy.deepcopy(value)
        elif read.get("required") and ref not in missing_required:
            missing_required.append(ref)

    return resolved_reads, missing_required, sorted(insufficient_roots)


def _render_value(value: Any) -> str:
    if isinstance(value, str):
        return value
    return json.dumps(value, separators=(",", ":"), ensure_ascii=False)


def _build_system_text(column_spec: dict[str, Any]) -> str:
    si = column_spec.get("system_instruction") or {}
    schema = _get_output_schema(column_spec) or {}
    lines: list[str] = []

    role = si.get("role") or si.get("objective") or ""
    if role:
        lines.append(str(role))

    rules = si.get("rules") or si.get("must_do") or []
    if rules:
        lines.append("")
        lines.append("Rules:")
        lines.extend(f"{idx}. {rule}" for idx, rule in enumerate(rules, start=1))

    output_rule = si.get("output_rule")
    if output_rule:
        lines.append("")
        lines.append(str(output_rule))

    lines.append("")
    lines.append("Output schema: " + json.dumps(schema, separators=(",", ":"), ensure_ascii=False))
    system_text = "\n".join(lines)
    if "{{" in system_text:
        raise ValueError("system_instruction must not contain {{...}} tokens")
    return system_text


def build_contract_prompt(column_spec: dict[str, Any], state: dict[str, Any] | None) -> dict[str, Any]:
    """Build `{system, user, missing_required, used_refs, upstream_insufficient, resolved_reads}` from `reads` only.

    Matches `waterfall-contracts/harness/prompt.py`: only refs listed in `input_contract.reads`
    may appear in `dynamic_prompt`, whole upstream objects are never dumped into the prompt, and
    reads from an `INSUFFICIENT_INPUT` upstream column resolve as `"(not provided)"`.
    """
    reads = _get_reads(column_spec)
    read_refs = {str(r.get("ref") or "") for r in reads if r.get("ref")}
    resolved_reads, missing_required, upstream_insufficient = _evaluate_reads(column_spec, state)

    used_refs: list[str] = []
    dynamic_prompt = str(column_spec.get("dynamic_prompt") or "")

    def _substitute(match: re.Match[str]) -> str:
        raw_tok = match.group(1).strip()
        ref = raw_tok[4:] if raw_tok.startswith("row.") else raw_tok
        if ref not in read_refs:
            raise ValueError(f"token {match.group(0)} is not listed in reads")
        if ref not in resolved_reads:
            return NOT_PROVIDED
        if ref not in used_refs:
            used_refs.append(ref)
        return _render_value(resolved_reads[ref])

    user_text = _TOKEN_RE.sub(_substitute, dynamic_prompt)
    return {
        "system": _build_system_text(column_spec),
        "user": user_text,
        "missing_required": missing_required,
        "used_refs": used_refs,
        "upstream_insufficient": upstream_insufficient,
        "resolved_reads": resolved_reads,
    }


def _empty_for_schema(schema: Any) -> Any:
    if not isinstance(schema, dict):
        return None
    kind = schema.get("type")
    if kind is None:
        if "properties" not in schema:
            return None
        kind = "object"
    enum = schema.get("enum")
    if isinstance(enum, list) and enum:
        for candidate in (None, "", "unknown"):
            if candidate in enum:
                return candidate
        return enum[0]
    if not isinstance(kind, str):
        if "null" in kind:
            return None
        kind = kind[0] if kind else None
    if kind == "string":
        return ""
    if kind == "array":
        return []
    if kind == "object":
        return _fill_empty_object(schema, {})
    if kind in ("integer", "number"):
        return 0
    if kind == "boolean":
        return False
    return None


def _fill_empty_object(schema: dict[str, Any], overrides: dict[str, Any]) -> dict[str, Any]:
    properties = schema.get("properties") if isinstance(schema.get("properties"), dict) else {}
    result: dict[str, Any] = {}
    for key in schema.get("required") or []:
        result[key] = _empty_for_schema(properties.get(key, {}))
    result.update(overrides)
    return result


def check_contract_inputs(column_spec: dict[str, Any], state: dict[str, Any] | None) -> dict[str, Any] | None:
    """Return a schema-valid `INSUFFICIENT_INPUT` payload without calling a model if required inputs fail.

    Returns `None` when every required read in `input_contract.reads` resolves to a non-empty
    value whose upstream `field_id` did not return `INSUFFICIENT_INPUT`.
    """
    _, missing_required, _ = _evaluate_reads(column_spec, state)
    if not missing_required:
        return None

    schema = _get_output_schema(column_spec)
    if isinstance(schema, dict):
        payload = _fill_empty_object(schema, {"status": INSUFFICIENT, "missing": list(missing_required)})
    else:
        payload = {"status": INSUFFICIENT, "missing": list(missing_required)}

    if column_spec.get("field_id") == "L6-502":
        payload["blocking_reasons"] = [
            {"source_ref": ref, "reason": "required input missing"} for ref in missing_required
        ]
        payload = enforce_l6_502_no_publish(payload)

    return payload


def _is_number(value: Any) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def _is_type(value: Any, name: str) -> bool:
    if name == "object":
        return isinstance(value, dict)
    if name == "array":
        return isinstance(value, list)
    if name == "string":
        return isinstance(value, str)
    if name == "number":
        return _is_number(value)
    if name == "integer":
        if isinstance(value, bool):
            return False
        if isinstance(value, int):
            return True
        return isinstance(value, float) and value.is_integer()
    if name == "boolean":
        return isinstance(value, bool)
    if name == "null":
        return value is None
    raise ValueError(f"unknown schema type: {name!r}")


def _type_name(value: Any) -> str:
    if value is None:
        return "null"
    if isinstance(value, bool):
        return "boolean"
    if isinstance(value, int):
        return "integer"
    if isinstance(value, float):
        return "number"
    if isinstance(value, str):
        return "string"
    if isinstance(value, list):
        return "array"
    return "object"


def _schema_equal(a: Any, b: Any) -> bool:
    if isinstance(a, bool) or isinstance(b, bool):
        return isinstance(a, bool) and isinstance(b, bool) and a == b
    if _is_number(a) and _is_number(b):
        return a == b
    if isinstance(a, list) and isinstance(b, list):
        return len(a) == len(b) and all(_schema_equal(x, y) for x, y in zip(a, b))
    if isinstance(a, dict) and isinstance(b, dict):
        return a.keys() == b.keys() and all(_schema_equal(a[k], b[k]) for k in a)
    return type(a) is type(b) and a == b


def _stdlib_validate(instance: Any, schema: Any, path: str = "$") -> list[str]:
    if schema is True:
        return []
    if schema is False:
        return [f"{path}: no value is allowed here"]
    if not isinstance(schema, dict):
        return [f"{path}: invalid schema object"]

    types = schema.get("type")
    if types is not None:
        names = [types] if isinstance(types, str) else list(types)
        for name in names:
            if name not in _KNOWN_SCHEMA_TYPES:
                return [f"{path}: unknown schema type {name!r}"]
        if not any(_is_type(instance, n) for n in names):
            expected = " or ".join(names)
            return [f"{path}: expected type {expected}, got {_type_name(instance)}"]

    errors: list[str] = []

    if "const" in schema and not _schema_equal(instance, schema["const"]):
        errors.append(f"{path}: value does not match const {schema['const']!r}")

    if "enum" in schema and not any(_schema_equal(instance, e) for e in schema["enum"]):
        errors.append(f"{path}: value {instance!r} is not in enum")

    if isinstance(instance, str):
        if "minLength" in schema and len(instance) < schema["minLength"]:
            errors.append(f"{path}: string shorter than minLength {schema['minLength']}")
        if "maxLength" in schema and len(instance) > schema["maxLength"]:
            errors.append(f"{path}: string longer than maxLength {schema['maxLength']}")
        if "pattern" in schema and re.search(schema["pattern"], instance) is None:
            errors.append(f"{path}: string does not match pattern {schema['pattern']!r}")

    if _is_number(instance):
        if "minimum" in schema and instance < schema["minimum"]:
            errors.append(f"{path}: {instance} is below minimum {schema['minimum']}")
        if "maximum" in schema and instance > schema["maximum"]:
            errors.append(f"{path}: {instance} is above maximum {schema['maximum']}")

    if isinstance(instance, list):
        if "minItems" in schema and len(instance) < schema["minItems"]:
            errors.append(f"{path}: fewer than minItems {schema['minItems']} items")
        if "maxItems" in schema and len(instance) > schema["maxItems"]:
            errors.append(f"{path}: more than maxItems {schema['maxItems']} items")
        items = schema.get("items")
        if isinstance(items, list):
            for idx, (element, sub) in enumerate(zip(instance, items)):
                errors.extend(_stdlib_validate(element, sub, f"{path}[{idx}]"))
        elif items is not None:
            for idx, element in enumerate(instance):
                errors.extend(_stdlib_validate(element, items, f"{path}[{idx}]"))

    if isinstance(instance, dict):
        for key in schema.get("required") or []:
            if key not in instance:
                errors.append(f"{path}: missing required property '{key}'")
        properties = schema.get("properties") or {}
        additional = schema.get("additionalProperties", True)
        for key, value in instance.items():
            sub_path = f"{path}.{key}"
            if key in properties:
                errors.extend(_stdlib_validate(value, properties[key], sub_path))
            elif additional is False:
                errors.append(f"{path}: unexpected property '{key}'")
            elif isinstance(additional, dict):
                errors.extend(_stdlib_validate(value, additional, sub_path))

    return errors


def validate_contract_output(column_spec: dict[str, Any], output: Any) -> tuple[bool, list[str]]:
    """Validate `output` against `column_spec['output_contract']['json_schema']`."""
    schema = _get_output_schema(column_spec)
    if not isinstance(schema, dict):
        return False, ["missing output_contract.json_schema"]

    errors = _stdlib_validate(output, schema)

    if jsonschema is not None:
        try:
            validator = jsonschema.Draft202012Validator(schema)
            for err in sorted(validator.iter_errors(output), key=lambda e: list(e.path)):
                loc = "$." + ".".join(str(p) for p in err.path) if err.path else "$"
                msg = f"{loc}: {err.message}"
                if not errors:
                    errors.append(msg)
        except Exception as exc:  # pragma: no cover - defensive fallback
            errors.append(f"jsonschema validator error: {exc}")

    return len(errors) == 0, errors


def enforce_l6_502_no_publish(output: dict[str, Any] | None) -> dict[str, Any]:
    """Code gate for L6-502: never emit ready/published status; leave `human_review` untouched."""
    out = copy.deepcopy(output) if isinstance(output, dict) else {}
    blocking_reasons = out.get("blocking_reasons")
    has_blockers = isinstance(blocking_reasons, list) and len(blocking_reasons) > 0
    is_insufficient = out.get("status") == INSUFFICIENT
    raw_status = str(out.get("publish_status") or "").strip().upper()

    if is_insufficient or has_blockers or raw_status == "BLOCKED":
        out["publish_status"] = "BLOCKED"
    else:
        out["publish_status"] = "AWAITING_HUMAN_REVIEW"

    if "ready_to_publish" in out:
        out["ready_to_publish"] = False

    return out


def compute_l4_909_rhythm(text: str | dict[str, Any]) -> dict[str, Any]:
    """Deterministic L4-909 rhythm calculation delegating to `waterfall-contracts/harness/rhythm.py`."""
    rhythm = _load_rhythm_module()
    if isinstance(text, str):
        parts: dict[str, str | None] = {"L4-901": text}
    elif isinstance(text, dict):
        parts = {}
        for ref, raw in text.items():
            if isinstance(raw, dict):
                if raw.get("status") == INSUFFICIENT:
                    parts[str(ref)] = None
                else:
                    val = raw.get("value")
                    parts[str(ref)] = val if isinstance(val, str) else None
            elif isinstance(raw, str) or raw is None:
                parts[str(ref)] = raw
            else:
                parts[str(ref)] = str(raw)
    else:
        parts = {"L4-901": None}

    measured = rhythm.measure(parts)
    if measured.get("status") != "OK":
        skipped = measured.get("parts_skipped") or []
        missing = [f"{k}.value" if _FIELD_ID_RE.match(str(k)) else str(k) for k in skipped] or ["L4-901.value"]
        return {
            "status": INSUFFICIENT,
            "missing": missing,
            "summary": "",
            "items": [],
            "single_sentence_section_ratio": None,
            "sentence_len_std_words": None,
            "total_words_audited": None,
            "passed": False,
            "execution_tool": "",
            "confidence": None,
        }

    items = list(measured.get("items") or [])
    total_words = sum(int(item.get("word_count") or 0) for item in items)
    ratio = measured["single_sentence_section_ratio"]
    std_words = measured["sentence_len_std_words"]
    passed = bool(measured["passed"])
    return {
        "status": "OK",
        "missing": [],
        "summary": (
            f"Deterministic rhythm audit across {total_words} words ({len(items)} part(s)): "
            f"single_sentence_section_ratio={ratio}, sentence_len_std_words={std_words}, passed={passed}."
        ),
        "items": items,
        "single_sentence_section_ratio": ratio,
        "sentence_len_std_words": std_words,
        "total_words_audited": total_words,
        "passed": passed,
        "execution_tool": str(measured.get("execution_tool") or "deterministic_code"),
        "confidence": 1.0,
    }


def build_l1_000_passthrough(
    initial_inputs: dict[str, Any] | None,
    *,
    base_payload: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Copy L1-000 pass-through fields (`first_party_evidence`, brief path, sha256, `site_url`) in code."""
    ii = initial_inputs if isinstance(initial_inputs, dict) else {}
    src = ii.get("user_input") if isinstance(ii.get("user_input"), dict) else ii

    raw_evidence = src.get("first_party_evidence", ii.get("first_party_evidence"))
    evidence = copy.deepcopy(raw_evidence) if isinstance(raw_evidence, list) else []

    brief_path = str(src.get("research_brief_path") or ii.get("research_brief_path") or "").strip()
    brief_sha = str(src.get("research_brief_sha256") or ii.get("research_brief_sha256") or "").strip()
    if not brief_sha and brief_path:
        candidate = Path(brief_path)
        if candidate.is_file():
            brief_sha = hashlib.sha256(candidate.read_bytes()).hexdigest()

    site_url = str(
        src.get("site_url")
        or ii.get("site_url")
        or src.get("site_base_url")
        or ii.get("site_base_url")
        or src.get("L1-007")
        or ii.get("L1-007")
        or ""
    ).strip()

    passthrough = {
        "first_party_evidence": evidence,
        "research_brief_path": brief_path,
        "research_brief_sha256": brief_sha,
        "site_url": site_url,
    }
    if isinstance(base_payload, dict):
        merged = copy.deepcopy(base_payload)
        merged.update(passthrough)
        return merged
    return passthrough
