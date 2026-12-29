#!/usr/bin/env python3
"""Self-contained runtime contract enforcer for the 60-column enterprise waterfall.

Provides minimal-dependency functions ready for 5-line integration into
``run_enterprise_waterfall_7stage.py``:
  - ``load_column_contracts(spec_or_dir)``
  - ``build_contract_scoped_inputs(col_id, state, contract)``
  - ``make_insufficient_input_result(col_id, missing_reads, contract)``
  - ``validate_contract_output(col_id, payload, contract)``
  - ``compute_rhythm_deterministic(text)``

Also provides ``build_insufficient_input_template``, ``build_contract_scoped_context``,
and ``enforce_code_only_gates`` for code-only runtime gates (L1-000, L4-909, L6-502).
"""

from __future__ import annotations

import copy
import glob
import importlib.util
import json
import math
import os
import re
from pathlib import Path
from typing import Any, Mapping, Sequence

SCRIPT_DIR = Path(__file__).resolve().parent
WATERFALL_ROOT = SCRIPT_DIR.parent
DATA_DIR = WATERFALL_ROOT / "data" / "imports" / "enterprise_v2"
REPO_ROOT = SCRIPT_DIR.parents[2]
DEFAULT_CONTRACTS_DIR = REPO_ROOT / "waterfall-contracts" / "contracts"
DEFAULT_SPEC_PATH = DATA_DIR / "full_v3_clean_60col_production_spec.json"
DEFAULT_LIBRARY_PATH = DATA_DIR / "field_library_v2.json"
HARNESS_RHYTHM_PATH = REPO_ROOT / "waterfall-contracts" / "harness" / "rhythm.py"

INSUFFICIENT_STATUS = "INSUFFICIENT_INPUT"
NOT_PROVIDED = "(not provided)"

_TOKEN_RE = re.compile(r"\{\{([^{}]*)\}\}")
_FIELD_ID_RE = re.compile(r"^L\d+-\d+$")
_FENCE_RE = re.compile(r"```[ \t]*(?:json|JSON)?[ \t]*\n?(.*?)\n?[ \t]*```", re.DOTALL)
_KNOWN_JSON_TYPES = ("object", "array", "string", "number", "integer", "boolean", "null")

_L4_RHYTHM_PARTS = ("L4-901", "L4-902", "L4-903", "L4-904", "L4-905", "L4-906")
_L4_RHYTHM_REQUIRED = ("L4-901", "L4-902", "L4-903", "L4-905", "L4-906")

_DISALLOWED_PUBLISH_STATUSES = frozenset(
    {
        "READY",
        "READY_TO_PUBLISH",
        "PUBLISHED",
        "LIVE",
        "APPROVED",
        "APPROVED_FOR_PUBLISH",
    }
)
_NON_HUMAN_APPROVER_NAMES = frozenset(
    {"ai", "llm", "model", "auto", "automated", "bot", "system", "pipeline", "assistant"}
)

_RHYTHM_MOD_CACHE: Any | None = None


def _stage_sort_key(stage: str) -> tuple[str, int, str]:
    match = re.match(r"^([A-Za-z]*)(\d+)(.*)$", stage)
    if not match:
        return (stage, 0, "")
    return (match.group(1), int(match.group(2)), match.group(3))


def _is_empty(value: Any) -> bool:
    """Return True for None, empty string, empty list, or empty dict (0 and False are non-empty)."""
    if value is None:
        return True
    if isinstance(value, (str, list, dict)):
        return len(value) == 0
    return False


def _resolve_path(ref: str, context: Mapping[str, Any]) -> tuple[bool, Any]:
    """Walk dotted ``<root>.<a>.<b>`` through nested dicts."""
    parts = ref.split(".")
    if not parts or parts[0] not in context:
        return False, None
    node: Any = context[parts[0]]
    for part in parts[1:]:
        if isinstance(node, Mapping) and part in node:
            node = node[part]
        else:
            return False, None
    return True, node


def _set_nested(target: dict[str, Any], parts: Sequence[str], value: Any) -> None:
    """Insert ``value`` into ``target`` at dotted ``parts`` without touching unrelated siblings."""
    cur = target
    for part in parts[:-1]:
        nxt = cur.get(part)
        if not isinstance(nxt, dict):
            nxt = {}
            cur[part] = nxt
        cur = nxt
    cur[parts[-1]] = copy.deepcopy(value)


def _strip_code_fence(text: str) -> str:
    stripped = text.strip()
    match = _FENCE_RE.fullmatch(stripped)
    return match.group(1).strip() if match else stripped


def _render_scalar_or_json(value: Any) -> str:
    if isinstance(value, str):
        return value
    return json.dumps(value, separators=(",", ":"), ensure_ascii=False)


