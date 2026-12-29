#!/usr/bin/env python3
"""Runtime contract enforcement primitives and deterministic code-enforced gates.

Implements Tasks 2-3 from docs/tasks/CLAUDE_CONTRACTS_HANDOFF.md:
  - Prompt input isolation strictly to `input_contract.reads` (no upstream leaks).
  - Short-circuit `INSUFFICIENT_INPUT` payload without calling any LLM when a
    required read is missing or an upstream column returned `INSUFFICIENT_INPUT`.
  - Strict validation against `output_contract.json_schema`.
  - Code-enforced gates for L6-502 (no auto-publish), L4-909 (rhythm via
    waterfall-contracts/harness/rhythm.py), and L1-000 (provenance pass-through).
"""

from __future__ import annotations

import copy
import glob
import hashlib
import importlib.util
import json
import re
from pathlib import Path
from typing import Any

SCRIPT_DIR = Path(__file__).resolve().parent
APP_ROOT = SCRIPT_DIR.parent
REPO_ROOT = APP_ROOT.parent.parent
DEFAULT_CONTRACTS_DIR = REPO_ROOT / "waterfall-contracts" / "contracts"
HARNESS_RHYTHM_PATH = REPO_ROOT / "waterfall-contracts" / "harness" / "rhythm.py"

INSUFFICIENT = "INSUFFICIENT_INPUT"
INSUFFICIENT_STATUSES = frozenset({"INSUFFICIENT_INPUT", "INSUFFICIENT_DATA"})
NOT_PROVIDED = "(not provided)"

_FIELD_ID_RE = re.compile(r"^L\d+-\d+$")
_TOKEN_RE = re.compile(r"\{\{([^{}]*)\}\}")
_KNOWN_SCHEMA_TYPES = ("object", "array", "string", "number", "integer", "boolean", "null")
_DISALLOWED_L6_502_STATUSES = frozenset(
    {"READY", "READY_TO_PUBLISH", "PUBLISHED", "APPROVED", "APPROVED_FOR_PUBLISH", "LIVE"}
)

_RHYTHM_MODULE: Any = None


def _stage_sort_key(stage: str) -> tuple[str, int, str]:
    match = re.match(r"^([A-Za-z]*)(\d+)(.*)$", stage)
    if not match:
        return (stage, 0, "")
    return (match.group(1), int(match.group(2)), match.group(3))


def load_column_contracts(contracts_dir: Path | str | None = None) -> dict[str, dict[str, Any]]:
    """Load `L1.json..L7.json` (or a merged spec JSON) and return `{column_id: contract}`."""
    target = Path(contracts_dir) if contracts_dir is not None else DEFAULT_CONTRACTS_DIR
    if target.is_file():
        doc = json.loads(target.read_text(encoding="utf-8"))
        cols = doc.get("columns") if isinstance(doc, dict) else doc
        if not isinstance(cols, list):
            raise ValueError(f"Expected 'columns' list in {target}")
        return {
            str(c["field_id"]): copy.deepcopy(c)
            for c in cols
            if isinstance(c, dict) and c.get("field_id")
        }
    if not target.is_dir():
        raise FileNotFoundError(f"Contracts directory not found: {target}")

    by_stage: list[tuple[str, dict[str, Any]]] = []
    for path_str in sorted(glob.glob(str(target / "L*.json"))):
        p = Path(path_str)
        by_stage.append((p.stem, json.loads(p.read_text(encoding="utf-8"))))
    by_stage.sort(key=lambda item: _stage_sort_key(item[0]))

    contracts: dict[str, dict[str, Any]] = {}
    for stage, doc in by_stage:
        version = doc.get("contract_version")
        for col in doc.get("columns") or []:
            if not isinstance(col, dict) or not col.get("field_id"):
                continue
            fid = str(col["field_id"])
            entry = copy.deepcopy(col)
            if version is not None:
                entry.setdefault("contract_version", version)
            entry.setdefault("stage", stage)
            contracts[fid] = entry
    return contracts