def _extract_output_schema(contract: Mapping[str, Any]) -> dict[str, Any]:
    """Resolve the strict contract output JSON schema from either contract or spec-column shape."""
    if isinstance(contract.get("output_schema"), dict):
        return contract["output_schema"]
    oc = contract.get("output_contract")
    if isinstance(oc, Mapping):
        if isinstance(oc.get("contract_output_schema"), dict):
            return oc["contract_output_schema"]
        if isinstance(oc.get("json_schema"), dict):
            return oc["json_schema"]
    if isinstance(contract.get("json_schema"), dict):
        return contract["json_schema"]
    raise ValueError(f"Contract for {contract.get('field_id', '<unknown>')} has no output_schema")


def _extract_reads(contract: Mapping[str, Any]) -> list[dict[str, Any]]:
    if isinstance(contract.get("reads"), list):
        return list(contract["reads"])
    ic = contract.get("input_contract")
    if isinstance(ic, Mapping) and isinstance(ic.get("reads"), list):
        return list(ic["reads"])
    return []


def _is_number(value: Any) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def _empty_for_schema(schema: Any) -> Any:
    """Deterministic empty placeholder matching ``schema`` const/type/enum/required constraints."""
    if not isinstance(schema, Mapping):
        return None
    if "const" in schema:
        return copy.deepcopy(schema["const"])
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
        return copy.deepcopy(enum[0])
    if not isinstance(kind, str):
        if "null" in kind:
            return None
        kind = kind[0] if kind else None
    if kind == "string":
        return ""
    if kind == "array":
        return []
    if kind == "object":
        return _fill_object_schema(schema, {})
    if kind in ("integer", "number"):
        minimum = schema.get("minimum")
        if _is_number(minimum) and minimum > 0:
            return int(minimum) if kind == "integer" else minimum
        return 0
    if kind == "boolean":
        return False
    return None


def _fill_object_schema(schema: Mapping[str, Any], overrides: Mapping[str, Any]) -> dict[str, Any]:
    properties = schema.get("properties") if isinstance(schema.get("properties"), Mapping) else {}
    result: dict[str, Any] = {}
    for key in schema.get("required", []):
        result[key] = _empty_for_schema(properties.get(key, {}))
    result.update(copy.deepcopy(dict(overrides)))
    return result


def build_insufficient_input_template(
    output_schema: Mapping[str, Any],
    missing: Sequence[str] | None = None,
) -> dict[str, Any]:
    """Build a schema-valid deterministic ``INSUFFICIENT_INPUT`` payload for ``output_schema``."""
    missing_list = [str(m) for m in (missing or [])]
    out = _fill_object_schema(output_schema, {"status": INSUFFICIENT_STATUS, "missing": missing_list})
    props = output_schema.get("properties") if isinstance(output_schema.get("properties"), Mapping) else {}
    if "publish_status" in out:
        pub_enum = (props.get("publish_status") or {}).get("enum") or []
        if "BLOCKED" in pub_enum:
            out["publish_status"] = "BLOCKED"
    if "blocking_reasons" in out and missing_list:
        out["blocking_reasons"] = [
            {"source_ref": ref, "reason": "required input missing"}
            for ref in missing_list
        ]
    return out


def _normalize_contract_entry(raw: Mapping[str, Any], contract_version: str = "1.0") -> dict[str, Any]:
    """Normalize a column entry from either ``contracts/L*.json`` or an exported spec JSON."""
    fid = str(raw.get("field_id") or "")
    fname = str(raw.get("field_name") or "")
    reads = copy.deepcopy(_extract_reads(raw))
    ic = raw.get("input_contract")
    meta = raw.get("contract_metadata") if isinstance(raw.get("contract_metadata"), Mapping) else {}
    version = str(
        (ic.get("contract_version") if isinstance(ic, Mapping) else None)
        or meta.get("contract_version")
        or raw.get("contract_version")
        or contract_version
    )
    output_schema = copy.deepcopy(_extract_output_schema(raw))

    si_raw = meta.get("system_instruction") or raw.get("system_instruction") or {}
    si = copy.deepcopy(dict(si_raw)) if isinstance(si_raw, Mapping) else {}
    dp = str(meta.get("dynamic_prompt") or raw.get("dynamic_prompt") or "")
    purpose = str(meta.get("purpose") or raw.get("purpose") or si.get("objective") or "")
    on_missing = str(
        meta.get("on_missing_input")
        or raw.get("on_missing_input")
        or si.get("on_missing_input")
        or (raw.get("output_contract") or {}).get("on_missing_input")
        or ""
    )

    template = raw.get("insufficient_input_template")
    if not isinstance(template, Mapping):
        oc = raw.get("output_contract") if isinstance(raw.get("output_contract"), Mapping) else {}
        template = oc.get("insufficient_input_template")
    insufficient_tpl = (
        copy.deepcopy(dict(template))
        if isinstance(template, Mapping)
        else build_insufficient_input_template(output_schema)
    )

    oc_out = copy.deepcopy(dict(raw.get("output_contract"))) if isinstance(raw.get("output_contract"), Mapping) else {}
    oc_out.setdefault("output_type", "json")
    oc_out["json_schema"] = copy.deepcopy(output_schema)
    oc_out["contract_version"] = version
    oc_out["on_missing_input"] = on_missing
    oc_out["insufficient_input_template"] = copy.deepcopy(insufficient_tpl)

    normalized: dict[str, Any] = {
        "field_id": fid,
        "field_name": fname,
        "contract_version": version,
        "purpose": purpose,
        "reads": reads,
        "input_contract": {
            "reads": copy.deepcopy(reads),
            "contract_version": version,
        },
        "output_schema": output_schema,
        "output_contract": oc_out,
        "insufficient_input_template": insufficient_tpl,
        "on_missing_input": on_missing,
        "system_instruction": si,
        "dynamic_prompt": dp,
    }
    execution = meta.get("execution") or raw.get("execution")
    if execution is not None:
        normalized["execution"] = execution
    return normalized


def _parse_contracts_payload(data: Any) -> dict[str, dict[str, Any]]:
    """Parse normalized contract dict from stage JSON, exported spec, field library list, or map."""
    out: dict[str, dict[str, Any]] = {}
    if isinstance(data, Mapping):
        version = str(data.get("contract_version") or "1.0")
        cols = data.get("columns")
        if isinstance(cols, list):
            for entry in cols:
                if isinstance(entry, Mapping) and entry.get("field_id"):
                    norm = _normalize_contract_entry(entry, contract_version=version)
                    if norm["field_id"] in out:
                        raise ValueError(f"duplicate contract for field_id {norm['field_id']}")
                    out[norm["field_id"]] = norm
            return out
        for key, val in data.items():
            if _FIELD_ID_RE.match(str(key)) and isinstance(val, Mapping):
                norm = _normalize_contract_entry(val, contract_version=version)
                out[norm["field_id"]] = norm
        return out
    if isinstance(data, list):
        for entry in data:
            if isinstance(entry, Mapping) and entry.get("is_active", True) and entry.get("field_id"):
                norm = _normalize_contract_entry(entry)
                out[norm["field_id"]] = norm
        return out
    raise ValueError(f"Unsupported contract container type: {type(data).__name__}")


def load_column_contracts(
    spec_or_dir: str | os.PathLike[str] | Mapping[str, Any] | Sequence[Mapping[str, Any]] | None = None,
) -> dict[str, dict[str, Any]]:
    """Load all 60 column contracts from a contracts dir, exported spec JSON, or in-memory object.

    When ``spec_or_dir`` is ``None``, prefers ``waterfall-contracts/contracts`` if present,
    falling back to ``full_v3_clean_60col_production_spec.json`` or ``field_library_v2.json``.
    """
    if isinstance(spec_or_dir, (Mapping, list)):
        return _parse_contracts_payload(spec_or_dir)

    if spec_or_dir is None:
        if DEFAULT_CONTRACTS_DIR.is_dir():
            target: Path = DEFAULT_CONTRACTS_DIR
        elif DEFAULT_SPEC_PATH.is_file():
            target = DEFAULT_SPEC_PATH
        elif DEFAULT_LIBRARY_PATH.is_file():
            target = DEFAULT_LIBRARY_PATH
        else:
            raise FileNotFoundError("No column contracts directory or spec file found")
    else:
        target = Path(spec_or_dir)

    if target.is_dir():
        merged: dict[str, dict[str, Any]] = {}
        stage_files = sorted(
            (Path(p) for p in glob.glob(str(target / "L*.json"))),
            key=lambda p: _stage_sort_key(p.stem),
        )
        if not stage_files:
            raise ValueError(f"No L*.json contract files found in {target}")
        for fpath in stage_files:
            doc = json.loads(fpath.read_text(encoding="utf-8"))
            for fid, entry in _parse_contracts_payload(doc).items():
                if fid in merged:
                    raise ValueError(f"duplicate contract for field_id {fid}")
                merged[fid] = entry
        return merged

    if target.is_file():
        data = json.loads(target.read_text(encoding="utf-8"))
        return _parse_contracts_payload(data)

    raise FileNotFoundError(f"Contract spec or directory not found: {target}")


def _extract_root_from_state(root: str, state: Mapping[str, Any]) -> Any:
    """Resolve one allowed root (``user_input``, ``research_brief``, or ``L*-***``) from ``state``."""
    fields = state.get("fields") if isinstance(state.get("fields"), Mapping) else {}
    init_inputs = state.get("initial_inputs") if isinstance(state.get("initial_inputs"), Mapping) else {}

    if root == "user_input":
        ui = state.get("user_input")
        if isinstance(ui, Mapping):
            return dict(ui)
        if isinstance(init_inputs.get("user_input"), Mapping):
            return dict(init_inputs["user_input"])
        merged_ui: dict[str, Any] = {}
        raw_brief = state.get("raw_brief") or init_inputs.get("raw_brief")
        if raw_brief is None and isinstance(state.get("excel_base_brief"), str):
            raw_brief = state["excel_base_brief"]
        if raw_brief is not None:
            merged_ui["raw_brief"] = raw_brief
        for key in ("first_party_evidence", "research_brief_path", "research_brief_sha256", "site_url"):
            if key in state:
                merged_ui[key] = state[key]
            elif key in init_inputs:
                merged_ui[key] = init_inputs[key]
        if "site_url" not in merged_ui:
            site_base = init_inputs.get("site_base_url") or state.get("site_base_url")
            if site_base is not None:
                merged_ui["site_url"] = site_base
        return merged_ui or None

    if root == "research_brief":
        rb = state.get("research_brief")
        if isinstance(rb, Mapping):
            return rb
        rb_init = init_inputs.get("research_brief")
        if isinstance(rb_init, Mapping):
            return rb_init
        return None

    if root in fields:
        return fields[root]
    return state.get(root)