def _is_insufficient_output(value: Any) -> bool:
    """Return True if an upstream column output represents INSUFFICIENT_INPUT or INSUFFICIENT_DATA."""
    if isinstance(value, dict):
        status = str(value.get("status") or "").strip().upper()
        return status in INSUFFICIENT_STATUSES
    if isinstance(value, str):
        upper = value.strip().upper()
        return upper.startswith("INSUFFICIENT_INPUT") or upper.startswith("INSUFFICIENT_DATA")
    return False


def _load_rhythm_module() -> Any:
    """Load waterfall-contracts/harness/rhythm.py cleanly without mutating sys.path."""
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


def _resolve_in_node(node: Any, parts: list[str]) -> tuple[bool, Any]:
    cur = node
    for part in parts:
        if isinstance(cur, dict) and part in cur:
            cur = cur[part]
        else:
            return False, None
    return True, cur


def _normalize_roots(
    state_values: dict[str, Any] | None,
    research_brief: dict[str, Any] | None,
    initial_inputs: dict[str, Any] | None,
) -> tuple[dict[str, Any], dict[str, Any], dict[str, Any]]:
    sv = state_values if isinstance(state_values, dict) else {}
    is_pipeline_state = isinstance(sv.get("fields"), dict)
    fields_map = sv["fields"] if is_pipeline_state else sv

    if isinstance(initial_inputs, dict):
        ii = initial_inputs
    elif isinstance(sv.get("initial_inputs"), dict):
        ii = sv["initial_inputs"]
    elif isinstance(sv.get("user_input"), dict):
        ii = sv["user_input"]
    else:
        ii = {}

    if isinstance(ii.get("user_input"), dict):
        user_input = dict(ii["user_input"])
    else:
        user_input = dict(ii)

    # Support 2-arg calls passing a full pipeline state envelope without leaking sibling fields.
    if initial_inputs is None and is_pipeline_state:
        for k, v in sv.items():
            if k not in ("fields", "fields_by_name", "research_brief", "_resolved_research_brief", "initial_inputs"):
                user_input.setdefault(k, v)

    if isinstance(research_brief, dict):
        rb = research_brief
    elif isinstance(sv.get("_resolved_research_brief"), dict):
        rb = sv["_resolved_research_brief"]
    elif isinstance(sv.get("research_brief"), dict):
        rb = sv["research_brief"]
    elif isinstance(ii.get("research_brief"), dict):
        rb = ii["research_brief"]
    else:
        rb = {}

    return fields_map, rb, user_input