def _is_upstream_insufficient_value(value: Any) -> bool:
    if isinstance(value, Mapping):
        return value.get("status") == INSUFFICIENT_STATUS
    if isinstance(value, str):
        return value.strip().startswith(("INSUFFICIENT_INPUT", "INSUFFICIENT_DATA", "INSUFFICIENT_EVIDENCE"))
    return False


def _brief_missing_data_blocks_ref(ref: str, missing_data: Any) -> bool:
    """True when ``research_brief.missing_data`` explicitly names ``ref`` (empty list never blocks)."""
    if not ref.startswith("research_brief.") or ref == "research_brief.missing_data":
        return False
    if not isinstance(missing_data, list) or not missing_data:
        return False
    suffix = ref[len("research_brief."):]
    for entry in missing_data:
        token = str(entry or "").strip()
        if not token:
            continue
        if token == ref or token == suffix or suffix.startswith(token + ".") or token.startswith(suffix + "."):
            return True
    return False


def _build_system_prompt(contract: Mapping[str, Any]) -> str:
    """Build deterministic system prompt text from contract system_instruction + output_schema."""
    si = contract.get("system_instruction") if isinstance(contract.get("system_instruction"), Mapping) else {}
    output_schema = _extract_output_schema(contract)
    schema_json = json.dumps(output_schema, separators=(",", ":"), ensure_ascii=False)

    if "role" in si:
        lines = [str(si["role"])]
        rules = si.get("rules") or []
        if rules:
            lines.append("")
            lines.append("Rules:")
            lines.extend(f"{idx}. {rule}" for idx, rule in enumerate(rules, start=1))
        output_rule = str(si.get("output_rule") or "Return one JSON object matching output_schema and nothing else.")
        lines.extend(["", output_rule, "", f"Output schema: {schema_json}"])
        system = "\n".join(lines)
    else:
        lines = [str(si.get("objective") or contract.get("purpose") or "")]
        must_do = si.get("must_do") or []
        if must_do:
            lines.append("")
            lines.append("Rules:")
            lines.extend(f"{idx}. {rule}" for idx, rule in enumerate(must_do, start=1))
        lines.extend(["", f"Output schema: {schema_json}"])
        system = "\n".join(lines)

    if "{{" in system:
        raise ValueError(f"{contract.get('field_id', '')}: system_instruction must not contain {{{{...}}}} tokens")
    return system


def make_insufficient_input_result(
    col_id: str,
    missing_reads: Sequence[str],
    contract: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    """Return a deterministic ``INSUFFICIENT_INPUT`` payload conforming to ``output_schema`` without calling an LLM."""
    if contract is None:
        contracts = load_column_contracts()
        if col_id not in contracts:
            raise KeyError(f"Unknown column contract: {col_id}")
        norm_contract = contracts[col_id]
    else:
        norm_contract = contract

    schema = _extract_output_schema(norm_contract)
    missing_list = [str(x) for x in missing_reads]
    template = norm_contract.get("insufficient_input_template")
    if isinstance(template, Mapping):
        result = copy.deepcopy(dict(template))
        result["status"] = INSUFFICIENT_STATUS
        result["missing"] = missing_list
        if "blocking_reasons" in result and missing_list:
            result["blocking_reasons"] = [
                {"source_ref": ref, "reason": "required input missing"}
                for ref in missing_list
            ]
        return result
    return build_insufficient_input_template(schema, missing_list)


def build_contract_scoped_inputs(
    col_id: str,
    state: Mapping[str, Any],
    contract: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    """Extract ONLY ``input_contract.reads`` for ``col_id`` and detect missing/insufficient inputs.

    Never copies unrequested sibling keys or whole upstream column payloads.
    Returns ``{field_id, scoped_inputs, scoped_reads, scoped_context, reads_used, used_refs,
    missing_required, missing_optional, upstream_insufficient, should_short_circuit,
    short_circuit_payload, system_prompt, user_prompt}``.
    """
    if contract is None:
        contracts = load_column_contracts()
        if col_id not in contracts:
            raise KeyError(f"Unknown column contract: {col_id}")
        norm_contract = contracts[col_id]
    else:
        norm_contract = _normalize_contract_entry(contract)

    reads = _extract_reads(norm_contract)
    read_refs = {str(r["ref"]) for r in reads if isinstance(r, Mapping) and "ref" in r}
    output_schema = _extract_output_schema(norm_contract)

    roots_needed = {ref.split(".")[0] for ref in read_refs}
    raw_roots: dict[str, Any] = {}
    upstream_insufficient: set[str] = set()
    for root in sorted(roots_needed):
        raw_val = _extract_root_from_state(root, state)
        if _FIELD_ID_RE.match(root) and _is_upstream_insufficient_value(raw_val):
            upstream_insufficient.add(root)
            raw_roots[root] = raw_val
        elif _FIELD_ID_RE.match(root) and isinstance(raw_val, str):
            raw_roots[root] = {"status": "OK", "missing": [], "value": raw_val}
        elif raw_val is not None:
            raw_roots[root] = raw_val

    rb_node = raw_roots.get("research_brief")
    rb_missing_data = rb_node.get("missing_data") if isinstance(rb_node, Mapping) else None

    scoped_inputs: dict[str, Any] = {}
    scoped_context: dict[str, Any] = {}
    reads_used: list[str] = []
    missing_required: list[str] = []
    missing_optional: list[str] = []

    for read in reads:
        ref = str(read["ref"])
        required = bool(read.get("required"))
        root = ref.split(".")[0]

        if root in upstream_insufficient:
            usable, value = False, None
        elif _brief_missing_data_blocks_ref(ref, rb_missing_data):
            usable, value = False, None
        else:
            found, value = _resolve_path(ref, raw_roots)
            usable = found and not _is_empty(value)

        if usable:
            scoped_inputs[ref] = copy.deepcopy(value)
            _set_nested(scoped_context, ref.split("."), value)
            if ref not in reads_used:
                reads_used.append(ref)
        else:
            if required:
                missing_required.append(ref)
            else:
                missing_optional.append(ref)

    def _substitute(match: re.Match[str]) -> str:
        raw_tok = match.group(1).strip()
        ref = raw_tok[4:] if raw_tok.startswith("row.") else raw_tok
        if ref not in read_refs:
            raise ValueError(f"{col_id}: dynamic_prompt token {match.group(0)!r} is not listed in input_contract.reads")
        if ref not in scoped_inputs:
            return NOT_PROVIDED
        return _render_scalar_or_json(scoped_inputs[ref])

    dynamic_prompt = str(norm_contract.get("dynamic_prompt") or "")
    user_prompt = _TOKEN_RE.sub(_substitute, dynamic_prompt)
    system_prompt = _build_system_prompt(norm_contract)
    short_circuit_payload = (
        make_insufficient_input_result(col_id, missing_required, norm_contract)
        if missing_required and output_schema
        else None
    )

    return {
        "field_id": col_id,
        "scoped_inputs": scoped_inputs,
        "scoped_reads": scoped_inputs,
        "scoped_context": scoped_context,
        "reads_used": reads_used,
        "used_refs": reads_used,
        "missing_required": missing_required,
        "missing_optional": missing_optional,
        "upstream_insufficient": sorted(upstream_insufficient),
        "should_short_circuit": bool(missing_required),
        "short_circuit_payload": short_circuit_payload,
        "system_prompt": system_prompt,
        "user_prompt": user_prompt,
    }


def build_contract_scoped_context(
    column_spec: Mapping[str, Any],
    state: Mapping[str, Any],
) -> dict[str, Any]:
    """Compatibility wrapper accepting ``(column_spec, state)`` and delegating to ``build_contract_scoped_inputs``."""
    col_id = str(column_spec.get("field_id") or "")
    return build_contract_scoped_inputs(col_id, state, column_spec)


def _is_schema_type(value: Any, name: str) -> bool:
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


def _type_label(value: Any) -> str:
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


def _short_repr(value: Any) -> str:
    text = json.dumps(value, ensure_ascii=False)
    return text if len(text) <= 60 else text[:57] + "..."


def _validate_json_schema(instance: Any, schema: Any, path: str = "$") -> list[str]:
    """Validate ``instance`` against Draft 2020-12 subset JSON schema."""
    if schema is True:
        return []
    if schema is False:
        return [f"{path}: no value is allowed here"]
    if not isinstance(schema, Mapping):
        raise ValueError(f"schema at {path} must be an object or boolean")

    types = schema.get("type")
    if types is not None:
        names = [types] if isinstance(types, str) else list(types)
        for name in names:
            if name not in _KNOWN_JSON_TYPES:
                raise ValueError(f"unknown schema type: {name!r}")
        if not any(_is_schema_type(instance, n) for n in names):
            expected = " or ".join(names)
            return [f"{path}: expected type {expected}, got {_type_label(instance)}"]

    errors: list[str] = []

    if "const" in schema and not _schema_equal(instance, schema["const"]):
        errors.append(f"{path}: value {_short_repr(instance)} does not match const")

    if "enum" in schema and not any(_schema_equal(instance, e) for e in schema["enum"]):
        errors.append(f"{path}: value {_short_repr(instance)} is not in enum")

    if isinstance(instance, str):
        if "minLength" in schema and len(instance) < schema["minLength"]:
            errors.append(f"{path}: string shorter than minLength {schema['minLength']}")
        if "maxLength" in schema and len(instance) > schema["maxLength"]:
            errors.append(f"{path}: string longer than maxLength {schema['maxLength']}")
        if "pattern" in schema and re.search(str(schema["pattern"]), instance) is None:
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
                errors.extend(_validate_json_schema(element, sub, f"{path}[{idx}]"))
        elif items is not None:
            for idx, element in enumerate(instance):
                errors.extend(_validate_json_schema(element, items, f"{path}[{idx}]"))

    if isinstance(instance, dict):
        if "minProperties" in schema and len(instance) < int(schema["minProperties"]):
            errors.append(f"{path}: fewer than minProperties {schema['minProperties']} keys")
        for key in schema.get("required", []):
            if key not in instance:
                errors.append(f"{path}: missing required property '{key}'")
        properties = schema.get("properties") if isinstance(schema.get("properties"), Mapping) else {}
        additional = schema.get("additionalProperties", True)
        for key, value in instance.items():
            sub_path = f"{path}.{key}"
            if key in properties:
                errors.extend(_validate_json_schema(value, properties[key], sub_path))
            elif additional is False:
                errors.append(f"{path}: unexpected property '{key}'")
            elif isinstance(additional, Mapping):
                errors.extend(_validate_json_schema(value, additional, sub_path))

    return errors


def validate_contract_output(
    col_id: str | Mapping[str, Any],
    payload: Any,
    contract: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    """Validate ``payload`` (dict or JSON string) against ``output_contract.json_schema``.

    Supports both ``validate_contract_output(col_id, payload, contract)`` and
    ``validate_contract_output(column_spec, payload)``.
    """
    if isinstance(col_id, Mapping):
        norm_contract: Mapping[str, Any] = col_id
        resolved_col_id = str(norm_contract.get("field_id") or "")
    else:
        resolved_col_id = str(col_id)
        if contract is None:
            contracts = load_column_contracts()
            if resolved_col_id not in contracts:
                raise KeyError(f"Unknown column contract: {resolved_col_id}")
            norm_contract = contracts[resolved_col_id]
        else:
            norm_contract = contract

    schema = _extract_output_schema(norm_contract)
    parsed: Any = payload
    if isinstance(payload, str):
        try:
            parsed = json.loads(_strip_code_fence(payload))
        except json.JSONDecodeError as exc:
            return {
                "field_id": resolved_col_id,
                "valid": False,
                "passed": False,
                "errors": [f"invalid JSON: {exc}"],
                "status": None,
                "payload": None,
            }

    errors = _validate_json_schema(parsed, schema)
    status = parsed.get("status") if isinstance(parsed, Mapping) else None
    return {
        "field_id": resolved_col_id,
        "valid": len(errors) == 0,
        "passed": len(errors) == 0,
        "errors": errors,
        "status": status,
        "payload": parsed,
    }


def _load_rhythm_module() -> Any | None:
    """Lazy-load ``waterfall-contracts/harness/rhythm.py`` if available."""
    global _RHYTHM_MOD_CACHE
    if _RHYTHM_MOD_CACHE is not None:
        return _RHYTHM_MOD_CACHE
    if not HARNESS_RHYTHM_PATH.is_file():
        return None
    spec = importlib.util.spec_from_file_location("wf_contracts_harness_rhythm", str(HARNESS_RHYTHM_PATH))
    if spec is None or spec.loader is None:
        return None
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    _RHYTHM_MOD_CACHE = mod
    return mod


def _fallback_measure_rhythm(parts: Mapping[str, str | None]) -> dict[str, Any]:
    """Exact stdlib fallback matching ``waterfall-contracts/harness/rhythm.py``."""
    max_ratio = 0.20
    min_std = 4.5
    banned = (
        "delve into",
        "in today's fast-paced digital landscape",
        "game-changer",
        "unlock the power of",
        "tapestry",
        "nestled",
    )
    heading_re = re.compile(r"^\s{0,3}#{1,6}\s+.*$", re.M)
    sent_end_re = re.compile(r"(?<=[.!?])\s+")
    word_re = re.compile(r"[^\W_]+(?:['’-][^\W_]+)*", re.U)

    def _sentences(src: str) -> list[str]:
        out: list[str] = []
        cleaned = heading_re.sub("", src)
        for block in re.split(r"\n\s*\n", cleaned):
            block = " ".join(line.strip() for line in block.splitlines() if line.strip())
            block = re.sub(r"^\s*(?:[-*+]|\d+[.)])\s+", "", block)
            for s in sent_end_re.split(block):
                if word_re.search(s):
                    out.append(s.strip())
        return out

    def _sections(src: str) -> list[str]:
        secs = [p for p in heading_re.split(src) if word_re.search(p)]
        return secs or ([src] if word_re.search(src) else [])

    items: list[dict[str, Any]] = []
    lengths: list[int] = []
    sections_total = 0
    single_total = 0
    skipped: list[str] = []
    for ref in sorted(parts):
        txt = parts[ref]
        if not isinstance(txt, str) or not word_re.search(txt):
            skipped.append(ref)
            continue
        sentences = _sentences(txt)
        sections = _sections(txt)
        single = sum(1 for sec in sections if len(_sentences(sec)) == 1)
        lower = txt.lower().replace("’", "'")
        items.append(
            {
                "part_ref": ref,
                "word_count": len(word_re.findall(txt)),
                "sentence_count": len(sentences),
                "single_sentence_section_count": single,
                "banned_phrases_found": [p for p in banned if p in lower],
            }
        )
        lengths.extend(len(word_re.findall(s)) for s in sentences)
        sections_total += len(sections)
        single_total += single

    if not items:
        return {
            "status": INSUFFICIENT_STATUS,
            "items": [],
            "single_sentence_section_ratio": None,
            "sentence_len_std_words": None,
            "passed": None,
            "parts_skipped": skipped,
            "execution_tool": "deterministic_code",
        }

    ratio = round(single_total / sections_total, 2) if sections_total else None
    mean = sum(lengths) / len(lengths)
    std = round(math.sqrt(sum((n - mean) ** 2 for n in lengths) / len(lengths)), 2)
    passed = ratio is not None and ratio <= max_ratio and std >= min_std
    return {
        "status": "OK",
        "items": items,
        "single_sentence_section_ratio": ratio,
        "sentence_len_std_words": std,
        "passed": passed,
        "parts_skipped": skipped,
        "execution_tool": "deterministic_code",
    }


def compute_rhythm_deterministic(text: str | Mapping[str, str | None]) -> dict[str, Any]:
    """Compute L4-909 anti-chunking prose rhythm metrics deterministically via ``rhythm.py``.

    Accepts either a single markdown string (mapped to ``{"L4-901": text}``) or a dict of
    part refs (e.g. ``{"L4-901": ..., "L4-902": ...}``), delegates the measurements to
    ``waterfall-contracts/harness/rhythm.py``, and returns a schema-compliant L4-909 object.
    """
    parts: dict[str, str | None] = {"L4-901": text} if isinstance(text, str) else dict(text)
    rhythm_mod = _load_rhythm_module()
    raw = rhythm_mod.measure(parts) if rhythm_mod is not None else _fallback_measure_rhythm(parts)

    items = list(raw.get("items") or [])
    skipped = list(raw.get("parts_skipped") or [])
    status = str(raw.get("status") or INSUFFICIENT_STATUS)

    if status != "OK" or not items:
        return {
            "status": INSUFFICIENT_STATUS,
            "missing": [f"{ref}.value" for ref in skipped] or ["L4-901.value"],
            "summary": "",
            "items": [],
            "single_sentence_section_ratio": None,
            "sentence_len_std_words": None,
            "total_words_audited": None,
            "passed": False,
            "execution_tool": str(raw.get("execution_tool") or "deterministic_code"),
            "confidence": None,
        }

    total_words = sum(int(item.get("word_count") or 0) for item in items)
    ratio = raw.get("single_sentence_section_ratio")
    std = raw.get("sentence_len_std_words")
    passed = bool(raw.get("passed"))
    return {
        "status": "OK",
        "missing": [],
        "summary": (
            f"Deterministic rhythm measurement across {total_words} words: "
            f"single_sentence_section_ratio={ratio:.2f}, sentence_len_std_words={std:.2f}."
        ),
        "items": items,
        "single_sentence_section_ratio": ratio,
        "sentence_len_std_words": std,
        "total_words_audited": total_words,
        "passed": passed,
        "execution_tool": str(raw.get("execution_tool") or "deterministic_code"),
        "confidence": 1.0,
    }


def _compute_l4_909_from_state(state: Mapping[str, Any]) -> dict[str, Any]:
    """Extract L4-901..L4-906 from ``state``, short-circuit on missing required parts, else call ``compute_rhythm_deterministic``."""
    fields_map = state.get("fields") if isinstance(state.get("fields"), Mapping) else {}
    parts_input: dict[str, str | None] = {}
    missing_required: list[str] = []

    for ref in _L4_RHYTHM_PARTS:
        raw = fields_map[ref] if ref in fields_map else state.get(ref)
        if isinstance(raw, Mapping):
            if raw.get("status") == INSUFFICIENT_STATUS:
                text = ""
            else:
                text = str(raw.get("value") or "")
        elif isinstance(raw, str):
            text = raw
        else:
            text = ""

        if text.strip():
            parts_input[ref] = text
        else:
            parts_input[ref] = None
            if ref in _L4_RHYTHM_REQUIRED:
                missing_required.append(f"{ref}.value")

    if missing_required:
        return {
            "status": INSUFFICIENT_STATUS,
            "missing": missing_required,
            "summary": "",
            "items": [],
            "single_sentence_section_ratio": None,
            "sentence_len_std_words": None,
            "total_words_audited": None,
            "passed": False,
            "execution_tool": "",
            "confidence": None,
        }

    return compute_rhythm_deterministic(parts_input)


def _verified_human_review_from_state(state: Mapping[str, Any]) -> dict[str, str] | None:
    """Return verified human_review fields ONLY if state carries real human approval."""
    if not isinstance(state, Mapping):
        return None
    initial_inputs = state.get("initial_inputs") if isinstance(state.get("initial_inputs"), Mapping) else {}
    hr = state.get("human_review")
    if not isinstance(hr, Mapping):
        hr = initial_inputs.get("human_review")
    if not isinstance(hr, Mapping):
        return None
    if hr.get("checklist_verified") is False:
        return None

    approved_by = str(hr.get("approved_by") or "").strip()
    approved_at = str(hr.get("approved_at") or "").strip()
    if not approved_by or not approved_at:
        return None
    if approved_by.lower() in _NON_HUMAN_APPROVER_NAMES:
        return None

    ledger = state.get("approval_ledger")
    if isinstance(ledger, (list, Mapping)):
        approval_id = str(hr.get("approval_id") or "").strip()
        if not approval_id:
            return None
        if isinstance(ledger, Mapping):
            record = ledger.get(approval_id)
        else:
            record = next(
                (r for r in ledger if isinstance(r, Mapping) and str(r.get("approval_id") or "") == approval_id),
                None,
            )
        if not isinstance(record, Mapping):
            return None
        rec_hr = record.get("human_review") if isinstance(record.get("human_review"), Mapping) else record
        if str(rec_hr.get("approved_by") or "").strip() != approved_by:
            return None

    return {
        "approved_by": approved_by,
        "approved_at": approved_at,
        "notes": str(hr.get("notes") or ""),
    }


def _enforce_l6_502_gate(state: Mapping[str, Any], output_obj: dict[str, Any]) -> dict[str, Any]:
    out = copy.deepcopy(output_obj)
    verified_hr = _verified_human_review_from_state(state)

    if verified_hr is not None:
        out["human_review"] = {
            "required": True,
            "approved_by": verified_hr["approved_by"],
            "approved_at": verified_hr["approved_at"],
            "notes": verified_hr["notes"],
        }
    else:
        out["human_review"] = {
            "required": True,
            "approved_by": "",
            "approved_at": "",
            "notes": "",
        }

    blocking_reasons = out.get("blocking_reasons")
    has_blockers = isinstance(blocking_reasons, list) and len(blocking_reasons) > 0
    is_insufficient = out.get("status") == INSUFFICIENT_STATUS

    current_pub = str(out.get("publish_status") or "").strip().upper()
    if is_insufficient or has_blockers:
        out["publish_status"] = "BLOCKED"
    elif (
        verified_hr is None
        or current_pub in _DISALLOWED_PUBLISH_STATUSES
        or current_pub not in ("AWAITING_HUMAN_REVIEW", "BLOCKED")
    ):
        out["publish_status"] = "AWAITING_HUMAN_REVIEW"
    return out


def _enforce_l1_000_gate(state: Mapping[str, Any], output_obj: dict[str, Any]) -> dict[str, Any]:
    out = copy.deepcopy(output_obj)
    initial_inputs = state.get("initial_inputs") if isinstance(state.get("initial_inputs"), Mapping) else {}
    user_input = state.get("user_input") if isinstance(state.get("user_input"), Mapping) else {}
    excel_brief = state.get("excel_base_brief") if isinstance(state.get("excel_base_brief"), Mapping) else {}

    def _pick(keys: tuple[str, ...], default: Any) -> Any:
        for src in (user_input, initial_inputs, excel_brief, state):
            for key in keys:
                if key in src and src[key] is not None:
                    return copy.deepcopy(src[key])
        return copy.deepcopy(default)

    raw_evidence = _pick(("first_party_evidence",), [])
    if isinstance(raw_evidence, dict):
        raw_evidence = [raw_evidence]
    elif not isinstance(raw_evidence, list):
        raw_evidence = []
    normalized_evidence: list[dict[str, str]] = [
        {
            "type": str(item.get("type") or ""),
            "statement": str(item.get("statement") or ""),
            "source": str(item.get("source") or ""),
        }
        for item in raw_evidence
        if isinstance(item, Mapping)
    ]

    out["first_party_evidence"] = normalized_evidence
    out["research_brief_path"] = str(_pick(("research_brief_path",), "") or "")
    out["research_brief_sha256"] = str(_pick(("research_brief_sha256",), "") or "")
    out["site_url"] = str(_pick(("site_url", "site_base_url"), "") or "")
    return out


def enforce_code_only_gates(
    column_id: str,
    state: Mapping[str, Any],
    output_obj: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    """Enforce deterministic code-only runtime gates on L6-502, L4-909, and L1-000."""
    base = copy.deepcopy(dict(output_obj)) if isinstance(output_obj, Mapping) else {}
    if column_id == "L6-502":
        return _enforce_l6_502_gate(state, base)
    if column_id == "L4-909":
        return _compute_l4_909_from_state(state)
    if column_id == "L1-000":
        return _enforce_l1_000_gate(state, base)
    return base