def _resolve_ref(
    ref: str,
    fields_map: dict[str, Any],
    research_brief: dict[str, Any],
    user_input: dict[str, Any],
    initial_inputs: dict[str, Any] | None,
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
        if isinstance(initial_inputs, dict) and initial_inputs is not user_input:
            return _resolve_in_node(initial_inputs, sub)
        return False, None
    if root in fields_map:
        return _resolve_in_node(fields_map[root], sub)
    return False, None


def build_contract_prompt_inputs(
    column_spec: dict[str, Any],
    state_values: dict[str, Any] | None,
    research_brief: dict[str, Any] | None = None,
    initial_inputs: dict[str, Any] | None = None,
) -> tuple[dict[str, Any], list[str], list[str]]:
    """Extract ONLY `input_contract.reads` (no full upstream leaks).

    Returns `(inputs_dict, missing_required_reads, upstream_insufficient_reads)`.
    Any read whose upstream `field_id` returned `status == "INSUFFICIENT_INPUT"`
    is treated as not provided so placeholder values never pass downstream.
    """
    reads = _get_reads(column_spec)
    fields_map, rb, user_input = _normalize_roots(state_values, research_brief, initial_inputs)

    upstream_insufficient_set: set[str] = set()
    for read in reads:
        ref = str(read.get("ref") or "")
        root = ref.split(".")[0]
        if not _FIELD_ID_RE.match(root):
            continue
        upstream_out = fields_map.get(root)
        if _is_insufficient_output(upstream_out):
            upstream_insufficient_set.add(root)

    inputs_dict: dict[str, Any] = {}
    missing_required_reads: list[str] = []

    for read in reads:
        ref = str(read.get("ref") or "")
        if not ref:
            continue
        root = ref.split(".")[0]
        is_required = bool(read.get("required"))

        if root in upstream_insufficient_set:
            usable = False
            value = None
        else:
            found, value = _resolve_ref(ref, fields_map, rb, user_input, initial_inputs)
            usable = found and not _is_empty(value)

        if usable:
            inputs_dict[ref] = copy.deepcopy(value)
        elif is_required and ref not in missing_required_reads:
            missing_required_reads.append(ref)

    return inputs_dict, missing_required_reads, sorted(upstream_insufficient_set)


def _render_value(value: Any) -> str:
    if isinstance(value, str):
        return value
    return json.dumps(value, separators=(",", ":"), ensure_ascii=False)


def build_contract_prompt_messages(
    column_spec: dict[str, Any],
    state_values: dict[str, Any] | None,
    research_brief: dict[str, Any] | None = None,
    initial_inputs: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Build `{system, user, inputs, missing_required_reads, upstream_insufficient_reads}` strictly from `reads`."""
    reads = _get_reads(column_spec)
    allowed_refs = {str(r.get("ref") or "") for r in reads if r.get("ref")}
    inputs_dict, missing_required_reads, upstream_insufficient = build_contract_prompt_inputs(
        column_spec, state_values, research_brief, initial_inputs
    )

    si = column_spec.get("system_instruction") or {}
    schema = _get_output_schema(column_spec) or {}
    lines: list[str] = []
    if si.get("role"):
        lines.append(str(si["role"]))
    elif si.get("objective"):
        lines.append(str(si["objective"]))
    rules = si.get("rules") or si.get("must_do") or []
    if rules:
        lines.append("")
        lines.append("Rules:")
        lines.extend(f"{i}. {rule}" for i, rule in enumerate(rules, start=1))
    if si.get("output_rule"):
        lines.append("")
        lines.append(str(si["output_rule"]))
    lines.append("")
    lines.append("Output schema: " + json.dumps(schema, separators=(",", ":"), ensure_ascii=False))
    system_text = "\n".join(lines)
    if "{{" in system_text:
        raise ValueError("system_instruction must not contain {{...}} tokens")

    dynamic_prompt = str(column_spec.get("dynamic_prompt") or "")

    def _substitute(match: re.Match[str]) -> str:
        raw_tok = match.group(1).strip()
        ref = raw_tok[4:] if raw_tok.startswith("row.") else raw_tok
        if ref not in allowed_refs:
            raise ValueError(f"token {match.group(0)} is not listed in input_contract.reads")
        if ref not in inputs_dict:
            return NOT_PROVIDED
        return _render_value(inputs_dict[ref])

    user_text = _TOKEN_RE.sub(_substitute, dynamic_prompt)
    return {
        "system": system_text,
        "user": user_text,
        "inputs": inputs_dict,
        "missing_required_reads": missing_required_reads,
        "upstream_insufficient_reads": upstream_insufficient,
    }


def _resolve_contract_arg(column_id: str, contract: dict[str, Any] | None) -> dict[str, Any]:
    if isinstance(contract, dict):
        return contract
    contracts = load_column_contracts()
    if column_id not in contracts:
        raise KeyError(f"Unknown column_id {column_id!r} in contracts")
    return contracts[column_id]


def _build_insufficient_payload(
    column_id: str,
    contract: dict[str, Any],
    missing_required_reads: list[str],
) -> dict[str, Any]:
    schema = _get_output_schema(contract)
    if isinstance(schema, dict):
        payload = _fill_empty_object(
            schema, {"status": INSUFFICIENT, "missing": list(missing_required_reads)}
        )
    else:
        payload = {"status": INSUFFICIENT, "missing": list(missing_required_reads)}

    if column_id == "L6-502":
        payload["blocking_reasons"] = [
            {"source_ref": ref, "reason": "required input missing"} for ref in missing_required_reads
        ]
        payload = enforce_l6_502_no_auto_publish(payload)
    return payload


def check_contract_inputs(
    column_id: str,
    state_outputs: dict[str, Any] | None,
    initial_inputs: dict[str, Any] | None,
    contract: dict[str, Any] | None = None,
) -> tuple[bool, dict[str, Any], dict[str, Any] | None]:
    """Validate required reads for `column_id` before any LLM call.

    Returns `(ok, filtered_reads, insufficient_payload)`.
    When any required read is missing/empty or its upstream column returned
    `INSUFFICIENT_INPUT` / `INSUFFICIENT_DATA`, returns `(False, filtered_reads, payload)`
    so the caller stops without invoking an LLM.
    """
    col_contract = _resolve_contract_arg(column_id, contract)
    filtered_reads, missing_required_reads, _ = build_contract_prompt_inputs(
        col_contract, state_outputs, None, initial_inputs
    )
    if missing_required_reads:
        return False, filtered_reads, _build_insufficient_payload(
            column_id, col_contract, missing_required_reads
        )
    return True, filtered_reads, None


def build_contract_prompt_context(
    column_id: str,
    filtered_reads: dict[str, Any] | None,
    contract: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Build prompt context exposing ONLY `input_contract.reads` (never leaks whole upstream outputs)."""
    col_contract = _resolve_contract_arg(column_id, contract)
    reads = _get_reads(col_contract)
    allowed_refs = {str(r.get("ref") or "") for r in reads if r.get("ref")}
    raw_reads = filtered_reads if isinstance(filtered_reads, dict) else {}

    scoped_reads: dict[str, Any] = {}
    for read in reads:
        ref = str(read.get("ref") or "")
        if not ref:
            continue
        root = ref.split(".")[0]
        if root in raw_reads and _is_insufficient_output(raw_reads[root]):
            continue
        if ref in raw_reads:
            val = raw_reads[ref]
            if not _is_empty(val):
                scoped_reads[ref] = copy.deepcopy(val)
        else:
            parts = ref.split(".")
            if root in raw_reads and isinstance(raw_reads[root], dict):
                found, val = _resolve_in_node(raw_reads[root], parts[1:])
                if found and not _is_empty(val):
                    scoped_reads[ref] = copy.deepcopy(val)

    si = col_contract.get("system_instruction") or {}
    schema = _get_output_schema(col_contract) or {}
    lines: list[str] = []
    if si.get("role"):
        lines.append(str(si["role"]))
    elif si.get("objective"):
        lines.append(str(si["objective"]))
    rules = si.get("rules") or si.get("must_do") or []
    if rules:
        lines.append("")
        lines.append("Rules:")
        lines.extend(f"{i}. {rule}" for i, rule in enumerate(rules, start=1))
    if si.get("output_rule"):
        lines.append("")
        lines.append(str(si["output_rule"]))
    lines.append("")
    lines.append("Output schema: " + json.dumps(schema, separators=(",", ":"), ensure_ascii=False))
    system_text = "\n".join(lines)
    if "{{" in system_text:
        raise ValueError("system_instruction must not contain {{...}} tokens")

    dynamic_prompt = str(col_contract.get("dynamic_prompt") or "")
    used_refs: list[str] = []
    missing_refs: list[str] = []

    def _substitute(match: re.Match[str]) -> str:
        raw_tok = match.group(1).strip()
        ref = raw_tok[4:] if raw_tok.startswith("row.") else raw_tok
        if ref not in allowed_refs:
            raise ValueError(f"{column_id}: token {match.group(0)} is not listed in input_contract.reads")
        if ref not in scoped_reads:
            if ref not in missing_refs:
                missing_refs.append(ref)
            return NOT_PROVIDED
        if ref not in used_refs:
            used_refs.append(ref)
        return _render_value(scoped_reads[ref])

    user_text = _TOKEN_RE.sub(_substitute, dynamic_prompt)
    return {
        "column_id": column_id,
        "reads": scoped_reads,
        "system": system_text,
        "user": user_text,
        "used_refs": used_refs,
        "missing_refs": missing_refs,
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


def should_short_circuit_insufficient(
    column_spec: dict[str, Any],
    state_values: dict[str, Any] | None,
    research_brief: dict[str, Any] | None = None,
    initial_inputs: dict[str, Any] | None = None,
) -> dict[str, Any] | None:
    """Return structured `INSUFFICIENT_INPUT` payload without calling an LLM if required inputs are missing.

    Triggers when any required read in `input_contract.reads` is missing/empty OR
    its upstream `field_id` returned `status == "INSUFFICIENT_INPUT"`.
    Returns `None` when all required reads are satisfied.
    """
    _, missing_required_reads, _ = build_contract_prompt_inputs(
        column_spec, state_values, research_brief, initial_inputs
    )
    if not missing_required_reads:
        return None
    col_id = str(column_spec.get("field_id") or "")
    return _build_insufficient_payload(col_id, column_spec, missing_required_reads)


should_short_circuit_insufficient_input = should_short_circuit_insufficient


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
            for i, (element, sub) in enumerate(zip(instance, items)):
                errors.extend(_stdlib_validate(element, sub, f"{path}[{i}]"))
        elif items is not None:
            for i, element in enumerate(instance):
                errors.extend(_stdlib_validate(element, items, f"{path}[{i}]"))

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


def validate_column_output(
    column_spec: dict[str, Any],
    output_payload: Any,
) -> tuple[bool, list[str]]:
    """Validate `output_payload` against `output_contract.json_schema` (zero-dependency stdlib).

    Returns `(is_valid, errors)`.
    """
    schema = _get_output_schema(column_spec)
    if not isinstance(schema, dict):
        return False, ["missing output_contract.json_schema"]

    errors = _stdlib_validate(output_payload, schema)

    if isinstance(output_payload, dict):
        props = schema.get("properties") if isinstance(schema.get("properties"), dict) else {}
        if "status" in props and output_payload.get("status") not in ("OK", INSUFFICIENT):
            msg = f"$.status: invalid status {output_payload.get('status')!r}"
            if msg not in errors:
                errors.append(msg)
        if "missing" in props and not isinstance(output_payload.get("missing"), list):
            msg = "$.missing: must be a list"
            if msg not in errors:
                errors.append(msg)

    return len(errors) == 0, errors


def validate_contract_output(
    column_id: str,
    output: Any,
    contract: dict[str, Any] | None = None,
) -> tuple[bool, list[str]]:
    """Validate `output` for `column_id` against `output_contract.json_schema`."""
    col_contract = _resolve_contract_arg(column_id, contract)
    return validate_column_output(col_contract, output)


validate_output_against_contract = validate_column_output


def enforce_l6_502_no_self_publish(payload: dict[str, Any] | None) -> dict[str, Any]:
    """Enforce Task 3 gate on L6-502: never emit ready/published status; only a person fills `human_review`.

    Any LLM-supplied or caller-supplied `approved_by`/`approved_at`/`notes` on L6-502 is cleared,
    `human_review.required` is forced to `True`, and `publish_status` is clamped strictly to
    `"BLOCKED"` (if `status == "INSUFFICIENT_INPUT"` or `blocking_reasons` is non-empty) or
    `"AWAITING_HUMAN_REVIEW"`.
    """
    out = copy.deepcopy(payload) if isinstance(payload, dict) else {}
    blocking_reasons = out.get("blocking_reasons")
    has_blockers = isinstance(blocking_reasons, list) and len(blocking_reasons) > 0
    is_insufficient = out.get("status") == INSUFFICIENT
    raw_status = str(out.get("publish_status") or "").strip().upper()

    if is_insufficient or has_blockers or raw_status == "BLOCKED":
        out["publish_status"] = "BLOCKED"
    else:
        # Even if raw_status was READY / PUBLISHED / APPROVED_FOR_PUBLISH / empty,
        # L6-502 can never auto-publish or claim publish readiness.
        out["publish_status"] = "AWAITING_HUMAN_REVIEW"

    if raw_status in _DISALLOWED_L6_502_STATUSES and out["publish_status"] not in ("BLOCKED", "AWAITING_HUMAN_REVIEW"):
        out["publish_status"] = "AWAITING_HUMAN_REVIEW"

    if "ready_to_publish" in out:
        out["ready_to_publish"] = False

    out["human_review"] = {
        "required": True,
        "approved_by": "",
        "approved_at": "",
        "notes": "",
    }
    return out


enforce_l6_502_no_auto_publish = enforce_l6_502_no_self_publish


def compute_l4_909_rhythm(draft_text: str | dict[str, Any]) -> dict[str, Any]:
    """Compute L4-909 anti-chunking rhythm deterministically via `waterfall-contracts/harness/rhythm.py`.

    Accepts either a single markdown string or a mapping of part refs (e.g. `{"L4-901": ..., "L4-902": ...}`)
    and returns a payload conforming to L4-909's `output_contract.json_schema`.
    """
    rhythm = _load_rhythm_module()
    if isinstance(draft_text, str):
        parts: dict[str, str | None] = {"L4-901": draft_text}
    elif isinstance(draft_text, dict):
        parts = {}
        for ref, raw in draft_text.items():
            ref_str = str(ref)
            part_key = ref_str[:-6] if ref_str.endswith(".value") else ref_str
            if _is_insufficient_output(raw):
                parts[part_key] = None
            elif isinstance(raw, dict):
                val = raw.get("value")
                parts[part_key] = val if isinstance(val, str) else None
            elif isinstance(raw, str) or raw is None:
                parts[part_key] = raw
            else:
                parts[part_key] = str(raw)
    else:
        parts = {"L4-901": None}

    measured = rhythm.measure(parts)
    if measured.get("status") != "OK":
        skipped = measured.get("parts_skipped") or []
        missing = [f"{k}.value" if _FIELD_ID_RE.match(str(k)) else str(k) for k in skipped] or ["draft_text"]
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


def build_l1_000_provenance(
    initial_inputs: dict[str, Any] | None,
    *,
    base_payload: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Copy L1-000 provenance fields (`first_party_evidence`, brief path, sha256, `site_url`) in code."""
    ii = initial_inputs if isinstance(initial_inputs, dict) else {}
    if isinstance(ii.get("user_input"), dict):
        src = ii["user_input"]
    elif isinstance(ii.get("initial_inputs"), dict):
        src = ii["initial_inputs"]
    else:
        src = ii

    raw_evidence = src.get("first_party_evidence", ii.get("first_party_evidence"))
    evidence = copy.deepcopy(raw_evidence) if isinstance(raw_evidence, list) else []

    brief_path = str(src.get("research_brief_path") or ii.get("research_brief_path") or "").strip()
    brief_sha = str(src.get("research_brief_sha256") or ii.get("research_brief_sha256") or "").strip()
    if not brief_sha and brief_path:
        candidate = Path(brief_path)
        if candidate.is_file():
            brief_sha = hashlib.sha256(candidate.read_bytes()).hexdigest()
    if not brief_sha:
        inline_rb = src.get("research_brief") if isinstance(src.get("research_brief"), dict) else ii.get("research_brief")
        if isinstance(inline_rb, dict) and inline_rb:
            canonical = json.dumps(inline_rb, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
            brief_sha = hashlib.sha256(canonical).hexdigest()

    site_url = str(
        src.get("site_url")
        or ii.get("site_url")
        or src.get("site_base_url")
        or ii.get("site_base_url")
        or src.get("L1-007")
        or ii.get("L1-007")
        or ""
    ).strip()

    provenance = {
        "first_party_evidence": evidence,
        "research_brief_path": brief_path,
        "research_brief_sha256": brief_sha,
        "site_url": site_url,
    }
    if isinstance(base_payload, dict):
        merged = copy.deepcopy(base_payload)
        merged.update(provenance)
        return merged
    return provenance


populate_l1_000_provenance = build_l1_000_provenance
